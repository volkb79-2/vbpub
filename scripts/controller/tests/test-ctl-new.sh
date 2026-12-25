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
  "codex:github2": {"provider": "openai-codex", "home": "~/.codex-github2"}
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

# CTL-163 item 2: `main` is a role like any other, so `ctl new` CREATES it. This assertion used
# to require a refusal ("reserved for the distinguished coordinator function") — the operator's
# rule 2026-12-23 is that a `main` "could exist, but it would be a controller like every other,
# just having different tasks", and creating one is not where the tasks differ. Inverted
# deliberately, with the SAME skeleton asserted, so the rule cannot pass by doing nothing.
rc=0
run_new main --account anthropic:subscription >"$ROOT/main.out" 2>"$ROOT/main.err" || rc=$?
[[ $rc == 0 ]] || fail "ctl new main exited $rc, not 0: $(cat "$ROOT/main.err")"
[[ -f $STATE/main/STATE.md ]] || fail 'ctl new main did not publish STATE.md'
# The role it created is an ORDINARY one: the packaged skeleton's headings, no main-specific shape.
for heading in '## What this role is for' '## Scope' '## First boundary'; do
  contains "$STATE/main/STATE.md" "$heading" "the main role gets the SAME skeleton as any role: $heading"
done
# ... and the launch line names the role, so the pane carries its carrier rather than guessing.
launch=$(grep '^RESUME_READ_STATE=' "$ROOT/main.out") || fail 'ctl new main printed no launch line'
[[ $launch == *'CTX_ROLE=main'* ]] || fail "the main launch line does not carry CTX_ROLE=main: $launch"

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
python3 - "$launch" "$FIXTURE_REPO" "$STATE" <<'PY' || fail 'the printed launch line is not the exact resolved argv and state/role environment'
import shlex, sys
args = shlex.split(sys.argv[1])
assert args[:3] == [
    "RESUME_READ_STATE=" + sys.argv[3],
    "CTX_STATE_DIR=" + sys.argv[3],
    # CTL-127: the ROLE is decided by the verb that launches the pane, not inferred by the
    # hook from a tmux window name (a pane that carries none resolves to main's plan file).
    "CTX_ROLE=fresh-controller",
], args
assert args[3:] == [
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
python3 - "$TMUX_LOG.new-window" "$STATE" <<'PY' || fail 'tmux was not given the custom roots and role in the constructed pane command'
import shlex, sys
argv = open(sys.argv[1], "rb").read().split(bytes([0]))[:-1]
args = [item.decode() for item in argv]
assert args[0] == "new-window", args
command = shlex.split(args[-1])
claude = command.index("claude")
assert "RESUME_READ_STATE=" + sys.argv[2] in command[:claude], command
assert "CTX_STATE_DIR=" + sys.argv[2] in command[:claude], command
# CTL-127: claude-window.sh forwards the role into the pane, so the SessionStart hook
# derives the role's OWN plan path instead of main's.
assert "CTX_ROLE=fresh-controller" in command[:claude], command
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

# --- AGC-59: the account listing expresses ABSENT, and refuses only MALFORMED -----------
# `account-home.py --list` legitimately prints an EMPTY provider and/or home: a plain
# `claude` subscription needs no account home, a gateway route needs no provider key. The
# FIRST real row is `anthropic:subscription<TAB><TAB>`, so a reader that refuses any empty
# field refuses EVERY `ctl new` call at line 1, before the caller's account is reached (the
# measured field failure). The three fixed rows below are the registry's real shapes; the
# FOURTH row is the variable under test, so each malformed shape gets its own listing (a
# refusal stops at its own line and cannot be observed past a later one).
LIST_REPO=$ROOT/list-repo
mkdir -p "$LIST_REPO/scripts/controller"
cat > "$LIST_REPO/scripts/controller/account-home.py" <<'LIST'
#!/usr/bin/env python3
"""Fixture `label<TAB>provider<TAB>home` listing; an EMPTY field means ABSENT, not corrupt."""
import os, sys
if sys.argv[1:2] != ["--list"]:
    raise SystemExit(2)
rows = [
    "anthropic:subscription\t\t",
    "codex:github2\t\t~/.codex-github2",
    "opendesign:github2\topendesign_github2\t",
]
extra = os.environ.get("FIXTURE_FOURTH_ROW", "")
if extra:
    rows.append(extra)
for row in rows:
    print(row)
LIST
chmod 0700 "$LIST_REPO/scripts/controller/account-home.py"
LIST_SCRIPT=$LIST_REPO/scripts/controller/account-home.py

# The parser ACCEPTS the three legitimate shapes, with an absent field preserved as absent.
python3 - "$CONTROLLER_DIR/ctl-new.py" "$LIST_SCRIPT" <<'PY' || fail 'a listing with an empty provider and/or home is still refused (AGC-59)'
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ctl_new_under_test", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
rows = module.account_labels(Path(sys.argv[2]), None)
assert rows == [
    ("anthropic:subscription", "", ""),
    ("codex:github2", "", "~/.codex-github2"),
    ("opendesign:github2", "opendesign_github2", ""),
], rows
PY

# Each MALFORMED shape is refused, and the message names its LINE and the rule it broke.
parse_refusal() { # <fourth row>; prints the refusal message (exit 0) or ACCEPTED (exit 3)
  FIXTURE_FOURTH_ROW=$1 python3 - "$CONTROLLER_DIR/ctl-new.py" "$LIST_SCRIPT" <<'PY'
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ctl_new_under_test", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
try:
    module.account_labels(Path(sys.argv[2]), None)
except module.Refusal as error:
    print(error)
    raise SystemExit(0)
print("ACCEPTED")
raise SystemExit(3)
PY
}
msg=$(parse_refusal $'\tprovider\t/home') || fail 'a row whose LABEL field is empty was accepted (AGC-59)'
grep -qF -- 'line 4' <<<"$msg" || fail "the empty-label refusal does not name its line: $msg"
grep -qF -- 'label field' <<<"$msg" || fail "the empty-label refusal does not name its rule: $msg"
[[ $msg != *'3 tab-separated fields'* ]] || fail "one refusal message for two different faults: $msg"
msg=$(parse_refusal $'half:row\tprovider') || fail 'a row with only TWO fields was accepted (AGC-59)'
grep -qF -- 'line 4' <<<"$msg" || fail "the two-field refusal does not name its line: $msg"
grep -qF -- '3 tab-separated fields' <<<"$msg" || fail "the two-field refusal does not name its rule: $msg"
grep -qF -- 'found 2' <<<"$msg" || fail "the two-field refusal does not say what it found: $msg"
[[ $msg != *'label field'* ]] || fail "one refusal message for two different faults: $msg"

# The END-TO-END path that failed in the field: the FIRST fixture row has an EMPTY provider
# AND home, so `ctl new` must reach the launch line instead of refusing at line 1. Every
# invocation writes its STATE.md into this test's temp state root, never the real home.
out=$(bash "$CONTROLLER_DIR/ctl" new empty-fields --account anthropic:subscription \
  --state-dir "$STATE" --repo-root "$LIST_REPO" --accounts-registry "$REGISTRY" \
  2>"$ROOT/empty-fields.err") \
  || fail "ctl new refused an account whose provider and home are empty (AGC-59 field path): $(cat "$ROOT/empty-fields.err")"
[[ -f $STATE/empty-fields/STATE.md ]] || fail 'the empty-field account path did not publish STATE.md'
launch=$(grep '^RESUME_READ_STATE=' <<<"$out") || fail 'the empty-field account path printed no launch line'
python3 - "$launch" "$LIST_REPO" "$STATE" <<'PY' || fail 'the empty-field account launch line is not the exact resolved argv'
import shlex, sys
args = shlex.split(sys.argv[1])
assert args[:3] == [
    "RESUME_READ_STATE=" + sys.argv[3],
    "CTX_STATE_DIR=" + sys.argv[3],
    "CTX_ROLE=empty-fields",
], args
assert args[3:] == [
    "ctl", "-H", "claude", "start", "--new", "--name", "vbpub-empty-fields",
    "--account", "anthropic:subscription", "--cwd", sys.argv[2],
], args
PY

echo 'PASS ctl-new: account refusal, no overwrite, packaged skeleton, exact launch line, absent account fields, resume-read loop'
