#!/usr/bin/env bash
set -uo pipefail
# Every check builds its own controller root; the caller's ambient configuration must not decide anything.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset CONTROLLER_REMOTE_GATE_HOSTS CONTROLLER_REMOTE_HOSTS_FILE CONTROLLER_REMOTE_API_CHECK CONTROLLER_REMOTE_PYTHON CONTROLLER_REMOTE_GATE_PY
unset CONTROLLER_REMOTE_GATE_WORKROOT CONTROLLER_REMOTE_GATE_PY_REF CONTROLLER_REMOTE_REPO_NAME CONTROLLER_REMOTE_SLOTS CONTROLLER_REMOTE_BUDGET_MB CONTROLLER_REMOTE_WEIGHTS_FILE
unset CONTROLLER_REMOTE_WEIGHT_MB CONTROLLER_REMOTE_SLOT_WAIT_S CONTROLLER_REMOTE_DRYRUN CONTROLLER_REMOTE_DRY_HOLD CONTROLLER_REMOTE_OUT CONTROLLER_REMOTE_WAIT_PSI
unset REMOTE_GATE_V1001_SLOTS REMOTE_GATE_V1001_BUDGET_MB REMOTE_GATE_WEIGHT_MB REMOTE_GATE_SLOT_WAIT_S REMOTE_GATE_WAIT_PSI REMOTE_GATE_DRYRUN REMOTE_GATE_DRY_HOLD REMOTE_GATE_PY
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
RG_SCRIPT=${REMOTE_GATE_SCRIPT:-$SCRIPT_DIR/../remote-gate.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-remote-gate-test.XXXXXX")
ROOT=$(cd -- "$ROOT" && pwd -P)  # the wrapper reports physical paths; compare against the same spelling
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }

mkdir -p "$ROOT/home" "$ROOT/bin" "$ROOT/controller/remote-gate-locks" "$ROOT/repo"
cat > "$ROOT/bin/api-check" <<'SH'
#!/usr/bin/env bash
echo "called $*" >> "$API_LOG"
exit "${API_RC:-0}"
SH
cat > "$ROOT/bin/api-check-alt" <<'SH'
#!/usr/bin/env bash
echo "alt $*" >> "$API_ALT_LOG"
exit 0
SH
# The remote command is the last argument; the counter file makes the slice's oom_kill value change between calls.
cat > "$ROOT/bin/fake-ssh" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "${*: -1}" >> "$SSH_LOG"
[[ ${FAKE_SSH_RC:-0} == 0 ]] || exit "$FAKE_SSH_RC"
n=$(cat "$OOM_STATE" 2>/dev/null || echo 0); n=$((n + 1)); printf '%s\n' "$n" > "$OOM_STATE"
echo $(( ${OOM_BASE:-0} + ${OOM_STEP:-0} * (n - 1) ))
SH
cat > "$ROOT/fake-remote-gate.py" <<'PY'
import json, os, subprocess, sys
a = sys.argv[1:]
open(os.environ["RG_LOG"], "a").write(json.dumps(a) + "\n")
sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
open(os.environ["RG_LOG"] + ".cwd", "w").write(os.getcwd() + "\n" + sha + "\n")
# a slot descriptor inherited by the runner would keep the slots held after this wrapper died
def target(fd):
    try:
        return os.readlink("/proc/self/fd/" + fd)
    except OSError:  # the descriptor os.listdir itself used is already closed
        return ""
leaked = [p for p in os.listdir("/proc/self/fd") if "/remote-gate-locks/" in target(p)]
open(os.environ["RG_LOG"] + ".leak", "w").write("\n".join(leaked))
barrier = os.environ.get("RG_BARRIER")
if barrier:
    # concurrency check: this runner finishes only once a second runner is up too (a sync file, not a time bound)
    open(os.path.join(barrier, str(os.getpid()) + ".up"), "w").close()
    import time
    for _ in range(6000):
        if len(os.listdir(barrier)) >= 2:
            break
        time.sleep(0.01)
    else:
        sys.exit(97)
out = a[a.index("--out-dir") + 1]
name = a[a.index("--name") + 1]
d = os.path.join(out, name)
os.makedirs(os.path.join(d, "artifacts"))
open(os.path.join(d, "job.log"), "w").write(f"checkout /x at {sha}\n")
lane = a[a.index("run") + 3]
# like the real lane.log: the lane's own output, then run-gate's verdict line for this lane last
vline = os.environ.get("FAKE_VERDICT_LINE", f"run-gate: lane '{lane}' verdict PASS; exit_code 0")
open(os.path.join(d, "lane.log"), "w").write(os.environ.get("FAKE_LANE_LOG", "lane ok\n") + vline + "\n")
open(os.path.join(d, "artifacts", "verdict-a.json"), "w").write("{}")
print(f"lane {lane} verdict collected")
sys.exit(int(os.environ.get("FAKE_RG_RC", "0")))
PY
chmod +x "$ROOT/bin/api-check" "$ROOT/bin/api-check-alt" "$ROOT/bin/fake-ssh"
python3 - "$ROOT/controller/hosts.local.json" "$ROOT/bin" <<'PY'
import json, pathlib, sys
b = pathlib.Path(sys.argv[2])
row = {"ssh": [str(b / "fake-ssh"), "gate-a"], "api_check": [str(b / "api-check"), "gate-a"],
       "guard": "test $(hostname -s) = gate-a-marker"}
pathlib.Path(sys.argv[1]).write_text(json.dumps({"hosts": {"gate-a": row, "acceptance-b": row}}))
PY

git -C "$ROOT/repo" init -q -b main
git -C "$ROOT/repo" config user.email test@example.invalid
git -C "$ROOT/repo" config user.name test
mkdir -p "$ROOT/repo/proj" "$ROOT/repo/scripts/netcup/runner"
cat > "$ROOT/repo/proj/run-gate.toml" <<'TOML'
[lanes.small]
resources = { memory = "500m" }
[lanes.big]
resources = { memory = "3g" }
[lanes.bounded]
resources = { memory = "3g" }
[lanes.plain]
kind = "command"
[lanes.r2-camp]
kind = "command"
[lanes.measured]
kind = "command"
TOML
cp "$ROOT/fake-remote-gate.py" "$ROOT/repo/scripts/netcup/runner/remote-gate.py"
git -C "$ROOT/repo" add -A
git -C "$ROOT/repo" commit -q -m first
SHA=$(git -C "$ROOT/repo" rev-parse HEAD)
git -C "$ROOT/repo" branch topic
printf 'x\n' > "$ROOT/repo/second"; git -C "$ROOT/repo" add second; git -C "$ROOT/repo" commit -q -m second
printf '# comment\nproj:measured\t800\nproj:bounded\t100\n' > "$ROOT/controller/remote-gate-weights.tsv"

export API_LOG=$ROOT/api.log API_ALT_LOG=$ROOT/api-alt.log SSH_LOG=$ROOT/ssh.log RG_LOG=$ROOT/rg.log OOM_STATE=$ROOT/oom.state
export PATH="$ROOT/bin:$PATH" HOME="$ROOT/home" CONTROLLER_HOME="$ROOT/controller" CONTROLLER_REPO="$ROOT/repo"
export CONTROLLER_REMOTE_GATE_HOSTS=gate-a CONTROLLER_REMOTE_GATE_PY="$ROOT/fake-remote-gate.py"
export CONTROLLER_REMOTE_SLOTS=4 CONTROLLER_REMOTE_BUDGET_MB=4096
reset_logs() { rm -f -- "$API_LOG" "$API_ALT_LOG" "$SSH_LOG" "$RG_LOG" "$RG_LOG.cwd" "$OOM_STATE"; rm -rf -- "$ROOT/controller/remote-gates" "$ROOT/controller/logs"; mkdir -p "$ROOT/controller/logs"; }
rg() { "$RG_SCRIPT" "$@"; }

# --- happy path: identity first, commit-pinned throwaway worktree, binding line, verdict copies, worktree removed
reset_logs
rg gate-a proj small topic > "$ROOT/ok.out" 2> "$ROOT/ok.err" || { cat "$ROOT/ok.err" >&2; fail 'happy path failed'; }
# Operator decision 2026-12-10: normal operation does NOT call the provider API (an outage must not
# block a host that SSH reaches and whose on-host guard passes). The opt-in path is tested below.
[[ ! -e $API_LOG ]] || fail 'the provider identity API was called with the switch off'
contains "$ROOT/ok.err" "slots [1] of 4 (weight 500 MiB, unit 1024), commit $SHA, proj:small" 'admission line names slots, weight and the resolved commit'
[[ $(sed -n 2p "$RG_LOG.cwd") == "$SHA" ]] || fail 'remote-gate.py ran in a worktree that is not the requested commit'
[[ $(sed -n 1p "$RG_LOG.cwd") == "$ROOT/controller/remote-gate-work/"* ]] || fail 'throwaway worktree must live under the controller home, not in the repo'
[[ $(git -C "$ROOT/repo" worktree list | wc -l) == 1 ]] || fail 'throwaway worktree was not removed'
[[ ! -s $RG_LOG.leak ]] || fail 'the runner inherited a slot lock descriptor'
contains "$RG_LOG" '"--hosts-file", "'"$ROOT"'/controller/hosts.local.json"' 'the host table is passed to remote-gate.py'
contains "$RG_LOG" '"--project-dir", "proj"' 'project dir is forwarded'
contains "$RG_LOG" '"--wait-psi", "120"' 'default PSI wait is forwarded'
contains "$RG_LOG" '"--repo", "vbpub"' 'the runner repo name defaults to vbpub, not to the checkout directory name'
not_contains "$ROOT/ok.err" 'WARNING' 'a clean environment prints no migration warning'
not_contains "$RG_LOG" '"--base"' 'no base unless requested'
final=$(sed -n 's/^log: *//p' "$ROOT/ok.out")
[[ -f $final && $final == "$ROOT/controller/logs/"* ]] || fail 'final log must be written under CONTROLLER_LOGS_DIR'
contains "$final" "run-gate.commit=$SHA" 'binding line names the full commit'
contains "$ROOT/ok.out" "verdict:  run-gate: lane 'small' verdict PASS" 'verdict line is printed'
contains "$ROOT/ok.out" 'verdicts: 1 JSON file(s)' 'verdict JSON files are counted'
[[ $(find "$ROOT/controller/logs" -name '*.verdict-1.json' | wc -l) == 1 ]] || fail 'verdict JSON was not copied next to the log'
[[ $(grep -cF 'dev-gates.slice/memory.events' "$SSH_LOG") == 2 ]] || fail 'the host is contacted exactly twice (OOM counter before and after) by this wrapper'
contains "$SSH_LOG" 'GUARD-FAIL' 'host probes carry the remote guard'
contains "$SSH_LOG" 'gate-a-marker' 'host probes carry the guard text from the host table'
contains "$SSH_LOG" 'dev-gates.slice/memory.events' 'host probe reads the gate slice OOM counter'

# --- the origin of the runner: snapshot from a reference, never from the working tree
reset_logs
CONTROLLER_REMOTE_GATE_PY='' CONTROLLER_REMOTE_GATE_PY_REF=HEAD rg gate-a proj small "$SHA" > /dev/null 2>&1 || fail 'runner snapshot from a ref failed'
[[ -f $ROOT/controller/tools/remote-gate-main.py ]] || fail 'runner snapshot missing'
reset_logs
if CONTROLLER_REMOTE_GATE_PY='' CONTROLLER_REMOTE_GATE_PY_REF=no-such-ref rg gate-a proj small "$SHA" > /dev/null 2>&1; then fail 'a runner ref that does not resolve was accepted'; else rc=$?; [[ $rc == 3 ]] || fail "unreadable runner ref exit was $rc, expected 3"; fi
[[ ! -e $RG_LOG ]] || fail 'a runner ran although its source ref was unreadable'
[[ $(find "$ROOT/controller/tools" -mindepth 1 ! -name remote-gate-main.py | wc -l) == 0 ]] || fail 'a failed snapshot left a temporary file behind'
# The snapshot is written to a private temporary file and renamed: a stale fixed-name file is never touched or reused.
reset_logs
rm -rf -- "$ROOT/controller/tools"; mkdir -p "$ROOT/controller/tools"
printf 'STALE-SENTINEL\n' > "$ROOT/controller/tools/remote-gate-main.py.new"
CONTROLLER_REMOTE_GATE_PY='' CONTROLLER_REMOTE_GATE_PY_REF=HEAD rg gate-a proj small "$SHA" > /dev/null 2>&1 || fail 'runner snapshot beside a stale fixed-name file failed'
[[ $(cat "$ROOT/controller/tools/remote-gate-main.py.new") == STALE-SENTINEL ]] || fail 'the snapshot must not use a fixed temporary name'
cmp -s "$ROOT/controller/tools/remote-gate-main.py" <(git -C "$ROOT/repo" show HEAD:scripts/netcup/runner/remote-gate.py) || fail 'the runner snapshot differs from the reference'
[[ $(find "$ROOT/controller/tools" -mindepth 1 ! -name remote-gate-main.py ! -name remote-gate-main.py.new | wc -l) == 0 ]] || fail 'a successful snapshot left a temporary file behind'
# Two runs at once (each runner waits for the other through sync files): both succeed and the snapshot is whole.
reset_logs
rm -rf -- "$ROOT/controller/tools" "$ROOT/barrier"; mkdir -p "$ROOT/barrier"
for lane in small plain; do
  ( RG_BARRIER=$ROOT/barrier CONTROLLER_REMOTE_GATE_PY='' CONTROLLER_REMOTE_GATE_PY_REF=HEAD rg gate-a proj "$lane" "$SHA" > "$ROOT/conc-$lane.out" 2>&1; echo $? > "$ROOT/conc-$lane.rc" ) &
done
wait
for lane in small plain; do [[ $(cat "$ROOT/conc-$lane.rc") == 0 ]] || { cat "$ROOT/conc-$lane.out" >&2; fail "concurrent run of lane $lane failed"; }; done
cmp -s "$ROOT/controller/tools/remote-gate-main.py" <(git -C "$ROOT/repo" show HEAD:scripts/netcup/runner/remote-gate.py) || fail 'concurrent runs left a damaged runner snapshot'
[[ $(find "$ROOT/controller/tools" -mindepth 1 ! -name remote-gate-main.py | wc -l) == 0 ]] || fail 'concurrent runs left a temporary file behind'

# --- refusals happen before the host is contacted
reset_logs
if rg gate-a proj small "$SHA" extra > /dev/null 2>&1; then fail 'a stray argument was accepted'; fi
for bad in '/abs' '../up' 'a/../b'; do
  if rg gate-a "$bad" small "$SHA" > /dev/null 2>&1; then fail "project dir $bad was accepted"; fi
done
if rg gate-a proj 'bad lane' "$SHA" > /dev/null 2>&1; then fail 'invalid lane name was accepted'; fi
if rg gate-a proj small no-such-ref > "$ROOT/noref.out" 2>&1; then fail 'unresolvable ref was accepted'; fi
contains "$ROOT/noref.out" "cannot resolve 'no-such-ref'" 'unresolvable ref is named'
if rg gate-a proj small "$SHA" --base no-such-base > "$ROOT/nobase.out" 2>&1; then fail 'unresolvable --base was accepted'; fi
contains "$ROOT/nobase.out" "--base 'no-such-base' does not resolve" 'unresolvable --base is named'
if CONTROLLER_REMOTE_GATE_HOSTS=acceptance-b rg gate-a proj small "$SHA" > "$ROOT/notallowed.out" 2>&1; then fail 'a host outside CONTROLLER_REMOTE_GATE_HOSTS was accepted'; fi
contains "$ROOT/notallowed.out" 'not in CONTROLLER_REMOTE_GATE_HOSTS' 'allow-list refusal is explained'
if CONTROLLER_REMOTE_GATE_HOSTS='' rg gate-a proj small "$SHA" > /dev/null 2>&1; then fail 'an unset allow-list accepted a host'; fi
[[ ! -e $API_LOG && ! -e $SSH_LOG && ! -e $RG_LOG ]] || fail 'a refused call contacted the identity check, the host or the runner'
# Limit refusals come after the identity check but still before the host or the runner.
if CONTROLLER_REMOTE_SLOTS=9 rg gate-a proj small "$SHA" > /dev/null 2>&1; then fail 'more than 8 slots accepted'; fi
if CONTROLLER_REMOTE_SLOT_WAIT_S=soon rg gate-a proj small "$SHA" > /dev/null 2>&1; then fail 'a non-numeric slot wait was accepted'; fi
if CONTROLLER_REMOTE_BUDGET_MB=2 rg gate-a proj small "$SHA" > /dev/null 2>&1; then fail 'a budget below one MiB per slot was accepted'; fi
[[ ! -e $SSH_LOG && ! -e $RG_LOG ]] || fail 'a refused limit reached the host or the runner'

# --- identity, OPT-IN: the switch turns the provider control-panel call on
reset_logs
CONTROLLER_HOST_API_CHECK_REQUIRED=on rg gate-a proj small "$SHA" > /dev/null 2>&1 || fail 'run with the identity check enabled failed'
contains "$API_LOG" 'called gate-a' 'CONTROLLER_HOST_API_CHECK_REQUIRED=on runs the host-table identity command with the alias'
# an operator's boolean vocabulary: every accepted spelling turns it on, `0`/`false`/`no`/`off` off
for spelling in 1 true yes on TRUE; do
  reset_logs
  CONTROLLER_HOST_API_CHECK_REQUIRED=$spelling rg gate-a proj small "$SHA" > /dev/null 2>&1 || fail "switch value $spelling was refused or failed"
  contains "$API_LOG" 'called gate-a' "switch value $spelling enables the provider check"
done
for spelling in 0 false no off; do
  reset_logs
  CONTROLLER_HOST_API_CHECK_REQUIRED=$spelling rg gate-a proj small "$SHA" > /dev/null 2>&1 || fail "switch value $spelling failed"
  [[ ! -e $API_LOG ]] || fail "switch value $spelling must DISABLE the provider check (a bare non-empty test enables it)"
done
# any other value refuses before the host or the runner is touched
reset_logs
if CONTROLLER_HOST_API_CHECK_REQUIRED=maybe rg gate-a proj small "$SHA" > "$ROOT/flagbad.out" 2>&1; then fail 'a non-boolean switch value was accepted'; fi
contains "$ROOT/flagbad.out" 'is not a boolean' 'a non-boolean switch value is named'
[[ ! -e $API_LOG && ! -e $SSH_LOG && ! -e $RG_LOG ]] || fail 'a refused switch value reached the provider, the host or the runner'

# --- identity, OPT-IN: a failing check refuses with exit 3 and nothing else runs
reset_logs
if CONTROLLER_HOST_API_CHECK_REQUIRED=on API_RC=1 rg gate-a proj small "$SHA" > "$ROOT/idfail.out" 2>&1; then fail 'failed provider identity was accepted'; else rc=$?; [[ $rc == 3 ]] || fail "identity failure exit was $rc, expected 3"; fi
contains "$ROOT/idfail.out" 'identity check for gate-a FAILED' 'identity refusal is explained'
[[ ! -e $SSH_LOG && ! -e $RG_LOG ]] || fail 'host or runner reached after a failed identity check'
# ... and with the switch off the same broken command cannot block a host the guard protects
reset_logs
API_RC=1 rg gate-a proj small "$SHA" > /dev/null 2>&1 || fail 'a provider outage blocked a gate although the switch is off'
[[ ! -e $API_LOG ]] || fail 'the provider command ran although the switch is off'
contains "$SSH_LOG" 'gate-a-marker' 'the on-host guard still ran on the switch-off path'
reset_logs
if CONTROLLER_REMOTE_GATE_HOSTS=ghost rg ghost proj small "$SHA" > /dev/null 2>&1; then fail 'an alias missing from the host table was accepted'; else rc=$?; [[ $rc == 3 ]] || fail "unknown alias exit was $rc, expected 3"; fi
# the override only SELECTS which check runs; it does not enable one by itself
reset_logs
CONTROLLER_HOST_API_CHECK_REQUIRED=on CONTROLLER_REMOTE_API_CHECK="$ROOT/bin/api-check-alt" rg gate-a proj small "$SHA" > /dev/null 2>&1 || fail 'run with the identity-check override failed'
contains "$API_ALT_LOG" 'alt gate-a' 'CONTROLLER_REMOTE_API_CHECK replaces the host-table check'
[[ ! -e $API_LOG ]] || fail 'host-table identity check ran although an override is configured'
reset_logs
CONTROLLER_REMOTE_API_CHECK="$ROOT/bin/api-check-alt" rg gate-a proj small "$SHA" > /dev/null 2>&1 || fail 'run with an override but the switch off failed'
[[ ! -e $API_ALT_LOG ]] || fail 'the override ran although the switch is off (it selects the command, it does not enable the check)'

# --- pass-through of --base and extra run-gate arguments
reset_logs
rg gate-a proj small "$SHA" --base "$SHA" -- --jobs 3 > /dev/null 2>&1 || fail 'run with --base and extras failed'
contains "$RG_LOG" '"--base", "'"$SHA"'"' '--base reaches remote-gate.py'
contains "$RG_LOG" '"--", "--jobs", "3"' 'extra run-gate arguments are forwarded after --'
# the old spelling `-- --base <ref>` reaches the same effect: the base is bundled (remote-gate.py --base) and not sent twice
for spelling in '--base' '--base='; do
  reset_logs
  if [[ $spelling == --base ]]; then rg gate-a proj small "$SHA" -- --base "$SHA" --jobs 3 > /dev/null 2>&1 || fail 'run with pass-through --base failed'
  else rg gate-a proj small "$SHA" -- "--base=$SHA" --jobs 3 > /dev/null 2>&1 || fail 'run with pass-through --base= failed'; fi
  contains "$RG_LOG" '"--base", "'"$SHA"'"' "pass-through $spelling reaches remote-gate.py as its --base option"
  contains "$RG_LOG" '"--", "--jobs", "3"' "pass-through $spelling leaves the other extra arguments in place"
  [[ $(grep -o -- '--base' "$RG_LOG" | wc -l) == 1 ]] || fail "pass-through $spelling must not forward --base to run-gate as well"
done
reset_logs
if rg gate-a proj small "$SHA" --base "$SHA" -- --base "$SHA" > /dev/null 2>&1; then fail 'a base given as option and as pass-through was accepted'; fi
if rg gate-a proj small "$SHA" -- --base > /dev/null 2>&1; then fail 'a pass-through --base without a ref was accepted'; fi
[[ ! -e $RG_LOG ]] || fail 'a refused --base reached the runner'
# --- RG-298: --collect-store / --store-max-mib reach remote-gate.py run as separate argv words, before `--`
reset_logs
if rg gate-a proj small "$SHA" --collect-store 'proj/.run-gate/store a' > /dev/null 2>&1; then fail 'a --collect-store path with a space was accepted'; fi
[[ ! -e $RG_LOG ]] || fail 'a refused --collect-store reached the runner'
reset_logs
rg gate-a proj small "$SHA" --collect-store proj/.run-gate/s1 --base "$SHA" --collect-store proj/.run-gate/s2 --store-max-mib 64 -- --jobs 3 > /dev/null 2>&1 || fail 'run with store options failed'
contains "$RG_LOG" '"--collect-store", "proj/.run-gate/s1", "--collect-store", "proj/.run-gate/s2", "--store-max-mib", "64"' 'store options are forwarded as one argv word each'
contains "$RG_LOG" '"--base", "'"$SHA"'"' '--base still reaches remote-gate.py beside the store options'
contains "$RG_LOG" '"--", "--jobs", "3"' 'extra run-gate arguments stay after --'
python3 - "$RG_LOG" <<'PY' || fail 'the store options were not placed before the run-gate pass-through'
import json, sys
a = json.loads(open(sys.argv[1]).read().splitlines()[-1])
sep = a.index("--")
assert all(a.index(x) < sep for x in ("--collect-store", "--store-max-mib")), a
PY
reset_logs
mkdir -p "$ROOT/seed-src" "$ROOT/seed-cwd"
ln -sfn ../seed-src "$ROOT/seed-cwd/rel-seed"
( cd "$ROOT/seed-cwd" && rg gate-a proj small "$SHA" --seed-store rel-seed=proj/.run-gate/s1 > /dev/null 2>&1 ) || fail 'run with --seed-store failed'
contains "$RG_LOG" '"--seed-store", "'"$ROOT"'/seed-src=proj/.run-gate/s1"' '--seed-store reaches the runner with its local side made absolute'
reset_logs
for bad in "$ROOT/missing=x/y" "$ROOT/seed-src" "$ROOT/seed-src=/abs" "$ROOT/seed-src=../x" "$ROOT/seed-src=a=b" "=x" "$ROOT/seed-src=.git" "$ROOT/seed-src=a/.git/hooks"; do
  if rg gate-a proj small "$SHA" --seed-store "$bad" > /dev/null 2>&1; then fail "--seed-store '$bad' was accepted"; fi
done
[[ ! -e $RG_LOG ]] || fail 'a refused --seed-store reached the runner'
reset_logs
rg gate-a proj small "$SHA" > /dev/null 2>&1 || fail 'a run without store options failed'
not_contains "$RG_LOG" 'collect-store' 'no store option unless requested'
not_contains "$RG_LOG" 'seed-store' 'no seed unless requested'
not_contains "$RG_LOG" 'store-max-mib' 'no store bound unless requested'
reset_logs
for bad in /abs/store ../x a/../../x 'a b' 'a;b' '' .git a/.git/hooks; do
  if rg gate-a proj small "$SHA" --collect-store "$bad" > /dev/null 2>&1; then fail "--collect-store '$bad' was accepted"; fi
done
for bad in 0 -1 abc 1.5 '' 99999999; do
  if rg gate-a proj small "$SHA" --store-max-mib "$bad" > /dev/null 2>&1; then fail "--store-max-mib '$bad' was accepted"; fi
done
if rg gate-a proj small "$SHA" --collect-store > /dev/null 2>&1; then fail '--collect-store without a value was accepted'; fi
if rg gate-a proj small "$SHA" --store-max-mib 5 --store-max-mib 6 > /dev/null 2>&1; then fail '--store-max-mib given twice was accepted'; fi
[[ ! -e $RG_LOG ]] || fail 'a refused store option reached the runner'
reset_logs
CONTROLLER_REMOTE_REPO_NAME=named-repo rg gate-a proj small "$SHA" > /dev/null 2>&1 || fail 'run with a configured repo name failed'
contains "$RG_LOG" '"--repo", "named-repo"' 'a configured repo name is forwarded'

# --- admission weight: declared memory, measured peak, class default; dry run sends nothing
dry() { rm -f -- "$SSH_LOG" "$RG_LOG"; CONTROLLER_REMOTE_DRYRUN=1 rg gate-a proj "$1" "$SHA" 2>&1 >/dev/null | grep '^remote-gate.sh: gate-a slots'; }
[[ $(dry big) == *'slots [1 2 3] of 4 (weight 3072 MiB, unit 1024)'* ]] || fail 'declared 3g must take three 1 GiB slots'
[[ $(dry plain) == *'slots [1] of 4 (weight 1024 MiB, unit 1024)'* ]] || fail 'an unknown ordinary lane takes one slot'
[[ $(dry r2-camp) == *'slots [1 2] of 4 (weight 2048 MiB, unit 1024)'* ]] || fail 'an unknown R2-class lane takes two slots'
[[ $(dry measured) == *'(weight 920 MiB, unit 1024)'* ]] || fail 'a measured peak carries 15 percent headroom'
[[ $(dry bounded) == *'(weight 115 MiB, unit 1024)'* ]] || fail 'the smaller of declared and measured weight wins'
[[ ! -e $SSH_LOG && ! -e $RG_LOG ]] || fail 'a dry run contacted the host or the runner'
# a weights file that exists but cannot be read warns; a missing one is the documented silent fallback
mkdir -p "$ROOT/weights-dir"
CONTROLLER_REMOTE_WEIGHTS_FILE=$ROOT/weights-dir CONTROLLER_REMOTE_DRYRUN=1 rg gate-a proj plain "$SHA" > /dev/null 2> "$ROOT/wunread.err" || fail 'an unreadable weights file must not stop the run'
contains "$ROOT/wunread.err" "WARNING: weights file $ROOT/weights-dir exists but cannot be read" 'an unreadable weights file warns'
contains "$ROOT/wunread.err" 'slots [1] of 4 (weight 1024 MiB' 'an unreadable weights file falls back to the class weight'
CONTROLLER_REMOTE_WEIGHTS_FILE=$ROOT/no-such-weights CONTROLLER_REMOTE_DRYRUN=1 rg gate-a proj plain "$SHA" > /dev/null 2> "$ROOT/wmissing.err" || fail 'a missing weights file must not stop the run'
not_contains "$ROOT/wmissing.err" 'WARNING' 'a missing weights file is a silent fallback'
contains "$ROOT/wmissing.err" 'slots [1] of 4 (weight 1024 MiB' 'a missing weights file falls back to the class weight'
# the program-directory tool's env names are not mapped: every one that is set names its replacement
for pair in REMOTE_GATE_V1001_SLOTS:CONTROLLER_REMOTE_SLOTS REMOTE_GATE_V1001_BUDGET_MB:CONTROLLER_REMOTE_BUDGET_MB \
            REMOTE_GATE_WEIGHT_MB:CONTROLLER_REMOTE_WEIGHT_MB REMOTE_GATE_SLOT_WAIT_S:CONTROLLER_REMOTE_SLOT_WAIT_S \
            REMOTE_GATE_WAIT_PSI:CONTROLLER_REMOTE_WAIT_PSI REMOTE_GATE_DRYRUN:CONTROLLER_REMOTE_DRYRUN \
            REMOTE_GATE_PY:CONTROLLER_REMOTE_PYTHON REMOTE_GATE_DRY_HOLD:CONTROLLER_REMOTE_DRY_HOLD; do
  env "${pair%%:*}=7" CONTROLLER_REMOTE_DRYRUN=1 "$RG_SCRIPT" gate-a proj small "$SHA" > /dev/null 2> "$ROOT/oldenv.err" || fail "run with the old name ${pair%%:*} failed"
  contains "$ROOT/oldenv.err" "WARNING: ${pair%%:*} is set but not read here (not mapped); use ${pair#*:}" "the old name ${pair%%:*} is named in a warning"
  [[ $(grep -c WARNING "$ROOT/oldenv.err") == 1 ]] || fail "the old name ${pair%%:*} must produce exactly one warning line"
done
[[ $(CONTROLLER_REMOTE_WEIGHT_MB=2500 CONTROLLER_REMOTE_DRYRUN=1 rg gate-a proj small "$SHA" 2>&1 >/dev/null | grep -c 'slots \[1 2 3\] of 4 (weight 2500 MiB') == 1 ]] || fail 'a forced weight must be rounded up to whole slots'

# --- slot contention: partial holders are refused with exit 75, a single free slot is enough for a small lane
lockdir=$ROOT/controller/remote-gate-locks
held_fds=()
for i in 1 2 3; do exec {slot_fd}>"$lockdir/gate-a.slot$i"; held_fds+=("$slot_fd"); flock -n "$slot_fd" || fail "test could not hold slot $i"; done
if CONTROLLER_REMOTE_SLOT_WAIT_S=0 CONTROLLER_REMOTE_DRYRUN=1 rg gate-a proj big "$SHA" > "$ROOT/busy.out" 2>&1; then fail 'a 3-slot lane was admitted with one free slot'; else rc=$?; [[ $rc == 75 ]] || fail "busy exit was $rc, expected 75"; fi
contains "$ROOT/busy.out" 'slots not free after 0s' 'busy refusal is explained'
CONTROLLER_REMOTE_SLOT_WAIT_S=0 CONTROLLER_REMOTE_DRYRUN=1 rg gate-a proj small "$SHA" > "$ROOT/free4.out" 2>&1 || fail 'a 1-slot lane was refused with a slot free'
contains "$ROOT/free4.out" 'slots [4] of 4' 'the free slot is the one acquired'
for slot_fd in "${held_fds[@]}"; do eval "exec $slot_fd>&-"; done

# --- an OOM kill inside the host slice is INCONCLUSIVE-OOM (76), never a lane FAIL; a plain failure keeps its code
reset_logs
OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/oom.out" 2>&1; rc=$?
[[ $rc == 76 ]] || fail "an OOM-killed failed lane exited $rc, expected 76"
contains "$ROOT/oom.out" 'INCONCLUSIVE-OOM' 'OOM verdict is printed'
contains "$ROOT/oom.out" 'slice_oom_kill_delta=2' 'the measured delta is reported'
reset_logs
OOM_STEP=0 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/plainfail.out" 2>&1; rc=$?
[[ $rc == 1 ]] || fail "a plain failed lane exited $rc, expected 1"
not_contains "$ROOT/plainfail.out" 'INCONCLUSIVE-OOM' 'no OOM verdict without an OOM'
reset_logs
OOM_STEP=2 FAKE_RG_RC=0 rg gate-a proj small "$SHA" > "$ROOT/oompass.out" 2>&1 || fail 'a passing lane must stay a pass even when neighbours were OOM-killed'
reset_logs
FAKE_SSH_RC=1 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/nossh.out" 2>&1; rc=$?
[[ $rc == 1 ]] || fail "an unreadable OOM counter must not invent an OOM verdict (exit $rc)"
contains "$ROOT/nossh.out" 'slice_oom_kill_delta=-1' 'an unreadable counter is reported as -1'
# --- classification evidence is runner- or run-gate-written only. The lane's own output (test stderr lands in lane.log)
# may print OOM words or a verdict word anywhere; it never decides. Failure messages here must not contain those words
# themselves, or a failing check would be read as one.
FAIL_LINE="run-gate: lane 'small' verdict FAIL; exit_code 1"
# real shape: run-gate exits 4, its verdict line carries the killed lane child's exit_code 137
BUDGET_LINE="run-gate: lane 'small' verdict BUDGET_EXCEEDED; exit_code 137"
NOISE=$'task killed: OOMKilled\nbash: line 1: 4242 Killed\nexit 137\nexit_code 137\noom-kill\n  run-gate: lane \'small\' verdict BUDGET_EXCEEDED; exit_code 4\nexpected verdict BUDGET_EXCEEDED\n'
reset_logs
FAKE_VERDICT_LINE=$FAIL_LINE FAKE_LANE_LOG=$NOISE OOM_STEP=0 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/noise.out" 2>&1; rc=$?
[[ $rc == 1 ]] || fail "lane output quoting kill and verdict words, no slice delta, verdict FAIL exited $rc, expected 1"
not_contains "$ROOT/noise.out" 'INCONCLUSIVE-OOM' 'lane output alone is no OOM evidence'
contains "$ROOT/noise.out" "verdict:  $FAIL_LINE" 'the anchored run-gate line is the reported verdict'
reset_logs
FAKE_VERDICT_LINE=$FAIL_LINE FAKE_LANE_LOG=$NOISE OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/noiseoom.out" 2>&1; rc=$?
[[ $rc == 76 ]] || fail "a quoted budget word in lane output must not hide a real slice delta (exit $rc, expected 76)"
contains "$ROOT/noiseoom.out" 'INCONCLUSIVE-OOM' 'a real slice delta with a FAIL verdict stays INCONCLUSIVE-OOM'
reset_logs
FAKE_VERDICT_LINE="run-gate: lane 'other' verdict BUDGET_EXCEEDED; exit_code 4" OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/otherlane.out" 2>&1; rc=$?
[[ $rc == 76 ]] || fail "a budget line for another lane must not count for this one (exit $rc, expected 76)"
reset_logs
FAKE_VERDICT_LINE="run-gate: lane 'small' verdict FAIL; exit_code 1; reason a test expected BUDGET_EXCEEDED" OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/reasonword.out" 2>&1; rc=$?
[[ $rc == 76 ]] || fail "a budget word inside a FAIL line's reason is not a budget verdict (exit $rc, expected 76)"
reset_logs
FAKE_VERDICT_LINE="note: run-gate: lane 'small' verdict BUDGET_EXCEEDED; exit_code 4" OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/unanchored.out" 2>&1; rc=$?
[[ $rc == 76 ]] || fail "a verdict line not at the line start is not run-gate's (exit $rc, expected 76)"
# a run-gate budget kill (its exit 4) is a budget verdict, not an OOM: its anchored line wins over the delta
reset_logs
FAKE_VERDICT_LINE=$BUDGET_LINE FAKE_LANE_LOG=$NOISE OOM_STEP=0 FAKE_RG_RC=4 rg gate-a proj small "$SHA" > "$ROOT/budget.out" 2>&1; rc=$?
[[ $rc == 4 ]] || fail "a budget verdict exited $rc, expected run-gate's own 4"
not_contains "$ROOT/budget.out" 'INCONCLUSIVE-OOM' 'a budget verdict is not an OOM verdict'
contains "$ROOT/budget.out" "verdict:  $BUDGET_LINE" 'the budget verdict line is reported'
reset_logs
FAKE_VERDICT_LINE=$BUDGET_LINE OOM_STEP=2 FAKE_RG_RC=4 rg gate-a proj small "$SHA" > "$ROOT/budgetoom.out" 2>&1; rc=$?
[[ $rc == 4 ]] || fail "a budget verdict with a slice delta exited $rc, expected 4 (the verdict line wins)"
not_contains "$ROOT/budgetoom.out" 'INCONCLUSIVE-OOM' 'the budget verdict beats the slice delta'
reset_logs
FAKE_VERDICT_LINE=$FAIL_LINE OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/realoom.out" 2>&1; rc=$?
[[ $rc == 76 ]] || fail "a real slice delta (2) with verdict FAIL exited $rc, expected 76"
contains "$ROOT/realoom.out" 'INCONCLUSIVE-OOM' 'a real slice delta stays INCONCLUSIVE-OOM'
reset_logs
FAKE_RG_RC=75 rg gate-a proj small "$SHA" > /dev/null 2>&1; rc=$?
[[ $rc == 75 ]] || fail "the runner's PSI refusal (75) must pass through, got $rc"

# --- no controller-local literal ships in the tool
! grep -nE '/home/vscode|/workspaces/|vbpub-release-program|[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+' "$RG_SCRIPT" || fail 'remote-gate.sh carries a controller-local literal'

# CONTROLLER_REMOTE_GATE_WORKROOT: an override with a space moves the worktree; a relative one is made absolute; both are removed afterwards
reset_logs
mkdir -p "$ROOT/work root"
CONTROLLER_REMOTE_GATE_WORKROOT="$ROOT/work root/abs" rg gate-a proj small topic > /dev/null 2> "$ROOT/wr1.err" || { cat "$ROOT/wr1.err" >&2; fail 'workroot override (absolute, with a space) failed'; }
[[ $(sed -n 1p "$RG_LOG.cwd") == "$ROOT/work root/abs/"* ]] || fail 'the workroot override was not used'
[[ $(git -C "$ROOT/repo" worktree list | wc -l) == 1 ]] || fail 'override worktree was not removed'
reset_logs
( cd "$ROOT" && CONTROLLER_REMOTE_GATE_WORKROOT="rel-root" rg gate-a proj small topic > /dev/null 2> "$ROOT/wr2.err" ) || { cat "$ROOT/wr2.err" >&2; fail 'workroot override (relative) failed'; }
[[ $(sed -n 1p "$RG_LOG.cwd") == "$ROOT/rel-root/"* ]] || fail 'a relative workroot must resolve against the invocation directory'
[[ $(git -C "$ROOT/repo" worktree list | wc -l) == 1 ]] || fail 'relative-override worktree was not removed'

echo 'PASS remote-gate wrapper'
