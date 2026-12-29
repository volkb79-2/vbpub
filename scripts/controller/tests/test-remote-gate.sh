#!/usr/bin/env bash
set -uo pipefail
# Every check builds its own controller root; the caller's ambient configuration must not decide anything.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset CONTROLLER_REMOTE_GATE_HOSTS CONTROLLER_REMOTE_HOSTS_FILE CONTROLLER_REMOTE_API_CHECK CONTROLLER_REMOTE_PYTHON CONTROLLER_REMOTE_GATE_PY
unset CONTROLLER_REMOTE_GATE_WORKROOT CONTROLLER_REMOTE_GATE_PY_REF CONTROLLER_REMOTE_REPO_NAME CONTROLLER_REMOTE_SLOTS CONTROLLER_REMOTE_BUDGET_MB CONTROLLER_REMOTE_WEIGHTS_FILE
unset CONTROLLER_REMOTE_CPUS CONTROLLER_REMOTE_HEARTBEAT_S CONTROLLER_REMOTE_HEARTBEAT_STALL_READS CONTROLLER_REMOTE_HEARTBEAT_MAX_READS
unset CONTROLLER_REMOTE_WEIGHT_MB CONTROLLER_REMOTE_SLOT_WAIT_S CONTROLLER_REMOTE_DRYRUN CONTROLLER_REMOTE_DRY_HOLD CONTROLLER_REMOTE_OUT CONTROLLER_REMOTE_WAIT_PSI
unset REMOTE_GATE_V1001_SLOTS REMOTE_GATE_V1001_BUDGET_MB REMOTE_GATE_WEIGHT_MB REMOTE_GATE_SLOT_WAIT_S REMOTE_GATE_WAIT_PSI REMOTE_GATE_DRYRUN REMOTE_GATE_DRY_HOLD REMOTE_GATE_PY
unset FAKE_RESULT_JSON FAKE_LANE_LOG_ABSENT
CHECK_ONLY=${REMOTE_GATE_CHECK_ONLY:-}
unset REMOTE_GATE_CHECK_ONLY
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# The throwaway kit copied below (and the reverted wrapper witness) has no agctl/src beside
# it; the typed controller config (TOML source, default since Step 6) resolves the checkout
# source through AGCTL_SRC, the same seam a copied kit elsewhere in this suite uses.
AGCTL_SRC=$(cd -- "$SCRIPT_DIR/../../../agctl/src" && pwd -P)
export AGCTL_SRC
RG_SCRIPT=${REMOTE_GATE_SCRIPT:-$SCRIPT_DIR/../remote-gate.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-remote-gate-test.XXXXXX")
ROOT=$(cd -- "$ROOT" && pwd -P)  # the wrapper reports physical paths; compare against the same spelling
cleanup() { : > "$ROOT/release1" 2>/dev/null; [[ -z ${first_pid:-} ]] || kill "$first_pid" 2>/dev/null; [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
first_pid=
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
script=${*: -1}
case $script in
  # The worker heartbeat. ADVANCE returns a NEW stamp each read (a working job); FREEZE returns the SAME stamp
  # (a wedged one) from a file, so neither case measures time.
  *"/heartbeat"*)
    if [[ ${HB_MODE:-advance} == freeze ]]; then
      [[ -f $HB_STATE ]] || printf 'stamp-1 phase=lane pid=42\n' > "$HB_STATE"
      cat "$HB_STATE"; exit 0
    fi
    n=$(cat "$HB_STATE" 2>/dev/null || echo 0); n=$((n + 1)); printf '%s\n' "$n" > "$HB_STATE"
    printf 'stamp-%s phase=lane pid=42\n' "$n"; exit 0 ;;
esac
n=$(cat "$OOM_STATE" 2>/dev/null || echo 0); n=$((n + 1)); printf '%s\n' "$n" > "$OOM_STATE"
echo $(( ${OOM_BASE:-0} + ${OOM_STEP:-0} * (n - 1) ))
SH
cat > "$ROOT/bin/fake-reader-ssh" <<'SH'
#!/usr/bin/env bash
script=${*: -1}
printf '%s\n' "$script" >> "$READER_SSH_LOG"
case $script in
  *"kill -TERM"*) exit 0 ;;
  *"/EXIT"*) cat "$READER_FIXTURES/EXIT" ;;
  *"tail -n 4"*"job.log"*|*"cat "*"job.log"*) cat "$READER_FIXTURES/job.log" ;;
  *"/rc"*) cat "$READER_FIXTURES/rc" ;;
  *"lane-detail.log"*) : ;;
  *"lane.log"*) cat "$READER_FIXTURES/lane.log" ;;
  *"artifacts.tgz"*) : ;;
  *) exit 0 ;;
esac
SH
cat > "$ROOT/fake-remote-gate.py" <<'PY'
import json, os, subprocess, sys, time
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
wait_reads = os.environ.get("RG_WAIT_READS")
liveness_dir = os.environ.get("RG_LIVENESS_DIR")
if wait_reads and liveness_dir:
    # Determinism, not speed: the caller's liveness record must reach `reads=N` before this run may finish, so the
    # assertions read a record the monitor really wrote. Bounded iterations, never a wall-clock claim.
    import glob
    for _ in range(6000):
        found = any("reads=" + wait_reads in open(path, encoding="utf-8").read()
                    for path in glob.glob(os.path.join(liveness_dir, "*.heartbeat")))
        if found:
            break
        time.sleep(0.01)
    else:
        print("fake runner: the liveness record never reached reads=" + wait_reads)
        sys.exit(97)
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
host = a[a.index("run") + 1]
lane = a[a.index("run") + 3]
project_dir = a[a.index("--project-dir") + 1]
if os.environ.get("FAKE_NO_RECORD") == "1":
    os.makedirs(d, exist_ok=True)  # a refused runner may leave an unowned, incomplete directory
    foreign_root = os.environ["FAKE_FOREIGN_OUT"]
    foreign = os.path.join(foreign_root, name)
    os.makedirs(os.path.join(foreign, "artifacts"), exist_ok=True)
    open(os.path.join(foreign, "job.log"), "w").write("FOREIGN-RECORD-SENTINEL\n")
    open(os.path.join(foreign, "lane.log"), "w").write("run-gate: lane 'small' verdict FOREIGN-VERDICT-SENTINEL\n")
    open(os.path.join(foreign, "artifacts", "verdict-foreign.json"), "w").write("FOREIGN-ARTIFACT-SENTINEL")
    print("fake runner refused before creating its run record")
    sys.exit(2)
os.makedirs(os.path.join(d, "artifacts"))
open(os.path.join(d, "job.log"), "w").write(os.environ.get(
    "FAKE_JOB_LOG", f"2026-12-13T00:00:00Z checkout /x at {sha}\n"))
# like the real lane.log: the lane's own output, then run-gate's verdict line for this lane last
vline = os.environ.get("FAKE_VERDICT_LINE", f"run-gate: lane '{lane}' verdict PASS; exit_code 0")
if os.environ.get("FAKE_LANE_LOG_ABSENT") != "1":
    open(os.path.join(d, "lane.log"), "w").write(os.environ.get("FAKE_LANE_LOG", "lane ok\n") + vline + "\n")
if "FAKE_RESULT_JSON" in os.environ:
    open(os.path.join(d, "result.json"), "w").write(os.environ["FAKE_RESULT_JSON"] + "\n")
meta = {"name": name, "host": "r1002", "repo": "vbpub", "run_gate": "/fake/run-gate", "lane": lane,
        "project_dir": project_dir, "sha": sha, "base": None, "seed_checkout": "", "bundle": False,
        "started_utc": "2026-12-13T00:00:00Z", "remote_dir": f"/home/runner/rg/{name}",
        "extra": [], "collect_store": [], "store_max_mib": 512, "seed_store": []}
open(os.path.join(d, "meta.json"), "w").write(json.dumps(meta) + "\n")
open(os.path.join(d, "artifacts", "verdict-a.json"), "w").write("{}")
if os.environ.get("RG_READY_FIFO"):
    with open(os.environ["RG_READY_FIFO"], "w") as ready:
        ready.write(str(os.getpid()) + "\n")
    import time
    while not os.path.exists(os.environ["RG_RELEASE_FILE"]):
        time.sleep(0.01)
    with open(os.environ["RG_DONE_FIFO"], "w") as done:
        done.write(str(os.getpid()) + "\n")
# Observed WHILE the run is live: the run directory is the public reader path.
print(f"record is public in {out} (exists={os.path.isdir(d)})")
print(f"lane {lane} verdict collected")
sys.exit(int(os.environ.get("FAKE_RG_RC", "0")))
PY
chmod +x "$ROOT/bin/api-check" "$ROOT/bin/api-check-alt" "$ROOT/bin/fake-ssh" "$ROOT/bin/fake-reader-ssh"
python3 - "$ROOT/controller/hosts.local.json" "$ROOT/bin" <<'PY'
import json, pathlib, sys
b = pathlib.Path(sys.argv[2])
row = {"ssh": [str(b / "fake-ssh"), "gate-a"], "api_check": [str(b / "api-check"), "gate-a"],
       "guard": "test $(hostname -s) = gate-a-marker"}
pathlib.Path(sys.argv[1]).write_text(json.dumps({"hosts": {"gate-a": row, "acceptance-b": row}}))
PY
python3 - "$ROOT/controller/reader-hosts.json" "$ROOT/bin" <<'PY'
import json, pathlib, sys
b = pathlib.Path(sys.argv[2])
row = {"ssh": [str(b / "fake-reader-ssh"), "r1002"], "api_check": ["/bin/true", "r1002"],
       "guard": "test 1 = 1"}
pathlib.Path(sys.argv[1]).write_text(json.dumps({"hosts": {"r1002": row}}))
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
[lanes.cpuheavy]
kind = "command"
[lanes.cpu-tab]
resources = { memory = "500m" }
[lanes.capped]
resources = { memory = "500m", cpus = "3" }
[lanes.cpu-avg]
kind = "command"
[lanes.selftest]
kind = "command"
TOML
# A commit-pinned footprint manifest: MEASURED demand, not the declared cap. cpuheavy has no memory declaration and a
# measured 6 cores of 8 (slots 4 -> 2 cores per slot), so it takes three slots; capped DECLARES cpus = "3" but measured
# only 0.5 core, which must weigh ONE slot (weighing the declared cap is the ~3x overstatement AGC-55 forbids);
# cpu-avg has only `max` set, so avg_median is null and the peak is the fallback.
cat > "$ROOT/repo/proj/run-gate.footprint.json" <<'JSON'
{"schema": 1, "generated_by": "run-gate", "lanes": {
 "cpuheavy": {"cpu_cores": {"avg_median": 6.0, "max": 6.5}},
 "capped": {"cpu_cores": {"avg_median": 0.5, "max": 0.6}},
 "cpu-avg": {"cpu_cores": {"avg_median": null, "max": 1.7}},
 "big": {"cpu_cores": {"avg_median": 0.4, "max": 0.5}}}}
JSON
cp "$ROOT/fake-remote-gate.py" "$ROOT/repo/scripts/netcup/runner/remote-gate.py"
git -C "$ROOT/repo" add -A
git -C "$ROOT/repo" commit -q -m first
SHA=$(git -C "$ROOT/repo" rev-parse HEAD)
git -C "$ROOT/repo" branch topic
printf 'x\n' > "$ROOT/repo/second"; git -C "$ROOT/repo" add second; git -C "$ROOT/repo" commit -q -m second
printf '# comment\nproj:measured\t800\t1.5\nproj:bounded\t100\nproj:cpu-tab\t400\t3.5\nproj:capped\t1000\t0.5\nproj:big\t4000\nproj:selftest\t1073\n' > "$ROOT/controller/remote-gate-weights.tsv"

export API_LOG=$ROOT/api.log API_ALT_LOG=$ROOT/api-alt.log SSH_LOG=$ROOT/ssh.log RG_LOG=$ROOT/rg.log OOM_STATE=$ROOT/oom.state HB_STATE=$ROOT/heartbeat.state
export PATH="$ROOT/bin:$PATH" HOME="$ROOT/home" CONTROLLER_HOME="$ROOT/controller" CONTROLLER_REPO="$ROOT/repo"
export CONTROLLER_REMOTE_GATE_HOSTS=gate-a CONTROLLER_REMOTE_GATE_PY="$ROOT/fake-remote-gate.py"
export CONTROLLER_REMOTE_SLOTS=4 CONTROLLER_REMOTE_BUDGET_MB=4096 CONTROLLER_REMOTE_CPUS=8
# Liveness cadence: an interval of 0 removes the clock from these cases, and MAX_READS bounds the monitor so no
# assertion depends on how fast the host is (the fake ssh below controls WORKING vs WEDGED with a counter FILE).
export CONTROLLER_REMOTE_HEARTBEAT_S=0 CONTROLLER_REMOTE_HEARTBEAT_STALL_READS=2 CONTROLLER_REMOTE_HEARTBEAT_MAX_READS=4
reset_logs() { rm -f -- "$API_LOG" "$API_ALT_LOG" "$SSH_LOG" "$RG_LOG" "$RG_LOG.cwd" "$OOM_STATE"; rm -rf -- "$ROOT/controller/remote-gates" "$ROOT/controller/logs" "$ROOT/controller/remote-gate-liveness"; mkdir -p "$ROOT/controller/logs"; }
rg() { "$RG_SCRIPT" "$@"; }

# --- happy path: identity first, commit-pinned throwaway worktree, binding line, verdict copies, worktree removed
reset_logs
rg gate-a proj small topic > "$ROOT/ok.out" 2> "$ROOT/ok.err" || { cat "$ROOT/ok.err" >&2; fail 'happy path failed'; }
# Operator decision 2026-12-10: normal operation does NOT call the provider API (an outage must not
# block a host that SSH reaches and whose on-host guard passes). The opt-in path is tested below.
[[ ! -e $API_LOG ]] || fail 'the provider identity API was called with the switch off'
contains "$ROOT/ok.err" "slots [1] of 4 (weight 500 MiB" 'admission line names slots and the memory weight'
contains "$ROOT/ok.err" "unit 1024 MiB/2 cores), commit $SHA, proj:small" 'admission line names both units and the resolved commit'
[[ $(sed -n 2p "$RG_LOG.cwd") == "$SHA" ]] || fail 'remote-gate.py ran in a worktree that is not the requested commit'
[[ $(sed -n 1p "$RG_LOG.cwd") == "$ROOT/controller/remote-gate-work/"* ]] || fail 'throwaway worktree must live under the controller home, not in the repo'
[[ $(git -C "$ROOT/repo" worktree list | wc -l) == 1 ]] || fail 'throwaway worktree was not removed'
[[ ! -s $RG_LOG.leak ]] || fail 'the runner inherited a slot lock descriptor'
contains "$RG_LOG" '"--hosts-file", "'"$ROOT"'/controller/hosts.local.json"' 'the host table is passed to remote-gate.py'
python3 - "$RG_LOG" "$ROOT/controller/remote-gates" <<'PY' || fail 'the runner did not receive the public reader output directory'
import json, os, sys
args = json.loads(open(sys.argv[1], encoding="utf-8").readline())
out = args[args.index("--out-dir") + 1]
assert out == sys.argv[2], out
PY
contains "$RG_LOG" '"--project-dir", "proj"' 'project dir is forwarded'
contains "$RG_LOG" '"--wait-psi", "120"' 'default PSI wait is forwarded'
contains "$RG_LOG" '"--repo", "vbpub"' 'the runner repo name defaults to vbpub, not to the checkout directory name'
not_contains "$ROOT/ok.err" 'WARNING' 'a clean environment prints no migration warning'
not_contains "$RG_LOG" '"--base"' 'no base unless requested'
final=$(sed -n 's/^log: *//p' "$ROOT/ok.out")
[[ -f $final && $final == "$ROOT/controller/logs/"* ]] || fail 'final log must be written under CONTROLLER_LOGS_DIR'
contains "$final" "record is public in $ROOT/controller/remote-gates (exists=True)" \
  'the runner record is public while it runs'
contains "$ROOT/ok.out" "run record: CREATED ($ROOT/controller/remote-gates/" \
  'the completed invocation names its public record'
contains "$final" "run-gate.commit=$SHA" 'binding line names the full commit'
contains "$ROOT/ok.out" "verdict:  run-gate: lane 'small' verdict PASS" 'verdict line is printed'
contains "$ROOT/ok.out" 'verdicts: 1 JSON file(s)' 'verdict JSON files are counted'
[[ $(find "$ROOT/controller/logs" -name '*.verdict-1.json' | wc -l) == 1 ]] || fail 'verdict JSON was not copied next to the log'
[[ $(grep -cF 'dev-gates.slice/memory.events' "$SSH_LOG") == 2 ]] || fail 'the host is contacted exactly twice (OOM counter before and after) by this wrapper'
contains "$SSH_LOG" 'GUARD-FAIL' 'host probes carry the remote guard'
contains "$SSH_LOG" 'gate-a-marker' 'host probes carry the guard text from the host table'
contains "$SSH_LOG" 'dev-gates.slice/memory.events' 'host probe reads the gate slice OOM counter'

# This refusal witness drives remote-gate.sh through its local fake runner, not a host:
# proj/run-gate.toml omits suite, and the runner supplies run-gate's anchored ERROR,
# result.json exit_code 2, and original known-lanes diagnostic to the real classifier.
UNKNOWN_LANE_VERDICT="run-gate: lane 'suite' verdict ERROR; exit_code 2; reason unknown lane 'suite'"
UNKNOWN_LANE_DIAGNOSTIC="run-gate: unknown lane 'suite' — known lanes: big, bounded, measured, plain, r2-camp, small (config: $ROOT/repo/proj/run-gate.toml)"
run_unknown_lane() {
  local output=$1
  FAKE_VERDICT_LINE=$UNKNOWN_LANE_VERDICT \
    FAKE_RESULT_JSON="{\"lane\":\"suite\",\"verdict\":\"ERROR\",\"exit_code\":2,\"sha\":\"$SHA\",\"binding\":\"requested\"}" \
    FAKE_LANE_LOG="$UNKNOWN_LANE_DIAGNOSTIC"$'\n' OOM_STEP=0 FAKE_RG_RC=0 \
    rg gate-a proj suite "$SHA" > "$output" 2>&1
}
run_unknown_lane_without_lane_log() {
  local output=$1
  FAKE_LANE_LOG_ABSENT=1 FAKE_JOB_LOG="2026-12-13T00:00:00Z checkout /x at $SHA" FAKE_VERDICT_LINE=$UNKNOWN_LANE_VERDICT \
    FAKE_RESULT_JSON="{\"lane\":\"suite\",\"verdict\":\"ERROR\",\"exit_code\":2,\"sha\":\"$SHA\",\"binding\":\"requested\"}" \
    OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj suite "$SHA" > "$output" 2>&1
}
check_an_unknown_lane_is_not_success() {
  local rc=0
  reset_logs
  grep -Fq '[lanes.suite]' "$ROOT/repo/proj/run-gate.toml" && fail 'the refusal fixture unexpectedly declares suite'
  run_unknown_lane "$ROOT/unknown-lane.out" || rc=$?
  [[ $rc != 0 ]] || fail 'a created unknown-lane ERROR record exited zero'
  [[ $rc == 2 ]] || fail "an unknown-lane ERROR with result.json exit_code 2 exited $rc, expected 2"
  contains "$ROOT/unknown-lane.out" "$UNKNOWN_LANE_DIAGNOSTIC" 'the run-gate known-lanes diagnostic is passed through unchanged'
  contains "$ROOT/unknown-lane.out" "$UNKNOWN_LANE_VERDICT" 'the pinned unknown-lane verdict is printed'
  contains "$ROOT/unknown-lane.out" "run record: $ROOT/controller/remote-gates/" 'the refusal names its created run record'
}
check_a_created_record_with_no_verdict_line_is_not_success() {
  local rc=0
  reset_logs
  FAKE_LANE_LOG='' FAKE_JOB_LOG="2026-12-13T00:00:00Z checkout /x at $SHA" FAKE_VERDICT_LINE='' \
    FAKE_RESULT_JSON="{\"lane\":\"small\",\"verdict\":\"UNKNOWN\",\"exit_code\":0,\"sha\":\"$SHA\",\"binding\":\"requested\"}" \
    OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj small "$SHA" > "$ROOT/no-verdict.out" 2>&1 || rc=$?
  [[ $rc == 1 ]] || fail "a created run record without a pinnable verdict exited $rc, expected 1"
  contains "$ROOT/no-verdict.out" 'verdict:  NO VERDICT LINE' 'a created record without a verdict is reported explicitly'
  contains "$ROOT/no-verdict.out" "lane 'small' has non-PASS verdict NO VERDICT LINE" 'a missing verdict is rejected as a non-PASS result'
}
check_a_created_record_with_no_verdict_and_binding_still_fails() {
  local rc=0
  reset_logs
  grep -Fq '[lanes.suite]' "$ROOT/repo/proj/run-gate.toml" && fail 'the refusal fixture unexpectedly declares suite'
  run_unknown_lane_without_lane_log "$ROOT/unknown-lane-no-log.out" || rc=$?
  [[ $rc == 2 ]] || fail "an unknown lane with absent lane.log exited $rc, expected 2"
  contains "$ROOT/unknown-lane-no-log.out" 'known lanes were not captured; inspect run record:' \
    'an absent lane.log fails closed and points to the run record instead of claiming known lanes are shown'
  [[ $(find "$ROOT/controller/remote-gates" -name lane.log | wc -l) == 0 ]] || fail 'the absent-lane.log fixture unexpectedly created a lane.log'
}
check_a_different_lane_verdict_is_not_success() {
  local rc=0
  reset_logs
  FAKE_VERDICT_LINE="run-gate: lane 'other' verdict BUDGET_EXCEEDED; exit_code 4" \
    OOM_STEP=2 FAKE_RG_RC=0 rg gate-a proj small "$SHA" > "$ROOT/otherlane.out" 2>&1 || rc=$?
  [[ $rc == 1 ]] || fail "a created record with only another lane's verdict exited $rc, expected 1"
  contains "$ROOT/otherlane.out" 'verdict:  NO VERDICT LINE' 'another lane line does not become this lane verdict'
  not_contains "$ROOT/otherlane.out" 'BUDGET_EXCEEDED' 'another lane budget verdict is not reported as this lane verdict'
}
check_a_pass_still_exits_zero() {
  reset_logs
  OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj small "$SHA" > "$ROOT/class-pass.out" 2>&1 || fail 'a bound PASS exited non-zero'
  contains "$ROOT/class-pass.out" "verdict:  run-gate: lane 'small' verdict PASS" 'a bound PASS remains the reported verdict'
  contains "$ROOT/class-pass.out" "run-gate.commit=$SHA" 'the PASS remains bound to the requested commit'
}
check_an_unbound_pass_still_exits_three() {
  local rc=0
  reset_logs
  FAKE_JOB_LOG='' OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj small "$SHA" > "$ROOT/unbound-pass.out" 2>&1 || rc=$?
  [[ $rc == 3 ]] || fail "an unbound PASS exited $rc, expected 3"
  not_contains "$ROOT/unbound-pass.out" "verdict:  run-gate: lane 'small' verdict PASS" 'an unbound PASS is not reported as this run verdict'
  contains "$ROOT/unbound-pass.out" 'verdict:  PASS NOT READ (its job log does not bind checkout to run-gate.commit' \
    'an unbound PASS says why it was refused'
  contains "$ROOT/unbound-pass.out" 'verdicts: 0 JSON file(s) copied' 'an unbound PASS copies no verdict artifact'
  [[ $(find "$ROOT/controller/logs" -name '*.verdict-*.json' | wc -l) == 0 ]] || fail 'an unbound PASS copied a verdict artifact'
  # The job log's echoed run-gate argv can contain the same words. Only the runner's
  # timestamped checkout line is a binding.
  reset_logs
  rc=0
  FAKE_JOB_LOG="2026-12-13T00:00:00Z run-gate small (cwd /x) checkout /other at $SHA"$'\n' \
    OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj small "$SHA" > "$ROOT/argv-binding.out" 2>&1 || rc=$?
  [[ $rc == 3 ]] || fail "an echoed argv binding exited $rc, expected 3"
  contains "$ROOT/argv-binding.out" 'verdict:  PASS NOT READ' 'an echoed argv substring is not a checkout binding'
}
check_a_lane_fail_is_distinguishable_from_a_refusal() {
  local refusal_rc=0 fail_rc=0 fail_zero_rc=0
  reset_logs
  run_unknown_lane "$ROOT/refusal-distinct.out" || refusal_rc=$?
  reset_logs
  FAKE_VERDICT_LINE="run-gate: lane 'small' verdict FAIL; exit_code 1" \
    FAKE_RESULT_JSON="{\"lane\":\"small\",\"verdict\":\"FAIL\",\"exit_code\":1,\"sha\":\"$SHA\",\"binding\":\"requested\"}" \
    OOM_STEP=0 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/lane-fail.out" 2>&1 || fail_rc=$?
  [[ $refusal_rc == 2 ]] || fail "unknown-lane refusal exited $refusal_rc, expected 2"
  [[ $fail_rc == 1 ]] || fail "a real lane FAIL exited $fail_rc, expected its own 1"
  ! cmp -s "$ROOT/refusal-distinct.out" "$ROOT/lane-fail.out" || fail 'a lane FAIL and unknown-lane refusal produced identical output'
  contains "$ROOT/lane-fail.out" "verdict:  run-gate: lane 'small' verdict FAIL" 'the real FAIL names its own verdict'
  reset_logs
  FAKE_VERDICT_LINE="run-gate: lane 'small' verdict FAIL; exit_code 0" \
    FAKE_RESULT_JSON="{\"lane\":\"small\",\"verdict\":\"FAIL\",\"exit_code\":0,\"sha\":\"$SHA\",\"binding\":\"requested\"}" \
    OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj small "$SHA" > "$ROOT/lane-fail-zero.out" 2>&1 || fail_zero_rc=$?
  [[ $fail_zero_rc == 1 ]] || fail "a FAIL verdict with runner rc 0 exited $fail_zero_rc, expected fallback 1"
}
check_classifier_reversion_is_detected() {
  local reverted_dir=$ROOT/reverted-wrapper reverted check rc
  mkdir -p -- "$reverted_dir" || fail 'could not create the wrapper scratch directory'
  reverted=$reverted_dir/remote-gate.sh
  cp -- "$SCRIPT_DIR/../remote-gate.sh" "$reverted" || fail 'could not copy the wrapper for the revert witness'
  cp -- "$SCRIPT_DIR/../lib.sh" "$reverted_dir/lib.sh" || fail 'could not copy the wrapper library for the revert witness'
  cp -- "$SCRIPT_DIR/../.env.controller" "$reverted_dir/.env.controller" || fail 'could not copy the wrapper defaults for the revert witness'
  python3 - "$reverted" <<'PY' || fail 'the classifier hunk to revert was not found exactly once'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
source = path.read_text()
hunk = '''# A shard reaches this classifier with rg_verdict=PASS only when its pinned line says PASS.
# Success requires both that verdict and the checked host checkout; every other created record fails closed.
gate_passed=0
if (( run_created && checked >= 1 )) && [[ $rg_verdict == PASS ]]; then gate_passed=1; fi
if (( run_created && unknown_lane_refusal )); then
  known_lanes_line=$(awk -v lane="$lane" '
    index($0, "run-gate: unknown lane \\047" lane "\\047") == 1 && index($0, "known lanes:") { print; exit }
  ' "$run_dir/lane.log" 2>/dev/null)
  if [[ -n $known_lanes_line ]]; then
    echo "remote-gate.sh: run-gate refused lane '$lane' (ERROR; result.json exit_code 2); run record: $run_dir; choose one of the known lanes shown below"
    printf '%s\\n' "$known_lanes_line"
  else
    echo "remote-gate.sh: run-gate refused lane '$lane' (ERROR; result.json exit_code 2); known lanes were not captured; inspect run record: $run_dir"
  fi
  exit 2
fi
if (( gate_passed )); then
  if (( rc == 0 )); then exit 0; fi
  echo "remote-gate.sh: lane '$lane' has a pinned PASS but the runner exited $rc; run record: $run_dir (result: $run_dir/result.json)"
  exit "$rc"
fi
failure_rc=$rc
(( failure_rc != 0 )) || failure_rc=1
if (( run_created )); then
  echo "remote-gate.sh: lane '$lane' has non-PASS verdict ${rg_verdict:-NO VERDICT LINE}; run record: $run_dir (result: $run_dir/result.json)"
  [[ -z $rg_line ]] || printf 'remote-gate.sh: pinned verdict line: %s\\n' "$rg_line"
else
  echo "remote-gate.sh: runner exited $rc without creating a run record"
fi
exit "$failure_rc"
'''
if source.count(hunk) != 1:
    raise SystemExit(1)
path.write_text(source.replace(hunk, "", 1))
PY
  # Removing exactly the final classifier must break every false-success witness, while the
  # established bound-PASS and unbound-PASS controls remain valid against the scratch copy.
  for check in \
    check_an_unknown_lane_is_not_success \
    check_a_created_record_with_no_verdict_line_is_not_success \
    check_a_created_record_with_no_verdict_and_binding_still_fails \
    check_a_different_lane_verdict_is_not_success \
    check_a_lane_fail_is_distinguishable_from_a_refusal; do
    rc=0
    if REMOTE_GATE_SCRIPT=$reverted REMOTE_GATE_CHECK_ONLY=$check bash "$SCRIPT_DIR/test-remote-gate.sh" > "$ROOT/reverted-$check.out" 2>&1; then
      fail "$check unexpectedly passed with the classifier hunk reverted"
    else
      rc=$?
    fi
    [[ $rc == 1 ]] || fail "$check against reverted wrapper exited $rc, expected assertion failure 1"
    case $check in
      check_an_unknown_lane_is_not_success)
        contains "$ROOT/reverted-$check.out" 'FAIL: a created unknown-lane ERROR record exited zero' \
          'the unknown-lane witness fails on its non-zero assertion after reverting the classifier'
        ;;
      check_a_created_record_with_no_verdict_line_is_not_success)
        contains "$ROOT/reverted-$check.out" 'FAIL: a created run record without a pinnable verdict exited 0, expected 1' \
          'the no-verdict witness fails on its non-zero assertion after reverting the classifier'
        ;;
      check_a_created_record_with_no_verdict_and_binding_still_fails)
        contains "$ROOT/reverted-$check.out" 'FAIL: an unknown lane with absent lane.log exited 0, expected 2' \
          'the absent-lane.log witness fails on its refusal-code assertion after reverting the classifier'
        ;;
      check_a_different_lane_verdict_is_not_success)
        contains "$ROOT/reverted-$check.out" "FAIL: a created record with only another lane's verdict exited 0, expected 1" \
          'the foreign-lane witness fails on its non-zero assertion after reverting the classifier'
        ;;
      check_a_lane_fail_is_distinguishable_from_a_refusal)
        contains "$ROOT/reverted-$check.out" 'FAIL: unknown-lane refusal exited 0, expected 2' \
          'the FAIL/refusal witness fails on its refusal-code assertion after reverting the classifier'
        ;;
    esac
  done
  for check in check_a_pass_still_exits_zero check_an_unbound_pass_still_exits_three; do
    REMOTE_GATE_SCRIPT=$reverted REMOTE_GATE_CHECK_ONLY=$check bash "$SCRIPT_DIR/test-remote-gate.sh" \
      > "$ROOT/reverted-control-$check.out" 2>&1 || fail "$check did not remain a valid control with the classifier removed"
  done
}
if [[ -n $CHECK_ONLY ]]; then
  case $CHECK_ONLY in
    check_an_unknown_lane_is_not_success|check_a_created_record_with_no_verdict_line_is_not_success|check_a_created_record_with_no_verdict_and_binding_still_fails|check_a_different_lane_verdict_is_not_success|check_a_pass_still_exits_zero|check_an_unbound_pass_still_exits_three|check_a_lane_fail_is_distinguishable_from_a_refusal)
      "$CHECK_ONLY"
      echo "PASS $CHECK_ONLY"
      exit 0
      ;;
    *) fail "unknown REMOTE_GATE_CHECK_ONLY value: $CHECK_ONLY" ;;
  esac
fi
for check in \
  check_an_unknown_lane_is_not_success \
  check_a_created_record_with_no_verdict_line_is_not_success \
  check_a_created_record_with_no_verdict_and_binding_still_fails \
  check_a_different_lane_verdict_is_not_success \
  check_a_pass_still_exits_zero \
  check_an_unbound_pass_still_exits_three \
  check_a_lane_fail_is_distinguishable_from_a_refusal \
  check_classifier_reversion_is_detected; do
  "$check"
done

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

# Same-second, same-lane calls need distinct names; the long lane also forces truncation after the PID.
reset_logs
rm -rf -- "$ROOT/fixed-date-bin"
mkdir -p "$ROOT/fixed-date-bin"
cat > "$ROOT/fixed-date-bin/date" <<'SH'
#!/usr/bin/env bash
if [[ $* == '-u +%Y%m%dT%H%M%S' ]]; then printf '20261127T021124\n'; else exec /usr/bin/date "$@"; fi
SH
chmod +x "$ROOT/fixed-date-bin/date"
longlane=$(printf 'a%.0s' {1..80})
for run_id in 1 2; do
  PATH="$ROOT/fixed-date-bin:$PATH" rg gate-a proj "$longlane" "$SHA" > "$ROOT/same-$run_id.out" 2>&1 || { cat "$ROOT/same-$run_id.out" >&2; fail 'same-second same-lane run failed'; }
done
python3 - "$RG_LOG" "$SCRIPT_DIR/../../netcup/runner/remote-gate.py" <<'PY' || fail 'same-second runs did not get distinct bounded names a reader still accepts'
import importlib.util, json, re, sys
sys.dont_write_bytecode = True  # a __pycache__ beside the runner would trip the directory-wide runner checks
rows = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
names = [row[row.index("--name") + 1] for row in rows]
assert len(names) == 2 and len(set(names)) == 2, names
assert all(len(name) == 60 for name in names), names
assert all(re.match(r"^rgw-20261127T021124-p[0-9]+-", name) for name in names), names
# `remote-gate status|logs|collect|cancel <id>` read a run by its NAME: the id they
# are given is the one this wrapper created, so their own validator must accept it.
spec = importlib.util.spec_from_file_location("rgw_reader", sys.argv[2])
reader = importlib.util.module_from_spec(spec)
sys.modules["rgw_reader"] = reader  # a dataclass in the module needs its own sys.modules entry
spec.loader.exec_module(reader)
assert all(reader.NAME_RE.match(name) for name in names), names
PY
[[ $(find "$ROOT/controller/logs" -name '*.log' | wc -l) == 2 ]] || fail 'each same-second run must have its own final log'

# An existing same-name record is a refusal, not an invitation to summarize that record.
reset_logs
mkdir -p "$ROOT/collision-date-bin"
cat > "$ROOT/collision-date-bin/date" <<'SH'
#!/usr/bin/env bash
if [[ $* == '-u +%Y%m%dT%H%M%S' ]]; then
  out=${CONTROLLER_REMOTE_OUT:-$CONTROLLER_HOME/remote-gates}
  name="rgw-20261127T021124-p$PPID-small-gate-a"
  mkdir -p "$out/$name/artifacts"
  printf 'FOREIGN-COLLISION-RECORD\n' > "$out/$name/job.log"
  printf "run-gate: lane 'small' verdict FOREIGN-COLLISION-VERDICT\n" > "$out/$name/lane.log"
  printf 'FOREIGN-COLLISION-ARTIFACT\n' > "$out/$name/artifacts/verdict-foreign.json"
  printf '20261127T021124\n'
else
  exec /usr/bin/date "$@"
fi
SH
chmod +x "$ROOT/collision-date-bin/date"
if PATH="$ROOT/collision-date-bin:$PATH" rg gate-a proj small "$SHA" > "$ROOT/collision.out" 2>&1; then fail 'an existing same-name record was accepted'; else rc=$?; [[ $rc == 2 ]] || fail "record collision exit was $rc, expected 2"; fi
contains "$ROOT/collision.out" 'run record: NOT CREATED' 'a name collision says no record was created'
not_contains "$ROOT/collision.out" 'FOREIGN-' 'a name collision does not print the existing result'
[[ ! -e $RG_LOG ]] || fail 'the runner ran after an existing-record collision'
[[ $(find "$ROOT/controller/logs" -name '*.verdict-*.json' | wc -l) == 0 ]] || fail 'a name collision copied an existing verdict artifact'

# A REAL wrapper interrupted after the runner has written its public record does not
# need a recovery pass: the recorded run name is already the reader path. The test
# blocks the fake runner after it writes meta/logs, exercises the real readers in
# this gate container's private PID namespace, then kills the exact wrapper PID it
# started. No fixed date or fabricated PID names the run.
reset_logs
mkdir -p "$ROOT/reader-fixtures"
: > "$ROOT/reader-fixtures/EXIT"
printf '0\n' > "$ROOT/reader-fixtures/rc"
printf '2026-12-13T00:00:00Z checkout /x at %s\n' "$SHA" > "$ROOT/reader-fixtures/job.log"
printf "run-gate: lane 'small' verdict PASS; exit_code 0\n" > "$ROOT/reader-fixtures/lane.log"
rm -f -- "$ROOT/ready.fifo" "$ROOT/done.fifo" "$ROOT/release-file" "$ROOT/reader-ssh.log"
mkfifo "$ROOT/ready.fifo" "$ROOT/done.fifo"
export READER_SSH_LOG=$ROOT/reader-ssh.log READER_FIXTURES=$ROOT/reader-fixtures
export RG_READY_FIFO=$ROOT/ready.fifo RG_RELEASE_FILE=$ROOT/release-file RG_DONE_FIFO=$ROOT/done.fifo
"$RG_SCRIPT" gate-a proj small "$SHA" > "$ROOT/interrupted.out" 2>&1 &
wrapper_pid=$!
( IFS= read -r runner_pid < "$ROOT/ready.fifo"; printf '%s\n' "$runner_pid" > "$ROOT/runner.pid" ) &
ready_waiter=$!
( IFS= read -r runner_pid < "$ROOT/done.fifo"; printf '%s\n' "$runner_pid" > "$ROOT/runner-done.pid" ) &
done_waiter=$!
wait -n -p first_done "$wrapper_pid" "$ready_waiter" || true
if [[ ${first_done:-} != "$ready_waiter" ]]; then
  kill -TERM "$ready_waiter" 2>/dev/null || true
  sed -n '1,80p' "$ROOT/interrupted.out" >&2
  fail 'the real wrapper exited before its runner exposed a public record'
fi
name=$(python3 - "$RG_LOG" <<'PY'
import json, sys
row = json.loads(open(sys.argv[1], encoding="utf-8").readline())
print(row[row.index("--name") + 1])
PY
)
[[ -n $name && -f $ROOT/controller/remote-gates/$name/meta.json ]] || fail 'the live run has no public meta.json'
[[ -z $(find "$ROOT/controller/remote-gates" -maxdepth 1 -type d -name ".$name.stage.*" -print -quit) ]] \
  || fail 'the wrapper created a hidden staging directory'
READER=$SCRIPT_DIR/../../netcup/runner/remote-gate.py
python3 "$READER" --hosts-file "$ROOT/controller/reader-hosts.json" --out-dir "$ROOT/controller/remote-gates" status "$name" \
  > "$ROOT/status.out" 2>&1 || { cat "$ROOT/status.out" >&2; fail 'status could not read the live public run record'; }
contains "$ROOT/status.out" 'running' 'status follows the live run before the wrapper returns'
python3 "$READER" --hosts-file "$ROOT/controller/reader-hosts.json" --out-dir "$ROOT/controller/remote-gates" logs "$name" \
  > "$ROOT/logs.out" 2>&1 || { cat "$ROOT/logs.out" >&2; fail 'logs could not read the live public run record'; }
python3 "$READER" --hosts-file "$ROOT/controller/reader-hosts.json" --out-dir "$ROOT/controller/remote-gates" collect "$name" \
  > "$ROOT/collect-live.out" 2>&1; rc=$?
[[ $rc == 75 ]] || fail "collect of the live run exited $rc, expected 75"
contains "$ROOT/collect-live.out" 'is still running' 'collect reaches the live record and refuses before completion'
python3 "$READER" --hosts-file "$ROOT/controller/reader-hosts.json" --out-dir "$ROOT/controller/remote-gates" cancel "$name" \
  > "$ROOT/cancel.out" 2>&1 || { cat "$ROOT/cancel.out" >&2; fail 'cancel could not read the live public run record'; }
contains "$ROOT/cancel.out" 'SIGTERM sent' 'cancel reaches the live job through the public record'
contains "$READER_SSH_LOG" 'kill -TERM' 'cancel sent the guarded job signal command'

kill -KILL "$wrapper_pid"
wrapper_rc=0
wait "$wrapper_pid" 2>/dev/null || wrapper_rc=$?
[[ $wrapper_rc == 137 ]] || fail "the interrupted wrapper exited $wrapper_rc, expected SIGKILL status 137"
printf '0\n' > "$ROOT/reader-fixtures/EXIT"
: > "$ROOT/release-file"
wait -n -p done_pid "$done_waiter" || true
[[ ${done_pid:-} == "$done_waiter" && -s $ROOT/runner-done.pid ]] || fail 'the blocked runner did not finish after the wrapper was killed'
python3 "$READER" --hosts-file "$ROOT/controller/reader-hosts.json" --out-dir "$ROOT/controller/remote-gates" collect "$name" \
  > "$ROOT/collect.out" 2>&1 || { cat "$ROOT/collect.out" >&2; fail 'collect could not recover the interrupted run record'; }
contains "$ROOT/collect.out" "lane small verdict PASS; exit_code 0" 'collect reads the interrupted run after completion'
python3 - "$ROOT/controller/remote-gates/$name/result.json" "$SHA" <<'PY' || fail 'collect did not write the interrupted run result'
import json, sys
result = json.load(open(sys.argv[1], encoding="utf-8"))
assert result["verdict"] == "PASS", result
# CTL-118: the record must carry WHAT IT WAS BOUND TO, not only the verdict. A PASS whose record
# omits the sha cannot be told apart from one that was never checked -- which is how two live
# 2026-12-14 runs shipped a PASS no reader could tie to a tree.
assert result["sha"] == sys.argv[2], f"sha is {result.get('sha')!r}, expected {sys.argv[2]!r}"
assert result["binding"] == "verified", f"a PASS must record binding=verified, got {result.get('binding')!r}"
assert result["project_dir"], "the record must name the project the lane judged"
PY
[[ $(find "$ROOT/controller/logs" -name '*.verdict-*.json' | wc -l) == 0 ]] \
  || fail 'the interrupted wrapper published a final log or copied artifacts without running'
interrupted_wt=$(sed -n '1p' "$RG_LOG.cwd")
[[ $interrupted_wt == "$ROOT/controller/remote-gate-work/"* ]] \
  || fail "the interrupted wrapper recorded an unexpected worktree: $interrupted_wt"
git -C "$ROOT/repo" worktree remove --force "$interrupted_wt" >/dev/null 2>&1 \
  || fail 'could not remove the interrupted wrapper worktree after the witness'
unset RG_READY_FIFO RG_RELEASE_FILE RG_DONE_FIFO READER_SSH_LOG READER_FIXTURES

# --- refusals happen before the host is contacted
reset_logs
if rg gate-a proj small "$SHA" extra > /dev/null 2>&1; then fail 'a stray argument was accepted'; fi
for bad in '/abs' '../up' 'a/../b'; do
  if rg gate-a "$bad" small "$SHA" > /dev/null 2>&1; then fail "project dir $bad was accepted"; fi
done
if rg gate-a proj 'bad lane' "$SHA" > /dev/null 2>&1; then fail 'invalid lane name was accepted'; fi
if rg gate-a proj small no-such-ref > "$ROOT/noref.out" 2>&1; then fail 'unresolvable ref was accepted'; fi
contains "$ROOT/noref.out" "cannot resolve 'no-such-ref'" 'unresolvable ref is named'
# AGC-49: the two kinds of unresolved ref need DIFFERENT advice, and the old text gave the object-id case
# "(fetch it first)" -- a remedy that cannot work, because a mistyped or truncated id is absent from both
# the local repository and origin by definition. Each arm is asserted by its own words, and the no-op
# advice is asserted ABSENT from the id arm, so a future edit that collapses them again fails here.
# (1) an id that IS in the repository but is NOT A COMMIT (a tree): the object is already here, so its
# TYPE is what is wrong and no fetch can fix it. git resolves a unique COMMIT prefix on its own, so a
# truncated commit sha never reaches this path -- the non-commit object is the real "here but unusable" case.
TREE_OF_SHA=$(git -C "$ROOT/repo" rev-parse "$SHA^{tree}")
if rg gate-a proj small "$TREE_OF_SHA" > "$ROOT/truncated.out" 2>&1; then fail 'a tree object id was accepted as a commit'; fi
contains "$ROOT/truncated.out" 'it is a tree, not a commit' 'a non-commit object id is diagnosed by its TYPE'
contains "$ROOT/truncated.out" "$TREE_OF_SHA" 'the non-commit arm names the object it prefix-matched'
contains "$ROOT/truncated.out" 'fetching again changes nothing' 'the non-commit arm says fetching cannot help'
not_contains "$ROOT/truncated.out" 'fetch it first' 'the non-commit arm no longer recommends a no-op fetch'
# (2) all-hex but NO such object: still not a fetch problem -- say no object carries the prefix.
if rg gate-a proj small 'deadbeef00' > "$ROOT/typo.out" 2>&1; then fail 'a mistyped id was accepted'; fi
contains "$ROOT/typo.out" 'no object in' 'a mistyped id is diagnosed as a non-existent prefix'
contains "$ROOT/typo.out" 'would be a no-op' 'the mistyped-id arm says fetching cannot help'
not_contains "$ROOT/typo.out" 'fetch it first' 'the mistyped-id arm no longer recommends a no-op fetch'
# (3) a genuine NAME (not hex) absent locally and on origin: NOW "fetch" is the right advice, and only here.
if rg gate-a proj small no-such-ref > "$ROOT/noref2.out" 2>&1; then fail 'a missing branch name was accepted'; fi
contains "$ROOT/noref2.out" 'origin/no-such-ref does not resolve' 'the name arm says origin was consulted too'
contains "$ROOT/noref2.out" 'was always meant for' 'the name arm names fetch as the remedy exactly here'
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
CONTROLLER_HOST_API_CHECK_REQUIRED=on rg gate-a proj small "$SHA" > "$ROOT/idfail.out" 2>&1 || { cat "$ROOT/idfail.out" >&2; fail 'run with the identity check enabled failed'; }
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
# Either the wrapper's own switch classifier or the typed configuration layer's refusal,
# because the TOML config source (default since Step 6) validates gate.remote.api_check_required
# at controller_init first; both name the key and refuse with exit 2 before any host/runner.
contains_bool_refusal() {
  grep -qE -- 'CONTROLLER_HOST_API_CHECK_REQUIRED.*(is not a boolean|must be on/1/true/yes or off/0/false/no)' "$1" \
    || fail "$2 (missing: CONTROLLER_HOST_API_CHECK_REQUIRED boolean refusal)"
}
contains_bool_refusal "$ROOT/flagbad.out" 'a non-boolean switch value is named'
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

# --- pass-through of --base and the LANE's extra arguments
reset_logs
rg gate-a proj small "$SHA" --base "$SHA" -- --jobs 3 > /dev/null 2>&1 || fail 'run with --base and extras failed'
contains "$RG_LOG" '"--base", "'"$SHA"'"' '--base reaches remote-gate.py'
contains "$RG_LOG" '"--", "--jobs", "3"' 'extra lane arguments are forwarded after --'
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
# --- AGC-54: ONE marker must be enough for a LANE-level flag. The wrapper consumes the caller's `--` as its own
# separator and the rendered job inserts run-gate's end-of-options marker exactly once, so the pass-through that
# reaches the runner is the lane's flag words only -- the old two-marker workaround must not add a second separator.
expass() { python3 -c 'import json,sys; a=json.loads(sys.argv[1]); print(json.dumps(a[a.index("--"):]))' "$1"; }
reset_logs
rg gate-a proj small "$SHA" -- --shard 2/8 > /dev/null 2>&1 || fail 'the one-marker pass-through form was refused'
contains "$RG_LOG" '"--", "--shard", "2/8"' 'one marker forwards a lane-level flag after the wrapper-owned separator'
one_marker=$(sed -n '$p' "$RG_LOG")
reset_logs
rg gate-a proj small "$SHA" -- -- --shard 2/8 > /dev/null 2>&1 || fail 'the two-marker (older workaround) spelling was refused'
contains "$RG_LOG" '"--", "--shard", "2/8"' 'the two-marker spelling forwards the same lane-level flag'
two_marker=$(sed -n '$p' "$RG_LOG")
[[ $(expass "$one_marker") == "$(expass "$two_marker")" ]] \
  || fail 'AGC-54: the one-marker and two-marker spellings must resolve to the SAME pass-through (no doubled separator)'
# --- RG-298: --collect-store / --store-max-mib reach remote-gate.py run as separate argv words, before `--`
reset_logs
if rg gate-a proj small "$SHA" --collect-store 'proj/.run-gate/store a' > /dev/null 2>&1; then fail 'a --collect-store path with a space was accepted'; fi
[[ ! -e $RG_LOG ]] || fail 'a refused --collect-store reached the runner'
reset_logs
rg gate-a proj small "$SHA" --collect-store proj/.run-gate/s1 --base "$SHA" --collect-store proj/.run-gate/s2 --store-max-mib 64 -- --jobs 3 > /dev/null 2>&1 || fail 'run with store options failed'
contains "$RG_LOG" '"--collect-store", "proj/.run-gate/s1", "--collect-store", "proj/.run-gate/s2", "--store-max-mib", "64"' 'store options are forwarded as one argv word each'
contains "$RG_LOG" '"--base", "'"$SHA"'"' '--base still reaches remote-gate.py beside the store options'
contains "$RG_LOG" '"--", "--jobs", "3"' 'extra lane arguments stay after --'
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
# A dry run's admission line must carry the right number of slots; on failure the ACTUAL line is printed, so a weight
# arithmetic mistake is never hidden behind a bare "fail".
check_dry() { local got; got=$(dry "$1"); [[ $got == *"$2"* ]] || { printf 'GOT (%s): %s\n' "$1" "$got" >&2; fail "$3"; }; }
check_dry big 'slots [1 2 3] of 4 (weight 3072 MiB, cpu 0.4 cores (footprint-avg)' 'declared 3g must take three 1 GiB slots (its measured CPU 0.4 adds nothing)'
check_dry plain 'slots [1] of 4 (weight 1024 MiB, cpu unmeasured' 'an unknown ordinary lane takes one slot and SAYS its CPU is unmeasured'
check_dry r2-camp 'slots [1 2] of 4 (weight 2048 MiB' 'an unknown R2-class lane takes two slots'
check_dry measured '(weight 920 MiB, cpu 1.5 cores (weights-table)' 'a measured peak carries 15 percent headroom and the weights table carries its measured CPU'
check_dry bounded '(weight 115 MiB, cpu unmeasured' 'the smaller of declared and measured weight wins'
# AGC-55: the memory weight is still ROUNDED UP to whole slots. 1073 measured MiB carries 15 percent headroom
# (1234 MiB) and needs TWO 1024 MiB slots; a floor would keep it at one, which is the behaviour the round-up
# exists to prevent (remote-gate-slot-roundup.sh is judged against this line).
check_dry selftest 'slots [1 2] of 4 (weight 1234 MiB' 'a measured peak just above one slot must round UP to two slots'
# AGC-55 (i): the CPU term is MEASURED demand. A lane measured at 6.0 cores of 8 (slots 4 -> 2 cores each) needs three
# slots even though it declares no memory; a lane declaring cpus = "3" but measured at 0.5 core needs ONE.
check_dry cpuheavy 'slots [1 2 3] of 4 (weight 1024 MiB, cpu 6.0 cores (footprint-avg)' 'a measured 6-core lane must take three slots (the old memory-only weight took one)'
check_dry capped 'slots [1] of 4 (weight 500 MiB, cpu 0.5 cores (weights-table)' 'a declared cpus = "3" cap must NOT be weighed: the measured 0.5 core takes one slot'
check_dry cpu-tab 'slots [1 2] of 4 (weight 460 MiB, cpu 3.5 cores (weights-table)' 'the optional third weights column must weigh CPU'
check_dry cpu-avg 'cpu 1.7 cores (footprint-peak)' 'a manifest with only a measured peak falls back to it, named as such'
# The CPU capacity is the host's own core count and is refused, not defaulted, when it cannot hold one core per slot.
if CONTROLLER_REMOTE_CPUS=2 CONTROLLER_REMOTE_DRYRUN=1 rg gate-a proj small "$SHA" > "$ROOT/cpulow.out" 2>&1; then fail 'CONTROLLER_REMOTE_CPUS below the slot count was accepted'; fi
contains "$ROOT/cpulow.out" 'CONTROLLER_REMOTE_CPUS (2) must be at least one core per slot (4)' 'a CPU capacity below one core per slot refuses by name'
[[ ! -e $SSH_LOG && ! -e $RG_LOG ]] || fail 'a dry run contacted the host or the runner'
# AGC-54: a dry run must answer the ONE question a failed launch raises afterwards -- what argv will actually reach
# the lane. It prints the resolved pass-through array and the run-gate argv that array produces, for BOTH spellings.
dry_pass() { rm -f -- "$SSH_LOG" "$RG_LOG"; CONTROLLER_REMOTE_DRYRUN=1 rg gate-a proj "$@" 2>&1 >/dev/null | grep -E '^remote-gate.sh: (EXTRA|run-gate argv)'; }
one=$(dry_pass small "$SHA" -- --shard 2/8)
two=$(dry_pass small "$SHA" -- -- --shard 2/8)
[[ $one == "$two" ]] || fail 'AGC-54: the two spellings must print the same dry-run pass-through and argv'
[[ $one == *'remote-gate.sh: EXTRA [--shard] [2/8]'* ]] || fail "the dry run must print the resolved EXTRA array ($one)"
[[ $one == *"remote-gate.sh: run-gate argv: <small> <--> <--shard> <2/8>"* ]] \
  || fail "the dry run must print the argv with run-gate's marker before the lane flags ($one)"
none=$(dry_pass small "$SHA")
[[ $none == *'remote-gate.sh: EXTRA'* && $none == *"remote-gate.sh: run-gate argv: <small>"* ]] \
  || fail "a dry run without extras must print an empty EXTRA and the bare lane word ($none)"
[[ $none != *'<-->'* ]] || fail 'a dry run without extras must not invent a separator'
based=$(dry_pass small "$SHA" --base "$SHA" -- --shard 2/8)
[[ $based == *"remote-gate.sh: run-gate argv: <small> <--base> <$SHA> <--> <--shard> <2/8>"* ]] \
  || fail "the dry-run argv must place the comparison base before the separator ($based)"
[[ ! -e $SSH_LOG && ! -e $RG_LOG ]] || fail 'a dry-run pass-through contacted the host or the runner'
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
# --- CTL-62: the admit TICKET is never held while WAITING.
#
# The defect: the ticket was taken ONCE, before the whole acquire loop, and dropped after it, so a
# caller that could not get a slot held it across every `sleep 5` for up to the deadline (7200 s
# shipped). Every other caller was then blocked from even CHOOSING slots: anti-starvation had
# become head-of-line blocking.
#
# THE WITNESS READS THE LOCK, NOT A CLOCK. A wall-clock version of this measured 5 s and looked
# like a failure, but 5 s is the acquire loop's own `sleep 5` -- the floor of one pass -- so it
# would have "failed" a correct implementation and could never distinguish the two. `flock -n` is
# how this kit reads admission everywhere; an mtime is not a reading.
#
# Deterministic without racing: hold every slot, then run the waiting caller and simply wait for
# it to be parked in a pass. `sleep 1` is longer than one full pass (fcntl slots + the pointer
# writes) and shorter than the 60 s deadline, so at the moment of the check the caller is in its
# `sleep 5` with the ticket released.
# ALL FOUR slots, or a 1-slot lane is admitted and there is no wait to observe. Slot 4 is the
# one the contention block above leaves free on purpose.
# SLOT 4 IS HELD BY A SIBLING PROCESS, NOT BY THIS SHELL. A descriptor opened here is inherited
# by every child forked afterwards -- including the waiting caller below -- and an inherited copy
# keeps the flock: closing it here would leave the child still blocking itself. A sibling opened
# from its own `bash -c` shares no descriptor with the caller, so killing it really frees slot 4.
bash -c 'exec {fd}>"$1"; flock -n "$fd" || exit 1; exec sleep 300' _ "$lockdir/gate-a.slot4" &
slot4_pid=$!
sleep 1
kill -0 "$slot4_pid" 2>/dev/null || fail 'test could not hold slot 4'
# NOT dry-run: a dry run answers immediately and never waits for slots, so it would not exercise
# the wait this case is about. The fake runner below absorbs the launch once slots are free.
CONTROLLER_REMOTE_SLOT_WAIT_S=60 rg gate-a proj other "$SHA" > "$ROOT/ticket-wait.out" 2>&1 &
ticket_pid=$!
sleep 1
if ! flock -n "$lockdir/gate-a.admit" true; then
  fail 'the admit ticket is HELD while a caller waits for slots (CTL-62: anti-starvation is head-of-line blocking)'
fi
# ... and the caller really was WAITING at that moment, not already finished or refused.
kill -0 "$ticket_pid" 2>/dev/null || fail 'the waiting caller had already exited; the check did not observe a wait'
# Let the parked caller FINISH normally instead of signalling it: it gets slot 4 on its next pass
# and the fake runner returns at once. A kill here leaves the wrapper's own `wait` racing its child.
kill "$slot4_pid" 2>/dev/null
wait "$slot4_pid" 2>/dev/null
wait "$ticket_pid" || fail "the released caller failed (exit $?)"
# The contention block's own three slots are released only HERE: the ticket case needs ALL FOUR
# held (with one free, a 1-slot lane is admitted and there is no wait to observe).
for slot_fd in "${held_fds[@]}"; do eval "exec $slot_fd>&-"; done
# --- A10/CTL-62: OOM attribution is LANE-LOCAL. The shared slice delta is a WARNING, never
# proof that THIS lane was the victim: any neighbour in dev-gates.slice can bump it.
LANE_OOM_LINE="run-gate: lane 'small' verdict ERROR; exit_code 137; reason lane 'small': cgroup resource event during execution (memory.events oom_kill +1; lane verdict forced to ERROR)"
reset_logs
FAKE_VERDICT_LINE=$LANE_OOM_LINE OOM_STEP=0 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/laneoom.out" 2>&1; rc=$?
[[ $rc == 76 ]] || fail "a lane-local cgroup OOM error exited $rc, expected 76"
contains "$ROOT/laneoom.out" 'INCONCLUSIVE-OOM' 'lane-local OOM evidence is attributed to this lane'
# A stream that simply ends with no terminal verdict is NOT an OOM: it could be a timeout,
# a cancel or a crash, and neither run-gate nor the runner classifies container OOMKilled.
reset_logs
FAKE_VERDICT_LINE='' FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/noverdict.out" 2>&1; rc=$?
[[ $rc == 1 ]] || fail "a failed lane with no terminal verdict exited $rc, expected its own 1"
not_contains "$ROOT/noverdict.out" 'INCONCLUSIVE-OOM' 'a missing verdict is not OOM evidence'
reset_logs
OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/sliceonly.out" 2>&1; rc=$?
[[ $rc == 1 ]] || fail "a slice delta alone must NOT be attributed to this lane (exit $rc, expected the lane's own 1)"
not_contains "$ROOT/sliceonly.out" 'INCONCLUSIVE-OOM' 'the shared slice delta is not this lane'"'"'s OOM evidence'
contains "$ROOT/sliceonly.out" 'slice_oom_kill_delta=2' 'the measured slice delta is still reported'
contains "$ROOT/sliceonly.out" 'no lane-local OOM evidence' 'the slice delta is reported as an unattributed WARNING'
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
# no terminal verdict for THIS lane plus a shared slice delta is still no attribution:
# the lane keeps its own exit code and the delta is an unattributed WARNING.
reset_logs
FAKE_VERDICT_LINE=$FAIL_LINE FAKE_LANE_LOG=$NOISE OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/noiseoom.out" 2>&1; rc=$?
[[ $rc == 1 ]] || fail "a quoted budget word in lane output must not turn a slice delta into attribution (exit $rc, expected 1)"
not_contains "$ROOT/noiseoom.out" 'INCONCLUSIVE-OOM' 'quoted lane words are not lane-local OOM evidence'
contains "$ROOT/noiseoom.out" 'no lane-local OOM evidence' 'the slice delta with no lane-local cause is a WARNING'
check_a_different_lane_verdict_is_not_success
not_contains "$ROOT/otherlane.out" 'BUDGET_EXCEEDED' 'another lane'"'"'s budget verdict is not printed as this lane'"'"'s'
reset_logs
FAKE_VERDICT_LINE="run-gate: lane 'small' verdict FAIL; exit_code 1; reason a test expected BUDGET_EXCEEDED" OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/reasonword.out" 2>&1; rc=$?
[[ $rc == 1 ]] || fail "a budget word inside a FAIL line's reason is not a budget verdict (exit $rc, expected 1)"
reset_logs
FAKE_VERDICT_LINE="note: run-gate: lane 'small' verdict BUDGET_EXCEEDED; exit_code 4" OOM_STEP=0 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/unanchored.out" 2>&1; rc=$?
# not run-gate's line -> no terminal verdict for this lane. Without a slice delta this is
# a plain failure, so the lane's own code stands and the tilted line is never promoted.
[[ $rc == 1 ]] || fail "a verdict line not at the line start is not run-gate's (exit $rc, expected 1)"
not_contains "$ROOT/unanchored.out" 'INCONCLUSIVE-OOM' 'an unanchored line is not a terminal verdict and not OOM attribution'
# The anchored-line rule is the ONLY thing that keeps a mid-line quote out of the verdict:
# a `/^[ \t]*run-gate:/`-style match (or an unanchored `index($0, prefix) >= 1`) would report
# the tilted line itself as this lane's verdict. Pin the unanchored text out of the report.
not_contains "$ROOT/unanchored.out" "verdict:  note: run-gate:" 'an unanchored line is never promoted to this lane'"'"'s verdict'
contains "$ROOT/unanchored.out" 'NO VERDICT LINE' 'a run with no anchored verdict prints NO VERDICT LINE'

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
# Run-Gate names a shard with the requested lane plus `.shard<K>of<N>`; it is
# still this invocation's verdict and must beat the independently measured OOM.
SHARD_BUDGET_LINE="run-gate: lane 'r2.shard0of3' verdict BUDGET_EXCEEDED; exit_code 137"
reset_logs
FAKE_VERDICT_LINE=$SHARD_BUDGET_LINE OOM_STEP=2 FAKE_RG_RC=4 rg gate-a proj r2 "$SHA" > "$ROOT/shard-budget.out" 2>&1; rc=$?
[[ $rc == 4 ]] || fail "a shard budget verdict exited $rc, expected 4"
contains "$ROOT/shard-budget.out" "verdict:  $SHARD_BUDGET_LINE" 'the shard verdict line is reported'
not_contains "$ROOT/shard-budget.out" 'INCONCLUSIVE-OOM' 'the shard budget verdict beats the slice delta'
SHARD_PASS_LINE="run-gate: lane 'r2.shard0of3' verdict PASS; exit_code 0"
reset_logs
FAKE_VERDICT_LINE=$SHARD_PASS_LINE OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj r2 "$SHA" > "$ROOT/shard-pass.out" 2>&1; rc=$?
[[ $rc == 0 ]] || fail "a shard PASS exited $rc, expected 0"
contains "$ROOT/shard-pass.out" "verdict:  SHARD PASS (not a full-run PASS; $SHARD_PASS_LINE)" \
  'a shard PASS is labelled distinct from a full-run PASS'
not_contains "$ROOT/shard-pass.out" "verdict:  $SHARD_PASS_LINE" 'a shard PASS is never printed as the run verdict'
for wrong_lane in r2x r2.other r2.shardXof3 r2.shard0ofX r2.shard0of3.extra; do
  reset_logs
  FAKE_VERDICT_LINE="run-gate: lane '$wrong_lane' verdict BUDGET_EXCEEDED; exit_code 4" \
    OOM_STEP=2 FAKE_RG_RC=4 rg gate-a proj r2 "$SHA" > "$ROOT/wrong-shard.out" 2>&1; rc=$?
  # no terminal verdict for r2 and a slice delta: unattributed, so the lane's own code stands
  [[ $rc == 4 ]] || fail "a budget line for '$wrong_lane' counted as r2 (exit $rc, expected 4)"
done
reset_logs
FAKE_VERDICT_LINE=$FAIL_LINE OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/realoom.out" 2>&1; rc=$?
[[ $rc == 1 ]] || fail "a shared slice delta with a FAIL verdict must keep the lane's 1 (got $rc)"
not_contains "$ROOT/realoom.out" 'INCONCLUSIVE-OOM' 'the shared slice delta is never attributed to one lane'
# the lane's OWN cgroup error line is attribution, and it beats a plain FAIL reason
reset_logs
FAKE_VERDICT_LINE=$LANE_OOM_LINE OOM_STEP=2 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/laneoomdelta.out" 2>&1; rc=$?
[[ $rc == 76 ]] || fail "a lane-local OOM line exited $rc, expected 76"
contains "$ROOT/laneoomdelta.out" 'INCONCLUSIVE-OOM' 'a lane-local cgroup OOM line is attribution'
# a lane-local pids-max trip is NOT an OOM (fork-bomb guard, not memory)
reset_logs
FAKE_VERDICT_LINE="run-gate: lane 'small' verdict ERROR; exit_code 1; reason lane 'small': cgroup resource event during execution (pids.events max +3; lane verdict forced to ERROR)" \
  OOM_STEP=0 FAKE_RG_RC=1 rg gate-a proj small "$SHA" > "$ROOT/pidsmax.out" 2>&1; rc=$?
[[ $rc == 1 ]] || fail "a pids-max cgroup error must keep its code (exit $rc, expected 1)"
not_contains "$ROOT/pidsmax.out" 'INCONCLUSIVE-OOM' 'a pids.max trip is not an OOM'
reset_logs
FAKE_RG_RC=75 rg gate-a proj small "$SHA" > /dev/null 2>&1; rc=$?
[[ $rc == 75 ]] || fail "the runner's PSI refusal (75) must pass through, got $rc"

# A refusal with no meta.json must not read or copy a same-named record already in the shared output tree.
reset_logs
FAKE_NO_RECORD=1 FAKE_FOREIGN_OUT="$ROOT/controller/remote-gates" \
  rg gate-a proj small "$SHA" > "$ROOT/no-record.out" 2>&1; rc=$?
[[ $rc == 2 ]] || fail "a runner refusal without its own record exited $rc, expected 2"
contains "$ROOT/no-record.out" 'run record: NOT CREATED' 'the refusal says it did not create a run record'
contains "$ROOT/no-record.out" 'verdict:  NO RUN RECORD CREATED' 'the refusal does not present a verdict'
contains "$ROOT/no-record.out" 'verdicts: 0 JSON file(s) copied' 'the refusal reports no copied artifacts'
not_contains "$ROOT/no-record.out" 'FOREIGN-' 'the refusal output does not read a foreign record'
foreign_name=$(python3 - "$RG_LOG" <<'PY'
import json, sys
row = json.loads(open(sys.argv[1], encoding="utf-8").readline())
print(row[row.index("--name") + 1])
PY
)
[[ -f $ROOT/controller/remote-gates/$foreign_name/lane.log ]] || fail 'the foreign record fixture was not created'
contains "$ROOT/controller/remote-gates/$foreign_name/job.log" 'FOREIGN-RECORD-SENTINEL' 'the foreign record remains available untouched'
[[ $(find "$ROOT/controller/logs" -name '*.verdict-*.json' | wc -l) == 0 ]] || fail 'a refusal copied a foreign verdict artifact'
final=$(sed -n 's/^log: *//p' "$ROOT/no-record.out")
[[ -f $final ]] || fail 'the refusal log was not written'
not_contains "$final" 'FOREIGN-' 'the refusal log does not include a foreign record'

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

# The exit contract is a human-facing compatibility fact: keep the feature, rationale and adoption links live.
README_SOURCE=$SCRIPT_DIR/../README.md
DESIGN_SOURCE=$SCRIPT_DIR/../docs/DESIGN-GUIDE.md
CONSUMERS_SOURCE=$SCRIPT_DIR/../docs/CONSUMERS.md
contains "$README_SOURCE" 'docs/DESIGN-GUIDE.md#why-remote-gate-requires-a-pinned-bound-pass' \
  'README links the remote-gate PASS rationale'
contains "$README_SOURCE" 'docs/CONSUMERS.md#run-one-lane-on-a-remote-gate-worker' \
  'README links the worked remote-gate invocation'
contains "$CONSUMERS_SOURCE" '../README.md#run-one-lane-on-a-remote-gate-worker' \
  'consumer guide links the remote-gate feature surface'
contains "$CONSUMERS_SOURCE" 'DESIGN-GUIDE.md#why-remote-gate-requires-a-pinned-bound-pass' \
  'consumer guide links the remote-gate rationale'
anchor_of() {
  awk -v target="$2" '
    /^## / {
      title = tolower(substr($0, 4))
      gsub(/[^a-z0-9]+/, "-", title)
      sub(/^-/, "", title); sub(/-$/, "", title)
      if (title == target) found = 1
    }
    END { exit !found }
  ' "$1"
}
anchor_of "$DESIGN_SOURCE" 'why-remote-gate-requires-a-pinned-bound-pass' || fail 'the remote-gate design anchor has no matching heading'
anchor_of "$CONSUMERS_SOURCE" 'run-one-lane-on-a-remote-gate-worker' || fail 'the remote-gate consumer anchor has no matching heading'
anchor_of "$README_SOURCE" 'run-one-lane-on-a-remote-gate-worker' || fail 'the remote-gate README anchor has no matching heading'
contains "$README_SOURCE" 'a missing,' 'README documents fail-closed missing verdicts'
contains "$CONSUMERS_SOURCE" 'Missing or unrecognized verdict evidence is non-zero' \
  'consumer guidance documents fail-closed verdict handling'

# --- the EXIT MAP must agree with the code, and it did not twice -------------------
# Two consecutive review rounds found the map describing behaviour the code does not
# have: first exit 76 as a shared-slice OOM (the code needs LANE-LOCAL evidence), then
# 76 without the nonzero-runner-status condition the code also requires. A reader
# following that map attributes a neighbour's OOM to this lane, or expects 76 where
# the fallback returns 1. A comment that disagrees with the code is a defect with a
# longer life than the code bug, so it gets a guard rather than another review round.
# Each condition below is quoted from the CODE site, not restated as prose: the test
# reads the same lines a reader would.
LANG_NOTES=$SCRIPT_DIR/../remote-gate.sh
# ANCHORED, not a fixed line range (the R4 re-review: `sed -n '20,36p'` covers the text
# TODAY but an ordinary insertion drifts it onto the wrong text or fails for a
# layout change that is not a defect). The map is the run of leading `#` lines that ends
# at the first non-comment line -- that IS its boundary in this file.
map_text=$(awk 'NR==1{next} /^#/{print; next} {exit}' "$LANG_NOTES")
[[ -n $map_text ]] || fail 'the exit-map comment block could not be located in remote-gate.sh'
# The README paragraph is located by the phrase that introduces the exit codes, up to
# the blank line that ends the paragraph -- so the guard reads the SECTION, not offsets.
readme_text=$(awk '/^`run-gate.commit=<sha>` plus the copied|Exit codes also include/{f=1}
                  f{print} f&&/^$/{exit}' "$README_SOURCE")
[[ -n $readme_text ]] || fail 'the README exit-code paragraph could not be located'
# EVERY meaningful clause is asserted SEPARATELY, because a positive match in one
# statement must not mask a CONTRADICTION in another: the condition is stated twice in
# the header, and a guard satisfied by either would stay green while one went wrong.
grep -qiE 'nonzero (runner )?status|at rc 0|rc 0' <<< "$map_text" \
  || fail 'the exit map does not state that 76 requires a nonzero runner status'
if grep -qi '76' <<< "$map_text" && ! grep -qi 'oom_kill' <<< "$map_text"; then
  fail 'the exit map names 76 but not its lane-local oom_kill evidence'
fi
if ! grep -qi 'WARNING' <<< "$map_text" || ! grep -qi 'never causes 76' <<< "$map_text"; then
  fail 'the exit map does not state the shared slice delta is a warning that never causes 76'
fi
# A CONTRADICTION check: no statement may describe 76 as a SHARED-delta OOM (the first
# rejected wording). "shared ... measured by" near 76 is that claim in its old shape.
# Applied to BOTH the map AND the README (the confirmation review caught the README
# half missing: it changed the README's 76 clause to a shared-delta claim, left the
# later "never causes 76" warning intact, and this guard still passed -- because it
# only scanned `map_text`. A contradiction in ONE of the two documents is a defect
# even when the other is correct: a reader follows whichever they open.)
# LIMIT, stated rather than guessed at: the pattern reads 76 BEFORE the shared/slice
# words, which is the shape the first rejected wording had ("76 ... a shared slice ...
# measured by"). A sentence that names the OOM clause FIRST and puts 76 after it
# escapes this check; a second regex for the reversed order was tried and rejected,
# because matching prose in both directions invents false positives on correct text.
# The clause-level greps above are the positive half; this one catches the known
# regression shape, not every conceivable phrasing.
for document in "$map_text" "$readme_text"; do
  if grep -qiE '76.*(shared|slice)[^.]*(measured by|delta)[^.]*OOM' <<< "$document"; then
    fail 'a document still describes 76 as a shared-slice-delta OOM (the map or the README)'
  fi
done
grep -qiE 'nonzero (runner )?status|at rc 0' <<< "$readme_text" \
  || fail 'the README does not state that 76 requires a nonzero runner status'
grep -qi 'never causes 76' <<< "$readme_text" \
  || fail 'the README does not state the shared slice delta never causes 76'
# BOTH maps must list the exceptions in the order the CODE applies them. The earlier
# guard checked only the code's order (it would stay green if the MAP reordered), so
# this now reads the map's own order and compares it to the code's.
code_order=$(awk '/if \(\( run_created && rc != 0 \)\) && \(\( lane_oom \)\)/{o=NR}
                  /if \(\( pass_unbound \)\); then exit 3/{p=NR}
                  /if \(\( run_created && unknown_lane_refusal \)\)/{u=NR}
                  END { print (o && p && u && o < p && p < u) ? "76,3,2" : "wrong" }' "$LANG_NOTES")
[[ $code_order == 76,3,2 ]] || fail "the code does not apply the exceptions 76 -> 3 -> 2 (got $code_order)"
# The MAP states the order in ONE sentence ("...applied in this order BEFORE that rule:
# lane-local OOM is 76, an unbound PASS is 3, and a verified unknown-lane ... is 2"),
# so the guard asserts THAT sentence, by character offset -- line numbers cannot tell
# two exceptions named on the SAME line apart. (An earlier version built its "order"
# from the CODE and could never fail when the MAP reordered; the R4 re-review caught it.)
# The sentence WRAPS across comment lines, so it is joined into one line before matching:
# grepping a single physical line found "76 ... 3" and never saw the "unknown-lane ... 2".
# shellcheck disable=SC2001 # a LINE-ANCHORED, repeated strip is not a plain substring replace
map_joined=$(sed 's/^#\s*//' <<< "$map_text" | tr '\n' ' ' | tr -s ' ')
# UP TO THE PERIOD, not to end-of-block: the rest of the map mentions "unknown-lane" in
# unrelated prose, so a greedy match made the order check pass no matter the order.
order_sentence=$(grep -oE 'applied in this order[^.]*' <<< "$map_joined" || true)
[[ -n $order_sentence ]] || fail 'the exit map does not state the order the exceptions are applied in'
[[ $order_sentence == *76* && $order_sentence == *'unbound PASS'* && $order_sentence == *unknown-lane* ]] \
  || fail 'the order sentence does not name all three exceptions'
# THE ORDER, read as three strictly increasing byte offsets in the sentence itself.
# Written this way deliberately: my first version built an "order" out of the residual
# substrings and stayed green when the sentence was reordered, because an unmatched
# pattern leaves the string unchanged -- a check that cannot fail is not a witness.
offset_of() { local hay=$1 needle=$2; [[ $hay == *"$needle"* ]] || return 1
  local head=${hay%%"$needle"*}; printf '%s' "${#head}"; }
o76=$(offset_of "$order_sentence" 76) || fail 'the order sentence does not name 76'
o3=$(offset_of "$order_sentence" 'unbound PASS') || fail 'the order sentence does not name unbound PASS'
o2=$(offset_of "$order_sentence" unknown-lane) || fail 'the order sentence does not name unknown-lane'
(( o76 < o3 && o3 < o2 )) \
  || fail "the exit map lists the exceptions out of the code's order (76@$o76, 3@$o3, 2@$o2)"
# The code's real order must match: 76's branch precedes pass_unbound's, which precedes
# the unknown-lane branch. Read from the code, compared to the sentence asserted above.
code_order=$(awk '/if \(\( run_created && rc != 0 \)\) && \(\( lane_oom \)\)/{o=NR}
                  /if \(\( pass_unbound \)\); then exit 3/{p=NR}
                  /if \(\( run_created && unknown_lane_refusal \)\)/{u=NR}
                  END { printf "%s", (o && p && u && o < p && p < u) ? "76,3,2" : "wrong" }' "$LANG_NOTES")
[[ $code_order == 76,3,2 ]] || fail "the code does not apply the exceptions 76 -> 3 -> 2 (got $code_order)"

# --- AGC-55 (iii) LIVENESS. A run that STOPS heartbeating must be distinguishable from one that is working using
# only what the CALLER can read: the record in the run directory, the caller's log line, and the states' names.
# The worker stamp comes from the fake ssh: ADVANCE returns a new stamp each read, FREEZE the same one (file-driven,
# so no assertion measures time). RG_WAIT_READS holds the fake runner until the record reached the expected count.
liveness_record() { find "$ROOT/controller/remote-gates" -name heartbeat 2>/dev/null | head -1; }
reset_logs; rm -f "$HB_STATE"
OOM_STEP=0 FAKE_RG_RC=0 HB_MODE=advance RG_WAIT_READS=4 RG_LIVENESS_DIR="$CONTROLLER_HOME/remote-gate-liveness" \
  rg gate-a proj plain "$SHA" > "$ROOT/live-working.out" 2>&1 || { tail -20 "$ROOT/live-working.out" >&2; fail 'a working run failed'; }
hb=$(liveness_record)
[[ -n $hb ]] || fail 'the run directory carries no heartbeat: a caller cannot see the run is alive'
contains "$hb" 'state=working' 'a working run records state=working'
contains "$hb" 'worker=present' 'a working run records the worker heartbeat as present'
contains "$hb" 'phase=lane' 'the record names the worker phase'
not_contains "$ROOT/live-working.out" 'liveness: STALLED' 'a working run is not reported as stalled'
contains "$ROOT/live-working.out" 'liveness:  worker heartbeat present (phase lane, working)' 'the caller log carries the liveness summary'
contains "$ROOT/live-working.out" 'liveness record: ' 'the caller is told where the record lives'
# WEDGED: the same stamp over and over. The record says `state=stalled` after STALL_READS unchanged reads and the log
# says it once -- the two states differ in a field a caller reads, never in "silence".
reset_logs; rm -f "$HB_STATE"
OOM_STEP=0 FAKE_RG_RC=0 HB_MODE=freeze RG_WAIT_READS=4 RG_LIVENESS_DIR="$CONTROLLER_HOME/remote-gate-liveness" \
  rg gate-a proj plain "$SHA" > "$ROOT/live-wedged.out" 2>&1 || fail 'a wedged-fixture run failed'
hb=$(liveness_record)
[[ -n $hb ]] || fail 'a wedged run directory carries no heartbeat'
contains "$hb" 'state=stalled' 'a wedged run is distinguishable from a working one: state=stalled'
contains "$hb" 'unchanged=3' 'the record counts the consecutive unchanged reads'
contains "$ROOT/live-wedged.out" 'liveness: STALLED — the worker heartbeat has not advanced for 2 reads' 'the caller log says the worker stopped advancing'
contains "$ROOT/live-wedged.out" 'liveness:  worker heartbeat present (phase lane, stalled)' 'the summary names the stalled state'
[[ "$(grep -c 'liveness: STALLED' "$ROOT/live-wedged.out")" == 1 ]] || fail 'a stall must be announced once, not on every read'
# UNREACHABLE is a different fact from stalled: a failed read is not an observation of a dead worker.
reset_logs; rm -f "$HB_STATE"
FAKE_SSH_RC=1 OOM_STEP=0 FAKE_RG_RC=0 RG_WAIT_READS=4 RG_LIVENESS_DIR="$CONTROLLER_HOME/remote-gate-liveness" \
  rg gate-a proj plain "$SHA" > "$ROOT/live-unreachable.out" 2>&1 || fail 'a run whose host reads fail also failed'
hb=$(liveness_record)
contains "$hb" 'state=unreachable' 'an unreadable heartbeat is recorded as unreachable'
contains "$hb" 'worker=unreachable' 'the worker is named unreachable, not absent and not stalled'
not_contains "$hb" 'state=stalled' 'a failed read is NOT reported as a stalled worker'

# --- AGC-55 (ii) DUPLICATE REFUSAL. A second launch of the same (project_dir, lane) while the first is LIVE is REFUSED
# with exit 79 naming the first run. On the pre-fix code it launched, and the two clients then streamed the same live
# log -- the duplicate looked like success.
rm -f -- "$ROOT/controller/remote-gate-claims"/*.json
reset_logs; rm -f "$ROOT/release1"
mkfifo "$ROOT/ready1"
OOM_STEP=0 FAKE_RG_RC=0 RG_READY_FIFO=$ROOT/ready1 RG_RELEASE_FILE=$ROOT/release1 RG_DONE_FIFO=$ROOT/done1 \
  rg gate-a proj plain "$SHA" > "$ROOT/dup-first.out" 2>&1 &
first_pid=$!
IFS= read -r first_runner < "$ROOT/ready1" || fail 'the first run never announced itself'
[[ -n $first_runner ]] || fail 'the first run announced no pid'
first_claim=$(ls "$ROOT/controller/remote-gate-claims")
first_name=${first_claim%.json}
[[ -n $first_name ]] || fail 'the first run wrote no claim'
# The claim names the wrapper PROCESS (`rg ... &` puts the background subshell one pid below it), so the owner is read
# from the claim itself, never from the test's own $!.
first_owner=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["pid"])' "$ROOT/controller/remote-gate-claims/$first_claim")
second_rc=0
OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj plain "$SHA" > "$ROOT/dup-second.out" 2>&1 || second_rc=$?
[[ $second_rc == 79 ]] || fail "a duplicate launch exited $second_rc, expected 79 (refused, naming the live run)"
contains "$ROOT/dup-second.out" 'remote-gate.sh: REFUSED: a LIVE run already holds this (project_dir, lane)' 'a duplicate is refused by a line that says what it is'
contains "$ROOT/dup-second.out" "existing run: $first_name" 'the refusal names the existing run'
contains "$ROOT/dup-second.out" "project:lane: proj:plain" 'the refusal names the key it refused on'
contains "$ROOT/dup-second.out" "owner:        pid $first_owner (alive)" 'the refusal names the live owner, proven by its process start time'
contains "$ROOT/dup-second.out" 'pass --adopt to launch anyway' 'the refusal names the escape'
[[ ! -e $RG_LOG.$first_name ]] || fail 'the refused duplicate reached the runner'
# --adopt is the explicit opt-in: it launches anyway and says which live run this launch shares. The first run is
# STILL LIVE here, so the record it names is a live one.
adopt_rc=0
OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj plain "$SHA" --adopt > "$ROOT/dup-adopt.out" 2>&1 || adopt_rc=$?
[[ $adopt_rc == 0 ]] || fail "--adopt exited $adopt_rc, expected 0 (the duplicate is launched)"
contains "$ROOT/dup-adopt.out" "remote-gate.sh: --adopt: a run for proj:plain is already LIVE ($first_name" '--adopt says which live run it shares'
[[ $(grep -c 'REFUSED' "$ROOT/dup-adopt.out") == 0 ]] || fail '--adopt must not refuse'
# the first run finishes normally once the test releases it
: > "$ROOT/release1"
wait "$first_pid" || fail 'the first run failed after its release'
first_pid=
contains "$ROOT/dup-first.out" 'verdict:  run-gate: lane' 'the first run still reports its own verdict'
# A DIFFERENT COMMIT IS NOT A DUPLICATE (CTL-62). Gating two commits of one lane at the same time is
# routine and the slot locks admit both, so refusing the second made the wrapper contradict its own
# admission: it named a run the caller was not duplicating, and the caller had to --adopt past a
# refusal that should never have fired. On the pre-fix code this exits 79.
reset_logs; rm -f "$ROOT/release2"; mkfifo "$ROOT/ready2"
# SHA is the FIRST commit (captured before the fixture's second commit), so the OTHER commit
# in this repo is HEAD. Both exist and neither is an ancestor-only trick.
OTHER_SHA=$(git -C "$ROOT/repo" rev-parse HEAD)
if [[ $OTHER_SHA == "$SHA" ]]; then
  skip 'a different-commit duplicate case (the fixture repo has only one commit)'
else
  OOM_STEP=0 FAKE_RG_RC=0 RG_READY_FIFO=$ROOT/ready2 RG_RELEASE_FILE=$ROOT/release2 RG_DONE_FIFO=$ROOT/done2 \
    rg gate-a proj plain "$SHA" > "$ROOT/dup-sha-first.out" 2>&1 &
  second_pid=$!
  IFS= read -r other_runner < "$ROOT/ready2" || fail 'the sha fixture run never announced itself'
  [[ -n $other_runner ]] || fail 'the sha fixture run announced no pid'
  other_rc=0
  OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj plain "$OTHER_SHA" > "$ROOT/dup-other-sha.out" 2>&1 || other_rc=$?
  [[ $other_rc == 0 ]] || fail "a different commit of a LIVE lane exited $other_rc, expected 0 (not a duplicate)"
  not_contains "$ROOT/dup-other-sha.out" 'REFUSED' 'a different commit must not be refused as a duplicate'
  : > "$ROOT/release2"
  wait "$second_pid" || fail 'the sha fixture run failed after its release'
  second_pid=
fi

# A FINISHED run blocks nobody: re-running the same lane in the same worktree is routine.
reset_logs
OOM_STEP=0 FAKE_RG_RC=0 rg gate-a proj plain "$SHA" > "$ROOT/dup-after.out" 2>&1 || fail 'a re-run after a finished run was refused'
not_contains "$ROOT/dup-after.out" 'REFUSED' 'a finished run is not a live duplicate'

echo 'PASS remote-gate wrapper'
