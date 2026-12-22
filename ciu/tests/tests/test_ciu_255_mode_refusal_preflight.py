"""CIU-255 — the one-time-mode refusal joins the UP-FRONT deploy preflight.

`engine.main_execution` resolves the mode and evaluates
`mode_record.repeat_refusal` before THAT stack's first Docker mutation (S7.12).
That is the right placement for `ciu up --dir`, but profile mode calls
`main_execution` once per selected stack, so the same refusal used to land
AFTER stack 1 had already started: the operator saw a partial run plus a config
refusal. `deploy.action_deploy` now asks the question for EVERY selected stack
before the first one starts (`mode_repeat_refusal_preflight`), and the engine's
own check stays as the second line of defence.

The oracles drive the REAL `action_deploy` loop and stub only the boundary at
which containers would be created (`_run_stack`), so "nothing started" is
asserted at the same seam the defect was measured at.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import deploy, mode_record  # noqa: E402
from ciu.deploy_pkg.profiles import Profile  # noqa: E402

MODES = {
    "init": {"compose_templates": [], "repeat": "refuse"},
    "configure": {"compose_templates": []},
    "reset-mode": {"compose_templates": [], "repeat": "allow"},
}


def _config() -> dict:
    return {"deploy": {"project_name": "proj", "environment_tag": "env", "modes": MODES}}


def _entry(rel: str, *, phase: str = "phase_1", shipped: bool = False) -> dict:
    service: dict = {"path": rel, "name": Path(rel).name, "enabled": True}
    if shipped:
        service["shipped"] = True
    return {
        "path": rel,
        "name": Path(rel).name,
        "phase_key": phase,
        "phase_num": 1,
        "service": service,
    }


def _record(stack: Path, *, mode: str = "init", repeat: str = "refuse") -> Path:
    return mode_record.record_success(stack, mode=mode, repeat=repeat)


def _corrupt(stack: Path) -> Path:
    path = mode_record.record_path(stack)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json\n", encoding="utf-8")
    return path


def _starts(monkeypatch, refusal_at: str | None = None) -> list[str]:
    """Stub the per-stack boundary; record which stacks reached it.

    *refusal_at* mimics the engine's own second-line refusal for one stack, so a
    run that skipped the preflight would show stack 1 started before the
    refusal — the entry's exact symptom, in the same test.
    """
    started: list[str] = []

    def run_stack(stack_dir: Path, **_kwargs) -> bool:
        if refusal_at is not None and stack_dir.name == refusal_at:
            # The engine refuses BEFORE its own first mutation, so this stack
            # is not "started" — only the stacks before it are.
            raise ValueError(
                f"[CIU-249] mode 'init' already COMPLETED on this stack"
            )
        started.append(stack_dir.name)
        return True

    monkeypatch.setattr(deploy, "_run_stack", run_stack)
    monkeypatch.setattr(deploy, "profile_env", lambda _p: {})
    return started


def _deploy(repo_root: Path, selection: list[dict], *, mode="init"):
    return deploy.action_deploy(
        repo_root,
        Profile(name=None, phase_keys=None, config=_config()),
        selection,
        mode_name=mode,
        dry_run=False,
        ignore_errors=False,
        health_after_phase=False,
        update_cert_permission=False,
        rendered=None,
        no_preflight=True,
    )


def _two_stacks(repo_root: Path) -> tuple[dict, dict, Path, Path]:
    first = repo_root / "applications" / "app-one"
    second = repo_root / "applications" / "app-two"
    for stack in (first, second):
        stack.mkdir(parents=True)
    return _entry("applications/app-one"), _entry("applications/app-two"), first, second


# ---------------------------------------------------------------------------
# THE ORACLE: a completed one-time mode on the SECOND stack starts NOTHING
# ---------------------------------------------------------------------------


def test_a_refusal_on_the_second_stack_starts_neither_stack(monkeypatch, tmp_path):
    """Two stacks, the SECOND carrying a completed `repeat = "refuse"` record."""
    one, two, first, second = _two_stacks(tmp_path)
    _record(second)
    started = _starts(monkeypatch)
    with pytest.raises(ValueError) as excinfo:
        _deploy(tmp_path, [one, two])
    message = str(excinfo.value)
    assert "[CIU-255]" in message
    assert "before the first stack starts" in message
    assert "applications/app-two" in message
    assert "mode 'init' already COMPLETED" in message
    assert "applications/app-one" not in message  # the offending stack only
    assert started == []                          # NOTHING started


def test_the_refusal_names_every_offending_stack_in_one_pass(monkeypatch, tmp_path):
    """A second retry must not be needed to discover the next offending stack."""
    one, two, first, second = _two_stacks(tmp_path)
    _record(first)
    _record(second)
    started = _starts(monkeypatch)
    with pytest.raises(ValueError) as excinfo:
        _deploy(tmp_path, [one, two])
    message = str(excinfo.value)
    assert "applications/app-one" in message
    assert "applications/app-two" in message
    assert started == []


def test_an_unreadable_record_refuses_before_anything_starts(monkeypatch, tmp_path):
    """Indeterminate is a refusal (S10.3 exit 2), and it arrives up front."""
    one, two, first, second = _two_stacks(tmp_path)
    _corrupt(second)
    started = _starts(monkeypatch)
    with pytest.raises(ValueError) as excinfo:
        _deploy(tmp_path, [one, two])
    assert "[CIU-249] cannot read this stack's mode record" in str(excinfo.value)
    assert started == []


# ---------------------------------------------------------------------------
# THE CONTROLLED-WRONG: without the preflight, stack 1 starts before the refusal
# ---------------------------------------------------------------------------


def test_without_the_up_front_preflight_stack_one_starts_before_the_refusal(
    monkeypatch, tmp_path,
):
    """The entry's exact symptom, pinned as a permanent witness.

    The preflight is disabled — exactly what the pre-fix code did, because the
    only remaining check is the engine's own per-stack one, which runs inside
    `_run_stack`. Stack 1 therefore starts, and the refusal arrives on stack 2.
    """
    one, two, first, second = _two_stacks(tmp_path)
    _record(second)
    started = _starts(monkeypatch, refusal_at="app-two")
    monkeypatch.setattr(
        deploy, "mode_repeat_refusal_preflight", lambda *_a, **_k: None,
    )
    with pytest.raises(ValueError) as excinfo:
        _deploy(tmp_path, [one, two])
    assert "[CIU-249] mode 'init' already COMPLETED" in str(excinfo.value)
    assert started == ["app-one"]  # the partial run the entry reports


# ---------------------------------------------------------------------------
# THE NEGATIVES: the preflight must not become a superset refusal
# ---------------------------------------------------------------------------


def test_no_completion_fact_deploys_every_stack(monkeypatch, tmp_path):
    """The absence of the fact is the ordinary state: both stacks deploy."""
    one, two, first, second = _two_stacks(tmp_path)
    started = _starts(monkeypatch)
    assert _deploy(tmp_path, [one, two]) == 0
    assert started == ["app-one", "app-two"]


def test_a_completed_repeat_allow_mode_deploys_every_stack(monkeypatch, tmp_path):
    """``repeat = "allow"`` is never refused, however often it completed."""
    one, two, first, second = _two_stacks(tmp_path)
    _record(second, mode="reset-mode", repeat="allow")
    started = _starts(monkeypatch)
    assert _deploy(tmp_path, [one, two], mode="reset-mode") == 0
    assert started == ["app-one", "app-two"]


def test_a_completed_record_for_a_different_mode_deploys_every_stack(
    monkeypatch, tmp_path,
):
    """Only the SELECTED mode is asked about."""
    one, two, first, second = _two_stacks(tmp_path)
    _record(second)  # `init` completed
    started = _starts(monkeypatch)
    assert _deploy(tmp_path, [one, two], mode="configure") == 0
    assert started == ["app-one", "app-two"]


def test_a_shipped_stack_renders_no_mode_so_it_is_never_refused(
    monkeypatch, tmp_path,
):
    """A shipped stack has no CIU template to select; the engine says so per
    stack too, so refusing it here would be a superset refusal."""
    one, two, first, second = _two_stacks(tmp_path)
    _record(second)
    two["service"]["shipped"] = True
    started = _starts(monkeypatch)
    assert _deploy(tmp_path, [one, two]) == 0
    assert started == ["app-one", "app-two"]


def test_no_mode_declared_skips_the_preflight_entirely(monkeypatch, tmp_path):
    """A root that declares no ``[deploy.modes]`` keeps its exact old behaviour."""
    one, two, first, second = _two_stacks(tmp_path)
    _record(second)  # a stale record cannot refuse a run that selects no mode
    started = _starts(monkeypatch)
    assert _deploy(tmp_path, [one, two], mode=None) == 0
    assert started == ["app-one", "app-two"]
