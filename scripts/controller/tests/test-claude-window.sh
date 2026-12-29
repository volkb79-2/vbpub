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
# Test-side seam: the mutation harness points this at a staged copy; production is unchanged.
CW_SCRIPT=${CW_SCRIPT:-$CONTROLLER_DIR/claude-window.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/claude-window-test.XXXXXX")
cleanup() { rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

BIN=$ROOT/bin
mkdir -p "$BIN" "$ROOT/home" "$ROOT/cwd" "$ROOT/state" "$ROOT/repo"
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
      '#{@vbpub_harness_exited}') printf '%s\n' "${CW_MARKER:-}" ; exit 0 ;;
      $'#{pane_id}\t#{pane_dead}\t#{pane_current_command}') printf '%%7\t%s\t%s\n' "${CW_DEAD:-0}" "${CW_PANE_CMD:-bash}" ; exit 0 ;;
      *) printf '%s\n' "${CW_PANE:-%7}"; exit 0 ;;
    esac ;;
  new-window)
    # -P -F '#{pane_id}': the launcher reads this as its handle.
    printf '%s\n' "${CW_PANE:-%7}"
    exit 0 ;;
  set-option) printf '%s\0' "$@" >> "$CW_SETOPT"; exit 0 ;;
  set-hook) printf '%s\0' "$@" >> "$CW_SETOPT"; exit 0 ;;
  respawn-pane) printf '%s\0' "$@" >> "$CW_ARGV"; exit 0 ;;
  load-buffer) printf '%s\0' "$@" >> "$CW_ARGV"; exit 0 ;;
  paste-buffer) printf '%s\0' "$@" >> "$CW_ARGV"; [[ ${CW_PASTE_FAIL:-0} == 1 ]] && exit 1; exit 0 ;;
  send-keys) printf '%s\0' "$@" >> "$CW_ARGV"; exit 0 ;;
  capture-pane)
    [[ ${CW_DEAD:-0} == 1 ]] && exit 1
    if [[ ${CW_NOT_LOGGED_IN:-0} == 1 ]]; then
      printf 'some output\n\nNot logged in · run /login\n'
      exit 0
    fi
    if [[ ${CW_BUSY:-0} == 1 ]]; then
      # A startup turn running: the prompt box is drawn with the REAL NBSP input row, and the
      # mode line carries the busy marker (measured volker shape).
      printf 'some output\n\n──────────────────────────────\n❯\xc2\xa0\n──────────────────────────────\n  ⏵⏵ bypass permissions on (shift+tab to cycle) · esc to interrupt · ← 10 agents\n'
      exit 0
    fi
    if [[ ${CW_BOX_TEXT:-0} == 1 ]]; then
      # The prompt box with a placeholder/tip in the input row: no busy marker, but not an empty row.
      printf 'some output\n\n──────────────────────────────\n❯ Try "explain this code"\n──────────────────────────────\n  ⏵⏵ bypass permissions on (shift+tab to cycle) · ← 10 agents\n'
      exit 0
    fi
    if [[ ${CW_DELAY_TICKS:-0} -gt 0 ]]; then
      n=$(cat "$CW_CAPTURES" 2>/dev/null || echo 0)
      n=$((n + 1))
      printf '%s' "$n" > "$CW_CAPTURES"
      if (( n <= CW_DELAY_TICKS )); then printf 'starting up\n'; exit 0; fi
      printf 'some output\n\n──────────────────────────────\n❯\xc2\xa0\n──────────────────────────────\n  ⏵⏵ bypass permissions on (shift+tab to cycle)\n'
      exit 0
    fi
    # The REAL settled idle shape (measured on 2.1.346): the input row is `❯` + NBSP (as in the
    # sanitized real fixture tests/fixtures/keepalive/idle-agents-panel.ansi), a rule under it,
    # and the mode line. `? for shortcuts` is one rotating tip and appears only sometimes, which is
    # why the launcher must not depend on it. The strict probe must accept the NBSP row (CTL-232);
    # the ASCII-space row is covered separately by case 12.
    if [[ ${CW_ASCII_SPACE:-0} == 1 ]]; then printf 'some output\n\n──────────────────────────────\n❯ \n──────────────────────────────\n  ⏵⏵ bypass permissions on (shift+tab to cycle)\n'
    elif [[ ${CW_READY:-1} == 1 ]]; then printf 'some output\n\n──────────────────────────────\n❯\xc2\xa0\n──────────────────────────────\n  ⏵⏵ bypass permissions on (shift+tab to cycle)\n'
    else printf 'login dialog\n'; fi
    exit 0 ;;
  *) exit 2 ;;
esac
TMUX
# Finding 4 fixtures: a prepared topic + --prose-from so the launch carries an expected session id
# and a saved seed artifact. Fake extractor emits prose; transcript exists under $HOME/.claude.
mkdir -p "$ROOT/repo/scripts/controller" "$ROOT/repo/agctl/src/agctl/templates" "$ROOT/home/.claude/projects/x"
cp -- "$CONTROLLER_DIR/ctl-start.py" "$CONTROLLER_DIR/ctl-compact.py" "$CONTROLLER_DIR/ctl-prime.py" \
  "$CONTROLLER_DIR/ctl-resume-prose.py" "$CONTROLLER_DIR/account-home.py" "$ROOT/repo/scripts/controller/"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-state.md" \
  "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-prime.md" "$ROOT/repo/agctl/src/agctl/templates/"
: > "$ROOT/repo/agctl/src/agctl/__init__.py"
mkdir -p "$ROOT/repo/agctl/src/agctl/controller"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/__init__.py" "$ROOT/repo/agctl/src/agctl/__init__.py"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/controller/__init__.py" "$CONTROLLER_DIR/../../agctl/src/agctl/controller/persistence.py" "$ROOT/repo/agctl/src/agctl/controller/"
printf '{"type":"user","message":{"role":"user","content":"old"}}\n' \
  > "$ROOT/home/.claude/projects/x/33333333-3333-3333-3333-333333333333.jsonl"
cat > "$BIN/fake-extract" <<'EXTRACT'
#!/usr/bin/env bash
[[ ${1-} == extract ]] || exit 2
printf 'old prose line\n'
EXTRACT
chmod 0700 "$BIN/fake-extract"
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
  # CTL-127: the TOPIC the caller was given must reach the pane beside the state values. An
  # UNSET topic passes NOTHING (never `CTX_TOPIC=`, which the hook would read as no topic at all).
  local -a role_env=()
  [[ -n ${CW_TOPIC-} ]] && role_env=("CTX_TOPIC=$CW_TOPIC")
  : > "$CW_ARGV"; : > "$CW_SETOPT"; rm -f "$ROOT"/claude*.argv "$ROOT"/claudod.account "$ROOT"/captures
  env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" AGCTL_SRC="$CONTROLLER_DIR/../../agctl/src" \
    CTL_ACCOUNT_WINDOW_CLAUDE="${CW_ACCOUNT:-anthropic:subscription}" CTL_CLAUDE_WINDOW_READY_SECONDS="${CW_TIMEOUT:-5}" \
    CTL_PICK="${CW_PICK:-off}" \
    CTL_SOURCE_FILES="$ROOT/home/.env.ai" CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
    CW_CLAUDE_ARGV="$CW_CLAUDE_ARGV" CW_CLAUDOD_ARGV="$CW_CLAUDOD_ARGV" \
    CW_CLAUDOD_ACCOUNT="$CW_CLAUDOD_ACCOUNT" CW_CAPTURES="$ROOT/captures" \
    CW_SESSION_RC="${CW_SESSION_RC:-0}" CW_DEAD="${CW_DEAD:-0}" CW_READY="${CW_READY:-1}" \
    CW_NOT_LOGGED_IN="${CW_NOT_LOGGED_IN:-0}" CW_BUSY="${CW_BUSY:-0}" \
    CW_BOX_TEXT="${CW_BOX_TEXT:-0}" CW_DELAY_TICKS="${CW_DELAY_TICKS:-0}" \
    CW_ASCII_SPACE="${CW_ASCII_SPACE:-0}" CW_PASTE_FAIL="${CW_PASTE_FAIL:-0}" CW_MARKER="${CW_MARKER:-}" \
    CTL_EXTRACT_BIN="$BIN/fake-extract" \
    "${role_env[@]}" \
    bash "$CW_SCRIPT" --cwd "$ROOT/cwd" --new-window \
      --state-dir "$ROOT/state" --repo-root "$ROOT/repo" "$@"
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
[[ $cmd != *CTX_TOPIC=* ]] || fail 'a pane launched with no topic was still handed CTX_TOPIC'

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
if env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" AGCTL_SRC="$CONTROLLER_DIR/../../agctl/src" \
  CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=5 \
  CTL_SOURCE_FILES="$ROOT/home/.env.ai" CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
  CW_SESSION_RC=1 \
  CW_CLAUDE_ARGV="$CW_CLAUDE_ARGV" CW_CLAUDOD_ARGV="$CW_CLAUDOD_ARGV" CW_CLAUDOD_ACCOUNT="$CW_CLAUDOD_ACCOUNT" \
  bash "$CW_SCRIPT" >/dev/null 2>&1; then
  fail 'launcher started a window without being inside a tmux session'
fi
has new-window "$(tr '\0' '\n' < "$CW_ARGV")" && fail 'a window was created although not inside tmux'

# 6. CTL-127: the caller's CTX_TOPIC=<topic> carrier must be FORWARDED into the pane
#    env, so the SessionStart/forced-yield hook derives the role's OWN plan path (AGC-43).
# (CW_DEAD=0: a prefix assignment on a FUNCTION call persists in this shell, so case 4's
# CW_DEAD=1 would otherwise leak into this case and read a healthy pane as a death.)
CW_TOPIC=agctl CW_DEAD=0 out=$(run --name agctl 2>"$ROOT/err6"); rc=$?
[[ $rc -eq 0 ]] || fail "role launch exited $rc: $(cat "$ROOT/err6")"
cmd=$(pane_command)
[[ $cmd == *"CTX_TOPIC=agctl"* ]] || fail "the topic did not reach the pane env: $cmd"

# 7. AGC-36 item 1: `--name vbpub-<topic>` IS the operator stating a topic by hand. Case 6 shows an
#    UNSET topic passing nothing; the gap was that a name with the topic's own documented shape still
#    carried no topic, so a Claude pane could not derive it (measured: that pane refused, while the
#    pi path resolved). `vbpub-` is exactly the spelling `ctl start` pairs with CTX_TOPIC.
CW_TOPIC="" CW_DEAD=0 out=$(run --name vbpub-wp-aio 2>"$ROOT/err7"); rc=$?
[[ $rc -eq 0 ]] || fail "vbpub-name launch exited $rc: $(cat "$ROOT/err7")"
cmd=$(pane_command)
[[ $cmd == *"CTX_TOPIC=wp-aio"* ]] || fail "a --name vbpub-<topic> carried no topic into the pane: $cmd"
# NEGATIVE half, and the one that keeps this narrow: a name WITHOUT the documented prefix must
# still carry NO role. Otherwise every pane ever named would silently claim to be a project
# controller -- which is the misdirection AGC-41 layer 2 removed, arriving by another door.
CW_TOPIC="" CW_DEAD=0 out=$(run --name plain-window 2>"$ROOT/err8"); rc=$?
[[ $rc -eq 0 ]] || fail "plain-name launch exited $rc: $(cat "$ROOT/err8")"
cmd=$(pane_command)
[[ $cmd != *"CTX_TOPIC="* ]] || fail "a plain window name invented a topic: $cmd"
# And the PRECEDENCE half: an explicit CTX_TOPIC always WINS over the name, so a launcher that
# already decided is never overridden by a --name someone happened to pass.
CW_TOPIC=agctl CW_DEAD=0 out=$(run --name vbpub-something-else 2>"$ROOT/err9"); rc=$?
[[ $rc -eq 0 ]] || fail "precedence launch exited $rc: $(cat "$ROOT/err9")"
cmd=$(pane_command)
[[ $cmd == *"CTX_TOPIC=agctl"* ]] || fail "the --name overrode an explicit CTX_TOPIC: $cmd"

# 8. CTL-232: timeout with a BUSY frame (box drawn, `esc to interrupt` on the mode line) must stay
#    exit 3 and name the busy marker, not claim the prompt box was never shown.
CW_TOPIC="" CW_DEAD=0 CW_READY=1 CW_NOT_LOGGED_IN=0 CW_BUSY=1 CW_BOX_TEXT=0 CW_DELAY_TICKS=0 CW_TIMEOUT=2 \
  out=$(run --name busy 2>"$ROOT/err10"); rc=$?
[[ $rc -eq 3 ]] || fail "a busy pane was not exit 3 (got $rc)"
grep -Fq 'esc to interrupt' "$ROOT/err10" || fail "the busy timeout did not name the busy marker: $(cat "$ROOT/err10")"
grep -Fq 'still BUSY/STARTING' "$ROOT/err10" || fail 'the busy timeout did not say the pane is still busy/starting'
grep -Fq 'did not show its prompt box' "$ROOT/err10" && fail 'a busy box was reported as "did not show its prompt box"'

# 9. CTL-232: timeout with the box drawn but a placeholder/tip in the input row: exit 3 and say
#    the prompt box is visible but not idle, not that it was never shown.
CW_TOPIC="" CW_DEAD=0 CW_READY=1 CW_NOT_LOGGED_IN=0 CW_BUSY=0 CW_BOX_TEXT=1 CW_DELAY_TICKS=0 CW_TIMEOUT=2 \
  out=$(run --name placeholder 2>"$ROOT/err11"); rc=$?
[[ $rc -eq 3 ]] || fail "a placeholder-row pane was not exit 3 (got $rc)"
grep -Fq 'shows its prompt box but NOT an idle one' "$ROOT/err11" || fail "the placeholder timeout did not say the box is visible but not idle: $(cat "$ROOT/err11")"
grep -Fq 'did not show its prompt box' "$ROOT/err11" && fail 'a visible box with a placeholder was reported as "did not show its prompt box"'

# 10. CTL-232: delayed paint. The box is absent for the first 2 captures and then appears: the
#     probe waits through the startup output and succeeds when the box arrives.
CW_TOPIC="" CW_DEAD=0 CW_READY=1 CW_NOT_LOGGED_IN=0 CW_BUSY=0 CW_BOX_TEXT=0 CW_DELAY_TICKS=2 CW_TIMEOUT=5 \
  out=$(run --name delayed 2>"$ROOT/err12"); rc=$?
[[ $rc -eq 0 ]] || fail "a delayed-box launch exited $rc: $(cat "$ROOT/err12")"
[[ $out == '%7' ]] || fail "delayed-box pane id not printed on stdout (got: $out)"
grep -Fq 'launched:' "$ROOT/err12" || fail 'a delayed-box launch did not report launched'

# 11. The unchanged branches stay truthful: a frame with NO box shape still gets the old wording
#     and exit 3; a `Not logged in` frame still gets its own branch and exit 3.
CW_TOPIC="" CW_DEAD=0 CW_READY=0 CW_NOT_LOGGED_IN=0 CW_BUSY=0 CW_BOX_TEXT=0 CW_DELAY_TICKS=0 CW_TIMEOUT=1 \
  out=$(run --name nobox 2>"$ROOT/err13"); rc=$?
[[ $rc -eq 3 ]] || fail "a no-box pane was not exit 3 (got $rc)"
grep -Fq 'did not show its prompt box' "$ROOT/err13" || fail "a no-box timeout lost its wording: $(cat "$ROOT/err13")"
CW_TOPIC="" CW_DEAD=0 CW_READY=1 CW_NOT_LOGGED_IN=1 CW_BUSY=0 CW_BOX_TEXT=0 CW_DELAY_TICKS=0 CW_TIMEOUT=1 \
  out=$(run --name nologin 2>"$ROOT/err14"); rc=$?
[[ $rc -eq 3 ]] || fail "a logged-out pane was not exit 3 (got $rc)"
grep -Fq 'NOT LOGGED IN' "$ROOT/err14" || fail "a logged-out pane lost its own branch: $(cat "$ROOT/err14")"

# 12. The ASCII-space prompt row (`❯ `) keeps working alongside the real NBSP row: the probe
#     must accept both the NBSP idle row (the default fake frame) and the ASCII-space form.
CW_TOPIC="" CW_DEAD=0 CW_READY=1 CW_NOT_LOGGED_IN=0 CW_BUSY=0 CW_BOX_TEXT=0 CW_DELAY_TICKS=0 \
  CW_ASCII_SPACE=1 CW_TIMEOUT=2 out=$(run --name ascii 2>"$ROOT/err15"); rc=$?
[[ $rc -eq 0 ]] || fail "the ASCII-space prompt row was not accepted (exit $rc): $(cat "$ROOT/err15")"

# 13. Finding 4: ordered receipts (process-started, session-ready bound to session_id,
#     registration-committed, seed-pasted-unsent) and commit BEFORE paste.
OLD_ID=33333333-3333-3333-3333-333333333333
: > "$CW_ARGV"
out=$(run --name rcpt --topic rcptopic --prose-from "$OLD_ID" 2>"$ROOT/err16"); rc=$?
[[ $rc -eq 0 ]] || fail "receipt launch exited $rc: $(cat "$ROOT/err16")"
SEED=$(ls "$ROOT"/state/sessions/*/seed-prose.md 2>/dev/null | head -1)
[[ -n $SEED && -s $SEED ]] || fail 'receipt launch did not save seed-prose.md'
grep -q '^receipt: process-started ' "$ROOT/err16" || fail 'no process-started receipt'
# Review #2 finding 5: a managed launch with a prepared session exports the deferred-ownership
# flag so the SessionStart hook (startup|resume|compact) does not write sessions/index.tsv or
# seed the prepared dir before the waiter commits registration (the Pi launcher's contract).
cmd=$(pane_command)
[[ $cmd == *"CTL_REGISTER_DEFERRED=1"* ]] || fail "managed topic launch did not export CTL_REGISTER_DEFERRED=1: $cmd"
grep -q '^receipt: session-ready .*session_id=' "$ROOT/err16" \
  || fail "session-ready receipt not bound to the launch session id (generation): $(grep receipt: "$ROOT/err16")"
ready_sid=$(grep '^receipt: session-ready ' "$ROOT/err16" | sed 's/.*session_id=\([^ ]*\).*/\1/')
[[ -n $ready_sid && $ready_sid != '-' ]] || fail "session-ready receipt carries no session id: $ready_sid"
grep -aq -- '--session-id' "$CW_ARGV" || fail 'fresh receipt launch was not a fresh --session-id launch'
grep -q '^receipt: registration-committed ' "$ROOT/err16" || fail 'no registration-committed receipt'
grep -q '^receipt: seed-pasted-unsent ' "$ROOT/err16" || fail 'no seed-pasted-unsent receipt'
ready_line=$(grep -n '^receipt: session-ready' "$ROOT/err16" | cut -d: -f1)
commit_line=$(grep -n '^receipt: registration-committed' "$ROOT/err16" | cut -d: -f1)
paste_line=$(grep -n '^receipt: seed-pasted-unsent' "$ROOT/err16" | cut -d: -f1)
(( ready_line < commit_line && commit_line < paste_line )) \
  || fail 'claude receipts out of order (want session-ready < registration-committed < seed-pasted-unsent)'
# Paste failure AFTER commit (a fresh topic seeded from prose): seed-not-pasted receipt names the
# artifact, exit 2, saved seed kept, and the registration was committed BEFORE the paste attempt.
: > "$CW_ARGV"
CW_PASTE_FAIL=1 out=$(run --name pastefail --topic pfail --prose-from "$OLD_ID" 2>"$ROOT/err17"); rc=$?
[[ $rc -eq 2 ]] || fail "paste failure rc was $rc (want 2): $(cat "$ROOT/err17")"
grep -q '^receipt: seed-not-pasted reason=paste-failed artifact=' "$ROOT/err17" || fail "no seed-not-pasted receipt: $(cat "$ROOT/err17")"
grep -q '^receipt: seed-pasted-unsent' "$ROOT/err17" && fail 'paste failure claimed seed-pasted-unsent'
grep -q '^receipt: registration-committed ' "$ROOT/err17" || fail 'paste failure did not commit before the paste (one order: commit then paste)'
pf_seed=$(sed -n 's/.*artifact=\([^ ]*\).*/\1/p' "$ROOT/err17" | head -1)
[[ -n $pf_seed && -s $pf_seed ]] || fail "paste failure lost the saved seed artifact: $pf_seed"

# 14. CTL-237: --prose-from with NO topic refuses loudly (exit 2 naming --topic) BEFORE anything
#     is prepared -- never a silent prose drop.
CW_TOPIC="" : > "$CW_ARGV"
out=$(CW_TOPIC="" CW_PASTE_FAIL=0 run --name notopic --prose-from "$OLD_ID" 2>"$ROOT/err18"); rc=$?
[[ $rc -eq 2 ]] || fail "--prose-from without a topic exited $rc (want 2): $(cat "$ROOT/err18")"
grep -q -- '--topic' "$ROOT/err18" || fail "the no-topic prose refusal did not name --topic: $(cat "$ROOT/err18")"
grep -qF -- "--prose-from $OLD_ID" "$ROOT/err18" || fail "the refusal did not name the correct invocation: $(cat "$ROOT/err18")"
[[ ! -e $ROOT/state/notopic ]] || fail 'the refused no-topic prose start created topic files'
has paste-buffer "$(tr '\0' '\n' < "$CW_ARGV")" && fail 'the refused no-topic prose start pasted something'

# 15. CTL-237: one positional <topic> word is the TOPIC on start: prepare+commit+paste run with
#     the real prose artifact, and the word is never forwarded to the harness as a prompt.
: > "$CW_ARGV"
out=$(CW_TOPIC="" CW_PASTE_FAIL=0 run --name poswin --prose-from "$OLD_ID" pos-topic 2>"$ROOT/err19"); rc=$?
[[ $rc -eq 0 ]] || fail "positional-topic prose launch exited $rc: $(cat "$ROOT/err19")"
pos_row=$(grep $'^pos-topic\t' "$ROOT/state/sessions/index.tsv") || fail 'the positional topic was not registered'
pos_sid=${pos_row#*$'\t'}
POS_SEED=$ROOT/state/sessions/$pos_sid/seed-prose.md
[[ -s $POS_SEED ]] || fail 'positional-topic launch did not save seed-prose.md under its session dir'
grep -qF 'old prose line' "$POS_SEED" || fail "the seed artifact does not carry the extracted prose: $POS_SEED"
grep -q '^receipt: registration-committed ' "$ROOT/err19" || fail 'positional-topic launch did not commit registration'
grep -q '^receipt: seed-pasted-unsent ' "$ROOT/err19" || fail 'positional-topic launch did not paste the seed'
p_ready=$(grep -n '^receipt: session-ready' "$ROOT/err19" | cut -d: -f1)
p_commit=$(grep -n '^receipt: registration-committed' "$ROOT/err19" | cut -d: -f1)
p_paste=$(grep -n '^receipt: seed-pasted-unsent' "$ROOT/err19" | cut -d: -f1)
(( p_ready < p_commit && p_commit < p_paste )) || fail 'positional-topic receipts out of order'
cmd=$(pane_command)
[[ $cmd == *'CTX_TOPIC=pos-topic'* ]] || fail "the positional topic did not bind the pane topic: $cmd"
[[ $cmd != *"'pos-topic'"* ]] || fail "the positional topic word was forwarded into the harness argv: $cmd"
mapfile -d '' -t pa < "$CW_ARGV"
contains paste-buffer "${pa[@]}"
contains load-buffer "${pa[@]}"
grep -aq "$POS_SEED" "$CW_ARGV" || fail 'the paste buffer did not name the prose artifact'

# 16. CTL-238: the limit-aware picker chooses the account for a FRESH controller start when
#     neither --account nor CTL_PICK=off names one; an explicit --account wins and is explained;
#     a picker that cannot decide falls back to the static CTL_ACCOUNT_WINDOW_CLAUDE default.
#     The picker's own observation seam (AGCTL_LIMITS_JSON) supplies a fixture where the
#     volker account is EXHAUSTED and github2 is usable, so the chosen label is github2.
mkdir -p "$ROOT/home/.codex-opendesign-volker"
OD_WIN='{"observations":[
 {"account":"opendesign:volker","source":"test","observed_at":1000.0,"used_percent":100.0,
  "primary":{"used_percent":100.0,"window_minutes":300,"resets_at":1100.0},"secondary":null,"detail":null},
 {"account":"opendesign:github2","source":"test","observed_at":1000.0,"used_percent":20.0,
  "primary":{"used_percent":20.0,"window_minutes":300,"resets_at":2000.0},"secondary":null,"detail":null}]}'
pick_root=$ROOT/pick
mkdir -p "$pick_root"
cat > "$pick_root/ctl-pick.py" <<'PICK'
#!/usr/bin/env python3
# The test seam: the launcher calls its own ctl-pick.py; this fixture files that role so the
# picker's account/model/effort reach the pane without a live agctl or a provider RPC.
import json, os, sys
args = sys.argv[1:]
role = os.environ.get("AGENT_ROLE") or "controller"
if "--role" in args:
    role = args[args.index("--role") + 1]
doc = {"role": role, "route": "od-eco-github2", "account": "opendesign:github2",
       "model": "picked-model", "effort": "high", "source": "policy", "reason": None}
print(json.dumps(doc) if "--json" in args else "receipt: pick role=%s route=od-eco-github2 account=opendesign:github2 model=picked-model effort=high source=policy reason=none" % role)
PICK
chmod +x "$pick_root/ctl-pick.py"
# The launcher resolves ctl-pick.py beside ITSELF, so stage a copy of claude-window.sh and the
# sibling helpers it sources in a directory whose ctl-pick.py is the fixture (a real launcher
# always finds the real picker; the seam is the launcher ITSELF).
pick_dir=$ROOT/pick-kit
mkdir -p "$pick_dir"
cp -- "$CONTROLLER_DIR/claude-window.sh" "$CONTROLLER_DIR/lib.sh" "$CONTROLLER_DIR/account-home.py" \
  "$CONTROLLER_DIR/ctl-start.py" "$CONTROLLER_DIR/model-defaults.json" "$CONTROLLER_DIR/.env.controller" "$pick_dir/"
cp -- "$pick_root/ctl-pick.py" "$pick_dir/ctl-pick.py"
# The static default points at anthropic:subscription so a fallback is distinguishable from a pick.
export CW_PICK_SCRIPT=$pick_dir/claude-window.sh
# A copied .env.controller might lack CTL_PICK (older staged trees), so the fixture pins it on
# explicitly rather than relying on the copy; the production file carries it (CTL_PICK=on).
run_pick() {
  : > "$CW_ARGV"; : > "$CW_SETOPT"; rm -f "$ROOT"/claude*.argv "$ROOT"/claudod.account
  env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" AGCTL_SRC="$CONTROLLER_DIR/../../agctl/src" \
    CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=5 \
    CTL_PICK=on \
    CTL_SOURCE_FILES="$ROOT/home/.env.ai" CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
    CW_CLAUDE_ARGV="$CW_CLAUDE_ARGV" CW_CLAUDOD_ARGV="$CW_CLAUDOD_ARGV" \
    CW_CLAUDOD_ACCOUNT="$CW_CLAUDOD_ACCOUNT" CW_SESSION_RC=0 CW_DEAD=0 CW_READY=1 \
    AGCTL_LIMITS_JSON="$OD_WIN" \
    bash "$CW_PICK_SCRIPT" --cwd "$ROOT/cwd" --new-window \
      --state-dir "$ROOT/state" --repo-root "$ROOT/repo" "$@"
}
out=$(run_pick --name picked 2>"$ROOT/err20"); rc=$?
[[ $rc -eq 0 ]] || fail "picker launch exited $rc: $(cat "$ROOT/err20")"
cmd=$(pane_command)
[[ $cmd == *claude-od* ]] || fail "the picker's opendesign:github2 did not select claude-od: $cmd"
[[ $cmd == *"CLAUDE_OD_ACCOUNT=github2"* ]] || fail "the picker's account did not reach the pane: $cmd"
grep -q '^receipt: pick role=controller route=od-eco-github2 account=opendesign:github2 ' "$ROOT/err20" \
  || fail "the picker receipt line is missing from the launcher output: $(cat "$ROOT/err20")"
# An explicit --account WINS over the picker and is explained as an override.
out=$(run_pick --account opendesign:volker --name explicit 2>"$ROOT/err21"); rc=$?
[[ $rc -eq 0 ]] || fail "explicit-account launch exited $rc: $(cat "$ROOT/err21")"
cmd=$(pane_command)
[[ $cmd == *"CLAUDE_OD_ACCOUNT=volker"* ]] || fail "the explicit --account did not win over the picker: $cmd"
grep -q '^receipt: pick .*source=override reason=.*explicit --account opendesign:volker' "$ROOT/err21" \
  || fail "the explicit --account override was not explained: $(cat "$ROOT/err21")"
# Picker unavailable: CTL_PICK=off keeps the static default (plain claude for the subscription).
: > "$CW_ARGV"
env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" AGCTL_SRC="$CONTROLLER_DIR/../../agctl/src" \
  CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=5 CTL_PICK=off \
  CTL_SOURCE_FILES="$ROOT/home/.env.ai" CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
  CW_CLAUDE_ARGV="$CW_CLAUDE_ARGV" CW_CLAUDOD_ARGV="$CW_CLAUDOD_ARGV" \
  CW_CLAUDOD_ACCOUNT="$CW_CLAUDOD_ACCOUNT" \
  bash "$CW_SCRIPT" --cwd "$ROOT/cwd" --new-window \
    --state-dir "$ROOT/state" --repo-root "$ROOT/repo" --name noPick >/dev/null 2>"$ROOT/err23" \
  || fail "CTL_PICK=off launch failed: $(cat "$ROOT/err23")"
cmd=$(pane_command)
[[ $cmd == *"'claude'"* ]] || fail "CTL_PICK=off did not keep the static subscription default: $cmd"

# CTL-239: when the harness exits the pane RETURNS TO A LIVE SHELL through a pane-scoped
#     one-shot pane-died hook registered before the harness is spawned, and the durable
#     @vbpub_harness_exited=1 marker is what waiters read (pane_dead=1 is transient).
CW_TOPIC="" CW_DEAD=0 CW_READY=1 CW_NOT_LOGGED_IN=0 CW_BUSY=0 CW_BOX_TEXT=0 CW_DELAY_TICKS=0 CW_TIMEOUT=2 \
  out=$(run --name hookreg 2>"$ROOT/err20"); rc=$?
[[ $rc -eq 0 ]] || fail "hook-registration launch exited $rc: $(cat "$ROOT/err20")"
mapfile -d '' -t opt < "$CW_SETOPT"
hook_at=''
for ((i = 0; i < ${#opt[@]}; i++)); do
  if [[ ${opt[i]} == set-hook ]]; then hook_at=$i; break; fi
done
[[ -n $hook_at ]] || fail 'claude-window did not register a set-hook (CTL-239 pane-died exit hook)'
hook_argv="${opt[*]:$hook_at:7}"
[[ $hook_argv == *'pane-died'* ]] || fail "the registered hook is not pane-died: $hook_argv"
for want in '-p' '%7' '@vbpub_harness_exited 1' 'remain-on-exit off' 'respawn-pane' 'bash -l'; do
  [[ $hook_argv == *"$want"* ]] || fail "set-hook argv lacks '$want': $hook_argv"
done
# The hook is registered AFTER remain-on-exit is set on the pane; both are recorded in order
# in CW_SETOPT (the window option precedes the pane-scoped hook).
roe_at=''
for ((i = 0; i < ${#opt[@]}; i++)); do
  [[ ${opt[i]} == remain-on-exit ]] && { roe_at=$i; break; }
done
[[ -n $roe_at && $roe_at -lt $hook_at ]] \
  || fail "remain-on-exit (at ${roe_at:-none}) must be recorded before set-hook (at ${hook_at:-none})"
# A pane whose harness exited (marker=1) while pane_dead is already back to 0 (respawned shell)
# must still be reported as a DEATH (exit 3), not waited out as a slow start.
CW_TOPIC="" CW_DEAD=0 CW_MARKER=1 CW_READY=1 CW_NOT_LOGGED_IN=0 CW_BUSY=0 CW_BOX_TEXT=0 CW_DELAY_TICKS=0 CW_TIMEOUT=2 \
  out=$(run --name returned 2>"$ROOT/err21"); rc=$?
[[ $rc -eq 3 ]] || fail "a pane with @vbpub_harness_exited=1 was not exit 3 (got $rc): $(cat "$ROOT/err21")"
grep -Fq 'exited before showing its prompt box' "$ROOT/err21" || fail 'a returned shell (marker=1) was not reported as a harness exit'

echo "PASS claude-window: detached window + remain-on-exit, resume vs new, account route, role forwarded, name-derived role, death reported, busy/placeholder/no-box/logged-out timeout reasons, delayed box ready, NBSP and ASCII-space prompt rows, picker account/override/fallback, CTL-239 pane-died exit hook registered after remain-on-exit and marker=1 reported as a death"
