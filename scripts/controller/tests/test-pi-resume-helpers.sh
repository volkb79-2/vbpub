#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # the stub carries a literal $HOME/… nothing; frames are built here
set -uo pipefail
# pi-compact-resume.sh and pi-new-resume.sh against a STUB tmux first on PATH: it records every call and
# serves capture-pane frames that advance one per capture (the last frame repeats), so the checks are
# deterministic under any host load. The pi layout is the one MEASURED on pi 1.8.0 (2026-12-09):
#   rule / editor / rule / "cwd • name" / "NN.N%/328k (auto)", with Working/Compacting embedded in the top rule.
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-pi-resume-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }
RULE=$(printf '─%.0s' {1..40})

mkdir -p "$ROOT/bin"
cat >"$ROOT/bin/tmux" <<'SH'
#!/usr/bin/env bash
s=$STUB_DIR
# A6: resume-lib.sh's wrapper passes an explicit `-S <socket>` when CONTROLLER_TMUX_SOCKET is set,
# and real tmux takes it BEFORE the verb. Record it, then strip it, so every case below keeps
# reading the verb positionally — and so a case can prove the socket REACHED tmux rather than
# assuming the wrapper ran.
if [[ $1 == -S ]]; then echo "socket $2" >>"$s/socket.log"; shift 2; fi
case $1 in
  display) printf '%s\n' "$4" ;;   # display -p -t <target> '#{pane_id}': the targets here are pane ids already
  has-session) echo "has-session $3" >>"$s/calls.log"; [[ ! -e $s/nosession ]]; exit $? ;;
  display-message) [[ -e $s/markerexit ]] && printf '1\n' || printf '\n' ;;   # #{@vbpub_harness_exited} (CTL-239)
  capture-pane)
    phase=$(<"$s/phase"); k=$(( $(cat "$s/idx.$phase" 2>/dev/null || echo 0) + 1 )); echo "$k" >"$s/idx.$phase"
    f=$(printf '%s/frames/%s.%03d' "$s" "$phase" "$k")
    if [[ ! -e $f ]]; then f=$(printf '%s\n' "$s/frames/$phase".* 2>/dev/null | sort | tail -1); fi
    [[ -n $f && -e $f ]] || exit 1   # a missing frame is a test bug, not an idle pane
    echo "capture $phase" >>"$s/calls.log"
    cat -- "$f" ;;
  send-keys)
    # send-keys -t <pane> -l [--] <text>   OR   send-keys -t <pane> <word…> (e.g. '/new' Enter): tmux
    # takes each remaining argument as a key; the helpers use -l for text and a bare Enter for submit.
    if [[ $4 == -l ]]; then
      [[ -e $s/sendfail ]] && exit 1
      if [[ $5 == -- ]]; then t=$6; else t=$5; fi
      n=$(( $(cat "$s/nsent" 2>/dev/null || echo 0) + 1 )); echo "$n" >"$s/nsent"
      printf '%s' "$t" >"$s/raw.$n"
      echo "TEXT $n" >>"$s/calls.log"
    else
      for k in "${@:4}"; do
        if [[ $k == Enter ]]; then
          echo ENTER >>"$s/calls.log"
          [[ $(<"$s/phase") == start ]] && echo "${STUB_NEXT_PHASE:-compact}" >"$s/phase"
        else
          n=$(( $(cat "$s/nsent" 2>/dev/null || echo 0) + 1 )); echo "$n" >"$s/nsent"
          printf '%s' "$k" >"$s/raw.$n"
          echo "TEXT $n" >>"$s/calls.log"
        fi
      done
    fi ;;
esac
exit 0
SH
chmod +x "$ROOT/bin/tmux"

frame() { # <phase> <n> <kind>: I idle 7.1%, L idle 1.9% (post-compaction), Z idle 7.1% (no drop), P fresh 0.0%,
  # Q idle with an unknown '?%', B Working in the top rule, C Compacting in the top rule, D a draft in the editor
  local f; f=$(printf '%s/frames/%s.%03d' "$ROOT" "$1" "$2")
  case $3 in
    I) printf '%s\n\n%s\n/tmp • probe\n7.1%%/328k (auto)\n' "$RULE" "$RULE" >"$f" ;;
    L) printf '%s\n\n%s\n/tmp • probe\n1.9%%/328k (auto)\n' "$RULE" "$RULE" >"$f" ;;
    Z) printf '%s\n\n%s\n/tmp • probe\n7.1%%/328k (auto)\n' "$RULE" "$RULE" >"$f" ;;
    P) printf '%s\n\n%s\n/tmp • probe\n0.0%%/328k (auto)\n' "$RULE" "$RULE" >"$f" ;;
    Q) printf '%s\n\n%s\n/tmp • probe\n?/328k (auto)\n' "$RULE" "$RULE" >"$f" ;;
    B) printf '── ⠙ Working %s\n\n%s\n/tmp • probe\n7.1%%/328k (auto)\n' "$RULE" "$RULE" >"$f" ;;
    C) printf '── ⠙ Compacting context... (esc to interrupt) %s\n\n%s\n/tmp • probe\n7.1%%/328k (auto)\n' "$RULE" "$RULE" >"$f" ;;
    D) printf '%s\nhalf-typed text\n%s\n/tmp • probe\n7.1%%/328k (auto)\n' "$RULE" "$RULE" >"$f" ;;
    *) fail "unknown frame kind $3" ;;
  esac
}

reset() { # $1 = the phase the stub switches to on the FIRST Enter (compact|new)
  rm -rf "$ROOT/frames" "$ROOT/calls.log" "$ROOT/phase" "$ROOT/idx."* "$ROOT/nsent" "$ROOT/raw."* "$ROOT/out" \
    "$ROOT/log" "$ROOT/guid" "$ROOT/prompt" "$ROOT/nosession" "$ROOT/sendfail" "$ROOT/markerexit"
  mkdir -p "$ROOT/frames"
  echo start >"$ROOT/phase"
  printf 'keep the handover' >"$ROOT/guid"    # reset() removes them too: a case must always start with them
  printf 'resume now' >"$ROOT/prompt"
  export STUB_NEXT_PHASE=${1:-compact}
}
seams() { # $1 = the helper's prefix: short polls/tries and a private lock dir
  export "${1}_POLL=0.02" "${1}_IDLE_TRIES=12" "${1}_TYPE_PAUSE=0.01" "${1}_FINAL_WAIT=0.01" \
    "${1}_LOCK_DIR=$ROOT/locks" "${1}_LOCK_WAIT=0" "${1}_SETTLE=3"
}
run() { # <script> <args…>: prints the exit code; stdout+stderr go to $ROOT/out
  local script=$1 rc
  shift
  set +e
  # These cases pin the DISABLED-fallback contract (4/8, nothing sent); the
  # fallback-enabled path has its own case below. A caller's value still wins.
  env "PATH=$ROOT/bin:$PATH" "STUB_DIR=$ROOT" "PI_COMPACT_FALLBACK=${PI_COMPACT_FALLBACK:-0}" \
    bash "$SCRIPT_DIR/../$script" "$@" >"$ROOT/out" 2>&1
  rc=$?
  printf '%s' "$rc"
}
expect() { # <got> <want> <case>
  [[ $1 == "$2" ]] || {
    { echo "--- script output ---"; cat "$ROOT/out" 2>/dev/null
      echo "--- script log ---"; cat "$ROOT/log" 2>/dev/null
      echo "--- tmux calls ---"; cat "$ROOT/calls.log" 2>/dev/null; } >&2
    fail "$3: exit $1, want $2"
  }
}
last_text() { local n; n=$(cat "$ROOT/nsent" 2>/dev/null || echo 0); cat "$ROOT/raw.$n" 2>/dev/null; }
text_count() { cat "$ROOT/nsent" 2>/dev/null || echo 0; }

# ---- pi-compact-resume.sh -------------------------------------------------------------------------
unset PI_COMPACT_START_TRIES PI_COMPACT_DONE_TRIES PI_COMPACT_QUIET_TRIES PI_COMPACT_NEW_TRIES \
  PI_COMPACT_MIN_DROP PI_COMPACT_RATIO PI_NEW_NEW_TRIES
seams PI_COMPACT
export PI_COMPACT_START_TRIES=5 PI_COMPACT_DONE_TRIES=40 PI_COMPACT_QUIET_TRIES=6
# happy path: idle, /compact sent, compaction visible, footer drops, prompt sent
reset compact
for i in 1 2 3 4 5; do frame start "$i" I; done
frame compact 1 C; frame compact 2 B
for i in 3 4 5 6; do frame compact "$i" L; done
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 0 happy
contains "$ROOT/calls.log" 'TEXT 1' 'happy: the /compact text was sent'
[[ $(cat "$ROOT/raw.1") == '/compact keep the handover' ]] || fail 'happy: /compact guidance text'
[[ $(last_text) == 'resume now' ]] || fail 'happy: resume prompt'
[[ $(grep -c ENTER "$ROOT/calls.log") == 2 ]] || fail 'happy: exactly two Enters (compact, prompt)'
contains "$ROOT/log" 'compaction confirmed' 'happy: confirmation logged'

# busy before idle (the pane is working when the helper starts), then idle and a confirmed drop
reset compact
for i in 1 2 3; do frame start "$i" B; done
for i in 4 5 6; do frame start "$i" I; done
for i in 1 2 3 4; do frame compact "$i" L; done
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 0 busy-before-idle
[[ $(last_text) == 'resume now' ]] || fail 'busy-before-idle: resume prompt'

# a draft in the editor: never typed over, exit 5, nothing sent
reset compact
for i in 1 2 3 4 5; do frame start "$i" D; done
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 5 draft
contains "$ROOT/log" 'input line still has text' 'draft: exit reason logged'
not_contains "$ROOT/calls.log" 'TEXT 1' 'draft: nothing was typed'

# the compaction runs but the footer never drops: exit 4, the prompt is not sent
reset compact
for i in 1 2 3; do frame start "$i" I; done
frame compact 1 C
for i in 2 3 4 5 6 7 8; do frame compact "$i" Z; done
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 4 no-drop
[[ $(text_count) == 1 ]] || fail 'no-drop: only the /compact text was sent'
contains "$ROOT/log" 'without a context drop' 'no-drop: reason logged'

# the SAME no-drop with the fallback ENABLED (the shipped default): the prompt is
# sent flattened, with exit 9 and a WARN in the log -- a dead session must restart.
PI_COMPACT_FALLBACK=1
reset compact
for i in 1 2 3; do frame start "$i" I; done
frame compact 1 C
for i in 2 3 4 5 6 7 8; do frame compact "$i" Z; done
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 9 no-drop-fallback
[[ $(text_count) == 2 ]] || fail 'no-drop-fallback: the prompt was not sent after /compact'
contains "$ROOT/log" 'WARN' 'no-drop-fallback: the reason is logged as a WARN'
unset PI_COMPACT_FALLBACK

# nothing happens after /compact (no busy marker, no drop): exit 8, prompt not sent
reset compact
for i in 1 2 3; do frame start "$i" I; done
for i in 1 2 3 4 5 6; do frame compact "$i" Z; done
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 8 nothing-started
contains "$ROOT/log" 'no compaction started after 2 attempts' 'nothing-started: reason logged'
contains "$ROOT/log" 'resume prompt NOT sent' 'nothing-started: prompt not sent'

# an unknown pre-compaction percentage: confirmed by idle-after-compaction, logged as a WARN
reset compact
for i in 1 2 3; do frame start "$i" Q; done
frame compact 1 C
for i in 2 3 4 5; do frame compact "$i" Q; done
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 0 unknown-pre
contains "$ROOT/log" 'confirmed by idle-after-compaction only' 'unknown-pre: WARN logged'
[[ $(last_text) == 'resume now' ]] || fail 'unknown-pre: resume prompt'

# no pane at all: exit 2, nothing sent
reset compact
touch "$ROOT/nosession"
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 2 no-pane

# CTL-239: a pane whose harness exited respawns a live shell; @vbpub_harness_exited=1 is the
# durable exit evidence and check_pane must refuse at once (no 30-min wait on a bash prompt).
reset compact
touch "$ROOT/markerexit"
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 2 returned-shell-pane
contains "$ROOT/log" 'harness has exited' 'returned-shell pane logged'

# the per-pane lock is held: exit 7, nothing sent
reset compact
mkdir -p "$ROOT/locks"
( exec 9>"$ROOT/locks/%9.lock"; flock -n 9; sleep 3 ) &
lock_pid=$!
sleep 0.2
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 7 lock-held
kill "$lock_pid" 2>/dev/null; wait "$lock_pid" 2>/dev/null

# a failing send-keys: exit 6
reset compact
for i in 1 2 3; do frame start "$i" I; done
touch "$ROOT/sendfail"
expect "$(run pi-compact-resume.sh %9 "$ROOT/guid" "$ROOT/prompt" "$ROOT/log")" 6 send-fail
contains "$ROOT/log" 'send-keys failed (text)' 'send-fail: reason logged'

# ---- pi-new-resume.sh ------------------------------------------------------------------------------
seams PI_NEW
export PI_NEW_NEW_TRIES=10
reset new
for i in 1 2 3; do frame start "$i" I; done
for i in 1 2 3 4; do frame new "$i" P; done
expect "$(run pi-new-resume.sh %9 "$ROOT/prompt" "$ROOT/log")" 0 new-happy
[[ $(cat "$ROOT/raw.1") == '/new' ]] || fail 'new-happy: /new text'
[[ $(last_text) == 'resume now' ]] || fail 'new-happy: resume prompt'
contains "$ROOT/log" 'new session confirmed' 'new-happy: confirmation logged'

# not fresh within the window: WARN only (parity with clear-resume.sh), the prompt is still sent
reset new
for i in 1 2 3; do frame start "$i" I; done
for i in 1 2 3 4 5 6 7 8 9 10; do frame new "$i" I; done
expect "$(run pi-new-resume.sh %9 "$ROOT/prompt" "$ROOT/log")" 0 new-not-fresh
contains "$ROOT/log" 'WARN no fresh footer' 'new-not-fresh: WARN logged'
[[ $(last_text) == 'resume now' ]] || fail 'new-not-fresh: resume prompt'

# a draft in the editor: exit 5, nothing sent
reset new
for i in 1 2 3 4 5; do frame start "$i" D; done
expect "$(run pi-new-resume.sh %9 "$ROOT/prompt" "$ROOT/log")" 5 new-draft
not_contains "$ROOT/calls.log" 'TEXT 1' 'new-draft: nothing was typed'

# A6 (pi half): the pi helpers reach tmux THROUGH resume-lib.sh's wrapper, so an explicit socket
# must arrive as `-S <path>`. Without this case the wrapper could be bypassed by pi_capture's
# bare `tmux` and nothing would notice — the pi path had no socket coverage at all until now.
reset new
rm -f -- "$ROOT/socket.log"
for i in 1 2 3; do frame start "$i" I; done
for i in 1 2 3 4 5 6 7 8 9 10; do frame new "$i" I; done
expect "$(CONTROLLER_TMUX_SOCKET=/tmp/a6-pi.sock run pi-new-resume.sh %9 "$ROOT/prompt" "$ROOT/log")" 0 socket-set
[[ $(cat -- "$ROOT/socket.log" 2>/dev/null | sort -u) == "socket /tmp/a6-pi.sock" ]] \
  || fail "the pi helper did not pass -S through to tmux: $(sort -u "$ROOT/socket.log" 2>/dev/null | tr '\n' '|')"

reset new
rm -f -- "$ROOT/socket.log"
for i in 1 2 3; do frame start "$i" I; done
for i in 1 2 3 4 5 6 7 8 9 10; do frame new "$i" I; done
expect "$(run pi-new-resume.sh %9 "$ROOT/prompt" "$ROOT/log")" 0 socket-unset
[[ ! -e $ROOT/socket.log ]] || fail 'an UNSET socket still passed -S to tmux (an empty -S refuses every call)'

echo 'PASS pi resume helpers (compact and new): frames, exit codes, and what is typed'
