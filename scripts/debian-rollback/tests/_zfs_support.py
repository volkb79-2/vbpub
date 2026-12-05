"""Stateful fake ZFS boundary shared by the ZFS backend tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import shutil


@dataclass
class Completed:
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


@dataclass
class Dataset:
    origin: str = "-"
    properties: dict[str, tuple[str, str]] = field(default_factory=dict)
    kernels: dict[str, tuple[bytes, bytes]] = field(default_factory=dict)


@dataclass
class Snapshot:
    properties: dict[str, tuple[str, str]] = field(default_factory=dict)
    holds: tuple[str, ...] = ()


class ZfsModelRunner:
    """Interpret zfs/zpool/findmnt operations as state changes, not call logs."""

    def __init__(self) -> None:
        self.datasets: dict[str, Dataset] = {}
        self.snapshots: dict[str, Snapshot] = {}
        self.bootfs = "-"
        self.root_source = "-"
        self.root_target = "/"
        self.control_source = "rpool/DR-META"
        self.fstype = "zfs"
        self.pool_size = 1000
        self.pool_free = 400
        self.pool_freeing = 25
        self.partial_snapshot_failure = False
        self.mounts: dict[Path, str] = {}

    def add_dataset(
        self,
        name: str,
        *,
        origin: str = "-",
        properties: dict[str, tuple[str, str] | str] | None = None,
        kernels: dict[str, tuple[bytes, bytes]] | None = None,
    ) -> None:
        values: dict[str, tuple[str, str]] = {
            "canmount": ("noauto", "local"),
            "mountpoint": ("/", "local"),
            "org.zfsbootmenu:commandline": ("console=ttyS0,115200", "local"),
            "org.zfsbootmenu:active": ("on", "local"),
            "quota": ("none", "default"),
            "reservation": ("none", "default"),
            "refquota": ("none", "default"),
            "refreservation": ("none", "default"),
        }
        for key, raw in (properties or {}).items():
            values[key] = raw if isinstance(raw, tuple) else (raw, "local")
        self.datasets[name] = Dataset(origin, values, kernels or {})

    def add_snapshot(
        self,
        dataset: str,
        leaf: str,
        *,
        properties: dict[str, tuple[str, str] | str] | None = None,
        holds: tuple[str, ...] = (),
    ) -> str:
        name = f"{dataset}@{leaf}"
        values = {
            key: raw if isinstance(raw, tuple) else (raw, "local")
            for key, raw in (properties or {}).items()
        }
        self.snapshots[name] = Snapshot(values, holds)
        return name

    def _value(self, name: str, prop: str) -> tuple[str, str]:
        if name in self.datasets:
            return self.datasets[name].properties.get(prop, ("-", "-"))
        if name in self.snapshots:
            return self.snapshots[name].properties.get(prop, ("-", "-"))
        if prop == "origin":
            return (self.datasets[name].origin, "-raw")
        return ("-", "-")

    def _list(self, argv: list[str]) -> Completed:
        root = argv[-1]
        fields = argv[argv.index("-o") + 1].split(",")
        rows: list[str] = []
        objects = sorted((*self.datasets, *self.snapshots))
        for name in objects:
            holder = name.split("@", 1)[0]
            if name != root and not holder.startswith(root + "/") and holder != root:
                continue
            if name in self.datasets:
                values = {"name": name, "origin": self.datasets[name].origin}
            else:
                values = {"name": name, "origin": "-"}
            rows.append("\t".join(values.get(field, "-") for field in fields))
        return Completed(stdout="".join(row + "\n" for row in rows))

    def _get(self, argv: list[str]) -> Completed:
        fields = argv[argv.index("-o") + 1].split(",")
        props = argv[-2].split(",")
        name = argv[-1]
        rows: list[str] = []
        for prop in props:
            value, source = self._value(name, prop)
            values = {
                "name": name,
                "property": prop,
                "value": value,
                "source": source,
            }
            rows.append("\t".join(values[field] for field in fields))
        return Completed(stdout="".join(row + "\n" for row in rows))

    def _materialize(self, source: str, target: Path) -> None:
        dataset_name = source.split("@", 1)[0]
        dataset = self.datasets.get(dataset_name)
        if dataset is None:
            return
        boot = target / "boot"
        boot.mkdir(parents=True, exist_ok=True)
        for version, (kernel, initrd) in dataset.kernels.items():
            (boot / f"vmlinuz-{version}").write_bytes(kernel)
            (boot / f"initrd.img-{version}").write_bytes(initrd)

    def run(self, argv: list[str], *, input: str | None = None) -> Completed:
        _ = input
        if argv[0] == "findmnt":
            option = argv[argv.index("-o") + 1]
            if option == "FSTYPE":
                return Completed(stdout=f"{self.fstype}\n")
            target = argv[argv.index("--target") + 1]
            if target == self.root_target:
                return Completed(stdout=f"{self.root_source}\n")
            if target.endswith("var/lib/debian-rollback"):
                return Completed(stdout=f"{self.control_source}\n")
            return Completed(stdout="-\n")

        if argv[:2] == ["zfs", "list"]:
            return self._list(argv)
        if argv[:2] == ["zfs", "get"]:
            return self._get(argv)
        if argv[:2] == ["zfs", "holds"]:
            name = argv[-1]
            snapshot = self.snapshots.get(name)
            rows = "" if snapshot is None else "".join(
                f"{name}\t{tag}\t-\n" for tag in snapshot.holds
            )
            return Completed(stdout=rows)
        if argv[:2] == ["zfs", "snapshot"]:
            source = argv[-1]
            properties = dict(field.split("=", 1) for field in argv[3:-1])
            snapshot = Snapshot({key: (value, "local") for key, value in properties.items()})
            if self.partial_snapshot_failure:
                self.snapshots[source] = snapshot
                self.partial_snapshot_failure = False
                return Completed(1, stderr="simulated snapshot failure after create")
            self.snapshots[source] = snapshot
            return Completed()
        if argv[:2] == ["zfs", "clone"]:
            props: dict[str, tuple[str, str]] = {}
            index = 2
            while index < len(argv) and argv[index] == "-o":
                key, value = argv[index + 1].split("=", 1)
                props[key] = (value, "local")
                index += 2
            origin, target = argv[-2:]
            self.add_dataset(target, origin=origin, properties=props)
            self.datasets[target].kernels = self.datasets[origin.split("@", 1)[0]].kernels.copy()
            return Completed()
        if argv[:2] == ["zfs", "promote"]:
            target = argv[-1]
            dataset = self.datasets[target]
            origin = dataset.origin
            if origin != "-":
                holder = origin.split("@", 1)[0]
                leaf = origin.split("@", 1)[1]
                old_snapshot = self.snapshots.pop(origin, Snapshot())
                promoted_snapshot = f"{target}@{leaf}"
                self.snapshots[promoted_snapshot] = old_snapshot
                dataset.origin = "-"
                if holder in self.datasets:
                    self.datasets[holder].origin = promoted_snapshot
            return Completed()
        if argv[:2] == ["zfs", "rename"] and argv[2] == "-u":
            source, target = argv[-2:]
            self.datasets[target] = self.datasets.pop(source)
            if self.root_source == source:
                self.root_source = target
            moved_snapshots: dict[str, Snapshot] = {}
            for name in tuple(self.snapshots):
                if name.startswith(source + "@"):
                    moved_snapshots[name.replace(source + "@", target + "@", 1)] = self.snapshots.pop(name)
            self.snapshots.update(moved_snapshots)
            for dataset in self.datasets.values():
                if dataset.origin.startswith(source + "@"):
                    dataset.origin = dataset.origin.replace(source + "@", target + "@", 1)
            return Completed()
        if argv[:2] == ["zfs", "set"]:
            key, value = argv[2].split("=", 1)
            self.datasets[argv[3]].properties[key] = (value, "local")
            return Completed()
        if argv[:2] == ["zfs", "destroy"]:
            name = argv[-1]
            if name in self.snapshots:
                if any(dataset.origin == name for dataset in self.datasets.values()):
                    return Completed(1, stderr="snapshot has dependent clones")
                del self.snapshots[name]
                return Completed()
            children = [item for item in self.datasets if item.startswith(name + "/")]
            if children:
                return Completed(1, stderr="dataset has children")
            self.datasets.pop(name, None)
            return Completed()
        if argv[0] == "zpool" and argv[1] == "get":
            fields = argv[argv.index("-o") + 1].split(",")
            prop = argv[-2]
            value = self.bootfs if prop == "bootfs" else "-"
            if fields == ["value"]:
                return Completed(stdout=f"{value}\n")
            return Completed(stdout=f"rpool\t{prop}\t{value}\tlocal\n")
        if argv[:2] == ["zpool", "list"]:
            fields = argv[argv.index("-o") + 1].split(",")
            values = {
                "size": str(self.pool_size),
                "free": str(self.pool_free),
                "freeing": str(self.pool_freeing),
            }
            return Completed(stdout="\t".join(values[field] for field in fields) + "\n")
        if argv[:2] == ["zpool", "set"]:
            key, value = argv[2].split("=", 1)
            if key == "bootfs":
                self.bootfs = value
            return Completed()
        if argv[0] == "mount":
            source, raw_target = argv[-2:]
            target = Path(raw_target)
            self.mounts[target] = source
            self._materialize(source, target)
            return Completed()
        if argv[0] == "umount":
            mountpoint = Path(argv[-1])
            self.mounts.pop(mountpoint, None)
            for child in mountpoint.iterdir():
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            return Completed()
        return Completed(64, stderr=f"unsupported fake operation: {' '.join(argv)}")


def put_boot(root: Path, kernels: dict[str, tuple[bytes, bytes]]) -> None:
    boot = root / "boot"
    boot.mkdir(parents=True, exist_ok=True)
    for version, (kernel, initrd) in kernels.items():
        (boot / f"vmlinuz-{version}").write_bytes(kernel)
        (boot / f"initrd.img-{version}").write_bytes(initrd)
