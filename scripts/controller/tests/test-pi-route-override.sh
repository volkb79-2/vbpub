#!/usr/bin/env bash
set -uo pipefail
# AGC-20: the pane starter names a ROUTE, so a session can restart itself onto
# another account/model/effort in the pane it already occupies.
#
# The defect this closes: `ctl restart` re-runs the SAME harness and carries no
# route, and neither resume lib had any route in it (grep for `route`: zero hits),
# so a restarted session inherited whatever the ambient environment happened to
# say. The remedy was NOT a second launcher -- `pi-ctl-launch.sh` already takes
# `--pane %N` (AGC-22) and already resolves the route from configuration -- it was
# letting a CALLER name that route and having the caller's value win.
#
# `--print-command` is the seam these checks use: it prints the argv the launch
# WOULD use and starts nothing, so this file proves the contract without touching
# tmux, a pane, a credential or the operator's live session.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset PI_CTL_PROVIDER PI_CTL_MODEL PI_CTL_THINKING
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
LAUNCH=$SCRIPT_DIR/../pi-ctl-launch.sh
fail() { echo "FAIL: $*" >&2; exit 1; }
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-pi-route.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
HOME_ROOT=$ROOT/home
mkdir -p "$HOME_ROOT"

# The configured DEFAULT the file states, and the route the caller will name.
CONFIGURED=(PI_CTL_PROVIDER=opendesign_volker PI_CTL_MODEL=config-model PI_CTL_THINKING=high)
NAMED=(--provider opendesign_github2 --model named-model --thinking max)

# `run_launch ARGS...` prints the command with the configured env applied.
# The env assignments come BEFORE the command word; the caller's launcher ARGS
# come after `bash "$LAUNCH" --print-command`, which is where flags belong.
run_launch() {
  env HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/controller" "${CONFIGURED[@]}" \
    bash "$LAUNCH" --print-command "$@" vbpub-assay 2>&1
}

pi_argv() { grep -o 'pi command: .*' <<<"$1" || fail "no pi command in the output: $1"; }

# 1. The caller-named route WINS over the configured default, all three fields.
out=$(run_launch "${NAMED[@]}")
argv=$(pi_argv "$out")
grep -qF -- '--provider opendesign_github2' <<<"$argv" \
  || fail "the named provider did not reach the launch argv: $argv"
grep -qF -- '--model named-model' <<<"$argv" \
  || fail "the named model did not reach the launch argv: $argv"
grep -qF -- '--thinking max' <<<"$argv" \
  || fail "the named thinking did not reach the launch argv: $argv"
# And the configured values are GONE, not merely accompanied: a launch carrying
# both would be a route that is half the default and half the request.
! grep -qF -- 'config-model' <<<"$argv" || fail "the configured model survived the override: $argv"

# 2. With NO flags the configured default is what launches. The override must be
#    an OVERRIDE, not a new default in disguise -- the ordinary launch is unchanged.
out=$(run_launch)
argv=$(pi_argv "$out")
grep -qF -- '--provider opendesign_volker' <<<"$argv" \
  || fail "the configured provider did not reach the launch argv: $argv"
grep -qF -- '--model config-model' <<<"$argv" \
  || fail "the configured model did not reach the launch argv: $argv"

# 3. The `--flag=value` spelling is the same option, not a silently ignored string.
out=$(run_launch --provider=opendesign_github2)
argv=$(pi_argv "$out")
grep -qF -- '--provider opendesign_github2' <<<"$argv" \
  || fail "the --provider=value spelling was not honoured: $argv"

# 4. A route the harness cannot run is REFUSED at the launch that names it, never
#    discovered at the first token. Each is a value pi does not accept.
for bad in '--provider nope' '--thinking turbo'; do
  # shellcheck disable=SC2086 # $bad is two words by design: a flag and its value
  if out=$(run_launch $bad); then
    fail "an invalid route value was accepted: $bad"
  fi
  grep -q 'ERROR' <<<"$out" || fail "an invalid route value failed without naming it: $bad"
done

# 5. An overridden configured value is ANNOUNCED, not silently discarded. The
#    kit's precedence makes a caller's value win, so a bogus configured value is
#    NOT refused on this launch -- but it must not vanish either, or a broken
#    entry stays hidden for as long as somebody keeps naming the field and
#    surfaces on the next launch that does not. Which field was stepped over is
#    what makes the message actionable.
out=$(env HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/controller" \
  PI_CTL_PROVIDER=bogus PI_CTL_MODEL=config-model PI_CTL_THINKING=high \
  bash "$LAUNCH" --print-command "${NAMED[@]}" vbpub-assay 2>&1) \
  || fail 'an overridden configured value stopped the launch instead of being announced'
grep -qF 'caller-named route overrides the configured default' <<<"$out" \
  || fail "the overridden configured value was silently discarded: $out"
grep -qF 'provider model thinking' <<<"$out" \
  || fail "the message did not name which fields were overridden: $out"

# 5b. A bogus configured value with NO override is still refused -- the default
#     is validated on the launch that actually uses it.
if out=$(env HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/controller" \
  PI_CTL_PROVIDER=bogus PI_CTL_MODEL=config-model PI_CTL_THINKING=high \
  bash "$LAUNCH" --print-command vbpub-assay 2>&1); then
  fail 'a bogus CONFIGURED provider was accepted when it was actually used'
fi

# 6. The help text documents the flags, or an operator cannot discover them.
out=$(bash "$LAUNCH" --help 2>&1)
for flag in --provider --model --thinking; do
  grep -qF -- "$flag" <<<"$out" || fail "the help does not document $flag"
done

echo 'PASS pi route override: a caller-named provider/model/thinking wins over the configured default, an unnamed launch is unchanged, invalid values are refused by name, and a broken configuration is not hidden by a named one'
