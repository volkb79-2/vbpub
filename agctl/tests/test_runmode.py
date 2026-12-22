"""AGC-8(b): a verb decides the run mode, review is sticky, and nothing downgrades silently."""

from __future__ import annotations

from pathlib import Path

import pytest

from agctl import runmode
from agctl.config import ConfigError


def record(tmp_path: Path, run_name: str, body: str) -> Path:
    path = tmp_path / f"{run_name}.mode"
    path.write_text(body, encoding="utf-8")
    return path


def test_a_review_verb_selects_review_and_refuses_an_implementer_request(tmp_path: Path):
    """The guarantee the backlog asks a test to assert: `review` cannot select implementer."""

    with pytest.raises(ConfigError, match="could be overridden"):
        runmode.decide(
            runs_dir=tmp_path, run_name="r1", verb="review", requested=runmode.IMPLEMENTER
        )
    decision = runmode.decide(runs_dir=tmp_path, run_name="r1", verb="review")
    assert decision.mode == runmode.REVIEW
    assert decision.verb == "review"


def test_a_run_verb_selects_implementer(tmp_path: Path):
    decision = runmode.decide(runs_dir=tmp_path, run_name="r1", verb="run")
    assert decision.mode == runmode.IMPLEMENTER


def test_a_review_verb_refuses_any_conflicting_request(tmp_path: Path):
    with pytest.raises(ConfigError, match="could be overridden"):
        runmode.decide(runs_dir=tmp_path, run_name="r1", verb="review", requested="implementer")


def test_a_recorded_review_forces_review_and_refuses_an_implementer_request(tmp_path: Path):
    """The measured defect inverted: a writable toolset must never replace recorded review."""

    record(tmp_path, "r1", "review\n")
    decision = runmode.decide(runs_dir=tmp_path, run_name="r1")
    assert decision.mode == runmode.REVIEW
    assert decision.recorded == runmode.REVIEW
    assert "sticky" in decision.reason
    with pytest.raises(ConfigError, match="must never replace a recorded review"):
        runmode.decide(runs_dir=tmp_path, run_name="r1", requested="implementer")


def test_a_recorded_implementer_is_used_when_nothing_narrows_it(tmp_path: Path):
    record(tmp_path, "r1", "implementer\n")
    decision = runmode.decide(runs_dir=tmp_path, run_name="r1")
    assert decision.mode == runmode.IMPLEMENTER
    assert "implementer" in decision.reason


def test_an_unreadable_or_bogus_record_fails_closed_to_review(tmp_path: Path):
    """A record that is not a mode must not be read as implementer: the cost is asymmetric."""

    record(tmp_path, "r1", "something-else\n")
    decision = runmode.decide(runs_dir=tmp_path, run_name="r1")
    assert decision.mode == runmode.REVIEW
    assert "fails closed" in decision.reason
    assert any("something-else" in source for source in decision.sources)


def test_an_absent_record_is_no_evidence_and_the_caller_request_wins(tmp_path: Path):
    record_absent = runmode.decide(runs_dir=tmp_path, run_name="fresh", requested="review")
    assert record_absent.mode == runmode.REVIEW
    assert record_absent.sources == ("caller request",)
    assert "asked for review" in record_absent.reason


def test_session_evidence_in_review_forces_review_over_the_caller(tmp_path: Path):
    """"Review in ANY source forces review" — the session record is such a source."""

    decision = runmode.decide(
        runs_dir=tmp_path,
        run_name="r1",
        session_evidence={"session-1": runmode.REVIEW, "session-2": runmode.IMPLEMENTER},
    )
    assert decision.mode == runmode.REVIEW
    assert "any source" in decision.reason
    with pytest.raises(ConfigError, match="refused rather than downgraded"):
        runmode.decide(
            runs_dir=tmp_path,
            run_name="r1",
            requested=runmode.IMPLEMENTER,
            session_evidence={"session-1": runmode.REVIEW},
        )


def test_session_evidence_without_review_does_not_force_review(tmp_path: Path):
    decision = runmode.decide(
        runs_dir=tmp_path, run_name="r1", session_evidence={"session-1": runmode.IMPLEMENTER}
    )
    assert decision.mode == runmode.IMPLEMENTER
    assert decision.sources == ("launcher default",)


def test_the_default_is_named_as_a_default_not_chosen_silently(tmp_path: Path):
    decision = runmode.decide(runs_dir=tmp_path, run_name="fresh")
    assert decision.mode == runmode.IMPLEMENTER
    assert "documented default" in decision.reason
    assert "rather than chosen silently" in decision.reason


def test_an_unknown_mode_and_an_unknown_verb_are_refused(tmp_path: Path):
    with pytest.raises(ConfigError, match="not one of"):
        runmode.decide(runs_dir=tmp_path, run_name="r1", requested="writable")
    with pytest.raises(ConfigError, match="selects no run mode"):
        runmode.decide(runs_dir=tmp_path, run_name="r1", verb="launch")


def test_payload_and_render_report_the_mode_before_the_run(tmp_path: Path):
    """The report must precede the run, so it carries the reason and every source."""

    decision = runmode.decide(runs_dir=tmp_path, run_name="r1", verb="review")
    document = runmode.payload(decision)
    assert document["schema"] == "agctl-run-mode/1"
    assert document["mode"] == runmode.REVIEW
    assert document["sources"] == ["verb review"]
    assert runmode.render(decision) == "mode=review (the `review` verb selects review mode)"


def test_a_record_that_reads_with_no_evidence_adds_no_source(tmp_path: Path):
    """`_recorded` returns evidence for every mode it can produce, and the guard is real.

    The branch exists so the source list never gains an empty element; it is asserted
    directly on `_recorded` rather than through a state a caller cannot reach.
    """

    assert runmode._recorded(tmp_path, "absent") == (None, None)
    record(tmp_path, "r1", "review\n")
    mode, evidence = runmode._recorded(tmp_path, "r1")
    assert mode == runmode.REVIEW and evidence is not None


def test_the_run_and_review_verbs_report_a_decision_and_write_nothing(tmp_path: Path, monkeypatch):
    """The CLI half: `run` -> implementer, `review` -> review, and no file is created."""

    import argparse

    from agctl import cli as agcli
    from agctl import config as ag_config

    class Output:
        def __init__(self):
            self.values = []

        def primary(self, value):
            self.values.append(value)

    class Runtime:
        def __init__(self):
            self.json_mode = False
            self.output = Output()

    config = ag_config.Config(
        home=tmp_path / "home", runs_dirs=(tmp_path / "runs",), state_dirs=(),
        repo_state_dir=None, peers_dir=tmp_path / "peers", gate_lock_dir=tmp_path / "locks",
        remote_gate_out=tmp_path / "gates", toml_path=tmp_path / "agctl.toml",
        toml_state="absent", toml_legacy_dirs=(),
    )
    args = argparse.Namespace(name="r1", runs_dir=None, mode=None, registry=None)
    monkeypatch.setattr(agcli.ag_config, "load", lambda *a: config)
    runtime = Runtime()
    assert agcli.run_view(args, runtime) == 0
    assert "mode=implementer" in runtime.output.values[-1]
    runtime.json_mode = True
    assert agcli.review_view(args, runtime) == 0
    assert runtime.output.values[-1]["schema"] == "agctl-run-mode/1"
    assert runtime.output.values[-1]["mode"] == "review"
    assert not (tmp_path / "runs" / "r1.mode").exists(), "the verb must not write the record"
