#!/usr/bin/env bash
# shellcheck disable=SC1091 # the shared config/help helper is sourced by path, not followed
# claude-window.sh — START or RESUME a Claude Code session in its OWN tmux window.
# Usage: claude-window.sh [--account anthropic:subscription|opendesign:<acct>] [--resume <session-id>] [--new] [options]
#
# WHY THIS EXISTS. The operator's own restart recipe was:
#     S=$(tmux display-message -p '#{session_name}')
#     tmux new-window -d -t "$S" -n cmru -c /workspaces/vbpub \
#       'CLAUDE_OD_ACCOUNT=volker claude-od --resume 1b51f133-...'
# and asked for it to be the DEFAULT rather than typed by hand: "it automatically opens in a new
# window. this is valuable, should be default. i do not want to type those manual commands."
#
# This verb is that recipe, with the decisions taken from ONE config source and never inline:
#   * account  — a label from account-home.py (`anthropic:subscription` -> plain `claude`;
#                `opendesign:<acct>` -> `claude-od` with that account's route);
#   * window   — a NEW detached window in the caller's CURRENT tmux session, named after the role;
#   * survival — `remain-on-exit` on, so the window outlives the harness (AGC-22): a session that
#                exits or hits its limit leaves a readable, respawnable pane, not a vanished id;
#   * handover — with --resume the SAME Claude session is continued (`claude --resume <id>`),
#                which is what "resume a controller where it left off" means.
#
# Prints the new pane id on stdout. Progress goes to stderr.
#
# Options:
#   --account LABEL   account-home.py label, default $CTL_ACCOUNT_WINDOW_CLAUDE (anthropic:subscription)
#   --resume ID       continue that Claude session id (CLI accepts an id, a name or a search term)
#   --new             start a fresh session (default when --resume is absent)
#   --name NAME       tmux window name (default: the role, or the basename of the work dir)
#   --cwd DIR         working directory for the window (default: this shell's cwd)
#   ARGS...           any remaining arguments are passed to the harness unchanged
#
# Exit codes: 0 launched (pane id printed); 2 usage refusal, unknown account, not inside tmux, or
# the harness account env is unreadable (nothing started); 3 the window never reached an idle
# prompt box within the timeout (the pane is left open and readable, NOT killed).
set -uo pipefail

usage() { controller_help_page "${BASH_SOURCE[0]}"; }

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
case ${1-} in -h|--help) usage; exit 0 ;; esac
controller_load_config || exit 2

account=${CTL_ACCOUNT_WINDOW_CLAUDE:?CTL_ACCOUNT_WINDOW_CLAUDE is not configured (see .env.controller)}
resume_id=
mode=new
name=
cwd=$PWD
harness_args=()
while (($#)); do
  case $1 in
    --account) (($# >= 2)) || { echo 'ERROR: --account needs a label' >&2; exit 2; }; account=$2; shift ;;
    --account=*) account=${1#--account=} ;;
    --resume) (($# >= 2)) || { echo 'ERROR: --resume needs a session id or 1' >&2; exit 2; }
              case $2 in -*) echo 'ERROR: --resume needs a session id, not an option' >&2; exit 2 ;; esac
              resume_id=$2; mode=resume; shift ;;
    --resume=*) resume_id=${1#--resume=}; mode=resume ;;
    --new) mode=new; resume_id= ;;
    --name) (($# >= 2)) || { echo 'ERROR: --name needs a value' >&2; exit 2; }; name=$2; shift ;;
    --name=*) name=${1#--name=} ;;
    --cwd) (($# >= 2)) || { echo 'ERROR: --cwd needs a directory' >&2; exit 2; }; cwd=$2; shift ;;
    --cwd=*) cwd=${1#--cwd=} ;;
    -h|--help) usage; exit 0 ;;
    --) shift; harness_args+=("$@"); break ;;
    *) harness_args+=("$1") ;;
  esac
  shift
done

[[ -d $cwd ]] || { printf 'ERROR: --cwd is not a directory: %s\n' "$cwd" >&2; exit 2; }
command -v tmux >/dev/null 2>&1 || { echo 'ERROR: tmux is not available on PATH' >&2; exit 2; }
current_session=$(tmux display-message -p '#{session_name}' 2>/dev/null) || {
  echo 'ERROR: not inside a tmux session; run this from a pane (ctrl start makes a NEW window in it)' >&2
  exit 2
}
[[ -n $current_session ]] || { echo 'ERROR: could not read the current tmux session name' >&2; exit 2; }
# The window name must distinguish panes: `claude` for every window made every launch
# indistinguishable in `tmux list-windows` (the operator cannot tell which pane is which).
# The managed-pane role (PI_CTL_NAME) wins when it is set; otherwise the work dir's name.
if [[ -z $name ]]; then
  name=claude-$(basename -- "$cwd")
  [[ -n ${PI_CTL_NAME-} ]] && name=$PI_CTL_NAME
fi

# The account is a PROVIDER account label (record §12.1: the label is cross-harness), so the
# harness is derived from its provider half, never guessed: `anthropic:<x>` is plain `claude`,
# `opendesign:<x>` is `claude-od` on that account. A label the registry does not carry is refused
# by name - guessing a route is how a turn lands on the wrong account (account-home.py's doctrine).
registry_labels=$(python3 "$SCRIPT_DIR/account-home.py" --list 2>/dev/null) || {
  echo 'ERROR: cannot read the account registry (model-defaults.json beside this script)' >&2; exit 2; }
grep -qF -- "$account	" <<<"$registry_labels" || {
  printf 'ERROR: unknown account label: %s\n' "$account" >&2
  printf 'ERROR: known labels: %s\n' "$(cut -f1 <<<"$registry_labels" | tr '\n' ' ')" >&2
  exit 2; }

# The route key must come from the file, never argv (ps would show it); the pane re-reads it, so
# this preflight only proves it CAN be read before we create a window that would then fail.
env_file=${OPENDESIGN_ENV_FILE:-$HOME/.env.ai}
case $account in
  anthropic:*)
    command -v claude >/dev/null 2>&1 || { echo 'ERROR: claude is not on PATH' >&2; exit 2; }
    launch=(claude) ;;
  opendesign:*)
    command -v claude-od >/dev/null 2>&1 || { echo 'ERROR: claude-od is not on PATH (the Open Design route launcher)' >&2; exit 2; }
    opendesign_account=${account#opendesign:}
    [[ -n $opendesign_account ]] || { printf 'ERROR: account label names no opendesign account: %s\n' "$account" >&2; exit 2; }
    [[ -r $env_file ]] || { printf 'ERROR: route keys file is unreadable: %s\n' "$env_file" >&2; exit 2; }
    launch=(env "CLAUDE_OD_ACCOUNT=$opendesign_account" claude-od) ;;
  *) printf 'ERROR: account %s is not a Claude route (use anthropic:<x> or opendesign:<x>)\n' "$account" >&2; exit 2 ;;
esac

case $mode in
  # A FRESH session is a bare `claude`: there is no `--new` flag (measured 2026-14-14 on
  # 2.1.346: `claude --new` exits 1 with "unknown option '--new'", so every default start
  # produced a dead pane and the success path was unreachable).
  resume) launch+=(--resume "$resume_id") ;;
  new) : ;;
esac
launch+=("${harness_args[@]}")

# QUOTE FOR THE SHELL THE PANE RUNS, which is `sh -c`: printf %q is bash-quoting and is wrong here
# for arbitrary args. One helper, so an argv element with a space or a quote cannot split.
shell_quote() { printf '%s' "$1" | sed "s/'/'\\\\''/g; s/^/'/; s/\$/'/"; }
pane_command=
for arg in "${launch[@]}"; do
  [[ -n $pane_command ]] && pane_command+=' '
  pane_command+=$(shell_quote "$arg")
done
# CLAUDE_CODE_SESSION_ID/CLAUDECODE etc. from the CALLING pane must not leak into the new session:
# env -u them, so the new window is a genuinely separate session (a leaked id is how a "new" window
# resumes the old one). The account route (CLAUDE_OD_ACCOUNT) is set, never inherited.
env_unset='-u CLAUDE_CODE_SESSION_ID -u CLAUDECODE -u CLAUDE_CODE_ENTRYPOINT -u CLAUDE_CODE_SSE_PORT'
launch_command=$pane_command
pane_env=()
[[ -v RESUME_READ_STATE ]] && pane_env+=("RESUME_READ_STATE=$RESUME_READ_STATE")
[[ -v CTX_STATE_DIR ]] && pane_env+=("CTX_STATE_DIR=$CTX_STATE_DIR")
# The ROLE is decided by the verb that launched the pane (`ctl new` prints CTX_ROLE), never
# inferred: the hook derives the role's OWN plan path from it, and a pane that carries no role
# resolves to main and may only write main's plan (CTL-127, AGC-43).
# AGC-36 item 1: `--name vbpub-<role>` is how an operator states a role BY HAND (that is exactly
# the spelling `ctl new` emits), so it must carry the role too. Without this the pane got a window
# TITLE that said wp-aio and NO role at all, and resume-read.sh then refused it (measured: a
# Claude pane launched this way could not derive its role while a pi pane could). The derivation
# is deliberately NARROW: only the documented `vbpub-<plain-role>` shape names a role, and an
# explicit CTX_ROLE always WINS over it -- so this can never override a launcher that decided.
if [[ ! -v CTX_ROLE ]]; then
  case $name in
    vbpub-[A-Za-z0-9]*)
      _role=${name#vbpub-}
      [[ ! $_role =~ [^A-Za-z0-9._-] ]] && pane_env+=("CTX_ROLE=$_role") ;;
  esac
fi
[[ -v CTX_ROLE ]] && pane_env+=("CTX_ROLE=$CTX_ROLE")
pane_command="env $env_unset"
for assignment in "${pane_env[@]}"; do pane_command+=" $(shell_quote "$assignment")"; done
pane_command+=" $launch_command"

pane=$(tmux new-window -d -P -F '#{pane_id}' -t "$current_session" -n "$name" -c "$cwd" "$pane_command") || {
  echo 'ERROR: tmux new-window failed' >&2; exit 2; }
[[ $pane =~ ^%[0-9]+$ ]] || { echo "ERROR: tmux reported no pane id ($pane)" >&2; exit 2; }
# AGC-22: the window outlives its harness. Set AFTER creation so it is in force before the harness
# can exit; a window that never becomes ready is left OPEN and readable, not killed.
tmux set-option -w -t "$pane" remain-on-exit on 2>/dev/null || {
  tmux kill-pane -t "$pane" 2>/dev/null || true   # do not leave an unprotected orphan behind (codex-tmux.sh does the same)
  echo "ERROR: tmux could not set remain-on-exit on $pane; the pane would die with its harness" >&2
  exit 2; }

# READINESS is a prompt box, not mere liveness: an empty capture or a login dialog is not ready.
# Same marker resume-lib.sh uses so the two cannot disagree about "idle Claude". A pane that exits
# (pane_dead=1) is reported as a DEATH with its own exit code, never as a slow start.
ready_timeout=${CTL_CLAUDE_WINDOW_READY_SECONDS:?CTL_CLAUDE_WINDOW_READY_SECONDS is not set (see .env.controller)}
[[ $ready_timeout =~ ^[0-9]+$ ]] || { printf "ERROR: CTL_CLAUDE_WINDOW_READY_SECONDS is not a number: %s\n" "$ready_timeout" >&2; exit 2; }
ready=0 dead=0
frame=
for ((tick = 0; tick < ready_timeout; tick++)); do
  state=$(tmux display-message -p -t "$pane" '#{pane_dead}' 2>/dev/null) || { dead=1; break; }
  if [[ $state == 1 ]]; then dead=1; break; fi
  # READY = an idle prompt box, read STRUCTURALLY: the input row (`❯`) with a horizontal rule
  # directly below it, and NO busy marker in the window. The old marker (`? for shortcuts`) is
  # one of a ROTATING tips (measured 2026-14-14: a settled idle pane shows
  # `⏵⏵ bypass permissions on …` instead, so every healthy launch timed out and exited 3).
  frame=$(tmux capture-pane -p -t "$pane" 2>/dev/null) || true
  # The real idle input row is `❯` followed by a NON-BREAKING space (measured fixture bytes e2 9d
  # af c2 a0): resume-lib.sh explicitly maps U+00A0 to a space, and glibc's [[:space:]] does NOT
  # match it here under any locale. Normalise NBSP before the row grep, so the launcher and
  # resume-lib.sh agree on what an empty input row is (CTL-232: this mismatch made every real
  # idle NBSP row fail the strict probe, while the ASCII-space fixture row passed).
  frame=${frame//$'\xc2\xa0'/ }
  # Alternation, NOT a bracket: in a byte locale (C or POSIX, which is what a batch shell often
  # inherits) `[│>❯]` is read as a byte set and never matches the multibyte marker.
  if grep -q 'esc to interrupt' <<<"$frame"; then :            # its own turn is running
  elif grep -qE '^(❯|>|│)[[:space:]]*$' <<<"$frame" && grep -qE '^[─━]{10,}' <<<"$frame"; then ready=1; break
  fi
  sleep 1
done
if (( ! ready )); then
  if (( dead )); then
    printf 'ERROR: the claude pane %s exited before showing its prompt box; the pane is left open and readable (tmux attach, then inspect it)\n' "$pane" >&2
    exit 3
  fi
  # A TIMEOUT MUST QUOTE WHAT THE PANE ACTUALLY SAYS. Measured 2026-12-15: the account was
  # `anthropic:subscription`, which this host has no login for, so the pane came up
  # "Not logged in · run /login" -- a CLEAR symptom that the timeout hid behind "did not
  # show its prompt box". The operator then tried again with the same account. The frame
  # is already captured above, so naming the cause costs one grep.
  # Measured 2026-12-25 on opendesign:volker: panes timed out while the last capture held the
  # prompt box with a startup turn running (`esc to interrupt` on the mode line), and the old
  # generic line ("did not show its prompt box") claimed the box was missing. Classify from the
  # last frame: the busy marker proves a turn is running; the box shape (prompt glyph + rule)
  # without an idle row proves the box is drawn but not ready; only a frame with neither earns
  # the old wording. Readiness itself stays strict (an idle empty prompt row, no busy marker).
  if grep -q 'Not logged in' <<<"$frame"; then
    printf 'ERROR: the claude pane %s is NOT LOGGED IN for account %s (it shows "Not logged in · run /login"); the pane is left open and readable\n' "$pane" "$account" >&2
    printf 'ERROR: pass a logged-in account instead, e.g. --account opendesign:github2 (account-home.py --list names the labels)\n' >&2
    exit 3
  fi
  box_shape=0
  if grep -qE '^(❯|>|│)' <<<"$frame" && grep -qE '^[─━]{10,}' <<<"$frame"; then box_shape=1; fi
  if grep -q 'esc to interrupt' <<<"$frame"; then
    if (( box_shape )); then
      printf 'ERROR: the claude pane %s is still BUSY/STARTING after %s s: the capture shows the prompt box drawn with the esc to interrupt busy marker (a turn is running, not an idle prompt box); the pane is left open and readable (capture it: tmux capture-pane -p -t %s)\n' "$pane" "$ready_timeout" "$pane" >&2
    else
      printf 'ERROR: the claude pane %s is still BUSY/STARTING after %s s: the capture shows the esc to interrupt busy marker (a turn is running, not an idle prompt box); the pane is left open and readable (capture it: tmux capture-pane -p -t %s)\n' "$pane" "$ready_timeout" "$pane" >&2
    fi
    exit 3
  fi
  if (( box_shape )); then
    printf 'ERROR: the claude pane %s shows its prompt box but NOT an idle one after %s s (the input row holds text or a placeholder/tip); the pane is left open and readable (capture it: tmux capture-pane -p -t %s)\n' "$pane" "$ready_timeout" "$pane" >&2
    exit 3
  fi
  printf 'ERROR: the claude pane %s did not show its prompt box within %s s; the pane is left open and readable (capture it before closing: tmux capture-pane -p -t %s)\n' "$pane" "$ready_timeout" "$pane" >&2
  exit 3
fi
printf 'launched: account=%s mode=%s session=%s window=%s\n' "$account" "$mode" "$current_session" "$name" >&2
printf '%s\n' "$pane"
