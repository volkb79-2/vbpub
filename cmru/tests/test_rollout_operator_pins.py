"""Pins for the R2 survivors: one mutant, one witness, applied in place and measured.

Every test here exists because a mutation campaign on cmru-v8.2.0 (`7eb486d03`, base
`cmru-v8.1.1`) reported that mutant as SURVIVED: the whole suite stayed green while the
predicate was inverted. The suite's existing controls exercise these functions through a
happy path where a downstream guard, or a coincidentally-equal value, makes the mutated
term behave identically.

So each pin:
  * calls the predicate DIRECTLY (never through `run_post_transaction`) where it can;
  * builds the one input where the mutated term ALONE decides the outcome;
  * asserts the ORIGINAL's answer, on the property the mutant would change.

Verified both polarities for every site: the test passes on the original AND fails when its
own mutant is applied in place. A pin that passes under its mutant witnesses nothing and is
deleted rather than shipped (two were, during the campaign).

The ledger of which `file:line` + operator each test kills is in the report
`R2-SURVIVORS-8.2.0-FULL-2026-12-16.md`. The load-bearing trap for anyone extending this:
**one source line can carry SEVERAL distinct mutants.** Shards 4 and 5 both reported
`rollout.py:112`, with `compare-swap Eq->NotEq` and `boolop-swap And->Or` respectively. Always
take the operator from the shard's own store, and mutate THAT operator.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import rollout, transaction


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
    # The manifest filename is channel-dependent: "release.json" for released, "build.json" for
    # internal (see `_retained_artifact`). Reading the wrong one is a test error, not a product
    # behaviour, so both are tried and exactly one must exist.
    candidates = [name for name in ("release.json", "build.json") if (root / name).is_file()]
    assert len(candidates) == 1, f"expected exactly one manifest under {root}, found {candidates}"
    manifest_path = root / candidates[0]
    manifest = json.loads(manifest_path.read_text())
    manifest["artifacts"][0]["files"][0]["sha256"] = sha
    manifest_path.write_text(json.dumps(manifest))


def test_digest_check_refuses_a_non_string_recorded_sha(tmp_path):
    wheel = _wheel(tmp_path, "released")
    _rewrite_manifest_sha(wheel.parent.parent, 12345)
    with pytest.raises(rollout.RolloutError, match="digest mismatch"):
        rollout._retained_artifact(_project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")


def test_digest_check_refuses_a_non_hex_recorded_sha(tmp_path):
    wheel = _wheel(tmp_path, "released")
    _rewrite_manifest_sha(wheel.parent.parent, "z" * 64)
    with pytest.raises(rollout.RolloutError, match="digest mismatch"):
        rollout._retained_artifact(_project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")


def test_digest_check_refuses_a_mismatched_recorded_sha(tmp_path):
    wheel = _wheel(tmp_path, "released")
    _rewrite_manifest_sha(wheel.parent.parent, "0" * 64)
    with pytest.raises(rollout.RolloutError, match="digest mismatch"):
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
    """A stand-in for the shipped cockpit installer.

    `_install_local` refuses before doing anything unless the installer source carries the
    contract's `base=` and `venv_prefix=` lines EXACTLY once each (it rewrites both to point at
    the staged bytes), so a bare `exit 0` script never reaches the code under test.
    """
    (tmp_path / "venv" / "bin").mkdir(parents=True, exist_ok=True)
    installer = tmp_path / "install.sh"
    installer.write_text(
        "#!/bin/sh\n"
        f"{rollout.INSTALLER_BASE_LINE}\n"
        f"{rollout.INSTALLER_VENV_LINE}\n"
        "exit 0\n"
    )
    installer.chmod(0o755)
    return installer


def _stub_installer(monkeypatch, installer: Path) -> None:
    monkeypatch.setattr(rollout, "_resolve_installer", lambda: installer)


def _stub_versions(monkeypatch, *versions):
    """Return `versions` one at a time from each `_installed_version` call.

    `_install_local` probes twice: once BEFORE the install (to short-circuit "already current")
    and once AFTER (to verify). A single fixed return value cannot express the stale-then-stale
    sequence that reaches the verification message, so this pops per call and holds the last.
    """
    pending = list(versions)

    def probe(*_args):
        return pending.pop(0) if len(pending) > 1 else pending[0]

    monkeypatch.setattr(rollout, "_installed_version", probe)


@pytest.mark.parametrize("actual", ["1.0.0", "0.0.9"])
def test_installed_version_message_names_the_actual_version(tmp_path, monkeypatch, actual):
    installer = _installer(tmp_path)
    _stub_installer(monkeypatch, installer)
    wheel = _wheel(tmp_path, "released")
    project = _project(tmp_path, "released")
    # First probe sees a stale version (so the install proceeds), second probe reports `actual`.
    _stub_versions(monkeypatch, "0.0.0", actual)
    with pytest.raises(rollout.LocalInstallError) as caught:
        rollout._install_local(str(tmp_path / "venv"), project, rollout._retained_artifact(
            project, [wheel.parent.parent], "demo-v1.2.3", "released"))
    assert f"installed version {actual} " in str(caught.value), (
        f"the message must name the ACTUAL installed version {actual!r}; got {caught.value}"
    )


def test_installed_version_message_renders_absent_for_an_empty_version(tmp_path, monkeypatch):
    installer = _installer(tmp_path)
    _stub_installer(monkeypatch, installer)
    wheel = _wheel(tmp_path, "released")
    project = _project(tmp_path, "released")
    _stub_versions(monkeypatch, "0.0.0", "")
    with pytest.raises(rollout.LocalInstallError) as caught:
        rollout._install_local(str(tmp_path / "venv"), project, rollout._retained_artifact(
            project, [wheel.parent.parent], "demo-v1.2.3", "released"))
    assert "installed version <absent> " in str(caught.value), (
        f"an empty installed version must render as <absent>; got {caught.value}"
    )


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
    target = tmp_path / "evidence.json"
    rollout._write_evidence(target, {"zulu": 1, "alpha": 2, "mike": 3, "yankee": 4})
    text = target.read_text()
    written_keys = [line.split('"')[1] for line in text.splitlines() if line.strip().startswith('"')]
    assert written_keys == ["alpha", "mike", "yankee", "zulu"], (
        f"evidence key order on disk must be sorted, got {written_keys}"
    )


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
    # tmp_path/demo/wheels/demo-v1.2.3 -> name="demo-v1.2.3" (A true), parent="wheels" (B false),
    # parent.parent="demo" (C true).
    coordinate_outside_artifacts = tmp_path / "demo" / "wheels" / "demo-v1.2.3"
    coordinate_outside_artifacts.mkdir(parents=True)
    with pytest.raises(rollout.RolloutError, match="expected one retained artifact root"):
        rollout._retained_artifact(_project(tmp_path, "released"), [coordinate_outside_artifacts], "demo-v1.2.3", "released")


# ---------------------------------------------------------------------------
# rollout.py:169  python:boolop-swap  Or->And   (shard 6)
#
# `if not python.is_file() or not os.access(python, os.X_OK)` -> `and`, so the guard
# only fires when the path is BOTH not-a-file AND not-executable. A path that IS a
# regular file but NOT executable is exactly that case: original refuses, mutant
# proceeds and fails later with a different error (or not at all).
# ---------------------------------------------------------------------------

def test_installed_version_refuses_a_non_executable_python(tmp_path):
    python = tmp_path / "venv" / "bin" / "python"
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text("#!/bin/sh\n")
    python.chmod(0o644)
    with pytest.raises(rollout.LocalInstallError, match="no executable Python"):
        rollout._installed_version(tmp_path / "venv", "demo")


# ---------------------------------------------------------------------------
# rollout.py:209  python:boolop-swap  Or->And   (shard 3)
#
# `str(getattr(project, "scm_dist", None) or project.name)` -> `and`. A project with
# scm_dist unset has getattr(...) == None (falsy), so the original falls back to the
# project NAME; the mutant yields str(None) == "None" and later names the wrong
# distribution. Pin the DISTRIBUTION actually used, by observing the message.
# ---------------------------------------------------------------------------

def test_install_local_distribution_falls_back_to_the_name_when_scm_dist_is_unset(tmp_path, monkeypatch):
    installer = _installer(tmp_path)
    _stub_installer(monkeypatch, installer)
    # A retained wheel whose distribution is NOT the project name, so the expected-name check is
    # the term that decides. The project deliberately has NO `scm_dist` attribute: `getattr(...,
    # None)` is falsy, so the original falls back to `project.name` and the check passes; the
    # mutant yields str(None) == "None" and the expected name becomes "None-1.2.3-...".
    wheel = _wheel(tmp_path, "released")  # demo-1.2.3-py3-none-any.whl
    project = SimpleNamespace(name="alpha")  # deliberately NO scm_dist attribute
    # The retained wheel is named "demo-...", so it does NOT match the project name "alpha".
    # Original: getattr(scm_dist) is None (falsy) -> falls back to "alpha" -> expected name
    #   "alpha-1.2.3-py3-none-any.whl" != "demo-1.2.3-py3-none-any.whl" -> REFUSES, naming alpha.
    # Mutant:   `or` -> `and` yields None -> str(None) == "None" -> message names "None" instead,
    #   which is NOT the configured distribution and is the observable difference.
    _stub_versions(monkeypatch, "0.0.1", "1.2.3")
    retained = rollout._retained_artifact(
        _project(tmp_path, "released"), [wheel.parent.parent], "demo-v1.2.3", "released")
    with pytest.raises(rollout.LocalInstallError) as caught:
        rollout._install_local(str(tmp_path / "venv"), project, retained)
    assert "installer expects alpha-1.2.3-py3-none-any.whl" in str(caught.value), (
        f"the fallback distribution must be the project NAME 'alpha', not str(None); got {caught.value}"
    )


# ---------------------------------------------------------------------------
# rollout.py:265  python:boolop-swap  Or->And   (shard 2)
#
# `if not hook.is_file() or not os.access(hook, os.X_OK)` -> `and`: the hook is
# reported DEGRADED only when it is BOTH not-a-file AND not-executable. A regular
# file that is not executable is the one-term witness. The second half pins a
# missing hook so the `<project>` prefix cannot be dropped from the message.
# ---------------------------------------------------------------------------

def test_hook_is_degraded_when_it_exists_but_is_not_executable(tmp_path):
    hook = tmp_path / "hook.sh"
    hook.write_text("#!/bin/sh\nexit 0\n")
    hook.chmod(0o644)
    project = SimpleNamespace(name="demo")
    wheel = SimpleNamespace(path=tmp_path / "demo.whl", sha256="a" * 64, version="1.2.3", tag="demo-v1.2.3")
    outcome = rollout._invoke_hook(f"dc-rollout:{hook}", project, wheel, "released")
    assert outcome["status"] == "DEGRADED"
    assert outcome["targets"] is None
    assert "demo: hook missing or not executable" in outcome["stderr_tail"], (
        f"a non-executable hook must be DEGRADED, got {outcome}"
    )


def test_hook_argv_carries_the_project_name(tmp_path, monkeypatch):
    hook = tmp_path / "hook.sh"
    hook.write_text("#!/bin/sh\nexit 0\n")
    hook.chmod(0o755)
    project = SimpleNamespace(name="demo")
    # `evidence_path` is required: `_invoke_hook` passes it as `--evidence` (rollout.py:274).
    wheel = SimpleNamespace(
        path=tmp_path / "demo.whl", sha256="a" * 64, version="1.2.3",
        tag="demo-v1.2.3", evidence_path=tmp_path / "evidence.json",
    )
    captured = {}

    def fake_run(argv, **_kwargs):
        captured["argv"] = list(argv)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(rollout.subprocess, "run", fake_run)
    rollout._invoke_hook(f"dc-rollout:{hook}", project, wheel, "released")
    assert "demo" in captured["argv"], f"the hook argv must carry the project name; got {captured['argv']}"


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


# ===========================================================================
# Third wave — the sites the second sweep found still UNPINNED after the pins
# above landed. Same discipline; each mutant was applied in place and measured.
# ===========================================================================

# ---------------------------------------------------------------------------
# rollout.py:112  python:compare-swap  Eq->NotEq   (shard 4; shard 5 mutated the SAME line
#                                                     with boolop-swap And->Or — different mutant)
#
# `elif channel == "released" and coordinate.startswith(f"{name}-v")`:
#   original  `channel == "released"` -> an INTERNAL run never enters this branch
#   mutant    `channel != "released"` -> an INTERNAL run enters it whenever the coordinate
#                                       happens to be release-shaped
# The witness is an internal run whose COORDINATE is release-shaped while the artifact is a
# tarball carrying a DIFFERENT version. Original reads the tarball (`1.2.3`); mutant slices
# `9.9.9` out of a coordinate the internal channel does not own.
#
# Why a tarball and not a wheel: the `.whl` branch at :105 returns before :112 is ever reached,
# so a wheel-shaped fixture makes BOTH polarities identical and the pin proves nothing. A `.tar.xz`
# requires `project.artifacts` to exclude "wheel" (`accepts_wheel` at :83) or the suffix filter
# skips it and `_retained_artifact` refuses for an unrelated reason.
# ---------------------------------------------------------------------------

def _tarball(tmp_path: Path, coordinate: str, dist_version: str) -> Path:
    root = tmp_path / "demo" / "artifacts" / coordinate
    dist = root / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    tarball = dist / f"demo-{dist_version}.tar.xz"
    tarball.write_bytes(b"retained tarball bytes")
    import hashlib
    digest = hashlib.sha256(tarball.read_bytes()).hexdigest()
    manifest = {
        "project": "demo", "source_commit": "a" * 40,
        "artifacts": [{"directory": "dist", "files": [
            {"path": tarball.name, "sha256": digest, "bytes": str(tarball.stat().st_size)},
        ]}],
    }
    (root / "build.json").write_text(json.dumps(manifest))
    return tarball


def _tarball_project(tmp_path: Path):
    project = _project(tmp_path, "internal")
    project.artifacts = ("tarball",)  # so accepts_wheel is False and the .tar.xz is collected
    return project


def test_internal_channel_reads_the_tarball_not_a_release_shaped_coordinate(tmp_path):
    tarball = _tarball(tmp_path, "demo-v9.9.9", "1.2.3")
    retained = rollout._retained_artifact(
        _tarball_project(tmp_path), [tarball.parent.parent], "demo-v9.9.9", "internal",
    )
    assert retained.version == "1.2.3", (
        "an INTERNAL run must read its version from the artifact; the mutant takes "
        f"'9.9.9' out of a release-shaped coordinate it does not own — got {retained.version!r}"
    )
    assert retained.tag == "demo-v1.2.3"


# ---------------------------------------------------------------------------
# rollout.py:162  python:boolop-swap  And->Or   (shard 4)
#
# `A and B` -> `A or B` on `parent.name in {"cmru-release"} and parent.parent.parent.name == name`.
# An earlier attempted pin failed because its "sibling project" negative falsified BOTH terms in
# both polarities: for `other/cmru-release/<coord>`, `parent.parent.parent` is the ROOT and not the
# project name, so the mutant and the original fell back to the same path.
# The witness must make A TRUE and B FALSE:
#   retained path tmp_path/demo/cmru-release/demo-v1.2.3, project name "demo2"
#   A: parent name is "cmru-release"        -> true
#   B: parent.parent.parent.name is "demo"  -> != "demo2" -> false
# Original (and) -> falls through to project_root. Mutant (or) -> returns the retained path.
# project_root is deliberately OUTSIDE the retained tree, so the two answers differ on disk.
# ---------------------------------------------------------------------------

def test_fallback_evidence_does_not_use_a_release_tree_owned_by_another_project(tmp_path):
    project = SimpleNamespace(name="demo2", project_root=tmp_path / "elsewhere")
    retained = tmp_path / "demo" / "cmru-release" / "demo-v1.2.3"
    retained.mkdir(parents=True)
    fallback = tmp_path / "elsewhere" / "evidence" / "cmru-rollout"
    assert rollout._fallback_evidence_path(project, [retained], "demo-v1.2.3").parent == fallback, (
        "a cmru-release tree belonging to a DIFFERENT project must not be used for evidence"
    )


def test_fallback_evidence_uses_a_release_tree_owned_by_this_project(tmp_path):
    """The positive polarity, so the pin above cannot pass on a filter that rejects everything.

    BOTH terms of :162 must hold here: the parent is named "cmru-release" AND
    `parent.parent.parent.name` is the project name. A path one level shallower would put the
    tmp_path root there instead, which is the mis-shaped control that made an earlier attempt
    prove nothing.
    """
    project = SimpleNamespace(name="demo", project_root=tmp_path / "elsewhere")
    # The branch both TESTS and RETURNS `parent.parent.parent`. For that to be a directory named
    # "demo", the candidate must sit two levels below it:
    #   tmp_path/demo/<any>/cmru-release/<coord>   -> grandparent is tmp_path/demo, name "demo"
    # One level shallower (tmp_path/cmru-release/<coord>) puts tmp_path there instead, which is
    # exactly the mis-shaped control that made an earlier attempt prove nothing.
    retained = tmp_path / "demo" / "worktrees" / "cmru-release" / "demo-v1.2.3"
    retained.mkdir(parents=True)
    expected = tmp_path / "demo" / "evidence" / "cmru-rollout"
    assert rollout._fallback_evidence_path(project, [retained], "demo-v1.2.3").parent == expected


# ---------------------------------------------------------------------------
# rollout.py:327  python:compare-swap  Eq->NotEq   (shard 5)
#
# The DEGRADED-FALLBACK evidence writer: `"tag": coordinate if channel == "released" else None`.
# This is a DIFFERENT writer from :338 — :338 is the happy-path evidence dict, and its pins never
# reach this one. The run is made DEGRADED by a torn retained artifact (a manifest digest that no
# longer matches), which makes `_retained_artifact` raise before any hook is considered.
# The fallback path resolves to the retained root's tree (its parent chain names this project), so
# the written file's own location is the project tree — writable, and the coordinate matches.
# ---------------------------------------------------------------------------

def _degraded_run(tmp_path: Path, channel: str):
    wheel = _wheel(tmp_path, channel)
    _rewrite_manifest_sha(wheel.parent.parent, "0" * 64)  # digest mismatch -> DEGRADED
    coordinate = "demo-v1.2.3" if channel == "released" else "build-1"
    project = _project(tmp_path, channel)
    # A remote entry is required or `run_post_transaction` skips the project entirely; it is never
    # invoked here, because the DEGRADED happens while reading the retained artifact.
    project.remote_rollout = {"after_release" if channel == "released" else "after_build": ("dc-rollout:/never-invoked",)}
    return rollout.run_post_transaction(
        {"demo": project}, ["demo"], [wheel.parent.parent],
        {"demo": coordinate}, channel=channel, commit="a" * 40,
    )


def test_degraded_fallback_records_the_tag_only_for_the_released_channel(tmp_path):
    released = _degraded_run(tmp_path / "r", "released")
    assert released[0]["status"] == "DEGRADED", released[0]
    written = json.loads(Path(released[0]["evidence"]).read_text())
    assert written["tag"] == "demo-v1.2.3", (
        f"a DEGRADED released run must still record its coordinate as the tag; got {written['tag']!r}"
    )


def test_degraded_fallback_records_no_tag_for_the_internal_channel(tmp_path):
    internal = _degraded_run(tmp_path / "i", "internal")
    assert internal[0]["status"] == "DEGRADED", internal[0]
    written = json.loads(Path(internal[0]["evidence"]).read_text())
    assert written["tag"] is None, (
        f"a DEGRADED internal run has no tag; the mutant records the coordinate, got {written['tag']!r}"
    )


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


# ===========================================================================
# transaction.py — the two `>` guards around the scope-token hash substitution.
#
# A single test cannot distinguish both, because only ONE of them is reached depending on the
# widths involved: :732 decides whether to hash, and :738 decides whether to raise on the
# result. Each pin therefore constructs its own equality AT `scope_limit`.
#
# `_MAX_FS_COMPONENT_BYTES` is lowered so that boundary is reachable at all. At its real value
# (255) `scope_limit` lands in the 180s, far above any scope a caller can sanely pass — which is
# exactly why nothing covered these guards before, and why the campaign found them.
#
# The branch is built DIRECTLY from `_new_transaction_branch` with the timestamp frozen. Going
# through `create_workspace` would validate a base commit first and never reach the naming code;
# the branch STRING is the whole subject here.
# ===========================================================================

_IDENTITY = "a1b2c3"


def _frozen_branch(monkeypatch):
    """Freeze the timestamp so `scope_limit` is a fixed number the test can aim at exactly."""
    import datetime as _datetime

    class FrozenDatetime:
        @staticmethod
        def now(_tz):
            return _datetime.datetime(2026, 12, 16, 0, 0, 0, tzinfo=_datetime.timezone.utc)

    monkeypatch.setattr(transaction, "datetime", FrozenDatetime)
    return lambda scope: transaction._new_transaction_branch("release", scope, identity=_IDENTITY)


def _scope_limit(max_component_bytes: int) -> int:
    """Recompute the cap `_new_transaction_branch` will derive, so the test can aim at it."""
    head = "cmru-release-20261216_000000-"
    tail = f"-{_IDENTITY}"
    sidecar = f"20261216_000000--{_IDENTITY}{transaction._LONGEST_SCOPE_SIDECAR_SUFFIX}"
    return min(
        max_component_bytes - len(head + tail),
        max_component_bytes - len(sidecar),
    )


def test_literal_scope_token_exactly_at_the_limit_is_kept_without_hashing(monkeypatch):
    """:732 compare-swap Gt->GtE — an equality must NOT be hashed away.

    With `_MAX_FS_COMPONENT_BYTES = 100` the cap here is 54, so a 54-character token sits exactly
    on the boundary. The original keeps it verbatim; the mutant (`>=`) replaces a perfectly legal
    readable scope with a count-and-digest token, losing the project names the docstring promises
    stay readable in the branch.
    """
    max_bytes = 100
    monkeypatch.setattr(transaction, "_MAX_FS_COMPONENT_BYTES", max_bytes)
    branch_of = _frozen_branch(monkeypatch)
    limit = _scope_limit(max_bytes)
    assert limit == 54, f"test setup drifted: expected the cap at 54, computed {limit}"

    at_limit = "p" * limit
    branch = branch_of(at_limit)

    assert branch == f"cmru-release-20261216_000000-{at_limit}-{_IDENTITY}", (
        f"a scope token exactly at the limit ({limit}) must be kept literally, got {branch!r}"
    )
    assert len(branch.encode("ascii")) <= max_bytes


def test_substituted_scope_token_exactly_at_the_limit_is_accepted(monkeypatch):
    """:738 compare-swap Gt->GtE — the substituted token fitting exactly must NOT raise.

    With `_MAX_FS_COMPONENT_BYTES = 69` the cap is 23, which is exactly the width of the
    substituted form (`"1-projects-"` + a 12-hex digest). So a scope one character over the limit
    collapses to a token of precisely `scope_limit`, and the second guard is the only thing that
    decides whether that legal branch name is accepted or thrown away.
    """
    max_bytes = 69
    monkeypatch.setattr(transaction, "_MAX_FS_COMPONENT_BYTES", max_bytes)
    branch_of = _frozen_branch(monkeypatch)
    limit = _scope_limit(max_bytes)
    collapsed_width = len("1-projects-" + "a" * 12)
    assert limit == collapsed_width == 23, (
        f"test setup drifted: cap {limit} must equal the substituted width {collapsed_width} "
        "so the equality boundary is the deciding case"
    )

    oversized = "p" * (limit + 1)
    branch = branch_of(oversized)
    digest = __import__("hashlib").sha256(oversized.encode("utf-8")).hexdigest()[:12]

    assert branch == f"cmru-release-20261216_000000-1-projects-{digest}-{_IDENTITY}", (
        f"a substituted token exactly at the limit must be accepted, got {branch!r}"
    )
