#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$repo_root/wings-patchstack/stack.conf"
[[ -n "${PTERODACTYL_GO_IMAGE:-}" ]] || {
  echo "wings-patchstack/stack.conf must define PTERODACTYL_GO_IMAGE" >&2
  exit 2
}
wheel_dir="$repo_root/run-gate-project/dist"
wheel_dir_given=0
image_tag="tester-unified:local"
cgroup_parent="${CGROUP_PARENT_DEV_GATES:-}"
base_image=""
base_image_explicit=0
cli_extended_resolve=""
cli_extended_sha256=""
no_cache=0
pull_base=0
run_gate_published=""
pip_min_release_age=""
builder="${TESTER_UNIFIED_BUILDER:-mdt-managed}"

usage() {
  echo "usage: $0 [--wheel-dir DIR | --run-gate-published VERSION|latest] [--pip-min-release-age DURATION] [--tag IMAGE] [--base-image IMAGE] [--pull-base] [--builder NAME] [--cli-extended-resolve pinned|latest|local] [--cli-extended-wheel-sha256 HEX (required for latest and local)] [--no-cache] [--cgroup-parent SLICE]" >&2
  exit 2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --wheel-dir) wheel_dir=${2:?}; wheel_dir_given=1; shift 2 ;;
    --run-gate-published) run_gate_published=${2:?}; shift 2 ;;
    --pip-min-release-age) pip_min_release_age=${2:?}; shift 2 ;;
    --tag) image_tag=${2:?}; shift 2 ;;
    --base-image) base_image=${2:?}; base_image_explicit=1; shift 2 ;;
    --cli-extended-resolve) cli_extended_resolve=${2:?}; shift 2 ;;
    --cli-extended-wheel-sha256) cli_extended_sha256=${2:?}; shift 2 ;;
    --no-cache) no_cache=1; shift ;;
    --pull-base) pull_base=1; shift ;;
    --cgroup-parent) cgroup_parent=${2:?}; shift 2 ;;
    --builder) builder=${2:?}; shift 2 ;;
    -h|--help)
      echo "This is the developer-build entry point (default base: tester-base:local). cmru release uses tester-unified/scripts/release_image.py."
      echo "usage: $0 [--wheel-dir DIR | --run-gate-published VERSION|latest] [--pip-min-release-age DURATION] [--tag IMAGE] [--base-image IMAGE] [--pull-base] [--builder NAME] [--cli-extended-resolve pinned|latest|local] [--cli-extended-wheel-sha256 HEX (required for latest and local)] [--no-cache] [--cgroup-parent SLICE]"
      echo "  --pull-base                pull the base image when it is absent locally even though its reference names no registry host"
      echo "                             (a Docker Hub reference such as python:3.14-trixie); a reference whose first component is a host"
      echo "                             (ghcr.io/..., localhost:5000/...) is always pulled when absent, and a bare local tag never is"
      echo "  --builder NAME             select the Buildx builder (default: mdt-managed, or TESTER_UNIFIED_BUILDER); use 'default'"
      echo "                             when the base exists only in the local Docker daemon: a remote BuildKit cannot see local images"
      echo "  --wheel-dir DIR            install the one run_gate-*.whl in DIR (default: run-gate-project/dist, a developer build)"
      echo "  --run-gate-published X.Y.Z|latest"
      echo "                             install the PUBLISHED Run-Gate wheel instead (run-gate-vX.Y.Z, or the run-gate-latest pointer),"
      echo "                             digest-verified by fetch-run-gate-wheel.py; the only kind of image the CMRU release gate accepts"
      echo "  --pip-min-release-age PnD  THIRD-PARTY releases must be at least n days old (pip --uploaded-prior-to; default P14D);"
      echo "                             pair with --no-cache so the dependency layer is re-resolved. First-party wheels"
      echo "                             (run-gate, cli-extended, cmru) are never aged: always the published release"
      echo "  --cli-extended-resolve pinned|latest|local"
      echo "                             pinned (default) installs the wheel the committed resolved record in"
      echo "                             tester-unified/cmru.toml names (its url + sha256), and falls back to the Dockerfile"
      echo "                             ARG defaults only when no record exists; latest|local still need"
      echo "                             --cli-extended-wheel-sha256. This build never resolves anything: refresh the record"
      echo "                             with 'cmru versions resolve tester-unified --target github-release.cli-extended', and"
      echo "                             check a built or deployed image with 'cmru versions drift --image REF'."
      echo "  Required tester-gate inputs (normally inherited from cmru.orchestration.toml by cmru release):"
      echo "    CMRU_TESTER_UNIFIED_IMAGE       preflight image (not needed with --base-image)"
      echo "    CMRU_TESTER_MEMORY              gate container user-space memory cap"
      echo "    CMRU_TESTER_MEMORY_SWAP         combined memory-plus-swap cap"
      echo "    CMRU_TESTER_CPUS                gate container CPU ceiling"
      echo "    CMRU_TESTER_PIDS_LIMIT          gate container process ceiling"
      echo "    CMRU_TESTER_CGROUP_PROBE_IMAGE  digest-pinned host-systemd probe image, already loaded locally"
      echo "    CGROUP_PARENT_DEV_GATES         host gates slice (or pass --cgroup-parent)"
      exit 0
      ;;
    *) usage ;;
  esac
done

valid_builder_name() {
  local LC_ALL=C
  [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]
}
valid_builder_name "$builder" || {
  echo "invalid Buildx builder name: $builder" >&2
  usage
}

published_stage=""
wheel_stage=""
trap 'rm -rf ${published_stage:+"$published_stage"} ${wheel_stage:+"$wheel_stage"}' EXIT
build_args=(--build-arg "WINGS_GO_TOOLCHAIN_IMAGE=$PTERODACTYL_GO_IMAGE")
if [[ -n "$pip_min_release_age" ]]; then
  [[ "$pip_min_release_age" =~ ^P[0-9]+D$ ]] || {
    echo "--pip-min-release-age must be an ISO-8601 day duration such as P14D" >&2
    exit 2
  }
  build_args+=(--build-arg "PIP_MIN_RELEASE_AGE=$pip_min_release_age")
fi
if [[ -n "$run_gate_published" ]]; then
  (( ! wheel_dir_given )) || {
    echo "--run-gate-published and --wheel-dir are mutually exclusive" >&2
    exit 2
  }
fi
: "${base_image:=tester-base:local}"
if [[ -n "$base_image" ]]; then
  build_args+=(--build-arg "TESTER_UNIFIED_BASE_IMAGE=$base_image")
  expected_base_image="$base_image"
else
  expected_base_image="$(sed -n 's/^ARG TESTER_UNIFIED_BASE_IMAGE=\(.*\)$/\1/p' \
    "$repo_root/tester-unified/Dockerfile")"
fi
[[ -n "$expected_base_image" ]] || {
  echo "could not determine the expected tester-unified base image" >&2
  exit 2
}
if (( no_cache )); then
  build_args+=(--no-cache)
elif [[ -n "$pip_min_release_age" ]]; then
  echo "warning: --pip-min-release-age without --no-cache can reuse a cached dependency layer resolved earlier" >&2
fi
# >>> cli-extended pin block (exercised directly by tests/test_cli_extended_pin.py)
# The digest the installed cli-extended wheel must have, whatever the mode. The
# image labels it (org.vbpub.cli-extended.wheel-sha256) and the build verifies the
# installed wheel file against it; this script re-reads the label after the build.
# The Dockerfile ARG is the FALLBACK pin (and the fallback LABEL source) only.
pinned_digest() {
  sed -n 's/^ARG CLI_EXTENDED_WHEEL_SHA256=\([0-9a-f]\{64\}\)$/\1/p' \
    "$repo_root/tester-unified/Dockerfile"
}
# The RESOLVED cli-extended record: nothing here fetches or resolves. cmru owns
# resolution; this build CONSUMES the committed record, so a plain rebuild picks up
# a newly resolved release with NO Dockerfile edit. Prints url, then sha256, then
# version; prints nothing when no record exists (the Dockerfile ARG defaults stand).
recorded_cli_extended() {
  python3 - "$repo_root/tester-unified/cmru.toml" <<'PY'
import re, sys, tomllib
path = sys.argv[1]
try:
    document = tomllib.loads(open(path, encoding="utf-8").read())
except FileNotFoundError:
    sys.exit(0)
except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
    sys.stderr.write(f"cannot read the cli-extended pin from {path}: {exc}\n")
    sys.exit(2)
target = document.get("versions", {}).get("targets", {}).get("github-release.cli-extended")
if not isinstance(target, dict):
    sys.exit(0)
record = target.get("resolved")
source = record.get("sources", {}).get("github-release") if isinstance(record, dict) else None
if source is None:
    sys.exit(0)
url = source.get("url")
sha256 = source.get("sha256")
version = source.get("version")
if not isinstance(url, str) or not url.startswith("https://"):
    sys.stderr.write(f"{path}: github-release.cli-extended records no HTTPS wheel url; refusing\n")
    sys.exit(2)
if not isinstance(sha256, str) or not re.fullmatch("[0-9a-f]{64}", sha256):
    sys.stderr.write(f"{path}: github-release.cli-extended records no sha256 (64 lowercase hex digits); refusing\n")
    sys.exit(2)
print(url)
print(sha256)
print(version if isinstance(version, str) else "")
PY
}
# The pinned-mode buildx args, one `--build-arg X=Y` per line, then
# `EXPECTED_SHA256=<digest>`. The main body below consumes them; the test calls this
# function itself, which is how "the record decides the build args" is witnessed.
cli_extended_pin() {
  case "$cli_extended_resolve" in
    ""|pinned)
      [[ -z "$cli_extended_sha256" ]] || {
        echo "--cli-extended-wheel-sha256 is valid only with --cli-extended-resolve local or latest" >&2
        return 2
      }
      local record_lines
      record_lines="$(recorded_cli_extended)" || return 2
      if [[ -n "$record_lines" ]]; then
        local -a record
        mapfile -t record <<< "$record_lines"
        [[ "${#record[@]}" -eq 3 ]] || {
          echo "could not read the resolved cli-extended pin (url, sha256, version)" >&2
          return 2
        }
        echo "--build-arg CLI_EXTENDED_RESOLVE=pinned"
        echo "--build-arg CLI_EXTENDED_WHEEL_URL=${record[0]}"
        echo "--build-arg CLI_EXTENDED_WHEEL_SHA256=${record[1]}"
        echo "EXPECTED_SHA256=${record[1]}"
        echo "cli-extended from the resolved record: ${record[2]:-<no version>} ${record[0]}" >&2
        return 0
      fi
      # No record yet (a fresh checkout before the first resolve): the Dockerfile
      # ARG default is the pin, exactly as before KI-250.
      [[ -z "$cli_extended_resolve" ]] || echo "--build-arg CLI_EXTENDED_RESOLVE=pinned"
      echo "EXPECTED_SHA256=$(pinned_digest)"
      echo "no resolved cli-extended record; using the Dockerfile ARG default digest" >&2
      ;;
    latest|local)
      [[ "$cli_extended_sha256" =~ ^[0-9a-f]{64}$ ]] || {
        echo "--cli-extended-resolve $cli_extended_resolve requires --cli-extended-wheel-sha256 with 64 lowercase hex digits" \
             "(for latest: the published wheel's digest, so no unverified bytes can be installed)" >&2
        return 2
      }
      echo "--build-arg CLI_EXTENDED_RESOLVE=$cli_extended_resolve"
      echo "--build-arg CLI_EXTENDED_WHEEL_SHA256=$cli_extended_sha256"
      echo "EXPECTED_SHA256=$cli_extended_sha256"
      ;;
    *)
      echo "--cli-extended-resolve must be pinned, latest or local" >&2
      return 2
      ;;
  esac
}
# <<< cli-extended pin block
pin_lines="$(cli_extended_pin)" || exit 2
expected_cli_extended_sha256=""
while IFS= read -r pin_line; do
  case "$pin_line" in
    "") continue ;;
    EXPECTED_SHA256=*) expected_cli_extended_sha256="${pin_line#EXPECTED_SHA256=}" ;;
    "--build-arg "*) build_args+=(--build-arg "${pin_line#--build-arg }") ;;
    *)
      echo "internal error: unexpected cli-extended pin line '$pin_line'" >&2
      exit 2
      ;;
  esac
done <<< "$pin_lines"
[[ "$expected_cli_extended_sha256" =~ ^[0-9a-f]{64}$ ]] || {
  echo "could not determine the expected cli-extended wheel digest" >&2
  exit 2
}

# Resolve every tester-gate prerequisite once, after argument validation but before
# downloads or a rebuild, so one invocation reports all missing inputs.
# cmru release inherits these from the estate config; a direct developer build exports
# them or names the usage equivalents.
missing_inputs=()
[[ -n "$cgroup_parent" ]] || missing_inputs+=("CGROUP_PARENT_DEV_GATES or --cgroup-parent")
for required in \
  CMRU_TESTER_MEMORY \
  CMRU_TESTER_MEMORY_SWAP \
  CMRU_TESTER_CPUS \
  CMRU_TESTER_PIDS_LIMIT \
  CMRU_TESTER_CGROUP_PROBE_IMAGE
do
  [[ -n "${!required:-}" ]] || missing_inputs+=("$required")
done
if (( ! base_image_explicit )); then
  [[ -n "${CMRU_TESTER_UNIFIED_IMAGE:-}" ]] || missing_inputs+=("CMRU_TESTER_UNIFIED_IMAGE or --base-image")
fi
if (( ${#missing_inputs[@]} )); then
  printf 'missing required tester-unified build input(s): %s\n' "$(IFS=';'; echo "${missing_inputs[*]}")" >&2
  echo "set them from cmru.orchestration.toml (or --help names the matching options); refusing before download or build" >&2
  exit 2
fi
if (( base_image_explicit )); then
  preflight_image="$base_image"
else
  preflight_image="$CMRU_TESTER_UNIFIED_IMAGE"
fi

if [[ -n "$run_gate_published" ]]; then
  # The CMRU release gate accepts only an image carrying the PUBLISHED Run-Gate wheel (exact version and
  # sha256 of the stable release the host judge came from). Stage that wheel, digest-verified, instead of
  # a developer build from run-gate-project/dist. Done after every cheap argument and environment check so a
  # refusal costs no download; the EXIT trap above removes the staging directory on every path.
  published_stage="$(mktemp -d "${TMPDIR:-/tmp}/tester-unified-run-gate-published.XXXXXX")"
  fetch_args=(--dest "$published_stage")
  [[ "$run_gate_published" == latest ]] || fetch_args+=(--version "$run_gate_published")
  python3 "$repo_root/tester-unified/fetch-run-gate-wheel.py" "${fetch_args[@]}" >&2 || exit 2
  wheel_dir="$published_stage"
fi

# Reuse CMRU's supported host-systemd probe before BuildKit starts. A malformed
# slice name can be auto-created by systemd as an unlimited transient unit, so
# passing it through to Buildx without this host-side check is not sufficient.
cd "$repo_root"
tester_gate_args=(--cwd run-gate-project --cgroup-parent "$cgroup_parent")
# During a zero-release bootstrap, tester-unified:local does not exist yet. Probe
# the declared --base-image instead; an ordinary developer build probes the
# configured tester image. The separate privileged host-systemd probe remains
# digest-pinned and pull=never.
tester_gate_args+=(--image "$preflight_image")
cmru tester-gate "${tester_gate_args[@]}" /bin/true

identity_json="$(python3 "$repo_root/tester-unified/run-gate-wheel-version.py" "$wheel_dir" --json)"
# Keep the parser synchronous: process substitution can close its output before
# the helper exits, letting an early refusal leave the helper below the caller.
identity_lines="$(python3 -c '
import json,sys
value=json.load(sys.stdin)
print(value["version"])
print(value["sha256"])
print(value["filename"])
' <<< "$identity_json")"
mapfile -t identity <<< "$identity_lines"
[[ "${#identity[@]}" -eq 3 ]] || { echo "could not read Run-Gate wheel identity" >&2; exit 2; }
run_gate_version=${identity[0]}
run_gate_sha256=${identity[1]}
run_gate_filename=${identity[2]}

if [[ -n "$run_gate_published" ]]; then
  # The fetcher left the digest it verified (pointer, sidecar and bytes agreed) beside the wheel. The
  # builder's own hash of the staged file must equal it: the 0700 staging directory is otherwise the only
  # barrier between the two steps (TB-12).
  fetched_digest_file="$wheel_dir/$run_gate_filename.sha256"
  [[ -f "$fetched_digest_file" ]] || {
    echo "the fetcher left no $run_gate_filename.sha256 beside the published Run-Gate wheel" >&2
    exit 2
  }
  read -r fetched_digest _ < "$fetched_digest_file" || true
  [[ "${fetched_digest:-}" == "$run_gate_sha256" ]] || {
    echo "the staged Run-Gate wheel does not match the digest the fetcher verified" >&2
    echo "fetcher: ${fetched_digest:-<none>}  builder: $run_gate_sha256" >&2
    exit 2
  }
fi

wheel_stage="$(mktemp -d "${TMPDIR:-/tmp}/tester-unified-run-gate-wheel.XXXXXX")"
cp -- "$wheel_dir/$run_gate_filename" "$wheel_stage/$run_gate_filename"
printf '%s  %s\n' "$run_gate_sha256" "$wheel_stage/$run_gate_filename" \
  | sha256sum --check --status || {
    echo "Run-Gate wheel changed while preparing the tester-unified build context" >&2
    exit 2
  }

# The base is named by a reference that can be a mutable tag (tester-base:local). Record the identity
# it resolved to at build time as a second label, so two images built on different content of the same
# tag are distinguishable. A digest reference is its own identity; a local image is resolved with
# `docker image inspect`; a registry reference that is not local is pulled explicitly and then identified;
# a registry-less tag that is absent refuses with how to build it (guessing would record a made-up value).
base_ref="${base_image:-$expected_base_image}"
case "$base_ref" in
  *@sha256:*) expected_base_image_id="sha256:${base_ref##*@sha256:}" ;;
  *)
    if ! expected_base_image_id="$(docker image inspect --format '{{.Id}}' "$base_ref" 2>/dev/null)"; then
      # Classify by a registry HOST component, never by the presence of a slash (TB-07): the first path
      # component is a host when it contains a dot or a colon, or is `localhost`. `ghcr.io/x/y:1` and
      # `localhost:5000/y` are registry references; `python:3.14-trixie` (Docker Hub library) and
      # `myorg/base:local` (could be a Hub repository or a local-only tag) name no host, so they are
      # pulled only when --pull-base says that is what the operator means.
      first_component="${base_ref%%/*}"
      has_registry_host=0
      if [[ "$base_ref" == */* && ( "$first_component" == *.* || "$first_component" == *:* || "$first_component" == localhost ) ]]; then
        has_registry_host=1
      fi
      if (( has_registry_host || pull_base )); then
        # A registry reference (the explicit zero-release --base-image, a published tester-base digest
        # tag): pull it explicitly, then identify what was pulled. The base is a named, explicit input,
        # so this is not a silent fallback, and buildx then uses exactly the image identified here.
        echo "base image $base_ref is not present locally; pulling it" >&2
        docker pull "$base_ref" >&2 || {
          echo "cannot pull base image $base_ref" >&2
          exit 2
        }
        expected_base_image_id="$(docker image inspect --format '{{.Id}}' "$base_ref" 2>/dev/null)" || {
          echo "cannot identify base image $base_ref after pulling it" >&2
          exit 2
        }
      else
        # A reference with no registry host (tester-base:local) exists only if someone built it; there is
        # nothing to pull unless --pull-base names a Docker Hub reference.
        echo "base image $base_ref is not present locally and has no registry to pull from (pass --pull-base for a Docker Hub reference)" >&2
        echo "build it first (tester-base: docker buildx build --load -t tester-base:local tester-base/, or run cmru/build-initial-standalone.sh)" >&2
        exit 2
      fi
    fi
    ;;
esac
[[ "$expected_base_image_id" =~ ^sha256:[0-9a-f]{64}$ ]] || {
  echo "unexpected base image identity '$expected_base_image_id' for $base_ref" >&2
  exit 2
}
build_args+=(--build-arg "TESTER_UNIFIED_BASE_IMAGE_ID=$expected_base_image_id")
base_arch="$(docker image inspect --format '{{.Architecture}}' "$base_ref")"
case "$base_arch" in
  amd64) eatmydata_lib=/usr/lib/x86_64-linux-gnu/libeatmydata.so.1 ;;
  arm64) eatmydata_lib=/usr/lib/aarch64-linux-gnu/libeatmydata.so.1 ;;
  *)
    echo "unsupported tester base architecture '$base_arch' for libeatmydata label" >&2
    exit 2
    ;;
esac
build_args+=(--build-arg "TESTER_EATMYDATA_LIB=$eatmydata_lib")

docker buildx build --builder "$builder" --load --cgroup-parent "$cgroup_parent" \
  "${build_args[@]}" \
  --build-context "run-gate-wheel=$wheel_stage" \
  --build-arg "RUN_GATE_TESTER_VERSION=$run_gate_version" \
  --build-arg "RUN_GATE_TESTER_WHEEL_SHA256=$run_gate_sha256" \
  -f "$repo_root/tester-unified/Dockerfile" \
  -t "$image_tag" "$repo_root"

actual_version="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.run-gate.version"}}' "$image_tag")"
actual_sha256="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.run-gate.wheel-sha256"}}' "$image_tag")"
if [[ "$actual_version" != "$run_gate_version" || "$actual_sha256" != "$run_gate_sha256" ]]; then
  echo "loaded tester image identity does not match the Run-Gate wheel used to build it" >&2
  echo "expected: version=$run_gate_version sha256=$run_gate_sha256" >&2
  echo "observed: version=$actual_version sha256=$actual_sha256" >&2
  exit 2
fi

actual_cli_extended_sha256="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.cli-extended.wheel-sha256"}}' "$image_tag")"
if [[ "$actual_cli_extended_sha256" != "$expected_cli_extended_sha256" ]]; then
  echo "loaded tester image does not carry the expected cli-extended wheel" >&2
  echo "expected: sha256=$expected_cli_extended_sha256" >&2
  echo "observed: sha256=${actual_cli_extended_sha256:-<no label>}" >&2
  exit 2
fi

actual_base_image="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.tester-unified.base-image"}}' "$image_tag")"
if [[ "$actual_base_image" != "$expected_base_image" ]]; then
  echo "loaded tester image was not built from the requested base" >&2
  echo "expected: $expected_base_image" >&2
  echo "observed: ${actual_base_image:-<no label>}" >&2
  exit 2
fi

actual_base_image_id="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.tester-unified.base-image-id"}}' "$image_tag")"
if [[ "$actual_base_image_id" != "$expected_base_image_id" ]]; then
  echo "loaded tester image does not record the identity of the base it was built on" >&2
  echo "expected: $expected_base_image_id" >&2
  echo "observed: ${actual_base_image_id:-<no label>}" >&2
  exit 2
fi

actual_go_toolchain="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.tester-unified.go-toolchain-image"}}' "$image_tag")"
if [[ "$actual_go_toolchain" != "$PTERODACTYL_GO_IMAGE" ]]; then
  echo "loaded tester image does not record the Wings Go toolchain input" >&2
  echo "expected: $PTERODACTYL_GO_IMAGE" >&2
  echo "observed: ${actual_go_toolchain:-<no label>}" >&2
  exit 2
fi

actual_eatmydata_lib="$(docker image inspect --format '{{index .Config.Labels "org.vbpub.tester.eatmydata-lib"}}' "$image_tag")"
if [[ "$actual_eatmydata_lib" != "$eatmydata_lib" ]]; then
  echo "loaded tester image does not advertise its installed libeatmydata library" >&2
  echo "expected: $eatmydata_lib" >&2
  echo "observed: ${actual_eatmydata_lib:-<no label>}" >&2
  exit 2
fi
