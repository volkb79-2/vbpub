"""Witnesses for `jsonl-metrics.py pressure` (AGC-16).

A fill number is only a number if it is measured against a denominator that
exists. These tests pin the four ways this tool could report one that does not:

1. A settings file that names no usable figure -- absent, malformed, or the
   STRING "auto", which asks the harness for the model's real window instead of
   stating one -- must yield ``window=None`` and no percentage. Ten of the eleven
   ``modelSettings`` entries in this estate's live settings file carry exactly
   ``"auto"``, so the "obvious" parse of ``autoCompactWindow`` reads them all as a
   default nobody chose.
2. A transcript's model decides WHICH entry is consulted. Falling through to the
   top-level figure because the model was never read is not an unknown answer,
   it is a different (and in this estate, larger) one -- 800000 against the
   300000 that is actually in force.
3. Calls whose entire usage block is absent must not be averaged in. Measured on
   this controller's own transcript on 2026-12-15, 527 of 4500 calls carry
   ``context == 0`` and every one is also zero in output: they are missing
   records, not empty requests, and they turn a fill rate into nonsense.
4. A fill that DROPS is a compaction, not a negative growth rate. The same
   transcript went 203,429 -> 49,342 at its own ``/compact``; measured across
   that step the slope is -5,408 tok/call, and a controller told it is shrinking
   never compacts.

The subject is a script, so it is loaded the way the neighbouring
``test_jsonl_metrics_pi_orient.py`` loads it.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def _load_tool(filename: str):
    path = TOOLS / filename
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def metrics():
    return _load_tool("jsonl-metrics.py")


# ---------------------------------------------------------------------------
# fixture builders -- small inline transcripts and settings files, never a copy
# of a real 86 MB session
# ---------------------------------------------------------------------------

def _call(tokens: int, *, output: int = 100, uid: str = "") -> dict:
    """One Claude assistant record with a usage block, split across the three
    input buckets the way a cached request really is.

    ``uid`` matters: the tool de-duplicates by ``message.id``, so two fixture rows
    built from the same numbers collapse into ONE call and a witness that meant to
    place two of them silently places one."""
    return {
        "type": "assistant",
        "timestamp": "2026-12-15T10:00:00.000Z",
        "message": {
            "id": f"msg-{tokens}-{output}-{uid}",
            "model": "deepseek-v4.1-flash-eco-1214",
            "usage": {
                "input_tokens": 0,
                "cache_read_input_tokens": tokens,
                "cache_creation_input_tokens": 0,
                "output_tokens": output,
            },
        },
    }


def test_a_record_with_no_usage_key_survives(metrics, tmp_path):
    """A different shape the tool also meets: an assistant record with no usage
    object at all. It contributes no fill and must not raise."""
    bare = {"type": "assistant", "timestamp": "2026-12-15T10:00:00.000Z",
            "message": {"id": "msg-bare", "model": "deepseek-v4.1-flash-eco-1214"}}
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(60000, uid="a"), bare])
    calls = metrics.load_calls(tri)
    assert [c.context for c in calls] == [60000]
    assert calls[0].context == 60000


def _write_jsonl(path: Path, records: list[dict]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


def _settings(home: Path, name: str, payload: dict) -> Path:
    path = home / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _run_cli(module, monkeypatch, capsys, *argv) -> str:
    monkeypatch.setattr(sys, "argv", ["jsonl-metrics.py", *argv])
    module.main()
    return capsys.readouterr().out


# ---------------------------------------------------------------------------
# the denominator: which figure, and where it came from
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value", ["auto", None, 0, -1, True, "300000", 3.5])
def test_a_value_that_is_not_a_figure_is_refused(metrics, value):
    """``autoCompactWindow`` accepts a figure OR the string "auto"; ten of eleven
    modelSettings entries in this estate's live file hold the latter. Anything
    that is not a positive int -- including a STRING of digits, a float, a bool
    and 0 -- must not become the denominator, or the percentage is measured
    against a number nobody chose."""
    assert metrics._window_value(value) is None


def test_a_real_figure_is_returned_with_its_source(metrics, tmp_path):
    """``source`` names the FILE and the KEY, not just the value: 300000 from the
    operator's global settings and 300000 from a launcher override are different
    claims, and a later disagreement is only diagnosable if the provenance was
    recorded when it was read."""
    home = tmp_path / "home"
    _settings(home, ".claude/settings.json",
              {"modelSettings": {"deepseek-v4.1-flash-eco-1214": {"autoCompactWindow": 300000}}})
    window, source = metrics.window_for_model("deepseek-v4.1-flash-eco-1214", home=home)
    assert window == 300000
    assert source.endswith(":modelSettings.deepseek-v4.1-flash-eco-1214.autoCompactWindow")
    assert str(home) in source


def test_the_model_entry_wins_over_the_top_level(metrics, tmp_path):
    """The live estate carries 800000 top-level and 300000 for THIS model in the
    same file. Reading the top-level one reports 9 % where the truth is 26 % --
    the wrong denominator, not an unknown one."""
    home = tmp_path / "home"
    _settings(home, ".claude/settings.json",
              {"autoCompactWindow": 800000,
               "modelSettings": {"deepseek-v4.1-flash-eco-1214": {"autoCompactWindow": 300000}}})
    assert metrics.window_for_model("deepseek-v4.1-flash-eco-1214", home=home) == (
        300000, f"{home}/.claude/settings.json:"
                "modelSettings.deepseek-v4.1-flash-eco-1214.autoCompactWindow")


def test_written_model_name_beats_its_stripped_aliases(metrics, tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "modelSettings": {
            "model-20261101[1m]": {"autoCompactWindow": 111000},
            "model-20261101": {"autoCompactWindow": 222000},
            "model": {"autoCompactWindow": 333000},
        },
    }), encoding="utf-8")
    assert metrics.window_for_model("model-20261101[1m]", settings_paths=[settings])[0] == 111000


def test_two_settings_files_that_disagree_report_unknown_not_the_first(metrics, tmp_path):
    """Two files, two ceilings: NEITHER can be shown to be the one in force.

    This REPLACES an earlier witness that asserted the FIRST file's figure wins,
    which pinned exactly the defect the AGC-16 series review rejected: the live
    process on this estate ran `claude --settings ~/.config/claude-od/settings.json`
    (top-level 300000) while `~/.claude/settings.json` (800000) is searched first,
    so first-file-wins reported 80,000 fill as 10% of 800,000 when its real ceiling
    was 300,000 -- 26.7%. The transcript does not record which file the session ran
    under, so the only honest answer is UNKNOWN plus the two sources, which lets a
    caller pass --settings and get a real one.
    """
    first = tmp_path / "claude.json"
    second = tmp_path / "claude-od.json"
    first.write_text(json.dumps({"autoCompactWindow": 800000}), encoding="utf-8")
    second.write_text(json.dumps({
        "modelSettings": {"deepseek-v4.1-flash-eco-1214": {"autoCompactWindow": 300000}},
    }), encoding="utf-8")
    window, source = metrics.window_for_model("deepseek-v4.1-flash-eco-1214",
                                              settings_paths=[first, second])
    assert window is None
    assert "settings disagree" in source
    assert str(first) in source and str(second) in source


def test_two_settings_files_that_agree_do_report_the_figure(metrics, tmp_path):
    """Agreement is a result: the disagreement rule must not swallow the ordinary
    case where a second file confirms the first. Without this witness the rule
    could be "more than one file -> unknown" and every test above would pass."""
    first = tmp_path / "a.json"
    second = tmp_path / "b.json"
    first.write_text(json.dumps({"autoCompactWindow": 300000}), encoding="utf-8")
    second.write_text(json.dumps({"autoCompactWindow": 300000}), encoding="utf-8")
    assert metrics.window_for_model("x", settings_paths=[first, second]) == (
        300000, f"{first}:autoCompactWindow")


def test_a_model_suffix_is_stripped_before_the_lookup(metrics, tmp_path):
    """A transcript can name ``sonnet[1m]`` or a dated id; the settings file
    names neither. The bare name is what the operator wrote, so it is what the
    lookup tries."""
    home = tmp_path / "home"
    _settings(home, ".claude/settings.json",
              {"modelSettings": {"claude-opus-5-5": {"autoCompactWindow": 200000}}})
    assert metrics.window_for_model("claude-opus-5-5-20261101", home=home)[0] == 200000
    assert metrics.window_for_model("claude-opus-5-5[1m]", home=home)[0] == 200000


def test_an_auto_on_a_variant_stops_the_search_for_that_model(metrics, tmp_path):
    """The lookup tries several SPELLINGS of one model (``x[1m]``, ``x-20261101``,
    ``x``) and the FIRST entry that names it decides -- including when that entry
    says "auto".

    Line 1268 returns immediately on an "auto" so a later SPELLING is not consulted;
    the uncovered edge was the loop continuing to the next name, which only happens
    when an earlier spelling is "auto" and a later one carries a figure. Without
    this, a settings file that spells the model two ways could report the second
    spelling's number for a model whose own setting said "let the harness decide".
    """
    home = tmp_path / "home"
    # The FIRST spelling names the model with a figure-less entry, so the loop must
    # ADVANCE to the second spelling -- which says "auto" -- rather than stop at the
    # first match. (An earlier version of this witness put "auto" on the first
    # spelling, so the loop exited immediately and the edge stayed uncovered.)
    # "auto" goes on the FIRST candidate and a FIGURE on the later one, so the two
    # behaviours give different answers: with the early return, the result is
    # UNKNOWN; without it, the loop reaches the base spelling and returns 400000.
    # The earlier version of this witness put "auto" on the LAST candidate, where
    # removing the early return still ended in UNKNOWN -- it passed with the fix
    # reverted (verified by deleting the branch; series review finding 3).
    _settings(home, ".claude/settings.json",
              {"modelSettings": {"claude-opus-5-5-20261101": {"autoCompactWindow": "auto"},
                                 "claude-opus-5-5": {"autoCompactWindow": 400000}}})
    assert metrics.window_for_model("claude-opus-5-5-20261101", home=home) == (None, "unknown")


def test_an_all_auto_settings_file_reports_unknown_not_a_default(metrics, tmp_path):
    """A matching model entry of "auto" wins over the top-level figure and the
    lower-priority settings file. The harness will determine this model's real
    window, so the tool must not substitute either number."""
    home = tmp_path / "home"
    _settings(home, ".claude/settings.json",
              {"autoCompactWindow": 800000,
               "modelSettings": {"deepseek-v4.1-flash-eco-1214": {"autoCompactWindow": "auto"}}})
    _settings(home, ".config/claude-od/settings.json", {"autoCompactWindow": 300000})
    assert metrics.window_for_model("deepseek-v4.1-flash-eco-1214", home=home) == (None, "unknown")


def test_non_object_settings_and_non_object_model_entry_are_skipped(metrics, tmp_path):
    home = tmp_path / "home"
    non_object = _settings(home, "list.json", ["not", "an", "object"])
    malformed_entry = _settings(home, "fallback.json", {
        "autoCompactWindow": 240000,
        "modelSettings": {"deepseek-v4.1-flash-eco-1214": "not-an-object"},
    })
    assert metrics.window_for_model("deepseek-v4.1-flash-eco-1214",
                                    settings_paths=[non_object, malformed_entry]) == (
        240000, f"{malformed_entry}:autoCompactWindow")
    # A MISSING MODEL is not grounds for a top-level figure (series review finding
    # 2): a per-model setting anywhere would then be silently overridden by a
    # global default the session may never have had. The earlier expectation here
    # asserted 240000, which is the rule that was rejected.
    assert metrics.window_for_model(None, settings_paths=[malformed_entry]) == (
        None, "unknown (no model found in the transcript)")


def test_a_top_level_auto_is_unknown_and_blocks_a_lower_priority_value(metrics, tmp_path):
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    first.write_text(json.dumps({"autoCompactWindow": "auto"}), encoding="utf-8")
    second.write_text(json.dumps({"autoCompactWindow": 300000}), encoding="utf-8")
    # A MODEL is named, so the disagreement rule cannot be what answers here: this
    # pins that a top-level "auto" in one file stops the search on its own.
    assert metrics.window_for_model("x", settings_paths=[first, second]) == (None, "unknown")


def test_an_absent_or_malformed_file_is_searched_past_not_raised(metrics, tmp_path):
    """A settings file that is missing, or that is not JSON, leaves the search to
    continue -- it must never abort the reading of a transcript."""
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude/settings.json").write_text("{not json", encoding="utf-8")
    _settings(home, ".config/claude-od/settings.json", {"autoCompactWindow": 328000})
    assert metrics.window_for_model("deepseek-v4.1-flash-eco-1214", home=home) == (
        328000, f"{home}/.config/claude-od/settings.json:autoCompactWindow")
    utf8_bad = home / "utf8-bad.json"
    utf8_bad.write_bytes(b"\xff")
    assert metrics.window_for_model("deepseek-v4.1-flash-eco-1214",
                                    settings_paths=[utf8_bad,
                                                    home / ".config/claude-od/settings.json"]) == (
        328000, f"{home}/.config/claude-od/settings.json:autoCompactWindow")


def test_no_settings_file_at_all_is_unknown(metrics, tmp_path):
    home = tmp_path / "empty"
    home.mkdir()
    assert metrics.window_for_model("deepseek-v4.1-flash-eco-1214", home=home) == (None, "unknown")


# ---------------------------------------------------------------------------
# the numerator and the percentage
# ---------------------------------------------------------------------------

def test_a_fill_without_a_window_has_no_percentage(metrics, tmp_path, monkeypatch, capsys):
    """The whole point of the verb: a fill is reported, the window is UNKNOWN, and
    neither a percentage nor numeric headroom appears. 0 % or a defaulted denominator
    would read as "room to spare" in exactly the case where a session may be
    about to compact."""
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(100000), _call(180000)])
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "autoCompactWindow": 800000,
        "modelSettings": {"deepseek-v4.1-flash-eco-1214": {"autoCompactWindow": "auto"}},
    }), encoding="utf-8")
    out = _run_cli(metrics, monkeypatch, capsys,
                   "pressure", "--settings", str(settings), str(tri))
    assert "fill=180,000 tok" in out
    assert "window=UNKNOWN" in out
    assert "headroom=UNKNOWN" in out
    assert "fill%=UNKNOWN" in out
    assert "%, headroom" not in out               # no percentage was rendered
    assert "calls-to-ceiling" not in out          # and no rate-derived horizon
    assert "room to spare" not in out
    assert "800000" not in out
    assert "next boundary: none detected ahead" in out


def test_a_window_supplied_by_the_caller_is_used_and_names_its_source(
        metrics, tmp_path, monkeypatch, capsys):
    """A caller that HAS established a ceiling can state it. The percentage is
    then rendered against that figure, and the source is the caller's string --
    so a reported percentage always names where its denominator came from."""
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(60000), _call(90000)])
    out = _run_cli(metrics, monkeypatch, capsys,
                   "pressure", "--window", "300000",
                   "--window-source", "operator: route budget", str(tri))
    assert "of 300,000 (30.0%, headroom 210,000)" in out
    assert "operator: route budget" in out


def test_a_fill_past_the_window_does_not_report_negative_calls_to_ceiling(
        metrics, tmp_path, monkeypatch, capsys):
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(60000), _call(90000)])
    out = _run_cli(metrics, monkeypatch, capsys, "pressure", "--window", "50000",
                   "--window-source", "operator: route budget", str(tri))
    assert "headroom -40,000" in out
    assert "calls-to-ceiling" not in out


def test_cli_requires_a_positive_window_and_its_provenance(
        metrics, tmp_path, monkeypatch, capsys):
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(60000)])
    for options in (
        ["--window", "300000"],
        ["--window", "300000", "--window-source", "   "],
        ["--window", "0", "--window-source", "test"],
        ["--window", "-1", "--window-source", "test"],
        ["--window", "300000", "--window-source", "test", "--window-source", ""],
        ["--window", "not-a-number", "--window-source", "test"],
    ):
        monkeypatch.setattr(sys, "argv", ["jsonl-metrics.py", "pressure", *options, str(tri)])
        with pytest.raises(SystemExit) as exit_info:
            metrics.main()
        assert exit_info.value.code == 2
        capsys.readouterr()


def test_direct_row_requires_a_positive_window_and_provenance(metrics, tmp_path):
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(60000)])
    with pytest.raises(ValueError, match="positive integer"):
        metrics.pressure_row(tri, window=0, source="operator")
    with pytest.raises(ValueError, match="window-source"):
        metrics.pressure_row(tri, window=300000)


def test_a_source_without_a_caller_window_is_rejected(metrics, tmp_path, monkeypatch, capsys):
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(60000)])
    monkeypatch.setattr(sys, "argv", ["jsonl-metrics.py", "pressure", "--window-source",
                                       "operator", str(tri)])
    with pytest.raises(SystemExit) as exit_info:
        metrics.main()
    assert exit_info.value.code == 2
    assert "requires --window" in capsys.readouterr().err


def test_the_percentage_is_the_numerator_over_the_model_window(
        metrics, tmp_path, monkeypatch, capsys):
    """End-to-end through the real lookup: the transcript's own model selects the
    entry, and the printed percentage follows from it."""
    home = tmp_path / "home"
    _settings(home, ".claude/settings.json",
              {"autoCompactWindow": 800000,
               "modelSettings": {"deepseek-v4.1-flash-eco-1214": {"autoCompactWindow": 300000}}})
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(20000), _call(75000)])
    out = _run_cli(metrics, monkeypatch, capsys,
                   "pressure", "--settings", str(home / ".claude/settings.json"), str(tri))
    assert "of 300,000 (25.0%" in out
    assert "800000" not in out


def test_json_carries_the_same_facts(metrics, tmp_path, monkeypatch, capsys):
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(40000)])
    auto = tmp_path / "auto.json"
    auto.write_text(json.dumps({
        "autoCompactWindow": 800000,
        "modelSettings": {"deepseek-v4.1-flash-eco-1214": {"autoCompactWindow": "auto"}},
    }), encoding="utf-8")
    out = _run_cli(metrics, monkeypatch, capsys,
                   "pressure", "--json", "--settings", str(auto), str(tri))
    row = json.loads(out)["s.jsonl"]
    assert row["fill"] == 40000
    assert row["window"] is None
    assert row["percent"] is None
    assert row["headroom"] is None
    assert row["window_source"] == "unknown"
    assert row["boundary_error"] == ""
    assert row["next_boundary"] is None
    assert "800000" not in out


# ---------------------------------------------------------------------------
# the growth rate: missing usage and compactions
# ---------------------------------------------------------------------------

def test_zero_input_calls_are_skipped_not_averaged_in(metrics, tmp_path):
    """MEASURED 2026-12-15 on this controller's own transcript: 527 of the 4500
    de-duplicated calls carry zero on ALL FOUR buckets -- input, cache read, cache
    creation and output. They are records with no request behind them, not empty
    requests, and averaging them makes the fill series dive to zero.

    The fixture mirrors that measured shape rather than a "usage key missing"
    record, which is a different thing this tool also has to survive."""
    trip = _write_jsonl(tmp_path / "s.jsonl",
                        [_call(50000, uid="a"), _call(0, output=0, uid="b"),
                         _call(70000, uid="c"), _call(0, output=0, uid="d"),
                         _call(90000, uid="e")])
    rate = metrics.growth_rate(metrics.load_calls(trip))
    # Per CALL INDEX, not per kept call: a skipped zero-usage row is still one of
    # the indices the run spans, so the slope divides over them. 50k -> 90k across
    # indices 0..4 is 10,000 tok/call; dividing over only the three KEPT calls
    # would overstate the same growth as 20,000.
    assert rate["tokens_per_call"] == 10000.0
    assert rate["from_idx"] == 0
    assert rate["to_idx"] == 4
    assert rate["basis"]["skipped"] == 2
    assert rate["basis"]["kept"] == 3


def test_output_only_usage_is_not_mistaken_for_an_absent_request(metrics, tmp_path):
    trip = _write_jsonl(tmp_path / "s.jsonl", [_call(0, output=25, uid="output-only")])
    rate = metrics.growth_rate(metrics.load_calls(trip))
    assert rate["basis"]["kept"] == 1
    assert rate["basis"]["skipped"] == 0
    assert metrics.pressure_row(trip, settings_paths=[])["fill"] == 0


def test_a_drop_is_a_compaction_and_the_rate_is_measured_after_it(metrics, tmp_path):
    """The measured shape: 201,703 -> 49,342 is the session's own /compact. The
    slope must be taken over the filling segment that follows, and the row must
    say it did so."""
    trip = _write_jsonl(tmp_path / "s.jsonl",
                        [_call(180000), _call(200000),      # filling
                         _call(50000), _call(60000), _call(70000)])  # after compaction
    rate = metrics.growth_rate(metrics.load_calls(trip))
    assert rate["tokens_per_call"] == 10000.0        # 50k -> 70k over 2 calls
    assert rate["from_idx"] == 2
    assert rate["basis"]["since_reset"] is True


def test_a_drop_of_exactly_half_is_not_a_reset(metrics, tmp_path):
    trip = _write_jsonl(tmp_path / "s.jsonl", [_call(100000), _call(50000)])
    rate = metrics.growth_rate(metrics.load_calls(trip))
    assert rate["tokens_per_call"] == -50000.0
    assert rate["basis"]["since_reset"] is False


def test_a_filling_run_with_no_compaction_reports_no_reset(metrics, tmp_path):
    trip = _write_jsonl(tmp_path / "s.jsonl", [_call(50000), _call(60000), _call(70000)])
    rate = metrics.growth_rate(metrics.load_calls(trip))
    assert rate["tokens_per_call"] == 10000.0
    assert rate["basis"]["since_reset"] is False


def test_a_single_usable_call_prints_an_accurate_unknown_rate(
        metrics, tmp_path, monkeypatch, capsys):
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(90000)])
    settings = tmp_path / "none.json"
    settings.write_text("{}", encoding="utf-8")
    out = _run_cli(metrics, monkeypatch, capsys, "pressure", "--settings",
                   str(settings), str(tri))
    assert "growth: UNKNOWN (too few usable calls to measure a slope" in out
    assert "since the last compaction" not in out


def test_a_barely_reset_segment_says_unknown_rather_than_a_ramp(metrics, tmp_path):
    """One call after a compaction is not a rate. Reporting the post-compaction
    ramp (a re-primed brief's first call) as the session's growth understates it
    exactly when a caller is deciding whether to compact."""
    trip = _write_jsonl(tmp_path / "s.jsonl", [_call(200000), _call(40000)])
    rate = metrics.growth_rate(metrics.load_calls(trip))
    assert rate["tokens_per_call"] is None
    assert rate["basis"]["since_reset"] is True


# ---------------------------------------------------------------------------
# boundaries: a scanner that could not run never reports "none"
# ---------------------------------------------------------------------------

def test_a_scanner_error_is_reported_as_unknown_not_as_no_boundary(
        metrics, tmp_path, monkeypatch, capsys):
    """The two facts a caller cannot tell apart: "no boundary ahead" and "the
    scanner broke". One means compact freely; the other means ask again."""
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(90000)])
    settings = tmp_path / "none.json"
    settings.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(metrics, "detect_boundaries",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    out = _run_cli(metrics, monkeypatch, capsys, "pressure", "--settings",
                   str(settings), str(tri))
    assert "UNKNOWN" in out
    assert "boom" in out
    assert "none detected ahead" not in out
    row = metrics.pressure_row(tri, settings_paths=[])
    assert row["next_boundary"] == "UNKNOWN"
    assert row["boundary_error"] == "boom"


# ---------------------------------------------------------------------------
# the model the transcript names, and the verb's own help
# ---------------------------------------------------------------------------

def test_empty_scanner_error_still_has_an_unknown_status(
        metrics, tmp_path, monkeypatch):
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(90000)])
    monkeypatch.setattr(metrics, "detect_boundaries",
                        lambda *a, **k: (_ for _ in ()).throw(ValueError()))
    row = metrics.pressure_row(tri, settings_paths=[])
    assert row["next_boundary"] == "UNKNOWN"
    assert row["boundary_error"] == "ValueError"


def test_empty_transcript_has_unknown_fill_and_stable_json_fields(
        metrics, tmp_path, monkeypatch, capsys):
    trip = _write_jsonl(tmp_path / "empty.jsonl", [])
    monkeypatch.setattr(metrics, "detect_boundaries", lambda *a, **k: [])
    settings = tmp_path / "none.json"
    settings.write_text("{}", encoding="utf-8")
    out = _run_cli(metrics, monkeypatch, capsys, "pressure", "--json", "--settings",
                   str(settings), str(trip))
    row = json.loads(out)["empty.jsonl"]
    assert row["calls"] == 0
    assert row["kept_calls"] == 0
    assert row["fill"] is None
    assert row["growth"]["basis"]["skipped"] == 0
    assert row["window"] is None
    out = _run_cli(metrics, monkeypatch, capsys, "pressure", "--settings",
                   str(settings), str(trip))
    assert "(no assistant/usage lines found)" in out
    row = metrics.pressure_row(trip, window=300000, source="operator:test",
                                settings_paths=[])
    assert row["window"] == 300000
    assert row["fill"] is None
    assert row["percent"] is None


def test_recent_growth_uses_only_the_last_twenty_kept_calls(metrics, tmp_path):
    records = [_call(1_000_000, uid="old")]
    records.extend(_call(50_000 + i * 1_000, uid=f"new-{i}") for i in range(25))
    trip = _write_jsonl(tmp_path / "s.jsonl", records)
    rate = metrics.growth_rate(metrics.load_calls(trip))
    assert rate["from_idx"] == 6
    assert rate["to_idx"] == 25
    assert rate["tokens_per_call"] == 1000.0


def test_next_boundary_is_first_at_or_after_newest_usable_call(
        metrics, tmp_path, monkeypatch, capsys):
    trip = _write_jsonl(tmp_path / "s.jsonl", [_call(30000, uid="live"),
                                                _call(0, output=0, uid="absent-1"),
                                                _call(0, output=0, uid="absent-2")])
    monkeypatch.setattr(metrics, "detect_boundaries", lambda *a, **k: [
        metrics.Boundary(1, "commit", "first ahead"),
        metrics.Boundary(2, "gate_green", "second ahead"),
    ])
    row = metrics.pressure_row(trip, settings_paths=[])
    assert row["next_boundary"] == {
        "call_idx": 1, "kind": "commit", "detail": "first ahead", "calls_ahead": 1,
    }
    settings = tmp_path / "none.json"
    settings.write_text("{}", encoding="utf-8")
    out = _run_cli(metrics, monkeypatch, capsys, "pressure", "--settings",
                   str(settings), str(trip))
    assert "next boundary: call 1 (1 ahead) commit" in out


def test_boundary_list_mode_returns_the_first_ten_ahead(
        metrics, tmp_path, monkeypatch, capsys):
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(30000, uid="live"),
                                                _call(0, output=0, uid="absent")])
    monkeypatch.setattr(metrics, "detect_boundaries", lambda *a, **k: [
        metrics.Boundary(1, "commit", "first"),
    ])
    row = metrics.pressure_row(tri, all_boundaries=True, settings_paths=[])
    assert row["next_boundary"] == [
        {"call_idx": 1, "kind": "commit", "detail": "first"},
    ]
    settings = tmp_path / "none.json"
    settings.write_text("{}", encoding="utf-8")
    out = _run_cli(metrics, monkeypatch, capsys, "pressure", "--boundaries",
                   "--settings", str(settings), str(tri))
    assert "boundaries ahead: 1" in out
    assert "call      1  commit" in out


def test_boundaries_older_than_current_fill_are_not_reported(metrics, tmp_path, monkeypatch):
    trip = _write_jsonl(tmp_path / "s.jsonl", [_call(30000, uid="first"),
                                                _call(40000, uid="last")])
    monkeypatch.setattr(metrics, "detect_boundaries", lambda *a, **k: [
        metrics.Boundary(0, "commit", "behind current fill"),
    ])
    row = metrics.pressure_row(trip, settings_paths=[])
    assert row["next_boundary"] is None


def test_the_transcript_model_is_read_from_its_records(metrics, tmp_path):
    """``iter_jsonl_records`` yields ``(index, record)`` PAIRS. Unpacking it as
    records alone finds no model, and the lookup then silently falls through to
    the TOP-LEVEL window -- a different denominator rather than an unknown one."""
    tri = _write_jsonl(tmp_path / "s.jsonl", [_call(10000), _call(20000)])
    assert metrics._transcript_model(tri) == "deepseek-v4.1-flash-eco-1214"
    no_usage_record = {
        "type": "assistant", "timestamp": "2026-12-15T10:00:00.000Z",
        "message": {"id": "no-usage", "model": "not-a-usage-model"},
    }
    no_model_record = _call(5000, uid="missing-model")
    del no_model_record["message"]["model"]
    no_model = _write_jsonl(tmp_path / "no-model.jsonl", [
        {"type": "user"}, no_usage_record, no_model_record,
    ])
    assert metrics._transcript_model(no_model) is None


def test_help_names_the_denominator_rule(metrics, monkeypatch, capsys):
    """A caller reading ``pressure --help`` must learn that the window comes from
    the harness's settings and that an unusable one is reported UNKNOWN."""
    monkeypatch.setattr(sys, "argv", ["jsonl-metrics.py", "pressure", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        metrics.main()
    assert exit_info.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "UNKNOWN" in out
    assert "autoCompactWindow" in out
    assert "window-source" in out


def test_an_unreadable_transcript_does_not_lose_the_other_files(metrics, monkeypatch,
                                                                capsys, tmp_path):
    """`pressure` takes several files. One unreadable path must answer for ITSELF.

    This is the series review's non-blocking finding made a witness: before the
    fix `load_calls` raised straight through `cmd_pressure`, so the first bad path
    ended the run with a traceback and the files after it were never reported.
    (The exit code was NOT the defect: an uncaught exception exits 1, and I had
    wrongly measured 0 by reading `$?` after a pipe -- L4. The paired fix-review
    caught that, so the claim here is corrected rather than repeated.)

    The witness names BOTH halves: the good file still prints, and the status is
    NON-ZERO so a scripted caller learns that something was not answered for.
    """
    good = _write_jsonl(tmp_path / "good.jsonl", [_call(20_000, uid="a")])
    missing = tmp_path / "missing.jsonl"       # never created
    # THE MISSING FILE GOES FIRST. With the good file first, "the good file still
    # prints" would also pass for a loop that stops after reporting a failure it
    # has already reached -- it never had to recover from anything. Order is the
    # whole evidence here (paired fix-review, non-blocking finding 4).
    with pytest.raises(SystemExit) as raised:
        _run_cli(metrics, monkeypatch, capsys, "pressure", str(missing), str(good))
    assert raised.value.code == 2
    text = capsys.readouterr()
    assert "=== good.jsonl ===" in text.out          # the readable file still answered
    assert "UNREADABLE" in text.out                  # the bad one said so, by name
    assert "missing.jsonl" in text.out
    assert "1 of 2 transcript(s) unreadable" in text.err


def test_a_figure_less_entry_lets_the_next_spelling_answer(metrics, tmp_path):
    """An entry that names the model but carries NO usable figure must not stop the
    loop: the next spelling can still answer for the same model.

    Covers the branch a rewritten loop left uncovered (line 1304's FALSE edge --
    `raw` is neither a figure nor "auto", so neither `break` runs): with only the
    "auto" and figure cases witnessed, the code could `return None` for ANY
    figure-less entry and every other test would still pass.
    """
    home = tmp_path / "home"
    _settings(home, ".claude/settings.json",
              {"modelSettings": {"claude-opus-5-5-20261101": {"autoCompactWindow": "300000"},
                                 "claude-opus-5-5": {"autoCompactWindow": 320000}}})
    # A string of digits is not a figure (see test_a_value_that_is_not_a_figure_is_refused),
    # so the dated spelling answers nothing and the bare spelling answers 320000.
    assert metrics.window_for_model("claude-opus-5-5-20261101", home=home) == (
        320000, f"{home}/.claude/settings.json:modelSettings.claude-opus-5-5.autoCompactWindow")
