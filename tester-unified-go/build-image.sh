#!/usr/bin/env bash
# Build a tester-unified-go candidate from a released tester-base and a pinned,
# released Go toolchain image. Developer builds default the base to
# tester-base:local; release_image.py passes the committed tag+digest.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
project_dir="$repo_root/tester-unified-go"
image_tag="tester-unified-go:local"
cgroup_parent="${CGROUP_PARENT_DEV_GATES:-}"
builder="${TESTER_UNIFIED_GO_BUILDER:-mdt-managed}"
base_image=""
base_explicit=0
go_image=""

usage() {
  printf 'usage: %s [--tag IMAGE] [--base-image IMAGE] [--go-image IMAGE] [--cgroup-parent SLICE] [--builder NAME]\n' "$0" >&2
  exit 2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tag) image_tag=${2:?}; shift 2 ;;
    --base-image) base_image=${2:?}; base_explicit=1; shift 2 ;;
    --go-image) go_image=${2:?}; shift 2 ;;
    --cgroup-parent) cgroup_parent=${2:?}; shift 2 ;;
    --builder) builder=${2:?}; shift 2 ;;
    -h|--help) usage ;;
    *) usage ;;
  esac
done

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

# The slice NAME goes to docker-run style commands; the cgroup PATH goes to
# docker buildx. Keep this helper synchronized with tester-unified-rust.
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
cgroup_path="$(slice_cgroup_path "$cgroup_parent")" || {
  printf 'invalid --cgroup-parent / CGROUP_PARENT_DEV_GATES %q\n' "$cgroup_parent" >&2
  exit 2
}

dockerfile_base="$(sed -n 's/^ARG TESTER_BASE_IMAGE=\(.*\)$/\1/p' "$project_dir/Dockerfile")"
dockerfile_go="$(sed -n 's/^ARG GO_TOOLCHAIN_IMAGE=\(.*\)$/\1/p' "$project_dir/Dockerfile")"
[[ -n "$dockerfile_base" && -n "$dockerfile_go" ]] || {
  printf 'could not read TESTER_BASE_IMAGE and GO_TOOLCHAIN_IMAGE from Dockerfile\n' >&2
  exit 2
}
: "${base_image:=$dockerfile_base}"
: "${go_image:=$dockerfile_go}"

# Resolve the exact local identity before BuildKit sees either input. A registry
# reference is pulled explicitly when absent; a registry-less local tag is not.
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

# The Go toolchain record is already tag+digest. Do not silently follow a moved
# Docker Hub tag.
[[ "$go_image" == *@sha256:* ]] || {
  printf 'GO_TOOLCHAIN_IMAGE must be a tag@sha256 reference, got %s\n' "$go_image" >&2
  exit 2
}

preflight_json="$(python3 - "$repo_root/cmru.orchestration.toml" <<'PY'
import json
import os
import re
import sys
import tomllib
from pathlib import Path

defaults = tomllib.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["orchestration"]["defaults"]["env"]
keys = (
    "CMRU_TESTER_MEMORY", "CMRU_TESTER_MEMORY_SWAP", "CMRU_TESTER_CPUS",
    "CMRU_TESTER_PIDS_LIMIT", "CMRU_TESTER_CGROUP_PROBE_IMAGE",
)
expression = re.compile(r"^\${([A-Z][A-Z0-9_]*)(?::-(.*))?}$")
values = {}
for key in keys:
    value = os.environ.get(key)
    if not value:
        value = defaults[key]
        match = expression.fullmatch(value)
        if match:
            variable, fallback = match.groups()
            value = os.environ.get(variable) or fallback
    if not value:
        raise SystemExit(f"{key} is missing")
    values[key] = value
print(json.dumps(values))
PY
)"
n=0
for key in CMRU_TESTER_MEMORY CMRU_TESTER_MEMORY_SWAP CMRU_TESTER_CPUS CMRU_TESTER_PIDS_LIMIT CMRU_TESTER_CGROUP_PROBE_IMAGE; do
  value="$(python3 -c 'import json,sys; print(json.load(sys.stdin)[sys.argv[1]])' "$key" <<< "$preflight_json")"
  export "$key=$value"
  n=$((n + 1))
done
[[ "$n" -eq 5 ]] || exit 2

cd "$repo_root"
cmru tester-gate --cwd run-gate-project --cgroup-parent "$cgroup_parent" --image "$base_image" /bin/true

docker buildx inspect "$builder" >/dev/null
docker buildx build \
  --builder "$builder" \
  --load \
  --cgroup-parent "$cgroup_path" \
  --network default \
  --build-arg "TESTER_BASE_IMAGE=$base_image" \
  --build-arg "GO_TOOLCHAIN_IMAGE=$go_image" \
  -f "$project_dir/Dockerfile" \
  -t "$image_tag" \
  "$project_dir"

actual_base="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.tester-unified-go.base-image"}}' "$image_tag")"
actual_go="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.tester-unified-go.toolchain-image"}}' "$image_tag")"
[[ "$actual_base" == "$base_image" && "$actual_go" == "$go_image" ]] || {
  printf 'loaded image records the wrong inputs\nexpected: %s %s\nobserved: %s %s\n' \
    "$base_image" "$go_image" "${actual_base:-<none>}" "${actual_go:-<none>}" >&2
  exit 2
}
printf 'image=%s base=%s base_id=%s toolchain=%s\n' "$image_tag" "$base_image" "$base_id" "$go_image"
