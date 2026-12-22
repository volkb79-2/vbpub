#!/usr/bin/env bash
set -uo pipefail
# CTL-124: a codex steer must have a RECEIPT, not a paste.
#
# Measured, not invented (codex 0.169.1, lab 2026-12-14, real pane captures):
#   IDLE        the composer is the last `›` row: `› Ask Codex to do anything`
#   TYPED       `› <the text>`  - and after Enter the text STAYS there for the WHOLE turn
#   SUBMITTED   the SAME composer text PLUS `Waiting for startup  · esc cancel`
# So the old probe (grep the brief's first 25 chars) reported "not found"/"found" arbitrarily:
# a committed message and an unsent one render identically. The receipt must be a SUBMISSION tell.
#
# A fake tmux serves the four measured frames; no real server, no codex, no network.
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
LAUNCHER=$SCRIPT_DIR/../codex-tmux.sh
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/codex-steer-test.XXXXXX")
cleanup() { rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

BIN=$ROOT/bin; mkdir -p "$BIN" "$ROOT/home"
cat > "$BIN/tmux" <<'TMUX'
#!/usr/bin/env bash
set -uo pipefail
: "${CS_FRAME:?}"
case ${1-} in
  list-panes) exit 0 ;;
  display-message)
    fmt=${!#}
    case $fmt in '#{pane_dead}') printf '%s\n' "${CS_DEAD:-0}"; exit 0 ;; esac
    printf '%s\n' "${CS_PANE:-%9}"; exit 0 ;;
  capture-pane) cat "$CS_FRAME"; exit 0 ;;
  load-buffer|paste-buffer|delete-buffer|send-keys) printf '%s\0' "$@" >> "${CS_ARGV:-/dev/null}"; exit 0 ;;
  *) exit 0 ;;
esac
TMUX
chmod 0700 "$BIN/tmux"
export CS_ARGV=$ROOT/argv

# The four frames, copied from the lab's real captures.
cat > "$ROOT/idle.txt" <<'FRAME'
  >_ OpenAI Codex (v0.169.1)
     /repo



› Ask Codex to do anything

  ? for shortcuts
FRAME
cat > "$ROOT/typed.txt" <<'FRAME'
  >_ OpenAI Codex (v0.169.1)
     /repo



› Reply with the single word: OK


FRAME
cat > "$ROOT/submitted.txt" <<'FRAME'
  >_ OpenAI Codex (v0.169.1)
     /repo



› Reply with the single word: OK

  Waiting for startup  · esc cancel
FRAME
cat > "$ROOT/queued.txt" <<'FRAME'
  >_ OpenAI Codex (v0.169.1)
     /repo

› next turn

  Queued follow-up inputs
  … 1 message
FRAME
printf 'STEER TEXT\n' > "$ROOT/steer.md"

run_steer() { # $1 = frame file, remaining = extra env pairs; sets RC
  : > "$CS_ARGV"
  env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" CS_FRAME=$1 "${@:2}" \
    CTL_CODEX_SENT_SECONDS=0 CTL_ACCOUNT_WINDOW_OPENAI=github2 CTL_MODEL_WINDOW_OPENAI=gpt-6-sol \
    "$LAUNCHER" --steer %9 "$ROOT/steer.md" > "$ROOT/out" 2> "$ROOT/err"
  RC=$?
}

# 1. A turn that is starting (text still in the composer + `Waiting for startup`) is SUBMITTED.
#    This is the exact state the OLD probe called unsent: it would have exited 4 on a healthy send.
run_steer "$ROOT/submitted.txt"
[[ $RC == 0 ]] || fail "a submitted turn was not accepted (rc=$RC: $(cat "$ROOT/err"))"
[[ $(cat "$ROOT/out") == SUBMITTED ]] || fail "submitted frame did not report SUBMITTED: $(cat "$ROOT/out")"

# 2. A queued mid-turn message is QUEUED.
run_steer "$ROOT/queued.txt"
[[ $RC == 0 ]] || fail "a queued message was not accepted (rc=$RC)"
[[ $(cat "$ROOT/out") == QUEUED ]] || fail "queued frame did not report QUEUED"

# 3. Text sitting in the composer with NO submission tell is UNSENT -> exit 4, never 0.
run_steer "$ROOT/typed.txt"
[[ $RC == 4 ]] || fail "an unsent steer must exit 4 (got $RC: $(cat "$ROOT/out"))"
# UNSENT is a FAILURE: it is reported on stderr and stdout stays empty (only a success prints
# SUBMITTED/QUEUED, so a caller can trust stdout as the receipt).
[[ -z $(cat "$ROOT/out") ]] || fail "an unsent steer printed a success receipt: $(cat "$ROOT/out")"
grep -q 'UNSENT' "$ROOT/err" || fail 'the exit-4 message does not say the text is unsent'

# 4. A dead pane is a usage refusal (2), not a steer attempt.
run_steer "$ROOT/typed.txt" CS_DEAD=1
[[ $RC == 2 ]] || fail "a dead pane must exit 2 (got $RC)"
grep -q 'dead' "$ROOT/err" || fail 'the dead-pane refusal does not name it'

# 5. Missing file / missing args are usage refusals.
env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" CS_FRAME="$ROOT/idle.txt" \
  "$LAUNCHER" --steer %9 > "$ROOT/out" 2> "$ROOT/err"; RC=$?
[[ $RC == 2 ]] || fail "--steer without a file must exit 2 (got $RC)"

# 6. An idle pane (empty composer, no submission tell) must not claim success either: an empty
#    composer is not a receipt for a steer, because nothing shows the text was ever taken.
run_steer "$ROOT/idle.txt"
[[ $RC == 4 ]] || fail "an idle pane with no submission tell must not report success (got $RC)"
[[ -z $(cat "$ROOT/out") ]] || fail 'an idle pane printed a success receipt'

echo 'PASS codex-steer: SUBMITTED/QUEUED accepted, UNSENT -> 4, dead/usage -> 2 (measured frames)'
