#!/usr/bin/env bash
set -uo pipefail
# The OTHER half of CTL-179: `ctl hop-off` writes the marker, but the WATCHER is what acts on it.
# A python witness can only prove the marker matches the anchor it computed; it cannot prove
# ctl-keepalive.sh SKIPS the session, which is the outcome the operator bought. This file proves
# the outcome end to end on the watcher's own source (`KEEPALIVE_SOURCE_ONLY=1`, `poll_once`), with
# fixtures for the session records, the transcript and the keepalive home. Nothing here touches the
# real ~/controller or ~/.claude: every path is redirected through the watcher's documented seams.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
WATCHER=$SCRIPT_DIR/../ctl-keepalive.sh
HOP_OFF=${CTL_HOP_OFF_SCRIPT:-$SCRIPT_DIR/../ctl-hop-off.py}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/ctl-hop-off-watcher-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; [[ -f $ROOT/out ]] && { echo "--out--"; cat "$ROOT/out"; }; [[ -f $ROOT/err ]] && { echo "--err--"; cat "$ROOT/err"; }; exit 1; }

[[ -f $WATCHER ]] || fail "watcher not found: $WATCHER"
[[ -f $HOP_OFF ]] || fail "ctl-hop-off.py not found: $HOP_OFF"

HOME_DIR=$ROOT/home
SESSIONS=$ROOT/sessions
PROJECTS=$ROOT/projects
PROC=$ROOT/proc
# CTL-180: the watcher resolves the target through `tmux display -p`, so this whole file needs a tmux
# whose answer agrees with the session record. A shim is on PATH for that reason -- NOT to avoid
# tmux, but so the check is a fixture value and not this host's live pane layout.
BIN=$ROOT/bin
SID=aaaaaaaa-1111-2222-3333-444444444444
CWD=/workspaces/x
mkdir -p "$HOME_DIR/logs" "$HOME_DIR/locks" "$HOME_DIR/keepalive" "$SESSIONS" \
         "$PROJECTS/${CWD//\//-}" "$PROC/7" "$BIN"
cat > "$BIN/tmux" <<'SHIM'
#!/usr/bin/env bash
# Only `display -p` is needed: the watcher resolves the target through it and refuses an unresolved
# answer as pane-mismatch. The pane id, session name and width all come from the fixture record.
printf '%s\n' "$TMUX_DISPLAY_ANSWER"
SHIM
chmod +x "$BIN/tmux"

# The transcript: one assistant record that carries usage. Its timestamp IS the anchor the watcher
# computes, and therefore the value the marker must hold to be honoured. It must ALSO sit inside the
# route's eligible ping window, which for the configured Open Design model is 6000..6600 s old
# (the typed controller configuration's keepalive observations). The model id is READ from `.env.controller` (operator rule: a model id lives
# in config, not in a script) -- the policy key is the configured id, so a literal here silently
# becomes `ttl unknown` on the next rename. So it is anchored RELATIVE TO NOW, not to a fixed date:
# a hard-coded anchor was already 4 hours stale when this file was first run, and the watcher
# correctly skipped it -- a fixture defect that reads exactly like the failure the test is looking for.
ANCHOR=$(date -u -d '-6300 seconds' '+%Y-%m-%dT%H:%M:%SZ')
CONFIG_MODEL=$(sed -n 's/^PI_MODEL=//p' "$SCRIPT_DIR/../.env.controller")
[[ -n $CONFIG_MODEL ]] || fail 'PI_MODEL is absent from .env.controller: the fixture has no model to model'
# `promptCacheRequested` and `requestedModel` are PRODUCTION fields the watcher requires: without
# them `analyze` reports `requested=unknown` and the route gate refuses before anything else can be
# measured (a fixture that omits them fails for a reason that looks like the bug under test).
printf '%s\n' "{\"type\":\"assistant\",\"timestamp\":\"$ANCHOR\",\"promptCacheRequested\":\"1h\",\"requestedModel\":\"$CONFIG_MODEL\",\"message\":{\"usage\":{\"input_tokens\":1000},\"model\":\"$CONFIG_MODEL\"}}" \
  > "$PROJECTS/${CWD//\//-}/$SID.jsonl"
# The live session record: coverage is decided by its NAME (measured: the id is a bare UUID).
printf '%s\n' "{\"pid\":7,\"procStart\":\"4242\",\"sessionId\":\"$SID\",\"name\":\"vbpub-platform\",\"cwd\":\"$CWD\",\"tmux\":\"s:@0.%9\"}" \
  > "$SESSIONS/7.json"
# The process the record claims to be. /proc/<pid>/comm must say `claude` -- the watcher refuses
# anything else as `dead-or-not-claude` BEFORE it ever compares procStart (measured: without it the
# control case logged that skip and the whole fixture proved nothing). procStart is then field 20 of
# the post-comm remainder, which is what BOTH the watcher's bash `${f[19]}` and the verb's
# `fields[19]` read.
mkdir -p "$PROC/7"
printf 'claude\n' > "$PROC/7/comm"
# Fields after `comm`: state, ppid, pgrp, session, tty, tpgid, flags, then indices 7..19, so the
# START TIME sits at index 19 -- the same index the watcher reads. (An off-by-one here is invisible
# once a skip line is all the assertion looks at, which is exactly how this fixture first lied.)
printf '%s\n' "7 (claude) S 1 7 7 0 -1 4194560 1 2 3 4 5 6 7 8 9 10 11 12 4242 15 16" \
  > "$PROC/7/stat"

# Run one watcher poll from its OWN source, with every path seam redirected.
# TWO GUARDS DECIDE HOW THE WATCHER CAN BE SOURCED, and both must be honoured or the file silently
# does nothing:
#   * `KEEPALIVE_SOURCE_ONLY=1` returns early ONLY when `BASH_SOURCE[0] != $0` -- so the watcher must
#     NOT be $0;
#   * the `--once` usage guard refuses ANY positional argument (`$# -eq 0` required).
# So the path travels in the ENVIRONMENT, not in `$1`, and `$#` stays zero. Measured: with `$1` the
# usage line printed and every assertion below "passed" against an empty log.
watcher_poll() {
  env -i PATH="$BIN:$PATH" TMUX_DISPLAY_ANSWER="%9 s 100" HOME="$ROOT/home" KEEPALIVE_SCRIPT="$WATCHER" \
    KEEPALIVE_HOME="$HOME_DIR" KEEPALIVE_SESSIONS_DIR="$SESSIONS" \
    KEEPALIVE_PROJECTS_DIR="$PROJECTS" KEEPALIVE_PROC="$PROC" \
    KEEPALIVE_SOURCE_ONLY=1 KEEPALIVE_POLL=1 \
    bash -c 'source "$KEEPALIVE_SCRIPT"; stop=0; poll_once' > "$ROOT/out" 2> "$ROOT/err"
}
# The watcher's skip lines are logged on CHANGE only, so a re-run that repeats itself writes nothing:
# clear the log before each poll or an earlier line answers for a later state (the defect this
# whole file exists to avoid).
clear_log() { : > "$HOME_DIR/logs/keepalive.log"; }

# 1. NO MARKER: the poll must reach `handle` for this session (control case -- proves the fixture
#    is live and covered, so a later "no line" means the marker worked rather than that nothing ran).
clear_log
watcher_poll
grep -q 'vbpub-platform' "$HOME_DIR/logs/keepalive.log" || fail "control: the watcher did not even reach the session (fixture is not live/covered); log: $(cat "$HOME_DIR/logs/keepalive.log")"
# A line naming the role is NOT enough: every skip line names it too. The control is only a control
# if the watcher got PAST liveness, coverage, the pane and the cap and actually tried to ping.
for wrong in dead-or-not-claude pid-reused no-tmux-pane no-jsonl jsonl-unreadable no-anchor \
             ttl\ unknown duplicate-name pane-mismatch pane-narrow context\ ; do
  grep -qF -- "$wrong" "$HOME_DIR/logs/keepalive.log" && fail "control: the fixture was skipped for '$wrong', so it proves nothing: $(cat "$HOME_DIR/logs/keepalive.log")"
done
grep -q 'aborted-for-this-anchor' "$HOME_DIR/logs/keepalive.log" && fail "control: the session was aborted with no marker"

# 2. A MARKER WITH THE WRONG ANCHOR IS INERT (the failure this tool must never produce: a receipt
#    that claims warming stopped while it continues).
printf '%s\n' '2026-12-23T22:00:00Z' > "$HOME_DIR/keepalive/$SID.abort"
clear_log
watcher_poll
grep -q 'aborted-for-this-anchor' "$HOME_DIR/logs/keepalive.log" && fail "a marker at the WRONG anchor was honoured; the watcher compares against the live anchor"

# 3. THE MARKER `ctl hop-off` WRITES IS THE ONE THE WATCHER OBEYS. Written by the real verb, with
#    the same seams, so the anchor it computes is measured against the watcher's own.
env -i PATH="$PATH" HOME="$ROOT/home" CONTROLLER_HOME="$HOME_DIR" \
  KEEPALIVE_SESSIONS_DIR="$SESSIONS" KEEPALIVE_PROJECTS_DIR="$PROJECTS" KEEPALIVE_PROC="$PROC" \
  python3 "$HOP_OFF" --session-id "$SID" --cwd "$CWD" > "$ROOT/verb" 2> "$ROOT/err"
RC=$?
[[ $RC -eq 0 ]] || fail "ctl hop-off exited $RC: $(cat "$ROOT/err")"
grep -q '"changed": true' "$ROOT/verb" || fail "ctl hop-off did not report a change: $(cat "$ROOT/verb")"
# THE ANCHOR'S UNIT IS THE FACT: the watcher compares epoch SECONDS, so an ISO-timestamp marker is
# silently inert. Assert the unit here, where the watcher's own source is what computed it.
ANCHOR_EPOCH=$(date -u -d "$ANCHOR" '+%s')
[[ $(<"$HOME_DIR/keepalive/$SID.abort") == "$ANCHOR_EPOCH" ]] || fail "the verb wrote anchor '$(<"$HOME_DIR/keepalive/$SID.abort")'; the watcher computes epoch '$ANCHOR_EPOCH' for '$ANCHOR'"
clear_log
watcher_poll
grep -q 'aborted-for-this-anchor' "$HOME_DIR/logs/keepalive.log" || fail "the watcher did NOT skip the session after ctl hop-off wrote its marker; log: $(cat "$HOME_DIR/logs/keepalive.log")"

# 4. THE NEXT TURN RESUMES WARMING BY ITSELF: a new assistant record moves the anchor, so the stored
#    marker no longer matches and the watcher warms again. That lifetime is what makes this safe to
#    call on going idle -- it stops ONE idle stretch, not the session.
NEW_ANCHOR=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
printf '%s\n' "{\"type\":\"assistant\",\"timestamp\":\"$NEW_ANCHOR\",\"promptCacheRequested\":\"1h\",\"requestedModel\":\"$CONFIG_MODEL\",\"message\":{\"usage\":{\"input_tokens\":1000},\"model\":\"$CONFIG_MODEL\"}}" \
  >> "$PROJECTS/${CWD//\//-}/$SID.jsonl"
clear_log
watcher_poll
grep -q 'aborted-for-this-anchor' "$HOME_DIR/logs/keepalive.log" && fail "warming did NOT resume after the session's next turn; a marker outlived its anchor"

# 5. `--stop` takes the marker away, so warming resumes without waiting for a turn.
printf '%s\n' "$ANCHOR" > "$HOME_DIR/keepalive/$SID.abort"
env -i PATH="$PATH" HOME="$ROOT/home" CONTROLLER_HOME="$HOME_DIR" \
  KEEPALIVE_SESSIONS_DIR="$SESSIONS" KEEPALIVE_PROJECTS_DIR="$PROJECTS" KEEPALIVE_PROC="$PROC" \
  python3 "$HOP_OFF" --session-id "$SID" --stop > "$ROOT/verb" 2> "$ROOT/err"
[[ $? -eq 0 ]] || fail "ctl hop-off --stop exited non-zero: $(cat "$ROOT/err")"
[[ ! -e $HOME_DIR/keepalive/$SID.abort ]] || fail "--stop left the marker in place"
grep -q '"removed": true' "$ROOT/verb" || fail "--stop did not report the removal: $(cat "$ROOT/verb")"

# 6. CTL-183: a DRY RUN reports what it WOULD do, never what it DID. The real `--stop` above asserted
#    through the same seams this one uses, so the marker's presence is the only difference. A verb
#    that reports `"removed": true` here is reporting an act it did not perform.
printf '%s\n' "$ANCHOR_EPOCH" > "$HOME_DIR/keepalive/$SID.abort"
env -i PATH="$PATH" HOME="$ROOT/home" CONTROLLER_HOME="$HOME_DIR" \
  KEEPALIVE_SESSIONS_DIR="$SESSIONS" KEEPALIVE_PROJECTS_DIR="$PROJECTS" KEEPALIVE_PROC="$PROC" \
  python3 "$HOP_OFF" --session-id "$SID" --cwd "$CWD" --stop --dry-run > "$ROOT/dry" 2> "$ROOT/dryerr"
[[ $? -eq 0 ]] || fail "ctl hop-off --stop --dry-run exited non-zero: $(cat "$ROOT/dryerr")"
[[ -e $HOME_DIR/keepalive/$SID.abort ]] || fail "--stop --dry-run REMOVED the marker"
grep -q '"removed": false' "$ROOT/dry" || fail "a dry run claimed a removal it did not perform: $(cat "$ROOT/dry")"
grep -q '"would_remove": true' "$ROOT/dry" || fail "a dry run that would remove the marker did not say so: $(cat "$ROOT/dry")"
rm -f "$HOME_DIR/keepalive/$SID.abort"

echo "PASS ctl hop-off: the watcher skips at the verb's anchor, ignores a wrong one, resumes on the next turn, --stop removes the marker, and --stop --dry-run removes NOTHING"
