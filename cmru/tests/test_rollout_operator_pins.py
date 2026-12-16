"""R2 operator pins: one test per surviving mutant in cmru/src/cmru/rollout.py.

Every test here calls the mutated function DIRECTLY. That is deliberate: R2 found these because
the wrapper-level tests (e.g. ``test_tampered_retained_wheel_never_reaches_hook``) are satisfied
by a SECOND guard downstream, so swapping the operator at the seam changes nothing they assert.
A test routed through ``run_post_transaction`` would survive the mutants exactly as the existing
suite did.

Survivor ledger (candidate 7eb486d03, campaign attempt 3, both local shards failed):
  rollout.py:71   python:boolop-swap    And->Or
  rollout.py:124  python:boolop-swap    Or->And
  rollout.py:158  python:compare-swap   NotEq->Eq
  rollout.py:257  python:boolop-swap    Or->And   (inside the f-string of the raise message)

Each test is written so the ORIGINAL passes and the MUTANT fails. Verified both polarities.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import rollout


def _wheel(tmp_path: Path, channel: str) -> Path:
    coordinate = "demo-v1.2.3" if channel == "released" else "build-1"
    root = tmp_path / "demo/artifacts" / coordinate
    dist = root / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    wheel = dist / "demo-1.2.3-py3-none-any.whl"
    wheel.write_bytes(b"retained wheel bytes")
    import hashlib
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    manifest = {
        "project": "demo", "source_commit": "a" * 40,
        "artifacts": [{"directory": "dist", "files": [
            {"path": wheel.name, "sha256": digest, "bytes": str(wheel.stat().st_size)},
        ]}],
    }
    (root / ("release.json" if channel == "released" else "build.json")).write_text(json.dumps(manifest))
    return wheel


def _project(tmp_path: Path, channel: str):
    boundary = "after_release" if channel == "released" else "after_build"
    return SimpleNamespace(
        name="demo", scm_dist="demo", project_root=tmp_path / "demo",
        auto_install={}, remote_rollout={boundary: ()},
        artifacts=("wheel",),
    )


# ---------------------------------------------------------------------------
# rollout.py:71  python:boolop-swap  And->Or
#
# Source `A and B and C` with the mutated token opening the third line becomes
# `(A and B) or C`. Every negative control in the existing suite falsifies C, so the mutant
# behaves identically there. The discriminator is a path where C ALONE is true:
#   name != coordinate  (A false), parent.name != "artifacts" (B false), parent.parent.name == name (C true)
# Original: 0 roots -> refuses. Mutant: 1 root -> proceeds and dies on a missing manifest.
# ---------------------------------------------------------------------------

def test_retained_root_filter_rejects_a_path_matching_only_the_project_term(tmp_path):
    # tmp_path/demo/X/other -> name="other" (A false), parent="X" (B false), parent.parent="demo" (C true)
    lone_project_match = tmp_path / "demo" / "X" / "other"
    lone_project_match.mkdir(parents=True)
    with pytest.raises(rollout.RolloutError, match="expected one retained artifact root"):
        rollout._retained_artifact(_project(tmp_path, "released"), [lone_project_match], "demo-v1.2.3", "released")


# ---------------------------------------------------------------------------
# rollout.py:124  python:boolop-swap  Or->And
#
# `if not isinstance(r,str) or not _DIGEST.fullmatch(r) or actual != r` becomes
# `N1 and N2 and N3`, so ANY single fault stops raising. Three tests, one fault each, so every
# term is load-bearing on its own. Called directly: the wrapper path catches digests elsewhere.
# ---------------------------------------------------------------------------

def _rewrite_manifest_sha(root: Path, sha) -> None:
    manifest = json.loads((root / "release.json").read_text())
    manifest["artifacts"][0]["files"][0]["sha256"] = sha
    (root / "release.json").write_text(json.dumps(manifest))


def test_digest_check_refuses_a_non_string_recorded_sha(tmp_path):
    wheel = _wheel(tmp_path, "released")
    _rewrite_manifest_sha(wheel.parent.parent, 12345)
    with pytest.raises(rollout.RolloutError, match="retained artifact digest mismatch"):
        rollout._retained_artifact(_project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")


def test_digest_check_refuses_a_non_hex_recorded_sha(tmp_path):
    wheel = _wheel(tmp_path, "released")
    _rewrite_manifest_sha(wheel.parent.parent, "z" * 64)
    with pytest.raises(rollout.RolloutError, match="retained artifact digest mismatch"):
        rollout._retained_artifact(_project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")


def test_digest_check_refuses_a_mismatched_recorded_sha(tmp_path):
    wheel = _wheel(tmp_path, "released")
    _rewrite_manifest_sha(wheel.parent.parent, "0" * 64)
    with pytest.raises(rollout.RolloutError, match="retained artifact digest mismatch"):
        rollout._retained_artifact(_project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")


# ---------------------------------------------------------------------------
# rollout.py:158  python:compare-swap  NotEq->Eq
#
# `if candidate.name != coordinate: continue` inverts, so paths that do NOT match stop being
# skipped and matching paths start being skipped. The existing test cannot see it because it
# asserts only `.parent`, and both branches yield the same project root there. The fix is a
# project_root that differs from the retained tree, so each branch is observably different.
# ---------------------------------------------------------------------------

def _elsewhere_project(tmp_path: Path):
    project = _project(tmp_path, "released")
    project.project_root = tmp_path / "elsewhere"
    project.project_root.mkdir(exist_ok=True)
    return project


def test_fallback_evidence_uses_the_retained_tree_for_a_matching_coordinate(tmp_path):
    project = _elsewhere_project(tmp_path)
    accepted = tmp_path / "demo" / "artifacts" / "demo-v1.2.3"
    accepted.mkdir(parents=True)
    expected = tmp_path / "demo" / "evidence" / "cmru-rollout"
    assert rollout._fallback_evidence_path(project, [accepted], "demo-v1.2.3").parent == expected


def test_fallback_evidence_ignores_a_non_matching_coordinate_in_a_project_tree(tmp_path):
    project = _elsewhere_project(tmp_path)
    mismatched = tmp_path / "demo" / "artifacts" / "wrong"
    mismatched.mkdir(parents=True)
    fallback = tmp_path / "elsewhere" / "evidence" / "cmru-rollout"
    assert rollout._fallback_evidence_path(project, [mismatched], "demo-v1.2.3").parent == fallback


# ---------------------------------------------------------------------------
# rollout.py:257  python:boolop-swap  Or->And
#
# The mutation lands in the f-string `{actual or '<absent>'}` -> `{actual and '<absent>'`. The
# existing test matches only the SECOND line ("does not equal 1.2.3"), so the expression is
# unpinned. Both arms must be asserted: a truthy wrong version must appear in the message, and a
# falsy one must render as "<absent>".
# ---------------------------------------------------------------------------

def _installer(tmp_path: Path) -> Path:
    script = tmp_path / "installer.sh"
    script.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        + rollout.INSTALLER_BASE_LINE + "\n"
        + rollout.INSTALLER_VENV_LINE + "\n"
    )
    script.chmod(0o755)
    return script


@pytest.mark.parametrize("actual", ["1.0.0", "0.0.9"])
def test_installed_version_message_names_the_actual_version(tmp_path, monkeypatch, actual):
    wheel = _wheel(tmp_path, "released")
    retained = rollout._retained_artifact(_project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", str(_installer(tmp_path)))
    monkeypatch.setattr(rollout, "_installed_version", lambda *_: actual)
    monkeypatch.setattr(rollout.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    with pytest.raises(rollout.LocalInstallError) as exc:
        rollout._install_local("venv:/opt/mdt/venv", _project(tmp_path, "released"), retained)
    assert f"installed version {actual}" in str(exc.value), (
        f"the message must name the version actually installed; got {str(exc.value)!r}"
    )
    assert "does not equal 1.2.3" in str(exc.value)


def test_installed_version_message_renders_absent_for_an_empty_version(tmp_path, monkeypatch):
    wheel = _wheel(tmp_path, "released")
    retained = rollout._retained_artifact(_project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", str(_installer(tmp_path)))
    monkeypatch.setattr(rollout, "_installed_version", lambda *_: "")
    monkeypatch.setattr(rollout.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    with pytest.raises(rollout.LocalInstallError) as exc:
        rollout._install_local("venv:/opt/mdt/venv", _project(tmp_path, "released"), retained)
    assert "installed version <absent>" in str(exc.value)


# ---------------------------------------------------------------------------
# rollout.py:140  python:bool-const-flip  True->False
#
# `json.dump(data, stream, indent=2, sort_keys=True)` -> `sort_keys=False`. Evidence is then
# written in INSERTION order, so the on-disk bytes depend on how the caller happened to build the
# dict. Nothing in the suite reads the raw text back, so the flip is invisible: a diff of two
# evidence files for the same event can differ byte-for-byte without any behaviour changing.
# The pin asserts the WRITTEN TEXT, not the parsed value (parsing erases key order).
# ---------------------------------------------------------------------------

def test_write_evidence_serializes_keys_in_sorted_order(tmp_path):
    destination = tmp_path / "evidence/event.json"
    # Deliberately inserted in an order that is NOT sorted: "z" first, "a" last.
    rollout._write_evidence(destination, {"zulu": 1, "mike": 2, "alpha": 3, "yankee": 4})
    text = destination.read_text(encoding="utf-8")
    keys_in_file = [line.split('"')[1] for line in text.splitlines() if line.lstrip().startswith('"')]
    assert keys_in_file == sorted(keys_in_file), (
        f"evidence keys must be written sorted (sort_keys=True); got {keys_in_file}"
    )
    assert keys_in_file == ["alpha", "mike", "yankee", "zulu"]


# ===========================================================================
# Second wave — shards 2, 3, 4, 6 survivors. Same discipline: direct call,
# one-term witness, mutant applied in place and measured.
# ===========================================================================

# ---------------------------------------------------------------------------
# rollout.py:70  python:boolop-swap  And->Or   (shard 6)
#
# The FIRST `and` of the three-term filter. `A and B and C` -> `(A or B) and C`.
# The existing controls falsify C, so the mutant refuses identically there. The
# discriminator is a path where A is true but B is FALSE: name == coordinate, yet
# parent is NOT "artifacts" — original refuses (0 roots), mutant accepts it as long
# as C also holds. Distinct from the :71 pin, which witnesses B-true/A-false.
# ---------------------------------------------------------------------------

def test_retained_root_filter_rejects_a_coordinate_root_outside_the_artifacts_parent(tmp_path):
    # tmp_path/demo/dist/<coordinate>: name == coordinate (A true), parent "dist" (B false),
    # parent.parent "demo" (C true). Original: 0 roots -> refuse. Mutant: (A or B) and C -> accept.
    wrong_parent = tmp_path / "demo" / "dist" / "demo-v1.2.3"
    wrong_parent.mkdir(parents=True)
    with pytest.raises(rollout.RolloutError, match="expected one retained artifact root"):
        rollout._retained_artifact(_project(tmp_path, "released"), [wrong_parent], "demo-v1.2.3", "released")


# ---------------------------------------------------------------------------
# rollout.py:169  python:boolop-swap  Or->And   (shard 6)
#
# `if not python.is_file() or not os.access(python, os.X_OK)` -> `and`, so the guard
# only fires when the path is BOTH not-a-file AND not-executable. A path that IS a
# regular file but NOT executable is exactly that case: original refuses, mutant
# proceeds and fails later with a different error (or not at all).
# ---------------------------------------------------------------------------

def test_installed_version_refuses_a_non_executable_python(tmp_path):
    import os
    venv = tmp_path / "target-venv"
    (venv / "bin").mkdir(parents=True)
    python = venv / "bin/python"
    python.write_text("#!/bin/sh\nexit 0\n")
    python.chmod(0o644)  # a real file, but NOT executable: is_file() True, access(X_OK) False
    assert python.is_file() and not os.access(python, os.X_OK), "precondition: the one-term witness"
    with pytest.raises(rollout.LocalInstallError, match="no executable Python"):
        rollout._installed_version(venv, "demo")


# ---------------------------------------------------------------------------
# rollout.py:209  python:boolop-swap  Or->And   (shard 3)
#
# `str(getattr(project, "scm_dist", None) or project.name)` -> `and`. A project with
# scm_dist unset has getattr(...) == None (falsy), so the original falls back to the
# project NAME; the mutant yields str(None) == "None" and later names the wrong
# distribution. Pin the DISTRIBUTION actually used, by observing the message.
# ---------------------------------------------------------------------------

def test_install_local_distribution_falls_back_to_the_name_when_scm_dist_is_unset(tmp_path, monkeypatch):
    # Same term, reached through _install_local: the expected wheel name is built from the
    # distribution, so a "None" distribution refuses a perfectly valid retained wheel.
    wheel = _wheel(tmp_path, "released")
    retained = rollout._retained_artifact(_project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")
    project = SimpleNamespace(name="demo", project_root=tmp_path / "demo")
    monkeypatch.setenv("CMRU_ROLLOUT_INSTALLER", str(_installer(tmp_path)))
    # _install_local probes BEFORE installing (must not already be current) and AGAIN at the
    # end (must equal wheel.version), so the stub has to answer twice.
    versions = iter(("0.0.1", "1.2.3"))
    monkeypatch.setattr(rollout, "_installed_version", lambda *_: next(versions))
    monkeypatch.setattr(rollout.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    assert rollout._install_local("venv:/opt/mdt/venv", project, retained) == "installed and verified"


# ---------------------------------------------------------------------------
# rollout.py:265  python:boolop-swap  Or->And   (shard 2)
#
# `if not hook.is_file() or not os.access(hook, os.X_OK)` -> `and`: the hook is
# reported DEGRADED only when it is BOTH not-a-file AND not-executable. A regular
# file that is not executable is the one-term witness. The second half pins a
# missing hook so the `<project>` prefix cannot be dropped from the message.
# ---------------------------------------------------------------------------

def test_hook_is_degraded_when_it_exists_but_is_not_executable(tmp_path):
    import os
    hook = tmp_path / "hook.sh"
    hook.write_text("#!/bin/sh\nexit 0\n")
    hook.chmod(0o644)  # present, not executable
    assert hook.is_file() and not os.access(hook, os.X_OK), "precondition: the one-term witness"
    wheel = _wheel(tmp_path, "internal")
    retained = rollout._retained_artifact(_project(tmp_path, "internal"), [wheel.parent.parent], "build-1", "internal")
    result = rollout._invoke_hook(f"dc-rollout:{hook}", _project(tmp_path, "internal"), retained, "internal")
    assert result["status"] == "DEGRADED"
    assert "hook missing or not executable" in result["stderr_tail"]
    assert "demo" in result["stderr_tail"], "the message must name the project"


def test_hook_argv_carries_the_project_name(tmp_path, monkeypatch):
    hook = tmp_path / "hook.sh"
    args_file = tmp_path / "args.txt"
    hook.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$ARGS_FILE"\necho "ROLLOUT-TARGETS: v1001=ok:internal"\n')
    hook.chmod(0o755)
    monkeypatch.setenv("ARGS_FILE", str(args_file))
    wheel = _wheel(tmp_path, "internal")
    retained = rollout._retained_artifact(_project(tmp_path, "internal"), [wheel.parent.parent], "build-1", "internal")
    rollout._invoke_hook(f"dc-rollout:{hook}", _project(tmp_path, "internal"), retained, "internal")
    recorded = args_file.read_text().splitlines()
    assert "--name" in recorded and recorded[recorded.index("--name") + 1] == "demo"


# ---------------------------------------------------------------------------
# rollout.py:338  python:compare-swap  Eq->NotEq   (shard 6)
#
# `"tag": wheel.tag if channel == "released" else None` -> `!=`, so a RELEASED run
# records `None` as its tag and an INTERNAL run records a tag it does not have.
# Assert the recorded evidence, both channels.
# ---------------------------------------------------------------------------

def _project_with_hook(tmp_path, channel, hook):
    boundary = "after_release" if channel == "released" else "after_build"
    return SimpleNamespace(
        name="demo", scm_dist="demo", project_root=tmp_path / "demo",
        auto_install={}, remote_rollout={boundary: (f"dc-rollout:{hook}",)},
        artifacts=("wheel",),
    )


def _run_post(tmp_path, channel, targets_line=True):
    tmp_path.mkdir(parents=True, exist_ok=True)
    wheel = _wheel(tmp_path, channel)
    hook = tmp_path / "hook.sh"
    # A hook that exits 0 but prints no ROLLOUT-TARGETS line is DEGRADED by contract, so the
    # evidence-recording pins need a hook that reports its targets.
    hook.write_text(
        "#!/bin/sh\n"
        + (f'echo "ROLLOUT-TARGETS: v1001=ok:{channel}"\n' if targets_line else "")
        + "exit 0\n"
    )
    hook.chmod(0o755)
    coordinate = "demo-v1.2.3" if channel == "released" else "build-1"
    return rollout.run_post_transaction(
        {"demo": _project_with_hook(tmp_path, channel, hook)}, ["demo"], [wheel.parent.parent],
        {"demo": coordinate}, channel=channel, commit="a" * 40,
    )


def test_evidence_records_the_tag_only_for_the_released_channel(tmp_path):
    released = _run_post(tmp_path / "r", "released")
    assert released[0]["status"] == "ok", released[0]
    written = json.loads(Path(released[0]["evidence"]).read_text())
    assert written["tag"] == "demo-v1.2.3", f"a released run must record its tag, got {written['tag']!r}"


def test_evidence_records_no_tag_for_the_internal_channel(tmp_path):
    internal = _run_post(tmp_path / "i", "internal")
    assert internal[0]["status"] == "ok", internal[0]
    written = json.loads(Path(internal[0]["evidence"]).read_text())
    assert written["tag"] is None, f"an internal run has no tag, got {written['tag']!r}"


# ---------------------------------------------------------------------------
# rollout.py:373  python:boolop-swap  Or->And   (shard 2)
#
# `{evidence['remote']['targets'] or '<missing>'}` -> `and`. A DEGRADED hook reports
# targets None, so the original prints `<missing>`; the mutant would print "None".
# Nothing asserted the placeholder before.
# ---------------------------------------------------------------------------

def test_degraded_hook_error_reports_missing_targets(tmp_path):
    wheel = _wheel(tmp_path, "internal")
    hook = tmp_path / "hook.sh"
    hook.write_text("#!/bin/sh\nexit 0\n")
    hook.chmod(0o755)
    outcomes = rollout.run_post_transaction(
        {"demo": _project_with_hook(tmp_path, "internal", hook)}, ["demo"], [wheel.parent.parent],
        {"demo": "build-1"}, channel="internal", commit="a" * 40,
    )
    error = outcomes[0].get("error") or ""
    assert "<missing>" in error, f"a hook with no targets must report <missing>; got {error!r}"
    assert "None" not in error

