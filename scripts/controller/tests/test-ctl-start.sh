#!/usr/bin/env bash
# Witnesses for ctl start --topic (fresh/new vs resume same), auto-create, prose paste unsent,
# pane targeting contract and --ignore-tmux.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/ctl-start-test.XXXXXX")
cleanup() { rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

BIN=$ROOT/bin; HOME=$ROOT/home; STATE=$ROOT/state; WORK=$ROOT/work
mkdir -p "$BIN" "$HOME" "$STATE" "$WORK" "$ROOT/repo/scripts/controller"
cp -- "$CONTROLLER_DIR/ctl-start.py" "$CONTROLLER_DIR/ctl-compact.py" "$CONTROLLER_DIR/ctl-prime.py" \
  "$CONTROLLER_DIR/ctl-resume-prose.py" "$CONTROLLER_DIR/account-home.py" "$CONTROLLER_DIR/ctl" \
  "$CONTROLLER_DIR/claude-window.sh" "$CONTROLLER_DIR/lib.sh" "$ROOT/repo/scripts/controller/"
chmod +x "$ROOT/repo/scripts/controller/"*.sh "$ROOT/repo/scripts/controller/"*.py "$ROOT/repo/scripts/controller/ctl"
cp -r -- "$CONTROLLER_DIR/pi-ctl" "$ROOT/repo/scripts/controller/" 2>/dev/null || true
cp -- "$CONTROLLER_DIR/.env.controller" "$CONTROLLER_DIR/model-defaults.json" "$CONTROLLER_DIR/context-policy.json" "$ROOT/repo/scripts/controller/" 2>/dev/null || true
cat > "$ROOT/repo/scripts/controller/model-defaults.json" <<JSON
{"accounts": {"anthropic:subscription": {"provider": "anthropic", "home": "$ROOT/home/.claude"}, "opendesign:volker": {"provider": "opendesign_github2", "home": "$ROOT/home/.claude-od"}}}
JSON
mkdir -p "$ROOT/repo/agctl/src/agctl/templates"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-state.md" "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-prime.md" "$ROOT/repo/agctl/src/agctl/templates/"
: > "$ROOT/repo/agctl/src/agctl/__init__.py"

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
  set-option) printf '%s\0' "$@" >> "${START_TMUX_SETOPT:-/dev/null}"; exit 0 ;;
  respawn-pane|load-buffer|paste-buffer|send-keys) exit 0 ;;
  capture-pane) printf 'out\n──────────────────────────────\n❯ \n──────────────────────────────\n' ; exit 0 ;;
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

# 1. prepare auto-creates STATE + PRIME + registered session + topic marker
out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" prepare --topic wp-aio --session-id 11111111-1111-1111-1111-111111111111 --state-dir "$STATE" --repo-root "$ROOT/repo" 2>"$ROOT/prep.err") || fail "prepare failed: $(cat "$ROOT/prep.err")"
[[ -f $STATE/wp-aio/STATE.md ]] || fail 'prepare did not auto-create STATE.md'
[[ -f $STATE/wp-aio/PRIME.md ]] || fail 'prepare did not render PRIME.md'
[[ -d $STATE/sessions/11111111-1111-1111-1111-111111111111 ]] || fail 'prepare did not create session dir'
grep -qxF $'wp-aio\t11111111-1111-1111-1111-111111111111' "$STATE/sessions/index.tsv" || fail 'prepare did not register the session row'
[[ $(cat "$STATE/sessions/11111111-1111-1111-1111-111111111111/topic") == wp-aio ]] || fail 'prepare did not write topic marker'
# existing topic files are never overwritten
printf 'CUSTOM-STATE\n' >> "$STATE/wp-aio/STATE.md"
cp "$STATE/wp-aio/STATE.md" "$ROOT/state.before"
python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" prepare --topic wp-aio --session-id 22222222-2222-2222-2222-222222222222 --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>&1 || fail 'second prepare failed'
cmp -s "$ROOT/state.before" "$STATE/wp-aio/STATE.md" || fail 'prepare overwrote an existing topic STATE'
cmp -s "$STATE/wp-aio/PRIME.md" "$STATE/wp-aio/PRIME.md" || fail 'prepare prime changed'
[[ $(grep -c $'^wp-aio\t' "$STATE/sessions/index.tsv") == 1 ]] || fail 'prepare left two rows for one topic'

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

# 5. `ctl new` is gone (operator verb removed), `ctl start` help uses topic and pane flags.
out=$(bash "$CONTROLLER_DIR/ctl" --help 2>&1)
! grep -qE '^  new( |$)' <<<"$out" || fail 'ctl --help still advertises the removed new verb'
grep -q 'start' <<<"$out" || fail 'ctl --help does not list start'
grep -q -- '--pane' <<<"$(bash "$CONTROLLER_DIR/claude-window.sh" --help 2>&1)" || fail 'claude-window help lacks --pane'
rc=0
bash "$CONTROLLER_DIR/ctl" new demo >/dev/null 2>&1 || rc=$?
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
  rc=0; out=$(python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" $verb_args --state-dir "$SROOT" --repo-root "$ROOT/repo" 2>&1) || rc=$?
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
