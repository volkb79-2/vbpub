#!/usr/bin/env bash
# AGC-56: remote-gate ADMISSION OCCUPANCY is a RECORD read from the flock, never an inference from an mtime.
#
# The defect this witnesses: admission state exists only as flocks on
# $CONTROLLER_HOME/remote-gate-locks/<host>.{admit,slot<N>}, nothing exposed it, and every "who holds this
# host" question therefore fell back to a file mtime -- which is wrong in BOTH directions (measured
# 2026-12-16: v1001.slot1..3 and slot4 all carried 11:17:31 and slots 1-3 were HELD while slot4 was FREE) --
# or to /proc/locks, which reported provably held inodes as free. `remote-gate.sh status --occupancy` is the
# only supported read: it takes each slot's flock with -n and DROPS it at once, so it can never become the
# holder the next lane waits on.
#
# Here a REAL acquisition (the dry-run hold path of remote-gate.sh, not a hand-written fake) takes a slot and
# writes the holder record; the read verb is asked while that holder is alive; then the holder is released and
# the record's removal and the STALE-RECORD case are asserted. The holder announces itself through a FIFO and
# ends only when the test writes its release FIFO, so no assertion depends on a clock or on how fast the host
# is. THIS FILE IS NOT tests/test-gate-slots.sh: that one covers LOCAL gate-run.sh slots (CTL-33) and its
# flock files are unrelated to remote-gate admission.
set -uo pipefail
# Every check builds its own controller root; the caller's ambient controller configuration must not decide
# anything here.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset CONTROLLER_REMOTE_GATE_HOSTS CONTROLLER_REMOTE_HOSTS_FILE CONTROLLER_HOST_API_CHECK_REQUIRED CONTROLLER_REMOTE_API_CHECK
unset CONTROLLER_REMOTE_PYTHON CONTROLLER_REMOTE_GATE_WORKROOT CONTROLLER_REMOTE_GATE_PY CONTROLLER_REMOTE_GATE_PY_REF
unset CONTROLLER_REMOTE_REPO_NAME CONTROLLER_REMOTE_SLOTS CONTROLLER_REMOTE_BUDGET_MB CONTROLLER_REMOTE_WEIGHTS_FILE
unset CONTROLLER_REMOTE_WEIGHT_MB CONTROLLER_REMOTE_SLOT_WAIT_S CONTROLLER_REMOTE_DRYRUN CONTROLLER_REMOTE_DRY_HOLD
unset CONTROLLER_REMOTE_OUT CONTROLLER_REMOTE_WAIT_PSI REMOTE_GATE_V1001_SLOTS REMOTE_GATE_V1001_BUDGET_MB
unset REMOTE_GATE_WEIGHT_MB REMOTE_GATE_SLOT_WAIT_S REMOTE_GATE_WAIT_PSI REMOTE_GATE_DRYRUN REMOTE_GATE_DRY_HOLD REMOTE_GATE_PY
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# The throwaway kit copied below has no agctl/src beside it; the typed controller config
# (TOML source, default since Step 6) resolves the checkout source through AGCTL_SRC, the
# same seam a copied kit elsewhere in this suite uses.
AGCTL_SRC=$(cd -- "$SCRIPT_DIR/../../../agctl/src" && pwd -P)
export AGCTL_SRC
RG_SCRIPT=${REMOTE_GATE_SCRIPT:-$SCRIPT_DIR/../remote-gate.sh}
CTL_SCRIPT=${CTL_SCRIPT:-$SCRIPT_DIR/../ctl}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-gate-occupancy-test.XXXXXX")
ROOT=$(cd -- "$ROOT" && pwd -P)   # the wrapper and the verb report physical paths; compare the same spelling
HOLDER_PIDS=()
cleanup() {
  # A failing check can leave its holder blocked on the release FIFO: end it with the test (exact PIDs this
  # test started, never a pattern).
  local pid
  for pid in "${HOLDER_PIDS[@]}"; do [[ -z $pid ]] || kill "$pid" 2>/dev/null; done
  [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"
}
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() {
  [[ -e $1 ]] || return 0
  grep -qF -- "$2" "$1"
  local grep_rc=$?
  case $grep_rc in
    0) fail "$3 (unexpected: $2)" ;;
    1) return 0 ;;
    *) fail "$3 (could not read: $1)" ;;
  esac
}

mkdir -p "$ROOT/home" "$ROOT/controller/remote-gate-locks" "$ROOT/bin" "$ROOT/repo/proj"
# The fake `sleep` IS the dry-run holder's pause: it announces the hold on a FIFO and ends only when the test
# writes the release FIFO. Nothing here counts seconds.
cat > "$ROOT/bin/sleep" <<'SH'
#!/usr/bin/env bash
set -uo pipefail
printf 'ready\n' > "$FAKE_HOLD_READY"
IFS= read -r _ < "$FAKE_HOLD_RELEASE"
exit 0
SH
chmod +x "$ROOT/bin/sleep"
python3 - "$ROOT/controller/hosts.local.json" <<'PY'
import json, pathlib, sys
row = {"ssh": ["/bin/true", "v1001"], "guard": "test 1 = 1"}
pathlib.Path(sys.argv[1]).write_text(json.dumps({"hosts": {"v1001": row}}))
PY
git -C "$ROOT/repo" init -q -b main
git -C "$ROOT/repo" config user.email test@example.invalid
git -C "$ROOT/repo" config user.name test
: > "$ROOT/repo/proj/run-gate.toml"
git -C "$ROOT/repo" add -A
git -C "$ROOT/repo" commit -q -m first

export PATH="$ROOT/bin:$PATH" HOME="$ROOT/home" CONTROLLER_HOME="$ROOT/controller" CONTROLLER_REPO="$ROOT/repo"
export CONTROLLER_REMOTE_GATE_HOSTS=v1001 CONTROLLER_REMOTE_SLOTS=4 CONTROLLER_REMOTE_BUDGET_MB=4096
export CONTROLLER_REMOTE_WEIGHT_MB=1024 CONTROLLER_REMOTE_SLOT_WAIT_S=60 CONTROLLER_REMOTE_PYTHON=python3
export CONTROLLER_REMOTE_DRYRUN=1 CONTROLLER_REMOTE_DRY_HOLD=600
export FAKE_HOLD_READY="$ROOT/hold-ready" FAKE_HOLD_RELEASE="$ROOT/hold-release"
mkfifo "$FAKE_HOLD_READY" "$FAKE_HOLD_RELEASE"
mkfifo "$ROOT/watch-release"
# A watcher keeps a WRITER open on the ready FIFO for the moment the test reads it. Without one, a holder
# that died before opening the FIFO would make the test's read wait for a writer that never comes; with it,
# the read's -t hang guard can turn that into a red. The PASS path is the holder's own write -- no assertion
# below waits on elapsed time.
( exec 9>"$FAKE_HOLD_READY"; IFS= read -r _ < "$ROOT/watch-release" ) &
watcher=$!
HOLDER_PIDS+=("$watcher")

occ() { bash "$RG_SCRIPT" status --occupancy "$@"; }
SLOT_DIR=$ROOT/controller/remote-gate-locks
slot1=$SLOT_DIR/v1001.slot1
record1=$slot1.holder

# --- 1. a real acquisition takes the slot and writes the record beside it -------------------------
bash "$RG_SCRIPT" v1001 proj lane HEAD > "$ROOT/holder.out" 2>&1 &
rg_pid=$!
HOLDER_PIDS+=("$rg_pid")
# The holder's fake sleep writes the ready line. The timeout is a hang guard for a BROKEN holder only (the
# watcher above keeps the open() from blocking); the sync itself is that write.
IFS= read -r -t 60 _ < "$FAKE_HOLD_READY" || fail 'the dry-run holder never reached its hold'
[[ -f $record1 ]] || { cat "$ROOT/holder.out" >&2; fail 'the holder wrote no holder record beside its slot'; }
contains "$record1" "pid=$rg_pid" 'the holder record names the acquiring pid'
contains "$record1" 'run=rgw-' 'the holder record names the run'
contains "$record1" 'weight=1024' 'the holder record names the admission weight'
contains "$record1" "controller_home=$ROOT/controller" 'the holder record names the controller home (two-home reconciliation)'
grep -Eq '^started_utc=[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$' "$record1" \
  || fail 'the holder record does not carry an ISO UTC started_utc'
grep -Eq '^slot=1$' "$record1" || fail 'the holder record does not name the slot it is about'

# --- 2. the read verb reports HELD with that holder, and the read holds nothing --------------------
# The host table is moved away for this call: the read is LOCAL state, so it must not need a host table, a
# repository, a lane or a ssh contact.
mv -- "$ROOT/controller/hosts.local.json" "$ROOT/hosts.local.json.away"
occ v1001 > "$ROOT/occ-held.out" 2> "$ROOT/occ-held.err" || fail 'status --occupancy failed while a slot was held'
mv -- "$ROOT/hosts.local.json.away" "$ROOT/controller/hosts.local.json"
contains "$ROOT/occ-held.out" "v1001 slot1: HELD pid=$rg_pid run=rgw-" 'occupancy reports HELD with the holder pid and run'
contains "$ROOT/occ-held.out" 'weight=1024' 'occupancy reports the holder weight'
contains "$ROOT/occ-held.out" 'pid-state=present' 'occupancy says the recorded pid is present'
contains "$ROOT/occ-held.out" 'v1001 slot2: FREE' 'an untouched slot is reported FREE'
contains "$ROOT/occ-held.out" 'v1001: 1 of 4 listed slot(s) held' 'the per-host count agrees'
not_contains "$ROOT/occ-held.out" 'slot1: FREE' 'a held slot was reported FREE'
not_contains "$ROOT/occ-held.out" 'STALE-RECORD' 'a live holder record was reported stale'
# A reader that kept the flock it took would leave the slot held by ITSELF: the holder's own lock must be the
# only thing standing between this probe and the slot.
flock -n "$slot1" true && fail 'the occupancy read left the slot free: it did not see a real holder'
[[ -d /proc/$rg_pid ]] || fail 'the holder died while it should still hold the slot'

# --- 3. release removes the record, and the slot reads FREE ----------------------------------------
printf 'release\n' > "$FAKE_HOLD_RELEASE"
wait "$rg_pid" || fail 'the dry-run holder exited non-zero'
HOLDER_PIDS[1]=''
[[ ! -e $record1 ]] || fail 'the holder record survived the release'
occ v1001 > "$ROOT/occ-free.out" 2>&1 || fail 'status --occupancy failed after the release'
contains "$ROOT/occ-free.out" 'v1001 slot1: FREE' 'the released slot is reported FREE'
not_contains "$ROOT/occ-free.out" 'v1001 slot1: HELD' 'the released slot is still reported HELD'
not_contains "$ROOT/occ-free.out" 'STALE-RECORD' 'a released slot left a stale record'

# --- 4. a surviving record over a FREE flock is STALE-RECORD, never HELD ---------------------------
# A killed writer that never reached its release leaves the record behind. The recorded pid here is ALIVE
# (this shell), which is exactly the case that must not be believed: the flock is the truth.
printf 'pid=%s\nrun=rgw-killed\nweight=1024\nstarted_utc=2026-12-16T11:17:31Z\nhost=v1001\nslot=3\ncontroller_home=%s\n' \
  "$$" "$ROOT/controller" > "$SLOT_DIR/v1001.slot3.holder"
occ v1001 > "$ROOT/occ-stale.out" 2>&1 || fail 'status --occupancy failed with a stale record present'
contains "$ROOT/occ-stale.out" 'v1001 slot3: FREE STALE-RECORD' 'a free slot with a surviving record is reported STALE-RECORD'
not_contains "$ROOT/occ-stale.out" 'v1001 slot3: HELD' 'a free slot with a surviving record was reported HELD'
contains "$ROOT/occ-stale.out" "pid=$$" 'the reading names the recorded pid'
contains "$ROOT/occ-stale.out" 'pid-state=present' 'the reading reports the live-looking recorded pid'
# The same answer for a recorded pid that no longer exists (the reaped holder): stale either way.
printf 'pid=%s\nrun=rgw-killed\nweight=1024\nstarted_utc=2026-12-16T11:17:31Z\nhost=v1001\nslot=4\ncontroller_home=%s\n' \
  "$rg_pid" "$ROOT/controller" > "$SLOT_DIR/v1001.slot4.holder"
occ v1001 > "$ROOT/occ-stale-dead.out" 2>&1 || fail 'status --occupancy failed with a dead-pid record present'
contains "$ROOT/occ-stale-dead.out" 'v1001 slot4: FREE STALE-RECORD' 'a record naming a dead pid is STALE-RECORD too'
not_contains "$ROOT/occ-stale-dead.out" 'v1001 slot4: HELD' 'a record naming a dead pid was reported HELD'

# --- 5. a slot file that cannot be read is NOT an occupied slot -----------------------------------
# The estate's absence-for-emptiness trap: a failed comparison must never be reported as "held". A root run
# cannot make its own file unreadable, so this case is asserted only as a non-root identity.
rm -f -- "$SLOT_DIR/v1001.slot3.holder" "$SLOT_DIR/v1001.slot4.holder"
if [[ $(id -u) != 0 ]]; then
  : > "$SLOT_DIR/v1001.slot2"
  chmod 000 "$SLOT_DIR/v1001.slot2"
  occ v1001 > "$ROOT/occ-unreadable.out" 2>&1 || fail 'status --occupancy failed on an unreadable slot file'
  contains "$ROOT/occ-unreadable.out" 'v1001 slot2: UNREADABLE' 'an unreadable slot file is reported UNREADABLE'
  not_contains "$ROOT/occ-unreadable.out" 'v1001 slot2: HELD' 'an unreadable slot file was reported HELD'
  chmod 644 "$SLOT_DIR/v1001.slot2"
else
  echo 'INFO: running as root, so the unreadable-slot case cannot be constructed and is not asserted'
fi

# --- 6. every allow-listed host is read when no host is named, and ctl only forwards ----------------
CONTROLLER_REMOTE_GATE_HOSTS='v1001 v1002' occ > "$ROOT/occ-all.out" 2>&1 || fail 'status --occupancy failed for the allow-list'
contains "$ROOT/occ-all.out" 'v1001: 0 of 4 listed slot(s) held' 'the allow-list read covers v1001'
contains "$ROOT/occ-all.out" 'v1002: 0 of 4 listed slot(s) held' 'the allow-list read covers v1002'
# `ctl` must FORWARD, not reimplement: a throwaway kit whose `ctl` has this script as its sibling is run,
# and its output must equal that sibling's own output word for word. (Comparing against the kit's own copy,
# not a fixed path, is also what lets a `REMOTE_GATE_SCRIPT` mutant be judged by this file.)
kit=$ROOT/kit
mkdir -p "$kit"
cp -- "$CTL_SCRIPT" "$kit/ctl"
cp -- "$RG_SCRIPT" "$kit/remote-gate.sh"
cp -- "$(dirname -- "$RG_SCRIPT")/lib.sh" "$kit/lib.sh"
a=$(bash "$kit/ctl" gate-slots v1001 2>&1) || fail 'ctl gate-slots failed'
b=$(bash "$kit/remote-gate.sh" status --occupancy v1001 2>&1) || fail 'remote-gate.sh status --occupancy failed'
[[ $a == "$b" ]] || fail 'ctl gate-slots differs from remote-gate.sh status --occupancy: it is a pass-through, not a second reader'
# A bad host alias is a usage refusal, not a path built from caller text.
bash "$RG_SCRIPT" status --occupancy 'v1001/../x' >/dev/null 2>&1; [[ $? -eq 2 ]] || fail 'an invalid host alias was not refused with 2'
bash "$RG_SCRIPT" status >/dev/null 2>&1; [[ $? -eq 2 ]] || fail 'a bare status was not refused with 2'

# --- 7. the header states the trap, where a caller meets it ---------------------------------------
out=$(bash "$RG_SCRIPT" --help 2>&1) || fail 'remote-gate.sh --help failed'
grep -q 'status --occupancy' <<< "$out" || fail 'the header does not document status --occupancy'
grep -q 'ls -la' <<< "$out" || fail 'the header does not say an mtime answers a different question'
grep -q '/proc/locks' <<< "$out" || fail 'the header does not say /proc/locks reports held inodes as free'

printf 'release\n' > "$ROOT/watch-release"
wait "$watcher" || fail 'the ready-FIFO watcher did not exit'
HOLDER_PIDS[0]=''
echo 'PASS gate occupancy: the flock is the truth, the holder record names who holds it, a free slot with a surviving record is STALE-RECORD, an unreadable slot is not HELD, and ctl only forwards the read'
