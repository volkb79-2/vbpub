"""The non-git sources: kernel `flock` occupancy, gate results, peer prose and handovers.

Occupancy is proved against the kernel: a real flock on a temp file is seen as HELD and a free
file as FREE, including the bash `exec {fd}>>file; flock -n "$fd"` shape that `/proc/locks`
reports as free (AGC-85). No live gate lock is opened, and nothing here writes outside
`tmp_path`.
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import time
from pathlib import Path

from agctl import sources as ag_sources


def _bash_held(path: Path) -> subprocess.Popen:
    """Hold `path` with bash's `exec {fd}>>file; flock -n "$fd"` until the returned child ends."""

    path.touch()
    child = subprocess.Popen(
        ["bash", "-c", 'exec {fd}>>"$1"; flock -n "$fd" || exit 3; echo held; cat >/dev/null', "hold", str(path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    assert child.stdout is not None and child.stdout.readline().strip() == "held"
    return child


def test_a_real_flock_is_reported_held_and_a_free_file_free(tmp_path):
    held_path = tmp_path / "held.lock"
    free_path = tmp_path / "free.lock"
    held_path.touch()
    free_path.touch()
    table = ag_sources.LockTable()
    with held_path.open("r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state, pid, detail = table.state_of(held_path)
        other, other_pid, other_detail = table.state_of(free_path)

    assert state == ag_sources.HELD
    # A bare lock file carries no recorded pid: the probe does not invent one.
    assert pid is None and detail == "flock held"
    assert (other, other_pid, other_detail) == (ag_sources.FREE, None, "")


def test_a_bash_held_flock_is_held_even_when_proc_locks_shows_no_row(tmp_path):
    # AGC-85: a bash `exec {fd}>>file; flock -n "$fd"` leaves no `/proc/locks` row once the
    # flock-calling process exits, while the inherited descriptor still holds the lock. The
    # probe is the only trustworthy read; the fixture asserts the blind spot it exists for.
    held_path = tmp_path / "bash-held.lock"
    child = _bash_held(held_path)
    try:
        inode = held_path.stat().st_ino
        rows = Path("/proc/locks").read_text(encoding="utf-8").splitlines()
        assert not any(f":{inode} " in line for line in rows)
        state, pid, detail = ag_sources.LockTable().state_of(held_path)
        assert (state, pid) == (ag_sources.HELD, None)
    finally:
        child.stdin.close()
        child.wait()
    # After release the same probe reads FREE.
    assert ag_sources.LockTable().state_of(held_path) == (ag_sources.FREE, None, "")


def test_a_run_lock_reports_its_recorded_pid_only_when_the_record_parses(tmp_path):
    held_path = tmp_path / "run.lock"
    held_path.write_text(
        "pid=4242 started_epoch=1 started_utc=2026-12-29T00:00:00Z pid_start_ticks=7 boot_id=x\n",
        encoding="utf-8",
    )
    with held_path.open("r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state, pid, detail = ag_sources.LockTable().state_of(held_path)
    assert (state, pid, detail) == (ag_sources.HELD, 4242, "flock held by recorded pid 4242")

    # A garbled or absent record gives no pid — never an invented one.
    garbled = tmp_path / "garbled.lock"
    garbled.write_text("pid=abc owner=99\n", encoding="utf-8")
    with garbled.open("r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state, pid, detail = ag_sources.LockTable().state_of(garbled)
    assert (state, pid, detail) == (ag_sources.HELD, None, "flock held")
    assert ag_sources._recorded_pid(-1) is None


def test_a_lock_path_that_cannot_be_opened_is_unknown_never_free(tmp_path):
    table = ag_sources.LockTable()

    state, pid, detail = table.state_of(tmp_path / "absent")

    assert (state, pid) == (ag_sources.UNKNOWN, None)
    assert "cannot open" in detail


def test_a_lock_path_that_is_not_a_regular_file_is_unknown_never_free(tmp_path):
    directory = tmp_path / "a-directory"
    directory.mkdir()

    state, pid, detail = ag_sources.LockTable().state_of(directory)

    assert (state, pid) == (ag_sources.UNKNOWN, None)
    assert "not a regular file" in detail


def test_a_probe_that_fails_for_a_reason_other_than_hold_is_unknown(monkeypatch, tmp_path):
    path = tmp_path / "x.lock"
    path.touch()

    def refuse(fd, operation):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(ag_sources.fcntl, "flock", refuse)

    state, pid, detail = ag_sources.LockTable().state_of(path)

    assert (state, pid) == (ag_sources.UNKNOWN, None)
    assert "cannot probe" in detail


def test_a_lock_slot_name_splits_into_host_and_kind():
    assert ag_sources.split_lock_name("r1002.admit") == ("r1002", "admit")
    assert ag_sources.split_lock_name("v1001.slot3") == ("v1001", "slot")
    assert ag_sources.split_lock_name(".admit") is None
    assert ag_sources.split_lock_name("v1001.slotx") is None
    assert ag_sources.split_lock_name("v1001.slot") is None
    assert ag_sources.split_lock_name("r1002.admit.bak") is None


def test_gate_slots_report_each_lock_file_with_its_own_state(tmp_path):
    locks = tmp_path / "locks"
    locks.mkdir()
    (locks / "r1002.admit").touch()
    (locks / "v1001.slot1").touch()
    (locks / "v1001.slot2").touch()
    config = _config(tmp_path)
    with (locks / "r1002.admit").open("r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        slots = ag_sources.gate_slots(config, ag_sources.LockTable())

    assert [slot.name for slot in slots] == ["r1002.admit", "v1001.slot1", "v1001.slot2"]
    assert slots[0].state == ag_sources.HELD and slots[0].kind == "admit"
    assert slots[1].state == ag_sources.FREE and slots[1].kind == "slot"
    assert "r1002" in slots[0].text()
    assert "holder_pid" not in slots[0].as_dict()
    assert slots[1].as_dict() == {"host": "v1001", "name": "v1001.slot1", "kind": "slot", "state": "free", "path": str(locks / "v1001.slot1")}


def test_a_gate_slot_held_by_a_bash_fd_is_held_and_the_free_slot_beside_it_free(tmp_path):
    # The exact producer shape `remote-gate.sh` uses: a bash `exec {fd}>file; flock -n "$fd"`
    # in a child, whose lock `/proc/locks` omits. The slot must read HELD, its neighbour FREE.
    locks = tmp_path / "locks"
    locks.mkdir()
    held_slot = locks / "v1001.slot1"
    (locks / "v1001.slot2").touch()
    child = subprocess.Popen(
        ["bash", "-c", 'exec {fd}>"$1"; flock -n "$fd" || exit 3; echo held; cat >/dev/null', "hold", str(held_slot)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    try:
        assert child.stdout is not None and child.stdout.readline().strip() == "held"
        slots = ag_sources.gate_slots(_config(tmp_path), ag_sources.LockTable())
    finally:
        child.stdin.close()
        child.wait()

    by_name = {slot.name: slot for slot in slots}
    assert by_name["v1001.slot1"].state == ag_sources.HELD
    assert by_name["v1001.slot1"].holder_pid is None
    assert by_name["v1001.slot2"].state == ag_sources.FREE


def test_an_absent_lock_directory_has_no_slots(tmp_path):
    assert ag_sources.gate_slots(_config(tmp_path), ag_sources.LockTable()) == ()


def test_an_unlistable_lock_directory_is_stated_not_raised(monkeypatch, tmp_path):
    locks = tmp_path / "locks"
    locks.mkdir()
    monkeypatch.setattr(ag_sources.bounded, "walk", lambda path: ([], "cannot read locks: Permission denied"))

    scan = ag_sources.scan_gate_slots(_config(tmp_path), ag_sources.LockTable())

    assert scan.slots == ()
    assert scan.detail == "cannot read locks: Permission denied"


def test_a_non_file_inside_the_lock_directory_is_skipped(tmp_path):
    locks = tmp_path / "locks"
    (locks / "r1002.slot1").mkdir(parents=True)

    assert ag_sources.gate_slots(_config(tmp_path), ag_sources.LockTable()) == ()


def _config(tmp_path: Path, **overrides) -> object:
    from agctl import config as ag_config

    values = dict(
        home=tmp_path / "home",
        runs_dirs=(),
        state_dirs=(),
        repo_state_dir=None,
        peers_dir=tmp_path / "peers",
        gate_lock_dir=tmp_path / "locks",
        remote_gate_out=tmp_path / "gates",
        toml_path=tmp_path / "agctl.toml",
        toml_state="absent",
        toml_legacy_dirs=(),
    )
    values.update(overrides)
    return ag_config.Config(**values)


# --- gate results -------------------------------------------------------------------------------


def _gate_dir(tmp_path: Path, name: str, *, meta: str | None, result: str | None, lane_log: str | None) -> Path:
    directory = tmp_path / "gates" / name
    directory.mkdir(parents=True)
    if meta is not None:
        (directory / "meta.json").write_text(meta, encoding="utf-8")
    if result is not None:
        (directory / "result.json").write_text(result, encoding="utf-8")
    if lane_log is not None:
        (directory / "lane.log").write_text(lane_log, encoding="utf-8")
    return directory


def test_a_slot_with_a_detail_reports_it_and_one_without_omits_the_key():
    with_detail = ag_sources.Slot(host="v1001", name="v1001.slot1", kind="slot", state=ag_sources.UNKNOWN,
                                 holder_pid=None, detail="cannot stat", path="/locks/v1001.slot1")
    without = ag_sources.Slot(host="v1001", name="v1001.slot2", kind="slot", state=ag_sources.FREE,
                              holder_pid=None, detail="", path="/locks/v1001.slot2")

    assert with_detail.as_dict()["detail"] == "cannot stat"
    assert "detail" not in without.as_dict()
    assert "pid" not in with_detail.text()

    # A slot that DOES carry a holder pid (a run lock's recorded pid) publishes it in both
    # shapes; a bare slot has none and omits the key rather than inventing one.
    pid_slot = ag_sources.Slot(host="v1001", name="v1001.slot1", kind="slot", state=ag_sources.HELD,
                               holder_pid=4242, detail="", path="/locks/v1001.slot1")
    assert "pid 4242" in pid_slot.text()
    assert pid_slot.as_dict()["holder_pid"] == 4242


def test_the_recorder_record_wins_over_a_log_verdict_line(tmp_path):
    """REVIEW-2026-12-14 holistic, BLOCKING 2 — INVERTED from
    `test_a_gate_result_prefers_run_gates_own_verdict_line`.

    That test asserted a recorder `FAIL` was DISPLAYED as `PASS` because the log said PASS --
    the resurrection the review names. `result.json` is written only after `collect` checked the
    binding, so when one exists it is the terminal receipt; the log observation keeps its
    provenance and does not become the verdict. Measured on a fixture 2026-12-17.
    """
    _gate_dir(
        tmp_path, "rgw-tests-1",
        meta='{"host": "v1001", "project_dir": "cmru", "lane": "tests", "sha": "5e02d731b", "started_utc": "2026-11-25T21:22:23Z"}',
        result='{"lane": "tests", "verdict": "FAIL", "exit_code": 1}',
        lane_log="noise\nrun-gate: lane 'tests' verdict PASS; exit_code 0\n",
    )

    (result,) = ag_sources.read_results(_config(tmp_path))

    assert result.verdict == "FAIL", "the recorder's record is the receipt, not the log line"
    assert result.host == "v1001" and result.project == "cmru" and result.lane == "tests"
    assert result.sha == "5e02d731b"
    assert "tests FAIL v1001 5e02d731b" in result.text()
    assert result.as_dict()["run"] == "rgw-tests-1"
    # Provenance survives: the log line is still visible, labelled as not being the verdict.
    assert "lane.log says" in result.detail and "not a verdict" in result.detail


def test_a_verdict_line_for_another_lane_is_not_this_lanes_verdict(tmp_path):
    _gate_dir(
        tmp_path, "rgw-tests-2",
        meta='{"host": "v1001", "project_dir": "cmru", "lane": "tests"}',
        result='{"lane": "tests", "verdict": "PASS", "exit_code": 0}',
        lane_log="run-gate: lane 'suite' verdict FAIL; exit_code 1\n",
    )

    (result,) = ag_sources.read_results(_config(tmp_path))

    assert result.verdict == "PASS"
    assert result.verdict_source == "result.json"


def test_a_binding_verified_record_outranks_a_lane_log_verdict_line(tmp_path):
    """CTL-118: `collect` refuses a PASS whose log does not bind the requested sha.

    The log line is written INSIDE the container and survives the refusal; the record
    is written only after the runner verified the binding. So when the record says
    `binding: verified`, a log line for this lane must not override its verdict.
    """
    _gate_dir(
        tmp_path, "rgw-tests-3",
        meta='{"host": "v1001", "project_dir": "cmru", "lane": "tests", "sha": "5e02d731b"}',
        result='{"lane": "tests", "verdict": "FAIL", "exit_code": 1, "sha": "5e02d731b", "project_dir": "cmru", "binding": "verified"}',
        lane_log="noise\nrun-gate: lane 'tests' verdict PASS; exit_code 0\n",
    )

    (result,) = ag_sources.read_results(_config(tmp_path))

    assert result.verdict == "FAIL"
    assert result.verdict_source == "result.json: binding verified"


def test_an_unverified_record_still_outranks_the_lane_log(tmp_path):
    """REVIEW-2026-12-14 holistic, BLOCKING 2 — INVERTED from `does_not_outrank`.

    This test used to assert that `binding: requested` let the LOG line win, and it was
    the pin that kept the documented defect alive. The review says the opposite: `result.json`
    is the recorder's own validated record, so when one EXISTS it is the terminal receipt,
    and the log observation is provenance with an unknown verdict. Measured on a fixture
    2026-12-17: a collected `CANCELLED` beside a PASS log line was displayed as PASS.
    """
    _gate_dir(
        tmp_path, "rgw-tests-4",
        meta='{"host": "v1001", "project_dir": "cmru", "lane": "tests", "sha": "5e02d731b"}',
        result='{"lane": "tests", "verdict": "FAIL", "exit_code": 1, "sha": "5e02d731b", "project_dir": "cmru", "binding": "requested"}',
        lane_log="run-gate: lane 'tests' verdict PASS; exit_code 0\n",
    )

    (result,) = ag_sources.read_results(_config(tmp_path))

    assert result.verdict == "FAIL"
    assert result.verdict_source.startswith("result.json"), "the recorder's record is the receipt"
    # The log observation stays VISIBLE with its own provenance: not discarded, not promoted.
    assert "lane.log says" in result.detail and "not a verdict" in result.detail


def test_a_cancelled_record_is_not_hidden_by_an_earlier_log_pass(tmp_path):
    """BLOCKING 2's second clause, measured 2026-12-17: a CANCELLED result was displayed as PASS."""
    _gate_dir(
        tmp_path, "rgw-tests-5",
        meta='{"host": "v1001", "project_dir": "cmru", "lane": "tests", "sha": "5e02d731b"}',
        result='{"lane": "tests", "verdict": "CANCELLED", "exit_code": 143, "binding": "unverified"}',
        lane_log="run-gate: lane 'tests' verdict PASS; exit_code 0\n",
    )

    (result,) = ag_sources.read_results(_config(tmp_path))

    assert result.verdict == "CANCELLED", "the collected terminal record wins over a log PASS"


def test_a_lone_lane_log_pass_is_an_unbound_observation_not_a_verdict(tmp_path):
    """BLOCKING 2's first clause: `remote-gate.py` REMOVES `result.json` when a PASS is unbound,
    so a lone log PASS is the SHAPE of a refused pass. It must not be shown as PASS."""
    _gate_dir(
        tmp_path, "rgw-tests-6",
        meta='{"host": "v1001", "project_dir": "cmru", "lane": "tests", "sha": "5e02d731b"}',
        result=None,
        lane_log="run-gate: lane 'tests' verdict PASS; exit_code 0\n",
    )

    (result,) = ag_sources.read_results(_config(tmp_path))

    assert result.verdict == ag_sources.UNKNOWN, "an unbound log PASS is not a verdict"
    assert "unbound observation" in result.verdict_source
    assert "no result.json binds it" in result.detail


def test_an_unbound_log_pass_reaches_as_dict_with_its_detail(tmp_path):
    """The `detail` key is conditional in `as_dict`; a result that HAS one must emit it, so the
    JSON a consumer reads carries the reason the verdict is unknown. Uncovered until the lane's
    100% floor caught it (2026-12-18)."""
    _gate_dir(
        tmp_path, "rgw-tests-7",
        meta='{"host": "v1001", "project_dir": "cmru", "lane": "tests", "sha": "5e02d731b"}',
        result=None,
        lane_log="run-gate: lane 'tests' verdict PASS; exit_code 0\n",
    )

    (result,) = ag_sources.read_results(_config(tmp_path))

    payload = result.as_dict()
    assert "detail" in payload, "a result with detail must publish it"
    assert "no result.json binds it" in payload["detail"]
    assert payload["verdict"] == ag_sources.UNKNOWN

    # The OTHER arm of the same branch: a result whose detail is EMPTY must OMIT the key rather
    # than publish `"detail": ""`. Both arms are now witnessed, so the `248->250` partial branch
    # the lane's 100% floor flagged is closed rather than merely excused.
    bound = ag_sources.GateResult(
        name="rgw-tests-8", host="v1001", project="cmru", lane="tests", sha="5e02d731b",
        verdict="PASS", verdict_source="result.json: binding verified", started="", mtime=0.0,
        detail="",
    )
    assert "detail" not in bound.as_dict()


def test_a_run_without_a_readable_meta_file_is_stated_unknown(tmp_path):
    _gate_dir(tmp_path, "rgw-odd", meta=None, result=None, lane_log=None)

    (result,) = ag_sources.read_results(_config(tmp_path))

    assert result.host == ag_sources.UNKNOWN
    assert result.project == ag_sources.UNKNOWN
    assert result.lane == ag_sources.UNKNOWN
    assert result.verdict == ag_sources.UNKNOWN
    assert result.verdict_source == ""
    assert "meta.json" in result.detail


def test_a_run_with_no_verdict_anywhere_is_unknown(tmp_path):
    _gate_dir(tmp_path, "rgw-partial", meta='{"host": "v1001", "project_dir": "assay", "lane": "r0-r1"}', result='{"verdict": 7}', lane_log="")

    (result,) = ag_sources.read_results(_config(tmp_path))

    assert result.verdict == ag_sources.UNKNOWN
    assert result.sha == ""


def test_results_are_newest_first_by_directory_mtime(tmp_path):
    older = _gate_dir(tmp_path, "rgw-a", meta='{"lane": "lint"}', result='{"verdict": "PASS"}', lane_log="")
    newer = _gate_dir(tmp_path, "rgw-b", meta='{"lane": "lint"}', result='{"verdict": "PASS"}', lane_log="")
    os.utime(older, (time.time() - 3600, time.time() - 3600))

    results = ag_sources.read_results(_config(tmp_path))

    assert [result.name for result in results] == [newer.name, older.name]


def test_an_absent_results_directory_has_no_results(tmp_path):
    assert ag_sources.read_results(_config(tmp_path)) == ()


def test_an_unlistable_results_directory_is_stated_not_raised(monkeypatch, tmp_path):
    gates = tmp_path / "gates"
    gates.mkdir()
    monkeypatch.setattr(ag_sources.bounded, "walk", lambda path: ([], "cannot read gates: Permission denied"))

    scan = ag_sources.scan_results(_config(tmp_path))

    assert scan.results == ()
    assert scan.detail == "cannot read gates: Permission denied"


def test_a_meta_file_that_is_not_json_and_a_result_file_that_is_not_json_are_unknown(tmp_path):
    _gate_dir(tmp_path, "rgw-broken", meta="{not json", result="[]", lane_log="")

    (result,) = ag_sources.read_results(_config(tmp_path))

    assert (result.host, result.lane, result.verdict) == (ag_sources.UNKNOWN, ag_sources.UNKNOWN, ag_sources.UNKNOWN)
    assert result.detail.startswith("meta.json")
    # The reason travels with the JSON payload too, so a machine consumer sees it as well.
    assert result.as_dict()["detail"] == result.detail


def test_a_file_in_the_results_directory_is_skipped_and_a_meta_stat_failure_is_tolerated(tmp_path):
    gates = tmp_path / "gates"
    gates.mkdir()
    (gates / "stray").write_text("x", encoding="utf-8")

    results = ag_sources.read_results(_config(tmp_path))

    assert results == ()


# --- peer state and handovers --------------------------------------------------------------------


def test_a_package_line_reports_its_topic_and_designator_alongside_the_token(tmp_path):
    peers = tmp_path / "state" / "core"
    peers.mkdir(parents=True)
    (peers / "STATE.md").write_text("- P-core-08 | head 957226065 | HANDED OVER\n", encoding="utf-8")

    (peer,) = ag_sources.read_peers(_config(tmp_path, state_dirs=(tmp_path / "state",)))

    (line,) = peer.lines
    assert line.package == "core-08"
    # The topic is the ONLY stage a branch slug (`core-ciu-r2fix`) can be matched on, and the
    # designator is reported as its own cell rather than folded into the key.
    assert line.topic == "core"
    assert line.designator == "08"


def test_a_package_token_with_a_single_stage_has_no_designator(tmp_path):
    peers = tmp_path / "state" / "assay"
    peers.mkdir(parents=True)
    (peers / "STATE.md").write_text("- P-assay | x\n", encoding="utf-8")

    (peer,) = ag_sources.read_peers(_config(tmp_path, state_dirs=(tmp_path / "state",)))

    (line,) = peer.lines
    assert line.package == "assay"
    assert line.topic == "assay"
    assert line.designator == ""


def test_a_state_md_package_line_is_reported_unverified_with_its_line_number(tmp_path):
    peers = tmp_path / "state" / "platform"
    peers.mkdir(parents=True)
    (peers / "STATE.md").write_text(
        "# platform\n\n- P-plat-22c | wt .worktrees/x | DONE\n- nothing here\n", encoding="utf-8"
    )
    (peers / "HANDOFF.md").write_text("handover\n", encoding="utf-8")

    (peer,) = ag_sources.read_peers(_config(tmp_path, state_dirs=(tmp_path / "state",)))

    assert peer.peer == "platform"
    assert peer.state_state == "present"
    assert peer.handover_mtime is not None
    (line,) = peer.lines
    assert line.package == "plat-22c"
    assert line.token == "P-plat-22c"
    assert line.line == 3
    assert line.text.startswith("- P-plat-22c")


def test_a_peer_without_a_state_file_reports_missing_not_empty(tmp_path):
    peers = tmp_path / "state" / "core"
    peers.mkdir(parents=True)
    (peers / "HANDOFF.md").write_text("h\n", encoding="utf-8")

    (peer,) = ag_sources.read_peers(_config(tmp_path, state_dirs=(tmp_path / "state",)))

    assert peer.state_state == "missing"
    assert peer.lines == ()
    assert peer.state_mtime is None


def test_state_md_larger_than_the_bounded_read_is_unknown_not_prose(tmp_path):
    peers = tmp_path / "state" / "big"
    peers.mkdir(parents=True)
    (peers / "STATE.md").write_text("x" * (ag_sources.STATE_LIMIT + 1), encoding="utf-8")

    (peer,) = ag_sources.read_peers(_config(tmp_path, state_dirs=(tmp_path / "state",)))

    assert peer.state_state == ag_sources.UNKNOWN
    assert "bounded read" in peer.state_detail


def test_an_absent_state_directory_yields_no_peers(tmp_path):
    assert ag_sources.read_peers(_config(tmp_path, state_dirs=(tmp_path / "none",))) == ()


def test_a_file_in_the_state_directory_is_not_a_peer(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "stray").write_text("x", encoding="utf-8")

    assert ag_sources.read_peers(_config(tmp_path, state_dirs=(state,))) == ()


def test_a_directory_without_state_or_handover_is_not_a_peer(tmp_path):
    # `.controller-state/` also holds `archive`, `hooks`, `runs`, `handovers`, `e021` and
    # `scratch-*` directories. Printing those as sub-controllers with `unknown` state says the
    # estate is broken when only six real controllers exist.
    state = tmp_path / "state"
    (state / "platform").mkdir(parents=True)
    (state / "platform" / "STATE.md").write_text("- P-plat-1 | x\n", encoding="utf-8")
    for name in ("archive", "hooks", "runs", "e021", "scratch-x"):
        (state / name).mkdir()

    peers = ag_sources.read_peers(_config(tmp_path, state_dirs=(state,)))

    assert [peer.peer for peer in peers] == ["platform"]


def test_a_peer_with_a_handover_but_no_state_file_is_still_a_peer(tmp_path):
    state = tmp_path / "state"
    (state / "core").mkdir(parents=True)
    (state / "core" / "HANDOFF.md").write_text("h\n", encoding="utf-8")

    (peer,) = ag_sources.read_peers(_config(tmp_path, state_dirs=(state,)))

    assert peer.peer == "core"
    assert peer.state_state == "missing"


def test_an_unlistable_state_directory_is_stated_not_raised(monkeypatch, tmp_path):
    state = tmp_path / "state"
    state.mkdir()

    def refuse(path):
        return [], "cannot read state: Permission denied"

    monkeypatch.setattr(ag_sources.bounded, "walk", refuse)
    config = _config(tmp_path, state_dirs=(state,))

    scan = ag_sources.scan_peers(config)

    assert scan.peers == ()
    assert scan.unreadable == ("cannot read state: Permission denied",)


def test_the_same_peer_name_in_two_directories_is_read_once(tmp_path):
    for container in ("a", "b"):
        directory = tmp_path / container / "platform"
        directory.mkdir(parents=True)
        (directory / "STATE.md").write_text("- P-plat-1 | x\n", encoding="utf-8")

    peers = ag_sources.read_peers(_config(tmp_path, state_dirs=(tmp_path / "a", tmp_path / "b")))

    assert [peer.peer for peer in peers] == ["platform"]


def test_the_own_handover_age_comes_from_the_repository_state_dir(tmp_path):
    state = tmp_path / ".controller-state"
    state.mkdir()
    (state / "HANDOFF.md").write_text("h\n", encoding="utf-8")

    path, mtime, detail = ag_sources.read_own_handover(_config(tmp_path, repo_state_dir=state))

    assert path == str(state / "HANDOFF.md")
    assert mtime is not None
    assert detail == ""


def test_an_unconfigured_or_absent_own_handover_is_stated(tmp_path):
    path, mtime, detail = ag_sources.read_own_handover(_config(tmp_path))

    assert (path, mtime) == ("", None)
    assert "no CONTROLLER_REPO" in detail

    missing = tmp_path / ".controller-state"
    path, mtime, detail = ag_sources.read_own_handover(_config(tmp_path, repo_state_dir=missing))

    assert path == str(missing / "HANDOFF.md")
    assert mtime is None
    assert "not there" in detail


def test_parse_lane_verdict_requires_the_four_six_and_this_lane(tmp_path):
    assert ag_sources.parse_lane_verdict("run-gate: lane 'tests' verdict PASS; exit_code 0", "tests") == "PASS"
    assert ag_sources.parse_lane_verdict("padding run-gate: lane 'tests' verdict PASS", "tests") == ""
    assert ag_sources.parse_lane_verdict("run-gate: lane 'other' verdict PASS", "tests") == ""
    assert ag_sources.parse_lane_verdict(None, "tests") == ""
