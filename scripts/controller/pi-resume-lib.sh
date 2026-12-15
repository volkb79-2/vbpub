#!/usr/bin/env bash
# shellcheck shell=bash disable=SC1091,SC2034,SC2154 # sourced: the caller sets RESUME_PREFIX, pane and log
# pi-resume-lib.sh: the pane logic of the pi TUI (measured on pi 1.8.0), shared by pi-compact-resume.sh and
# pi-new-resume.sh. Source it, never run it. The caller sets RESUME_PREFIX (e.g. PI_COMPACT), pane and log
# BEFORE sourcing; this file then sources resume-lib.sh for the generic helpers (say, check_log, check_pane,
# resolve_pane, lock_pane, seam, send_chunks, send_text, wait_idle, idle_or_exit) and OVERRIDES pane_state().
# Callers use pi_send_text (NOT send_text) for anything read from a file: pi's editor drops LF.
# so that wait_idle/idle_or_exit measure a pi pane, not a Claude one.
#
# Measured pi layout (fullscreen, 120x40):
#   ...transcript...
#   ────────────────────────────────     <- top rule; while working/compacting the status is EMBEDDED here
#   <editor content: empty, or the text> <- between the top rule and the flat rule below it
#   ────────────────────────────────     <- flat bottom rule
#   /tmp • probe                         <- cwd • session name
#   0.0%/328k (auto)          model • thinking  <- footer; the percentage is the compaction receipt
#   (a new session, or an unreadable count, renders '?/328k' instead of 'NN.N%/328k')
# There is no `❯` input-row marker (a Claude marker), so the editor content is the line(s) BETWEEN the two
# rules. A recognized box with empty content is the only ready answer; anything else is busy.
#
# Busy markers are matched on the TOP RULE LINE ONLY: the status is rendered there (StatusIndicator.
# renderInBorder), while transcript prose that merely contains "Working" is history and must not keep the
# helper waiting forever.
#
# Test seams (tests/test-pi-resume-helpers.sh): <RESUME_PREFIX>_{POLL,IDLE_TRIES,TYPE_PAUSE,FINAL_WAIT,
# START_TRIES,DONE_TRIES,SETTLE,QUIET_TRIES,LOCK_DIR,LOCK_WAIT,MIN_DROP,RATIO}.
PI_RULE_BYTES='(?:\xe2\x94\x80){20,}'   # 20+ x U+2500, matched on BYTES so no locale can alter it
PI_BUSY_MARKERS=('Working' 'Compacting' 'Retrying (' 'Summarizing branch')

# shellcheck source=resume-lib.sh
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/resume-lib.sh"

pi_capture() {
  # `tmux` here is resume-lib.sh's WRAPPER (sourced above), not the binary: that wrapper is what
  # carries `-S "$CONTROLLER_TMUX_SOCKET"` when ctl-compact.py preflighted on an explicit socket.
  # It resolves correctly only because this file sources resume-lib.sh BEFORE defining pi_capture,
  # and nothing asserted that until tests/test-pi-resume-helpers.sh gained its socket cases — a
  # helper that reached past the wrapper would type into a DIFFERENT server than the one checked.
  tmux capture-pane -p -t "$pane"
}

pi_flat_rule() { # $1 = a line: only whitespace and U+2500, at least 20 of them (the box's bottom rule)
  local r=${1//[[:space:]]/}
  perl -e 'exit($ARGV[0] =~ /^'"$PI_RULE_BYTES"'$/ ? 0 : 1)' -- "$r"
}
pi_border() { # $1 = a line: contains a run of 20+ x U+2500 (the top rule, possibly with a status label between)
  local r=${1//[[:space:]]/}
  perl -e 'exit($ARGV[0] =~ /'"$PI_RULE_BYTES"'/ ? 0 : 1)' -- "$r"
}

pi_parse() { # one capture (no -e needed: pi's chrome carries no SGR in a plain capture); fills the globals.
  # 0 parsed; 1 no footer captured (a failed/empty capture or not a pi pane); 2 no bottom rule in the footer
  # window; 3 no top rule above it. PI_LINES holds the capture for the caller's checks.
  local i f=-1 b=-1 t=-1
  mapfile -t PI_LINES < <(pi_capture)
  for ((i = ${#PI_LINES[@]} - 1; i >= 0; i--)); do
    [[ ${PI_LINES[i]} =~ ([0-9]+(\.[0-9]+)?%|\?)/([0-9]+)k ]] || continue
    f=$i
    break
  done
  (( f >= 0 )) || return 1
  for ((i = f - 1; i >= f - 4 && i >= 0; i--)); do
    pi_flat_rule "${PI_LINES[i]}" && { b=$i; break; }
  done
  (( b >= 0 )) || return 2
  for ((i = b - 1; i >= 0 && i >= b - 12; i--)); do
    pi_border "${PI_LINES[i]}" && { t=$i; break; }
  done
  (( t >= 0 )) || return 3
  PI_FOOT_IDX=$f; PI_TOP=$t; PI_BOT=$b
  PI_FOOT_LINE=${PI_LINES[f]}
  PI_PERCENT=
  [[ ${PI_LINES[f]} =~ ([0-9]+(\.[0-9]+)?)%/([0-9]+)k ]] && PI_PERCENT=${BASH_REMATCH[1]}   # '?' stays empty
  return 0
}

pi_state_of() { # after a successful pi_parse: 0 ready, 1 busy, 2 the editor region has text
  local m i
  for m in "${PI_BUSY_MARKERS[@]}"; do
    [[ ${PI_LINES[PI_TOP]} == *"$m"* ]] && return 1
  done
  for ((i = PI_TOP + 1; i < PI_BOT; i++)); do
    [[ ${PI_LINES[i]//[[:space:]]/} ]] && return 2
  done
  return 0
}

pane_state() { # OVERRIDES resume-lib.sh's Claude check: 0 ready, 1 busy, 2 the input has text. Anything the
  # helper cannot positively read as an idle pi box is BUSY: the caller is about to type into this pane.
  local st
  pi_parse; st=$?
  case $st in
    0) pi_state_of; return $? ;;
    1) say_once "WARN pi pane not ready: no 'NN.N%/NNNk (auto)' or '?/NNNk (auto)' footer captured (failed or empty capture, or not a pi pane); footer: $(pi_foot_of | tr '\n' '|')"; return 1 ;;
    2) say_once "WARN pi pane not ready: no flat bottom rule in the footer window; footer: $(pi_foot_of | tr '\n' '|')"; return 1 ;;
    *) say_once "WARN pi pane not ready: no top rule above the editor; footer: $(pi_foot_of | tr '\n' '|')"; return 1 ;;
  esac
}

pi_foot_of() { # the captured footer window (no second capture: a test stub counts captures)
  [[ ${#PI_LINES[@]} -gt 0 ]] && printf '%s\n' "${PI_LINES[@]: -2}"
}

pi_percent() { # the percentage from the LAST parse (no second capture: a test stub counts captures); empty
  # when pi shows '?' (unknown). A caller that needs it fresh calls pane_state first.
  printf '%s' "${PI_PERCENT:-}"
}

pi_is_fresh() { # 0 when the footer shows a new/cleared session (0.0% or an unknown '?')
  local pct
  pct=$(pi_percent)
  [[ -z $pct || $pct == 0.0 ]]
}

pi_dropped() { # $1 = the percentage now: 0 when a compaction is confirmed by the context drop (>= MIN_DROP
  # points, or down to RATIO% of the pre-compaction value). An unknown 'pre' cannot confirm a drop.
  local after=$1
  [[ -n $after && -n ${pi_pre:-} ]] || return 1
  awk -v a="$after" -v p="$pi_pre" -v d="$pi_min_drop" -v r="$pi_ratio" \
    'BEGIN { exit !((p - a >= d) || (a <= p * r / 100)) }'
}

pi_send_text() { # deliver TEXT (usually a file) to the pi editor flattened to ONE line, then Enter.
  # MEASURED (pi 1.8.0, 2026-12-13, scratch pane): a literal LF byte (0x0a) typed into the editor is
  # DROPPED - it neither submits nor inserts a newline. 'Insert new line' is bound to shift+enter and
  # ctrl+j, which arrive as CSI-u sequences, not as 0x0a; Enter (CR) is the only submit. So multi-line
  # text sent with send_text fuses into one run-together line: the guidance would lose every paragraph
  # break and the resume prompt would lose all structure. Flatten first: blank-line runs become " | "
  # (a readable section separator in a one-line message), single breaks become a space.
  local flat
  flat=$(printf '%s' "$1" | perl -0777 -pe '
    s/\r\n|\r/\n/g;
    s/[^\x09\x0a\x20-\x7e\x80-\xff]/ /g;
    s/[ \t]*\n[ \t]*\n+[ \t]*/ | /g;
    s/[ \t]*\n[ \t]*/ /g;
    s/[ \t]{2,}/ /g;
    s/^[ \t]+|[ \t]+$/ /g;
  ')
  [[ -n ${flat// /} ]] || { say "ERROR text is empty after flattening; nothing sent"; exit 2; }
  send_text "$flat"
}

pi_seams() { # called by the caller after sourcing; keeps the numbers next to the logic that uses them
  pi_min_drop=$(seam MIN_DROP 5)
  pi_ratio=$(seam RATIO 60)
  pi_start_tries=$(seam START_TRIES 60)   # 2 min to see the compaction start (busy, or an already-dropped footer)
  pi_done_tries=$(seam DONE_TRIES 1800)   # 60 min for it to finish
  pi_settle=$(seam SETTLE 3)              # consecutive ready checks that confirm the pane is really idle
  pi_quiet_tries=$(seam QUIET_TRIES 6)    # ready-but-no-drop polls after a compaction started -> exit 4
}
