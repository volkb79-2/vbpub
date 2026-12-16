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

