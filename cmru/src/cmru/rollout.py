"""Project-local post-transaction installation and one-event rollout hooks.

This module only consumes retained bytes. It owns no host identity or transport.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Mapping, Sequence


INSTALLER_OVERRIDE = "CMRU_ROLLOUT_INSTALLER"
# Source-transform contract of the 2026-12-14 cockpit installer, version 1.
# The script has no asset-base option; these two exact assignments are its v1
# interface for feeding already-verified retained bytes to its pip workflow.
INSTALLER_SOURCE_CONTRACT_VERSION = "2026-12-14-v1"
INSTALLER_BASE_LINE = "base=https://github.com/volkb79-2/vbpub/releases/download"
INSTALLER_VENV_LINE = "venv_prefix=/opt/mdt/venv"
_DIGEST = re.compile(r"[0-9a-f]{64}")
_TARGET = re.compile(r"[A-Za-z0-9._-]+=(?:ok|fail):(released|internal)(?::[A-Za-z0-9._-]+)?")


class RolloutError(RuntimeError):
    """A configured rollout could not certify the requested installation."""


class LocalInstallError(RolloutError):
    """The local installer did not leave the exact requested version installed."""


@dataclass(frozen=True)
class RetainedArtifact:
    path: Path
    sha256: str
    version: str
    tag: str
    commit: str
    evidence_path: Path


def has_destinations(projects: Mapping[str, object], names: Sequence[str], boundary: str) -> bool:
    return any(
        getattr(projects[name], table, {}).get(boundary)
        for name in names for table in ("auto_install", "remote_rollout")
    )


def _digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def _retained_artifact(
    project: object, retained: Sequence[Path], coordinate: str, channel: str,
) -> RetainedArtifact:
    name = str(getattr(project, "name"))
    roots = [
        Path(path).absolute() for path in retained
        if Path(path).name == coordinate and Path(path).parent.name == "artifacts"
        and Path(path).parent.parent.name == name
    ]
    if len(roots) != 1:
        raise RolloutError(f"{name}: expected one retained artifact root for {coordinate}; found {len(roots)}")
    root = roots[0]
    if root.is_symlink() or not root.is_dir():
        raise RolloutError(f"{name}: retained artifact root is missing or unsafe: {root}")
    manifest_path = root / ("release.json" if channel == "released" else "build.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("project") != name:
        raise RolloutError(f"{name}: retained manifest project does not match: {manifest_path}")
    artifacts: list[tuple[Path, str]] = []
    accepts_wheel = "wheel" in getattr(project, "artifacts", ("wheel",))
    for artifact in manifest["artifacts"]:
        directory = artifact["directory"]
        if (not isinstance(directory, str) or directory in {".", ".."}
                or "\\" in directory or PurePosixPath(directory).name != directory):
            raise RolloutError(f"{name}: unsafe retained artifact directory {directory!r}")
        files = artifact["files"]
        for entry in files:
            relative = entry["path"]
            parts = PurePosixPath(relative).parts if isinstance(relative, str) else ()
            if not parts or ".." in parts or "\\" in relative or PurePosixPath(relative).is_absolute():
                raise RolloutError(f"{name}: unsafe retained artifact path {relative!r}")
            suffix_ok = relative.endswith(".whl") if accepts_wheel else relative.endswith(
                (".tar.xz", ".tar.gz", ".tgz", ".pyz")
            )
            if suffix_ok:
                artifacts.append((root / directory / relative, entry["sha256"]))
    if len(artifacts) != 1:
        raise RolloutError(f"{name}: expected exactly one retained artifact; found {len(artifacts)}")
    wheel, recorded_sha = artifacts[0]
    if wheel.is_symlink() or not wheel.is_file():
        raise RolloutError(f"{name}: retained artifact is missing or unsafe: {wheel}")
    if wheel.suffix == ".whl":
        parts = wheel.name.split("-")
        distribution = str(getattr(project, "scm_dist", None) or name)
        normalized = lambda value: re.sub(r"[-_.]+", "_", value).lower()
        if len(parts) < 5 or normalized(parts[0]) != normalized(distribution):
            raise RolloutError(f"{name}: retained wheel does not name the configured distribution: {wheel.name}")
        version = parts[1]
    elif channel == "released" and coordinate.startswith(f"{name}-v"):
        version = coordinate[len(name) + 2:]
    else:
        stem = wheel.name
        for suffix in (".tar.xz", ".tar.gz", ".tgz", ".pyz"):
            if stem.endswith(suffix):
                stem = stem[:-len(suffix)]
                break
        match = re.fullmatch(re.escape(name) + r"-v?(.+)", stem)
        if not match:
            raise RolloutError(f"{name}: cannot read version from retained artifact {wheel.name}")
        version = match.group(1)
    tag = f"{name}-v{version}"
    if channel == "released" and coordinate != tag:
        raise RolloutError(f"{name}: release result {coordinate!r} does not match retained wheel tag {tag!r}")
    actual = _digest(wheel)
    if not isinstance(recorded_sha, str) or not _DIGEST.fullmatch(recorded_sha) or actual != recorded_sha:
        raise RolloutError(
            f"{name}: retained artifact digest mismatch: manifest={recorded_sha} bytes={actual}"
        )
    commit = manifest.get("source_commit")
    if not isinstance(commit, str) or not commit:
        raise RolloutError(f"{name}: retained manifest has no source commit: {manifest_path}")
    evidence_path = root.parent.parent / "evidence" / "cmru-rollout" / f"{coordinate}.json"
    return RetainedArtifact(wheel, recorded_sha, version, tag, commit, evidence_path)


def _write_evidence(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".rollout-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _fallback_evidence_path(project: object, retained: Sequence[Path], coordinate: str) -> Path:
    name = str(getattr(project, "name"))
    filename = (
        coordinate if coordinate not in {"", ".", ".."} and re.fullmatch(r"[A-Za-z0-9._+-]+", coordinate)
        else "invalid-" + hashlib.sha256(coordinate.encode("utf-8")).hexdigest()[:16]
    )
    for path in retained:
        candidate = Path(path).absolute()
        if candidate.name != coordinate:
            continue
        if candidate.parent.name in {"artifacts", "logs"} and candidate.parent.parent.name == name:
            return candidate.parent.parent / "evidence/cmru-rollout" / f"{filename}.json"
        if candidate.parent.name in {"cmru-release"} and candidate.parent.parent.parent.name == name:
            return candidate.parent.parent.parent / "evidence/cmru-rollout" / f"{filename}.json"
    return Path(getattr(project, "project_root")).absolute() / "evidence/cmru-rollout" / f"{filename}.json"


def _installed_version(venv: Path, distribution: str) -> str:
    python = venv / "bin/python"
    if not python.is_file() or not os.access(python, os.X_OK):
        raise LocalInstallError(f"target venv has no executable Python: {python}")
    script = (
        "import importlib.metadata as m,sys\n"
        "try: print(m.version(sys.argv[1]))\n"
        "except m.PackageNotFoundError: print('')\n"
    )
    result = subprocess.run(
        [str(python), "-I", "-c", script, distribution],
        capture_output=True, text=True, check=False,
    )
    if result.returncode:
        raise LocalInstallError(f"target venv version probe failed: {python}: {result.stderr.strip()}")
    return result.stdout.strip()


def _resolve_installer() -> Path:
    configured = os.environ.get(INSTALLER_OVERRIDE)
    if configured:
        candidate = Path(configured)
        if not candidate.is_absolute():
            raise LocalInstallError(f"{INSTALLER_OVERRIDE} must name an absolute executable file: {configured}")
    else:
        found = shutil.which("rollout-cockpit-tools.sh")
        if not found:
            raise LocalInstallError(
                "rollout-cockpit-tools.sh is not on PATH; set "
                f"{INSTALLER_OVERRIDE} to its absolute executable path"
            )
        candidate = Path(found).absolute()
    if not candidate.is_file() or not os.access(candidate, os.X_OK):
        raise LocalInstallError(
            f"installer is missing or not executable: {candidate}; set "
            f"{INSTALLER_OVERRIDE} to an absolute executable file"
        )
    return candidate


def _install_local(destination: str, project: object, wheel: RetainedArtifact) -> str:
    venv = Path(destination.removeprefix("venv:"))
    distribution = str(getattr(project, "scm_dist", None) or project.name)
    if _installed_version(venv, distribution) == wheel.version:
        return "already current"
    installer = _resolve_installer()
    expected_name = f"{re.sub(r'[-_.]+', '_', distribution)}-{wheel.version}-py3-none-any.whl"
    if wheel.path.name != expected_name:
        raise LocalInstallError(
            f"{project.name}: installer expects {expected_name}, retained {wheel.path.name}"
        )
    # The shipped cockpit installer owns the pip flags and the digest check.
    # Point an ephemeral copy at the verified retained bytes so internal builds
    # work before publication and a released install uses the exact same bytes.
    with tempfile.TemporaryDirectory(prefix="cmru-local-rollout-") as temporary:
        stage = Path(temporary)
        assets = stage / "assets" / wheel.tag
        assets.mkdir(parents=True)
        shutil.copy2(wheel.path, assets / wheel.path.name)
        (assets / (wheel.path.name + ".sha256")).write_text(
            f"{wheel.sha256}  {wheel.path.name}\n", encoding="utf-8",
        )
        source = installer.read_text(encoding="utf-8")
        lines = source.splitlines(keepends=True)
        base_line = INSTALLER_BASE_LINE + "\n"
        venv_line = INSTALLER_VENV_LINE + "\n"
        if lines.count(base_line) != 1 or lines.count(venv_line) != 1:
            raise LocalInstallError(
                f"{project.name}: installer source contract {INSTALLER_SOURCE_CONTRACT_VERSION} "
                f"changed: {installer}"
            )
        staged_script = stage / "rollout-cockpit-tools.sh"
        staged_script.write_text("".join(
            f"base={shlex.quote(f'file://{stage}/assets')}\n" if line == base_line
            else f"venv_prefix={shlex.quote(str(venv))}\n" if line == venv_line
            else line for line in lines
        ), encoding="utf-8")
        staged_script.chmod(0o700)
        result = subprocess.run(
            [str(staged_script), "--tag", wheel.tag],
            capture_output=True, text=True, check=False,
        )
    if result.returncode:
        raise LocalInstallError(
            f"{project.name}: {destination}: installer exit {result.returncode}: "
            f"{result.stderr[-2000:].strip()}"
        )
    actual = _installed_version(venv, distribution)
    if actual != wheel.version:
        raise LocalInstallError(
            f"{project.name}: {destination}: installed version {actual or '<absent>'} "
            f"does not equal {wheel.version} after installer exit 0"
        )
    return "installed and verified"


def _invoke_hook(destination: str, project: object, wheel: RetainedArtifact, channel: str) -> dict:
    hook = Path(destination.removeprefix("dc-rollout:"))
    if not hook.is_file() or not os.access(hook, os.X_OK):
        return {"status": "DEGRADED", "exit_status": None, "targets": None,
                "stderr_tail": f"{project.name}: hook missing or not executable: {hook}"}
    argv = [
        str(hook), "--artifact", str(wheel.path), "--sha256", wheel.sha256,
        "--name", project.name, "--version", wheel.version, "--channel", channel,
    ]
    if channel == "released":
        argv.extend(("--tag", wheel.tag))
    argv.extend(("--evidence", str(wheel.evidence_path)))
    try:
        result = subprocess.run(argv, capture_output=True, text=True, check=False)
    except OSError as exc:
        return {"status": "DEGRADED", "exit_status": None, "targets": None,
                "stderr_tail": str(exc), "argv": argv}
    lines = result.stdout.splitlines()
    targets = lines[-1] if lines and lines[-1].startswith("ROLLOUT-TARGETS: ") else None
    entries = targets.removeprefix("ROLLOUT-TARGETS: ").split() if targets else []
    valid = bool(entries) and all(
        (match := _TARGET.fullmatch(entry)) is not None and match.group(1) == channel
        for entry in entries
    )
    failed = any("=fail:" in entry for entry in entries)
    return {
        "status": "ok" if result.returncode == 0 and valid and not failed else "DEGRADED",
        "exit_status": result.returncode,
        "targets": targets,
        "stderr_tail": result.stderr[-2000:].strip(),
        "argv": argv,
    }


def run_post_transaction(
    projects: Mapping[str, object], names: Sequence[str], retained: Sequence[Path],
    coordinates: Mapping[str, str], *, channel: str, commit: str,
) -> list[dict]:
    """Run configured destinations after retention; return reportable outcomes.

    The build or published release already stands. External install failures are
    recorded as DEGRADED and never convert that transaction into a retryable one.
    """
    boundary = "after_release" if channel == "released" else "after_build"
    outcomes: list[dict] = []
    for name in names:
        project = projects[name]
        local = getattr(project, "auto_install", {}).get(boundary, ())
        remote = getattr(project, "remote_rollout", {}).get(boundary, ())
        if not local and not remote:
            continue
        coordinate = coordinates.get(name, "")
        try:
            wheel = _retained_artifact(project, retained, coordinate, channel)
            if channel == "internal" and commit and wheel.commit != commit:
                raise RolloutError(
                    f"{name}: retained source commit {wheel.commit} differs from build source {commit}"
                )
        except (OSError, ValueError, KeyError, TypeError, RolloutError) as exc:
            outcome = {"name": name, "status": "DEGRADED", "error": str(exc)}
            fallback = _fallback_evidence_path(project, retained, coordinate)
            try:
                _write_evidence(fallback, {
                    "schema_version": 1, "name": name, "channel": channel,
                    "tag": coordinate if channel == "released" else None,
                    "commit": commit, "status": "DEGRADED", "error": str(exc),
                })
                outcome["evidence"] = str(fallback)
            except OSError as write_error:
                outcome["error"] += f"; could not write evidence {fallback}: {write_error}"
            outcomes.append(outcome)
            continue
        evidence = {
            "schema_version": 1, "name": name, "version": wheel.version,
            "sha256": wheel.sha256, "artifact_path": str(wheel.path),
            "channel": channel, "tag": wheel.tag if channel == "released" else None,
            "commit": wheel.commit, "local": None, "remote": None,
        }
        outcome = {"name": name, "status": "ok", "evidence": str(wheel.evidence_path)}
        if local:
            try:
                evidence["local"] = {"destination": local[0], "status": _install_local(local[0], project, wheel)}
            except (OSError, subprocess.SubprocessError, RolloutError) as exc:
                evidence["local"] = {"destination": local[0], "status": "DEGRADED", "error": str(exc)}
                outcome.update(status="DEGRADED", error=str(exc))
            if evidence["local"]["status"] != "already current" or remote:
                try:
                    _write_evidence(wheel.evidence_path, evidence)
                except OSError as exc:
                    outcome.update(status="DEGRADED", error=f"could not write evidence {wheel.evidence_path}: {exc}")
                    outcomes.append(outcome)
                    continue
            elif not remote:
                outcome.update(status="already current")
                outcome.pop("evidence")
        if remote:
            try:
                _write_evidence(wheel.evidence_path, evidence)
            except OSError as exc:
                outcome.update(status="DEGRADED", error=f"could not write evidence {wheel.evidence_path}: {exc}")
                outcomes.append(outcome)
                continue
            evidence["remote"] = _invoke_hook(remote[0], project, wheel, channel)
            try:
                _write_evidence(wheel.evidence_path, evidence)
            except OSError as exc:
                outcome.update(status="DEGRADED", error=f"could not update evidence {wheel.evidence_path}: {exc}")
            if evidence["remote"]["status"] == "DEGRADED":
                remote_error = (
                    f"hook {remote[0]} exit {evidence['remote']['exit_status']}; "
                    f"targets: {evidence['remote']['targets'] or '<missing>'}; "
                    f"stderr: {evidence['remote']['stderr_tail']}"
                )
                outcome.update(status="DEGRADED", error="; ".join(filter(None, (outcome.get("error"), remote_error))))
        outcomes.append(outcome)
    return outcomes
