#!/usr/bin/env bash
# Direct witnesses for pi-ctl-wait.sh (the detached waiter for pi-ctl-launch.sh's current-pane
# path): readiness -> registration commit -> session file; commit failure -> loud error, exit 2,
# session file NOT written; paste failure -> NO "pasted UNSENT" success line, distinct failure
# line, exit 2. Uses a fake tmux only (no server, no pi, no model).
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/pi-ctl-wait-test.XXXXXX")
cleanup() { rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

WAIT=${PI_CTL_WAIT_SCRIPT:-$CONTROLLER_DIR/pi-ctl-wait.sh}
[[ -f $WAIT ]] || fail 'pi-ctl-wait.sh is missing'
BIN=$ROOT/bin; mkdir -p "$BIN"
# Fake tmux: display-message answers pane_dead (0 alive / 1 dead); load-buffer/paste-buffer exit 0
# unless WAIT_PASTE_FAIL names the failing subcommand.
cat > "$BIN/tmux" <<'TMUX'
#!/usr/bin/env bash
set -uo pipefail
printf '%s\0' "$@" >> "${WAIT_TMUX_ARGV:?}"
case ${1-} in
  display-message)
    fmt=${!#}
    case $fmt in
      '#{pane_dead}') printf '%s\n' "${WAIT_PANE_DEAD:-0}"; exit 0 ;;
      *) printf '%%1\n'; exit 0 ;;
    esac ;;
  load-buffer|paste-buffer)
    [[ ${WAIT_PASTE_FAIL:-} == "$1" ]] && exit 1
    exit 0 ;;
  capture-pane)
    # The pi composer geometry pi-resume-lib.sh pi_parse/pi_state_of reads: footer NN.N%/NNNk,
    # flat bottom rule, top rule, editor region between the rules. WAIT_COMPOSER selects the
    # evidence: empty (idle+empty, the only pasteable state), text (draft in the composer),
    # busy (status label on the top rule).
    rule=$(printf '\xe2\x94\x80%.0s' $(seq 40))
    case ${WAIT_COMPOSER:-empty} in
      empty) printf 'out\n%s\n%s\n/tmp • probe\n0.0%%/328k (auto)  model\n' "$rule" "$rule" ;;
      text) printf 'out\n%s\nhalf typed draft\n%s\n/tmp • probe\n0.0%%/328k (auto)  model\n' "$rule" "$rule" ;;
      busy) printf 'out\n%s Working %s\n%s\n/tmp • probe\n0.0%%/328k (auto)  model\n' "$rule" "$rule" "$rule" ;;
      *) exit 2 ;;
    esac
    exit 0 ;;
  *) exit 2 ;;
esac
TMUX
chmod 0700 "$BIN/tmux"

# A state root with a prepared topic (ctl-start.py prepare creates the session dir + marker
# WITHOUT registering; the waiter's commit is what registers).
STATE=$ROOT/state
mkdir -p "$ROOT/repo/scripts/controller"
cp -- "$CONTROLLER_DIR/ctl-start.py" "$CONTROLLER_DIR/ctl-compact.py" "$CONTROLLER_DIR/ctl-prime.py" \
  "$ROOT/repo/scripts/controller/"
mkdir -p "$ROOT/repo/agctl/src/agctl/templates"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-state.md" \
  "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-prime.md" "$ROOT/repo/agctl/src/agctl/templates/"
: > "$ROOT/repo/agctl/src/agctl/__init__.py"
mkdir -p "$ROOT/repo/agctl/src/agctl/controller"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/__init__.py" "$ROOT/repo/agctl/src/agctl/__init__.py"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/controller/__init__.py" "$CONTROLLER_DIR/../../agctl/src/agctl/controller/persistence.py" "$ROOT/repo/agctl/src/agctl/controller/"
TOPIC=waittopic
SESSION=vbpub-waittopic-1
python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" prepare --topic "$TOPIC" --session-id "$SESSION" \
  --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>&1 || fail 'fixture prepare failed'
[[ ! -e $STATE/sessions/index.tsv ]] || fail 'fixture prepare unexpectedly registered the session'
SESSION_FILE=$ROOT/session-file
READY_FILE=$ROOT/ready
TOKEN=tok-1
PROSE=$ROOT/seed-prose.md
printf 'seed prose marker\n' > "$PROSE"
export WAIT_TMUX_ARGV=$ROOT/tmux.argv

run_wait() { # $1 state root; env WAIT_* overrides read by direct env prefix
  local state_root=${1:-$STATE}
  env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" WAIT_TMUX_ARGV="$WAIT_TMUX_ARGV" \
    WAIT_PANE_DEAD="${WAIT_PANE_DEAD:-0}" WAIT_PASTE_FAIL="${WAIT_PASTE_FAIL:-}" \
    WAIT_COMPOSER="${WAIT_COMPOSER:-empty}" \
    bash "$WAIT" '%1' "$READY_FILE" "$TOKEN" "${WAIT_TIMEOUT:-2}" "$SESSION_FILE" "$SESSION" "$TOPIC" \
      "vbpub-$TOPIC" "${WAIT_PROSE:-}" "$state_root" "$ROOT/repo" "${WAIT_RECEIPT:-}"
}

# 1. Ready path: the waiter commits AFTER readiness, registers the prepared session, THEN writes
#    the session file.
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
: > "$WAIT_TMUX_ARGV"
rc=0
WAIT_RECEIPT=$ROOT/ok.receipt run_wait "$STATE" >"$ROOT/commit-ok.out" 2>&1 || rc=$?
[[ $rc -eq 0 ]] || fail "ready path waiter exited $rc: $(cat "$ROOT/commit-ok.out")"
# Finding 4: the waiter prints its ordered receipts and writes the receipt file atomically.
grep -q '^receipt: session-ready ' "$ROOT/commit-ok.out" || fail 'waiter did not print receipt: session-ready'
grep -q '^receipt: registration-committed ' "$ROOT/commit-ok.out" || fail 'waiter did not print receipt: registration-committed'
[[ -f $ROOT/ok.receipt ]] || fail 'waiter did not write its receipt file'
grep -q '^final status=ok rc=0 reason=none$' "$ROOT/ok.receipt" || fail "receipt file lacks final status=ok: $(cat "$ROOT/ok.receipt")"
compgen -G "$ROOT/ok.receipt.tmp.*" >/dev/null && fail 'waiter left a receipt temp file behind'
[[ $(stat -c %a "$ROOT/ok.receipt") == 600 ]] || fail 'receipt file is not mode 0600'
ready_line=$(grep -n '^receipt: session-ready' "$ROOT/commit-ok.out" | cut -d: -f1)
commit_line=$(grep -n '^receipt: registration-committed' "$ROOT/commit-ok.out" | cut -d: -f1)
(( ready_line < commit_line )) || fail 'waiter printed registration-committed before session-ready'
grep -q $'^waittopic\t' "$STATE/sessions/index.tsv" || fail 'waiter ready path did not commit/register the session'
[[ $(<"$SESSION_FILE") == "$SESSION" ]] || fail 'waiter did not write the session file after commit'

# 2. Commit failure: the session dir is missing -> ctl-start.py commit refuses -> waiter exits 2
#    with a loud ERROR and writes NO session file.
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
BAD_STATE=$ROOT/state-empty
mkdir -p "$BAD_STATE/sessions"
rc=0
run_wait "$BAD_STATE" >"$ROOT/commit-fail.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "commit failure rc was $rc (want 2)"
grep -Fq 'ERROR: registration commit failed' "$ROOT/commit-fail.out" || fail 'commit failure did not report loudly'
[[ ! -e $SESSION_FILE ]] || fail 'commit failure wrote the session file'

# 3. Paste failure: load-buffer/paste-buffer non-zero -> NO "pasted UNSENT" success line, a
#    distinct failure line naming NOT pasted, exit 2 (session file already written by then).
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
rc=0
WAIT_PROSE=$PROSE WAIT_PASTE_FAIL=paste-buffer run_wait "$STATE" >"$ROOT/paste-fail.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "paste failure rc was $rc (want 2)"
if grep -q 'pasted UNSENT' "$ROOT/paste-fail.out"; then fail 'paste failure claimed the prose was pasted UNSENT'; fi
grep -Fq 'could not paste the seed prose' "$ROOT/paste-fail.out" || fail 'paste failure did not print a distinct failure line'
grep -Fq 'NOT pasted' "$ROOT/paste-fail.out" || fail 'paste failure did not say NOT pasted'
grep -q '^receipt: seed-not-pasted reason=paste-failed artifact=' "$ROOT/paste-fail.out" || fail 'paste failure did not print the seed-not-pasted receipt with reason and artifact'
grep -Fq "$PROSE" "$ROOT/paste-fail.out" || fail 'paste failure receipt did not name the saved artifact path'

# 4. Paste success: both tmux calls succeed -> success line printed once, after the paste.
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
rc=0
WAIT_PROSE=$PROSE WAIT_PASTE_FAIL='' run_wait "$STATE" >"$ROOT/paste-ok.out" 2>&1 || rc=$?
[[ $rc -eq 0 ]] || fail "paste-success waiter exited $rc: $(cat "$ROOT/paste-ok.out")"
grep -Fq 'pasted UNSENT' "$ROOT/paste-ok.out" || fail 'paste success did not report pasted UNSENT'
grep -Fq 'Enter NOT sent' "$ROOT/paste-ok.out" || fail 'paste success did not say Enter not sent'
grep -q '^receipt: seed-pasted-unsent ' "$ROOT/paste-ok.out" || fail 'paste success did not print receipt: seed-pasted-unsent'
commit_line=$(grep -n '^receipt: registration-committed' "$ROOT/paste-ok.out" | cut -d: -f1)
paste_line=$(grep -n '^receipt: seed-pasted-unsent' "$ROOT/paste-ok.out" | cut -d: -f1)
[[ -n $commit_line ]] || fail 'paste success lacks registration-committed receipt (commit must precede paste)'
(( commit_line < paste_line )) || fail 'waiter pasted the seed before committing the registration (one order: commit then paste)'

# 4b. Session file contract: content is `<sid>\n` (one line), mode 0600, and the temp file is gone.
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
run_wait "$STATE" >"$ROOT/session-contract.out" 2>&1 || fail "session-contract waiter failed: $(cat "$ROOT/session-contract.out")"
[[ $(od -An -tx1 "$SESSION_FILE" | tr -d ' \n') == "$(printf '%s\n' "$SESSION" | od -An -tx1 | tr -d ' \n')" ]] \
  || fail 'session file content is not exactly <session_id> followed by a newline'
[[ $(stat -c %a "$SESSION_FILE") == 600 ]] || fail "session file mode is $(stat -c %a "$SESSION_FILE"), want 600"
compgen -G "$SESSION_FILE.tmp.*" >/dev/null && fail 'session temp file was left behind'

# 5. Never ready (timeout): exit 2, no session file.
rm -f "$SESSION_FILE" "$READY_FILE"
rc=0
WAIT_TIMEOUT=1 run_wait "$STATE" >"$ROOT/timeout.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "timeout rc was $rc (want 2)"
grep -Fq 'did not signal extension session_start' "$ROOT/timeout.out" || fail 'timeout did not report its own message'
[[ ! -e $SESSION_FILE ]] || fail 'timeout wrote the session file'

# 6. Source-order guard for pi-ctl-launch.sh's paste block (MINOR 7): the success line must come
#    AFTER the tmux load-buffer/paste-buffer failure check.
launch=$CONTROLLER_DIR/pi-ctl-launch.sh
fail_line=$(grep -n 'tmux could not paste the seed prose' "$launch" | head -1 | cut -d: -f1)
ok_line=$(grep -n 'seed prose pasted UNSENT' "$launch" | head -1 | cut -d: -f1)
[[ -n $fail_line && -n $ok_line ]] || fail 'pi-ctl-launch.sh paste lines missing'
(( fail_line < ok_line )) || fail 'pi-ctl-launch.sh prints the paste success line before/without the failure check'

# 7. Wrong token (a ready file exists but names another token): timeout, exit 2, session file UNCHANGED.
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$SESSION" > "$SESSION_FILE"
before=$(cat "$SESSION_FILE")
printf '%s\n' other-token > "$READY_FILE"
rc=0
WAIT_TIMEOUT=1 run_wait "$STATE" >"$ROOT/wrong-token.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "wrong-token rc was $rc (want 2)"
grep -Fq 'did not signal extension session_start within 1 seconds' "$ROOT/wrong-token.out" || fail 'wrong token did not time out with its own message'
[[ $(cat "$SESSION_FILE") == "$before" ]] || fail 'wrong token changed the session file'

# 8. Pane dead BEFORE ready: exit 2, names "exited before signalling", session file unchanged.
rm -f "$READY_FILE"
before=$(cat "$SESSION_FILE")
rc=0
WAIT_PANE_DEAD=1 WAIT_TIMEOUT=1 run_wait "$STATE" >"$ROOT/dead-before.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "dead-before-ready rc was $rc (want 2)"
grep -Fq 'exited before signalling extension session_start' "$ROOT/dead-before.out" || fail 'dead-before-ready did not name the exit ("exited before signalling")'
[[ $(cat "$SESSION_FILE") == "$before" ]] || fail 'dead-before-ready changed the session file'

# 9. Token appears but the pane dies afterwards: exit 2, names "no longer running", session file unchanged.
rm -f "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
before=$(cat "$SESSION_FILE")
rc=0
WAIT_PANE_DEAD=1 run_wait "$STATE" >"$ROOT/dead-after.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "dead-after-ready rc was $rc (want 2)"
grep -Fq 'signalled extension session_start but its pane is no longer running' "$ROOT/dead-after.out" || fail 'dead-after-ready did not name the dead pane'
[[ $(cat "$SESSION_FILE") == "$before" ]] || fail 'dead-after-ready changed the session file'

# 10. Registration commit never happens BEFORE readiness: on timeout the index.tsv is NOT created.
STATE_FRESH=$ROOT/state-fresh
mkdir -p "$ROOT/repo/scripts/controller"
python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" prepare --topic freshwait --session-id freshsid \
  --state-dir "$STATE_FRESH" --repo-root "$ROOT/repo" >/dev/null 2>&1 || fail 'fresh fixture prepare failed'
rm -f "$READY_FILE" "$SESSION_FILE"
rc=0
WAIT_TIMEOUT=1 run_wait "$STATE_FRESH" >"$ROOT/commit-not-before.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "commit-not-before-ready rc was $rc (want 2)"
[[ ! -e $STATE_FRESH/sessions/index.tsv ]] || fail 'the waiter committed the registration BEFORE readiness'

# 11. Empty-composer evidence (finding 4): the seed is pasted ONLY when the pi composer probe
#     shows an idle, empty editor region. A draft in the composer (probe 2) keeps the saved
#     artifact, prints seed-not-pasted reason=composer-has-text, makes NO paste call, exits 2.
rm -f "$SESSION_FILE" "$READY_FILE" "$ROOT/not-pasted.receipt"
printf '%s\n' "$TOKEN" > "$READY_FILE"
: > "$WAIT_TMUX_ARGV"
rc=0
WAIT_PROSE=$PROSE WAIT_PASTE_FAIL='' WAIT_COMPOSER=text WAIT_RECEIPT=$ROOT/not-pasted.receipt run_wait "$STATE" >"$ROOT/composer-text.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "composer-has-text rc was $rc (want 2)"
grep -q '^receipt: seed-not-pasted reason=composer-has-text artifact=' "$ROOT/composer-text.out" || fail "composer-has-text did not print its receipt: $(cat "$ROOT/composer-text.out")"
grep -q 'pasted UNSENT' "$ROOT/composer-text.out" && fail 'composer-has-text claimed the prose was pasted'
if tr '\0' '\n' < "$WAIT_TMUX_ARGV" | grep -qx 'paste-buffer'; then fail 'composer-has-text called paste-buffer on a non-empty composer'; fi
grep -q '^final status=failed rc=2 reason=composer-has-text$' "$ROOT/not-pasted.receipt" || fail "failed receipt file lacks its status: $(cat "$ROOT/not-pasted.receipt")"
# 12. A busy top rule (status label on the rule) is not idle evidence: reason=composer-not-idle.
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
: > "$WAIT_TMUX_ARGV"
rc=0
WAIT_PROSE=$PROSE WAIT_PASTE_FAIL='' WAIT_COMPOSER=busy WAIT_TIMEOUT=1 run_wait "$STATE" >"$ROOT/composer-busy.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "composer-not-idle rc was $rc (want 2)"
grep -q '^receipt: seed-not-pasted reason=composer-not-idle artifact=' "$ROOT/composer-busy.out" || fail 'composer-not-idle did not print its receipt'
if tr '\0' '\n' < "$WAIT_TMUX_ARGV" | grep -qx 'paste-buffer'; then fail 'composer-not-idle called paste-buffer on a busy composer'; fi
[[ -f $PROSE ]] || fail 'composer-not-idle discarded the saved seed artifact'

echo 'PASS pi-ctl-wait: ready commits+registers then writes session file, receipts ordered + atomic receipt file, empty-composer evidence gates the paste, commit failure loud+no session file, paste failure has no success line, timeout exits 2'
