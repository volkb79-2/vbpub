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
mkdir -p "$FIXTURE_REPO/scripts/controller" "$STATE"
cp -- "$CONTROLLER_DIR/account-home.py" "$FIXTURE_REPO/scripts/controller/account-home.py"
cat > "$REGISTRY" <<'JSON'
{"accounts": {
  "opendesign:github2": {"provider": "opendesign_github2", "home": "~/.pi-opendesign-github2"},
  "anthropic:subscription": {"provider": "anthropic", "home": "~/.claude"},
  "codex:github2": {"provider": "openai-codex", "home": "~/.codex2"}
}}
JSON

run_new() {
  bash "$CONTROLLER_DIR/ctl" new "$@" --state-dir "$STATE" --repo-root "$FIXTURE_REPO" \
    --accounts-registry "$REGISTRY"
}

# No hidden account default: account-home lists candidates, but does not claim their live login state.
rc=0
run_new no-account >"$ROOT/no-account.out" 2>"$ROOT/no-account.err" || rc=$?
[[ $rc == 2 ]] || fail "new without --account exited $rc, not 2"
contains "$ROOT/no-account.err" 'opendesign:github2' 'the refusal names account-home.py registered Claude labels'
contains "$ROOT/no-account.err" 'not live login status' 'the refusal does not overstate what account-home.py knows'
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

# Existing STATE.md is named and never overwritten.
mkdir -p "$STATE/existing"
printf 'DO-NOT-OVERWRITE\n' > "$STATE/existing/STATE.md"
cp -- "$STATE/existing/STATE.md" "$ROOT/existing.before"
rc=0
run_new existing --account opendesign:github2 >"$ROOT/existing.out" 2>"$ROOT/existing.err" || rc=$?
[[ $rc == 2 ]] || fail "existing role exited $rc, not 2"
contains "$ROOT/existing.err" "$STATE/existing/STATE.md" 'the refusal names the existing STATE.md'
cmp -s "$ROOT/existing.before" "$STATE/existing/STATE.md" || fail 'existing STATE.md was overwritten'

# The complete user path: one ctl verb creates the packaged skeleton, prints a real launch command,
# and resume-read immediately recognizes the new role using only its STATE.md.
out=$(run_new fresh-controller --account opendesign:github2 2>"$ROOT/create.err") \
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
contains "$ROOT/create.out" 'registered account labels (from account-home.py): anthropic:subscription, codex:github2, opendesign:github2' \
  'the output names the registered labels without implying login status'
contains "$ROOT/create.out" 'live login state is unknown' 'the output does not claim that a registered label is authenticated'
not_contains "$ROOT/create.out" 'PRIME-fresh-controller.md created' 'ctl new does not create an unneeded PRIME file'
launch=$(grep '^RESUME_READ_STATE=' <<<"$out") || fail 'ctl new did not print the state-root environment on its launch line'
python3 - "$launch" "$FIXTURE_REPO" "$STATE" <<'PY' || fail 'the printed launch line is not the exact resolved argv and state environment'
import shlex, sys
args = shlex.split(sys.argv[1])
assert args[:2] == ["RESUME_READ_STATE=" + sys.argv[3], "CTX_STATE_DIR=" + sys.argv[3]], args
assert args[2:] == [
    "ctl", "-H", "claude", "start", "--new", "--name", "vbpub-fresh-controller",
    "--account", "opendesign:github2", "--cwd", sys.argv[2],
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
run_new partial --account opendesign:github2 >"$ROOT/partial.out" 2>"$ROOT/partial.err" || rc=$?
[[ $rc == 2 ]] || fail "existing partial directory exited $rc, not 2"
contains "$ROOT/partial.err" 'without STATE.md' 'a pre-existing empty directory is refused'
[[ ! -e $STATE/partial/STATE.md ]] || fail 'the refusal filled an existing directory'

echo 'PASS ctl-new: account refusal, no overwrite, packaged skeleton, exact launch line, resume-read loop'
