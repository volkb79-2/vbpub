#!/usr/bin/env bash
# shellcheck disable=SC2016 # the footer regexes are deliberately literal
set -u
# pi-ctx.sh [pane] [--json|--verbose]
# Print the pi context footer of a pane: the ONE number a session needs to decide whether to
# compact (pi renders it as `NN.N%/328k (auto)`; an unreadable count renders `?/328k (auto)`).
#
# Measured on pi 1.8.0: there is NO in-conversation delivery of this value -- a session that was
# started manually never receives it, and a session that wants it must ASK THE PANE, which is this
# script. Run it before a self-compaction decision instead of guessing (`PI_PERCENT` in the resume
# helpers is the same value, taken during a restart).
#
# Exit codes: 0 a numeric percentage was read; 2 no pi footer in the pane (not a pi pane, a
# failed/empty capture, or a pane that scrolled the footer out of view); 3 the footer is readable
# but the count is UNKNOWN (`?`) -- callers must treat that as "no measurement", never as 0%.
# stdout is the percentage (`20.2%`) or `?`; --json emits one document with percent/cap_k/known.
pane=
json=0 verbose=0
case ${1-} in
  -h|--help) sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac
for arg in "$@"; do
  case $arg in
    --json) json=1 ;;
    --verbose) verbose=1 ;;
    *) pane=$arg ;;
  esac
done
[[ -n $pane ]] || pane=$(tmux display-message -p '#{pane_id}' 2>/dev/null) || {
  echo "ERROR no pane given and tmux has no current pane" >&2; exit 2; }
line=$(tmux capture-pane -p -t "$pane" 2>/dev/null |
  grep -E '([0-9]+(\.[0-9]+)?%|\?)/([0-9]+)k' | tail -1) || true
[[ -n $line ]] || { echo "ERROR no pi context footer in pane $pane" >&2; exit 2; }
pct=; cap=
[[ $line =~ (([0-9]+(\.[0-9]+)?)%|\?)/([0-9]+)k ]] && { pct=${BASH_REMATCH[1]}; cap=${BASH_REMATCH[4]}; }
(( verbose )) && printf '%s\n' "$line" >&2
known=1; [[ $pct == '?' || -z $pct ]] && known=0
if (( json )); then
  if (( known )); then
    printf '{"percent":%s,"cap_k":%s,"known":true,"pane":"%s"}\n' "${pct%\%}" "$cap" "$pane"
  else
    printf '{"percent":null,"cap_k":%s,"known":false,"pane":"%s"}\n' "$cap" "$pane"
  fi
else
  printf '%s\n' "${pct:-?}"
fi
(( known )) || exit 3
