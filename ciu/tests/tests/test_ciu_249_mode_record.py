"""CIU-249 carve (b) — the per-stack MODE record and the refusal it enables.

Carve (a) shipped the DECLARATION (``[deploy.modes.<name>]`` with
``compose_templates``/``env_overrides``/``repeat``) and enforced nothing. These
oracles are the lifecycle half:

* a stack's last COMPLETED mode is a ``.ciu`` state FILE, per stack, and it
  survives a ``down`` (it is a state fact, not runtime);
* a completed ``repeat = "refuse"`` mode is REFUSED when entered again, naming
  the completed mode and ``ciu down`` as the remedy — and the NEGATIVE holds:
  with the completion fact absent (or the mode declared ``allow``) the same
  command proceeds;
* a bare ``up`` REPORTS the recorded mode and never silently reselects it;
* a corrupt record is indeterminate for the refusal (refuses) and only a
  WARNING for the reporting path (an ``up`` whose containers already run is
  not turned into a config failure);
* a reset/``clean`` removes the fact, because it uninstalls what the fact
  describes.

Everything here drives the REAL pipeline through ``_stub_native_pipeline``
(the CIU-101 harness): the mode resolution, refusal, sweep call and record
write all execute in ``engine.main_execution`` in their production order.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import engine, mode_record  # noqa: E402
from tests.test_ciu_engine_branch101 import _stub_native_pipeline  # noqa: E402

#: A consumer root that declares a one-time mode, an ordinary one, a
#: ``repeat = "allow"`` mode, and one whose own overlay adds a service. No
#: ``default_mode``: a bare `up` resolves NO mode.
MODES_GLOBAL = {
    "deploy": {
        "project_name": "proj",
        "environment_tag": "env",
        "modes": {
            "init": {"compose_templates": [], "repeat": "refuse"},
            "configure": {"compose_templates": []},
            "reset-mode": {"compose_templates": [], "repeat": "allow"},
            "overlay-mode": {"compose_templates": ["ciu.compose.overlay.yml"]},
        },
    }
}

#: The stack's base render: the services a bare `up` creates.
BASE_COMPOSE = "services:\n  wordpress:\n    image: busybox:1.36\n"

#: A mode's own overlay, merged by compose as an extra `-f`.
MODE_OVERLAY = "services:\n  configurator:\n    image: busybox:1.36\n"

#: The REAL merged CIU configuration model (CIU-256). Services in a CIU stack
#: are PHASE entries (``[deploy.phases.<n>] services``, a list of
#: ``{path,name,enabled}`` tables naming STACKS). The model has no top-level
#: ``services`` key AT ALL, so a fixture that injects one describes a shape the
#: product can never produce — and certifies whatever the call site does with it.
MERGED_MODEL = {
    "deploy": {
        "project_name": "proj",
        "environment_tag": "env",
        "phases": {
            "phase_1": {
                "services": [
                    {"path": "applications/app-config", "name": "app-config",
                     "enabled": True},
                ],
            },
        },
    },
    "ciu": {},
}

_UNSET = object()


class _Sweep:
    """A recording double for ``engine.reconcile_mode_residue``.

    The sweep talks to Docker; the pipeline's subject here is WHEN it is called
    and what it is told, so the double records the call and (optionally) raises.
    """

    def __init__(self, removed: tuple[str, ...] = ()):
        self.removed = list(removed)
        self.calls: list[dict] = []
        self.error: Exception | None = None

    def __call__(self, **kwargs):
        self.calls.append(dict(kwargs))
        if self.error is not None:
            raise self.error
        return list(self.removed)


def _pipeline(monkeypatch, tmp_path, *, merged=None, compose=BASE_COMPOSE
              ) -> tuple[Path, _Sweep]:
    """A CIU root plus one stack, with every Docker boundary stubbed.

    *merged* is the CIU configuration model (``MERGED_MODEL`` by default — the
    real shape, with no top-level ``services``) and *compose* is the stack's
    base render text: what Compose is actually given.
    """
    if merged is None:
        merged = MERGED_MODEL
    _stub_native_pipeline(monkeypatch, merged)
    monkeypatch.setattr(
        engine.config_model, "render_global_chain", lambda *_a, **_k: MODES_GLOBAL,
    )
    (tmp_path / "ciu.global.defaults.toml.j2").write_text("", encoding="utf-8")
    stack = tmp_path / "applications" / "app-config"
    stack.mkdir(parents=True)
    (stack / "compose.yml").write_text(compose, encoding="utf-8")
    sweep = _Sweep()
    monkeypatch.setattr(engine, "reconcile_mode_residue", sweep)
    return stack, sweep


def _compose(monkeypatch, *, status: str = "success") -> list[bool]:
    """Stub the compose start; the list records that it ran."""
    started: list[bool] = []

    def run(*_args, **_kwargs):
        started.append(True)
        return {"status": status, "stdout": "started\n"}

    monkeypatch.setattr(engine, "execute_docker_compose_with_logs", run)
    monkeypatch.setattr(engine.hooks_runner, "run_hooks", lambda *_a, **_k: None)
    return started


def _run(stack: Path, tmp_path: Path, **kwargs) -> dict:
    return engine.main_execution(
        stack, compose_file="compose.yml", define_root=tmp_path,
        skip_hostdir_check=True, **kwargs
    )


def _write_record(stack: Path, *, last_mode: str, completed: dict) -> Path:
    """Write a record directly, to place a fact the pipeline must observe."""
    path = mode_record.record_path(stack)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "api": mode_record.RECORD_API,
                "api_version": mode_record.RECORD_API_VERSION,
                "last": {"mode": last_mode, "repeat": "refuse",
                         "at": "2020-01-01T00:00:00Z"},
                "completed": completed,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return path


# ---------------------------------------------------------------------------
# The record itself (carve (b), the state fact)
# ---------------------------------------------------------------------------


def test_the_record_keeps_an_earlier_completion_when_a_later_mode_completes(tmp_path):
    """The one-time fact must survive every later mode: `init` stays completed.

    This is the assertion the whole refusal depends on: if ``configure`` overwrote
    ``init``'s completion, a later `--mode init` would silently re-install.
    """
    stack = tmp_path / "applications" / "app-config"
    stack.mkdir(parents=True)
    mode_record.record_success(stack, mode="init", repeat="refuse")
    mode_record.record_success(stack, mode="configure", repeat="allow")
    document = json.loads(mode_record.record_path(stack).read_text(encoding="utf-8"))
    assert document["api"] == mode_record.RECORD_API
    assert document["api_version"] == mode_record.RECORD_API_VERSION
    assert document["last"]["mode"] == "configure"
    assert set(document["completed"]) == {"init", "configure"}
    assert mode_record.last_mode(stack)["mode"] == "configure"


def test_the_record_is_per_stack_not_per_root(tmp_path):
    """Two stacks of one root never share (or race over) the fact."""
    first = tmp_path / "applications" / "app-config"
    second = tmp_path / "applications" / "app-db"
    for stack in (first, second):
        stack.mkdir(parents=True)
    mode_record.record_success(first, mode="init", repeat="refuse")
    assert mode_record.last_mode(second) is None
    assert mode_record.record_path(second).parent == second / ".ciu"


def test_a_completed_refuse_mode_is_refused_naming_the_mode_and_ciu_down(tmp_path):
    stack = tmp_path / "applications" / "app-config"
    stack.mkdir(parents=True)
    mode_record.record_success(stack, mode="init", repeat="refuse")
    message = mode_record.repeat_refusal(stack, "init", "refuse")
    assert message is not None
    assert "mode 'init' already COMPLETED" in message
    assert "repeat = \"refuse\"" in message
    assert "`ciu down`" in message


@pytest.mark.parametrize(
    "mode_name, repeat, recorded", [
        ("init", "allow", "init"),    # declared allow: never refused
        ("init", "refuse", None),     # never completed here: never refused
        ("configure", "refuse", "init"),  # a DIFFERENT mode completed: not this one
    ]
)
def test_no_completion_fact_or_an_allow_declaration_is_not_refused(
    tmp_path, mode_name, repeat, recorded
):
    """THE NEGATIVE: the refusal fires only on repeat=refuse AND a completed fact."""
    stack = tmp_path / "applications" / "app-config"
    stack.mkdir(parents=True)
    if recorded is not None:
        mode_record.record_success(stack, mode=recorded, repeat="refuse")
    assert mode_record.repeat_refusal(stack, mode_name, repeat) is None


@pytest.mark.parametrize("payload", [
    "not json at all",
    "[]",
    json.dumps({"api": "other", "api_version": 1, "last": {}, "completed": {}}),
    json.dumps({"api": mode_record.RECORD_API, "api_version": 2,
                "last": {"mode": "a", "repeat": "allow", "at": "x"},
                "completed": {}}),
    json.dumps({"api": mode_record.RECORD_API, "api_version": 1,
                "last": {"mode": "a", "repeat": "allow", "at": "x"},
                "completed": []}),
    json.dumps({"api": mode_record.RECORD_API, "api_version": 1,
                "last": {"mode": "a", "repeat": "allow", "at": "x"},
                "completed": {"init": 7}}),
    json.dumps({"api": mode_record.RECORD_API, "api_version": 1,
                "last": {"mode": "a"}, "completed": {"init": "2020-01-01T00:00:00Z"}}),
    json.dumps({"api": mode_record.RECORD_API, "api_version": 1,
                "last": "init", "completed": {"init": "2020-01-01T00:00:00Z"}}),
])
def test_a_malformed_record_is_indeterminate_not_absent(tmp_path, payload):
    """A present-but-unreadable record refuses; it never reads as "never ran".

    Folding it into "no completion fact" would silently re-enable a one-time
    install (the absence-for-emptiness anti-pattern).
    """
    stack = tmp_path / "applications" / "app-config"
    stack.mkdir(parents=True)
    path = mode_record.record_path(stack)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload, encoding="utf-8")
    with pytest.raises(ValueError, match="cannot read this stack's mode record"):
        mode_record.last_mode(stack)


def test_a_record_that_cannot_be_read_at_all_is_indeterminate(tmp_path):
    """An OSError (here: the record's path is a directory) refuses, not "absent"."""
    stack = tmp_path / "applications" / "app-config"
    stack.mkdir(parents=True)
    path = mode_record.record_path(stack)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.mkdir()
    with pytest.raises(ValueError, match="cannot read this stack's mode record"):
        mode_record.last_mode(stack)


def test_recording_over_a_malformed_record_refuses_instead_of_erasing_it(tmp_path):
    """A corrupt record is preserved: the next refusal must still see it."""
    stack = tmp_path / "applications" / "app-config"
    stack.mkdir(parents=True)
    path = mode_record.record_path(stack)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not json at all", encoding="utf-8")
    with pytest.raises(ValueError, match="cannot read this stack's mode record"):
        mode_record.record_success(stack, mode="init", repeat="refuse")
    assert path.read_text(encoding="utf-8") == "not json at all"


def test_clear_reports_whether_a_record_was_removed(tmp_path):
    stack = tmp_path / "applications" / "app-config"
    stack.mkdir(parents=True)
    mode_record.record_success(stack, mode="init", repeat="refuse")
    assert mode_record.clear(stack) is True
    assert not mode_record.record_path(stack).exists()
    assert mode_record.clear(stack) is False


# ---------------------------------------------------------------------------
# The pipeline: refuse (carve (b)), report, record, and the reset lifetime
# ---------------------------------------------------------------------------


def test_a_completed_refuse_mode_refuses_before_any_compose_start(monkeypatch, tmp_path):
    """`--mode init` after a SUCCEEDED init refuses, and nothing reaches Docker."""
    stack, sweep = _pipeline(monkeypatch, tmp_path)
    _write_record(stack, last_mode="init", completed={"init": "2020-01-01T00:00:00Z"})
    started = _compose(monkeypatch)
    with pytest.raises(ValueError) as excinfo:
        _run(stack, tmp_path, mode_name="init")
    message = str(excinfo.value)
    assert "mode 'init' already COMPLETED" in message
    assert "`ciu down`" in message
    assert started == []
    assert sweep.calls == []


def test_the_same_mode_runs_when_no_completion_fact_exists(monkeypatch, tmp_path):
    """THE NEGATIVE of the refusal: no completed fact, so the install runs.

    It also proves the fact is WRITTEN by the run that succeeds, which is what
    makes the refusal reachable at all.
    """
    stack, sweep = _pipeline(monkeypatch, tmp_path)
    started = _compose(monkeypatch)
    sweep.removed = ["app-config-installer-1"]
    result = _run(stack, tmp_path, mode_name="init")
    assert result["status"] == "success"
    assert started == [True]
    assert mode_record.last_mode(stack)["mode"] == "init"
    document = json.loads(mode_record.record_path(stack).read_text(encoding="utf-8"))
    assert set(document["completed"]) == {"init"}


def test_a_repeat_allow_mode_runs_even_after_it_completed(monkeypatch, tmp_path):
    """A completed ``repeat = "allow"`` mode is never refused."""
    stack, sweep = _pipeline(monkeypatch, tmp_path)
    _write_record(
        stack, last_mode="reset-mode", completed={"reset-mode": "2020-01-01T00:00:00Z"}
    )
    started = _compose(monkeypatch)
    result = _run(stack, tmp_path, mode_name="reset-mode")
    assert result["status"] == "success"
    assert started == [True]


def test_render_only_paths_do_not_refuse_a_completed_mode(monkeypatch, tmp_path):
    """`--render-toml` inspects a stack; it runs no install, so it never refuses."""
    stack, _sweep_double = _pipeline(monkeypatch, tmp_path)
    _write_record(stack, last_mode="init", completed={"init": "2020-01-01T00:00:00Z"})
    result = _run(stack, tmp_path, mode_name="init", render_toml=True)
    assert result["status"] == "success"


def test_a_bare_up_reports_the_recorded_mode_without_selecting_it(
    monkeypatch, tmp_path, capsys
):
    """A bare `up` knows the last mode but renders the declared default only."""
    stack, sweep = _pipeline(monkeypatch, tmp_path)
    _write_record(stack, last_mode="init", completed={"init": "2020-01-01T00:00:00Z"})
    started = _compose(monkeypatch)
    result = _run(stack, tmp_path)
    out = capsys.readouterr().out
    assert "this stack's last COMPLETED mode was 'init' (at 2020-01-01T00:00:00Z)" in out
    assert "never a recorded one" in out
    assert result["status"] == "success"
    assert started == [True]
    assert sweep.calls == []  # no mode resolved: not a transition
    assert mode_record.last_mode(stack)["mode"] == "init"  # nothing re-records


def test_a_mode_change_sweeps_the_previous_renders_residue(monkeypatch, tmp_path, capsys):
    """THE TRANSITION: a different mode sweeps, then records itself.

    The sweep is told the stack's compose project and the services the NEW render
    selects — the two facts the removal decision is made from. The selection is
    read off the RENDER (``wordpress``, the base compose.yml's own service): the
    fixture's merged model is the real one and carries no top-level ``services``
    (CIU-256), so a call site that passes the model's ``services`` would hand the
    sweep an EMPTY set here and fail this assertion.
    """
    stack, sweep = _pipeline(monkeypatch, tmp_path)
    _write_record(stack, last_mode="init", completed={"init": "2020-01-01T00:00:00Z"})
    sweep.removed = ["app-config-installer-1"]
    _compose(monkeypatch)
    result = _run(stack, tmp_path, mode_name="configure")
    assert result["status"] == "success"
    assert len(sweep.calls) == 1
    assert sweep.calls[0]["project"] == "project-prod-stack"
    assert Path(sweep.calls[0]["stack_dir"]) == stack.resolve()
    assert set(sweep.calls[0]["selected_services"]) == {"wordpress"}
    out = capsys.readouterr().out
    assert "mode transition to 'configure'" in out
    assert "removed 1 container(s) the new render no longer selects" in out
    document = json.loads(mode_record.record_path(stack).read_text(encoding="utf-8"))
    assert document["last"]["mode"] == "configure"
    assert set(document["completed"]) == {"init", "configure"}


def test_the_selection_is_the_union_of_the_base_render_and_the_mode_overlay(
    monkeypatch, tmp_path, capsys
):
    """CIU-256: the sweep is told every service compose will CREATE.

    Compose is handed the base render AND the mode's own overlay as separate
    ``-f`` arguments, so the selection is their union. Reading only the base
    render would make the overlay's own service (``configurator``) look like
    residue and remove a container compose had just created — the same class of
    defect one document later.
    """
    stack, sweep = _pipeline(monkeypatch, tmp_path)
    (stack / "ciu.compose.overlay.yml").write_text(MODE_OVERLAY, encoding="utf-8")
    _write_record(stack, last_mode="init", completed={"init": "2020-01-01T00:00:00Z"})
    _compose(monkeypatch)
    result = _run(stack, tmp_path, mode_name="overlay-mode")
    assert result["status"] == "success"
    assert len(sweep.calls) == 1
    assert set(sweep.calls[0]["selected_services"]) == {"wordpress", "configurator"}
    assert sweep.calls[0]["selected_services"], "the argument is never empty"


def test_a_neutered_selection_is_the_wp_aio_symptom_every_service_removed(
    monkeypatch, tmp_path, capsys
):
    """CONTROLLED WRONG for CIU-256 — the released call site, reproduced.

    ``merged.get("services") or {}`` is ALWAYS ``{}`` against the real model, so
    the sweep's selection is empty and nothing is residue-free: every container
    of the project is removed, including the ones compose just created. This arm
    pins that symptom, and it is what the two witnesses above go RED against when
    the derivation is neutered — an empty selection is not a harmless empty set.
    """
    stack, sweep = _pipeline(monkeypatch, tmp_path)
    _write_record(stack, last_mode="init", completed={"init": "2020-01-01T00:00:00Z"})
    monkeypatch.setattr(engine, "rendered_service_names", lambda *_a, **_k: set())
    sweep.removed = ["app-config-wordpress-1", "app-config-configurator-1"]
    _compose(monkeypatch)
    result = _run(stack, tmp_path, mode_name="configure")
    assert result["status"] == "success"
    assert len(sweep.calls) == 1
    assert sweep.calls[0]["selected_services"] == set()
    out = capsys.readouterr().out
    assert "removed 2 container(s) the new render no longer selects" in out
    # And the doomed run still records the mode as COMPLETED: the second facet.
    assert mode_record.last_mode(stack)["mode"] == "configure"


class _SweepProject:
    """``reconcile_mode_residue`` without a daemon: a MODELLED project.

    The recorder returns whatever the test scripts, which cannot tell a
    legitimate removal (a service only the PREVIOUS mode declared) from the
    CIU-256 symptom (a service compose just created and waited healthy).

    This double holds the project's containers instead and applies the helper's
    own rule to the argument the ENGINE passes: everything the argument does not
    select is removed. *created* is what compose just reported healthy (the
    services the fixture's own compose documents declare); *leftover* is the
    residue a mode transition is FOR. So an assertion about ``removed`` is an
    assertion about the call site's argument, not about a scripted value.
    """

    def __init__(self, *, created: set[str], leftover: list[str]):
        self.created = set(created)
        self.leftover = list(leftover)
        self.calls: list[dict] = []
        self.removed: list[str] = []

    def __call__(self, **kwargs):
        self.calls.append(dict(kwargs))
        selected = set(kwargs["selected_services"])
        self.removed = [
            name for name in self.created | set(self.leftover)
            if name not in selected
        ]
        return list(self.removed)


def _modelled_transition(monkeypatch, tmp_path):
    """A `--mode overlay-mode` transition over a MODELLED Docker project.

    The stack renders `wordpress` (base) + `configurator` (the mode's own
    overlay) — what compose creates and waits healthy — and the project still
    carries `installer`, the previous mode's residue. Returns the stack and the
    modelled sweep after the transition ran.
    """
    stack, _recording = _pipeline(monkeypatch, tmp_path)
    (stack / "ciu.compose.overlay.yml").write_text(MODE_OVERLAY, encoding="utf-8")
    _write_record(stack, last_mode="init", completed={"init": "2020-01-01T00:00:00Z"})
    # What compose creates for THIS render — stated by the fixture's own compose
    # texts, never derived from the engine under test.
    sweep = _SweepProject(created={"wordpress", "configurator"}, leftover=["installer"])
    monkeypatch.setattr(engine, "reconcile_mode_residue", sweep)
    _compose(monkeypatch)
    _run(stack, tmp_path, mode_name="overlay-mode")
    return stack, sweep


def test_the_selection_is_never_empty_when_the_render_declares_services(
    monkeypatch, tmp_path
):
    """THE HONEST ORDERING (a) — the selection is NON-EMPTY, and it is the RENDER's.

    An empty selection is what made every mode run destroy its stack: the sweep
    reads it as "the new render selects nothing", so every container of the
    project is residue. Before CIU-256 nothing could fail here, because the
    recorder returned a scripted list no matter what it was told.
    """
    _stack, sweep = _modelled_transition(monkeypatch, tmp_path)
    assert len(sweep.calls) == 1
    assert set(sweep.calls[0]["selected_services"]) == sweep.created
    assert sweep.calls[0]["selected_services"]


def test_the_sweep_cannot_remove_what_compose_just_reported_healthy(
    monkeypatch, tmp_path, capsys
):
    """THE HONEST ORDERING (b) — removed and "compose reported it healthy" are DISJOINT.

    A run cannot be both a SUCCESS that records its mode COMPLETED and a run
    whose sweep removed the containers compose had just started and waited
    healthy (the wp-aio symptom: the init one-shot was killed before its
    receipt). The residue here is ``installer``, a service only the PREVIOUS
    mode declared; the retained set is exactly what compose created.
    """
    stack, sweep = _modelled_transition(monkeypatch, tmp_path)
    assert set(sweep.removed).isdisjoint(sweep.created)
    assert sweep.removed == ["installer"]
    out = capsys.readouterr().out
    assert "removed 1 container(s) the new render no longer selects: installer" in out
    document = json.loads(mode_record.record_path(stack).read_text(encoding="utf-8"))
    assert document["last"]["mode"] == "overlay-mode"


def test_a_render_with_no_service_refuses_the_transition(monkeypatch, tmp_path):
    """CIU-256: an empty selection is never a fallback — the transition refuses.

    An empty set is the one answer that makes the sweep remove everything, so a
    render that declares no service stops the transition BEFORE any removal and
    before the mode is recorded. ``merged.get("services") or {}`` was exactly
    this value passed silently.
    """
    stack, sweep = _pipeline(monkeypatch, tmp_path, compose="services: {}\n")
    _write_record(stack, last_mode="init", completed={"init": "2020-01-01T00:00:00Z"})
    _compose(monkeypatch)
    with pytest.raises(engine.ComposeError) as excinfo:
        _run(stack, tmp_path, mode_name="configure")
    message = str(excinfo.value)
    assert "[CIU-256] the new render declares no compose service" in message
    assert "`ciu down`" in message and "`ciu clean`" in message
    assert sweep.calls == []
    assert mode_record.last_mode(stack)["mode"] == "init"


def test_re_running_the_same_mode_does_not_sweep(monkeypatch, tmp_path):
    """Table row 4: the ordinary idempotent `up` is not a mode transition."""
    stack, sweep = _pipeline(monkeypatch, tmp_path)
    _write_record(
        stack, last_mode="configure", completed={"configure": "2020-01-01T00:00:00Z"}
    )
    _compose(monkeypatch)
    result = _run(stack, tmp_path, mode_name="configure")
    assert result["status"] == "success"
    assert sweep.calls == []
    # The fact was still refreshed: presence + a NEW timestamp, not the old one.
    document = json.loads(mode_record.record_path(stack).read_text(encoding="utf-8"))
    assert document["last"]["at"] != "2020-01-01T00:00:00Z"


def test_a_failed_transition_is_never_recorded_as_completed(monkeypatch, tmp_path):
    """The fact is written LAST: a sweep that cannot finish refuses the run.

    Otherwise a half-transitioned stack would claim its new mode completed and
    the next attempt would be refused for a transition that never happened.
    """
    stack, sweep = _pipeline(monkeypatch, tmp_path)
    _write_record(stack, last_mode="init", completed={"init": "2020-01-01T00:00:00Z"})
    sweep.error = engine.ComposeError("[CIU-249] cannot remove installer-1")
    _compose(monkeypatch)
    with pytest.raises(engine.ComposeError):
        _run(stack, tmp_path, mode_name="configure")
    assert mode_record.last_mode(stack)["mode"] == "init"


def test_a_corrupt_record_only_warns_on_a_bare_up(monkeypatch, tmp_path, capsys):
    """Reporting is lenient: a corrupt record must not fail an unrelated `up`."""
    stack, _sweep_double = _pipeline(monkeypatch, tmp_path)
    path = mode_record.record_path(stack)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not json at all", encoding="utf-8")
    _compose(monkeypatch)
    result = _run(stack, tmp_path)
    out = capsys.readouterr().out
    assert "[WARNING]" in out
    assert "cannot read this stack's mode record" in out
    assert result["status"] == "success"


def test_a_corrupt_record_does_not_fail_an_up_that_already_started(
    monkeypatch, tmp_path, capsys
):
    """The write is lenient too, and the corrupt file is left for the refusal read."""
    stack, _sweep_double = _pipeline(monkeypatch, tmp_path)
    path = mode_record.record_path(stack)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not json at all", encoding="utf-8")
    _compose(monkeypatch)
    result = _run(stack, tmp_path, mode_name="configure")
    out = capsys.readouterr().out
    assert result["status"] == "success"
    assert "cannot read this stack's mode record" in out
    assert path.read_text(encoding="utf-8") == "not json at all"


def test_a_reset_uninstalls_the_mode_fact(tmp_path, monkeypatch):
    """`reset` wipes the volumes the fact describes, so the fact goes too.

    Keeping it would refuse a legitimate re-install of a stack that no longer
    exists — a remedy that blocks the ordinary state it was written for.
    """
    stack = tmp_path / "applications" / "app-config"
    stack.mkdir(parents=True)
    mode_record.record_success(stack, mode="init", repeat="refuse")

    def run_cmd(argv, **_kwargs):
        return subprocess.CompletedProcess(list(argv), 0, "", "")

    monkeypatch.setattr(engine.procutil, "run_cmd", run_cmd)
    engine.reset_service(
        {"deploy": {"project_name": "proj", "environment_tag": "env"}},
        stack,
        assume_yes=True,
        repo_root=tmp_path,
    )
    assert not mode_record.record_path(stack).exists()
