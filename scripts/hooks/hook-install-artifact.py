#!/usr/bin/env python3
"""Fan one CMRU rollout event out through hx.sh into cockpit containers.

Only the docker exec command runs on the bare host. The released channel pulls
public bytes in the cockpit; the internal channel pushes artifact bytes over
hx.sh's stdin into docker exec -i. Remote commands use shlex.join throughout.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path


CONFIG = Path(__file__).with_suffix(".toml")


def _source_root() -> Path:
    configured = os.environ.get("HOOK_ROLLOUT_SOURCE_ROOT")
    origin = Path(configured) if configured else Path.cwd()
    if configured and not origin.is_absolute():
        raise ValueError("HOOK_ROLLOUT_SOURCE_ROOT must be absolute")
    candidates = (origin,) if configured else (origin, *origin.parents)
    for candidate in candidates:
        if (candidate / "scripts/controller/hx.sh").is_file() and (
            candidate / "mdt-cockpit/scripts/rollout-cockpit-tools.sh"
        ).is_file():
            return candidate
    raise ValueError(
        f"cannot find hx.sh and rollout-cockpit-tools.sh from {origin}; "
        "set HOOK_ROLLOUT_SOURCE_ROOT to the vbpub checkout"
    )

REMOTE_INTERNAL = r'''set -euo pipefail
wheel=$1 expected=$2 version=$3 name=$4
python=/opt/mdt/venv/bin/python
tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT
cat > "$tmpdir/$wheel"
actual=$(sha256sum "$tmpdir/$wheel" | awk '{print $1}')
if [[ "$actual" != "$expected" ]]; then
  printf 'ROLLOUT-ERROR: digest-mismatch expected=%s actual=%s\n' "$expected" "$actual" >&2
  exit 44
fi
current=$("$python" - "$name" <<'PY'
import importlib.metadata as m, sys
try: print(m.version(sys.argv[1]))
except m.PackageNotFoundError: print("")
PY
)
if [[ "$current" == "$version" ]]; then
  echo 'already current'
  exit 0
fi
"$python" -m pip install --disable-pip-version-check --no-index --no-deps "$tmpdir/$wheel"
installed=$("$python" - "$name" <<'PY'
import importlib.metadata as m, sys
try: print(m.version(sys.argv[1]))
except m.PackageNotFoundError: print("")
PY
)
if [[ "$installed" != "$version" ]]; then
  printf 'ROLLOUT-ERROR: version-mismatch expected=%s actual=%s\n' "$version" "$installed" >&2
  exit 45
fi
echo 'installed and verified'
'''

REMOTE_RELEASED = r'''set -euo pipefail
wheel=$1 expected=$2 version=$3 name=$4 tag=$5 base=$6 installer_b64=$7
python=/opt/mdt/venv/bin/python
current=$("$python" - "$name" <<'PY'
import importlib.metadata as m, sys
try: print(m.version(sys.argv[1]))
except m.PackageNotFoundError: print("")
PY
)
if [[ "$current" == "$version" ]]; then
  echo 'already current'
  exit 0
fi
tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT
curl -fsSL -o "$tmpdir/$wheel" "$base/$tag/$wheel"
curl -fsSL -o "$tmpdir/$wheel.sha256" "$base/$tag/$wheel.sha256"
actual=$(sha256sum "$tmpdir/$wheel" | awk '{print $1}')
sidecar=$(awk '{print $1}' "$tmpdir/$wheel.sha256")
if [[ "$actual" != "$expected" || "$sidecar" != "$expected" ]]; then
  printf 'ROLLOUT-ERROR: digest-mismatch expected=%s actual=%s sidecar=%s\n' "$expected" "$actual" "$sidecar" >&2
  exit 44
fi
printf '%s' "$installer_b64" | base64 -d > "$tmpdir/rollout-cockpit-tools.sh"
chmod 700 "$tmpdir/rollout-cockpit-tools.sh"
# Feed the installer the exact, preverified HTTPS bytes via a private file URL.
# Its shipped implementation owns the pip flags and still checks the sidecar.
mkdir -p "$tmpdir/verified/$tag"
cp "$tmpdir/$wheel" "$tmpdir/$wheel.sha256" "$tmpdir/verified/$tag/"
sed -i "s#^base=https://github.com/volkb79-2/vbpub/releases/download\$#base=file://$tmpdir/verified#" "$tmpdir/rollout-cockpit-tools.sh"
grep -Fx "base=file://$tmpdir/verified" "$tmpdir/rollout-cockpit-tools.sh" >/dev/null || {
  echo 'ROLLOUT-ERROR: shipped-installer-source-changed' >&2
  exit 46
}
"$tmpdir/rollout-cockpit-tools.sh" --tag "$tag"
installed=$("$python" - "$name" <<'PY'
import importlib.metadata as m, sys
try: print(m.version(sys.argv[1]))
except m.PackageNotFoundError: print("")
PY
)
if [[ "$installed" != "$version" ]]; then
  printf 'ROLLOUT-ERROR: version-mismatch expected=%s actual=%s\n' "$version" "$installed" >&2
  exit 45
fi
echo 'installed and verified'
'''


def _arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--channel", required=True, choices=("released", "internal"))
    parser.add_argument("--tag")
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true", help="validate and show targets without contacting hosts")
    args = parser.parse_args(argv)
    if not args.artifact.is_absolute() or not args.artifact.is_file():
        parser.error(f"artifact must be an existing absolute file: {args.artifact}")
    if not args.evidence.is_absolute() or not args.evidence.is_file():
        parser.error(f"evidence must be an existing absolute file: {args.evidence}")
    if not re.fullmatch(r"[0-9a-f]{64}", args.sha256):
        parser.error("--sha256 must be 64 lowercase hex characters")
    if not re.fullmatch(r"[a-z][a-z0-9-]*", args.name):
        parser.error("--name must be a lowercase project name")
    if not re.fullmatch(r"[A-Za-z0-9._+]+", args.version):
        parser.error("--version contains unsupported characters")
    if not re.fullmatch(r"[A-Za-z0-9_.+-]+\.whl", args.artifact.name):
        parser.error("artifact must have a safe wheel basename")
    if args.channel == "released" and args.tag != f"{args.name}-v{args.version}":
        parser.error("released channel requires --tag <name>-v<version>")
    if args.channel == "internal" and args.tag is not None:
        parser.error("internal channel must not have --tag")
    try:
        evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        parser.error(f"evidence is unreadable: {exc}")
    if not isinstance(evidence, dict):
        parser.error("evidence must be a JSON object")
    expected = {
        "name": args.name, "version": args.version, "sha256": args.sha256,
        "artifact_path": str(args.artifact), "channel": args.channel,
        "tag": args.tag,
    }
    for key, value in expected.items():
        if evidence.get(key) != value:
            parser.error(f"evidence {key} does not match the rollout event")
    return args


def _settings() -> tuple[list[str], str]:
    import tomllib

    data = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    if set(data) != {"hosts", "release_base"}:
        raise ValueError(f"{CONFIG}: expected only hosts and release_base")
    hosts = data["hosts"]
    override = os.environ.get("HOOK_ROLLOUT_HOSTS", "")
    if override:
        hosts = override.replace(",", " ").split()
    if not isinstance(hosts, list):
        raise ValueError(f"{CONFIG}: hosts must be a list")
    if not hosts or not all(isinstance(host, str) for host in hosts) or len(hosts) != len(set(hosts)) or any(
        re.fullmatch(r"[A-Za-z0-9._-]+", host) is None for host in hosts
    ):
        raise ValueError("HOOK_ROLLOUT_HOSTS must name distinct host aliases")
    base = os.environ.get("HOOK_ROLLOUT_RELEASE_BASE") or data["release_base"]
    if not isinstance(base, str) or not base.startswith("https://"):
        raise ValueError("HOOK_ROLLOUT_RELEASE_BASE must use https://")
    return hosts, base.rstrip("/")


def _remote_command(args: argparse.Namespace, installer_b64: str, release_base: str) -> str:
    common = [args.artifact.name, args.sha256, args.version, args.name]
    if args.channel == "internal":
        cockpit = ["docker", "exec", "-i", "mdt-cockpit-runner", "bash", "-c",
                   REMOTE_INTERNAL, "rollout", *common]
    else:
        cockpit = ["docker", "exec", "mdt-cockpit-runner", "bash", "-c",
                   REMOTE_RELEASED, "rollout", *common, args.tag, release_base, installer_b64]
    return shlex.join(cockpit)


def main(argv: list[str] | None = None) -> int:
    args = _arguments(sys.argv[1:] if argv is None else argv)
    try:
        root = _source_root()
        hx = root / "scripts/controller/hx.sh"
        installer = root / "mdt-cockpit/scripts/rollout-cockpit-tools.sh"
        hosts, release_base = _settings()
        if not os.access(hx, os.X_OK):
            raise ValueError(f"hx.sh missing or not executable: {hx}")
        installer_b64 = (
            base64.b64encode(installer.read_bytes()).decode("ascii")
            if args.channel == "released" else ""
        )
        command = _remote_command(args, installer_b64, release_base)
    except (OSError, ValueError) as exc:
        print(f"hook setup failed: {exc}", file=sys.stderr)
        return 2
    if args.dry_run:
        for host in hosts:
            print(f"DRY-RUN: host={host} channel={args.channel} transport=hx.sh cockpit=mdt-cockpit-runner")
        return 0
    targets: list[str] = []
    for host in hosts:
        try:
            if args.channel == "internal":
                with args.artifact.open("rb") as stream:
                    result = subprocess.run(
                        [str(hx), host, command], stdin=stream,
                        capture_output=True, text=True, check=False,
                    )
            else:
                result = subprocess.run(
                    [str(hx), host, command], capture_output=True, text=True, check=False,
                )
            if result.stdout:
                print(f"{host}: {result.stdout.rstrip()}", file=sys.stderr)
            if result.stderr:
                print(f"{host}: {result.stderr.rstrip()}", file=sys.stderr)
            if result.returncode == 0:
                targets.append(f"{host}=ok:{args.channel}")
            else:
                output = result.stdout + result.stderr
                reason = "digest-mismatch" if "ROLLOUT-ERROR: digest-mismatch" in output else "remote-failed"
                targets.append(f"{host}=fail:{args.channel}:{reason}")
        except OSError as exc:
            print(f"{host}: {exc}", file=sys.stderr)
            targets.append(f"{host}=fail:{args.channel}:transport-failed")
    print("ROLLOUT-TARGETS: " + " ".join(targets))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
