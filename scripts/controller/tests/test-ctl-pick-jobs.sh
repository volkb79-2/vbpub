#!/usr/bin/env bash
# CTL-238 slice 4b: the job/review wrappers consult the limit-aware picker.
#
# Each case stages a copy of the controller kit (so the picker beside the wrapper is the
# fixture) and runs ONE real wrapper against fake harness binaries: no network, no RPC, no
# live home. `AGCTL_LIMITS_JSON` is the picker's own observation seam (never a live probe).
#
# Cases:
#   pi     real picker + operator selection policy picks an Open Design account -> route applied +
#          receipt; fake picker picks a subscription route -> PI_COROUTE_* applied; subscription
#          credential home absent -> static default + explanation; picker refuses -> static
#          default + explanation; explicit caller PI_ROUTE wins (picker not consulted); reviewer
#          role reaches the picker as `reviewer`.
#   codex  real picker picks luna (subscription) -> CODEX_HOME_OVERRIDE; real picker picks a
#          reviewer route -> sol with the picked model/effort for that launch; fake picker picks
#          od-eco -> pinned deepseek-volker; picker refuses / no auth home -> static default;
#          caller CODEX_ROUTE wins; h-codex-review.sh's exported values keep the picker out.
#   claude fake picker picks an opendesign account -> CLAUDE_OD_ACCOUNT + model + claude-od;
#          a codex account (shipped default policy) -> static default + explanation; caller
#          CLAUDE_OD_ACCOUNT wins; h-claude-review.sh keeps the picker out.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
REPO_ROOT=$(cd -- "$CONTROLLER_DIR/../.." && pwd -P)
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/ctl-pick-jobs-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
# The kit copy below is `cp -a "$CONTROLLER_DIR/."`; if the script was invoked with a
# relative path from the wrong CWD, SCRIPT_DIR is empty and CONTROLLER_DIR resolves to `/`,
# which copies the container root (incl. /proc) into the fixture (measured 2026-12-28).
# Refuse BEFORE cp so one bad invocation cannot fill the disk.
if [[ $CONTROLLER_DIR == "/" || ! -f $CONTROLLER_DIR/lib.sh || ! -f $REPO_ROOT/agctl/src/agctl/__init__.py ]]; then
  fail "cannot resolve the controller kit from $CONTROLLER_DIR (invoke by absolute path from the repo)"
fi
pass() { printf 'PASS pick-jobs: %s\n' "$*"; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }

# Hermetic environment: no ambient controller config, no live picker seams.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset CONTROLLER_CONFIG_HOST_FILE CONTROLLER_CONFIG_FILE CONTROLLER_OD_STATE
unset PI_ROUTE PI_MODEL PI_THINKING PI_SESSION_DIR PI_RUN_MODE PI_EXTRA_ARGS PI_COROUTE_MODEL PI_COROUTE_THINKING
unset PI_CODING_AGENT_DIR PI_SUB_MODEL PI_LIVE PI_TRANSPORT PI_CTL_PIDNS
unset CODEX_ROUTE CODEX_MODEL CODEX_EFFORT CODEX_HOME_OVERRIDE CODEX_HOME_LUNA CODEX_HOME_REVIEW
unset CODEX_HOME_DEEPSEEK_VOLKER CODEX_HOME_DEEPSEEK_GITHUB2 CODEX_SQLITE_HOME CODEX_AUTO_CONTINUE
unset CODEX_RUN_MODE AGENT_ROLE CLAUDE_JOB_ROUTE CLAUDE_JOB_EFFORT CLAUDE_JOB_ROLE CLAUDE_OD_ACCOUNT
unset CLAUDE_JOB_CLAUDE CLAUDE_JOB_EXTRA ANTHROPIC_MODEL ANTHROPIC_AUTH_TOKEN ANTHROPIC_BASE_URL
unset AGCTL_LIMITS_JSON CTL_PICK_LIMITS_SHELL XDG_CONFIG_HOME OPENDESIGN_ENV_FILE
unset AGCTL_CONTROLLER_CONFIG_SOURCE AGCTL_CONTROLLER_CONFIG_LEGACY AGCTL_CONTROLLER_TOML
export PI_TRANSPORT=print PI_LIVE=0 AGCTL_SRC="$REPO_ROOT/agctl/src"
# The host-layer fixtures below write the LEGACY .env.controller.local with derivation-class
# keys (ANTHROPIC_MODEL, CLAUDE_OD_ACCOUNT) that have no controller.toml key; the loader is the
# documented rollback, so this suite runs in legacy mode.
export AGCTL_CONTROLLER_CONFIG_LEGACY=1

HOME_ROOT=$ROOT/home
CONTROLLER_ROOT=$ROOT/controller
WORKTREE=$ROOT/worktree
BIN=$ROOT/bin
mkdir -p "$HOME_ROOT" "$CONTROLLER_ROOT" "$BIN" "$WORKTREE"
export HOME=$HOME_ROOT
export CONTROLLER_HOME=$CONTROLLER_ROOT

# --- the staged kit: every controller file the wrappers read, with the picker beside them -----
KIT=$ROOT/kit
mkdir -p "$KIT/scripts/controller"
cp -a -- "$CONTROLLER_DIR/." "$KIT/scripts/controller/"
rm -rf -- "$KIT/scripts/controller/tests"
ln -s -- "$REPO_ROOT/agctl" "$KIT/agctl"
ln -s -- "$REPO_ROOT/libraries" "$KIT/libraries"
PICKER=$KIT/scripts/controller/ctl-pick.py

# The real picker beside the staged wrapper is the production one; the fake picker replaces it
# for the scenarios the shipped policies cannot express (or that need a refusal).
use_real_picker() { cp -- "$CONTROLLER_DIR/ctl-pick.py" "$PICKER"; chmod +x "$PICKER"; }
use_fake_picker() {
  local behavior=$1
  cat > "$PICKER" <<'PICK'
#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
role = args[args.index("--role") + 1] if "--role" in args else "implementer"
log = os.environ.get("PICK_CALL_LOG")
if log:
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(" ".join(args) + "\n")
behavior = os.environ["PICK_BEHAVIOR"]
if behavior == "refuse":
    print("ctl pick: no route can be selected for role %r: every candidate is exhausted" % role, file=sys.stderr)
    sys.exit(2)
doc = {"role": role, "route": "picked-route", "harness": "pi",
       "provider": "opendesign", "account": "opendesign:github2",
       "model": "picked-model", "effort": "high", "source": "policy", "reason": None}
if behavior == "subscription":
    doc.update(route="impl-github2-luna", provider="openai-codex", account="codex:github2",
               model="picked-luna-model", effort="high")
elif behavior == "subscription-volker":
    doc.update(route="impl-volker-luna", provider="openai-codex", account="codex:volker",
               model="picked-luna-model", effort="high")
elif behavior == "od":
    doc.update(route="od-eco", account="opendesign:volker")
elif behavior == "review-sol":
    doc.update(route="review-sol", provider="openai-codex", account="codex:github2",
               model=os.environ.get("PICK_MODEL", "gpt-6.2-sol"),
               effort=os.environ.get("PICK_EFFORT", "medium"))
elif behavior == "codex":
    doc.update(route="impl-github2-luna", provider="openai-codex", account="codex:github2",
               model="gpt-6-luna", effort="xhigh")
elif behavior == "od-volker":
    doc.update(route="od-eco", account="opendesign:volker")
print(json.dumps(doc))
PICK
  chmod +x "$PICKER"
  export PICK_BEHAVIOR=$behavior
  export PICK_CALL_LOG=$ROOT/pick-calls.log
  : > "$PICK_CALL_LOG"
}
picker_ran() { [[ -s ${PICK_CALL_LOG:-/dev/null} ]] || fail "$1: the picker was not consulted"; }
picker_not_ran() { [[ ! -s ${PICK_CALL_LOG:-/dev/null} ]] || fail "$1: the picker was consulted although an explicit caller value wins: $(cat "$PICK_CALL_LOG")"; }

# --- fake harness binaries --------------------------------------------------------------
cat > "$BIN/pi" <<'SH'
#!/usr/bin/env bash
if [[ ${1:-} == auth && ${2:-} == check ]]; then exit "${PI_AUTH_RC:-0}"; fi
if [[ -n ${PI_ARGV_LOG:-} ]]; then printf '%s\n' "$*" >> "$PI_ARGV_LOG"; fi
if [[ -n ${PI_ARGV0_LOG:-} ]]; then for a in "$@"; do printf '%s\0' "$a" >> "$PI_ARGV0_LOG"; done; fi
cat -- "$PI_STREAM_FIXTURE"
exit "${PI_RC:-0}"
SH
cat > "$BIN/codex" <<'SH'
#!/usr/bin/env bash
if [[ $* == *project_doc_max_bytes=__controller-probe-not-a-number__* ]]; then
  printf 'Error loading config.toml: invalid type: string "__controller-probe-not-a-number__", expected usize\nin `project_doc_max_bytes`\n' >&2
  exit 1
fi
if [[ -n ${CODEX_LOG:-} ]]; then
  printf 'HOME=%s\nARGS=%s\n' "${CODEX_HOME:-}" "$*" >> "$CODEX_LOG"
fi
printf '{"type":"thread.started","thread_id":"pick-thread"}\n'
printf '{"type":"item.completed","item":{"type":"agent_message","text":"complete"}}\n'
printf '{"type":"turn.completed"}\n'
exit "${CODEX_RC:-0}"
SH
cat > "$BIN/claude" <<'SH'
#!/usr/bin/env bash
if [[ -n ${CLAUDE_ARGV_LOG:-} ]]; then
  printf 'ARGV=%s\nCLAUDE_OD_ACCOUNT=%s\n' "$*" "${CLAUDE_OD_ACCOUNT-}" >> "$CLAUDE_ARGV_LOG"
fi
cat > /dev/null
printf '%s\n' '{"type":"assistant","message":{"content":[{"type":"text","text":"hello from the fake"}]}}'
exit "${CLAUDE_RC:-0}"
SH
cp -- "$BIN/claude" "$BIN/claude-od"
chmod +x "$BIN/pi" "$BIN/codex" "$BIN/claude" "$BIN/claude-od"
python3_bin_dir=$(dirname -- "$(command -v python3)")
export PATH=$BIN:$python3_bin_dir:/usr/bin:/bin

# --- shared fixtures --------------------------------------------------------------------
# The reviewed worktree: a clean git checkout with one commit ahead of its base.
git -C "$WORKTREE" init -q
git -C "$WORKTREE" config user.name test
git -C "$WORKTREE" config user.email test@example.invalid
printf 'baseline\n' > "$WORKTREE/baseline.txt"
git -C "$WORKTREE" add baseline.txt
git -C "$WORKTREE" commit -qm baseline
git -C "$WORKTREE" update-ref refs/remotes/origin/main HEAD
printf 'task\n' > "$WORKTREE/task.txt"
git -C "$WORKTREE" add task.txt
git -C "$WORKTREE" commit -qm task
PROMPT=$ROOT/brief.md
printf 'do the thing\n' > "$PROMPT"

# Credentials and account homes the wrappers' own preflights read (fixture content only).
mkdir -p "$HOME_ROOT/.codex-github2" "$HOME_ROOT/.codex-volker" \
  "$HOME_ROOT/.codex-opendesign-volker/catalog" "$HOME_ROOT/.codex-opendesign-github2/catalog" \
  "$HOME_ROOT/.codex-github2" "$HOME_ROOT/.config"
printf '{"fixture":"auth"}\n' > "$HOME_ROOT/.codex-github2/auth.json"
printf '{"fixture":"auth"}\n' > "$HOME_ROOT/.codex-volker/auth.json"
printf '{"models":[{"name":"fixture","tool_mode":null}]}\n' > "$HOME_ROOT/.codex-opendesign-volker/catalog/opendesign-models.json"
printf '{"models":[{"name":"fixture","tool_mode":null}]}\n' > "$HOME_ROOT/.codex-opendesign-github2/catalog/opendesign-models.json"
cat > "$HOME_ROOT/.env.ai" <<'ENV'
export OPENDESIGN_API_KEY_VOLKER=test-key
export OPENDESIGN_API_KEY_GITHUB2=test-key
ENV
export HOME
cp -- "$SCRIPT_DIR/fixtures/pi-success.jsonl" "$ROOT/pi-success.jsonl"
export PI_STREAM_FIXTURE=$ROOT/pi-success.jsonl

# Picker observations: opendesign volker EXHAUSTED, github2 usable; codex:github2 usable.
OD_DOC='{"observations":[
 {"account":"opendesign:volker","source":"test","observed_at":1000.0,"used_percent":100.0,
  "primary":{"used_percent":100.0,"window_minutes":300,"resets_at":1100.0},"secondary":null,"detail":null},
 {"account":"opendesign:github2","source":"test","observed_at":1000.0,"used_percent":20.0,
  "primary":{"used_percent":20.0,"window_minutes":300,"resets_at":2000.0},"secondary":null,"detail":null},
 {"account":"codex:github2","source":"test","observed_at":1000.0,"used_percent":5.0,
  "primary":{"used_percent":5.0,"window_minutes":300,"resets_at":5000.0},"secondary":null,"detail":null},
 {"account":"codex:volker","source":"test","observed_at":1000.0,"used_percent":100.0,
  "primary":{"used_percent":100.0,"window_minutes":300,"resets_at":1100.0},"secondary":null,"detail":null}]}'
export AGCTL_LIMITS_JSON=$OD_DOC

# --- pi: real picker with an operator policy that admits the two OD accounts -----------
use_real_picker
mkdir -p "$HOME_ROOT/.config/agctl"
cat > "$HOME_ROOT/.config/agctl/selection.toml" <<'TOML'
schema_version = 1
[[selection]]
role = "implementer"
routes = ["od-eco", "od-eco-github2"]
[[selection]]
role = "reviewer"
routes = ["od-eco", "od-eco-github2"]
TOML
cat > "$HOME_ROOT/.config/agctl/routes.toml" <<'TOML'
schema_version = 2
[[route]]
id = "impl-github2-luna"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "xhigh"
harnesses = ["pi"]
[[route]]
id = "review-sol"
provider = "openai-codex"
account = "github2"
model = "gpt-6.2-sol"
effort = "medium"
harnesses = ["pi"]
[[route]]
id = "od-eco"
provider = "opendesign"
account = "volker"
model = "deepseek-v4.1-flash-eco-1214"
effort = "high"
harnesses = ["pi"]
[[route]]
id = "od-eco-github2"
provider = "opendesign"
account = "github2"
model = "deepseek-v4.1-flash-eco-1214"
effort = "high"
harnesses = ["pi"]
[[route]]
id = "impl-volker-luna"
provider = "openai-codex"
account = "volker"
model = "gpt-6-luna"
effort = "xhigh"
harnesses = ["pi"]
TOML
# select.toml needs the namespace config knows; providers/accounts fall back to shipped defaults.

pi_run() { # pi_run <run> [env assignments...]
  local run=$1; shift
  rm -f -- "$HOME_ROOT/.env.ai"
  cat > "$HOME_ROOT/.env.ai" <<'ENV'
export OPENDESIGN_API_KEY_VOLKER=test-key
export OPENDESIGN_API_KEY_GITHUB2=test-key
ENV
  rm -f -- "$ROOT/$run.err"
  env PATH="$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" \
    CONTROLLER_OD_STATE="$ROOT/od-state.json" CTL_PICK=on \
    PI_ARGV_LOG="$ROOT/$run.argv" PI_ARGV0_LOG="$ROOT/$run.argv0" \
    "$@" bash "$KIT/scripts/controller/h-pi-job.sh" "$WORKTREE" "$PROMPT" "$run" \
    > "$ROOT/$run.out" 2> "$ROOT/$run.err"
}

# 1. Real picker: implementer policy -> github2 (volker exhausted) -> deepseek-pi-github2.
if ! pi_run p1-real; then fail "pi real-picker launch failed: $(cat "$ROOT/p1-real.err")"; fi
[[ $(cat "$CONTROLLER_ROOT/runs/p1-real.route") == deepseek-pi-github2 ]] \
  || fail "pi did not apply the picked OD account route: $(cat "$CONTROLLER_ROOT/runs/p1-real.route")"
contains "$ROOT/p1-real.argv" '--model opendesign_github2/deepseek-v4.1-flash-eco-1214' \
  'pi did not pass the picked model/provider to the harness'
contains "$ROOT/p1-real.argv" '--thinking high' 'pi did not pass the picked effort as thinking'
contains "$ROOT/p1-real.err" 'receipt: pick role=implementer route=od-eco-github2 account=opendesign:github2 model=deepseek-v4.1-flash-eco-1214 effort=high source=policy reason=none' \
  'the pi picker receipt is missing or wrong'

# 2. Fake picker: subscription route openai-codex-github2 with PI_COROUTE_MODEL/THINKING.
mkdir -p "$HOME_ROOT/.pi-codex-github2"
printf '{"fixture":"auth"}\n' > "$HOME_ROOT/.pi-codex-github2/auth.json"
use_fake_picker subscription
if ! pi_run p2-sub; then fail "pi subscription-route launch failed: $(cat "$ROOT/p2-sub.err")"; fi
picker_ran p2-sub
[[ $(cat "$CONTROLLER_ROOT/runs/p2-sub.route") == openai-codex-github2 ]] \
  || fail "pi did not apply the picked subscription route: $(cat "$CONTROLLER_ROOT/runs/p2-sub.route")"
contains "$ROOT/p2-sub.argv" '--model openai-codex/picked-luna-model' \
  'the picked model did not reach the subscription route (PI_COROUTE_MODEL)'
contains "$ROOT/p2-sub.argv" '--thinking high' 'the picked effort did not reach the subscription route'
contains "$ROOT/p2-sub.err" 'receipt: pick role=implementer route=impl-github2-luna account=codex:github2 model=picked-luna-model effort=high' \
  'the subscription picker receipt is missing'

# 3. Subscription credential home missing -> static default + ONE explanation line.
rm -rf -- "$HOME_ROOT/.pi-codex-github2"
if ! pi_run p3-noauth; then fail "pi credential-missing fallback failed: $(cat "$ROOT/p3-noauth.err")"; fi
[[ $(cat "$CONTROLLER_ROOT/runs/p3-noauth.route") == deepseek-pi-volker ]] \
  || fail "pi did not keep the static default when the subscription credential home was absent: $(cat "$CONTROLLER_ROOT/runs/p3-noauth.route")"
contains "$ROOT/p3-noauth.err" '.pi-codex-github2/auth.json' \
  'the credential-missing fallback does not name the missing auth file'
contains "$ROOT/p3-noauth.err" 'keeping the configured static default deepseek-pi-volker' \
  'the credential-missing fallback does not announce the static default it kept'

# 4. Picker refusal -> static default + explanation.
use_fake_picker refuse
if ! pi_run p4-refuse; then fail "pi refusal fallback failed: $(cat "$ROOT/p4-refuse.err")"; fi
picker_ran p4-refuse
[[ $(cat "$CONTROLLER_ROOT/runs/p4-refuse.route") == deepseek-pi-volker ]] \
  || fail "pi changed its route although the picker refused: $(cat "$CONTROLLER_ROOT/runs/p4-refuse.route")"
contains "$ROOT/p4-refuse.err" 'the picker refused for role implementer' \
  'the pi refusal explanation line is missing'

# 5. Explicit caller PI_ROUTE wins; the picker is not consulted.
use_fake_picker od
if ! pi_run p5-explicit PI_ROUTE=deepseek-pi-volker PI_MODEL=static-model PI_THINKING=high; then
  fail "pi explicit-route launch failed: $(cat "$ROOT/p5-explicit.err")"
fi
picker_not_ran p5-explicit
contains "$ROOT/p5-explicit.argv" '--model opendesign_volker/static-model' \
  'the explicit caller route/model did not survive'

# 6. Reviewer role reaches the picker as `reviewer` (PI_RUN_MODE=review is a caller value).
use_fake_picker od
if ! pi_run p6-review PI_RUN_MODE=review; then fail "pi review-role launch failed: $(cat "$ROOT/p6-review.err")"; fi
contains "$PICK_CALL_LOG" '--role reviewer' 'the pi review launch did not ask the picker for role reviewer'

# --- codex ------------------------------------------------------------------------------
codex_run() { # codex_run <run> [env assignments...]
  local run=$1; shift
  rm -f -- "$ROOT/$run.err" "$ROOT/$run.codex.log"
  env PATH="$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" \
    CONTROLLER_OD_STATE="$ROOT/od-state.json" CTL_PICK=on \
    CODEX_LOG="$ROOT/$run.codex.log" CODEX_SQLITE_HOME="$ROOT/sqlite" \
    "$@" bash "$KIT/scripts/controller/h-codex-job.sh" "$WORKTREE" "$PROMPT" "$run" \
    > "$ROOT/$run.out" 2> "$ROOT/$run.err"
}

# 7. Real picker: default implementer policy -> luna on github2's home (volker exhausted).
use_real_picker
rm -f -- "$HOME_ROOT/.config/agctl/selection.toml" "$HOME_ROOT/.config/agctl/routes.toml"
if ! codex_run c7-real; then fail "codex real-picker launch failed: $(cat "$ROOT/c7-real.err")"; fi
[[ $(cat "$CONTROLLER_ROOT/runs/c7-real.route") == luna ]] \
  || fail "codex did not apply the picked luna route: $(cat "$CONTROLLER_ROOT/runs/c7-real.route")"
contains "$ROOT/c7-real.codex.log" "HOME=$HOME_ROOT/.codex-github2" \
  'the picked codex:github2 subscription did not use its github2 home'
contains "$ROOT/c7-real.err" 'receipt: pick role=implementer route=impl-github2-luna account=codex:github2 model=gpt-6-luna effort=xhigh' \
  'the codex picker receipt is missing or wrong'

# 8. Real picker: reviewer policy -> review-sol -> route sol with the picked model/effort.
if ! codex_run c8-sol AGENT_ROLE=reviewer; then fail "codex reviewer-picker launch failed: $(cat "$ROOT/c8-sol.err")"; fi
[[ $(cat "$CONTROLLER_ROOT/runs/c8-sol.route") == sol ]] \
  || fail "codex did not apply the picked review route: $(cat "$CONTROLLER_ROOT/runs/c8-sol.route")"
contains "$ROOT/c8-sol.codex.log" '-m gpt-6.2-sol' 'the picked review model did not reach codex argv'
contains "$ROOT/c8-sol.codex.log" 'model_reasoning_effort="medium"' 'the picked review effort did not reach codex argv'
contains "$CONTROLLER_ROOT/runs/c8-sol.done" 'EFFORT=medium' 'the done marker does not record the picked effort'
contains "$ROOT/c8-sol.err" 'receipt: pick role=reviewer route=review-sol account=codex:github2 model=gpt-6.2-sol effort=medium' \
  'the review-sol picker receipt is missing'
# The picked review-sol pair equals the configured sol route default
# (.env.controller CODEX_MODEL_SOL / CODEX_REVIEW_EFFORT, the same pair
# routes.defaults.toml states), so there is NO divergence line to announce.
not_contains "$ROOT/c8-sol.err" 'launches model' \
  'the review-sol pick matches the configured route default, so no divergence line may be printed'

# 8b. Fake picker: a review-sol pair that DOES differ from the configured default is announced.
use_fake_picker review-sol
PICK_BEHAVIOR=review-sol PICK_MODEL=other-model PICK_EFFORT=high codex_run c8b-diverge AGENT_ROLE=reviewer \
  || fail "codex reviewer-picker divergence launch failed: $(cat "$ROOT/c8b-diverge.err")"
contains "$ROOT/c8b-diverge.codex.log" '-m other-model' 'the fake review-sol pick did not reach codex argv'
contains "$ROOT/c8b-diverge.err" 'the configured route default stays gpt-6.2-sol/medium' \
  'a picked review-sol pair differing from the configured default must be announced'

# 9. Fake picker: od-eco -> pinned deepseek-volker (never the automatic `deepseek` route).
use_fake_picker od
export CODEX_HOME_DEEPSEEK_VOLKER=$HOME_ROOT/.codex-opendesign-volker
export CODEX_HOME_DEEPSEEK_GITHUB2=$HOME_ROOT/.codex-opendesign-github2
if ! codex_run c9-od; then fail "codex od-eco launch failed: $(cat "$ROOT/c9-od.err")"; fi
[[ $(cat "$CONTROLLER_ROOT/runs/c9-od.route") == deepseek-volker ]] \
  || fail "codex did not pin the picked OD account route: $(cat "$CONTROLLER_ROOT/runs/c9-od.route")"
contains "$CONTROLLER_ROOT/runs/c9-od.done" 'EFFORT=high' 'the picked od-eco effort is not recorded'

# 10. Picker refusal -> static default (luna from .env.controller) + explanation.
use_fake_picker refuse
if ! codex_run c10-refuse; then fail "codex refusal fallback failed: $(cat "$ROOT/c10-refuse.err")"; fi
[[ $(cat "$CONTROLLER_ROOT/runs/c10-refuse.route") == luna ]] \
  || fail "codex changed its route although the picker refused: $(cat "$CONTROLLER_ROOT/runs/c10-refuse.route")"
contains "$ROOT/c10-refuse.err" 'the picker refused for role implementer' 'the codex refusal explanation line is missing'

# 11. Subscription home missing -> static default + explanation.
use_fake_picker subscription-volker
rm -rf -- "$HOME_ROOT/.codex-volker"
if ! codex_run c11-noauth; then fail "codex credential-missing fallback failed: $(cat "$ROOT/c11-noauth.err")"; fi
contains "$ROOT/c11-noauth.err" 'carries no auth.json' 'the codex credential-missing fallback does not name the auth file'
[[ $(cat "$CONTROLLER_ROOT/runs/c11-noauth.route") == luna ]] \
  || fail "codex did not keep its static default when the picked home lacked auth"

# 12. Caller CODEX_ROUTE wins; the picker is not consulted.
use_fake_picker od
if ! codex_run c12-explicit CODEX_ROUTE=luna; then fail "codex explicit-route launch failed: $(cat "$ROOT/c12-explicit.err")"; fi
picker_not_ran c12-explicit

# 13. h-codex-review.sh exports its route/model/effort/home -> caller origin -> picker skipped.
use_fake_picker od
: > "$PICK_CALL_LOG"
if ! env PATH="$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" \
  CONTROLLER_OD_STATE="$ROOT/od-state.json" CTL_PICK=on CODEX_LOG="$ROOT/c13.log" \
  CODEX_SQLITE_HOME="$ROOT/sqlite" bash "$KIT/scripts/controller/h-codex-review.sh" \
  "$WORKTREE" "$PROMPT" c13-review > "$ROOT/c13-review.out" 2> "$ROOT/c13-review.err"; then
  fail "codex review launch failed: $(cat "$ROOT/c13-review.err")"
fi
picker_not_ran c13-review
[[ $(cat "$CONTROLLER_ROOT/runs/c13-review.route") == sol ]] \
  || fail "the review wrapper's explicit sol route was changed: $(cat "$CONTROLLER_ROOT/runs/c13-review.route")"

# --- claude -----------------------------------------------------------------------------
# Host-layer values (not caller) are defaults a picker may replace; put the static model in
# the host file so the picker gate opens without a caller export.
cat > "$CONTROLLER_ROOT/.env.controller.local" <<'ENV'
ANTHROPIC_MODEL=static-claude-model
CLAUDE_OD_ACCOUNT=github2
ENV
claude_run() { # claude_run <run> [env assignments...]
  local run=$1; shift
  rm -f -- "$ROOT/$run.err" "$ROOT/$run.claude.log"
  # AGENT_ROLE is the shipped .env.controller default (implementer); a caller export of the
  # claude alias (CLAUDE_JOB_ROLE/CLAUDE_JOB_EFFORT from the review shim) would conflict with
  # that default at agent_role() unless the caller also exports AGENT_ROLE -- the same contract
  # test-pi-review.sh states by unsetting it. An explicit case passes its own AGENT_ROLE.
  env PATH="$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" \
    AGENT_ROLE=implementer \
    CTL_PICK=on CLAUDE_ARGV_LOG="$ROOT/$run.claude.log" \
    "$@" bash "$KIT/scripts/controller/h-claude-job.sh" "$WORKTREE" "$PROMPT" "$run" \
    > "$ROOT/$run.out" 2> "$ROOT/$run.err"
}

# 14. Fake picker picks an opendesign account -> CLAUDE_OD_ACCOUNT + model + claude-od.
use_fake_picker od-volker
if ! claude_run cl14-od; then fail "claude opendesign-pick launch failed: $(cat "$ROOT/cl14-od.err")"; fi
picker_ran cl14-od
contains "$ROOT/cl14-od.claude.log" 'CLAUDE_OD_ACCOUNT=volker' 'the picked opendesign account did not reach claude-od'
contains "$ROOT/cl14-od.claude.log" 'ARGV=--print' 'the claude-od launcher was not invoked with the child argv'
contains "$CONTROLLER_ROOT/runs/cl14-od.route" 'account=volker' 'the route record does not carry the picked account'
contains "$CONTROLLER_ROOT/runs/cl14-od.route" 'model=picked-model' 'the route record does not carry the picked model'
contains "$ROOT/cl14-od.err" 'receipt: pick role=implementer route=od-eco account=opendesign:volker model=picked-model effort=high' \
  'the claude picker receipt is missing or wrong'

# 15. Fake picker picks a codex account (the shipped default policy's shape) -> static default + ONE line.
use_fake_picker codex
if ! claude_run cl15-codex; then fail "claude codex-pick fallback failed: $(cat "$ROOT/cl15-codex.err")"; fi
contains "$ROOT/cl15-codex.err" 'is not a Claude route' 'the claude unsupported-account explanation is missing'
contains "$CONTROLLER_ROOT/runs/cl15-codex.route" 'account=github2' 'the static host account did not survive the skipped pick'
contains "$CONTROLLER_ROOT/runs/cl15-codex.route" 'model=static-claude-model' 'the static host model did not survive the skipped pick'

# 16. Caller CLAUDE_OD_ACCOUNT wins; the picker is not consulted.
use_fake_picker od-volker
if ! claude_run cl16-explicit CLAUDE_OD_ACCOUNT=github2 ANTHROPIC_MODEL=caller-model; then
  fail "claude explicit launch failed: $(cat "$ROOT/cl16-explicit.err")"
fi
picker_not_ran cl16-explicit
contains "$CONTROLLER_ROOT/runs/cl16-explicit.route" 'model=caller-model' 'the caller ANTHROPIC_MODEL did not win'

# 17. h-claude-review.sh exports CLAUDE_JOB_ROUTE/CLAUDE_JOB_ROLE/CLAUDE_JOB_EFFORT -> picker skipped.
use_fake_picker od-volker
: > "$PICK_CALL_LOG"
if ! env PATH="$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" CTL_PICK=on \
  AGENT_ROLE=reviewer CLAUDE_ARGV_LOG="$ROOT/cl17.claude.log" \
  bash "$KIT/scripts/controller/h-claude-review.sh" "$WORKTREE" "$PROMPT" cl17 > "$ROOT/cl17.out" 2> "$ROOT/cl17.err"; then
  fail "claude review launch failed: $(cat "$ROOT/cl17.err")"
fi
picker_not_ran cl17-review
contains "$CONTROLLER_ROOT/runs/cl17.route" 'route=claude' 'the claude review route record changed'

# 18. Resume never re-picks: the session keeps the route it was launched on.
use_fake_picker od-volker
: > "$PICK_CALL_LOG"
if ! env PATH="$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" AGENT_ROLE=implementer \
  CTL_PICK=on CLAUDE_ARGV_LOG="$ROOT/cl18.claude.log" \
  bash "$KIT/scripts/controller/h-claude-job.sh" "$WORKTREE" "$PROMPT" cl18-resume --resume cli-resume-id \
  > "$ROOT/cl18.out" 2> "$ROOT/cl18.err"; then fail "claude resume launch failed: $(cat "$ROOT/cl18-resume.err")"; fi
picker_not_ran cl18-resume

pass "pi/codex/claude picker wiring: route applied, receipt, subscription coroute, credential-missing and refusal fallback, explicit-caller wins, review wrappers untouched"
