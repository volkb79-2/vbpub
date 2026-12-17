"""CIU-249 carve (c-ii) — the transition owns its residue, and only its own.

`ciu up -d` reconciles only the services the NEW render selects. A one-shot init
service declared by the PREVIOUS mode therefore survives the transition, exited
and still pinning the project's named volumes (CIU-3) — the residue
``engine.reconcile_mode_residue`` removes.

The oracles are the two halves the brief demands:

* POSITIVE: a compose-created service the new render no longer declares, whose
  labels prove it is THIS checkout's, is removed by its exact full ID;
* NEGATIVE: the identical-looking container of ANOTHER checkout — the same
  project, the same service name — is REPORTED and LEFT RUNNING, because
  checkouts that share deploy tags (CIU-104) legitimately see each other's
  containers, so the ownership labels alone may remove it.

Docker is scripted at the ``procutil.run_cmd`` seam (the CIU-141 idiom); no real
daemon is used.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import engine, worktree  # noqa: E402

PROJECT = "proj-env-app-config"
CID = "a" * 64
OTHER_CID = "b" * 64


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    """A primary (unlabelled) checkout with one stack."""
    root = tmp_path / "current"
    stack = root / "applications" / "app-config"
    stack.mkdir(parents=True)
    monkeypatch.setattr(engine, "workspace_ownership_labels", lambda _root: None)
    return root, stack


def _run_cmd(monkeypatch, *, ps=(0, CID + "\n"), inspect=(0, None), rm=(0, "")):
    """Script the sweep's Docker calls; any unscripted command fails the test.

    ``ps`` is ``(returncode, stdout, stderr)``: a failed ``docker ps`` reports
    its reason on **stderr**, which is the stream the product reads
    (``engine.py:1354-1356``).
    """
    calls: list[list[str]] = []
    ps_stderr = ps[2] if len(ps) > 2 else ""

    def run_cmd(argv, **_kwargs):
        argv = list(argv)
        calls.append(argv)
        if argv[:3] == ["docker", "ps", "-a"]:
            return subprocess.CompletedProcess(argv, ps[0], ps[1], ps_stderr)
        if argv[:2] == ["docker", "inspect"]:
            return subprocess.CompletedProcess(argv, inspect[0], inspect[1], "")
        if argv[:2] == ["docker", "rm"]:
            return subprocess.CompletedProcess(argv, rm[0], "", rm[1])
        raise AssertionError(f"the sweep must not run {argv!r}")

    monkeypatch.setattr(engine.procutil, "run_cmd", run_cmd)
    return calls


def _document(root, *, cid=CID, service="installer", oneoff="False",
              labels=None, working_dir=None) -> str:
    """One container as ``docker inspect`` reports it."""
    base = {
        "com.docker.compose.project": PROJECT,
        "com.docker.compose.oneoff": oneoff,
        "com.docker.compose.project.working_dir": str(
            Path(root).resolve() if working_dir is None else working_dir
        ),
    }
    if service is not None:
        base["com.docker.compose.service"] = service
    base.update(labels or {})
    name = "/app-config-installer-1" if service == "installer" else f"/{service}-1"
    return json.dumps([{"Id": cid, "Name": name, "Config": {"Labels": base}}])


def _sweep(root, stack, selected=("wordpress", "db")):
    return engine.reconcile_mode_residue(
        project=PROJECT, repo_root=root, stack_dir=stack,
        selected_services=selected,
    )


# ---------------------------------------------------------------------------
# Refusals: everything the sweep cannot prove stops it before any removal
# ---------------------------------------------------------------------------


def test_a_stack_outside_the_root_is_refused_before_docker(checkout, tmp_path, monkeypatch):
    root, _stack = checkout
    calls = _run_cmd(monkeypatch)
    with pytest.raises(engine.ComposeError, match=r"cannot prove transition stack .* belongs to CIU root"):
        _sweep(root, tmp_path / "elsewhere")
    assert calls == []


@pytest.mark.parametrize("error", [
    OSError("no git"), ValueError("bad record"), worktree.WorktreeError("no identity"),
])
def test_unprovable_checkout_ownership_is_refused_before_docker(
    checkout, monkeypatch, error
):
    root, stack = checkout
    calls = _run_cmd(monkeypatch)

    def boom(_root):
        raise error

    monkeypatch.setattr(engine, "workspace_ownership_labels", boom)
    with pytest.raises(
        engine.ComposeError,
        match=f"cannot prove this checkout's ownership before a mode transition.*{error}",
    ):
        _sweep(root, stack)
    assert calls == []


def test_a_failed_container_listing_refuses(checkout, monkeypatch):
    root, stack = checkout
    _run_cmd(monkeypatch, ps=(1, "", "daemon unreachable\n"))
    with pytest.raises(engine.ComposeError, match="cannot list this stack's containers.*daemon unreachable"):
        _sweep(root, stack)


def test_a_listing_without_full_ids_refuses_before_any_inspect(checkout, monkeypatch):
    root, stack = checkout
    calls = _run_cmd(monkeypatch, ps=(0, "abc123\n"))
    with pytest.raises(engine.ComposeError, match="did not return full IDs"):
        _sweep(root, stack)
    assert [c[:2] for c in calls] == [["docker", "ps"]]


def test_an_empty_listing_removes_nothing(checkout, monkeypatch):
    root, stack = checkout
    calls = _run_cmd(monkeypatch, ps=(0, "\n"))
    assert _sweep(root, stack) == []
    assert len(calls) == 1


@pytest.mark.parametrize("inspect", [
    (1, "", "no such container\n"),
])
def test_an_inspect_failure_refuses(checkout, monkeypatch, inspect):
    root, stack = checkout
    _run_cmd(monkeypatch, inspect=inspect)
    with pytest.raises(engine.ComposeError, match="changed during mode-transition ownership inspection"):
        _sweep(root, stack)


@pytest.mark.parametrize("stdout", ["not json", None])
def test_unparseable_inspect_output_refuses(checkout, monkeypatch, stdout):
    root, stack = checkout
    _run_cmd(monkeypatch, inspect=(0, stdout))
    with pytest.raises(engine.ComposeError, match="invalid inspect data"):
        _sweep(root, stack)


@pytest.mark.parametrize("document", [
    "[]",
    json.dumps(["not a container"]),
    json.dumps([{"Id": CID}, {"Id": OTHER_CID}]),
])
def test_an_inspect_document_that_is_not_exactly_one_container_refuses(
    checkout, monkeypatch, document
):
    root, stack = checkout
    _run_cmd(monkeypatch, inspect=(0, document))
    with pytest.raises(engine.ComposeError, match="did not identify exact container"):
        _sweep(root, stack)


def test_an_inspect_answer_for_a_different_container_refuses(checkout, monkeypatch):
    root, stack = checkout
    _run_cmd(monkeypatch, inspect=(0, _document(root, cid=OTHER_CID)))
    with pytest.raises(engine.ComposeError, match="Docker inspect changed container ID"):
        _sweep(root, stack)


@pytest.mark.parametrize("document", [
    json.dumps([{"Id": CID}]),
    json.dumps([{"Id": CID, "Config": []}]),
    json.dumps([{"Id": CID, "Config": {"Labels": "nope"}}]),
])
def test_a_container_without_a_label_map_refuses(checkout, monkeypatch, document):
    root, stack = checkout
    _run_cmd(monkeypatch, inspect=(0, document))
    with pytest.raises(engine.ComposeError, match="has no provable ownership labels"):
        _sweep(root, stack)


def test_a_container_that_left_the_compose_project_refuses(checkout, monkeypatch):
    root, stack = checkout
    _run_cmd(
        monkeypatch,
        inspect=(0, _document(root, labels={"com.docker.compose.project": "other-app"})),
    )
    with pytest.raises(engine.ComposeError, match="left Compose project"):
        _sweep(root, stack)


def test_a_failed_removal_refuses(checkout, monkeypatch):
    root, stack = checkout
    _run_cmd(monkeypatch, inspect=(0, _document(root)), rm=(1, "permission denied"))
    with pytest.raises(engine.ComposeError, match="cannot remove app-config-installer-1.*permission denied"):
        _sweep(root, stack)


# ---------------------------------------------------------------------------
# What the sweep leaves alone
# ---------------------------------------------------------------------------


def test_a_ciu_run_one_shot_is_never_touched(checkout, monkeypatch):
    """`ciu run` owns its one-shot (oneoff=True, CIU-141); a transition leaves it."""
    root, stack = checkout
    calls = _run_cmd(monkeypatch, inspect=(0, _document(root, oneoff="True")))
    assert _sweep(root, stack) == []
    assert [c[:2] for c in calls if c[:2] == ["docker", "rm"]] == []


def test_a_service_the_new_render_still_selects_is_left_running(checkout, monkeypatch):
    root, stack = checkout
    calls = _run_cmd(monkeypatch, inspect=(0, _document(root, service="wordpress")))
    assert _sweep(root, stack) == []
    assert [c[:2] for c in calls if c[:2] == ["docker", "rm"]] == []


def test_a_declared_but_profile_inactive_service_is_still_selected(checkout, monkeypatch):
    """A service the render DECLARES (even if its profile is inactive) is selected.

    Only a service the new render does not declare at all is residue; dropping
    a profile-inactive service would tear down an operator's deliberate
    ``--profile``-gated stack on an unrelated mode change.
    """
    root, stack = checkout
    calls = _run_cmd(monkeypatch, inspect=(0, _document(root, service="debug-sidecar")))
    assert _sweep(root, stack, selected=("wordpress", "debug-sidecar")) == []
    assert [c[:2] for c in calls if c[:2] == ["docker", "rm"]] == []


def test_a_container_with_no_service_label_is_left_alone(checkout, monkeypatch):
    root, stack = checkout
    calls = _run_cmd(monkeypatch, inspect=(0, _document(root, service=None)))
    assert _sweep(root, stack) == []
    assert [c[:2] for c in calls if c[:2] == ["docker", "rm"]] == []


def test_another_checkouts_container_is_reported_and_left_running(
    checkout, monkeypatch, capsys
):
    """THE NEGATIVE PIN: the same project + service, another checkout, untouched.

    A primary checkout's ownership evidence is Compose's own working_dir, so a
    container whose project directory is another checkout's is never removed —
    and the transition does not fail over it, because shared deploy tags make
    that state legitimate (CIU-104).
    """
    root, stack = checkout
    calls = _run_cmd(
        monkeypatch,
        inspect=(0, _document(root, working_dir="/elsewhere/other-checkout")),
    )
    assert _sweep(root, stack) == []
    assert [c[:2] for c in calls if c[:2] == ["docker", "rm"]] == []
    out = capsys.readouterr().out
    assert "not removing app-config-installer-1 (service 'installer')" in out
    assert "do not prove it belongs to this checkout" in out


def test_a_managed_checkout_refuses_a_container_of_another_instance(
    checkout, monkeypatch, capsys
):
    """The labelled (managed-worktree) rule has the same negative.

    A container carrying a DIFFERENT ``ciu.instance`` in the same compose project
    is another checkout's, so it is reported and left running.
    """
    root, stack = checkout
    monkeypatch.setattr(
        engine, "workspace_ownership_labels",
        lambda _root: {"ciu.instance": "mine", "ciu.repo-root": str(root)},
    )
    calls = _run_cmd(
        monkeypatch,
        inspect=(0, _document(root, labels={"ciu.instance": "foreign",
                                            "ciu.repo-root": str(root)})),
    )
    assert _sweep(root, stack) == []
    assert [c[:2] for c in calls if c[:2] == ["docker", "rm"]] == []
    assert "do not prove it belongs to this checkout" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The removal itself (both ownership rules, positive half)
# ---------------------------------------------------------------------------


def test_this_checkouts_service_the_new_render_dropped_is_removed(
    checkout, monkeypatch, capsys
):
    """POSITIVE (unlabelled primary checkout): removed by its exact full ID."""
    root, stack = checkout
    calls = _run_cmd(monkeypatch, inspect=(0, _document(root)))
    assert _sweep(root, stack) == ["app-config-installer-1"]
    assert ["docker", "rm", "-f", CID] in calls
    # The removal is by ID, never by a name that could match a sibling's.
    assert not any("app-config-installer-1" in arg for call in calls for arg in call)
    # NEGATIVE half of the ownership warning: this container IS ours, so the
    # sweep must report nothing about unproven ownership. The needle matches
    # `engine.py:1386` verbatim, so the count CAN be nonzero (the probe
    # recorded in PKG-8's report shows this assertion failing on a foreign
    # container); a mismatched needle here would make the count 0 vacuously.
    assert capsys.readouterr().out.count("do not prove it belongs to this checkout") == 0


def test_a_managed_checkout_owns_a_container_carrying_its_ownership_labels(
    checkout, monkeypatch
):
    """POSITIVE (labelled managed worktree, S16.9 / CIU-252): labels match, removed."""
    root, stack = checkout
    ownership = {"ciu.instance": "mine", "ciu.repo-root": str(root)}
    monkeypatch.setattr(engine, "workspace_ownership_labels", lambda _root: ownership)
    calls = _run_cmd(monkeypatch, inspect=(0, _document(root, labels=dict(ownership))))
    assert _sweep(root, stack) == ["app-config-installer-1"]
    assert ["docker", "rm", "-f", CID] in calls
