#!/usr/bin/env bash
set -uo pipefail
# claude-window.sh: the operator's own restart recipe as ONE verb (2026-12-14).
#
#   "it automatically opens in a new window. this is valuable, should be default.
#    i do not want to type those manual commands."
#
# What is judged here, with a fake tmux/claude and NO real server:
#   * a NEW detached window in the CALLER's current session, named after the role;
#   * `remain-on-exit` set on it (AGC-22: the window outlives its harness);
#   * the account decides the route: `subscription` -> plain claude, `opendesign:volker`
#     -> claude-od with CLAUDE_OD_ACCOUNT=volker and the key read from the FILE (never argv);
#   * `--resume ID` continues that session; a bare claude is a fresh one (there is no --new flag);
#   * a pane that exits (pane_dead=1) is reported as a DEATH (exit 3), not a slow start;
#   * not inside tmux is a usage refusal (exit 2), and nothing is created.
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/claude-window-test.XXXXXX")
cleanup() { rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

BIN=$ROOT/bin
mkdir -p "$BIN" "$ROOT/home" "$ROOT/cwd"
cat > "$ROOT/home/.env.ai" <<'ENV'
OPENDESIGN_API_KEY_VOLKER='secret-volker-marker'
ENV
chmod 0600 "$ROOT/home/.env.ai"

cat > "$BIN/tmux" <<'TMUX'
#!/usr/bin/env bash
set -uo pipefail
: "${CW_ARGV:?}"
printf '%s\0' "$@" >> "$CW_ARGV"
case ${1-} in
  display-message)
    fmt=${!#}
    case $fmt in
      '#{session_name}') [[ ${CW_SESSION_RC:-0} == 0 ]] && printf 'vscode-1\n' && exit 0 ; exit 1 ;;
      '#{pane_dead}') [[ ${CW_DEAD:-0} == 1 ]] && printf '1\n' || printf '0\n' ; exit 0 ;;
      *) printf '%s\n' "${CW_PANE:-%7}"; exit 0 ;;
    esac ;;
  new-window)
    # -P -F '#{pane_id}': the launcher reads this as its handle.
    printf '%s\n' "${CW_PANE:-%7}"
    exit 0 ;;
  set-option) printf '%s\0' "$@" >> "$CW_SETOPT"; exit 0 ;;
  capture-pane)
    [[ ${CW_DEAD:-0} == 1 ]] && exit 1
    # The REAL settled idle shape (measured on 2.1.346): the input row, a rule under it, and
    # the mode line. `? for shortcuts` is one rotating tip and appears only sometimes, which is
    # why the launcher must not depend on it.
    if [[ ${CW_READY:-1} == 1 ]]; then printf 'some output\n\n──────────────────────────────\n❯ \n──────────────────────────────\n  ⏵⏵ bypass permissions on (shift+tab to cycle)\n'
    else printf 'login dialog\n'; fi
    exit 0 ;;
  *) exit 2 ;;
esac
TMUX
cat > "$BIN/claude" <<'CLAUDE'
#!/usr/bin/env bash
printf '%s\0' "$@" > "$CW_CLAUDE_ARGV"
CLAUDE
cat > "$BIN/claude-od" <<'CLAUDEOD'
#!/usr/bin/env bash
printf '%s\0' "$@" > "$CW_CLAUDOD_ARGV"
printf '%s\n' "${CLAUDE_OD_ACCOUNT:-unset}" > "$CW_CLAUDOD_ACCOUNT"
CLAUDEOD
chmod 0700 "$BIN/tmux" "$BIN/claude" "$BIN/claude-od"

export CW_ARGV=$ROOT/argv CW_SETOPT=$ROOT/setopt
export CW_CLAUDE_ARGV=$ROOT/claude.argv CW_CLAUDOD_ARGV=$ROOT/claudod.argv CW_CLAUDOD_ACCOUNT=$ROOT/claudod.account

run() { # rest = verb argv; CW_ACCOUNT overrides the default label for one call
  # CTL-127: the ROLE the caller was given must reach the pane beside the state values. An
  # UNSET role passes NOTHING (never `CTX_ROLE=`, which the hook would read as no role at all).
  local -a role_env=()
  [[ -n ${CW_ROLE-} ]] && role_env=("CTX_ROLE=$CW_ROLE")
  : > "$CW_ARGV"; : > "$CW_SETOPT"; rm -f "$ROOT"/claude*.argv "$ROOT"/claudod.account
  env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" \
    CTL_ACCOUNT_WINDOW_CLAUDE="${CW_ACCOUNT:-anthropic:subscription}" CTL_CLAUDE_WINDOW_READY_SECONDS=5 \
    CTL_SOURCE_FILES="$ROOT/home/.env.ai" CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
    CW_CLAUDE_ARGV="$CW_CLAUDE_ARGV" CW_CLAUDOD_ARGV="$CW_CLAUDOD_ARGV" \
    CW_CLAUDOD_ACCOUNT="$CW_CLAUDOD_ACCOUNT" \
    CW_SESSION_RC="${CW_SESSION_RC:-0}" CW_DEAD="${CW_DEAD:-0}" CW_READY="${CW_READY:-1}" \
    "${role_env[@]}" \
    bash "$CONTROLLER_DIR/claude-window.sh" --cwd "$ROOT/cwd" "$@"
}
has() { local w=$1; shift; local a; for a in "$@"; do [[ $a == "$w" ]] && return 0; done; return 1; }
contains() { has "$1" "${@:2}" || fail "expected argv element: $1"; }
# The fake tmux RECORDS the pane command it was handed (it does not run it: a real server would,
# inside a real pane). The command is shell-quoted for `sh -c`, so substring assertions on the
# quoted form are the honest check here - which harness, which account, resume or new.
pane_command() { # the element that is the PANE COMMAND: it starts with `env -u CLAUDE...`
  local -a l=(); local e
  mapfile -d '' -t l < "$CW_ARGV"
  for e in "${l[@]}"; do
    [[ $e == 'env -u CLAUDE_CODE_SESSION_ID'* ]] && { printf '%s' "$e"; return 0; }
  done
  printf ''
}

# 1. New session, subscription account: a DETACHED window, remain-on-exit, plain claude.
out=$(run --name cmru 2>"$ROOT/err1"); rc=$?
[[ $rc -eq 0 ]] || fail "new-session launch exited $rc: $(cat "$ROOT/err1")"
[[ $out == '%7' ]] || fail "pane id not printed on stdout (got: $out)"
mapfile -d '' -t a < "$CW_ARGV"
contains new-window "${a[@]}"
contains '-d' "${a[@]}"
contains cmru "${a[@]}"
contains vscode-1 "${a[@]}"
[[ -s $CW_SETOPT ]] || fail 'remain-on-exit was not set'
mapfile -d '' -t s < "$CW_SETOPT"
contains remain-on-exit "${s[@]}"
contains on "${s[@]}"
cmd=$(pane_command)
[[ $cmd == *"'claude'"* ]] || fail "plain claude is not the pane command: $cmd"
# `--new` is NOT a claude flag (measured 2.1.346: "unknown option '--new'", so every default
# start died); a bare claude is the fresh session.
[[ $cmd != *"'--new'"* ]] || fail "claude was started with a flag it does not have: $cmd"
[[ $cmd != *claude-od* ]] || fail 'claude-od ran for the subscription account'
[[ $cmd == *'-u CLAUDE_CODE_SESSION_ID'* ]] || fail 'the caller session id was not stripped from the new window'
[[ $cmd != *CTX_ROLE=* ]] || fail 'a pane launched with no role was still handed CTX_ROLE'

# 2. Resume an id: claude --resume <id>, and no --new either.
out=$(run --resume 1b51f133-6891-457d-a531-323b611404ef 2>"$ROOT/err2"); rc=$?
[[ $rc -eq 0 ]] || fail "resume launch exited $rc: $(cat "$ROOT/err2")"
cmd=$(pane_command)
[[ $cmd == *"'--resume'"* ]] || fail "a resumed launch did not pass --resume: $cmd"
[[ $cmd == *1b51f133-6891-457d-a531-323b611404ef* ]] || fail "the session id is not in the pane command: $cmd"
[[ $cmd != *"'--new'"* ]] || fail 'a resumed launch also passed --new'

# 3. Open Design account: claude-od with CLAUDE_OD_ACCOUNT=volker, key from the FILE.
out=$(run --account opendesign:volker --name od 2>"$ROOT/err3"); rc=$?
[[ $rc -eq 0 ]] || fail "opendesign launch exited $rc: $(cat "$ROOT/err3")"
cmd=$(pane_command)
[[ $cmd == *claude-od* ]] || fail "claude-od is not the pane command for an opendesign account: $cmd"
[[ $cmd == *"CLAUDE_OD_ACCOUNT=volker"* ]] || fail "the route account is not volker: $cmd"
if grep -aFq 'secret-volker-marker' "$CW_ARGV"; then
  fail 'the route key appeared in an argv (ps would show it)'
fi

# 4. A pane that exits: reported as a DEATH with exit 3, and NOT killed (remain-on-exit stands).
CW_DEAD=1 out=$(run --name dead 2>"$ROOT/err4"); rc=$?
[[ $rc -eq 3 ]] || fail "a dead pane was not exit 3 (got $rc)"
grep -Fq 'exited before showing its prompt box' "$ROOT/err4" || fail 'the death was not reported by name'

# 5. Not inside tmux: a usage refusal, nothing created.
: > "$CW_ARGV"
if env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" \
  CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=5 \
  CTL_SOURCE_FILES="$ROOT/home/.env.ai" CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
  CW_SESSION_RC=1 \
  CW_CLAUDE_ARGV="$CW_CLAUDE_ARGV" CW_CLAUDOD_ARGV="$CW_CLAUDOD_ARGV" CW_CLAUDOD_ACCOUNT="$CW_CLAUDOD_ACCOUNT" \
  bash "$CONTROLLER_DIR/claude-window.sh" >/dev/null 2>&1; then
  fail 'launcher started a window without being inside a tmux session'
fi
has new-window "$(tr '\0' '\n' < "$CW_ARGV")" && fail 'a window was created although not inside tmux'

# 6. CTL-127: `ctl new` prints CTX_ROLE=<project>; this launcher must FORWARD it into the pane
#    env, so the SessionStart/forced-yield hook derives the role's OWN plan path (AGC-43).
# (CW_DEAD=0: a prefix assignment on a FUNCTION call persists in this shell, so case 4's
# CW_DEAD=1 would otherwise leak into this case and read a healthy pane as a death.)
CW_ROLE=agctl CW_DEAD=0 out=$(run --name agctl 2>"$ROOT/err6"); rc=$?
[[ $rc -eq 0 ]] || fail "role launch exited $rc: $(cat "$ROOT/err6")"
cmd=$(pane_command)
[[ $cmd == *"CTX_ROLE=agctl"* ]] || fail "the role did not reach the pane env: $cmd"

# 7. AGC-36 item 1: `--name vbpub-<role>` IS the operator stating a role by hand. Case 6 shows an
#    UNSET role passing nothing; the gap was that a name with the role's own documented shape still
#    carried no role, so a Claude pane could not derive it (measured: that pane refused, while the
#    pi path resolved). `vbpub-` is exactly the spelling `ctl new` pairs with CTX_ROLE.
CW_ROLE= CW_DEAD=0 out=$(run --name vbpub-wp-aio 2>"$ROOT/err7"); rc=$?
[[ $rc -eq 0 ]] || fail "vbpub-name launch exited $rc: $(cat "$ROOT/err7")"
cmd=$(pane_command)
[[ $cmd == *"CTX_ROLE=wp-aio"* ]] || fail "a --name vbpub-<role> carried no role into the pane: $cmd"
# NEGATIVE half, and the one that keeps this narrow: a name WITHOUT the documented prefix must
# still carry NO role. Otherwise every pane ever named would silently claim to be a project
# controller -- which is the misdirection AGC-41 layer 2 removed, arriving by another door.
CW_ROLE= CW_DEAD=0 out=$(run --name plain-window 2>"$ROOT/err8"); rc=$?
[[ $rc -eq 0 ]] || fail "plain-name launch exited $rc: $(cat "$ROOT/err8")"
cmd=$(pane_command)
[[ $cmd != *"CTX_ROLE="* ]] || fail "a plain window name invented a role: $cmd"
# And the PRECEDENCE half: an explicit CTX_ROLE always WINS over the name, so a launcher that
# already decided is never overridden by a --name someone happened to pass.
CW_ROLE=agctl CW_DEAD=0 out=$(run --name vbpub-something-else 2>"$ROOT/err9"); rc=$?
[[ $rc -eq 0 ]] || fail "precedence launch exited $rc: $(cat "$ROOT/err9")"
cmd=$(pane_command)
[[ $cmd == *"CTX_ROLE=agctl"* ]] || fail "the --name overrode an explicit CTX_ROLE: $cmd"

echo "PASS claude-window: detached window + remain-on-exit, resume vs new, account route, role forwarded, name-derived role, death reported"
