#!/usr/bin/env bash
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
REPO_ROOT=$(cd -- "$CONTROLLER_DIR/../.." && pwd -P)
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/ctl-new-test.XXXXXX")
cleanup() { rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }

FIXTURE_REPO=$ROOT/repo
STATE="$ROOT/state root"
REGISTRY=$ROOT/model-defaults.json
BIN=$ROOT/bin
HOME=$ROOT/home
mkdir -p "$FIXTURE_REPO/scripts/controller" "$STATE" "$BIN" "$HOME"
export HOME PATH="$BIN:$PATH" FAKE_STATUS_LOG=$ROOT/status.log TMUX_LOG=$ROOT/tmux
cp -- "$CONTROLLER_DIR/account-home.py" "$FIXTURE_REPO/scripts/controller/account-home.py"
cat > "$REGISTRY" <<'JSON'
{"accounts": {
  "opendesign:github2": {"provider": "opendesign_github2", "home": "~/.pi-opendesign-github2"},
  "anthropic:subscription": {"provider": "anthropic", "home": "~/.claude"},
  "anthropic:logged-out": {"provider": "anthropic", "home": "~/.claude-logged-out"},
  "codex:github2": {"provider": "openai-codex", "home": "~/.codex2"}
}}
JSON
cat > "$BIN/claude" <<'CLAUDE'
#!/usr/bin/env bash
if [[ ${1-} == auth && ${2-} == status && ${3-} == --json ]]; then
  printf '%s\n' "${CLAUDE_CONFIG_DIR:-unset}" >> "$FAKE_STATUS_LOG"
  case ${CLAUDE_CONFIG_DIR:-} in
    *logged-out) printf '{"loggedIn":false}\n' ;;
    *unknown) printf '{"result":"unavailable"}\n' ;;
    *) printf '{"loggedIn":true}\n' ;;
  esac
  exit 0
fi
exit 0
CLAUDE
cat > "$BIN/tmux" <<'TMUX'
#!/usr/bin/env bash
set -uo pipefail
printf '%s\0' "$@" > "$TMUX_LOG.$1"
case ${1-} in
  display-message)
    format=${!#}
    case $format in
      '#{session_name}') printf 'fixture-session\n' ;;
      '#{pane_dead}') printf '0\n' ;;
      *) exit 2 ;;
    esac ;;
  new-window) printf '%%42\n' ;;
  set-option) exit 0 ;;
  capture-pane) printf '──────────────────────────────\n❯ \n──────────────────────────────\n' ;;
  *) exit 2 ;;
esac
TMUX
cat > "$BIN/ctl" <<'CTL'
#!/usr/bin/env bash
exec bash "$CONTROLLER_DIR/ctl" "$@"
CTL
chmod 0700 "$BIN/claude" "$BIN/tmux" "$BIN/ctl"

run_new() {
  bash "$CONTROLLER_DIR/ctl" new "$@" --state-dir "$STATE" --repo-root "$FIXTURE_REPO" \
    --accounts-registry "$REGISTRY"
}

# No hidden account default: every Claude label is reported with its live status or explicit unknown.
rc=0
run_new no-account >"$ROOT/no-account.out" 2>"$ROOT/no-account.err" || rc=$?
[[ $rc == 2 ]] || fail "new without --account exited $rc, not 2"
contains "$ROOT/no-account.err" 'anthropic:subscription login: logged in' 'the refusal reports Claude auth status for the exact account home'
contains "$ROOT/no-account.err" 'opendesign:github2 login: unknown' 'the refusal labels the unsupported gateway login as unknown'
grep -Fxq -- "$HOME/.claude" "$FAKE_STATUS_LOG" || fail 'the live probe uses the selected account home'
grep -Fxq -- "$HOME/.claude-logged-out" "$FAKE_STATUS_LOG" || fail 'the live probe distinguishes another account home'
[[ ! -e $STATE/no-account/STATE.md ]] || fail 'missing account selection left a STATE.md behind'

# `main` is a distinguished reader function, not a project role that ctl new can register.
rc=0
run_new main --account opendesign:github2 >"$ROOT/main.out" 2>"$ROOT/main.err" || rc=$?
[[ $rc == 2 ]] || fail "ctl new main exited $rc, not 2"
contains "$ROOT/main.err" 'reserved for the distinguished coordinator function' 'main is refused with its special-function reason'
[[ ! -e $STATE/main/STATE.md ]] || fail 'ctl new main created an unreadable project role'

# An unregistered account is refused before the role directory appears.
rc=0
run_new unknown --account anthropic:missing >"$ROOT/unknown.out" 2>"$ROOT/unknown.err" || rc=$?
[[ $rc == 2 ]] || fail "unknown account exited $rc, not 2"
contains "$ROOT/unknown.err" 'not listed by account-home.py' 'an unknown account is named as the reason'
[[ ! -e $STATE/unknown/STATE.md ]] || fail 'an unknown account left a STATE.md behind'

# A known logged-out or unverified label cannot produce a launch line or role state.
for account in anthropic:logged-out opendesign:github2; do
  rc=0
  run_new "refused-${account##*:}" --account "$account" >"$ROOT/refused.out" 2>"$ROOT/refused.err" || rc=$?
  [[ $rc == 2 ]] || fail "unready account $account exited $rc, not 2"
  contains "$ROOT/refused.err" "$account login:" "the refusal names the current login state for $account"
  [[ ! -e $STATE/refused-${account##*:}/STATE.md ]] || fail "unready account $account left a STATE.md behind"
done
contains "$ROOT/refused.err" 'login: unknown' 'an account without a live probe is visibly unknown'

# Existing STATE.md is named and never overwritten.
mkdir -p "$STATE/existing"
printf 'DO-NOT-OVERWRITE\n' > "$STATE/existing/STATE.md"
cp -- "$STATE/existing/STATE.md" "$ROOT/existing.before"
rc=0
run_new existing --account anthropic:subscription >"$ROOT/existing.out" 2>"$ROOT/existing.err" || rc=$?
[[ $rc == 2 ]] || fail "existing role exited $rc, not 2"
contains "$ROOT/existing.err" "$STATE/existing/STATE.md" 'the refusal names the existing STATE.md'
cmp -s "$ROOT/existing.before" "$STATE/existing/STATE.md" || fail 'existing STATE.md was overwritten'

# The complete user path: one ctl verb creates the packaged skeleton, prints a real launch command,
# and resume-read immediately recognizes the new role using only its STATE.md.
out=$(run_new fresh-controller --account anthropic:subscription 2>"$ROOT/create.err") \
  || fail "ctl new failed: $(cat "$ROOT/create.err")"
[[ -f $STATE/fresh-controller/STATE.md ]] || fail 'ctl new did not publish STATE.md'
for heading in '## What this role is for' '## Scope' '## First boundary' '## Handover numbering'; do
  contains "$STATE/fresh-controller/STATE.md" "$heading" "packaged skeleton has $heading"
done
contains "$STATE/fresh-controller/STATE.md" '## RESUME HERE #1' 'skeleton gives the first expected handover number'
# `contains`/`not_contains` grep a FILE, so the captured stdout is written to one
# first. Passing the STRING made `grep -qF` read a path that does not exist: the
# positive assertion could never pass, and the negative one always "passed" -- a
# false green in exactly the place this suite exists to prove.
printf '%s\n' "$out" > "$ROOT/create.out"
contains "$ROOT/create.out" "$STATE/fresh-controller/PRIME.md when present; you can add that file later" \
  'the output explains the PRIME fallback under the actual state root'
contains "$ROOT/create.out" 'anthropic:subscription login: logged in' 'the output names the live authenticated Claude account'
contains "$ROOT/create.out" 'opendesign:github2 login: unknown' 'the output labels the unsupported Open Design identity probe'
not_contains "$ROOT/create.out" 'PRIME-fresh-controller.md created' 'ctl new does not create an unneeded PRIME file'
[[ ! -e $STATE/fresh-controller/PRIME.md ]] || fail 'ctl new claimed not to create PRIME.md but left one on disk'
launch=$(grep '^RESUME_READ_STATE=' <<<"$out") || fail 'ctl new did not print the state-root environment on its launch line'
python3 - "$launch" "$FIXTURE_REPO" "$STATE" <<'PY' || fail 'the printed launch line is not the exact resolved argv and state environment'
import shlex, sys
args = shlex.split(sys.argv[1])
assert args[:2] == ["RESUME_READ_STATE=" + sys.argv[3], "CTX_STATE_DIR=" + sys.argv[3]], args
assert args[2:] == [
    "ctl", "-H", "claude", "start", "--new", "--name", "vbpub-fresh-controller",
    "--account", "anthropic:subscription", "--cwd", sys.argv[2],
], args
assert "<" not in sys.argv[1] and ">" not in sys.argv[1], sys.argv[1]
PY
read_state_env=$(python3 - "$launch" <<'PY' || fail 'printed launch line omitted RESUME_READ_STATE'
import shlex, sys
args = shlex.split(sys.argv[1])
print(next(arg for arg in args if arg.startswith("RESUME_READ_STATE=")))
PY
)
ctx_state_env=$(python3 - "$launch" <<'PY' || fail 'printed launch line omitted CTX_STATE_DIR'
import shlex, sys
args = shlex.split(sys.argv[1])
print(next(arg for arg in args if arg.startswith("CTX_STATE_DIR=")))
PY
)
# Execute the exact launch line through a fake ctl/tmux boundary. The last argument given to
# tmux new-window is the command the new pane will run; it must carry BOTH custom state roots.
env -i HOME="$HOME" PATH="$BIN:/usr/bin:/bin" CONTROLLER_DIR="$CONTROLLER_DIR" \
  TMUX_LOG="$TMUX_LOG" CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription \
  CTL_CLAUDE_WINDOW_READY_SECONDS=1 bash -c "$launch" >"$ROOT/pane.out" 2>"$ROOT/pane.err" \
  || fail "the printed launch command did not reach tmux: $(cat "$ROOT/pane.err")"
python3 - "$TMUX_LOG.new-window" "$STATE" <<'PY' || fail 'tmux was not given the custom roots in the constructed pane command'
import shlex, sys
argv = open(sys.argv[1], "rb").read().split(bytes([0]))[:-1]
args = [item.decode() for item in argv]
assert args[0] == "new-window", args
command = shlex.split(args[-1])
claude = command.index("claude")
assert "RESUME_READ_STATE=" + sys.argv[2] in command[:claude], command
assert "CTX_STATE_DIR=" + sys.argv[2] in command[:claude], command
PY
mkdir -p "$ROOT/different-cwd"
(cd "$ROOT/different-cwd" && env "$read_state_env" "$ctx_state_env" RESUME_READ_REPO="$REPO_ROOT" \
  bash "$CONTROLLER_DIR/resume-read.sh" fresh-controller >"$ROOT/read.out" 2>"$ROOT/read.err") \
  || fail 'the printed launch environment did not let resume-read find its custom state root from another cwd'
contains "$ROOT/read.out" '== ' 'resume-read printed its slices'
contains "$ROOT/read.out" 'What this role is for' 'resume-read printed the packaged STATE slice'
contains "$ROOT/read.out" 'First boundary' 'resume-read printed the first-boundary prompt'

# A directory without STATE.md is not a registered role and cannot be commandeered.
mkdir -p "$STATE/partial"
rc=0
run_new partial --account anthropic:subscription >"$ROOT/partial.out" 2>"$ROOT/partial.err" || rc=$?
[[ $rc == 2 ]] || fail "existing partial directory exited $rc, not 2"
contains "$ROOT/partial.err" 'without STATE.md' 'a pre-existing empty directory is refused'
[[ ! -e $STATE/partial/STATE.md ]] || fail 'the refusal filled an existing directory'

echo 'PASS ctl-new: account refusal, no overwrite, packaged skeleton, exact launch line, resume-read loop'
