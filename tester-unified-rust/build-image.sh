#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
image_tag="tester-unified-rust:local"
cgroup_parent="${CGROUP_PARENT_DEV_GATES:-}"
base_image=""
rust_image=""
# BuildKit builder: --builder, then TESTER_UNIFIED_RUST_BUILDER, then the managed default.
builder="${TESTER_UNIFIED_RUST_BUILDER:-mdt-managed}"
usage() {
  printf 'usage: %s [--tag IMAGE] [--base-image IMAGE] [--rust-image IMAGE] [--cgroup-parent SLICE] [--builder NAME]\n' "$0" >&2
  printf '  developer default base is tester-base:local; release_image.py passes the committed tag+digest\n' >&2
  printf '  --builder NAME (or TESTER_UNIFIED_RUST_BUILDER) selects the buildx builder; default mdt-managed\n' >&2
  exit 2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tag) image_tag=${2:?}; shift 2 ;;
    --base-image) base_image=${2:?}; shift 2 ;;
    --rust-image) rust_image=${2:?}; shift 2 ;;
    --cgroup-parent) cgroup_parent=${2:?}; shift 2 ;;
    --builder) [[ $# -ge 2 ]] || usage; builder=$2; shift 2 ;;
    -h|--help) usage ;;
    *) usage ;;
  esac
done

# The name check runs under LC_ALL=C: in a UTF-8 locale a bracket range like [A-Za-z0-9] is
# collation-dependent and can accept non-ASCII letters (e.g. an accented or fullwidth one).
valid_builder_name() {
  local LC_ALL=C
  [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]
}
valid_builder_name "$builder" || {
  printf 'invalid buildx builder name: %q\n' "$builder" >&2
  usage
}
[[ -n "$cgroup_parent" ]] || {
  printf 'CGROUP_PARENT_DEV_GATES or --cgroup-parent is required; refusing an ungoverned image build\n' >&2
  exit 2
}
# The one input is the systemd slice NAME (e.g. dev-gates.slice). Two spellings are derived from it:
# the NAME goes to every `docker run`-style consumer (cmru tester-gate below; the systemd cgroup driver
# refuses a path there), the cgroup PATH (systemd dash expansion: a-b-c.slice -> a.slice/a-b.slice/a-b-c.slice)
# goes to `docker buildx build --cgroup-parent` ONLY: with the plain name BuildKit puts the RUN steps in an
# ungoverned root-level /<name>/buildkit, with the path they run inside the governed slice (measured on v1001,
# 2026-11-18, ONLY with the docker-driver builder `default`; the default builder here, mdt-managed, was not
# measured: check /proc/<pid>/cgroup of a RUN-step process).
# This function is duplicated in build-dev-image.sh; tests/test_image_contract.py pins both copies identical.
# The regex does not enforce systemd's 255-character unit-name limit: an over-long name is refused later
# by systemd/docker, not here.
# BEGIN slice_cgroup_path
slice_cgroup_path() {
  local LC_ALL=C name=$1 base prefix="" path="" part
  local -a parts
  [[ "$name" =~ ^[A-Za-z0-9_]+(-[A-Za-z0-9_]+)*\.slice$ ]] || return 1
  base=${name%.slice}
  IFS=- read -r -a parts <<< "$base"
  for part in "${parts[@]}"; do
    prefix+="${prefix:+-}$part"
    path+="${path:+/}$prefix.slice"
  done
  printf '%s\n' "$path"
}
# END slice_cgroup_path
cgroup_path="$(slice_cgroup_path "$cgroup_parent")" || {
  printf 'invalid --cgroup-parent / CGROUP_PARENT_DEV_GATES %q: expected a systemd slice name such as dev-gates.slice (letters, digits, underscore; single - between non-empty components; ending .slice)\n' "$cgroup_parent" >&2
  exit 2
}
[[ -f "$repo_root/hostobs/Cargo.lock" ]] || {
  printf 'hostobs/Cargo.lock is missing; the Rust image needs a committed lock\n' >&2
  exit 2
}

# The image identity is the registry-set digest, computed by the verifier script's own
# function (the one the image bakes and checks), never re-implemented here.
lock_registry_sha256="$(python3 "$repo_root/hostobs/tools/verify-crate-cache.py" --print-registry-digest --lock "$repo_root/hostobs/Cargo.lock")"
[[ "$lock_registry_sha256" =~ ^[0-9a-f]{64}$ ]] || {
  printf 'could not compute the registry-set digest of hostobs/Cargo.lock\n' >&2
  exit 2
}
dockerfile_base="$(sed -n 's/^ARG TESTER_BASE_IMAGE=\(.*\)$/\1/p' "$repo_root/tester-unified-rust/Dockerfile")"
expected_rust="$(sed -n 's/^ARG RUST_IMAGE=\(.*\)$/\1/p' "$repo_root/tester-unified-rust/Dockerfile")"
[[ -n "$dockerfile_base" && -n "$expected_rust" ]] || {
  printf 'could not read TESTER_BASE_IMAGE and RUST_IMAGE from Dockerfile\n' >&2
  exit 2
}
: "${base_image:=$dockerfile_base}"
: "${rust_image:=$expected_rust}"
[[ "$rust_image" == *@sha256:* ]] || {
  printf 'RUST_IMAGE must be a tag@sha256 reference, got %s\n' "$rust_image" >&2
  exit 2
}

# Resolve the exact local identity before BuildKit sees it. Registry references
# are pulled explicitly when absent; a bare local tag is never guessed.
case "$base_image" in
  *@sha256:*) base_id="sha256:${base_image##*@sha256:}" ;;
  *)
    if ! base_id="$(docker image inspect --format '{{.Id}}' "$base_image" 2>/dev/null)"; then
      first_component="${base_image%%/*}"
      has_registry_host=0
      if [[ "$base_image" == */* && ( "$first_component" == *.* || "$first_component" == *:* || "$first_component" == localhost ) ]]; then
        has_registry_host=1
      fi
      (( has_registry_host )) || {
        printf 'base image %s is not local and names no registry; build tester-base:local first\n' "$base_image" >&2
        exit 2
      }
      docker pull "$base_image" >&2
      base_id="$(docker image inspect --format '{{.Id}}' "$base_image")"
    fi
    ;;
esac
[[ "$base_id" =~ ^sha256:[0-9a-f]{64}$ ]] || {
  printf 'unexpected base image identity for %s: %s\n' "$base_image" "$base_id" >&2
  exit 2
}

# CMRU's tester-gate is the supported host-systemd preflight used by the
# existing tester-unified build. Resolve its required bounds from the
# authoritative estate config when the caller has not supplied overrides.
tester_gate_defaults="$(python3 - "$repo_root/cmru.orchestration.toml" <<'PY'
import os
import re
import sys
import tomllib
from pathlib import Path

path = Path(sys.argv[1])
document = tomllib.loads(path.read_text(encoding="utf-8"))
defaults = document["orchestration"]["defaults"]["env"]
keys = (
    "CMRU_TESTER_UNIFIED_IMAGE",
    "CMRU_TESTER_MEMORY",
    "CMRU_TESTER_MEMORY_SWAP",
    "CMRU_TESTER_CPUS",
    "CMRU_TESTER_PIDS_LIMIT",
    "CMRU_TESTER_CGROUP_PROBE_IMAGE",
)
expression = re.compile(r"^\$\{([A-Z][A-Z0-9_]*)(?::-(.*))?\}$")
values = []
for key in keys:
    if key in os.environ:
        value = os.environ[key]
    else:
        value = defaults[key]
        if not isinstance(value, str):
            raise SystemExit(f"{key} in {path} must be a string")
        if value.startswith("${"):
            match = expression.fullmatch(value)
            if match is None:
                raise SystemExit(f"unsupported CMRU environment expression for {key}: {value!r}")
            variable, fallback = match.groups()
            if variable in os.environ:
                value = os.environ[variable]
            elif fallback is not None:
                value = fallback
            else:
                raise SystemExit(f"{key} requires {variable} to be set")
    if not isinstance(value, str) or not value or "\n" in value:
        raise SystemExit(f"{key} is missing or malformed")
    values.append(f"{key}={value}")
print("\n".join(values))
PY
)"
mapfile -t tester_gate_values <<< "$tester_gate_defaults"
[[ "${#tester_gate_values[@]}" -eq 6 ]] || {
  printf 'could not resolve CMRU tester-gate defaults from cmru.orchestration.toml\n' >&2
  exit 2
}
# tester-gate resolves every bound from its CMRU_TESTER_* variable when the matching
# option is absent (its documented explicit > environment precedence), which is how
# `cmru release` hands the same bounds to it. Passing them in the environment keeps
# the invocation below free of shell-expanded option values, so the estate argv check
# (cmru/tests/test_w2_integ.py) parses it literally and tester-gate validates the
# real values at run time.
for tester_gate_assignment in "${tester_gate_values[@]}"; do
  [[ "$tester_gate_assignment" =~ ^CMRU_TESTER_[A-Z_]+=. ]] || {
    printf 'malformed CMRU tester-gate default: %s\n' "$tester_gate_assignment" >&2
    exit 2
  }
  # shellcheck disable=SC2163 # the variable holds a whole NAME=value assignment on purpose
  export "$tester_gate_assignment"
done

cd "$repo_root"
cmru tester-gate \
  --cwd run-gate-project \
  --cgroup-parent "$cgroup_parent" \
  --image "$base_image" \
  /bin/true

printf 'builder=%s\n' "$builder"
docker buildx inspect "$builder" >/dev/null
docker buildx build \
  --builder "$builder" \
  --load \
  --cgroup-parent "$cgroup_path" \
  --network default \
  --build-arg "TESTER_BASE_IMAGE=$base_image" \
  --build-arg "RUST_IMAGE=$rust_image" \
  --build-arg "HOSTOBS_LOCK_REGISTRY_SHA256=$lock_registry_sha256" \
  -f "$repo_root/tester-unified-rust/Dockerfile" \
  -t "$image_tag" \
  "$repo_root/hostobs"

actual_lock_registry_sha256="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.tester-unified-rust.hostobs-lock-registry-sha256"}}' "$image_tag")"
if [[ "$actual_lock_registry_sha256" != "$lock_registry_sha256" ]]; then
  printf 'loaded Rust image does not record the current hostobs Cargo.lock registry set\n' >&2
  printf 'expected: %s\nobserved: %s\n' "$lock_registry_sha256" "${actual_lock_registry_sha256:-<no label>}" >&2
  exit 2
fi

actual_base="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.tester-unified-rust.base-image"}}' "$image_tag")"
actual_toolchain="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.tester-unified-rust.toolchain-image"}}' "$image_tag")"
if [[ "$actual_base" != "$base_image" || "$actual_toolchain" != "$rust_image" ]]; then
  printf 'loaded Rust image does not record the requested base and toolchain\n' >&2
  printf 'expected: %s %s\nobserved: %s %s\n' "$base_image" "$rust_image" "${actual_base:-<no label>}" "${actual_toolchain:-<no label>}" >&2
  exit 2
fi

printf 'image=%s base=%s base_id=%s toolchain=%s hostobs_lock_registry_sha256=%s\n' \
  "$image_tag" "$actual_base" "$base_id" "$actual_toolchain" "$actual_lock_registry_sha256"
