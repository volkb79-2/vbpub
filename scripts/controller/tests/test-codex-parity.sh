#!/usr/bin/env bash
set -uo pipefail
# Parity between codex-impl.sh and the pi implementer contract (CTL-102):
# a Codex implementer must get the same prompt scaffolding and the same
# --report/NO-REPORT contract as a pi implementer, or a controller switching
# the route loses the successor record (a luna run stopped after its first
# subtask on 2026-12-05 with no report and no priming brief).
#
# A fake `codex` records what it received and emits a minimal JSON stream, so
# this check needs no network, no Codex install and no signals.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset CODEX_ROUTE CODEX_EFFORT CODEX_MODEL CODEX_HOME_OVERRIDE CODEX_AUTO_CONTINUE CODEX_REPORT
unset E021_SOFT E021_HARD BASH_ENV ENV
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CODEX_IMPL=${CODEX_IMPL_SCRIPT:-$SCRIPT_DIR/../codex-impl.sh}
RULES_FILE=$SCRIPT_DIR/../implementer-prompt-rules.md
YIELD_BLOCK=$SCRIPT_DIR/../implementer-yield-block.md
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-codex-parity.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
absent() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }

# Section 4 renders the trailer table by CALLING `review_trailer`, so the one
# mapping under test is lib.sh's own rather than a copy that can go stale. The
# `LIB_SCRIPT` seam is how `test-mutations.sh` swaps in a mutated helper.
LIB=${LIB_SCRIPT:-$SCRIPT_DIR/../lib.sh}
# shellcheck source=../lib.sh
# shellcheck disable=SC1090,SC1091 # the helper is sourced by path, as every wrapper does
[[ -r $LIB ]] || fail "lib.sh is not readable: $LIB"
. "$LIB"

[[ -r $CODEX_IMPL ]] || fail "codex-impl.sh is not readable: $CODEX_IMPL"
[[ -r $RULES_FILE ]] || fail "the implementer rule file is missing: $RULES_FILE"
[[ -r $YIELD_BLOCK ]] || fail "the implementer yield block is missing: $YIELD_BLOCK"

mkdir -p "$ROOT/bin" "$ROOT/controller/runs" "$ROOT/repo" "$ROOT/worktree"
# `h-codex-job.sh` REFUSES a luna/sol route whose home is absent or authless (the .codex2 retirement).
# This is a fixture for ROUTE PARITY, so it models a real account home; the auth content is never read.
mkdir -p "$ROOT/codex-luna"
printf '{"fixture":"auth"}\n' > "$ROOT/codex-luna/auth.json"
git -C "$ROOT/worktree" init -q
git -C "$ROOT/worktree" -c user.email=t@t -c user.name=t commit -q --allow-empty -m seed
printf 'BRIEF-BODY\n' > "$ROOT/brief.md"

# The fake records its stdin (the composed prompt) and the argv, then writes a
# stream with one completed agent message so the wrapper's text extraction and
# its .done path both run.
cat > "$ROOT/bin/codex" <<'SH'
#!/usr/bin/env bash
# The wrapper proves the installed CLI knows the project-document key with one probe
# (an invalid value the usize key must reject BY NAME); answer it as codex 0.174.0
# does, before logging or counting this call: a probe is not a run.
if [[ $* == *project_doc_max_bytes=__controller-probe-not-a-number__* ]]; then
  printf 'Error loading config.toml: invalid type: string "__controller-probe-not-a-number__", expected usize\nin `project_doc_max_bytes`\n' >&2
  exit 1
fi
printf '%s\n' "$*" >> "$CODEX_LOG"
cat > "$CODEX_STDIN"
printf '{"type":"thread.started","thread_id":"parity-thread"}\n'
printf '{"type":"turn.started"}\n'
printf '{"type":"item.completed","item":{"type":"agent_message","text":"DONE-TEXT"}}\n'
printf '{"type":"turn.completed"}\n'
exit 0
SH
chmod +x "$ROOT/bin/codex"

run_codex() { # run_codex <name> [K=V ...] -- [wrapper args...]
  local name=$1; shift
  local envs=()
  while [[ $# -gt 0 && $1 != -- ]]; do envs+=("$1"); shift; done
  [[ $# -eq 0 ]] || shift   # drop the --
  env PATH="$ROOT/bin:$PATH" HOME="$ROOT/home" CONTROLLER_HOME="$ROOT/controller" CONTROLLER_REPO="$ROOT/repo" \
    CODEX_ROUTE=luna CODEX_HOME_LUNA="$ROOT/codex-luna" CODEX_SQLITE_HOME="$ROOT/sqlite" \
    CODEX_LOG="$ROOT/$name.log" CODEX_STDIN="$ROOT/$name.stdin" CODEX_AUTO_CONTINUE=0 \
    "${envs[@]}" "$CODEX_IMPL" "$ROOT/worktree" "$ROOT/brief.md" "$name" "$@" > "$ROOT/$name.out" 2>&1 || return $?
}

# --- 1. the rule paragraph is appended to the prompt -------------------------
# pi appends implementer-prompt-rules.md to every implementer prompt; a Codex
# implementer without it loses the self-review rule and the batching rule.
run_codex rules || { cat "$ROOT/rules.out" >&2; fail 'a plain luna implementer launch failed'; }
# First word-run only: the rule file is one long line, so a stable prefix is
# the assertion (a later reflow inside the paragraph is not a contract change).
cut -c1-80 "$RULES_FILE" > "$ROOT/rules.expect"
contains "$ROOT/rules.stdin" "$(cat "$ROOT/rules.expect")" \
  'the Codex prompt does not carry the implementer rule paragraph'

# --- 2. the E-021 yield block ends the prompt, fully rendered ----------------
# The block names this run's own priming-brief path; an unrendered @E021_
# placeholder would be read literally by the agent.
[[ $ROOT/rules.stdin == *'@E021_'* ]] && fail 'the Codex prompt carries an unrendered @E021_ placeholder'
contains "$ROOT/rules.stdin" "Your run name is rules, your priming-brief path is" \
  'the yield block does not name this run and its priming-brief path'
contains "$ROOT/rules.stdin" 'Voluntary yield (experiment E-021' \
  'the Codex implementer prompt carries no yield block'
contains "$ROOT/rules.stdin" 'YIELD run=rules gauge=' \
  'the yield block is not rendered for this run'
contains "$ROOT/rules.stdin" '## 1 Position' \
  'the yield block does not ask for the 8-heading priming brief'

# --- 2b. the thresholds the block renders are the typed controller snapshot's ---
# The Codex route used to render `120000`/`250000` inline while the policy -- the
# file pi-ctx-extension.js ENFORCES -- said `220000`/`252000`, so a Codex
# implementer was told to yield at sizes the harness disagreed with. Both routes
# now read the policy through one accessor (lib.sh controller_policy_threshold ->
# agctl.controller_config snapshot), so this check binds the RENDERED number to the
# ENFORCED one. The oracle is the clean snapshot (wheel defaults), never a literal.
AGCTL_SRC_CODEX=$(cd -- "$SCRIPT_DIR/../../../agctl/src" && pwd -P)
policy_soft=$(python3 -I - "$AGCTL_SRC_CODEX" context.worker.soft_tokens <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from agctl import controller_config as cc
print(cc.snapshot(env={}, host_path="/nonexistent-controller-host.toml", warn=lambda _m: None).value(sys.argv[2]))
PY
)
policy_hard=$(python3 -I - "$AGCTL_SRC_CODEX" context.worker.hard_tokens <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from agctl import controller_config as cc
print(cc.snapshot(env={}, host_path="/nonexistent-controller-host.toml", warn=lambda _m: None).value(sys.argv[2]))
PY
)
soft_line=$(grep -m1 '@E021_SOFT@' "$YIELD_BLOCK")
hard_line=$(grep -m1 '@E021_HARD@' "$YIELD_BLOCK")
contains "$ROOT/rules.stdin" "${soft_line//@E021_SOFT@/$policy_soft}" \
  'the Codex yield block does not render the policy soft threshold'
contains "$ROOT/rules.stdin" "${hard_line//@E021_HARD@/$policy_hard}" \
  'the Codex yield block does not render the policy hard threshold'

# --- 3. --report is honoured, and its absence is NO-REPORT -------------------
run_codex report -- --report "$ROOT/report.md" || { cat "$ROOT/report.out" >&2; fail 'the --report launch failed'; }
[[ $(cat "$ROOT/controller/runs/report.done") == *'NO-REPORT'* ]] \
  || fail 'a missing report file was not classified NO-REPORT'
printf 'REPORT-WRITTEN\n' > "$ROOT/report.md"
run_codex reportok -- --report "$ROOT/report.md" || { cat "$ROOT/reportok.out" >&2; fail 'the --report launch with a report failed'; }
[[ $(cat "$ROOT/controller/runs/reportok.done") != *'NO-REPORT'* ]] \
  || fail 'a present report file was classified NO-REPORT'
contains "$ROOT/controller/runs/reportok.done" 'EXIT=0' 'a successful report run lost its exit status'

# --- 4. a review run gets the review rules and no implementer yield block -----
run_codex review CODEX_RUN_MODE=review || { cat "$ROOT/review.out" >&2; fail 'the review-mode launch failed'; }
cut -c1-80 "$SCRIPT_DIR/../review-prompt-rules.md" > "$ROOT/review.expect"
contains "$ROOT/review.stdin" "$(cat "$ROOT/review.expect")" \
  'a review-mode Codex prompt does not carry the review rule paragraph'
absent "$ROOT/review.stdin" 'Voluntary yield (experiment E-021' \
  'a review-mode Codex prompt carries the implementer yield block'

# --- 4. the trailer rule names the ROUTE, not one literal default (AGC-33) ---
# The prose told every agent to write the DeepSeek trailer and mentioned the
# others only parenthetically, so a run launched on a luna/sol route committed
# with the wrong one and job-check scored it NO/WRONG TRAILER (measured
# 2026-12-15: three commits on openai-codex-github2, all wrong). The rule must
# point at the mapping, and the mapping must be the one lib.sh implements.
contains "$RULES_FILE" 'naming **the route THIS run was launched with**' \
  'the trailer rule does not say the trailer follows the ROUTE'
contains "$RULES_FILE" 'Do not assume the DeepSeek row' \
  'the trailer rule does not forbid the literal-default reading'
# Every trailer lib.sh can render must appear in the table, so the prose and the
# code cannot drift apart without this failing. DERIVED from lib.sh by CALLING
# review_trailer for each shape, never restated here: a copy in this file would
# be the same fixed-literal problem the rule itself forbids, and it would go
# stale silently -- which is exactly how the false `openai-codex-*` row survived
# AGC-33's own fix (the table said a subscription route signs as DeepSeek while
# both agent dirs ran gpt-6-luna; AGC-53, measured 2026-12-17).
seen='|'
for shape in sol luna deepseek claude; do
  trailer=$(review_trailer "$shape") || fail "lib.sh review_trailer refuses '$shape'"
  contains "$RULES_FILE" "$trailer" \
    "the trailer table omits '$shape' ($trailer) that lib.sh review_trailer renders"
  # Presence alone is a WEAK witness: a mutant that renders the DeepSeek literal
  # for every shape still passes it, because the DeepSeek row is legitimately
  # there. Measured -- that mutant SURVIVED this check before the line below
  # existed. Distinctness is what makes a collapsed mapping fail.
  case $seen in
    *"|$trailer|"*) fail "two trailer shapes render the SAME literal ($trailer); the table and lib.sh disagree" ;;
  esac
  seen=$seen$trailer'|'
done
# The false join, asserted in its own words: no row may hand a subscription
# route the DeepSeek trailer. The row exists in the table, so match the row and
# not the model-name prose -- `deepseek-v4.1-flash` legitimately appears in the
# `deepseek*` row directly above it.
if grep 'openai-codex-' "$RULES_FILE" | grep -q 'deepseek-v4.1-flash'; then
  fail 'the trailer table still signs a subscription route (openai-codex-*) as DeepSeek'
fi
contains "$RULES_FILE" 'the trailer of the MODEL, never of the route name' \
  'the trailer table does not state that a subscription route signs with its MODEL'
# The old defect, asserted in its own words: the rule must NOT present the
# DeepSeek trailer as the unqualified block a reader copies.
if grep -A2 'must carry exactly ONE provenance trailer' "$RULES_FILE" \
    | grep -qF '```' ; then
  fail 'the trailer rule still hands the reader a single fenced literal to copy'
fi

echo 'PASS codex-parity: rule paragraph, rendered yield block, --report/NO-REPORT, review mode, route-mapped trailer'
