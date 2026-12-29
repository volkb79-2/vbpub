#!/usr/bin/env bash
# Witnesses for ctl start --topic (fresh/new vs resume same), auto-create, prose paste unsent,
# pane targeting contract and --ignore-tmux.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
# Test-side seams: the mutation harness points these at a staged copy; production is unchanged.
CTL_START_SCRIPT=${CTL_START_SCRIPT:-$CONTROLLER_DIR/ctl-start.py}
CLAUDE_WINDOW_SCRIPT=${CLAUDE_WINDOW_SCRIPT:-$CONTROLLER_DIR/claude-window.sh}
CTL_SCRIPT=${CTL_SCRIPT:-$CONTROLLER_DIR/ctl}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/ctl-start-test.XXXXXX")
cleanup() { rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

BIN=$ROOT/bin; HOME=$ROOT/home; STATE=$ROOT/state; WORK=$ROOT/work
mkdir -p "$BIN" "$HOME" "$STATE" "$WORK" "$ROOT/repo/scripts/controller"
# Explicit destinations: a seam may name a staged copy under any basename.
cp -- "$CTL_START_SCRIPT" "$ROOT/repo/scripts/controller/ctl-start.py"
cp -- "$CLAUDE_WINDOW_SCRIPT" "$ROOT/repo/scripts/controller/claude-window.sh"
cp -- "$CTL_SCRIPT" "$ROOT/repo/scripts/controller/ctl"
PI_CTL_LAUNCH_SCRIPT=${PI_CTL_LAUNCH_SCRIPT:-$CONTROLLER_DIR/pi-ctl-launch.sh}
git init -q "$ROOT/repo" 2>/dev/null || true
cp -- "$PI_CTL_LAUNCH_SCRIPT" "$ROOT/repo/scripts/controller/pi-ctl-launch.sh"
cp -- "$CONTROLLER_DIR/ctl-compact.py" "$CONTROLLER_DIR/ctl-prime.py" \
  "$CONTROLLER_DIR/ctl-resume-prose.py" "$CONTROLLER_DIR/account-home.py" \
  "$CONTROLLER_DIR/lib.sh" "$ROOT/repo/scripts/controller/"
chmod +x "$ROOT/repo/scripts/controller/"*.sh "$ROOT/repo/scripts/controller/"*.py "$ROOT/repo/scripts/controller/ctl"
cp -r -- "$CONTROLLER_DIR/pi-ctl" "$ROOT/repo/scripts/controller/" 2>/dev/null || true
cp -- "$CONTROLLER_DIR/.env.controller" "$CONTROLLER_DIR/model-defaults.json" "$ROOT/repo/scripts/controller/" 2>/dev/null || true
cat > "$ROOT/repo/scripts/controller/model-defaults.json" <<JSON
{"accounts": {"anthropic:subscription": {"provider": "anthropic", "home": "$ROOT/home/.claude"}, "opendesign:volker": {"provider": "opendesign_github2", "home": "$ROOT/home/.claude-od"}}}
JSON
mkdir -p "$ROOT/repo/agctl/src/agctl/templates"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-state.md" "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-prime.md" "$ROOT/repo/agctl/src/agctl/templates/"
: > "$ROOT/repo/agctl/src/agctl/__init__.py"
mkdir -p "$ROOT/repo/agctl/src/agctl/controller"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/__init__.py" "$ROOT/repo/agctl/src/agctl/__init__.py"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/controller/__init__.py" "$CONTROLLER_DIR/../../agctl/src/agctl/controller/persistence.py" "$CONTROLLER_DIR/../../agctl/src/agctl/controller/transcripts.py" "$ROOT/repo/agctl/src/agctl/controller/"
# ctl-resume-prose.py's transcripts module imports agctl.config/agctl.accounts (stdlib only).
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/config.py" "$CONTROLLER_DIR/../../agctl/src/agctl/accounts.py" "$CONTROLLER_DIR/../../agctl/src/agctl/accounts.defaults.toml" "$ROOT/repo/agctl/src/agctl/"

# The toml configuration source reads agctl.controller_config from the agctl source beside
# the kit: point the partial fixture tree at the checkout source root.
# The directory already exists (templates etc.), so copy the checkout source INTO it.
cp -a "$CONTROLLER_DIR/../../agctl/src/." "$ROOT/repo/agctl/src/"
# Fake claude + tmux recording argv; fake extract emits prose with a triple-backtick fence.
cat > "$BIN/tmux" <<'TMUX'
#!/usr/bin/env bash
set -uo pipefail
printf '%s\0' "$@" >> "${START_TMUX_ARGV:-/dev/null}"
case ${1-} in
  display-message)
    fmt=${!#}
    case $fmt in
      '#{session_name}') printf 'fixture\n'; exit 0 ;;
      $'#{pane_id}\t#{pane_dead}\t#{pane_current_command}') printf '%%9\t%s\t%s\n' "${START_PANE_DEAD:-0}" "${START_PANE_CMD:-bash}"; exit 0 ;;
      '#{pane_dead}') printf '%s\n' "${START_PANE_DEAD:-0}"; exit 0 ;;
      '#{pane_id}') printf '%%9\n'; exit 0 ;;
      *) printf '%%9\n'; exit 0 ;;
    esac ;;
  new-window) printf '%%9\n'; exit 0 ;;
  set-option) printf '%s\0' "$@" >> "${START_TMUX_SETOPT:-/dev/null}"; [[ ${START_SETOPT_FAIL:-0} == 1 ]] && exit 1; exit 0 ;;
  set-hook) printf '%s\0' "$@" >> "${START_TMUX_SETOPT:-/dev/null}"; exit 0 ;;
  respawn-pane|load-buffer|paste-buffer|send-keys) exit 0 ;;
  kill-pane) printf '%s\0' "$@" >> "${START_TMUX_ARGV:-/dev/null}"; exit 0 ;;
  capture-pane)
    if [[ ${START_NOT_READY:-0} == 1 ]]; then printf 'login dialog\n'; exit 0; fi
    printf 'out\n──────────────────────────────\n❯ \n──────────────────────────────\n' ; exit 0 ;;
  *) exit 2 ;;
esac
TMUX
cat > "$BIN/claude" <<'CLAUDE'
#!/usr/bin/env bash
if [[ ${1-} == auth && ${2-} == status ]]; then printf '{"loggedIn":true}\n'; exit 0; fi
printf '%s\0' "$@" > "${START_CLAUDE_ARGV:-/dev/null}"
CLAUDE
cat > "$BIN/claude-od" <<'CLAUDEOD'
#!/usr/bin/env bash
printf '%s\0' "$@" > "${START_CLAUDE_ARGV:-/dev/null}"
CLAUDEOD
cat > "$BIN/fake-extract" <<'EXTRACT'
#!/usr/bin/env bash
# /path <transcript> --format <fmt> --prose-only --max-words <n>
if [[ ${1-} != extract ]]; then exit 2; fi
printf 'old prose line one\nold prose line two\n```inner```\n'
EXTRACT
chmod +x "$BIN/tmux" "$BIN/claude" "$BIN/claude-od" "$BIN/fake-extract"

cat > "$ROOT/model-defaults.json" <<'JSON'
{"accounts": {
  "anthropic:subscription": {"provider": "anthropic", "home": "~/.claude"},
  "opendesign:volker": {"provider": "opendesign_github2", "home": "~/.claude-od"}
}}
JSON

export HOME PATH="$BIN:/usr/bin:/bin" START_TMUX_ARGV="$ROOT/tmux.argv" START_TMUX_SETOPT="$ROOT/tmux.setopt"
export START_CLAUDE_ARGV="$ROOT/claude.argv" CTL_EXTRACT_BIN="$BIN/fake-extract"

# 1. prepare auto-creates STATE + PRIME + session dir + topic marker; registration is DEFERRED to
#    commit (a refused start must never replace the active row)
out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" prepare --topic wp-aio --session-id 11111111-1111-1111-1111-111111111111 --state-dir "$STATE" --repo-root "$ROOT/repo" 2>"$ROOT/prep.err") || fail "prepare failed: $(cat "$ROOT/prep.err")"
[[ -f $STATE/wp-aio/STATE.md ]] || fail 'prepare did not auto-create STATE.md'
[[ -f $STATE/wp-aio/PRIME.md ]] || fail 'prepare did not render PRIME.md'
[[ -d $STATE/sessions/11111111-1111-1111-1111-111111111111 ]] || fail 'prepare did not create session dir'
[[ ! -e $STATE/sessions/index.tsv ]] || fail 'prepare wrote sessions/index.tsv before the launch was confirmed'
[[ $(cat "$STATE/sessions/11111111-1111-1111-1111-111111111111/topic") == wp-aio ]] || fail 'prepare did not write topic marker'
[[ ! -e $STATE/sessions/11111111-1111-1111-1111-111111111111/binding.json ]] || fail 'prepare wrote binding.json before the launch was confirmed'
if ! grep -qF 'topic_created' <<<"$out" || ! grep -qF 'session_created' <<<"$out"; then fail 'prepare TSV lacks topic_created/session_created fields'; fi
python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" commit --topic wp-aio --session-id 11111111-1111-1111-1111-111111111111 --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>"$ROOT/commit.err" || fail "commit failed: $(cat "$ROOT/commit.err")"
grep -qxF $'wp-aio\t11111111-1111-1111-1111-111111111111' "$STATE/sessions/index.tsv" || fail 'commit did not register the session row'
# AGC-84: commit writes the versioned per-session binding (schema agctl-session-binding/1).
python3 - "$STATE/sessions/11111111-1111-1111-1111-111111111111/binding.json" "$STATE" <<'PYB' || fail 'commit did not write a valid binding.json'
import json, sys
record = json.load(open(sys.argv[1], encoding="utf-8"))
assert record["schema"] == "agctl-session-binding/1", record
assert record["session_id"] == "11111111-1111-1111-1111-111111111111", record
assert record["topic"] == "wp-aio", record
assert record["role"] == "controller", record
assert record["state_root"] == sys.argv[2], record
assert "harness" in record and "account" in record and "created" in record, record
PYB
# A SECOND commit for the same topic REPLACES the row (ONE row per topic, newest registration wins).
mkdir -p "$STATE/sessions/44444444-4444-4444-4444-444444444444"
python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" commit --topic wp-aio --session-id 44444444-4444-4444-4444-444444444444 --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>"$ROOT/commit2.err" || fail "second commit failed: $(cat "$ROOT/commit2.err")"
[[ $(grep -c $'^wp-aio\t' "$STATE/sessions/index.tsv") == 1 ]] || fail 'second commit left two rows for one topic'
grep -qxF $'wp-aio\t44444444-4444-4444-4444-444444444444' "$STATE/sessions/index.tsv" || fail 'second commit did not replace the topic row'
# commit accepts an optional --operation-id and echoes it in the TSV (Broker I, retry safety);
# an omitted id emits an empty field, never a null literal.
out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" commit --topic wp-aio --session-id 44444444-4444-4444-4444-444444444444 --operation-id op-commit-1 --state-dir "$STATE" --repo-root "$ROOT/repo" 2>"$ROOT/commit3.err") || fail "commit with --operation-id failed: $(cat "$ROOT/commit3.err")"
grep -qxF $'operation_id\top-commit-1' <<<"$out" || fail "commit --operation-id was not echoed in the TSV: $out"
out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" commit --topic wp-aio --session-id 44444444-4444-4444-4444-444444444444 --state-dir "$STATE" --repo-root "$ROOT/repo" 2>"$ROOT/commit4.err") || fail "commit without --operation-id failed: $(cat "$ROOT/commit4.err")"
grep -qxF $'operation_id\t' <<<"$out" || fail "commit without --operation-id did not emit an empty field: $out"
# existing topic files are never overwritten
printf 'CUSTOM-STATE\n' >> "$STATE/wp-aio/STATE.md"
cp "$STATE/wp-aio/STATE.md" "$ROOT/state.before"
cp "$STATE/wp-aio/PRIME.md" "$ROOT/prime.before"
python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" prepare --topic wp-aio --session-id 22222222-2222-2222-2222-222222222222 --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>&1 || fail 'second prepare failed'
cmp -s "$ROOT/state.before" "$STATE/wp-aio/STATE.md" || fail 'prepare overwrote an existing topic STATE'
cmp -s "$ROOT/prime.before" "$STATE/wp-aio/PRIME.md" || fail 'prepare changed an existing topic PRIME'
[[ $(grep -c $'^wp-aio\t' "$STATE/sessions/index.tsv") == 1 ]] || fail 'prepare without commit left a second row for one topic'

# 2. prose artifact wrapper: operator wording, fence longer than inner fence, saved as seed-prose.md
mkdir -p "$HOME/.claude/projects/x"
printf '{"type":"user","message":{"role":"user","content":"old"}}\n' > "$HOME/.claude/projects/x/33333333-3333-3333-3333-333333333333.jsonl"
out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" prepare --topic wp-aio --session-id 33333333-3333-3333-3333-333333333333 --prose-from 33333333-3333-3333-3333-333333333333 --state-dir "$STATE" --repo-root "$ROOT/repo" 2>"$ROOT/prose.err") || fail "prose prepare failed: $(cat "$ROOT/prose.err")"
prose=$STATE/sessions/33333333-3333-3333-3333-333333333333/seed-prose.md
[[ -f $prose ]] || fail 'seed-prose.md was not saved under the new session dir'
grep -qF 'Below you find the last prose/summaries from the last session. We will continue its work in the context of your controller role wp-aio:' "$prose" || fail 'prose block wording missing'
grep -qF '````' "$prose" || fail "fence was not made longer than prose containing a triple backtick: $(cat "$prose")"
grep -qF 'old prose line one' "$prose" || fail 'prose body missing from seed artifact'

# 3. claude-window paste path: paste-buffer but NO send-keys Enter
: > "$START_TMUX_ARGV"; : > "$START_CLAUDE_ARGV"; : > "$START_TMUX_SETOPT"
env -i HOME="$HOME" PATH="$BIN:/usr/bin:/bin" TMUX_PANE='%9' START_PANE_CMD=bash \
  START_TMUX_ARGV="$START_TMUX_ARGV" START_TMUX_SETOPT="$START_TMUX_SETOPT" START_CLAUDE_ARGV="$START_CLAUDE_ARGV" \
  CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=3 \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_SOURCE_FILES="$HOME/.env.ai" \
  CTL_EXTRACT_BIN="$BIN/fake-extract" \
  bash "$ROOT/repo/scripts/controller/claude-window.sh" --topic wp-aio --account anthropic:subscription \
    --pane '%9' --prose-from 33333333-3333-3333-3333-333333333333 \
    --state-dir "$STATE" --repo-root "$ROOT/repo" >"$ROOT/cw.out" 2>"$ROOT/cw.err" || fail "claude start failed: $(cat "$ROOT/cw.err")"
python3 - "$START_TMUX_ARGV" <<'PY' || fail 'paste/argv contract broken'
import sys
argv = [x.decode() for x in open(sys.argv[1], 'rb').read().split(b'\0') if x]
assert 'load-buffer' in argv and 'paste-buffer' in argv, argv
assert 'send-keys' not in argv or not any('Enter' in x or 'C-m' in x for x in argv), argv
PY
grep -q 'pasted UNSENT' "$ROOT/cw.err" || fail 'claude start did not report pasted unsent'
grep -q 'Enter NOT sent' "$ROOT/cw.err" || fail 'claude start did not say Enter not sent'
# fresh start uses --session-id, resume uses --resume and never --session-id
: > "$START_CLAUDE_ARGV"
env -i HOME="$HOME" PATH="$BIN:/usr/bin:/bin" TMUX_PANE='%9' START_PANE_CMD=bash \
  START_TMUX_ARGV="$START_TMUX_ARGV" START_TMUX_SETOPT="$START_TMUX_SETOPT" START_CLAUDE_ARGV="$START_CLAUDE_ARGV" \
  CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=3 \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_SOURCE_FILES="$HOME/.env.ai" \
  bash "$ROOT/repo/scripts/controller/claude-window.sh" --topic wp-aio --account anthropic:subscription \
    --new-window --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>&1 || fail 'fresh claude start failed'
python3 - "$START_TMUX_ARGV" <<'PY' || fail 'fresh start did not use --session-id'
import sys
text = open(sys.argv[1], 'rb').read().decode(errors='replace')
assert '--session-id' in text and '--resume' not in text, text
PY
: > "$START_TMUX_ARGV"
env -i HOME="$HOME" PATH="$BIN:/usr/bin:/bin" TMUX_PANE='%9' START_PANE_CMD=bash \
  START_TMUX_ARGV="$START_TMUX_ARGV" START_TMUX_SETOPT="$START_TMUX_SETOPT" START_CLAUDE_ARGV="$START_CLAUDE_ARGV" \
  CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=3 \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_SOURCE_FILES="$HOME/.env.ai" \
  bash "$ROOT/repo/scripts/controller/claude-window.sh" --resume --topic wp-aio --account anthropic:subscription \
    --new-window --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>&1 || fail 'claude resume failed'
python3 - "$START_TMUX_ARGV" <<'PY' || fail 'resume did not use --resume'
import sys
text = open(sys.argv[1], 'rb').read().decode(errors='replace')
assert '--resume' in text and '--session-id' not in text, text
PY

# 4. pane targeting: live non-shell pane REFUSED; dead pane allowed; --ignore-tmux warns and
#    refuses --prose-from; outside tmux default refuses.
rc=0
env -i HOME="$HOME" PATH="$BIN:/usr/bin:/bin" TMUX_PANE='%9' START_PANE_DEAD=0 START_PANE_CMD=node \
  START_TMUX_ARGV="$START_TMUX_ARGV" START_TMUX_SETOPT="$START_TMUX_SETOPT" START_CLAUDE_ARGV="$START_CLAUDE_ARGV" \
  CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=2 \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_SOURCE_FILES="$HOME/.env.ai" \
  bash "$ROOT/repo/scripts/controller/claude-window.sh" --topic wp-aio --account anthropic:subscription \
    --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>"$ROOT/live.err" || rc=$?
[[ $rc -eq 2 ]] || fail "live node pane was not refused with 2 (rc=$rc)"
grep -q 'refusing to replace a live pane' "$ROOT/live.err" || fail 'live pane refusal wording missing'
rc=0
env -i HOME="$HOME" PATH="$BIN:/usr/bin:/bin" START_TMUX_ARGV="$START_TMUX_ARGV" START_TMUX_SETOPT="$START_TMUX_SETOPT" \
  START_CLAUDE_ARGV="$START_CLAUDE_ARGV" CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription \
  CTL_CLAUDE_WINDOW_READY_SECONDS=2 CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_SOURCE_FILES="$HOME/.env.ai" \
  bash "$ROOT/repo/scripts/controller/claude-window.sh" --topic wp-aio --account anthropic:subscription \
    --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>"$ROOT/notmux.err" || rc=$?
[[ $rc -eq 2 ]] || fail "outside tmux without a pane flag was not refused with 2 (rc=$rc)"
grep -q 'not inside a tmux pane' "$ROOT/notmux.err" || fail 'outside-tmux refusal wording missing'
rc=0
env -i HOME="$HOME" PATH="$BIN:/usr/bin:/bin" START_CLAUDE_ARGV="$START_CLAUDE_ARGV" \
  CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=2 \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_SOURCE_FILES="$HOME/.env.ai" \
  bash "$ROOT/repo/scripts/controller/claude-window.sh" --topic wp-aio --account anthropic:subscription \
    --ignore-tmux --prose-from 33333333-3333-3333-3333-333333333333 \
    --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>"$ROOT/igprose.err" || rc=$?
[[ $rc -eq 2 ]] || fail "--prose-from with --ignore-tmux was not refused with 2 (rc=$rc)"
grep -q 'REFUSED' "$ROOT/igprose.err" || fail 'prose+ignore-tmux refusal wording missing'
: > "$START_CLAUDE_ARGV"
: > "$START_TMUX_ARGV"
env -i HOME="$HOME" PATH="$BIN:/usr/bin:/bin" START_CLAUDE_ARGV="$START_CLAUDE_ARGV" \
  START_TMUX_ARGV="$START_TMUX_ARGV" \
  CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=2 \
  CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_SOURCE_FILES="$HOME/.env.ai" \
  bash "$ROOT/repo/scripts/controller/claude-window.sh" --topic wp-aio --account anthropic:subscription \
    --ignore-tmux --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>"$ROOT/ig.err" || fail "ignore-tmux start failed: $(cat "$ROOT/ig.err")"
grep -q 'WARN: --ignore-tmux' "$ROOT/ig.err" || fail 'ignore-tmux did not print WARN'
grep -q 'prose seeding into the composer' "$ROOT/ig.err" || fail 'ignore-tmux WARN does not list unavailable prose seeding'
grep -q 'remain-on-exit' "$ROOT/ig.err" || fail 'ignore-tmux WARN does not list remain-on-exit/pane survival'
[[ -s $START_CLAUDE_ARGV ]] || fail 'ignore-tmux did not exec the harness'

# 4b. A refused start never changes sessions/index.tsv and never creates a NEW topic's files
#     (prepare runs only after every non-destructive preflight; registration commits only after
#     the launch is confirmed). A successful start DOES register (row present + topic marker).
run_cw() { # env VAR=VAL ... -- claude-window args; prints rc
  local rc=0
  env -i HOME="$HOME" PATH="$BIN:/usr/bin:/bin" TMUX_PANE='%9' START_PANE_CMD=bash \
    START_TMUX_ARGV="$START_TMUX_ARGV" START_TMUX_SETOPT="$START_TMUX_SETOPT" START_CLAUDE_ARGV="$START_CLAUDE_ARGV" \
    CTL_ACCOUNT_WINDOW_CLAUDE=anthropic:subscription CTL_CLAUDE_WINDOW_READY_SECONDS=2 \
    CTL_PANE_SHELL_COMMANDS='bash zsh sh fish' CTL_SOURCE_FILES="$HOME/.env.ai" CTL_EXTRACT_BIN="$BIN/fake-extract" \
    "$@" >/dev/null 2>>"$ROOT/cw-all.err" || rc=$?
  printf '%s' "$rc"
}
snapshot_index() { cp "$STATE/sessions/index.tsv" "$ROOT/index.before"; }
assert_index_same() { cmp -s "$ROOT/index.before" "$STATE/sessions/index.tsv" || fail "$1 changed sessions/index.tsv"; }
: > "$START_TMUX_ARGV"; : > "$START_TMUX_SETOPT"; : > "$START_CLAUDE_ARGV"
snapshot_index
# (a) live non-shell pane: refused BEFORE prep -> no topic dir, index byte-identical
rc=$(run_cw START_PANE_DEAD=0 START_PANE_CMD=node bash "$ROOT/repo/scripts/controller/claude-window.sh" \
  --topic refuse-live --account anthropic:subscription --state-dir "$STATE" --repo-root "$ROOT/repo")
[[ $rc -eq 2 ]] || fail "live pane refusal rc was $rc (want 2)"
[[ ! -e $STATE/refuse-live ]] || fail 'live-pane refusal created the new topic dir'
assert_index_same 'live-pane refusal'
# (b) outside tmux: refused BEFORE prep
rc=$(run_cw TMUX_PANE= bash "$ROOT/repo/scripts/controller/claude-window.sh" \
  --topic refuse-notmux --account anthropic:subscription --state-dir "$STATE" --repo-root "$ROOT/repo")
[[ $rc -eq 2 ]] || fail "outside-tmux refusal rc was $rc (want 2)"
[[ ! -e $STATE/refuse-notmux ]] || fail 'outside-tmux refusal created the new topic dir'
assert_index_same 'outside-tmux refusal'
# (c) missing tmux: refused BEFORE prep
bin_notmux=$ROOT/bin-no-tmux; mkdir -p "$bin_notmux"
cp -- "$BIN/claude" "$BIN/claude-od" "$BIN/fake-extract" "$bin_notmux/"
for tool in bash sed cut tr basename dirname grep python3 awk realpath env cat printf rm mkdir; do
  src=$(command -v "$tool" 2>/dev/null || true)
  [[ -n $src ]] && ln -sf -- "$src" "$bin_notmux/$tool"
done
rc=$(run_cw PATH="$bin_notmux" bash "$ROOT/repo/scripts/controller/claude-window.sh" \
  --topic refuse-tmux --account anthropic:subscription --state-dir "$STATE" --repo-root "$ROOT/repo")
[[ $rc -eq 2 ]] || fail "missing-tmux refusal rc was $rc (want 2): $(tail -3 "$ROOT/cw-all.err")"
[[ ! -e $STATE/refuse-tmux ]] || fail 'missing-tmux refusal created the new topic dir'
assert_index_same 'missing-tmux refusal'
# (d) set-option failure on a replaceable pane: refused BEFORE prep
rc=$(run_cw START_SETOPT_FAIL=1 bash "$ROOT/repo/scripts/controller/claude-window.sh" \
  --topic refuse-setopt --account anthropic:subscription --pane '%9' --state-dir "$STATE" --repo-root "$ROOT/repo")
[[ $rc -eq 2 ]] || fail "set-option failure rc was $rc (want 2)"
[[ ! -e $STATE/refuse-setopt ]] || fail 'set-option failure created the new topic dir'
assert_index_same 'set-option failure'
# (e) --ignore-tmux + --prose-from: refused BEFORE prep
rc=$(run_cw bash "$ROOT/repo/scripts/controller/claude-window.sh" \
  --topic refuse-ig --account anthropic:subscription --ignore-tmux --prose-from 33333333-3333-3333-3333-333333333333 \
  --state-dir "$STATE" --repo-root "$ROOT/repo")
[[ $rc -eq 2 ]] || fail "--ignore-tmux+--prose-from refusal rc was $rc (want 2)"
[[ ! -e $STATE/refuse-ig ]] || fail '--ignore-tmux+--prose-from refusal created the new topic dir'
assert_index_same '--ignore-tmux+--prose-from refusal'
# (f) readiness failure (exit 3, pane left open): prep ran and the window was created, but the
#     registration is NOT committed -> index byte-identical and no row for the topic.
: > "$START_TMUX_ARGV"
rc=$(run_cw START_NOT_READY=1 bash "$ROOT/repo/scripts/controller/claude-window.sh" \
  --topic refuse-ready --account anthropic:subscription --new-window --state-dir "$STATE" --repo-root "$ROOT/repo")
[[ $rc -eq 3 ]] || fail "readiness failure rc was $rc (want 3)"
assert_index_same 'readiness failure'
grep -q $'^refuse-ready\t' "$STATE/sessions/index.tsv" && fail 'readiness failure registered the topic'
# AGC-84: a never-ready launch never reaches commit, so no binding.json is written either.
for ready_dir in "$STATE"/sessions/*; do
  [[ $(cat "$ready_dir/topic" 2>/dev/null) == refuse-ready ]] || continue
  [[ ! -e $ready_dir/binding.json ]] || fail 'a never-ready launch wrote binding.json'
done
grep -q 'kill-pane' <(tr '\0' '\n' < "$START_TMUX_ARGV") && fail 'readiness failure killed the pane (must stay open and readable)'
# (g) a SUCCESSFUL start on a NEW topic creates the topic dir + session marker and registers the
#     row in sessions/index.tsv (after readiness confirmed).
: > "$START_TMUX_ARGV"; : > "$START_CLAUDE_ARGV"
rc=$(run_cw bash "$ROOT/repo/scripts/controller/claude-window.sh" \
  --topic success-new --account anthropic:subscription --new-window --state-dir "$STATE" --repo-root "$ROOT/repo")
[[ $rc -eq 0 ]] || fail "successful new-topic start rc was $rc: $(cat "$ROOT/cw-all.err")"
[[ -f $STATE/success-new/STATE.md && -f $STATE/success-new/PRIME.md ]] || fail 'successful start did not create topic STATE/PRIME'
row=$(grep $'^success-new\t' "$STATE/sessions/index.tsv") || fail 'successful start did not register the topic row'
row_session=${row#*$'\t'}
[[ $(cat "$STATE/sessions/$row_session/topic") == success-new ]] || fail 'successful start did not write the topic marker'

# (h) BLOCKING 1: a DIRECT (--ignore-tmux) launch must NOT publish ownership before the harness starts.
#     The prepared session is kept, the commit command is printed, and the index row is unchanged.
: > "$START_TMUX_ARGV"; : > "$START_CLAUDE_ARGV"
snapshot_index
rc=$(run_cw bash "$ROOT/repo/scripts/controller/claude-window.sh" \
  --topic direct-topic --account anthropic:subscription --ignore-tmux --state-dir "$STATE" --repo-root "$ROOT/repo")
[[ $rc -eq 0 ]] || fail "direct ignore-tmux start rc was $rc"
assert_index_same 'direct ignore-tmux start'
grep -q 'registration NOT committed' "$ROOT/cw-all.err" || fail 'direct ignore-tmux launch did not say registration was withheld'
grep -q 'ctl-start.py commit --topic direct-topic' "$ROOT/cw-all.err" || fail 'direct ignore-tmux launch did not print the commit command'
[[ -d $STATE/sessions ]] || fail 'direct ignore-tmux launch did not keep the prepared session'
grep -q $'^direct-topic\t' "$STATE/sessions/index.tsv" && fail 'direct ignore-tmux launch registered the topic without harness readiness'
# 5. `ctl new` is gone (operator verb removed), `ctl start` help uses topic and pane flags.
out=$(bash "$CTL_SCRIPT" --help 2>&1)
! grep -qE '^  new( |$)' <<<"$out" || fail 'ctl --help still advertises the removed new verb'
grep -q 'start' <<<"$out" || fail 'ctl --help does not list start'
grep -q -- '--pane' <<<"$(bash "$CLAUDE_WINDOW_SCRIPT" --help 2>&1)" || fail 'claude-window help lacks --pane'
rc=0
bash "$CTL_SCRIPT" new demo >/dev/null 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "removed ctl new did not exit 2 (rc=$rc)"

# 6. TOPIC-ONLY RENAME (2026-12-28): a LEGACY `<session>/role` marker is IGNORED (resume
#    derives the topic from `topic` / index row only, never the old marker), the removed
#    controller-namespace `--role` flag is REFUSED, and prepare never writes a legacy role marker.
SROOT=$ROOT/state-legacy
mkdir -p "$SROOT/sessions/sid-legacy" "$SROOT/sessions/sid-nodx"
printf 'oldtopic\n' > "$SROOT/sessions/sid-legacy/role"
out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" resume --session-id sid-legacy --state-dir "$SROOT" --repo-root "$ROOT/repo" 2>&1) || true
if <<<"$out" grep -q $'^topic\toldtopic$'; then
  fail "legacy <session>/role marker still derived a topic: $out"
fi
<<<"$out" grep -q $'^topic\t$' || fail "resume with only a legacy role marker did not leave the topic empty: $out"
for verb_args in "prepare --topic demo --session-id 99999999-9999-9999-9999-999999999999 --role demo" \
                 "resume --role demo" "recorded-id --topic demo --role demo"; do
  # shellcheck disable=SC2086 # the fixture words are split on purpose
  read -r -a verb_words <<<"$verb_args"
  rc=0; out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" "${verb_words[@]}" --state-dir "$SROOT" --repo-root "$ROOT/repo" 2>&1) || rc=$?
  [[ $rc -eq 2 ]] || fail "removed --role flag was accepted by '$verb_args' (rc=$rc): $out"
  <<<"$out" grep -q 'unrecognized arguments' || fail "'$verb_args --role' was not refused by the parser: $out"
done
# A VALID prepare writes `topic` and NEVER a legacy `role` marker; sid-legacy's `role` file above
# is OUR fixture, so the new session id is the one inspected.
python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" prepare --topic demo \
  --session-id 99999999-9999-9999-9999-999999999999 --state-dir "$SROOT" --repo-root "$ROOT/repo" >/dev/null 2>&1 \
  || fail 'a valid prepare failed'
if [[ ! -f $SROOT/sessions/99999999-9999-9999-9999-999999999999/topic \
      || -e $SROOT/sessions/99999999-9999-9999-9999-999999999999/role ]]; then
  fail "ctl-start.py prepare did not write only the topic marker"
fi

echo 'PASS ctl-start: auto-create STATE/PRIME/registration, fresh --session-id vs resume --resume, prose artifact+fence+paste unsent no Enter, live pane refused, dead/shell allowed, ignore-tmux WARN/refuses prose, ctl new removed'

# 7. FINDING 2: topic resume resolves through the SHARED INDEX, not the private pointer.
#    a) ctl-start.py resolve returns the index row's id and its recorded harness/account.
#    b) ctl-start.py resume with an explicit id that CONFLICTS with the topic's index row refuses,
#       and --adopt accepts it loudly. (An older pointer must not silently re-register as newest.)
#    c) pi-ctl-launch.sh --print-command --resume --topic demo picks the INDEX id, never the
#       private vbpub-demo-pointer file, when the two differ (the review's dry-run discrepancy).
#    d) a topic row whose session records harness=claude is REFUSED by `ctl-start.py resolve --harness pi`
#       and by `ctl-start.py resume --harness pi`, naming the harness and the fresh-start remedy.
IROOT=$ROOT/state-index
mkdir -p "$IROOT/sessions/vbpub-demo-index" "$IROOT/sessions/vbpub-demo-pointer" "$IROOT/demo" "$ROOT/ctlroot/sessions"
printf 'state\n' > "$IROOT/demo/STATE.md"
printf 'topic\n' > "$IROOT/sessions/vbpub-demo-index/topic"
printf 'pi\n' > "$IROOT/sessions/vbpub-demo-index/harness"
printf 'opendesign_volker\n' > "$IROOT/sessions/vbpub-demo-index/account"
printf 'pi\n' > "$IROOT/sessions/vbpub-demo-pointer/harness"
printf 'demo\tvbpub-demo-index\n' > "$IROOT/sessions/index.tsv"
printf 'vbpub-demo-pointer\n' > "$ROOT/ctlroot/sessions/demo.session"
# (a)
out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" resolve --topic demo --harness pi --state-dir "$IROOT" --repo-root "$ROOT/repo" 2>"$ROOT/resolve.err") || fail "resolve failed: $(cat "$ROOT/resolve.err")"
grep -qxF $'session_id\tvbpub-demo-index' <<<"$out" || fail "resolve did not return the index row (got: $out)"
grep -qxF $'harness\tpi' <<<"$out" || fail "resolve did not report the recorded harness: $out"
grep -qxF $'account\topendesign_volker' <<<"$out" || fail "resolve did not report the recorded account: $out"
# (b) explicit id conflicting with the index row -> refusal; --adopt -> accepted with WARN
rc=0; out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" resume --topic demo --session-id vbpub-demo-pointer --state-dir "$IROOT" --repo-root "$ROOT/repo" 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "conflicting explicit id was not refused (rc=$rc): $out"
grep -q 'conflicts with topic' <<<"$out" || fail "conflict refusal did not name the conflict: $out"
grep -q 'vbpub-demo-index' <<<"$out" || fail "conflict refusal did not name the index row: $out"
out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" resume --topic demo --session-id vbpub-demo-pointer --adopt --harness pi --state-dir "$IROOT" --repo-root "$ROOT/repo" 2>"$ROOT/adopt.err") || fail 'adopt resume failed'
grep -q "WARN: adopting explicit session id 'vbpub-demo-pointer'" "$ROOT/adopt.err" || fail "adopt did not announce loudly: $(cat "$ROOT/adopt.err")"
grep -qxF $'session_id\tvbpub-demo-pointer' <<<"$out" || fail "adopt did not use the explicit id: $out"
# (c) pi launcher dry-run: index (vbpub-demo-index) beats the private pointer (vbpub-demo-pointer)
printed=$(env HOME="$HOME" PATH="$BIN:/usr/bin:/bin" \
  PI_CTL_BIN=/bin/true PI_CTL_PROVIDER=opendesign_volker PI_CTL_MODEL=m PI_CTL_THINKING=high \
  PI_CTL_STATE_ROOT="$IROOT" PI_CTL_ROOT="$ROOT/ctlroot" PI_CTL_PRIME="$IROOT/demo/PRIME.md" \
  bash "$ROOT/repo/scripts/controller/pi-ctl-launch.sh" --print-command --resume --topic demo 2>&1) || fail "pi print-command resume failed: $printed"
grep -q 'active pi session id: vbpub-demo-index' <<<"$printed" || fail "pi resume dry-run did not choose the index row: $printed"
grep -q 'vbpub-demo-pointer' <<<"$printed" && fail "pi resume dry-run chose the private pointer over the index: $printed"
# (d) another harness recorded for the topic row -> resolved batch refuses on pi
CROOT=$ROOT/state-cross
mkdir -p "$CROOT/sessions/claude-conv" "$CROOT/cross"
printf 'state\n' > "$CROOT/cross/STATE.md"
printf 'claude\n' > "$CROOT/sessions/claude-conv/harness"
printf 'topic\n' > "$CROOT/sessions/claude-conv/topic"
printf 'cross\tclaude-conv\n' > "$CROOT/sessions/index.tsv"
rc=0; out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" resolve --topic cross --harness pi --state-dir "$CROOT" --repo-root "$ROOT/repo" 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "cross-harness topic was not refused (rc=$rc): $out"
grep -q "belongs to harness 'claude', not 'pi'" <<<"$out" || fail "harness refusal did not name the harnesses: $out"
grep -q -- '--prose-from claude-conv' <<<"$out" || fail "harness refusal did not offer the fresh-start prose remedy: $out"
rc=0; out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" resume --topic cross --harness pi --state-dir "$CROOT" --repo-root "$ROOT/repo" 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "resume on the other harness was not refused (rc=$rc): $out"
# pi launcher real-resume path refuses the same topic BEFORE any launch
rc=0; out=$(env HOME="$HOME" PATH="$BIN:/usr/bin:/bin" \
  PI_CTL_BIN=/bin/true PI_CTL_PROVIDER=opendesign_volker PI_CTL_MODEL=m PI_CTL_THINKING=high \
  PI_CTL_STATE_ROOT="$CROOT" PI_CTL_ROOT="$ROOT/ctlroot-pi" PI_CTL_PRIME="$CROOT/cross/PRIME.md" \
  bash "$ROOT/repo/scripts/controller/pi-ctl-launch.sh" --resume --ignore-tmux --topic cross 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "pi launcher resumed a topic recorded on another harness (rc=$rc): $out"
grep -q "belongs to harness 'claude', not 'pi'" <<<"$out" || fail "pi launcher harness refusal wording missing: $out"
echo 'PASS ctl-start finding2: resolve via index, explicit-id conflict refused, --adopt loud, pi dry-run index beats pointer, cross-harness refused'
