#!/usr/bin/env bash
set -uo pipefail
# CTL-236: codex-window.sh is the codex CONTROLLER launcher (harness decoupled from
# role) and `ctl -H codex start` dispatches to it. Judged with a FAKE tmux + fake codex
# (no server, no codex, no network, no live account).
#
# What is judged:
#   * `ctl -H codex start --new-window --topic t` reaches codex-window.sh, starts the
#     controller pane command with CTX_TOPIC/CTL_SESSION_ID/CTL_SESSION_DIR/CTX_STATE_DIR/
#     RESUME_READ_STATE + CODEX_HOME from account-home.py + model from config, and NO
#     brief paste and NO implementer argv;
#   * topic prep (STATE/PRIME/session dir) + registration commit AFTER the composer is
#     observed; the seeded prose (`--prose-from`) is pasted UNSENT after commit, never Enter;
#   * `ctl -H codex job` / `ctl -H codex review` still dispatch codex-impl.sh / codex-review.sh;
#   * explicit `--account` and `--model` are honoured; the pane env never carries account
#     keys (only CODEX_HOME);
#   * `ctl -H codex resume` refuses honestly naming `--prose-from`;
#   * a live non-shell pane refuses BEFORE prep; a dead/shell pane is replaced; the
#     detached waiter path commits on the CURRENT-pane path;
#   * codex-window never invokes `codex exec` (implementer path) (asserted through argv).
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
CW_SCRIPT=${CW_SCRIPT:-$CONTROLLER_DIR/codex-window.sh}
CTL_SCRIPT=${CTL_SCRIPT:-$CONTROLLER_DIR/ctl}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/codex-window-test.XXXXXX")
cleanup() { rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

BIN=$ROOT/bin
mkdir -p "$BIN" "$ROOT/home" "$ROOT/cwd" "$ROOT/state" "$ROOT/repo/scripts/controller" "$ROOT/repo/agctl/src/agctl/templates" "$ROOT/repo/agctl/src/agctl/controller"
# Staged copy of the kit pieces codex-window.sh resolves beside SELF_DIR: the scripts are
# copied by path (production is unchanged).
cp -- "$CW_SCRIPT" "$ROOT/repo/scripts/controller/codex-window.sh"
cp -- "$CTL_SCRIPT" "$ROOT/repo/scripts/controller/ctl"
cp -- "$CONTROLLER_DIR/ctl-start.py" "$CONTROLLER_DIR/ctl-compact.py" "$CONTROLLER_DIR/ctl-prime.py" \
  "$CONTROLLER_DIR/ctl-resume-prose.py" "$CONTROLLER_DIR/account-home.py" \
  "$CONTROLLER_DIR/lib.sh" "$CONTROLLER_DIR/.env.controller" "$ROOT/repo/scripts/controller/"
cp -- "$CONTROLLER_DIR/model-defaults.json" "$ROOT/repo/scripts/controller/" 2>/dev/null || true
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-state.md" \
  "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-prime.md" "$ROOT/repo/agctl/src/agctl/templates/"
: > "$ROOT/repo/agctl/src/agctl/__init__.py"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/__init__.py" "$ROOT/repo/agctl/src/agctl/__init__.py"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/controller/__init__.py" \
  "$CONTROLLER_DIR/../../agctl/src/agctl/controller/persistence.py" \
  "$CONTROLLER_DIR/../../agctl/src/agctl/controller/transcripts.py" "$ROOT/repo/agctl/src/agctl/controller/"
# ctl-resume-prose.py's transcripts module imports agctl.config/agctl.accounts (stdlib only).
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/config.py" "$CONTROLLER_DIR/../../agctl/src/agctl/accounts.py" \
  "$CONTROLLER_DIR/../../agctl/src/agctl/accounts.defaults.toml" "$ROOT/repo/agctl/src/agctl/"
# A fixture account registry: the real home is never touched.
cat > "$ROOT/repo/scripts/controller/model-defaults.json" <<JSON
{"accounts": {"codex:github2": {"home": "$ROOT/home/.codex-github2", "provider": "openai-codex"}}}
JSON
mkdir -p "$ROOT/home/.codex-github2"
# The toml configuration source reads agctl.controller_config from the agctl source beside
# the kit: point the partial fixture tree at the checkout source root.
# The directory already exists (templates etc.), so copy the checkout source INTO it.
cp -a "$CONTROLLER_DIR/../../agctl/src/." "$ROOT/repo/agctl/src/"
chmod +x "$ROOT/repo/scripts/controller/codex-window.sh" "$ROOT/repo/scripts/controller/ctl"

# Fake tmux: records argv; display-message answers; capture-pane renders the measured Codex
# composer (`›` row) unless CW_NOT_READY=1.
cat > "$BIN/tmux" <<'TMUX'
#!/usr/bin/env bash
set -uo pipefail
printf '%s\0' "$@" >> "${CW_ARGV:-/dev/null}"
case ${1-} in
  display-message)
    fmt=${!#}
    case $fmt in
      '#{session_name}') printf 'vscode-1\n'; exit 0 ;;
      '#{pane_dead}') if [[ -e ${CW_ARGV:-/dev/null}.respawned ]]; then printf '0\n'; else printf '%s\n' "${CW_DEAD:-0}"; fi; exit 0 ;;
      '#{@vbpub_harness_exited}') printf '%s\n' "${CW_MARKER:-}" ; exit 0 ;;
      $'#{pane_id}\t#{pane_dead}\t#{pane_current_command}') printf '%%7\t%s\t%s\n' "${CW_DEAD:-0}" "${CW_PANE_CMD:-bash}"; exit 0 ;;
      *) printf '%%7\n'; exit 0 ;;
    esac ;;
  new-window) printf '%s\n' "${CW_PANE:-%7}"; exit 0 ;;
  set-option) printf '%s\0' "$@" >> "${CW_SETOPT:-/dev/null}"; exit 0 ;;
  set-hook) printf '%s\0' "$@" >> "${CW_SETOPT:-/dev/null}"; exit 0 ;;
  respawn-pane) : > "${CW_ARGV:-/dev/null}.respawned"; exit 0 ;;
  load-buffer|paste-buffer|send-keys|kill-pane) exit 0 ;;
  capture-pane)
    if [[ ${CW_NOT_READY:-0} == 1 ]]; then printf 'starting codex...\n'; exit 0; fi
    if [[ ${CW_SIGN_IN:-0} == 1 ]]; then printf 'Sign in to Codex\nSelect login method\n'; exit 0; fi
    if [[ ${CW_BUSY:-0} == 1 ]]; then printf '  >_ OpenAI Codex (v0.169.1)\n     /repo\n\n› Reply with the single word: OK\n\n  Waiting for startup  · esc cancel\n'; exit 0; fi
    printf '  >_ OpenAI Codex (v0.169.1)\n     /repo\n\n› Ask Codex to do anything\n\n  ? for shortcuts\n'
    exit 0 ;;
  *) exit 2 ;;
esac
TMUX
chmod 0700 "$BIN/tmux"

# Fake codex: records its argv and CODEX_HOME, then exits (the fake tmux never runs the pane
# command, so this binary is only reached by the --ignore-tmux path).
cat > "$BIN/codex" <<'CODEX'
#!/usr/bin/env bash
printf '%s\0' "$@" > "${CW_CODEX_ARGV:-/dev/null}"
printf '%s\n' "${CODEX_HOME:-unset}" > "${CW_CODEX_HOME_FILE:-/dev/null}"
exit 0
CODEX
chmod 0700 "$BIN/codex"

export PATH="$BIN:/usr/bin:/bin" HOME="$ROOT/home" CW_ARGV="$ROOT/tmux.argv" CW_SETOPT="$ROOT/tmux.setopt"
export CW_CODEX_ARGV="$ROOT/codex.argv" CW_CODEX_HOME_FILE="$ROOT/codex.home"
committed_state="$ROOT/state"
run() { # env assignments (VAR=VAL) then -- then codex-window args
  local -a envs=()
  while (($#)) && [[ $1 == *=* ]]; do envs+=("$1"); shift; done
  [[ ${1-} == -- ]] && shift
  env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" \
    CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
    CW_CODEX_ARGV="$CW_CODEX_ARGV" CW_CODEX_HOME_FILE="$CW_CODEX_HOME_FILE" \
    CTL_ACCOUNT_WINDOW_OPENAI=github2 CTL_MODEL_WINDOW_OPENAI=gpt-6-sol \
    CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_CODEX_WINDOW_READY_SECONDS="${CW_TIMEOUT:-5}" \
    CTL_SOURCE_FILES="$ROOT/home/.env.ai" \
    CW_NOT_READY="${CW_NOT_READY:-0}" CW_SIGN_IN="${CW_SIGN_IN:-0}" CW_BUSY="${CW_BUSY:-0}" CW_MARKER="${CW_MARKER:-}" \
    "${envs[@]}" bash "$ROOT/repo/scripts/controller/codex-window.sh" --cwd "$ROOT/cwd" --state-dir "$committed_state" --repo-root "$ROOT/repo" "$@" >/dev/null 2>"$ROOT/err"
}
pane_command() {
  local -a l=(); local e
  mapfile -d '' -t l < "$CW_ARGV"
  for e in "${l[@]}"; do
    [[ $e == 'env '* && $e == *'CODEX_HOME='* ]] && { printf '%s' "$e"; return 0; }
  done
  printf ''
}

# 1. New detached window, topic-bound controller session: no brief paste, controller env,
#    CODEX_HOME from account-home.py, model from config, and the window is remain-on-exit.
: > "$CW_ARGV"; : > "$CW_SETOPT"
run --new-window --topic t; rc=$?
[[ $rc -eq 0 ]] || fail "new-window launch exited $rc: $(cat "$ROOT/err")"
contains() { local w=$1; shift; local a; for a in "$@"; do [[ $a == "$w" ]] && return 0; done; return 1; }
mapfile -d '' -t ta < "$CW_ARGV"
contains new-window "${ta[@]}" || fail 'codex-window did not create a tmux window'
contains '-d' "${ta[@]}" || fail 'codex-window did not create a DETACHED window'
cmd=$(pane_command)
[[ -n $cmd ]] || fail 'no CODEX_HOME pane command recorded'
[[ $cmd == *"CODEX_HOME=$ROOT/home/.codex-github2"* ]] || fail "CODEX_HOME was not resolved from account-home.py: $cmd"
[[ $cmd == *"'codex'"* ]] || fail "the codex binary is not the pane command: $cmd"
[[ $cmd == *"'gpt-6-sol'"* ]] || fail "model came from config (CTL_MODEL_WINDOW_OPENAI): $cmd"
[[ $cmd == *"CTX_TOPIC=t"* ]] || fail "topic did not reach the pane env: $cmd"
[[ $cmd == *"CTL_SESSION_DIR="* ]] || fail "CTL_SESSION_DIR not in pane env: $cmd"
[[ $cmd == *"CTL_SESSION_ID="* ]] || fail "CTL_SESSION_ID not in pane env: $cmd"
[[ $cmd == *"CTX_STATE_DIR="* ]] || fail "CTX_STATE_DIR not in pane env: $cmd"
[[ $cmd == *"RESUME_READ_STATE="* ]] || fail "RESUME_READ_STATE not in pane env: $cmd"
[[ $cmd == *"CTL_REGISTER_DEFERRED=1"* ]] || fail "deferred registration flag not exported: $cmd"
[[ $cmd == *"codex exec"* ]] && fail "codex-window used the implementer codex exec path: $cmd"
mapfile -d '' -t so < "$CW_SETOPT"
contains remain-on-exit "${so[@]}" || fail 'remain-on-exit was not set (AGC-22)'
# NO brief paste: the controller start does not paste any brief file or send Enter.
tr '\0' '\n' < "$CW_ARGV" > "$ROOT/argv.lines"
grep -qx 'paste-buffer' "$ROOT/argv.lines" && fail 'codex-window pasted a brief (controller start must never paste)'
grep -qx 'send-keys' "$ROOT/argv.lines" && fail 'codex-window sent keys during a plain topic start'
# topic prep + commit: STATE, PRIME, session dir, index row, topic marker.
[[ -f $ROOT/state/t/STATE.md ]] || fail 'codex-window did not prepare the topic STATE'
[[ -f $ROOT/state/t/PRIME.md ]] || fail 'codex-window did not render the topic PRIME'
row=$(grep $'^t\t' "$ROOT/state/sessions/index.tsv") || fail 'codex-window did not commit the session registration'
sid=${row#*$'\t'}
[[ -f $ROOT/state/sessions/$sid/topic ]] || fail 'session topic marker missing'
[[ $(cat "$ROOT/state/sessions/$sid/topic") == t ]] || fail 'session topic marker wrong'
grep -q '^receipt: process-started ' "$ROOT/err" || fail 'no process-started receipt'
grep -q '^receipt: session-ready ' "$ROOT/err" || fail 'no session-ready receipt'
grep -q '^receipt: registration-committed ' "$ROOT/err" || fail 'no registration-committed receipt'
rline=$(grep -n '^receipt: session-ready' "$ROOT/err" | cut -d: -f1)
cline=$(grep -n '^receipt: registration-committed' "$ROOT/err" | cut -d: -f1)
(( rline < cline )) || fail 'codex receipts out of order (want session-ready < registration-committed)'

# 2. Explicit --account and --model are honoured; the pane env carries no account API keys.
: > "$CW_ARGV"; : > "$CW_SETOPT"
printf 'OPENDESIGN_API_KEY_GITHUB2=secret-key\n' > "$ROOT/home/.env.ai"
run --new-window --topic t2 --account codex:github2 --model gpt-6-luna; rc=$?
[[ $rc -eq 0 ]] || fail "explicit account/model launch exited $rc: $(cat "$ROOT/err")"
cmd=$(pane_command)
[[ $cmd == *"'gpt-6-luna'"* ]] || fail "--model was not honoured: $cmd"
if grep -aFq 'secret-key' "$CW_ARGV"; then fail 'an account key appeared in tmux argv'; fi
grep -q 'codex:github2' "$ROOT/err" || fail 'explicit account label not reported on stderr'

# 3. --prose-from: save seed-prose.md and paste UNSENT AFTER commit (no Enter), never send-keys.
mkdir -p "$ROOT/home/.claude/projects/x"
printf '{"type":"user","message":{"role":"user","content":"old"}}\n' > "$ROOT/home/.claude/projects/x/33333333-3333-3333-3333-333333333333.jsonl"
cat > "$BIN/fake-extract" <<'EXTRACT'
#!/usr/bin/env bash
[[ ${1-} == extract ]] || exit 2
printf 'old prose line\n'
EXTRACT
chmod 0700 "$BIN/fake-extract"
: > "$CW_ARGV"; : > "$CW_SETOPT"
env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" \
  CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" CW_CODEX_ARGV="$CW_CODEX_ARGV" CW_CODEX_HOME_FILE="$CW_CODEX_HOME_FILE" \
  CTL_ACCOUNT_WINDOW_OPENAI=github2 CTL_MODEL_WINDOW_OPENAI=gpt-6-sol \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_CODEX_WINDOW_READY_SECONDS=5 \
  CTL_SOURCE_FILES="$ROOT/home/.env.ai" CTL_EXTRACT_BIN="$BIN/fake-extract" \
  bash "$ROOT/repo/scripts/controller/codex-window.sh" --new-window --topic p3 \
    --prose-from 33333333-3333-3333-3333-333333333333 --cwd "$ROOT/cwd" --state-dir "$ROOT/state" --repo-root "$ROOT/repo" \
  >"$ROOT/out3" 2>"$ROOT/err3" || fail "prose launch failed: $(cat "$ROOT/err3")"
SEED=$(ls "$ROOT"/state/sessions/*/seed-prose.md 2>/dev/null | head -1)
[[ -s $SEED ]] || fail 'seed-prose.md was not saved'
grep -qF 'old prose line' "$SEED" || fail 'seed artifact missing extracted prose'
grep -q '^receipt: registration-committed ' "$ROOT/err3" || fail 'prose launch did not commit registration'
grep -q '^receipt: seed-pasted-unsent ' "$ROOT/err3" || fail 'prose launch did not paste the seed'
rline=$(grep -n '^receipt: registration-committed' "$ROOT/err3" | cut -d: -f1)
pline=$(grep -n '^receipt: seed-pasted-unsent' "$ROOT/err3" | cut -d: -f1)
(( rline < pline )) || fail 'seed paste happened before commit'
tr '\0' '\n' < "$CW_ARGV" > "$ROOT/argv3.lines"
grep -qx 'paste-buffer' "$ROOT/argv3.lines" || fail 'seed was not pasted into the pane'
grep -q '^send-keys' "$ROOT/argv3.lines" && fail 'seed paste sent keys/Enter (must be UNSENT)'

# 4. A busy/unready composer is exit 3 and nothing is registered (pane left readable).
: > "$CW_ARGV"
CW_NOT_READY=1 run --new-window --topic t4; rc=$?
[[ $rc -eq 3 ]] || fail "unready launch exited $rc (want 3): $(cat "$ROOT/err")"
grep -q 'did not show its composer' "$ROOT/err" || fail 'unready launch did not name the missing composer'
# The topic was PREPARED before readiness, but registration is deferred until the composer is
# observed: no index row may exist for t4.
grep -q $'^t4	' "$ROOT/state/sessions/index.tsv" && fail 'unready launch committed a registration before readiness'

# 4b. A BUSY frame (composer row drawn plus a running/starting marker) is NOT an idle
#     composer: exit 3 naming BUSY/STARTING, nothing registered. This is the mutant witness
#     for codex-window-busy-frame-ready (a probe that only looks for `›` would pass it).
: > "$CW_ARGV"
CW_BUSY=1 run --new-window --topic t4b; rc=$?
[[ $rc -eq 3 ]] || fail "busy-frame launch exited $rc (want 3): $(cat "$ROOT/err")"
grep -q 'still BUSY/STARTING' "$ROOT/err" || fail "busy-frame timeout did not name BUSY/STARTING: $(cat "$ROOT/err")"
grep -q $'^t4b\t' "$ROOT/state/sessions/index.tsv" && fail 'busy-frame launch committed a registration'

# 5. A live non-shell pane is refused BEFORE prep; a dead pane is replaced.
: > "$CW_ARGV"; rm -f "$CW_ARGV.respawned"
rc=0
env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
  CW_PANE_CMD=node CTL_ACCOUNT_WINDOW_OPENAI=github2 CTL_MODEL_WINDOW_OPENAI=gpt-6-sol \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_CODEX_WINDOW_READY_SECONDS=3 CTL_SOURCE_FILES="$ROOT/home/.env.ai" \
  bash "$ROOT/repo/scripts/controller/codex-window.sh" --topic live5 --pane '%7' --cwd "$ROOT/cwd" --state-dir "$ROOT/state" --repo-root "$ROOT/repo" \
  >/dev/null 2>"$ROOT/err5" || rc=$?
[[ $rc -eq 2 ]] || fail "live pane refusal exited $rc (want 2): $(cat "$ROOT/err5")"
grep -q 'refusing to replace a live pane' "$ROOT/err5" || fail 'live-pane refusal wording missing'
[[ ! -e $ROOT/state/live5 ]] || fail 'live-pane refusal created the new topic dir'
: > "$CW_ARGV"
env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
  CW_DEAD=1 CTL_ACCOUNT_WINDOW_OPENAI=github2 CTL_MODEL_WINDOW_OPENAI=gpt-6-sol \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_CODEX_WINDOW_READY_SECONDS=3 CTL_SOURCE_FILES="$ROOT/home/.env.ai" \
  bash "$ROOT/repo/scripts/controller/codex-window.sh" --topic dead5 --pane '%7' --cwd "$ROOT/cwd" --state-dir "$ROOT/state" --repo-root "$ROOT/repo" \
  >/dev/null 2>"$ROOT/err5b" || fail "dead-pane launch failed: $(cat "$ROOT/err5b")"
grep -q '^receipt: registration-committed ' "$ROOT/err5b" || fail 'dead-pane launch did not commit'
# CTL-239: the --pane replace arm registers the pane-died exit hook on the replaced pane.
mapfile -d '' -t so5b < "$CW_SETOPT"
dead_hook=0
for ((i = 0; i < ${#so5b[@]}; i++)); do
  if [[ ${so5b[i]} == set-hook ]]; then dead_hook=1; break; fi
done
[[ $dead_hook -eq 1 ]] || fail 'codex-window --pane arm did not register the CTL-239 set-hook'
[[ "${so5b[*]}" == *'@vbpub_harness_exited 1'* ]] || fail 'codex-window --pane arm hook lacks the exit marker'

# 6. --ignore-tmux: warns, runs codex directly, AND refuses --prose-from.
: > "$CW_CODEX_ARGV"; : > "$CW_CODEX_HOME_FILE"; : > "$CW_ARGV"
rc=0
env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" CW_ARGV="$CW_ARGV" CW_CODEX_ARGV="$CW_CODEX_ARGV" \
  CW_CODEX_HOME_FILE="$CW_CODEX_HOME_FILE" CTL_ACCOUNT_WINDOW_OPENAI=github2 CTL_MODEL_WINDOW_OPENAI=gpt-6-sol \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_CODEX_WINDOW_READY_SECONDS=2 CTL_SOURCE_FILES="$ROOT/home/.env.ai" \
  bash "$ROOT/repo/scripts/controller/codex-window.sh" --topic ig6 --ignore-tmux --cwd "$ROOT/cwd" --state-dir "$ROOT/state" --repo-root "$ROOT/repo" \
  >/dev/null 2>"$ROOT/err6" || rc=$?
[[ $rc -eq 0 ]] || fail "ignore-tmux launch exited $rc: $(cat "$ROOT/err6")"
grep -q 'WARN: --ignore-tmux' "$ROOT/err6" || fail 'ignore-tmux did not print WARN'
[[ $(cat "$CW_CODEX_HOME_FILE") == "$ROOT/home/.codex-github2" ]] || fail 'ignore-tmux did not run codex with CODEX_HOME'
rc=0
env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" CW_ARGV="$CW_ARGV" CW_CODEX_ARGV="$CW_CODEX_ARGV" \
  CW_CODEX_HOME_FILE="$CW_CODEX_HOME_FILE" CTL_ACCOUNT_WINDOW_OPENAI=github2 CTL_MODEL_WINDOW_OPENAI=gpt-6-sol \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_CODEX_WINDOW_READY_SECONDS=2 CTL_SOURCE_FILES="$ROOT/home/.env.ai" \
  bash "$ROOT/repo/scripts/controller/codex-window.sh" --topic ip6 --ignore-tmux --prose-from abc \
  --cwd "$ROOT/cwd" --state-dir "$ROOT/state" --repo-root "$ROOT/repo" >/dev/null 2>"$ROOT/err6b" || rc=$?
[[ $rc -eq 2 ]] || fail "--prose-from with --ignore-tmux exited $rc (want 2)"
grep -q 'REFUSED' "$ROOT/err6b" || fail 'prose+ignore-tmux refusal wording missing'

# 7. ctl dispatch: `-H codex start` is the controller launcher; job/review stay the implementer paths.
out=$(env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
  CTL_ACCOUNT_WINDOW_OPENAI=github2 CTL_MODEL_WINDOW_OPENAI=gpt-6-sol \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_CODEX_WINDOW_READY_SECONDS=3 CTL_SOURCE_FILES="$ROOT/home/.env.ai" \
  bash "$ROOT/repo/scripts/controller/ctl" -H codex start --new-window --topic ctopic --cwd "$ROOT/cwd" --state-dir "$ROOT/state" --repo-root "$ROOT/repo" 2>"$ROOT/err7") || fail "ctl -H codex start failed: $(cat "$ROOT/err7")"
cmd=$(pane_command)
[[ -n $cmd && $cmd == *"CTX_TOPIC=ctopic"* ]] || fail "ctl -H codex start did not reach the controller codex launcher: $cmd"
grep -q '^receipt: registration-committed ' "$ROOT/err7" || fail 'ctl -H codex start did not commit'
# A positional topic is the topic (CTL-237 contract carried to codex).
: > "$CW_ARGV"; : > "$CW_SETOPT"
env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" \
  CTL_ACCOUNT_WINDOW_OPENAI=github2 CTL_MODEL_WINDOW_OPENAI=gpt-6-sol \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_CODEX_WINDOW_READY_SECONDS=3 CTL_SOURCE_FILES="$ROOT/home/.env.ai" \
  bash "$ROOT/repo/scripts/controller/ctl" -H codex start --new-window pos7 --cwd "$ROOT/cwd" --state-dir "$ROOT/state" --repo-root "$ROOT/repo" >/dev/null 2>"$ROOT/err7b" || fail "ctl -H codex start positional failed: $(cat "$ROOT/err7b")"
grep -q $'^pos7\t' "$ROOT/state/sessions/index.tsv" || fail 'positional topic was not registered'
cmd=$(pane_command)
[[ $cmd == *"CTX_TOPIC=pos7"* ]] || fail 'positional topic did not reach the pane env'
# job/review untouched: a throwaway kit copy with stubs shows the dispatch names codex-impl.sh
# and codex-review.sh (no real codex execution).
stub=$ROOT/stub; mkdir -p "$stub"
cp -- "$CTL_SCRIPT" "$stub/ctl"
for backend in codex-impl.sh codex-review.sh; do
  printf '#!/usr/bin/env bash\nprintf "STUB %s\\n" "$0"\n' "$backend" > "$stub/$backend"
  chmod +x "$stub/$backend"
done
printf '#!/usr/bin/env bash\nexit 99\n' > "$stub/codex-window.sh"; chmod +x "$stub/codex-window.sh"
j=$(bash "$stub/ctl" -H codex job /w /p /r 2>&1) || fail 'stub ctl -H codex job failed'
[[ $j == *'STUB'*codex-impl.sh* ]] || fail "ctl -H codex job no longer dispatches codex-impl.sh: $j"
r=$(bash "$stub/ctl" -H codex review /w /p /r 2>&1) || fail 'stub ctl -H codex review failed'
[[ $r == *'STUB'*codex-review.sh* ]] || fail "ctl -H codex review no longer dispatches codex-review.sh: $r"

# 8. `ctl -H codex resume` refuses with a clear message naming --prose-from, nothing started.
rc=0
out=$(bash "$CTL_SCRIPT" -H codex resume --topic ctopic 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "ctl -H codex resume exited $rc (want 2): $out"
grep -q 'resume is not implemented for codex' <<<"$out" || fail "codex resume refusal text wrong: $out"
grep -q -- '--prose-from' <<<"$out" || fail 'codex resume refusal does not name the successor path: $out'

# 9. CTL-239: the new-window arm registers a pane-scoped one-shot pane-died hook AFTER
#    remain-on-exit; the hook payload carries the marker, remain-on-exit off, respawn-pane and
#    the configured exit shell.
: > "$CW_ARGV"; : > "$CW_SETOPT"
run --new-window --topic hook9; rc=$?
[[ $rc -eq 0 ]] || fail "CTL-239 hook launch exited $rc: $(cat "$ROOT/err")"
mapfile -d '' -t opt < "$CW_SETOPT"
hook_at=''
for ((i = 0; i < ${#opt[@]}; i++)); do
  if [[ ${opt[i]} == set-hook ]]; then hook_at=$i; break; fi
done
[[ -n $hook_at ]] || fail 'codex-window did not register a set-hook (CTL-239 pane-died exit hook)'
hook_argv="${opt[*]:$hook_at:7}"
[[ $hook_argv == *'pane-died'* ]] || fail "the registered hook is not pane-died: $hook_argv"
for want in '-p' '%7' '@vbpub_harness_exited 1' 'remain-on-exit off' 'respawn-pane' 'bash -l'; do
  [[ $hook_argv == *"$want"* ]] || fail "set-hook argv lacks '$want': $hook_argv"
done
roe_at=''
for ((i = 0; i < ${#opt[@]}; i++)); do
  [[ ${opt[i]} == remain-on-exit ]] && { roe_at=$i; break; }
done
[[ -n $roe_at && $roe_at -lt $hook_at ]] \
  || fail "remain-on-exit (at ${roe_at:-none}) must be recorded before set-hook (at ${hook_at:-none})"
# 10. A pane whose harness exited (marker=1) while pane_dead is already back to 0 (respawned
#     shell) is reported as a DEATH (exit 3), not waited out as a slow start.
: > "$CW_ARGV"; : > "$CW_SETOPT"
CW_DEAD=0 CW_MARKER=1 run --new-window --topic returned10; rc=$?
[[ $rc -eq 3 ]] || fail "a pane with @vbpub_harness_exited=1 was not exit 3 (got $rc): $(cat "$ROOT/err")"
grep -q 'exited before showing its composer' "$ROOT/err" || fail 'a returned shell (marker=1) was not reported as a harness exit'
grep -q $'^returned10\t' "$ROOT/state/sessions/index.tsv" && fail 'marker=1 launch committed a registration'

# 11. CTL-239: the CURRENT-pane arm (TMUX_PANE, no --pane/--new-window) registers the hook
#     before respawn-pane replaces the launching shell.
: > "$CW_ARGV"; : > "$CW_SETOPT"; rm -f "$CW_ARGV.respawned"
env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" TMUX_PANE=%7 \
  CW_ARGV="$CW_ARGV" CW_SETOPT="$CW_SETOPT" CW_CODEX_ARGV="$CW_CODEX_ARGV" CW_CODEX_HOME_FILE="$CW_CODEX_HOME_FILE" \
  CW_PANE_CMD=bash CW_DEAD=0 CW_MARKER='' \
  CTL_ACCOUNT_WINDOW_OPENAI=github2 CTL_MODEL_WINDOW_OPENAI=gpt-6-sol \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_CODEX_WINDOW_READY_SECONDS=2 CTL_SOURCE_FILES="$ROOT/home/.env.ai" \
  bash "$ROOT/repo/scripts/controller/codex-window.sh" --topic cur11 --cwd "$ROOT/cwd" --state-dir "$ROOT/state" --repo-root "$ROOT/repo" \
  >"$ROOT/out11" 2>"$ROOT/err11" || fail "current-pane launch failed: $(cat "$ROOT/err11")"
[[ -e $CW_ARGV.respawned ]] || fail 'current-pane arm did not respawn the pane'
mapfile -d '' -t opt11 < "$CW_SETOPT"
cur_hook=0
for ((i = 0; i < ${#opt11[@]}; i++)); do
  if [[ ${opt11[i]} == set-hook ]]; then cur_hook=1; break; fi
done
[[ $cur_hook -eq 1 ]] || fail 'current-pane arm did not register the CTL-239 set-hook'
[[ "${opt11[*]}" == *'pane-died'* && "${opt11[*]}" == *'@vbpub_harness_exited 1'* ]] \
  || fail 'current-pane arm hook payload lacks the pane-died exit contract'
# Wait for the detached waiter to finish before the script exits (it writes the receipt file).
rtmp=$(grep -o 'receipt-file=[^ ]*' "$ROOT/err11" | head -1 | cut -d= -f2)
for _ in $(seq 40); do [[ -n $rtmp && -s $rtmp ]] && break; sleep 0.1; done
[[ -s $rtmp ]] || fail "current-pane detached waiter did not write its receipt file: $rtmp"
grep -q '^receipt: registration-committed ' "$rtmp" || fail 'current-pane waiter did not commit registration'

echo "PASS codex-window: ctl -H codex start reaches the topic-bound codex controller launcher (env, CODEX_HOME, model, no brief), registration after readiness, prose UNSENT, live pane refused, codex resume refusal, job/review unchanged, CTL-239 pane-died exit hook registered after remain-on-exit on new-window, --pane and current-pane arms and marker=1 reported as a death"
