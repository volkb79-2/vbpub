#!/usr/bin/env bash
# Description: roll out digest-checked first-party tool wheels into a running mdt-cockpit's group-writable /opt/mdt/venv.
#
# Usage (inside the cockpit container, as the runtime user):
#   rollout-cockpit-tools.sh [--dry-run] [--tag <name>-v<version>]...
#
# Each wheel is fetched over HTTPS from the public GitHub Release, verified against its
# .whl.sha256 sidecar, and installed with --no-index --no-deps so nothing else is silently
# upgraded. The result is merged into /opt/mdt/venv/.cockpit-tool-rollouts.json (that name is
# replaced; other wheels are kept; the image's own record is left untouched). Re-running with
# the same tags is a no-op.
#
# WHY this exists: mdt-cockpit docs/DEVCONTAINER-MECHANISMS.md:200 — an in-place `pip install`
# into /opt/mdt/venv works without sudo and lasts until the container is recreated. Rebuilding
# the whole image for a few wheels is minutes-to-hours; this is seconds, and it is reversible
# by recreating the container from the image.
#
# No authentication is used: every asset here is public, and cockpits carry no gh token.
set -Eeuo pipefail
umask 0022

dry_run=0
tags=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) dry_run=1; shift ;;
    --tag) tags+=("${2:?}"); shift 2 ;;
    -h|--help) sed -n '2,22p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

venv_prefix=/opt/mdt/venv
python=$venv_prefix/bin/python
[[ -x $python ]] || { echo "no $python — this is not an mdt-cockpit" >&2; exit 2; }
# The IMAGE's own record (/usr/local/share/mdt-cockpit/first-party-wheels.json) is root-owned
# and deliberately left untouched: it describes what the image shipped. A rollout is a
# post-image user change, so it is recorded separately under the group-writable venv.
record=$venv_prefix/.cockpit-tool-rollouts.json
[[ -w $venv_prefix ]] || { echo "$venv_prefix is not group-writable; run as the mdt-group runtime user" >&2; exit 2; }
command -v curl >/dev/null || { echo "curl is required" >&2; exit 2; }

base=https://github.com/volkb79-2/vbpub/releases/download
tmpdir=$(mktemp -d "${TMPDIR:-/tmp}/cockpit-rollout.XXXXXX")
cleanup() { rm -rf "$tmpdir"; }
trap cleanup EXIT

if [[ ${#tags[@]} -eq 0 ]]; then
  echo "no --tag given; nothing to do (this script never guesses a version)" >&2
  exit 2
fi

for tag in "${tags[@]}"; do
  # PEP 440 plain version: release, optional pre/post/dev segments and a local
  # `+...` label (an internal build's setuptools-scm version is e.g.
  # `0.1.dev19893+gd627d9315`). The match is anchored and the version is only
  # interpolated into a URL, a filename and an exact version equality check.
  [[ $tag =~ ^([a-z][a-z0-9-]*)-v([0-9]+\.[0-9]+(\.[0-9]+)?(\.?(a|b|rc|post|dev)[0-9]+)*(\+[a-z0-9]+(\.[a-z0-9]+)*)?)$ ]] || { echo "bad tag '$tag'" >&2; exit 3; }
  name=${BASH_REMATCH[1]}
  version=${BASH_REMATCH[2]}
  dist=${name//-/_}                       # cli-extended -> cli_extended
  whl="$dist-$version-py3-none-any.whl"
  echo "== $name $version ($tag)"

  curl -fsSL -o "$tmpdir/$whl" "$base/$tag/$whl" || { echo "  download of $whl failed" >&2; exit 4; }
  curl -fsSL -o "$tmpdir/$whl.sha256" "$base/$tag/$whl.sha256" || { echo "  download of $whl.sha256 failed" >&2; exit 4; }
  actual=$(sha256sum "$tmpdir/$whl" | awk '{print $1}')
  sidecar=$(awk '{print $1}' "$tmpdir/$whl.sha256")
  [[ $actual == "$sidecar" ]] || { echo "  digest mismatch: sidecar=$sidecar bytes=$actual" >&2; exit 5; }

  installed=$("$python" - "$name" <<'PY'
import importlib.metadata as m, sys
try:
    print(m.version(sys.argv[1]))
except m.PackageNotFoundError:
    print("")
PY
)
  echo "  installed: ${installed:-none}  ->  $version  (sha256 ${actual:0:16}…)"
  if [[ $installed == "$version" ]]; then
    echo "  already current; no-op"
    continue
  fi
  if [[ $dry_run -eq 1 ]]; then
    echo "  DRY RUN: would pip install --no-index --no-deps $whl"
    continue
  fi
  "$python" -m pip install --disable-pip-version-check --no-index --no-deps "$tmpdir/$whl" >/dev/null
  "$python" - "$name" <<'PY'
import importlib.metadata as m, sys
print("  now:", m.version(sys.argv[1]))
PY

  "$python" - "$record" "$whl" "$actual" "$name" <<'PY'
import json, sys
from pathlib import Path
record, whl, sha, name = sys.argv[1:5]
path = Path(record)
data = json.loads(path.read_text()) if path.exists() else {"schema": 1, "build_mode": "release", "wheels": []}
wheels = [w for w in data.get("wheels", []) if w.get("name") != name]
wheels.append({"filename": whl, "name": name, "sha256": sha, "source": "release"})
data["wheels"] = sorted(wheels, key=lambda w: w.get("name", ""))
path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
print(f"  recorded in {record}")
PY
done

echo "done. Verify with: $venv_prefix/bin/cmru version; $venv_prefix/bin/run-gate --version"
echo "A cockpit recreate from the image restores the image's own versions."
