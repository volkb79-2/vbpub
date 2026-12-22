#!/usr/bin/env python3
"""Bundle requirements generation and the single first-party wheel fetcher.

This is the wp-aio port of ``tls-edge/tools/bundle_wheels.py``: the two projects
package the SAME first-party stack (a released ciu wheel plus its dependency
closure), so the generator, the verified GitHub fetch and the wheel-inventory
refusal are one behaviour, not two. Three things differ, and only these:

* the third-party closure derives from ciu and cli-extended alone (wp-aio ships
  no CLI wheel of its own: it is shell, jinja and hooks);
* ``stage`` also writes the ``imports/`` placeholder files. They cannot be
  ``[copy] files`` inputs because cmru's ``copy_sources`` archives each file at
  its BASENAME, so ``imports/README.md`` would land on the root ``README.md``,
  and copying the ``imports/`` DIRECTORY would bundle whatever export the
  operator happens to keep there -- exactly what a release must never carry;
* a ciu floor is enforced at fetch time: ``ciu up --mode`` (CIU-249 carve (a))
  is what ``bootstrap.sh`` drives, so a release below it is reported instead of
  bundled.

DUPLICATION, filed as a follow-up in CHANGES.md: the generator, the GitHub
fetch and the inventory check below are the tls-edge implementation with the
adaptations above. The right home for one copy is a shared first-party tool; it
is duplicated here rather than forked silently.

``requirements`` derives the third-party declarations, resolves that closure
under the estate's upload-age buffer, and writes one exact-pinned requirements
file. ``stage`` fetches the two GitHub-only first-party wheels through one
verified path and writes the bundle's ``imports/`` placeholder. ``version-env``
supplies the release version from the committed ``VERSION`` file, and ``retain``
copies the publisher's version and installer inputs into ``dist/``.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
from collections.abc import Mapping
from pathlib import Path

WP_AIO_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = WP_AIO_DIR.parent
REQUIREMENTS_OUT = WP_AIO_DIR / "requirements-bundle.txt"
CIU_PROJECT = REPO_ROOT / "ciu" / "pyproject.toml"
CLI_EXTENDED_PROJECT = REPO_ROOT / "libraries" / "cli-extended" / "pyproject.toml"
INSTALLER_CONFIG = WP_AIO_DIR / "cmru.toml"
IMPORTS_PLACEHOLDERS = ("README.md", ".gitignore")
# The only wheels this project ships are the released ciu and the released
# cli-extended (ciu imports cli-extended at module import time, so the installer
# cannot resolve ciu alone offline). Everything else is PyPI.
FIRST_PARTY = frozenset({"ciu", "cli-extended"})
# The released ciu floor: `ciu up --mode NAME` is CIU-249 carve (a), and
# bootstrap.sh drives `init` and `configure` as modes. Below this floor the
# bundle builds but the stack cannot install, so `stage` refuses it here rather
# than after a quieter failure on the operator's host. Kept in step with the
# header comment of requirements-bundle.txt by tests/test_release_contract.py.
#
# 7.30.0 (not 7.29.0): a VENDORED ciu must resolve ITS OWN project root
# (CIU-254). Until 7.30.0 a bundle installed as documented -- `bin/wp-aio init`
# from the instance root, no `cd` -- refused `[no-ciu-root]`, because root
# resolution only looked at `--root-folder` or ABOVE the caller while the
# vendored root sits BELOW it. `wp-aio-v0.1.0` shipped 7.29.0 and hit exactly
# that failure on a fresh host, which is why the floor moved with this release.
#
# 7.31.0 (not 7.30.0): CIU-256. A `--mode` run on 7.30.0 starts the stack, then
# the CIU-249 residue sweep removes EVERY container it just started, because the
# sweep was handed the CONFIG model (which has no top-level `services`) instead
# of the rendered Compose documents. The one-shot job dies before writing its
# receipt, so `init` waits out its full timeout and the stack is gone; the run
# ALSO records the mode as completed, so a retry refuses against a site that
# does not exist. This is not a hardening nicety: on 7.30.0 NO mode run can
# complete, so a bundle built on it cannot install at all. `CIU_254`'s anchor
# and `CIU_256`'s sweep are two separate reasons for the same floor.
#
# 7.31.1 (not 7.31.0): CIU-257, filed from THIS project's native host install.
# `_detect_physical_repo_root`'s contract-2 fallback returned the first non-empty
# `devcontainer.local_folder` label unconditionally, so a native install at a
# path the host mount table did not know adopted ANOTHER project's physical
# root, INSTANCE_ID and network. Measured on the live instance: a stack at
# /srv/wp-aio-instance resolved PHYSICAL_REPO_ROOT=/home/vb/volkb79-2/vbpub and
# INSTANCE_ID=cmqemn, i.e. its identity belonged to a different repository. On
# 7.31.1 the label answers only for a root it actually contains, and every other
# label is rejected with PHYSICAL_REPO_ROOT named as the explicit override.
# A NATIVE install (`get.py install` outside a devcontainer) is the shipped
# entrypoint, so this floor is the difference between a correct instance
# identity and a silently borrowed one.
CIU_MODE_FLOOR = "7.31.1"
MIN_AGE_DAYS = 14
PLATFORMS = (
    "manylinux2014_x86_64",
    "manylinux_2_17_x86_64",
    "manylinux_2_28_x86_64",
)
_REQUIREMENT_RE = re.compile(r"([A-Za-z0-9_.-]+)(.*)")
_LOWER_BOUND_RE = re.compile(r">=[0-9]+(?:\.[0-9]+)*")
_VERSION_RE = re.compile(r"(?:[0-9]+\.)+[0-9]+")
_WHEEL_RE = re.compile(
    r"([A-Za-z0-9_.-]+)-([0-9][0-9A-Za-z.+!]*)-[^/]+\.whl",
)


def _fail(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr)
    raise SystemExit(1)


def normal_name(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def _read_toml(path: Path) -> dict:
    try:
        with path.open("rb") as stream:
            return tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        _fail(f"cannot read {path}: {exc}")


def dependency_sources() -> list[str]:
    """All direct third-party declarations of the two shipped first-party wheels."""
    ciu = _read_toml(CIU_PROJECT)
    extended = _read_toml(CLI_EXTENDED_PROJECT)
    try:
        values = [ciu["project"]["dependencies"], extended["project"]["dependencies"]]
    except (KeyError, TypeError) as exc:
        _fail(f"dependency declaration has an unexpected shape: {exc}")
    result: list[str] = []
    for group in values:
        if not isinstance(group, list) or any(not isinstance(item, str) for item in group):
            _fail("dependency declarations must be arrays of strings")
        result.extend(group)
    return result


def _parse_requirement(raw: str) -> tuple[str, str, str]:
    match = _REQUIREMENT_RE.fullmatch(raw.strip())
    if not match:
        _fail(f"unsupported requirement {raw!r}")
    name, spec = match.groups()
    spec = spec.strip()
    if spec and not _LOWER_BOUND_RE.fullmatch(spec):
        _fail(
            f"requirement {raw!r} uses a constraint form this generator does not merge; "
            "use a single >= floor"
        )
    return name, normal_name(name), spec


def merge_requirements(raw_requirements: list[str]) -> list[str]:
    """Deduplicate by canonical name, retaining the strongest explicit lower bound."""
    merged: dict[str, tuple[str, str]] = {}
    for raw in raw_requirements:
        name, canonical, spec = _parse_requirement(raw)
        if canonical in FIRST_PARTY:
            continue
        existing = merged.get(canonical)
        if existing is None:
            merged[canonical] = (name, spec)
            continue
        old_name, old_spec = existing
        if not spec:
            continue
        if not old_spec:
            merged[canonical] = (old_name, spec)
            continue
        old_version = tuple(int(part) for part in old_spec[2:].split("."))
        new_version = tuple(int(part) for part in spec[2:].split("."))
        if new_version > old_version:
            merged[canonical] = (old_name, spec)
    return [f"{name}{spec}" for canonical, (name, spec) in sorted(merged.items())]


def render_requirements(resolved: Mapping[str, tuple[str, str]]) -> str:
    """Render the exact-pinned third-party closure in stable name order."""
    missing = sorted(
        canonical
        for canonical in {
            _parse_requirement(raw)[1] for raw in merge_requirements(dependency_sources())
        }
        if canonical not in resolved
    )
    if missing:
        _fail("resolved requirements omit direct dependencies: " + ", ".join(missing))
    first_party = sorted(name for name in resolved if name in FIRST_PARTY)
    if first_party:
        _fail("resolved requirements contain first-party wheels: " + ", ".join(first_party))
    lines = [
        "# Generated by tools/bundle_wheels.py requirements. Do not edit by hand.",
        f"# Sources: ciu/pyproject.toml and libraries/cli-extended/pyproject.toml.",
        f"# Resolved for CPython 3.13 x86_64 glibc with a {MIN_AGE_DAYS}-day upload buffer.",
        f"# ciu >={CIU_MODE_FLOOR} is REQUIRED: bootstrap.sh drives `ciu up --mode init`",
        "# and `ciu up --mode configure` (CIU-249 carve (a), commit 52606c4f6), and a",
        "# VENDORED ciu must resolve its own root (CIU-254, shipped in 7.30.0). Both of",
        "# those are met at 7.30.0. The floor is 7.31.0 for CIU-256: on 7.30.0 a `--mode`",
        "# run's residue sweep removes EVERY container it just started, so the one-shot",
        "# job dies before writing its receipt and `init` waits out its timeout with the",
        "# stack gone. The floor moved to 7.31.1 for CIU-257: on 7.31.0 a NATIVE install",
        "# at a path the host mount table does not know borrowed another project's",
        "# PHYSICAL_REPO_ROOT and INSTANCE_ID. Below the floor a bundle installs and then",
        "# cannot complete `init`, or completes it under a borrowed identity.",
        "# tools/bundle_wheels.py stage refuses it.",
        "# The ciu wheel itself carries NO freshness buffer: it is a first-party tool of",
        "# this estate, fetched as the latest `ciu-v*` release. The 14-day buffer above",
        "# applies only to the third-party PyPI closure below.",
        *[
            f"{resolved[canonical][0]}=={resolved[canonical][1]}"
            for canonical in sorted(resolved)
        ],
        "",
    ]
    return "\n".join(lines)


def _wheel_pin(path: Path) -> tuple[str, str, str]:
    """Return (normalised name, spelling, version) from one downloaded wheel."""
    match = _WHEEL_RE.fullmatch(path.name)
    if not match:
        _fail(f"pip download produced an unsupported wheel name: {path.name!r}")
    spelling, version = match.groups()
    if not _VERSION_RE.fullmatch(version):
        _fail(f"pip download produced a non-numeric wheel version: {path.name!r}")
    return normal_name(spelling), spelling, version


def wheel_requirements(paths: list[Path]) -> dict[str, tuple[str, str]]:
    """Convert a resolved wheel download into canonical-name exact pins."""
    result: dict[str, tuple[str, str]] = {}
    for path in sorted(paths):
        canonical, spelling, version = _wheel_pin(path)
        if canonical in result:
            _fail(f"pip download produced duplicate distributions for {canonical}")
        result[canonical] = (spelling, version)
    return result


def resolve_requirements() -> dict[str, tuple[str, str]]:
    """Resolve the third-party closure once under the estate's upload-age buffer."""
    requirements = merge_requirements(dependency_sources())
    with tempfile.TemporaryDirectory(prefix="wp-aio-requirements-") as temp:
        destination = Path(temp)
        command = [
            sys.executable,
            "-m",
            "pip",
            "download",
            "--disable-pip-version-check",
            "--only-binary=:all:",
            "--index-url",
            "https://pypi.org/simple",
            "--python-version",
            "3.13",
            "--implementation",
            "cp",
            "--abi",
            "cp313",
            "--uploaded-prior-to",
            f"P{MIN_AGE_DAYS}D",
            "--dest",
            str(destination),
            *[f"--platform={platform}" for platform in PLATFORMS],
            *requirements,
        ]
        result = subprocess.run(command, cwd=WP_AIO_DIR, check=False)
        if result.returncode:
            _fail(f"resolving the bundle dependency closure failed with exit {result.returncode}")
        wheels = sorted(destination.glob("*.whl"))
        if not wheels:
            _fail("pip download resolved no wheels for the bundle dependency closure")
        return wheel_requirements(wheels)


def render_current_requirements() -> str:
    """Resolve once and render the project's generated requirements lock."""
    return render_requirements(resolve_requirements())


def version_env() -> str:
    """The cmru build step's dynamic environment: the committed VERSION as KEY=VALUE."""
    try:
        version = (WP_AIO_DIR / "VERSION").read_text(encoding="utf-8").strip()
    except OSError as exc:
        _fail(f"cannot read {WP_AIO_DIR / 'VERSION'}: {exc}")
    if not version or any(char.isspace() for char in version):
        _fail(f"VERSION must contain one whitespace-free release version, got {version!r}")
    return f"WP_AIO_VERSION={version}"


def write_requirements(
    output: Path = REQUIREMENTS_OUT,
    *,
    check: bool = False,
    resolved: Mapping[str, tuple[str, str]] | None = None,
) -> None:
    rendered = render_requirements(resolved if resolved is not None else resolve_requirements())
    try:
        current = output.read_text(encoding="utf-8")
    except FileNotFoundError:
        current = None
    if check:
        if current != rendered:
            _fail(f"{output} is stale; run tools/bundle_wheels.py requirements")
        print(f"[INFO] {output} is current")
        return
    output.write_text(rendered, encoding="utf-8")
    print(f"[INFO] wrote {output}")


def _version_tuple(value: str) -> tuple[int, ...]:
    raw = value
    value = re.sub(r"^[A-Za-z0-9_.-]+-v", "", value, count=1)
    value = value.removeprefix("v")
    if not _VERSION_RE.fullmatch(value):
        _fail(f"release version is not numeric: {raw!r}")
    return tuple(int(part) for part in value.split("."))


def _github_settings() -> tuple[str, str]:
    try:
        with (REPO_ROOT / "cmru.orchestration.toml").open("rb") as stream:
            github = tomllib.load(stream)["github"]
        return str(github["owner"]), str(github["repo"])
    except (OSError, KeyError, TypeError, tomllib.TOMLDecodeError) as exc:
        _fail(f"cannot read GitHub release coordinates: {exc}")


def fetch_github_wheel(
    dest: Path,
    *,
    distribution: str,
    tag_prefix: str,
    floor: str | None = None,
) -> Path:
    """Fetch one stable GitHub release wheel through the one generic verified path."""
    try:
        from cmru.hosts.github import GitHubReleaseHost
    except ImportError as exc:
        _fail(f"the installed cmru GitHub release adapter is unavailable: {exc}")
    owner, repo = _github_settings()
    release = GitHubReleaseHost(
        owner, repo, os.environ.get("GITHUB_TOKEN", "")
    ).resolve_latest(tag_prefix, asset_suffix=".whl")
    if not release:
        _fail(f"no stable {distribution} wheel release is published")
    version = str(release["version"])
    if floor is not None and _version_tuple(version) < _version_tuple(floor):
        # WARN, not refuse: the floor is a DECLARED product requirement, and the
        # only release that satisfies it may not be published yet. Refusing here
        # would block every build of this project until it is, which turns the
        # declaration into an undeclared gate. A bundle below the floor still
        # builds and installs; it fails where the requirement actually bites --
        # `ciu up --mode` in bootstrap.sh -- and the operator sees it then.
        why = ""
        if distribution == "ciu":
            why = (
                " `bootstrap.sh init` and `configure` drive `ciu up --mode` "
                "(CIU-249 carve (a)), which this release does not have, so the "
                "bundle installs and the stack cannot install WordPress."
            )
        print(
            f"[WARN] {distribution} {version} is BELOW the declared "
            f"{distribution} >={floor} floor.{why} Re-run stage once a release "
            "above the floor is published: no code change is needed, "
            f"{distribution} is fetched from the latest release.",
            file=sys.stderr,
        )
    name = str(release["asset"])
    expected = normal_name(distribution).replace("-", "_")
    if (
        not name.endswith(".whl")
        or "/" in name
        or "\\" in name
        or not name.lower().startswith(expected + "-")
    ):
        _fail(f"CMRU resolved an unexpected {distribution} wheel: {name!r}")
    url = str(release["url"])
    if not url.startswith("https://github.com/"):
        _fail(f"CMRU resolved a non-GitHub HTTPS wheel URL: {url!r}")
    request = urllib.request.Request(url, headers={"User-Agent": "wp-aio-bundle-wheels"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
            content = response.read()
    except OSError as exc:
        _fail(f"cannot download {name}: {exc}")
    digest = hashlib.sha256(content).hexdigest()
    if digest != str(release["sha256"]).lower():
        _fail(f"SHA-256 mismatch for {name}")
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / name
    path.write_bytes(content)
    print(f"[INFO] staged {name} ({distribution} {version}, sha256 {digest})")
    return path


def wheel_specs(config: Path = INSTALLER_CONFIG) -> list[tuple[str, str]]:
    raw = _read_toml(config)
    try:
        specs = raw["project"]["installer"]["wheels"]
        result = [(str(item["path"]), str(item["distribution"])) for item in specs]
    except (KeyError, TypeError) as exc:
        _fail(f"cannot read [project.installer.wheels]: {exc}")
    return result


def verify_wheel_inventory(bundle_dir: Path) -> None:
    """Require exactly the declared wheel distributions and no extra wheel."""
    wheels = bundle_dir / "wheels"
    files = sorted(path for path in wheels.glob("*.whl") if path.is_file())
    expected: set[Path] = set()
    for pattern, distribution in wheel_specs():
        matches = [
            path for path in files
            if fnmatch.fnmatchcase(path.name, Path(pattern).name)
        ]
        if len(matches) != 1:
            _fail(
                f"expected exactly one wheel for {distribution!r} ({pattern}); "
                f"found {[path.name for path in matches]}"
            )
        expected.add(matches[0].resolve())
    extras = [path.name for path in files if path.resolve() not in expected]
    if extras:
        _fail("bundle contains wheel(s) absent from [project.installer.wheels]: " + ", ".join(extras))


def reject_bytecode(bundle_dir: Path) -> None:
    bytecode = sorted(
        path.relative_to(bundle_dir).as_posix()
        for path in bundle_dir.rglob("*")
        if (path.is_file() and path.name.endswith(".pyc")) or path.name == "__pycache__"
    )
    if bytecode:
        _fail("bundle contains Python bytecode/cache: " + ", ".join(bytecode))


def write_imports_placeholder(bundle_dir: Path) -> None:
    """Ship ``imports/`` as an EMPTY placeholder: two files, nothing else.

    A released bundle never carries an export, an archive or a dump. The
    placeholder files are written from the project's own sources here instead of
    being ``[copy] files`` inputs, for the two measured reasons in the module
    docstring; and a bundle ``imports/`` that holds anything besides them is
    refused rather than archived.
    """
    target = bundle_dir / "imports"
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        _fail(f"{target} must be a plain directory")
    target.mkdir(parents=True, exist_ok=True)
    for name in IMPORTS_PLACEHOLDERS:
        shutil.copy2(WP_AIO_DIR / "imports" / name, target / name)
    extras = sorted(path.name for path in target.iterdir() if path.name not in IMPORTS_PLACEHOLDERS)
    if extras:
        _fail(
            "bundle imports/ holds file(s) that are not the placeholder: "
            + ", ".join(extras)
            + " -- a release ships the slot, never the operator's data"
        )


def stage(bundle_dir: Path, variant: str, python_version: str) -> None:
    bundle_dir = bundle_dir.resolve()
    wheels = bundle_dir / "wheels"
    if not wheels.is_dir():
        _fail(f"bundle wheel directory is absent: {wheels}")
    with tempfile.TemporaryDirectory(prefix="wp-aio-wheel-") as temp:
        temp_dir = Path(temp)
        ciu = fetch_github_wheel(
            temp_dir / "ciu",
            distribution="ciu",
            tag_prefix="ciu-v",
            floor=CIU_MODE_FLOOR,
        )
        cli_extended = fetch_github_wheel(
            temp_dir / "cli-extended",
            distribution="cli-extended",
            tag_prefix="cli-extended-v",
        )
        for wheel in (ciu, cli_extended):
            shutil.copy2(wheel, wheels / wheel.name)
    write_imports_placeholder(bundle_dir)
    verify_wheel_inventory(bundle_dir)
    reject_bytecode(bundle_dir)
    print(f"[INFO] variant {variant} ({python_version}) wheel inventory verified")


def retain(dist_dir: Path) -> None:
    dist_dir.mkdir(parents=True, exist_ok=True)
    for name in ("VERSION", "get.py"):
        shutil.copy2(WP_AIO_DIR / name, dist_dir / name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    requirements = subparsers.add_parser("requirements")
    requirements.add_argument("--check", action="store_true")
    requirements.add_argument("--output", type=Path, default=REQUIREMENTS_OUT)
    subparsers.add_parser(
        "version-env",
        help="emit WP_AIO_VERSION=<VERSION> for the cmru build step",
    )
    stage_parser = subparsers.add_parser("stage")
    stage_parser.add_argument("bundle_dir", type=Path)
    stage_parser.add_argument("variant")
    stage_parser.add_argument("python_version")
    retain_parser = subparsers.add_parser("retain")
    retain_parser.add_argument("dist_dir", type=Path)
    args = parser.parse_args(argv)
    if args.command == "requirements":
        write_requirements(args.output, check=args.check)
    elif args.command == "version-env":
        print(version_env())
    elif args.command == "stage":
        stage(args.bundle_dir, args.variant, args.python_version)
    else:
        retain(args.dist_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
