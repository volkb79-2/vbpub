#!/usr/bin/env bash
# Send one command to a RUNNING pi implementer or reviewer started with
# PI_TRANSPORT=rpc, and print its result (P-plat-3B(a), CTL-95).
# Usage: pi-run-ctl.sh [--from <name>] [--wait <seconds>] <run> state|steer|abort|compact [text|-]
#
# The run must have been launched with `PI_TRANSPORT=rpc`, which makes
# `pi-impl.sh` start `pi-rpc-driver.py`, the process that owns the pi child and
# its per-run control directory. This script only writes one command file into
# `<runs-dir>/<run>.ctl/inbox/` and reads the answer from `.../results/`.
#
# Exit status (the driver's own `send`):
#   0  the command ran; its result JSON says ok
#   2  refused before queueing (a finished run, an unknown run, no live driver,
#      an invalid name, action or text) -- nothing was queued
#   3  the driver answered `rejected` or `failed`, or it disappeared before an
#      answer appeared
#   4  no answer within --wait seconds; the command STAYS QUEUED and may still
#      run, so a later `state` observes its effect
#
# Usage errors of this script (a missing argument, an unknown action, a text
# given to `state` or `abort`) also exit 2, and say which argument was wrong.
#
# The runs directory comes from `lib.sh` (`controller_init`), like every other
# controller script, so `CONTROLLER_RUNS_DIR` and `.env.controller.local` decide
# it here exactly as they decide it for the launch.
set -uo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # lib.sh is linted separately; the source path is resolved at runtime.
. "$SCRIPT_DIR/lib.sh"
controller_init || exit 2

usage() {
  cat >&2 <<'EOF'
usage: pi-run-ctl.sh [--from <name>] [--wait <seconds>] <run> state|steer|abort|compact [text|-]

Sends one command to a run started with PI_TRANSPORT=rpc. `-` as the text reads
it from stdin. The sender defaults to `$PI_RUN_CTL_FROM` or `controller`, and
`--wait` to 120 seconds. Exit 0 ok, 2 refused (nothing queued), 3 the command
was rejected or failed, 4 no answer within --wait (the command stays queued).
EOF
}

refuse_usage() {
  printf 'pi-run-ctl.sh: %s\n' "$1" >&2
  usage
  exit 2
}

sender=${PI_RUN_CTL_FROM:?PI_RUN_CTL_FROM is not set: it comes from scripts/controller/.env.controller (controller in the shipped default)}
wait_seconds=120
run=''
action=''
text=''
text_given=0
positional=0

while (( $# )); do
  case $1 in
    --from)
      (( $# >= 2 )) || refuse_usage '--from needs a sender name'
      sender=$2
      shift
      ;;
    --from=*)
      sender=${1#--from=}
      ;;
    --wait)
      (( $# >= 2 )) || refuse_usage '--wait needs a number of seconds'
      wait_seconds=$2
      shift
      ;;
    --wait=*)
      wait_seconds=${1#--wait=}
      ;;
    --help | -h)
      usage
      exit 0
      ;;
    --)
      shift
      while (( $# )); do
        positional=$((positional + 1))
        case $positional in
          1) run=$1 ;;
          2) action=$1 ;;
          3) text=$1; text_given=1 ;;
          *) refuse_usage "too many arguments (got '${text:-}' and more)" ;;
        esac
        shift
      done
      break
      ;;
    --*)
      refuse_usage "unknown option: $1"
      ;;
    *)
      positional=$((positional + 1))
      case $positional in
        1) run=$1 ;;
        2) action=$1 ;;
        3) text=$1; text_given=1 ;;
        *) refuse_usage 'too many arguments' ;;
      esac
      ;;
  esac
  shift
done

[[ -n $run ]] || refuse_usage 'a run name is required'
[[ -n $action ]] || refuse_usage 'an action is required (state, steer, abort or compact)'
[[ $wait_seconds =~ ^[0-9]+$ ]] || refuse_usage "--wait must be a whole number of seconds (got '$wait_seconds')"
(( wait_seconds >= 1 && wait_seconds <= 3600 )) || refuse_usage '--wait must be between 1 and 3600 seconds'
[[ $sender =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]] || refuse_usage "invalid sender name: '$sender'"

driver=$SCRIPT_DIR/pi-rpc-driver.py
if [[ ! -r $driver ]]; then
  printf 'pi-run-ctl.sh: the RPC driver is missing or unreadable: %s\n' "$driver" >&2
  exit 2
fi

body=''
case $action in
  state | abort)
    (( text_given == 0 )) || refuse_usage "$action takes no text"
    ;;
  steer)
    (( text_given == 1 )) || refuse_usage "steer needs a text (pass '-' to read it from stdin)"
    read_text=1
    ;;
  compact)
    (( text_given == 0 )) || read_text=1
    ;;
  *)
    refuse_usage "unknown action: '$action' (state, steer, abort or compact)"
    ;;
esac

if [[ ${read_text:-0} == 1 ]]; then
  if [[ $text == - ]]; then
    while IFS= read -r line || [[ -n $line ]]; do
      body+=$line$'\n'
    done
    # A piped text loses nothing but its final newline: the note is what was
    # typed, and a trailing newline is not part of it.
    body=${body%$'\n'}
  else
    body=$text
  fi
fi

python3 -I "$driver" send --runs-dir "$CONTROLLER_RUNS_DIR" --run "$run" \
  --action "$action" --from "$sender" --wait "$wait_seconds" <<< "$body"
