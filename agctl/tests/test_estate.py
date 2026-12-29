"""The `estate` handler over every input: temp trees only, a fake runtime, never the live estate.

The fixture assemblies are built by hand (`_view`) so a test names exactly the estate it
asserts on: which branches exist, which run records belong to which package, which gate slots
are held and which peer prose names which package id.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess

import pytest
from cli_extended import CliFailure

from agctl import config as ag_config
from agctl import estate as agg
from agctl import gitstate
from agctl import runs as ag_runs
from agctl import sources as ag_sources


class FakeOutput:
    def __init__(self) -> None:
        self.values: list[object] = []

    def primary(self, value: object) -> None:
        self.values.append(value)

    @property
    def last(self) -> object:
        return self.values[-1]


class FakeRuntime:
    def __init__(self, json_mode: bool = False) -> None:
        self.json_mode = json_mode
        self.output = FakeOutput()


class Args:
    def __init__(self, header: bool = False, digest: bool = False) -> None:
        self.header = header
        self.digest = digest


def _config(tmp_path, **overrides) -> ag_config.Config:
    values = dict(
        home=tmp_path / "home",
        runs_dirs=(tmp_path / "runs",),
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


def _worktree(tmp_path, branch: str | None, head: str | None = "2" * 40) -> gitstate.Worktree:
    return gitstate.Worktree(str(tmp_path / "repo" / ".worktrees" / (branch or "detached")), head, branch, branch is None, False, None)


def _git(tmp_path, branches: tuple[str, ...], merged: frozenset[str] = frozenset({"main"})) -> gitstate.GitView:
    worktrees = (gitstate.Worktree(str(tmp_path / "repo"), "1" * 40, "main", False, False, None), *(_worktree(tmp_path, branch) for branch in branches))
    return gitstate.GitView(str(tmp_path / "repo"), worktrees, merged, "present")


def _record(run_id: str, *, source: str, files: tuple[str, ...] = ("done",), outcome: str = "SUCCESS",
            tokens: int | None = None, last_state: str = "", gauge: str = "", worktree: str = "",
            paths: dict[str, pathlib.Path] | None = None) -> ag_runs.RunRecord:
    return ag_runs.RunRecord(
        id=run_id, source=source, files=files, exit_code=0, outcome=outcome, review="",
        route="luna", thread="", worktree=worktree, tokens=tokens, live_mtime=None,
        last_state=last_state, last_run="", gauge=gauge, boundary="", mark="",
        paths=dict(paths or {}),
    )


def _run_set(tmp_path, records: tuple[ag_runs.RunRecord, ...], *, unreadable: tuple[tuple[str, str], ...] = ()) -> ag_runs.RunSet:
    return ag_runs.RunSet(
        records=records,
        dirs=(str(tmp_path / "runs"),),
        readable=(str(tmp_path / "runs"),),
        unreadable=unreadable,
    )


def _slot(host: str = "v1001", name: str = "v1001.slot1", state: str = "free", pid: int | None = None) -> ag_sources.Slot:
    return ag_sources.Slot(host=host, name=name, kind="slot", state=state, holder_pid=pid, detail="", path=f"/locks/{name}")


def _result(tmp_path, name: str = "rgw-tests-1", project: str = "cmru", lane: str = "tests", verdict: str = "PASS",
            mtime: float = 1000.0, sha: str = "2" * 40) -> ag_sources.GateResult:
    return ag_sources.GateResult(
        name=name, host="v1001", project=project, lane=lane, sha=sha, verdict=verdict,
        verdict_source="lane.log: run-gate verdict line", started="2026-11-25T21:22:23Z", mtime=mtime, detail="",
    )


def _peer(tmp_path, peer: str = "platform", package: str = "plat-22c", state_state: str = "present",
          handover: float | None = 1000.0) -> ag_sources.PeerState:
    lines = ()
    if state_state == "present":
        lines = (ag_sources.StateLine(peer=peer, path=f"/state/{peer}/STATE.md", line=26, package=package,
                                      topic=package.split("-")[0], designator=package.split("-")[-1],
                                      token=f"P-{package}", text="prose line about the package"),)
    return ag_sources.PeerState(
        peer=peer, state_path=f"/state/{peer}/STATE.md", state_mtime=1000.0, state_state=state_state,
        state_detail="", handover_path=f"/state/{peer}/HANDOFF.md", handover_mtime=handover, lines=lines,
    )


@pytest.fixture
def hold_locks(tmp_path):
    """A real kernel `flock`, held for the duration of the test, on each named lock file.

    The estate decides liveness with a non-blocking `flock` probe, so a fixture that means
    "this run is live" must hold a real flock on its lock file — a static file or a synthetic
    table proves nothing. Each flock is taken in a child process that opens the file for
    append (`exec {fd}>>`, the shape `lib.sh` uses), so the lock lives while the child does and
    is released at teardown. The paths stay under `tmp_path` only.
    """

    held: list[pathlib.Path] = []
    processes: list[subprocess.Popen] = []

    def hold(*paths: pathlib.Path) -> None:
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            child = subprocess.Popen(
                ["bash", "-c", 'exec {fd}>>"$1"; flock -n "$fd" || exit 3; echo held; cat >/dev/null', "hold", str(path)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            )
            assert child.stdout is not None and child.stdout.readline().strip() == "held"
            held.append(path)
            processes.append(child)

    yield hold

    for child in processes:
        if child.stdin is not None:
            child.stdin.close()
        child.wait()
    for path in held:
        assert ag_sources.LockTable().state_of(path)[0] == ag_sources.FREE


def _live_record(tmp_path, run_id: str, *, tokens: int | None = None) -> tuple[ag_runs.RunRecord, pathlib.Path]:
    """A run whose `.lock` the caller holds with a real flock (`hold_locks`) to prove it alive.

    "Active" is not something a record asserts about itself (DESIGN 4a derives DIED from a FREE
    lock), so every fixture that means "this run is live" holds a real flock on its `.lock`.
    """

    path = tmp_path / "runs" / f"{run_id}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    record = ag_runs.RunRecord(
        id=run_id, source=str(tmp_path / "runs"), files=("live", "lock"), exit_code=None, outcome="",
        review="", route="luna", thread="", worktree="", tokens=tokens, live_mtime=None,
        last_state="", last_run="", gauge="", boundary="", mark="", paths={"lock": path},
    )
    return record, path


def _view(git: gitstate.GitView, run_set: ag_runs.RunSet, *, slots=(), results=(), peers=(), handover: float | None = 1000.0,
          now: float = 4000.0, locks: ag_sources.LockTable | None = None, merge_queue: str = "",
          slots_detail: str = "", results_detail: str = "", peers_detail: tuple[str, ...] = (),
          phase: str = "", phase_next: str = "", phase_detail: str = "",
          monitors: tuple[str, ...] = (), monitors_detail: str = "") -> agg.View:
    return agg.View(
        git=git, run_set=run_set, slots=tuple(slots), results=tuple(results), peers=tuple(peers),
        handover_path="/repo/.controller-state/HANDOFF.md", handover_mtime=handover,
        handover_detail="" if handover else "missing", now=now,
        locks=locks if locks is not None else ag_sources.LockTable(),
        slots_detail=slots_detail, results_detail=results_detail, peers_detail=peers_detail,
        merge_queue=merge_queue, merge_queue_detail="" if merge_queue else "no MERGE QUEUE line in the handover",
        phase=phase, phase_next=phase_next, phase_detail=phase_detail,
        monitors=monitors, monitors_detail=monitors_detail,
    )


# --- ages and context buckets ------------------------------------------------------------------


@pytest.mark.parametrize(("age", "expected"), [(0, "<1h"), (3599, "<1h"), (3600, "1-6h"), (6 * 3600 - 1, "1-6h"), (6 * 3600, "6-24h"), (24 * 3600, ">24h")])
def test_age_buckets_are_fixed_edges(age, expected):
    assert agg.age_bucket(age) == expected


def test_an_unknown_age_is_not_a_bucket():
    assert agg.age_bucket(None) == agg.AGE_UNKNOWN


@pytest.mark.parametrize(("tokens", "expected"), [(None, "ctx-unknown"), (0, "<50k"), (49_999, "<50k"), (50_000, "50-150k"), (149_999, "50-150k"), (150_000, "150-250k"), (250_000, ">250k")])
def test_the_context_figure_is_bucketed_so_it_does_not_move_on_every_write(tokens, expected):
    assert agg.ctx_bucket(tokens) == expected


# --- rows ----------------------------------------------------------------------------------------


def test_rows_join_branches_runs_and_gate_results_on_the_head(tmp_path):
    branch = "cmru-20261124_053644-backlog-ki188"
    git = _git(tmp_path, (branch,))
    records = (_record("cmru-p07-pi", source=str(tmp_path / "runs"), worktree=_worktree(tmp_path, branch).path),)
    run_set = _run_set(tmp_path, records)
    view = _view(git, run_set, results=(_result(tmp_path),), slots=(_slot(state="held", pid=42),))

    (row,) = agg.rows_from_inputs(view)

    assert row.package == "cmru-backlog-ki188"
    assert row.branches == (branch,)
    assert "1 run(s)" in row.fields["runs"].value and "1 ended" in row.fields["runs"].value
    # The gate result names this row's head, so it is this row's verdict.
    assert row.fields["gates"].value.startswith("tests PASS v1001")
    assert "1 slot(s) held estate-wide" in row.fields["gates"].detail
    assert row.fields["merged"].value == f"no: {branch}"


def test_the_row_key_is_the_whole_slug_after_the_stamp(tmp_path):
    git = _git(tmp_path, ("core-ciu-r2fix", "core-cmru-ki208", "core-thrashguard-design"))

    rows = agg.rows_from_inputs(_view(git, _run_set(tmp_path, ())))

    assert [row.package for row in rows] == ["core-ciu-r2fix", "core-cmru-ki208", "core-thrashguard-design"]


def test_a_package_with_runs_but_no_worktree_still_gets_a_row(tmp_path):
    # The README's promise: a run is reported whether or not its branch still exists.
    records = (_record("assay-p4-stall", source=str(tmp_path / "runs"), files=("live",), outcome="", tokens=9000),)

    (row,) = agg.rows_from_inputs(_view(_git(tmp_path, ()), _run_set(tmp_path, records)))

    assert row.package == "assay-p4-stall"
    assert row.fields["runs"].value.startswith("1 run(s)")
    assert row.fields["worktree"].state == agg.MISSING
    assert "the branch may be gone" in row.fields["worktree"].detail
    assert row.fields["gates"].state == agg.UNKNOWN


def test_a_gate_result_on_another_head_is_not_this_rows_verdict(tmp_path):
    branch = "cmru-20261124_053644-backlog-ki188"
    git = _git(tmp_path, (branch,))
    results = (_result(tmp_path, project="cmru", sha="5e02d731b" * 4 + "ab", mtime=2000.0),)

    (row,) = agg.rows_from_inputs(_view(git, _run_set(tmp_path, ()), results=results))

    assert row.fields["gates"].value == agg.UNKNOWN
    assert row.fields["gates"].state == agg.UNKNOWN
    assert "NOT this row's head" in row.fields["gates"].detail
    # The collision is NAMED in the detail, never printed as the cell's value.
    assert "5e02d731b" in row.fields["gates"].detail


def test_a_gate_result_may_name_the_head_by_its_short_form(tmp_path):
    branch = "cmru-20261124_053644-backlog-ki188"
    git = _git(tmp_path, (branch,))
    results = (_result(tmp_path, project="cmru", sha="22222222"[:9]),)

    (row,) = agg.rows_from_inputs(_view(git, _run_set(tmp_path, ()), results=results))

    assert row.fields["gates"].value.startswith("tests PASS v1001 22222222")


def test_a_row_without_run_or_gate_records_states_unknown_not_zero(tmp_path):
    git = _git(tmp_path, ("plat-19m-acceptkit-20261125_020339",))
    # A result for another project AND another head: neither of the two joins applies.
    view = _view(git, _run_set(tmp_path, ()), results=(_result(tmp_path, project="other", sha="9" * 40),))

    (row,) = agg.rows_from_inputs(view)

    assert row.fields["runs"].value == "0 runs"
    assert row.fields["runs"].state == agg.PRESENT
    assert row.fields["gates"].value == agg.UNKNOWN
    assert "no recorded gate result names this row's head" in row.fields["gates"].detail
    assert row.fields["owner"].value == agg.UNKNOWN


def test_a_package_named_by_peer_prose_is_reported_unverified_with_its_line(tmp_path):
    git = _git(tmp_path, ("plat-22c-resumebusy-20261125_031456",))
    peers = (_peer(tmp_path, handover=4000.0 - 2 * 3600),)
    view = _view(git, _run_set(tmp_path, ()), peers=peers)

    (row,) = agg.rows_from_inputs(view)

    assert row.fields["owner"].value == "platform"
    assert row.fields["owner"].state == agg.UNVERIFIED
    assert row.fields["owner"].source.endswith("STATE.md:26")
    assert "P-plat-22c" in row.fields["owner"].detail
    assert row.fields["plan"].state == agg.UNVERIFIED
    assert row.fields["plan_id"].value == "22c"
    assert row.fields["plan_id"].state == agg.UNVERIFIED
    assert row.fields["handover"].value == "1-6h"


def test_a_topic_level_branch_joins_peer_prose_by_topic_and_names_the_designator(tmp_path):
    # The real estate's shape: branches carry a topic and a slug (`core-ciu-r2fix`), STATE.md
    # names a designator (`P-core-08`). Joining on the designator is impossible; joining on the
    # topic is the only honest join, and the designator gets its own cell.
    git = _git(tmp_path, ("core-ciu-r2fix",))
    peers = (_peer(tmp_path, peer="core", package="core-08", handover=4000.0 - 7 * 3600),)

    (row,) = agg.rows_from_inputs(_view(git, _run_set(tmp_path, ()), peers=peers))

    assert row.fields["owner"].value == "core"
    assert row.fields["owner"].state == agg.UNVERIFIED
    assert "prose line names P-core-08" in row.fields["owner"].detail
    assert row.fields["plan_id"].value == "08"
    assert row.fields["plan_id"].state == agg.UNVERIFIED
    assert row.fields["handover"].value == "6-24h"


def test_a_peer_whose_state_is_unreadable_is_named_in_the_unknown_detail(tmp_path):
    git = _git(tmp_path, ("core-ciu-r2fix",))
    peers = (_peer(tmp_path, peer="core", package="other", state_state="missing"),)

    (row,) = agg.rows_from_inputs(
        _view(git, _run_set(tmp_path, ()), peers=peers, peers_detail=("cannot read state: Permission denied",))
    )

    assert row.fields["owner"].state == agg.UNKNOWN
    assert "unreadable peer state: core" in row.fields["owner"].detail
    assert "unreadable state directory: cannot read state" in row.fields["owner"].detail
    assert "no STATE.md line names this package id or its topic" in row.fields["owner"].detail


def test_a_missing_own_handover_is_stated_missing(tmp_path):
    git = _git(tmp_path, ("edge-relgate-20261125",))
    view = _view(git, _run_set(tmp_path, ()), handover=None)

    (row,) = agg.rows_from_inputs(view)

    assert row.fields["handover"].state == agg.MISSING
    assert "HANDOFF.md" in row.fields["handover"].source


def test_a_peer_without_a_handover_reports_unknown_not_an_age(tmp_path):
    git = _git(tmp_path, ("assay-20261124_152636-p12-combine",))
    peers = (_peer(tmp_path, peer="assay", package="assay", handover=None),)

    (row,) = agg.rows_from_inputs(_view(git, _run_set(tmp_path, ()), peers=peers))

    assert row.fields["handover"].value == agg.UNKNOWN
    assert row.fields["handover"].state == agg.MISSING


def test_a_merge_list_that_could_not_be_read_leaves_merged_unknown(tmp_path):
    git = gitstate.GitView(str(tmp_path), (_worktree(tmp_path, "p-x"),), frozenset(), "unknown", "origin/main is missing")
    view = _view(git, _run_set(tmp_path, ()))

    (row,) = agg.rows_from_inputs(view)

    assert row.fields["merged"].value == agg.UNKNOWN
    assert row.fields["merged"].detail == "origin/main is missing"


def test_a_run_record_with_a_chain_and_a_live_token_renders_both(tmp_path, hold_locks):
    source = str(tmp_path / "runs")
    branch = "plat-22c-pi-branch"
    worktree = _worktree(tmp_path, branch).path
    live, lock = _live_record(tmp_path, "plat-22c-pi-y2", tokens=90000)
    hold_locks(lock)
    live = ag_runs.RunRecord(
        id=live.id, source=live.source, files=live.files, exit_code=None, outcome="", review="",
        route="luna", thread="", worktree=worktree, tokens=90000, live_mtime=None,
        last_state="READY", last_run="", gauge="", boundary="", mark="", paths=live.paths,
    )
    records = (
        _record("plat-22c-pi", source=source, files=("done",), outcome="SUCCESS", worktree=worktree),
        _record("plat-22c-pi-y1", source=source, files=(), outcome="", tokens=53, worktree=worktree),
        live,
    )
    git = _git(tmp_path, (branch,))
    view = _view(git, _run_set(tmp_path, records))

    (row,) = agg.rows_from_inputs(view)

    assert "3 run(s)" in row.fields["runs"].value
    assert "1 ended" in row.fields["runs"].value
    assert "1 active" in row.fields["runs"].value
    assert "chain plat-22c-pi>plat-22c-pi-y1>plat-22c-pi-y2" in row.fields["runs"].detail
    assert "plat-22c-pi-y2 active 90k" in row.fields["runs"].detail


def test_estate_run_detail_labels_review_path_classifications(tmp_path):
    runs = tmp_path / "runs"
    legacy_material = runs / "p-pi.review"
    legacy_material.mkdir(parents=True)
    (legacy_material / "before-state.txt").write_text("head=abc\n", encoding="utf-8")
    material = runs / "p-pi.review-d"
    material.mkdir()
    (material / "before-state.txt").write_text("head=abc\n", encoding="utf-8")
    (runs / "p-pi.done").write_text("EXIT=0 OUTCOME=SUCCESS\n", encoding="utf-8")
    record = ag_runs.read(_config(tmp_path)).by_id("p-pi")
    assert record is not None
    run_set = _run_set(tmp_path, (record,))

    (row,) = agg.rows_from_inputs(_view(_git(tmp_path, ()), run_set))

    assert "p-pi undecided (no readable lock file) [.review=legacy-material .review-d=material]" in row.fields["runs"].detail
    assert "0 ended" in row.fields["runs"].value


def test_no_readable_runs_directory_makes_the_runs_cell_unknown(tmp_path):
    git = _git(tmp_path, ("p-x",))
    run_set = ag_runs.RunSet(records=(), dirs=(str(tmp_path / "runs"),), readable=())

    (row,) = agg.rows_from_inputs(_view(git, run_set))

    assert row.fields["runs"].state == agg.MISSING
    assert str(tmp_path / "runs") in row.fields["runs"].detail


def test_an_unreadable_runs_directory_states_its_reason_when_none_is_readable(tmp_path):
    # Every runs directory exists but none could be listed: the reason is the cell's detail,
    # not a bare "nothing is readable" that hides WHY.
    run_set = ag_runs.RunSet(
        records=(), dirs=(str(tmp_path / "runs"), str(tmp_path / "other")), readable=(),
        unreadable=((str(tmp_path / "runs"), "cannot read /runs: Permission denied"),),
    )

    (row,) = agg.rows_from_inputs(_view(_git(tmp_path, ("p-x",)), run_set))

    assert row.fields["runs"].state == agg.MISSING
    assert row.fields["runs"].detail == "unreadable run directory: cannot read /runs: Permission denied"


def test_a_run_whose_lock_is_free_and_which_never_ended_is_died(tmp_path):
    path = tmp_path / "runs" / "p.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    # A record with a lock path but no `.done`: the raw `RunRecord` is built with its paths map.
    record = ag_runs.RunRecord(
        id="p-pi", source=str(tmp_path / "runs"), files=("live", "lock"), exit_code=None, outcome="", review="",
        route="luna", thread="", worktree="", tokens=9000, live_mtime=None,
        last_state="", last_run="", gauge="", boundary="", mark="", paths={"lock": path},
    )
    view = _view(_git(tmp_path, ("p-pi",)), _run_set(tmp_path, (record,)),
                 locks=ag_sources.LockTable())

    (row,) = agg.rows_from_inputs(view)

    assert "1 died" in row.fields["runs"].value
    assert "p-pi DIED (lock free, never ended)" in row.fields["runs"].detail


def test_a_lock_that_cannot_be_probed_leaves_the_run_undecided(tmp_path):
    # A lock path that cannot be probed (here a directory: not a regular file) decides nothing:
    # the run is `undecided`, never `DIED` (which would claim a free lock nobody observed) and
    # never `active`.
    path = tmp_path / "runs" / "p.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.mkdir()
    record = ag_runs.RunRecord(
        id="p-pi", source=str(tmp_path / "runs"), files=("live", "lock"), exit_code=None, outcome="",
        review="", route="luna", thread="", worktree="", tokens=1, live_mtime=None,
        last_state="", last_run="", gauge="", boundary="", mark="", paths={"lock": path},
    )

    (row,) = agg.rows_from_inputs(
        _view(_git(tmp_path, ()), _run_set(tmp_path, (record,)))
    )

    assert "1 undecided" in row.fields["runs"].value
    assert "0 died" in row.fields["runs"].value


def test_a_run_with_no_lock_file_is_undecided_rather_than_active(tmp_path):
    record = ag_runs.RunRecord(
        id="p-pi", source=str(tmp_path / "runs"), files=("live",), exit_code=None, outcome="", review="",
        route="luna", thread="", worktree="", tokens=1, live_mtime=None,
        last_state="", last_run="", gauge="", boundary="", mark="",
    )

    (row,) = agg.rows_from_inputs(_view(_git(tmp_path, ()), _run_set(tmp_path, (record,))))

    assert "1 undecided" in row.fields["runs"].value
    assert "undecided (no readable lock file)" in row.fields["runs"].detail


def test_a_run_whose_lock_is_held_is_active(tmp_path, hold_locks):
    path = tmp_path / "runs" / "p.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    hold_locks(path)
    record = ag_runs.RunRecord(
        id="p-pi", source=str(tmp_path / "runs"), files=("live", "lock"), exit_code=None, outcome="", review="",
        route="luna", thread="", worktree="", tokens=1, live_mtime=None,
        last_state="", last_run="", gauge="", boundary="", mark="", paths={"lock": path},
    )

    (row,) = agg.rows_from_inputs(_view(_git(tmp_path, ()), _run_set(tmp_path, (record,))))

    assert "1 active" in row.fields["runs"].value
    assert "p-pi active" in row.fields["runs"].detail


def test_a_run_slot_held_by_an_inherited_bash_fd_is_held_despite_absent_proc_locks(tmp_path):
    # AGC-85's regression: a real `exec {fd}>>file; flock -n "$fd"` in a child (the exact shape
    # `lib.sh` uses) leaves NO `/proc/locks` row once the flock-calling process has exited, but
    # the probe sees the lock through the inherited descriptor. The estate header must show the
    # run active, not undecided or died.
    script = (
        'exec {fd}>>"$1"; flock -n "$fd" || exit 3; echo held; cat >/dev/null'
    )
    path = tmp_path / "runs" / "r-inherited.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    child = subprocess.Popen(
        ["bash", "-c", script, "hold", str(path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    try:
        assert child.stdout is not None and child.stdout.readline().strip() == "held"
        inode = path.stat().st_ino
        proc_locks = pathlib.Path("/proc/locks").read_text(encoding="utf-8").splitlines()
        assert not any(f":{inode} " in line for line in proc_locks), "the blind spot this test pins"
        record = ag_runs.RunRecord(
            id="r-inherited", source=str(tmp_path / "runs"), files=("live", "lock"), exit_code=None, outcome="",
            review="", route="luna", thread="", worktree="", tokens=1000, live_mtime=None,
            last_state="", last_run="", gauge="", boundary="", mark="", paths={"lock": path},
        )
        view = _view(_git(tmp_path, ()), _run_set(tmp_path, (record,)))
        text = agg.render_header(agg.rows_from_inputs(view), view)
        assert "LIVE 1: r-inherited luna <50k" in text
    finally:
        if child.stdin is not None:
            child.stdin.close()
        child.wait()


def test_an_unreadable_runs_directory_is_named_without_losing_the_records(tmp_path):
    records = (_record("p-pi", source=str(tmp_path / "runs")),)
    run_set = ag_runs.RunSet(
        records=records, dirs=(str(tmp_path / "runs"), str(tmp_path / "other")),
        readable=(str(tmp_path / "runs"),),
        unreadable=((str(tmp_path / "other"), "cannot read /other: Permission denied"),),
    )

    (row,) = agg.rows_from_inputs(_view(_git(tmp_path, ()), run_set))

    assert row.fields["runs"].state == agg.PRESENT
    assert "unreadable run directory: cannot read /other" in row.fields["runs"].detail


# --- text rendering ----------------------------------------------------------------------------


def test_text_rendering_states_every_section_and_the_unknown_count(tmp_path):
    view = _view(_git(tmp_path, ("plat-19m-acceptkit",)), _run_set(tmp_path, ()),
                 slots=(_slot(state="held"), _slot(name="r1002.slot1", state="unknown")))

    text = agg.render_text(agg.rows_from_inputs(view), view)

    assert "1 package row(s)" in text
    assert "gate slots 2 (1 held, 1 unknown" in text
    assert "PACKAGE plat-19m-acceptkit" in text
    assert agg.SLOTS_SOURCE in text
    assert "unverified:" in text
    assert "unknown/missing:" in text


def test_text_rendering_states_unreadable_run_and_merge_sources(tmp_path):
    git = gitstate.GitView(str(tmp_path), (), frozenset(), "unknown", "no remote")
    run_set = ag_runs.RunSet(records=(), dirs=(str(tmp_path / "runs"),), readable=())

    text = agg.render_text([], _view(git, run_set))

    assert "merge state UNKNOWN (no remote)" in text
    assert "run records UNKNOWN" in text


def test_text_rendering_states_an_unlistable_git_without_dropping_the_other_rows(tmp_path):
    git = gitstate.GitView("", (), frozenset(), "unknown", "no git work tree at /cwd")
    records = (_record("p-pi", source=str(tmp_path / "runs")),)

    text = agg.render_text(agg.rows_from_inputs(_view(git, _run_set(tmp_path, records))), _view(git, _run_set(tmp_path, records)))

    assert "git UNKNOWN (no git work tree at /cwd)" in text
    assert "PACKAGE p-pi" in text


def test_text_rendering_states_an_unlistable_lock_and_peer_directory(tmp_path):
    view = _view(_git(tmp_path, ("p-x",)), _run_set(tmp_path, (), unreadable=(("/other-runs", "cannot read /other-runs: Permission denied"),)),
                 slots_detail="cannot read locks: Permission denied",
                 results_detail="cannot read gates: Permission denied",
                 peers_detail=("cannot read state: Permission denied",))

    text = agg.render_text(agg.rows_from_inputs(view), view)

    assert "gate slots UNKNOWN (cannot read locks" in text
    assert "gate results UNKNOWN (cannot read gates" in text
    assert "run records PARTIAL (cannot read /other-runs" in text
    assert "peer state PARTIAL (cannot read state" in text


# --- the header ----------------------------------------------------------------------------------


def test_a_gate_slot_with_a_provably_held_flock_renders_as_a_lease_and_a_run_active(tmp_path, hold_locks):
    # AGC-85's first witness: a gate slot with a real held flock (the bash `exec {fd}` shape
    # remote-gate.sh uses, which `/proc/locks` reports as free) renders `LEASES 1: ...`, and a
    # run whose `.lock` the same fixture holds renders active in the same header.
    git = _git(tmp_path, ("plat-19m-acceptkit",))
    slot_path = tmp_path / "locks" / "v1001.slot1"
    slot_path.parent.mkdir(parents=True, exist_ok=True)
    slot_path.touch()
    hold_locks(slot_path)
    record, lock = _live_record(tmp_path, "plat-19m-acceptkit-y1", tokens=1000)
    hold_locks(lock)
    config = _config(tmp_path)
    locks = ag_sources.LockTable()
    slot_scan = ag_sources.scan_gate_slots(config, locks)
    record_holder = ag_runs.RunRecord(
        id=record.id, source=record.source, files=record.files, exit_code=None, outcome="", review="",
        route="luna", thread="", worktree="", tokens=record.tokens, live_mtime=None,
        last_state="", last_run="", gauge="", boundary="", mark="", paths=record.paths,
    )
    view = _view(git, _run_set(tmp_path, (record_holder,)), slots=slot_scan.slots, locks=locks)

    text = agg.render_header(agg.rows_from_inputs(view), view)

    assert [slot.state for slot in slot_scan.slots] == [ag_sources.HELD]
    assert "LEASES 1: v1001 v1001.slot1" in text.splitlines()[3]
    assert "LIVE 1: plat-19m-acceptkit-y1 luna <50k" in text.splitlines()[4]
    (row,) = agg.rows_from_inputs(view)
    assert "1 active" in row.fields["runs"].value


def test_the_header_lists_merge_candidates_leases_live_runs_and_ages(tmp_path, hold_locks):
    git = _git(tmp_path, ("plat-19m-acceptkit-20261125_020339",), merged=frozenset({"main"}))
    record, lock = _live_record(tmp_path, "plat-19m-pi-y1", tokens=9000)
    hold_locks(lock)
    view = _view(
        git,
        _run_set(tmp_path, (record,)),
        slots=(_slot(state="held", pid=7), _slot(host="r1002", name="r1002.slot1", state="free")),
        peers=(_peer(tmp_path, peer="core", package="other", handover=4000.0 - 7 * 3600),),
        handover=4000.0 - 30 * 3600,
    )

    text = agg.render_header(agg.rows_from_inputs(view), view)

    assert text.splitlines() == [
        # AGC-25: the caller's own claim leads the block, and `none` is a real answer for a
        # session that never emitted — never a default phase, which would claim work is happening.
        "PHASE none",
        # AGC-52: the watch registry is a real row now; DESIGN.md:24's "see prose" is gone.
        "MONITORS 0: none",
        "MERGE 1: plat-19m-acceptkit-20261125_020339 " + "2" * 9,
        "LEASES 1: v1001 v1001.slot1 pid 7",
        "LIVE 1: plat-19m-pi-y1 luna <50k",
        "PEERS 1: core 6-24h",
        "HANDOVER own >24h",
    ]


def test_the_header_says_none_and_unknown_instead_of_omitting_a_section(tmp_path):
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, ()), handover=None)

    text = agg.render_header(agg.rows_from_inputs(view), view)

    assert "MERGE 0: none" in text
    assert "LEASES 0: none" in text
    assert "LIVE 0: none" in text
    assert "PEERS 0: none" in text
    assert "HANDOVER own unknown" in text
    assert "HANDOVER own unknown" in text


def test_the_header_states_an_unreadable_run_source_as_unknown(tmp_path):
    run_set = ag_runs.RunSet(records=(), dirs=(), readable=())

    text = agg.render_header([], _view(_git(tmp_path, ()), run_set))

    assert "LIVE: unknown (no readable runs directory)" in text


def test_a_died_run_is_not_listed_as_live(tmp_path):
    path = tmp_path / "runs" / "p.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    record = ag_runs.RunRecord(
        id="assay-p4-stall", source=str(tmp_path / "runs"), files=("live", "lock"), exit_code=None, outcome="",
        review="", route="luna", thread="", worktree="", tokens=9000, live_mtime=None,
        last_state="", last_run="", gauge="", boundary="", mark="", paths={"lock": path},
    )
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, (record,)), locks=ag_sources.LockTable())

    undecided = ag_runs.RunRecord(
        id="cf", source=str(tmp_path / "runs"), files=("live",), exit_code=None, outcome="", review="",
        route="luna", thread="", worktree="", tokens=1000, live_mtime=None,
        last_state="", last_run="", gauge="", boundary="", mark="",
    )
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, (record, undecided)),
                 locks=ag_sources.LockTable())

    text = agg.render_header(agg.rows_from_inputs(view), view)
    live_line = next(line for line in text.splitlines() if line.startswith("LIVE"))

    # The reader learns the set is not "runs believed alive", and neither the dead nor the
    # undecidable run is in it.
    assert live_line == "LIVE 0: none (excluded: 1 died, 1 undecided)"
    assert "assay-p4-stall" not in live_line
    assert "cf " not in live_line


def test_an_unchanged_estate_prints_a_byte_identical_header_even_as_the_live_count_moves(tmp_path, hold_locks):
    git = _git(tmp_path, ("plat-19m-acceptkit",))
    peers = (_peer(tmp_path),)
    first, lock = _live_record(tmp_path, "plat-19m-pi", tokens=5000)
    hold_locks(lock)
    # A second writer update INSIDE the same bucket: the figure moved, the header must not.
    second = _live_record(tmp_path, "plat-19m-pi", tokens=5100)[0]
    first_records, second_records = (first,), (second,)

    first_view = _view(git, _run_set(tmp_path, first_records), peers=peers, now=4000.0)
    first_text = agg.render_header(agg.rows_from_inputs(first_view), first_view)
    # One second later, with a writer update inside the same bucket: the text must not move.
    second_view = _view(git, _run_set(tmp_path, second_records), peers=peers, now=4001.0)
    second_text = agg.render_header(agg.rows_from_inputs(second_view), second_view)

    assert first_text == second_text
    assert "2026-" not in first_text


def test_a_context_bucket_edge_does_change_the_header(tmp_path, hold_locks):
    git = _git(tmp_path, ("plat-19m-acceptkit",))
    below, below_lock = _live_record(tmp_path, "plat-19m-pi-a", tokens=49_999)
    hold_locks(below_lock)

    below_view = _view(git, _run_set(tmp_path, (below,)))
    assert "LIVE 1: plat-19m-pi-a luna <50k" in agg.render_header(agg.rows_from_inputs(below_view), below_view)

    above, above_lock = _live_record(tmp_path, "plat-19m-pi-b", tokens=50_000)
    hold_locks(above_lock)
    above_view = _view(git, _run_set(tmp_path, (above,)))
    assert "LIVE 1: plat-19m-pi-b luna 50-150k" in agg.render_header(agg.rows_from_inputs(above_view), above_view)


def test_an_ended_run_beside_a_live_one_is_counted_but_not_listed(tmp_path, hold_locks):
    git = _git(tmp_path, ())
    ended = _record("p-pi-y1", source=str(tmp_path / "runs"), files=("done",), outcome="SUCCESS")
    live, lock = _live_record(tmp_path, "p-pi-y2", tokens=1000)
    hold_locks(lock)
    view = _view(git, _run_set(tmp_path, (ended, live)))

    line = next(line for line in agg.render_header(agg.rows_from_inputs(view), view).splitlines() if line.startswith("LIVE"))

    # An ended run is neither live nor an exclusion: it is a result, not a question.
    assert line == "LIVE 1: p-pi-y2 luna <50k"
    assert "p-pi-y1" not in line


def test_each_header_line_is_bounded_so_the_later_sections_survive_a_large_estate(tmp_path, hold_locks):
    branches = tuple(f"cmru-20261124_053644-backlog-ki{i}" for i in range(200))
    git = _git(tmp_path, branches, merged=frozenset())
    results = tuple(_result(tmp_path, name=f"rgw-{i}", project="agctl") for i in range(200))
    # 50 real peers (each with prose naming another package, so no row joins them).
    peers = tuple(_peer(tmp_path, peer=f"p{i}", package=f"other{i}") for i in range(50))
    records = tuple(_live_record(tmp_path, f"r{i}", tokens=1) for i in range(100))
    hold_locks(*(lock for _record, lock in records))
    view = _view(
        git,
        _run_set(tmp_path, tuple(record for record, _lock in records)),
        results=results,
        peers=peers,
        handover=None,
    )

    text = agg.render_header(agg.rows_from_inputs(view), view)
    lines = text.splitlines()

    assert len(text.encode("utf-8")) <= agg.HEADER_LIMIT
    assert agg.HEADER_MARKER not in text
    # PHASE leads (AGC-25) and is ONE bounded line whatever the estate, so it neither
    # crowds the block nor gets crowded out by it.
    assert [line.split()[0] for line in lines] == ["PHASE", "MONITORS", "MERGE", "LEASES", "LIVE", "PEERS", "HANDOVER"]
    assert lines[0] == "PHASE none"
    assert "+192 more" in lines[2]
    assert "+92 more" in lines[4]
    assert "+42 more" in lines[5]


def test_the_merge_queue_line_is_read_from_the_handover_when_it_exists(tmp_path):
    view = _view(_git(tmp_path, ("plat-19m-acceptkit",)), _run_set(tmp_path, ()), merge_queue="q293 plat-19m, q294 core-ciu")

    text = agg.render_header(agg.rows_from_inputs(view), view)

    assert text.splitlines()[2] == "MERGE QUEUE 1: q293 plat-19m, q294 core-ciu [the current handover's MERGE QUEUE line (prose), unverified]"


def test_the_merge_line_falls_back_to_unmerged_branches_only_when_the_queue_is_absent(tmp_path):
    view = _view(_git(tmp_path, ("plat-19m-acceptkit",)), _run_set(tmp_path, ()), merge_queue="")

    text = agg.render_header(agg.rows_from_inputs(view), view)

    # The label itself says which source this is: `MERGE` is the DESIGN 8 item 1d fallback,
    # `MERGE QUEUE` is the handover line.
    assert text.splitlines()[2] == "MERGE 1: plat-19m-acceptkit " + "2" * 9
    assert "MERGE QUEUE" not in text
    assert view.merge_queue_detail == "no MERGE QUEUE line in the handover"


def test_a_header_exactly_at_the_limit_is_not_marked(tmp_path):
    git = _git(tmp_path, ("p",))
    view = _view(git, _run_set(tmp_path, ()))
    text = agg.render_header(agg.rows_from_inputs(view), view)

    assert len(text) < agg.HEADER_LIMIT
    assert agg.HEADER_MARKER not in text


def test_truncation_leaves_a_block_that_fits_completely_alone():
    short = ["MERGE 0: none", "LEASES 0: none"]

    assert agg._truncate(short).splitlines() == short


def test_truncation_after_one_fitting_line_keeps_that_line_only():
    truncated = agg._truncate(["MERGE 0: none", "L" * 6000])

    assert truncated.splitlines() == ["MERGE 0: none", agg.HEADER_MARKER]


def test_truncation_counts_BYTES_not_code_points():
    # A non-ASCII line is longer in bytes than in code points; the cap is documented in bytes.
    line = "é" * 4000

    truncated = agg._truncate([line])

    assert len(truncated.encode("utf-8")) <= agg.HEADER_LIMIT
    assert truncated.endswith(agg.HEADER_MARKER)


def test_truncation_keeps_whole_lines_and_marks_the_block():
    truncated = agg._truncate(["é" * 10, "b" * 5000])

    assert truncated.splitlines() == ["é" * 10, agg.HEADER_MARKER]
    assert len(truncated.encode("utf-8")) <= agg.HEADER_LIMIT


def test_truncation_of_a_single_over_long_line_cuts_it_and_marks_it():
    truncated = agg._truncate(["x" * 6000])

    assert truncated.endswith("\n" + agg.HEADER_MARKER)
    assert len(truncated.encode("utf-8")) <= agg.HEADER_LIMIT


def test_a_runs_cell_without_a_context_figure_says_so(tmp_path):
    git = _git(tmp_path, ("p-ciu-r2fix",))
    records = (_record("p-ciu-r2fix-pi", source=str(tmp_path / "runs"), files=("done",), outcome="SUCCESS",
                       tokens=None, worktree=_worktree(tmp_path, "p-ciu-r2fix").path),)

    (row,) = agg.rows_from_inputs(_view(git, _run_set(tmp_path, records)))

    assert "p-ciu-r2fix-pi SUCCESS exit 0" in row.fields["runs"].detail
    assert "k " not in row.fields["runs"].detail and "0k" not in row.fields["runs"].detail


def test_a_gate_result_with_no_slot_held_says_so(tmp_path):
    git = _git(tmp_path, ("cmru-x",))

    (row,) = agg.rows_from_inputs(_view(git, _run_set(tmp_path, ()), results=(_result(tmp_path, project="x", sha="2" * 40),)))

    assert row.fields["gates"].value.startswith("tests PASS")
    assert "no gate slot held" in row.fields["gates"].detail


# --- the handler ----------------------------------------------------------------------------------


def test_the_handler_keeps_the_other_sources_when_no_root_resolves(monkeypatch, tmp_path):
    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (None, "not a git repository"))
    records = (_record("assay-p4-stall", source=str(tmp_path / "runs")),)
    monkeypatch.setattr(ag_runs, "read", lambda config: _run_set(tmp_path, records))
    monkeypatch.setattr(ag_sources, "scan_gate_slots", lambda config, locks: ag_sources.SlotScan((_slot(state="held", pid=7),)))
    monkeypatch.setattr(ag_sources, "scan_results", lambda config: ag_sources.GateScan(()))
    monkeypatch.setattr(ag_sources, "scan_peers", lambda config: ag_sources.PeerScan((_peer(tmp_path, package="assay"),)))
    monkeypatch.setattr(ag_sources, "read_own_handover", lambda config: ("/h", 1000.0, ""))
    runtime = FakeRuntime()

    assert agg.run(Args(), runtime, config=_config(tmp_path)) == 0
    text = str(runtime.output.last)

    assert "estate: git UNKNOWN (not a git repository)" in text
    assert "PACKAGE assay-p4-stall" in text
    assert "gate slots 1 (1 held" in text
    assert "PACKAGE assay-p4-stall" in text


def test_the_json_handler_reports_an_unresolvable_root_as_structured_unknown(monkeypatch, tmp_path):
    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (None, "not a git repository"))
    monkeypatch.setattr(ag_runs, "read", lambda config: _run_set(tmp_path, ()))
    monkeypatch.setattr(ag_sources, "scan_gate_slots", lambda config, locks: ag_sources.SlotScan(()))
    monkeypatch.setattr(ag_sources, "scan_results", lambda config: ag_sources.GateScan(()))
    monkeypatch.setattr(ag_sources, "scan_peers", lambda config: ag_sources.PeerScan(()))
    monkeypatch.setattr(ag_sources, "read_own_handover", lambda config: ("", None, "no CONTROLLER_REPO is configured"))
    runtime = FakeRuntime(json_mode=True)

    assert agg.run(Args(), runtime, config=_config(tmp_path)) == 0
    payload = runtime.output.last

    assert payload["root"] is None
    assert payload["rows"] == []
    assert "detail" in payload["unknown"]["root"]
    assert payload["sources"]["gate_slots"] == []


def _patched(monkeypatch, view):
    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (view.git.root, view.git.detail))
    monkeypatch.setattr(gitstate, "read_view", lambda root: view.git)
    monkeypatch.setattr(ag_sources, "scan_gate_slots", lambda config, locks: ag_sources.SlotScan(view.slots, view.slots_detail))
    monkeypatch.setattr(ag_sources, "scan_results", lambda config: ag_sources.GateScan(view.results, view.results_detail))
    monkeypatch.setattr(ag_sources, "scan_peers", lambda config: ag_sources.PeerScan(view.peers, view.peers_detail))
    monkeypatch.setattr(ag_sources, "read_own_handover", lambda config: (view.handover_path, view.handover_mtime, view.handover_detail))
    monkeypatch.setattr(ag_runs, "read", lambda config: view.run_set)


def test_the_handler_prints_the_json_schema_with_every_source(monkeypatch, tmp_path):
    git = _git(tmp_path, ("plat-19m-acceptkit",))
    peers = (_peer(tmp_path, package="plat-19m"),)
    results = (_result(tmp_path, project="plat-19m", sha="2" * 40),)
    view = _view(git, _run_set(tmp_path, ()), peers=peers, results=results, slots=(_slot(state="held"),))
    _patched(monkeypatch, view)
    runtime = FakeRuntime(json_mode=True)

    assert agg.run(Args(), runtime, config=_config(tmp_path)) == 0
    payload = runtime.output.last

    assert payload["schema"] == "agctl-estate/1"
    assert payload["root"] == git.root
    assert payload["git"]["worktrees"] == 2
    assert payload["sources"]["runs"]["records"] == 0
    assert payload["sources"]["gate_slots"][0]["state"] == "held"
    assert payload["sources"]["gate_results"] == 1
    assert payload["sources"]["peers"][0]["lines"] == 1
    assert payload["sources"]["handover"]["mtime"] == 1000.0
    row = payload["rows"][0]
    assert row["package"] == "plat-19m-acceptkit"
    assert row["branches"] == ["plat-19m-acceptkit"]
    assert row["unmerged"] == ["plat-19m-acceptkit"]
    assert set(row) == {"package", "branches", "unmerged", *agg.FIELDS}
    assert row["merged"]["value"].startswith("no")
    assert row["gates"]["value"].startswith("tests PASS")


def test_the_handler_prints_rows_as_text(monkeypatch, tmp_path):
    _patched(monkeypatch, _view(_git(tmp_path, ("plat-19m-acceptkit",)), _run_set(tmp_path, ())))
    runtime = FakeRuntime()

    assert agg.run(Args(), runtime, config=_config(tmp_path)) == 0

    assert "PACKAGE plat-19m-acceptkit" in str(runtime.output.last)


def test_the_header_flag_prints_the_header_text(monkeypatch, tmp_path):
    _patched(monkeypatch, _view(_git(tmp_path, ("plat-19m-acceptkit",)), _run_set(tmp_path, ())))
    runtime = FakeRuntime()

    assert agg.run(Args(header=True), runtime, config=_config(tmp_path)) == 0

    # The PHASE line's BRANCH depends on the ambient environment: this shell exports
    # CLAUDE_CODE_SESSION_ID and the gate container exports neither, so a test that
    # hard-codes "none" passes locally and FAILS in the lane (measured). Assert the shape
    # here and pin both branches explicitly in the PHASE tests below.
    lines = str(runtime.output.last).splitlines()
    assert lines[0].startswith("PHASE ")
    assert lines[1].startswith("MONITORS ")
    assert lines[2].startswith("MERGE 1: plat-19m-acceptkit")


def test_the_header_refuses_a_json_request_with_the_documented_exit_code(monkeypatch, tmp_path):
    _patched(monkeypatch, _view(_git(tmp_path, ("plat-19m",)), _run_set(tmp_path, ())))

    with pytest.raises(CliFailure, match="cannot be combined with --json") as raised:
        agg.run(Args(header=True), FakeRuntime(json_mode=True), config=_config(tmp_path))

    # README and DESIGN both document 2 for a usage refusal, and cli-extended reads
    # `getattr(exc, "exit_code", 1)`: without `exit_code` the answer would silently be 1.
    assert raised.value.exit_code == 2
    assert raised.value.hint == "drop one of --header / --digest / --json"


def test_the_estate_cli_reports_the_refusal_with_exit_two_end_to_end(capsys):
    # The exit status is the CONTRACT a script tests for, so it is asserted through the real
    # cli-extended runner rather than on the exception alone. Nothing is read: the refusal
    # comes before the first source, so this test needs no fixture tree at all.
    from agctl import cli as agcli

    code = agcli.build_cli(agcli.CliIdentity("AGCTL", "1.0.0", "n", "agctl")).run(
        argv=["estate", "--header", "--json"]
    )

    assert code == 2
    assert "cannot be combined" in capsys.readouterr().err


def test_the_header_refusal_needs_no_source_read_at_all(monkeypatch, tmp_path):
    calls: list[str] = []

    def refuse(config):
        calls.append("read")
        return _run_set(tmp_path, ())

    monkeypatch.setattr(ag_runs, "read", refuse)

    with pytest.raises(CliFailure):
        agg.run(Args(header=True), FakeRuntime(json_mode=True), config=_config(tmp_path))

    assert calls == []


def test_read_view_takes_the_clock_it_is_given(tmp_path, monkeypatch):
    # `now` is injectable so an age assertion is decidable; without it the clock is time.time().
    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (str(tmp_path / "repo"), ""))
    monkeypatch.setattr(gitstate, "read_view", lambda root: _git(tmp_path, ()))
    monkeypatch.setattr(ag_sources, "scan_gate_slots", lambda config, locks: ag_sources.SlotScan(()))
    monkeypatch.setattr(ag_sources, "scan_results", lambda config: ag_sources.GateScan(()))
    monkeypatch.setattr(ag_sources, "scan_peers", lambda config: ag_sources.PeerScan(()))
    monkeypatch.setattr(ag_sources, "read_own_handover", lambda config: ("/h", 10.0, ""))
    monkeypatch.setattr(ag_runs, "read", lambda config: _run_set(tmp_path, ()))

    view = agg.read_view(_config(tmp_path), now=4000.0)

    assert view.now == 4000.0
    assert view.git.root == str(tmp_path / "repo")


def test_a_handover_without_a_merge_queue_line_says_so(tmp_path):
    handover = tmp_path / "HANDOFF.md"
    handover.write_text("# handover\nno queue line here\n", encoding="utf-8")

    value, detail = agg._merge_queue(str(handover))

    assert value == ""
    assert "no MERGE QUEUE line" in detail


def test_a_short_sha_is_not_enough_to_name_a_head(tmp_path):
    # A 6-character prefix would match unrelated commits; `SHORT_SHA` is the floor.
    assert agg._sha_matches("2" * 6, "2" * 40) is False
    assert agg._sha_matches("2" * 7, "2" * 40) is True
    assert agg._sha_matches("9" * 7, "2" * 40) is False


def test_a_merge_queue_line_is_cut_to_its_bound(tmp_path):
    handover = tmp_path / "HANDOFF.md"
    handover.write_text("MERGE QUEUE: " + "x" * 300 + "\n", encoding="utf-8")

    value, detail = agg._merge_queue(str(handover))

    assert detail == ""
    assert len(value) <= agg.MERGE_QUEUE_LIMIT
    assert value.endswith("~")


def test_a_merge_queue_line_is_found_even_when_it_sits_far_from_the_end(tmp_path):
    handover = tmp_path / "HANDOFF.md"
    handover.write_text("MERGE QUEUE (ready now): q293\n" + "prose\n" * 5000, encoding="utf-8")

    value, detail = agg._merge_queue(str(handover))

    assert value == "MERGE QUEUE (ready now): q293"
    assert detail == ""


def test_no_handover_path_is_stated_not_silently_empty():
    value, detail = agg._merge_queue("")

    assert value == ""
    assert "no handover path is configured" in detail


def test_the_handler_reads_the_live_inputs_only_through_the_readers(tmp_path, monkeypatch):
    # A config with the live shapes but every reader patched: the handler itself must not read
    # a file, and the JSON payload must carry only what the readers returned.
    git = _git(tmp_path, ("p-x",))
    view = _view(git, _run_set(tmp_path, ()))
    _patched(monkeypatch, view)
    runtime = FakeRuntime(json_mode=True)

    assert agg.run(Args(), runtime, config=_config(tmp_path)) == 0
    payload = json.loads(json.dumps(runtime.output.last))
    assert payload["sources"]["gate_slots"] == []


def test_a_branch_merged_into_origin_main_reads_as_yes(tmp_path):
    git = _git(tmp_path, ("plat-19m-acceptkit",), merged=frozenset({"main", "plat-19m-acceptkit"}))

    (row,) = agg.rows_from_inputs(_view(git, _run_set(tmp_path, ())))

    assert row.fields["merged"].value == "yes"
    assert row.unmerged == ()
    assert row.fields["merged"].detail == ""


def test_a_merge_list_that_is_present_but_does_not_name_the_branch_is_no(tmp_path):
    git = _git(tmp_path, ("plat-19m-acceptkit",), merged=frozenset({"main"}))

    (row,) = agg.rows_from_inputs(_view(git, _run_set(tmp_path, ())))

    assert row.unmerged == ("plat-19m-acceptkit",)
    assert "merge candidate" in row.fields["merged"].detail


def test_the_header_renders_a_claim_as_one_phase_line(tmp_path):
    # The rendering half: what `_own_phase` returns is what the header shows.
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, ()), phase="READY-FOR-COMPACT",
                 phase_next="handover written")
    text = agg.render_header(agg.rows_from_inputs(view), view)
    assert text.splitlines()[0] == 'PHASE READY-FOR-COMPACT next="handover written"'


def test_a_long_next_step_is_bounded_in_the_phase_line(tmp_path):
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, ()), phase="IMPLEMENTING",
                 phase_next="x" * 200)
    line = agg._phase_line(view)
    assert len(line.encode("utf-8")) < 120


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"phase": "", "phase_detail": ""}, "PHASE none"),
        ({"phase": "", "phase_detail": "no CTL_SESSION_ID in this shell"}, "PHASE no CTL_SESSION_ID in this shell"),
        ({"phase": "BLOCKED", "phase_next": ""}, "PHASE BLOCKED"),
    ],
)
def test_the_phase_line_distinguishes_never_said_from_could_not_read(kwargs, expected, tmp_path):
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, ()), **kwargs)
    assert agg._phase_line(view) == expected


def test_own_phase_reads_the_callers_emitted_claim(tmp_path, monkeypatch):
    # The reading half: the SAME resolution `agctl state` uses, so a session sees its own
    # claim — and `none` when it has never spoken.
    from agctl import state_cli
    from agctl import state as ag_state

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.setenv("CTL_SESSION_ID", "own-session")
    state_cli.append(
        state_cli.state_path("own-session"),
        ag_state.SessionState(session="own-session", phase="READY-FOR-COMPACT", next="handover written"),
    )

    assert agg._own_phase() == ("READY-FOR-COMPACT", "handover written", "")


def test_own_phase_reports_a_session_id_that_cannot_be_a_filename(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.setenv("CTL_SESSION_ID", "../escape")
    phase, next_text, detail = agg._own_phase()
    assert phase == "" and next_text == ""
    assert "not a path" in detail


def test_own_phase_says_so_when_the_shell_carries_no_session_id(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.delenv("CTL_SESSION_ID", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    phase, _next, detail = agg._own_phase()
    assert phase == "" and "no CTL_SESSION_ID" in detail


def test_own_phase_reports_an_unreadable_state_file_instead_of_none(tmp_path, monkeypatch):
    # A permission error is not "never said": the detail must say so, because a blank
    # would read as "no phase applies", which is itself a claim.
    from agctl import state_cli

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.setenv("CTL_SESSION_ID", "locked")
    path = state_cli.state_path("locked")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    path.chmod(0o000)
    try:
        phase, _next, detail = agg._own_phase()
    finally:
        path.chmod(0o644)
    assert phase == ""
    assert "cannot read" in detail


def test_own_phase_is_none_for_a_session_that_never_emitted(tmp_path, monkeypatch):
    # The "file absent" branch: never having spoken is `none`, never an error and never a
    # default phase. Both ambient ids are cleared so this holds on any machine.
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.setenv("CTL_SESSION_ID", "quiet-session")
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    assert agg._own_phase() == ("", "", "")


# --- the digest section (AGC-52) ----------------------------------------------------------------


def _thresholds(monkeypatch, tmp_path, stall="600", hung="1800"):
    monkeypatch.setenv(agg.STALL_SETTING, stall)
    monkeypatch.setenv(agg.HUNG_SETTING, hung)
    # A configured state directory with no hook log keeps BLOCKED-UNKNOWN out of these
    # estate-only witnesses; the recorder's own witnesses set their own directory.
    monkeypatch.setenv("CTX_STATE_DIR", str(tmp_path / "hook-state"))


def _digest(config, view, monkeypatch, **kwargs):
    _patched(monkeypatch, view)
    runtime = FakeRuntime()
    assert agg.run(Args(digest=True, **kwargs), runtime, config=config) == 0
    return str(runtime.output.last)


def _rows(config, view, now=None):
    return agg.digest_items(config, view, now)


def test_the_digest_prints_render_header_unchanged_then_one_row_per_trigger(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    git = _git(tmp_path, ("plat-19m",))
    result = _result(tmp_path, name="rgw-fail-1", lane="tests", verdict="FAIL")
    view = _view(git, _run_set(tmp_path, ()), results=(result,))
    config = _config(tmp_path)

    text = _digest(config, view, monkeypatch)

    # The header is read by the SAME handler, so its own PHASE reads the caller's claim; comparing
    # against a hand-built view would compare two different environments.
    runtime = FakeRuntime()
    assert agg.run(Args(header=True), runtime, config=config) == 0
    header = str(runtime.output.last)
    assert text.startswith(header)
    assert "DIGEST 1: need a look" in text
    assert f"GATE tests FAIL v1001 {'2' * 9} [{tmp_path / 'gates' / 'rgw-fail-1' / 'lane.log'}]" in text


def test_two_digests_of_an_unchanged_estate_are_byte_identical(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    git = _git(tmp_path, ("plat-19m",))
    view = _view(git, _run_set(tmp_path, ()), results=(_result(tmp_path, verdict="FAIL"),))

    first = _digest(_config(tmp_path), view, monkeypatch)
    second = _digest(_config(tmp_path), view, monkeypatch)

    # THE ORACLE the whole design rests on (decision section 6 step 2): no moving timestamp,
    # no re-stated verdict, nothing that changes while the estate does not.
    assert first == second
    assert "2026-" not in first


def test_an_empty_estate_still_prints_that_the_digest_is_empty(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    # A state directory with no hook log: the recorder is configured and simply has nothing.
    monkeypatch.setenv("CTX_STATE_DIR", str(tmp_path / "state"))
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, ()))

    rows = _rows(_config(tmp_path), view, now=4000.0)

    assert rows == []
    assert agg.render_digest(rows) == "DIGEST 0: " + agg.DIGEST_EMPTY + "\n"


def test_the_digest_refuses_json_before_reading_any_source(monkeypatch, tmp_path):
    calls: list[str] = []

    def refuse(config):
        calls.append("read")
        return _run_set(tmp_path, ())

    monkeypatch.setattr(ag_runs, "read", refuse)

    with pytest.raises(CliFailure, match="cannot be combined with --json") as raised:
        agg.run(Args(digest=True), FakeRuntime(json_mode=True), config=_config(tmp_path))

    assert raised.value.exit_code == 2
    assert raised.value.hint == "drop one of --header / --digest / --json"
    assert calls == []


def test_the_estate_cli_reports_the_digest_refusal_with_exit_two(capsys):
    from agctl import cli as agcli

    code = agcli.build_cli(agcli.CliIdentity("AGCTL", "1.0.0", "n", "agctl")).run(
        argv=["estate", "--digest", "--json"]
    )

    assert code == 2
    assert "cannot be combined" in capsys.readouterr().err


def test_a_mutation_lane_over_budget_with_zero_survived_and_zero_fail_is_unproven(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    lane_log = tmp_path / "gates" / "rgw-budget-1" / "lane.log"
    lane_log.parent.mkdir(parents=True)
    lane_log.write_text("KILLED: a\nKILLED: b\nstatus: running\n", encoding="utf-8")
    result = _result(tmp_path, name="rgw-budget-1", verdict="BUDGET_EXCEEDED")
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, ()), results=(result,))

    rows = _rows(_config(tmp_path), view, now=4000.0)

    assert rows == [(
        "GATE",
        "tests BUDGET_EXCEEDED v1001 " + "2" * 9,
        str(lane_log),
        "2 KILLED 0 SURVIVED 0 FAIL -- UNPROVEN (AGC-51)",
    )]
    assert agg._mutation_counts(lane_log) == (2, 0, 0)


def test_a_mutation_lane_with_evidence_is_not_unproven_and_a_missing_log_says_so(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    lane_log = tmp_path / "gates" / "rgw-budget-2" / "lane.log"
    lane_log.parent.mkdir(parents=True)
    lane_log.write_text("KILLED: a\nSURVIVED: b\nFAIL: c\n", encoding="utf-8")
    evidenced = _result(tmp_path, name="rgw-budget-2", verdict="BUDGET_EXCEEDED")
    missing = _result(tmp_path, name="rgw-budget-3", verdict="BUDGET_EXCEEDED", sha="3" * 40)

    rows = _rows(_config(tmp_path), _view(_git(tmp_path, ()), _run_set(tmp_path, ()), results=(evidenced, missing), now=4000.0), now=4000.0)

    notes = {row[2]: row[3] for row in rows}
    assert notes[str(lane_log)] == "1 KILLED 1 SURVIVED 1 FAIL"
    assert "progress unknown: no readable lane.log counts" in notes[
        str(tmp_path / "gates" / "rgw-budget-3" / "lane.log")
    ]
    assert agg._mutation_counts(tmp_path / "nope" / "lane.log") is None


def test_a_passing_gate_is_not_a_trigger_and_an_unknown_verdict_still_is(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    passed = _result(tmp_path, name="rgw-pass", verdict="PASS")
    unknown = _result(tmp_path, name="rgw-unknown", verdict="UNKNOWN")
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, ()), results=(passed, unknown), now=4000.0)

    rows = _rows(_config(tmp_path), view, now=4000.0)

    assert [(row[0], row[1]) for row in rows] == [("GATE", "tests UNKNOWN v1001 " + "2" * 9)]


def test_an_ended_run_that_nobody_acted_on_names_its_evidence_file(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    done = tmp_path / "runs" / "r-uncommitted.done"
    done.parent.mkdir(parents=True)
    done.write_text("EXIT=0 OUTCOME=UNCOMMITTED\n", encoding="utf-8")
    uncommitted = _record("r-uncommitted", source=str(tmp_path / "runs"), outcome="UNCOMMITTED", paths={"done": done})
    # A YIELD position is a run that stopped, whether or not its outcome class says so.
    last = tmp_path / "runs" / "r-yield.last.txt"
    last.write_text("YIELD run=r-yield gauge=212k\n", encoding="utf-8")
    yielded = _record("r-yield", source=str(tmp_path / "runs"), outcome="", last_state="YIELD", paths={"last.txt": last})
    # Neither a trigger nor evidence: the row is not invented for an ordinary fallback.
    plain = _record("r-plain", source=str(tmp_path / "runs"), outcome="FAILED", paths={})
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, (uncommitted, yielded, plain)), now=4000.0)

    rows = _rows(_config(tmp_path), view, now=4000.0)

    assert rows == [
        ("RUN-ENDED", "r-uncommitted UNCOMMITTED", str(done), ""),
        ("RUN-ENDED", "r-yield YIELD", str(last), ""),
    ]


def test_an_ended_run_with_no_record_path_names_the_runs_directory_as_evidence(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    record = _record("r-success", source=str(tmp_path / "runs"), outcome="SUCCESS", paths={})
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, (record,)), now=4000.0)

    rows = _rows(_config(tmp_path), view, now=4000.0)

    assert rows == [("RUN-ENDED", "r-success SUCCESS", str(tmp_path / "runs"), "")]


def _active_with_live(tmp_path, run_id, payload_text):
    (tmp_path / "runs").mkdir(parents=True, exist_ok=True)
    live = tmp_path / "runs" / f"{run_id}.live"
    lock = tmp_path / "runs" / f"{run_id}.lock"
    live.write_text(payload_text, encoding="utf-8")
    lock.touch()
    record = _record(run_id, source=str(tmp_path / "runs"), files=("live", "lock"), outcome="",
                     paths={"live": live, "lock": lock})
    return record, lock


def test_a_stalled_or_hung_live_run_is_a_trigger_and_a_working_tool_is_not(tmp_path, monkeypatch, hold_locks):
    _thresholds(monkeypatch, tmp_path)
    stalled, stalled_lock = _active_with_live(tmp_path, "r-stalled", '{"last_event_epoch": 1000}')
    hung, hung_lock = _active_with_live(
        tmp_path, "r-hung",
        '{"last_event_epoch": 3999, "tool_in_flight": "Bash", "progress_measured": false,'
        ' "tool_in_flight_started_epoch": 2000}',
    )
    working, working_lock = _active_with_live(
        tmp_path, "r-working",
        '{"last_event_epoch": 3990, "tool_in_flight": "Bash", "progress_measured": true,'
        ' "tool_in_flight_started_epoch": 3990, "progress_epoch": 3995}',
    )
    hold_locks(stalled_lock, hung_lock, working_lock)
    view = _view(
        _git(tmp_path, ()),
        _run_set(tmp_path, (stalled, hung, working)),
        now=4000.0,
    )

    rows = _rows(_config(tmp_path), view, now=4000.0)

    labels = [(row[0], row[1]) for row in rows]
    assert labels == [
        ("RUN-STALLED", "r-stalled <1h"),
        ("RUN-HUNG-TOOL", "r-hung <1h"),
    ]


def test_a_hung_tool_with_measured_progress_still_needs_the_progress_age_to_be_old(tmp_path, monkeypatch, hold_locks):
    _thresholds(monkeypatch, tmp_path)
    old_progress, old_lock = _active_with_live(
        tmp_path, "r-old-progress",
        '{"last_event_epoch": 3999, "tool_in_flight": "Bash", "progress_measured": true,'
        ' "tool_in_flight_started_epoch": 2000, "progress_epoch": 1000}',
    )
    unmeasured, unmeasured_lock = _active_with_live(
        tmp_path, "r-unmeasured",
        '{"last_event_epoch": 3999, "tool_in_flight": "Bash",'
        ' "tool_in_flight_started_epoch": 2000}',
    )
    hold_locks(old_lock, unmeasured_lock)
    view = _view(
        _git(tmp_path, ()),
        _run_set(tmp_path, (old_progress, unmeasured)),
        now=4000.0,
    )

    rows = _rows(_config(tmp_path), view, now=4000.0)

    assert [row[1] for row in rows] == ["r-old-progress <1h", "r-unmeasured <1h"]


def test_a_live_sidecar_that_cannot_be_read_is_reported_rather_than_skipped(tmp_path, monkeypatch, hold_locks):
    _thresholds(monkeypatch, tmp_path)
    broken, lock = _active_with_live(tmp_path, "r-broken", "{not json")
    # A JSON ARRAY is readable but not an object: still an unknown payload.
    array, array_lock = _active_with_live(tmp_path, "r-array", "[]")
    # A held lock with no live sidecar is undecidable progress, not an invented stall.
    no_live_lock = tmp_path / "runs" / "r-no-live.lock"
    no_live_lock.touch()
    no_live = _record("r-no-live", source=str(tmp_path / "runs"), files=("lock",), outcome="",
                      paths={"lock": no_live_lock})
    hold_locks(lock, array_lock, no_live_lock)
    view = _view(
        _git(tmp_path, ()),
        _run_set(tmp_path, (broken, array, no_live)),
        now=4000.0,
    )

    rows = _rows(_config(tmp_path), view, now=4000.0)

    assert [(row[0], row[1]) for row in rows] == [
        ("RUN-UNKNOWN", "r-broken live sidecar is not readable JSON"),
        ("RUN-UNKNOWN", "r-array live sidecar is not readable JSON"),
    ]
    assert agg._live_payload(None) is None
    assert agg._live_payload(tmp_path / "runs" / "missing.live") is None


@pytest.mark.parametrize("epoch", [None, True, "1000", 5000])
def test_an_age_needs_a_number_that_is_not_in_the_future(epoch):
    assert agg._age(4000.0, epoch) is None


def test_a_print_transport_is_an_unsteerable_launch_and_rpc_or_absent_is_not(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    print_run = _record("r-print", source=str(tmp_path / "runs"), outcome="", paths={})
    rpc_run = _record("r-rpc", source=str(tmp_path / "runs"), outcome="", paths={})
    absent_run = _record("r-absent", source=str(tmp_path / "runs"), outcome="", paths={})
    (tmp_path / "runs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runs" / "r-print.transport").write_text("print\n", encoding="utf-8")
    (tmp_path / "runs" / "r-rpc.transport").write_text("rpc\n", encoding="utf-8")
    (tmp_path / "runs" / "r-absent.transport").write_text("\n", encoding="utf-8")
    view = _view(
        _git(tmp_path, ()),
        _run_set(tmp_path, (print_run, rpc_run, absent_run)),
        locks=ag_sources.LockTable(),
        now=4000.0,
    )

    rows = _rows(_config(tmp_path), view, now=4000.0)

    assert [(row[0], row[1]) for row in rows] == [
        ("LAUNCH", "r-print transport=print -- not steerable by design (AGC-50)")
    ]
    assert agg._transport(tmp_path / "runs" / "r-absent.transport") == ""
    assert agg._transport(tmp_path / "runs" / "does-not-exist.transport") == ""


def test_a_blocked_call_is_one_content_free_row_naming_the_hook_log(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    state = tmp_path / "state"
    (state / "hooks").mkdir(parents=True)
    log = state / "hooks" / "hook-log.jsonl"
    log.write_text(
        '{"ev": "PostToolUse", "keys": ["session_id"]}\n'
        '{not json\n'
        '{"ev": "blocked-call", "tool": "Bash", "reason": "tmux guard: host server call refused"}\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("CTX_STATE_DIR", str(state))
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, ()))

    rows = _rows(_config(tmp_path), view, now=4000.0)

    assert rows == [(
        "BLOCKED-CALL",
        "Bash tmux guard: host server call refused",
        str(log),
        "",
    )]


def test_no_state_directory_is_reported_instead_of_silence_and_tail_reads_survive_junk(tmp_path, monkeypatch):
    _thresholds(monkeypatch, tmp_path)
    monkeypatch.delenv("CTX_STATE_DIR", raising=False)
    # No repo beside the config and no repo state: the recorder's location is genuinely unknown.
    view = _view(gitstate.GitView("", (), frozenset(), "unknown", "no git work tree"), _run_set(tmp_path, ()))

    rows = _rows(_config(tmp_path, repo_state_dir=None), view, now=4000.0)

    assert [row[0] for row in rows] == ["BLOCKED-UNKNOWN"]
    assert "no hook state directory" in rows[0][1]

    # An unreadable log is empty, not an exception; a very old blocked line outside the tail
    # window is not re-reported forever.
    assert agg._blocked_calls(tmp_path / "missing.jsonl") == []
    assert agg._blocked_calls(tmp_path) == []


def test_the_hook_log_path_prefers_the_environment_then_the_controller_home_then_the_repo(tmp_path, monkeypatch):
    monkeypatch.setenv("CTX_STATE_DIR", str(tmp_path / "explicit"))
    assert agg._hook_log_path(_config(tmp_path, repo_state_dir=tmp_path / "rs"), "")[0] == (
        tmp_path / "explicit" / "hooks" / "hook-log.jsonl"
    )

    monkeypatch.delenv("CTX_STATE_DIR")
    assert agg._hook_log_path(_config(tmp_path, repo_state_dir=tmp_path / "rs"), "")[0] == (
        tmp_path / "rs" / "hooks" / "hook-log.jsonl"
    )
    assert agg._hook_log_path(_config(tmp_path, repo_state_dir=None), "") == (
        None, "no hook state directory: set CTX_STATE_DIR or keep a .controller-state beside the repo"
    )

    repo = tmp_path / "repo"
    (repo / ".controller-state").mkdir(parents=True)
    assert agg._hook_log_path(_config(tmp_path, repo_state_dir=None), str(repo))[0] == (
        repo / ".controller-state" / "hooks" / "hook-log.jsonl"
    )


def test_a_setting_reads_the_typed_snapshot_env_then_host_toml_then_wheel_default(tmp_path, monkeypatch):
    live = tmp_path / "live"
    live.mkdir()
    config = _config(tmp_path, live_config_dir=live)
    repo = tmp_path / "repo"

    monkeypatch.setenv(agg.STALL_SETTING, "30")
    assert agg._setting(agg.STALL_SETTING, config, str(repo)) == (30, "")

    # A malformed caller value ("thirty") is refused by the snapshot naming the variable; a
    # non-positive value parses as an integer and is refused by the digest's own pos check.
    monkeypatch.setenv(agg.STALL_SETTING, "thirty")
    value, detail = agg._setting(agg.STALL_SETTING, config, str(repo))
    assert value is None and "controller configuration refused" in detail
    assert agg.STALL_SETTING in detail
    monkeypatch.setenv(agg.STALL_SETTING, "0")
    value, detail = agg._setting(agg.STALL_SETTING, config, str(repo))
    assert value is None and "is not a positive integer" in detail
    assert agg.STALL_SETTING in detail

    monkeypatch.delenv(agg.STALL_SETTING)
    # No host controller.toml: the wheel default supplies the value (never a literal here),
    # and the legacy host file is NOT a layer of the snapshot.
    legacy = config.home / ".env.controller.local"
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text(agg.STALL_SETTING + "=45\n", encoding="utf-8")
    assert agg._setting(agg.STALL_SETTING, config, str(repo)) == (600, "")

    host = live / "controller.toml"
    host.write_text("schema_version = 1\n[status]\nstall_seconds = 90\n", encoding="utf-8")
    assert agg._setting(agg.STALL_SETTING, config, str(repo)) == (90, "")

    host.write_text("schema_version = 1\n[status]\nstall_seconds = 0\n", encoding="utf-8")
    value, detail = agg._setting(agg.STALL_SETTING, config, str(repo))
    assert value is None and "controller configuration refused" in detail and "positive integer" in detail

    host.write_text("schema_version = 1\n[status]\nstall_seconds = \"ninety\"\n", encoding="utf-8")
    value, detail = agg._setting(agg.STALL_SETTING, config, str(repo))
    assert value is None and "controller configuration refused" in detail and "must be an integer" in detail


def test_the_digest_says_when_a_stall_threshold_could_not_be_resolved(tmp_path, monkeypatch):
    live = tmp_path / "live"
    live.mkdir()
    monkeypatch.setenv(agg.STALL_SETTING, "thirty")
    monkeypatch.setenv(agg.HUNG_SETTING, "thirty")
    monkeypatch.setenv("CTX_STATE_DIR", str(tmp_path / "hook-state"))
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, ()), now=4000.0)

    rows = _rows(_config(tmp_path, live_config_dir=live), view, now=4000.0)

    assert [row[0] for row in rows] == ["STALL-CONFIG"]
    assert agg.STALL_SETTING in rows[0][1] and agg.HUNG_SETTING in rows[0][1]
    assert rows[0][2] == str(live / "controller.toml")


def test_a_refused_snapshot_costs_both_threshold_checks_and_a_valid_one_applies_them(tmp_path, monkeypatch, hold_locks):
    live = tmp_path / "live"
    live.mkdir()
    monkeypatch.setenv("CTX_STATE_DIR", str(tmp_path / "hook-state"))
    # A malformed stall value refuses the whole snapshot: the digest reports STALL-CONFIG and
    # does NOT apply the stall threshold from anywhere else.
    monkeypatch.setenv(agg.STALL_SETTING, "thirty")
    stalled, lock = _active_with_live(tmp_path, "r-stall-only", '{"tool_in_flight": "Bash", "tool_in_flight_started_epoch": 1000, "last_event_epoch": 1000}')
    hold_locks(lock)
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, (stalled,)), now=4000.0)
    rows = _rows(_config(tmp_path, live_config_dir=live), view, now=4000.0)
    assert [row[0] for row in rows] == ["STALL-CONFIG"]

    # A valid caller hung threshold over the wheel defaults still decides HUNG-TOOL.
    monkeypatch.delenv(agg.STALL_SETTING)
    monkeypatch.setenv(agg.HUNG_SETTING, "1800")
    hung, hung_lock = _active_with_live(tmp_path, "r-hung-only", '{"last_event_epoch": 3999, "tool_in_flight": "Bash", "progress_measured": false, "tool_in_flight_started_epoch": 1000}')
    hold_locks(hung_lock)
    view = _view(_git(tmp_path, ()), _run_set(tmp_path, (hung,)), now=4000.0)
    rows = _rows(_config(tmp_path, live_config_dir=live), view, now=4000.0)
    assert [row[0] for row in rows] == ["RUN-HUNG-TOOL"]
    assert rows[0][1] == "r-hung-only <1h"


def test_the_digest_row_body_is_bounded_where_it_is_composed():
    long_tool = "Bash " + "x" * 400
    text = agg.render_digest([("BLOCKED-CALL", long_tool, "/some/evidence.jsonl", "")])

    line = text.splitlines()[1]
    assert "~" in line
    body = line[len("BLOCKED-CALL "):].split(" [")[0]
    assert len(body.encode("utf-8")) <= agg.DIGEST_BODY_LIMIT

    # A note travels in parentheses, bounded the same way; a row with no evidence still
    # renders (BLOCKED-UNKNOWN has none) rather than being dropped.
    with_note = agg.render_digest([("BLOCKED-UNKNOWN", "no state", "", "x" * 400)])
    note_line = with_note.splitlines()[1]
    assert note_line.startswith("BLOCKED-UNKNOWN no state")
    assert "(x" in note_line and note_line.endswith("~)")


def test_the_digest_section_is_capped_by_whole_lines_with_its_own_marker():
    items = [("BLOCKED-CALL", f"Bash reason-{index} " + "y" * 100, f"/very/long/evidence/path/{index}.jsonl", "")
             for index in range(200)]

    text = agg.render_digest(items)

    assert len(text.encode("utf-8")) <= agg.DIGEST_LIMIT
    assert text.splitlines()[0].startswith("DIGEST 200:")
    assert text.rstrip("\n").splitlines()[-1] == agg.DIGEST_MARKER


def test_the_header_prints_the_watch_registry_as_one_monitors_row(tmp_path):
    view = _view(
        _git(tmp_path, ()),
        _run_set(tmp_path, ()),
        monitors=("sess-1 gate:agctl-tests", "sess-1 run:agc52"),
        handover=None,
    )

    text = agg.render_header(agg.rows_from_inputs(view), view)

    assert "MONITORS 2: sess-1 gate:agctl-tests; sess-1 run:agc52" in text

    # A corrupt record is named as unreadable and never hides the rest.
    broken = _view(
        _git(tmp_path, ()),
        _run_set(tmp_path, ()),
        monitors_detail="bad at /watches/bad.json",
        handover=None,
    )
    assert "MONITORS 0: none [unreadable: bad at /watches/bad.json]" in agg.render_header(
        agg.rows_from_inputs(broken), broken
    )
    assert agg._monitors_items([
        {"session": "s1", "subscriptions": [{"id": "gate:x"}]},
        {"session": "bad", "state": "unreadable", "path": "/p"},
    ]) == (("s1 gate:x",), "bad at /p")


def test_read_view_reads_the_watch_registry_from_the_resolved_home(tmp_path, monkeypatch):
    from agctl import watch

    config = _config(tmp_path)
    watch.add(config.home, session="s1", kind="gate", selector="x")
    (config.home / "watches" / "bad.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (str(tmp_path / "repo"), ""))
    monkeypatch.setattr(gitstate, "read_view", lambda root: _git(tmp_path, ()))
    monkeypatch.setattr(ag_sources, "scan_gate_slots", lambda config, locks: ag_sources.SlotScan(()))
    monkeypatch.setattr(ag_sources, "scan_results", lambda config: ag_sources.GateScan(()))
    monkeypatch.setattr(ag_sources, "scan_peers", lambda config: ag_sources.PeerScan(()))
    monkeypatch.setattr(ag_sources, "read_own_handover", lambda config: ("/h", 10.0, ""))
    monkeypatch.setattr(ag_runs, "read", lambda config: _run_set(tmp_path, ()))

    view = agg.read_view(config, now=4000.0)

    assert view.monitors == ("s1 gate:x",)
    assert "bad at" in view.monitors_detail


def test_a_setting_with_no_repo_root_reads_the_snapshot_host_source_from_the_environment(tmp_path, monkeypatch):
    live = tmp_path / "live"
    live.mkdir()
    monkeypatch.setenv(agg.STALL_SETTING, "thirty")
    # No repo root: the snapshot refuses naming the variable, and the value is never invented.
    value, detail = agg._setting(agg.STALL_SETTING, _config(tmp_path, live_config_dir=live), "")
    assert value is None and "controller configuration refused" in detail

    monkeypatch.delenv(agg.STALL_SETTING)
    # No host controller.toml: the wheel default supplies the value, with an empty detail.
    assert agg._setting(agg.STALL_SETTING, _config(tmp_path, live_config_dir=live), "") == (600, "")

    # A Config built without live_config_dir derives it from $HOME (~/.config/agctl).
    home = pathlib.Path(os.environ["HOME"])
    (home / ".config" / "agctl").mkdir(parents=True, exist_ok=True)
    (home / ".config" / "agctl" / "controller.toml").write_text(
        "schema_version = 1\n[status]\nstall_seconds = 77\n", encoding="utf-8"
    )
    assert agg._setting(agg.STALL_SETTING, _config(tmp_path), "") == (77, "")


def test_a_hung_tool_with_fresh_progress_is_long_not_hung_and_a_young_tool_is_no_trigger():
    now = 4000.0
    measured_and_fresh = {
        "tool_in_flight": "Bash",
        "tool_in_flight_started_epoch": 2000,
        "progress_measured": True,
        "progress_epoch": 3999,
        "last_event_epoch": 3999,
    }
    # Old tool, MEASURED progress that is fresh: LONG-TOOL, not HUNG-TOOL, and no stall.
    assert agg._run_health(measured_and_fresh, now, 600, 1800) is None
    young = {"tool_in_flight": "Bash", "tool_in_flight_started_epoch": 3990, "last_event_epoch": 3990}
    # No stall threshold resolved: a young tool is not a trigger and the None stall branch is
    # taken, which is what keeps an unresolved setting from inventing one.
    assert agg._run_health(young, now, None, 1800) is None


def test_a_repo_root_without_a_controller_state_is_reported_not_guessed(tmp_path, monkeypatch):
    monkeypatch.delenv("CTX_STATE_DIR", raising=False)
    repo = tmp_path / "repo-no-state"
    repo.mkdir()

    log_path, detail = agg._hook_log_path(_config(tmp_path, repo_state_dir=None), str(repo))

    assert log_path is None
    assert "no hook state directory" in detail


def test_a_setting_names_a_key_the_key_map_does_not_bind_to_controller_toml(monkeypatch):
    from agctl import controller_config as cc

    # An env key with no key-map entry at all, and one bound only as a derivation (toml is
    # None): both refuse with the same binding detail instead of guessing a leaf name.
    assert agg._setting("NOT_A_CONTROLLER_KEY", _config(pathlib.Path("/nonexistent")), "")[0] is None
    value, detail = agg._setting("NOT_A_CONTROLLER_KEY", _config(pathlib.Path("/nonexistent")), "")
    assert "NOT_A_CONTROLLER_KEY has no controller.toml binding in the key map" in detail
    value, detail = agg._setting("PI_CTL_MODEL", _config(pathlib.Path("/nonexistent")), "")
    assert value is None and "PI_CTL_MODEL has no controller.toml binding in the key map" in detail
    assert cc.load_key_map().by_env("PI_CTL_MODEL").toml is None


def test_a_setting_absent_from_the_snapshot_or_with_a_non_integer_value_is_reported(monkeypatch):
    from dataclasses import replace

    from agctl import controller_config as cc

    live = pathlib.Path("/nonexistent-live")
    config = _config(live.parent, live_config_dir=live)
    real = cc.snapshot(live=live)
    assert real.field("status.stall_seconds").present  # the wheel default supplies the leaf

    # A leaf the snapshot does not carry (KeyError) is reported by name, never guessed.
    def without_stall(**kwargs):
        kept = tuple(item for item in real.fields if item.key != "status.stall_seconds")
        return replace(real, fields=kept)

    monkeypatch.setattr(cc, "snapshot", without_stall)
    value, detail = agg._setting(agg.STALL_SETTING, config, "")
    assert value is None and detail == (
        f"{agg.STALL_SETTING} is not in the controller snapshot"
    )

    # A leaf present in the map but supplied by no layer: the detail names the TOML leaf and
    # the host source, so the operator knows which file to write.
    stall = real.field("status.stall_seconds")
    absent = replace(stall, value=None, present=False, layer=ag_config.LAYER_NONE, source="")
    monkeypatch.setattr(cc, "snapshot", lambda **kwargs: replace(real, fields=(absent,)))
    value, detail = agg._setting(agg.STALL_SETTING, config, "")
    assert value is None and f"{agg.STALL_SETTING} is not set (no layer supplies status.stall_seconds" in detail
    assert f"host source {real.host_source.path}" in detail

    # A non-integer leaf that still slipped into the snapshot (a bool is not integer seconds,
    # and neither is a string): the digest refuses to decide a stall from it.
    for wrong in (True, "90", 90.0):
        bad = replace(stall, value=wrong)
        monkeypatch.setattr(cc, "snapshot", lambda **kwargs: replace(real, fields=(bad,)))
        value, detail = agg._setting(agg.STALL_SETTING, config, "")
        assert value is None and f"={wrong!r} in {stall.source} is not integer seconds" in detail
