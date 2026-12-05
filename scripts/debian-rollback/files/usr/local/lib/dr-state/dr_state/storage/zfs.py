"""ZFS datasets and snapshots as rollback states."""

from __future__ import annotations

import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .. import ids
from ..errors import Refused, StorageError
from ..paths import Paths
from . import KernelPair, Space, Stored

POOL = "rpool"
ROOT_DATASET = f"{POOL}/ROOT"


class ZfsStorage:
    """Represent ``rpool/ROOT`` boot environments and their checkpoints."""

    name = "zfs"

    def __init__(self, paths: Paths, runner: object) -> None:
        self.paths = paths
        self.runner = runner
        self._sessions: list[list[Path]] = []

    @property
    def control_dir(self) -> Path:
        """The persistent control dataset mountpoint selected for P-42."""

        return self.paths.absolute("/var/lib/debian-rollback")

    def _run(self, argv: list[str]) -> str:
        completed = self.runner.run(argv)
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip()
            raise StorageError(
                f"{' '.join(argv)} failed"
                + (f": {detail}" if detail else "")
            )
        return completed.stdout

    def _inventory(self) -> tuple[dict[str, str], set[str]]:
        """Return datasets and snapshots below ROOT, including nested children."""

        output = self._run(
            [
                "zfs",
                "list",
                "-H",
                "-p",
                "-r",
                "-t",
                "filesystem,snapshot",
                "-o",
                "name,origin",
                ROOT_DATASET,
            ]
        )
        datasets: dict[str, str] = {}
        snapshots: set[str] = set()
        for line in output.splitlines():
            fields = line.split("\t")
            if len(fields) != 2 or not fields[0]:
                raise StorageError(f"malformed ZFS inventory row {line!r}")
            name, origin = fields
            if "@" in name:
                snapshots.add(name)
            else:
                datasets[name] = origin
        return datasets, snapshots

    @staticmethod
    def _leaf(dataset: str) -> str | None:
        prefix = ROOT_DATASET + "/"
        if not dataset.startswith(prefix):
            return None
        leaf = dataset.removeprefix(prefix)
        return leaf if leaf and "/" not in leaf else None

    @staticmethod
    def _state_name(leaf: str) -> str:
        return "@" + leaf

    @staticmethod
    def _safe_leaf(name: str) -> str | None:
        if not name.startswith("@"):
            return None
        leaf = name[1:]
        if not leaf or leaf in {".", ".."} or "/" in leaf or "@" in leaf:
            return None
        return leaf

    def _property(self, dataset: str, prop: str) -> tuple[str, str]:
        output = self._run(
            ["zfs", "get", "-H", "-p", "-o", "value,source", prop, dataset]
        )
        fields = output.rstrip("\n").split("\t")
        if len(fields) != 2:
            raise StorageError(f"cannot read ZFS property {prop} on {dataset}")
        return fields[0], fields[1]

    def _set_property(self, dataset: str, prop: str, value: str) -> None:
        self._run(["zfs", "set", f"{prop}={value}", dataset])

    def _snapshot_parent(self, snapshot: str) -> str | None:
        value, _ = self._property(snapshot, "org.dr-state:parent")
        return value if value not in {"", "-"} else None

    def list(self) -> list[Stored]:
        """Report each direct BE or checkpoint once, folding related snapshots."""

        datasets, snapshots = self._inventory()
        direct = {
            name: origin
            for name, origin in datasets.items()
            if self._leaf(name) is not None
        }
        result: dict[str, Stored] = {}
        for dataset, origin in direct.items():
            leaf = self._leaf(dataset)
            assert leaf is not None
            name = self._state_name(leaf)
            result[name] = Stored(name=name, kind="live", origin=origin or None)

        grouped: dict[str, list[str]] = {}
        for snapshot in snapshots:
            holder, separator, leaf = snapshot.partition("@")
            if not separator or self._leaf(holder) is None:
                continue
            grouped.setdefault(leaf, []).append(snapshot)

        for leaf, candidates in grouped.items():
            name = self._state_name(leaf)
            # A same-leaf snapshot belongs to its holder; a clone of that
            # snapshot belongs to the dataset whose ZFS origin names it.
            folded = [
                snapshot
                for snapshot in candidates
                if snapshot.split("@", 1)[0] == f"{ROOT_DATASET}/{leaf}"
                or any(
                    self._leaf(dataset) == leaf and origin == snapshot
                    for dataset, origin in direct.items()
                )
            ]
            remaining = [snapshot for snapshot in candidates if snapshot not in folded]
            if not remaining:
                continue

            if name in result:
                live = result.pop(name)
                synthetic = f"{name}~dataset"
                result[synthetic] = Stored(
                    name=synthetic,
                    kind=None,
                    origin=live.origin,
                )
                for snapshot in sorted(remaining):
                    holder = snapshot.split("@", 1)[0].removeprefix(ROOT_DATASET + "/")
                    synthetic = f"{name}~duplicate-{holder}"
                    result[synthetic] = Stored(
                        name=synthetic,
                        kind=None,
                        origin=self._snapshot_parent(snapshot),
                    )
                continue
            if len(remaining) > 1:
                for snapshot in sorted(remaining):
                    holder = snapshot.split("@", 1)[0].removeprefix(ROOT_DATASET + "/")
                    synthetic = f"{name}~duplicate-{holder}"
                    result[synthetic] = Stored(
                        name=synthetic,
                        kind=None,
                        origin=self._snapshot_parent(snapshot),
                    )
                continue
            snapshot = remaining[0]
            parent = self._snapshot_parent(snapshot)
            result[name] = Stored(
                name=name,
                kind="checkpoint",
                origin=parent,
            )
        return [result[name] for name in sorted(result)]

    def running(self) -> str | None:
        """Map findmnt's mounted ZFS dataset to its state name."""

        output = self._run(
            [
                "findmnt",
                "-n",
                "-o",
                "SOURCE",
                "--target",
                str(self.paths.sysroot),
            ]
        )
        source = output.strip().split("[", 1)[0].rstrip("/")
        prefix = ROOT_DATASET + "/"
        if not source.startswith(prefix):
            return None
        leaf = source.removeprefix(prefix)
        if not leaf or "/" in leaf or "@" in leaf:
            return None
        return self._state_name(leaf)

    @contextmanager
    def session(self) -> Iterator[None]:
        """Unmount every temporary read-only BE mount before returning."""

        mounts: list[Path] = []
        self._sessions.append(mounts)
        try:
            yield
        finally:
            errors: list[str] = []
            for mountpoint in reversed(mounts):
                try:
                    self._run(["umount", str(mountpoint)])
                except StorageError as error:
                    errors.append(str(error))
                try:
                    mountpoint.rmdir()
                except OSError as error:
                    errors.append(f"cannot remove temporary mountpoint {mountpoint}: {error}")
            self._sessions.pop()
            if errors:
                raise StorageError("ZFS session cleanup failed: " + "; ".join(errors))

    def _mount_readonly(self, source: str) -> Path:
        if not self._sessions:
            raise StorageError("ZFS kernel reads of another state require storage.session()")
        run_dir = self.paths.absolute("/run")
        run_dir.mkdir(parents=True, exist_ok=True)
        mountpoint = Path(tempfile.mkdtemp(prefix="dr-state-zfs-", dir=run_dir))
        try:
            self._run(["mount", "-t", "zfs", "-o", "ro", source, str(mountpoint)])
        except BaseException:
            mountpoint.rmdir()
            raise
        self._sessions[-1].append(mountpoint)
        return mountpoint

    def _direct_snapshots(self, dataset: str, snapshots: set[str]) -> list[str]:
        prefix = dataset + "@"
        return [name for name in snapshots if name.startswith(prefix)]

    def _checkpoint_candidates(self, leaf: str, snapshots: set[str]) -> list[str]:
        return sorted(
            snapshot
            for snapshot in snapshots
            if snapshot.rsplit("@", 1)[-1] == leaf
            and self._leaf(snapshot.split("@", 1)[0]) is not None
        )

    def _kernels_in(self, boot: Path, state: str) -> list[KernelPair]:
        versions: dict[str, tuple[Path, Path]] = {}
        try:
            kernels = tuple(boot.glob("vmlinuz-*"))
        except OSError as error:
            raise StorageError(f"cannot read {boot}: {error}") from error
        for kernel in kernels:
            version = kernel.name.removeprefix("vmlinuz-")
            if not version:
                continue
            initrd = boot / f"initrd.img-{version}"
            try:
                if not kernel.is_file() or not initrd.is_file():
                    continue
                if kernel.stat().st_size == 0 or initrd.stat().st_size == 0:
                    continue
            except OSError:
                continue
            versions[version] = (kernel, initrd)
        return [
            KernelPair(
                version=version,
                vmlinuz=versions[version][0],
                initrd=versions[version][1],
                fs_vmlinuz=f"/boot/vmlinuz-{version}",
                fs_initrd=f"/boot/initrd.img-{version}",
            )
            for version in ids.newest_first(versions)
        ]

    def kernels(self, state: str) -> list[KernelPair]:
        """Return complete pairs from the live root, a BE mount or snapshot."""

        leaf = self._safe_leaf(state)
        if leaf is None:
            return []
        datasets, snapshots = self._inventory()
        dataset = f"{ROOT_DATASET}/{leaf}"
        running = self.running()
        if dataset in datasets and state == running:
            return self._kernels_in(self.paths.absolute("/boot"), state)

        if dataset in datasets:
            mountpoint = self._mount_readonly(dataset)
            return self._kernels_in(mountpoint / "boot", state)

        candidates = self._checkpoint_candidates(leaf, snapshots)
        if not candidates:
            return []
        if len(candidates) > 1:
            raise StorageError(f"checkpoint {state} has ambiguous ZFS snapshots")
        snapshot = candidates[0]
        holder = snapshot.split("@", 1)[0]
        if holder == f"{ROOT_DATASET}/{self._safe_leaf(running or '')}":
            local = self.paths.absolute(f"/.zfs/snapshot/{leaf}/boot")
            pairs = self._kernels_in(local, state)
            if pairs:
                return pairs
        mountpoint = self._mount_readonly(snapshot)
        return self._kernels_in(mountpoint / "boot", state)

    def snapshot(self, source: ids.StateId, target: ids.StateId) -> None:
        """Create a checkpoint with its parent property in the atomic command."""

        source_dataset = f"{ROOT_DATASET}/{source.bare}"
        target_dataset = f"{ROOT_DATASET}/{target.bare}"
        snapshot = f"{source_dataset}@{target.bare}"
        datasets, snapshots = self._inventory()
        conflicts = sorted(
            name for name in snapshots if name.rsplit("@", 1)[-1] == target.bare
        )
        if target_dataset in datasets or conflicts:
            blocker = target_dataset if target_dataset in datasets else conflicts[0]
            raise Refused(
                f"cannot create checkpoint {target.name}; {blocker} already exists"
            )
        try:
            self._run(
                [
                    "zfs",
                    "snapshot",
                    "-o",
                    f"org.dr-state:parent={source.name}",
                    snapshot,
                ]
            )
        except BaseException as error:
            try:
                _, snapshots = self._inventory()
                if snapshot in snapshots:
                    self._run(["zfs", "destroy", snapshot])
            except BaseException as cleanup_error:
                raise StorageError(
                    f"snapshot {target.name} failed and its partial snapshot "
                    f"could not be removed: {cleanup_error}"
                ) from error
            raise

    def _choose_checkpoint(self, state: ids.StateId, snapshots: set[str]) -> str:
        candidates = self._checkpoint_candidates(state.bare, snapshots)
        if not candidates:
            raise StorageError(f"no ZFS checkpoint for state {state.name}")
        if len(candidates) == 1:
            return candidates[0]
        for candidate in candidates:
            parent = self._snapshot_parent(candidate)
            parsed = ids.parse(parent)
            if parsed is not None and candidate.startswith(f"{ROOT_DATASET}/{parsed.bare}@"):
                return candidate
        raise StorageError(f"checkpoint {state.name} has ambiguous ZFS holders")

    def _ensure_be_properties(self, dataset: str, holder: str | None) -> None:
        for prop, expected in (("canmount", "noauto"), ("mountpoint", "/")):
            value, source = self._property(dataset, prop)
            if value != expected or source not in {"local", "received"}:
                self._set_property(dataset, prop, expected)

        commandline, source = self._property(dataset, "org.zfsbootmenu:commandline")
        if commandline in {"", "-"}:
            if holder is None:
                raise StorageError(f"cannot find a command line for ZFS BE {dataset}")
            commandline, holder_source = self._property(holder, "org.zfsbootmenu:commandline")
            if commandline in {"", "-"} or holder_source not in {"local", "received"}:
                raise StorageError(f"ZFS holder {holder} has no local ZBM command line")
        if source not in {"local", "received"}:
            self._set_property(dataset, "org.zfsbootmenu:commandline", commandline)

        active, _ = self._property(dataset, "org.zfsbootmenu:active")
        if active == "off":
            self._set_property(dataset, "org.zfsbootmenu:active", "on")

    def activate(self, state: ids.StateId) -> None:
        """Make a checkpoint a live BE by cloning and promoting it once."""

        datasets, snapshots = self._inventory()
        dataset = f"{ROOT_DATASET}/{state.bare}"
        if dataset in datasets:
            origin = datasets[dataset]
            if origin != "-" and origin.rsplit("@", 1)[-1] == state.bare:
                self._run(["zfs", "promote", dataset])
                datasets, snapshots = self._inventory()
                origin = datasets.get(dataset, "-")
            holder = origin.split("@", 1)[0] if "@" in origin else None
            self._ensure_be_properties(dataset, holder)
            return

        snapshot = self._choose_checkpoint(state, snapshots)
        holder = snapshot.split("@", 1)[0]
        commandline, source = self._property(holder, "org.zfsbootmenu:commandline")
        if commandline in {"", "-"} or source not in {"local", "received"}:
            raise StorageError(f"ZFS holder {holder} has no local ZBM command line")
        self._run(
            [
                "zfs",
                "clone",
                "-o",
                "canmount=noauto",
                "-o",
                "mountpoint=/",
                "-o",
                f"org.zfsbootmenu:commandline={commandline}",
                snapshot,
                dataset,
            ]
        )
        self._run(["zfs", "promote", dataset])
        self._ensure_be_properties(dataset, holder)

    def rename_running_clone(self, state: ids.StateId) -> None:
        """Name a running unmanaged ZBM clone after the checkpoint it came from."""

        running = self.running()
        if running is None or ids.parse(running) is not None:
            raise Refused("running ZFS root is not an unmanaged boot-environment clone")
        leaf = self._safe_leaf(running)
        if leaf is None:
            raise Refused(f"running ZFS root {running} has an unsafe dataset name")
        source = f"{ROOT_DATASET}/{leaf}"
        datasets, _ = self._inventory()
        origin = datasets.get(source)
        if not origin or origin == "-" or "@" not in origin:
            raise Refused(f"running ZFS root {running} has no checkpoint origin")
        origin_leaf = origin.rsplit("@", 1)[1]
        if ids.parse(self._state_name(origin_leaf)) != state:
            raise Refused(
                f"running ZFS root {running} was not cloned from checkpoint {state.name}"
            )
        destination = self.locator(state)
        if destination in datasets:
            raise Refused(
                f"cannot rename running ZFS root {running}; {destination} already exists"
            )
        self._run(["zfs", "rename", "-u", source, destination])
        renamed_running = self.running()
        if renamed_running != state.name:
            raise StorageError(
                f"ZFS root rename left findmnt reporting {renamed_running!r}; "
                f"expected {state.name}"
            )

    def _clones(self, snapshot: str, datasets: dict[str, str]) -> list[str]:
        clones = sorted(name for name, origin in datasets.items() if origin == snapshot)
        value, _ = self._property(snapshot, "clones")
        if value not in {"", "-"}:
            clones.extend(
                name.strip()
                for name in value.split(",")
                if name.strip() and name.strip() not in clones
            )
        return sorted(clones)

    def _holds(self, snapshot: str) -> list[str]:
        output = self._run(["zfs", "holds", "-H", snapshot])
        holds: list[str] = []
        for line in output.splitlines():
            fields = line.split("\t")
            if len(fields) != 3 or fields[0] != snapshot or not fields[1]:
                raise StorageError(f"malformed ZFS hold row {line!r}")
            holds.append(fields[1])
        return sorted(holds)

    def _bootfs(self) -> str:
        output = self._run(
            ["zpool", "get", "-H", "-p", "-o", "value", "bootfs", POOL]
        ).strip()
        return output

    def delete(self, state: ids.StateId) -> None:
        """Destroy one BE or checkpoint after naming every dependent blocker."""

        datasets, snapshots = self._inventory()
        dataset = f"{ROOT_DATASET}/{state.bare}"
        if dataset not in datasets:
            snapshot = self._choose_checkpoint(state, snapshots)
            holds = self._holds(snapshot)
            clones = self._clones(snapshot, datasets)
            blockers: list[str] = []
            if holds:
                blockers.append("holds: " + ", ".join(holds))
            if clones:
                blockers.append("dependent clones: " + ", ".join(clones))
            if blockers:
                raise Refused(
                    f"cannot delete checkpoint {state.name}; " + "; ".join(blockers)
                )
            self._run(["zfs", "destroy", snapshot])
            return

        running = self.running()
        if running == state.name:
            raise Refused(f"cannot delete running BE {state.name}")
        if self._bootfs() == dataset:
            raise Refused(f"cannot delete bootfs BE {state.name}")

        children = sorted(name for name in datasets if name.startswith(dataset + "/"))
        if children:
            raise Refused(
                f"cannot delete BE {state.name}; child datasets: " + ", ".join(children)
            )

        owned = self._direct_snapshots(dataset, snapshots)
        own_snapshot = f"{dataset}@{state.bare}"
        other_snapshots = sorted(name for name in owned if name != own_snapshot)
        if other_snapshots:
            raise Refused(
                f"cannot delete BE {state.name}; other snapshots: "
                + ", ".join(other_snapshots)
            )
        if own_snapshot in snapshots:
            holds = self._holds(own_snapshot)
            clones = self._clones(own_snapshot, datasets)
            blockers = []
            if holds:
                blockers.append("holds: " + ", ".join(holds))
            if clones:
                blockers.append("dependent clones: " + ", ".join(clones))
            if blockers:
                raise Refused(
                    f"cannot delete BE {state.name}; {own_snapshot} "
                    + "; ".join(blockers)
                )
            self._run(["zfs", "destroy", own_snapshot])
        self._run(["zfs", "destroy", dataset])

    def parent(self, state: ids.StateId) -> ids.StateId | None:
        """Read the durable parent property or parse the BE's ZFS origin."""

        datasets, snapshots = self._inventory()
        candidates = self._checkpoint_candidates(state.bare, snapshots)
        if candidates:
            snapshot = self._choose_checkpoint(state, snapshots)
            parent = ids.parse(self._snapshot_parent(snapshot))
            if parent is not None:
                return parent
        dataset = f"{ROOT_DATASET}/{state.bare}"
        if dataset in datasets:
            origin = datasets[dataset]
            if "@" not in origin:
                return None
            return ids.parse(self._state_name(origin.rsplit("@", 1)[1]))
        snapshot = self._choose_checkpoint(state, snapshots)
        return ids.parse(self._snapshot_parent(snapshot))

    def locator(self, state: ids.StateId) -> str:
        """Return the ZFS dataset path used by ZBM and ``bootfs``."""

        return f"{ROOT_DATASET}/{state.bare}"

    def root_args(self, state: ids.StateId) -> str:
        """Return the root dataset token; ZBM supplies the kernel's root value."""

        return f"root={self.locator(state)}"

    def space(self) -> Space:
        """Return pool size and usable free bytes including ``freeing``."""

        output = self._run(
            ["zpool", "list", "-H", "-p", "-o", "size,free,freeing", POOL]
        ).strip()
        fields = output.split("\t")
        if len(fields) != 3:
            raise StorageError(f"cannot parse ZFS pool space row {output!r}")
        try:
            size, free, freeing = (int(value) for value in fields)
        except ValueError as error:
            raise StorageError(f"cannot parse ZFS pool space row {output!r}") from error
        return Space(size=size, free=free + freeing)
