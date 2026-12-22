#!/usr/bin/env bash
# The harness-neutral pane contract (AGC-19). A STUB tmux first on PATH records every
# call, so each case proves what this script DID rather than what a real terminal
# happened to show.
#
# The two properties that matter are both refusals, because they are the ones whose
# absence loses text silently:
#   * a pane that does not exist is refused BEFORE anything is pasted;
#   * a pane whose process has exited is refused too -- it still exists and still
#     accepts keystrokes into a dead shell, so pasting there reports success while
#     the text goes nowhere.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
SRC=$SCRIPT_DIR/../ctl-pane.sh
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-ctl-pane-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

mkdir -p "$ROOT/bin"
TMUX_LOG=$ROOT/tmux.log
cat > "$ROOT/bin/tmux" <<'SH'
#!/usr/bin/env bash
set -uo pipefail
printf '%s\n' "$*" >> "$TMUX_LOG"
# The pane facts the stub answers, each settable per case.
case $1 in
  # `(( ))` sets $? to the OPPOSITE of what a shell command wants: a true arithmetic
  # expression yields status 0 only via an explicit exit. Returning the test's own
  # status is how `list-panes` says "the pane exists" (0) or "it does not" (1).
  list-panes) if (( ${STUB_PANE_EXISTS:-1} == 1 )); then exit 0; else exit 1; fi ;;
  display-message) printf '%s\n' "${STUB_PANE_DEAD:-0}"; exit 0 ;;
  capture-pane) printf '%s\n' "${STUB_SCREEN:-prompt>}"; exit 0 ;;
  load-buffer) cat >/dev/null; exit 0 ;;
  paste-buffer | send-keys | delete-buffer) exit 0 ;;
esac
exit 0
SH
chmod +x "$ROOT/bin/tmux"
export TMUX_LOG
export PATH="$ROOT/bin:$PATH"

printf 'steer this\n' > "$ROOT/steer.txt"

# 1. `send` pastes the file's own text, in ONE bracketed paste, and submits with Enter.
bash "$SRC" send %1 "$ROOT/steer.txt" || fail 'send refused a live pane'
grep -q 'load-buffer -b ctl-pane-' "$TMUX_LOG" || fail 'send did not stage the text in its own buffer'
grep -q 'paste-buffer .*-p' "$TMUX_LOG" || fail 'send did not paste in bracketed mode (-p)'
grep -q 'send-keys -t %1 Enter' "$TMUX_LOG" || fail 'send did not submit with Enter'
# The buffer must be deleted again, or a long-lived controller leaks tmux buffers.
grep -q 'delete-buffer -b ctl-pane-' "$TMUX_LOG" || fail 'send did not delete its buffer'

# 2. A pane that does not exist is refused with 2 and NOTHING is pasted.
: > "$TMUX_LOG"
rc=0; STUB_PANE_EXISTS=0 bash "$SRC" send %9 "$ROOT/steer.txt" > "$ROOT/missing.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "a missing pane exited $rc, not 2"
grep -q 'no such pane' "$ROOT/missing.out" || fail 'a missing pane was not named as missing'
grep -q 'paste-buffer' "$TMUX_LOG" && fail 'text was pasted into a pane that does not exist'

# 3. A DEAD pane is refused too, even though it exists: this is the silent-loss case.
: > "$TMUX_LOG"
rc=0; STUB_PANE_DEAD=1 bash "$SRC" send %9 "$ROOT/steer.txt" > "$ROOT/dead.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "a dead pane exited $rc, not 2"
grep -q 'process has exited' "$ROOT/dead.out" || fail 'a dead pane was not reported as exited'
grep -q 'paste-buffer' "$TMUX_LOG" && fail 'text was pasted into a pane whose process has exited'

# 4. `read` prints the screen verbatim and captures with -J (wrapped lines joined).
: > "$TMUX_LOG"
STUB_SCREEN='line one
line two' bash "$SRC" read %1 > "$ROOT/read.out" || fail 'read failed on a live pane'
grep -q 'capture-pane -p -J -t %1' "$TMUX_LOG" || fail 'read did not capture with -J'
grep -q 'line one' "$ROOT/read.out" || fail 'read did not print the screen'
grep -q 'line two' "$ROOT/read.out" || fail 'read lost a screen line'

# 5. An unreadable file is refused, and a bad SECS is refused rather than treated as 0.
rc=0; bash "$SRC" send %1 "$ROOT/absent.txt" > "$ROOT/nofile.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "an unreadable steer file exited $rc, not 2"
grep -q 'unreadable file' "$ROOT/nofile.out" || fail 'an unreadable steer file was not named'
rc=0; bash "$SRC" wait-idle %1 '5m' > "$ROOT/seconds.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "a non-numeric SECS exited $rc, not 2"
grep -q 'whole number of seconds' "$ROOT/seconds.out" || fail 'a bad SECS was not refused by shape'

# 6. `exists` is a pure predicate: 0 for a live pane, 2 for a dead one, no paste.
: > "$TMUX_LOG"
bash "$SRC" exists %1 || fail 'exists refused a live pane'
rc=0; STUB_PANE_DEAD=1 bash "$SRC" exists %1 || rc=$?
[[ $rc -eq 2 ]] || fail "exists accepted a dead pane (exit $rc)"
grep -q 'paste-buffer' "$TMUX_LOG" && fail 'exists pasted something'

# 7. Every subcommand answers --help with its own header, exit 0.
out=$(bash "$SRC" --help 2>&1) || fail 'ctl-pane.sh --help did not exit 0'
grep -q 'harness-neutral send/read contract' <<<"$out" || fail 'the help does not state its purpose'
grep -q 'NOT a message bus' <<<"$out" || fail 'the help does not state what it is not'

echo 'PASS ctl-pane: send/read/wait over a named pane, missing and dead panes refused loudly'
