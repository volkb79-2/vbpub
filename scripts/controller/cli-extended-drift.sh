#!/usr/bin/env bash
# Does the tester-unified image a lane is ABOUT to run on carry the cli-extended
# wheel the committed Dockerfile pin names?
#
# WHY THIS EXISTS (measured 2026-12-18): the Dockerfile correctly said 0.8.1 (994acf836)
# while the image on every gate host still carried 0.8.0 -- its label read 8df21b7e... against
# the ARG's 47ee68ab... . Nothing reported it for ~24h, every lane ran on the stale wheel, and an
# implementer was even told the wrong thing because someone (me) read a LOCAL `docker inspect`.
# tester-unified/build-image.sh:319 DOES compare label-vs-pin -- but only at BUILD time, which is
# exactly when nobody looked. This is the consume-time check.
#
# usage: cli-extended-drift.sh [--pin-from <Dockerfile>] [--host <alias>]... [--image <tag>]
#        (no --host) = check THIS docker daemon
#        --host v1001 r1002 = check each gate host through hx.sh (the supported remote path)
#
# Exit: 0 in sync, 1 DRIFT, 2 usage/config error, 3 cannot inspect.
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)

image="tester-unified:local"
dockerfile="tester-unified/Dockerfile"
hosts=()
while (( $# )); do
  case $1 in
    --pin-from) dockerfile=${2:?}; shift 2 ;;
    --host) shift; while (( $# )) && [[ $1 != --* ]]; do hosts+=("$1"); shift; done ;;
    --image) image=${2:?}; shift 2 ;;
    *) echo "usage: $0 [--pin-from <Dockerfile>] [--host <alias>...] [--image <tag>]" >&2; exit 2 ;;
  esac
done

repo_root=$(git -C "$(dirname -- "${BASH_SOURCE[0]}")" rev-parse --show-toplevel 2>/dev/null) || {
  echo "not inside a git checkout" >&2; exit 2; }
[[ $dockerfile == /* ]] || dockerfile="$repo_root/$dockerfile"
[[ -f $dockerfile ]] || { echo "no pin file: $dockerfile" >&2; exit 2; }

# The pin is the Dockerfile's own ARG text -- the SAME source build-image.sh:pinned_digest() reads,
# deliberately, so this check can never disagree with the build about what the pin IS.
pin=$(sed -n 's/^ARG CLI_EXTENDED_WHEEL_SHA256=\([0-9a-f]\{64\}\)$/\1/p' "$dockerfile")
[[ ${#pin} == 64 ]] || { echo "no 64-hex ARG CLI_EXTENDED_WHEEL_SHA256 in $dockerfile" >&2; exit 2; }

# The label is the artefact's own record of the wheel it installed; it is written at build time by
# `LABEL org.vbpub.cli-extended.wheel-sha256="${CLI_EXTENDED_WHEEL_SHA256}"`, so comparing it to the
# ARG is comparing the IMAGE to the PIN -- the pair whose disagreement we actually suffered.
want='{{index .Config.Labels "org.vbpub.cli-extended.wheel-sha256"}}'
rc=0
check_one() {  # $1 = where, $2 = label, $3 = image id, $4 = version
  if [[ -z $2 ]]; then
    echo "CANNOT-INSPECT $1: image '$image' not present or carries no label"; return 3
  fi
  if [[ $2 == "$pin" ]]; then
    printf 'IN-SYNC  %-8s image=%s cli-extended=%s label=%s\n' "$1" "${3:0:19}" "$4" "${2:0:16}"
  else
    printf 'DRIFT    %-8s image=%s cli-extended=%s label=%s != pin=%s\n' \
      "$1" "${3:0:19}" "$4" "${2:0:16}" "${pin:0:16}"
    return 1
  fi
}

if (( ${#hosts[@]} == 0 )); then
  id=$(docker image inspect "$image" --format '{{.Id}}' 2>/dev/null) || {
    echo "CANNOT-INSPECT local: docker image inspect $image failed" >&2; exit 3; }
  label=$(docker image inspect "$image" --format "$want" 2>/dev/null)
  ver=$(docker run --rm --entrypoint /opt/tester-venv/bin/python "$image" \
        -c 'import importlib.metadata as m; print(m.version("cli-extended"))' 2>/dev/null)
  check_one local "$label" "$id" "${ver:-?}" || rc=$?
else
  for h in "${hosts[@]}"; do
    out=$("$SCRIPT_DIR/hx.sh" "$h" "docker image inspect $image --format '{{.Id}}|$want' 2>/dev/null" 2>/dev/null) || {
      echo "CANNOT-INSPECT $h: hx.sh failed" >&2; rc=3; continue; }
    id=${out%%|*}; label=${out#*|}
    ver=$("$SCRIPT_DIR/hx.sh" "$h" "docker run --rm --entrypoint /opt/tester-venv/bin/python $image -c 'import importlib.metadata as m; print(m.version(\"cli-extended\"))' 2>/dev/null" 2>/dev/null)
    check_one "$h" "$label" "$id" "${ver:-?}" || { c=$?; (( c > rc )) && rc=$c; }
  done
fi

(( rc == 0 )) && echo "OK: image label == Dockerfile pin (${pin:0:16})"
exit "$rc"
