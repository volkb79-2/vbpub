"""KI-250: a GitHub Release wheel is a resolved, recorded and drift-checkable fact.

The pin used to have exactly one home: the text of a Dockerfile ARG. A resolver that
could not record a wheel could not notice that the image an operator deployed disagreed
with it, which is how a stale tester-unified image carried cli-extended 0.8.0 beside a
correct 0.8.1 Dockerfile for ten days.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import version_registry as registry
from cmru import versions
from cmru.config import load_forge_config
from cmru.version_config import parse_versions_section

RESOLVED_AT = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
REPOSITORY = "volkb79-2/vbpub"
ASSET = "cli_extended-0.8.1-py3-none-any.whl"
TAG = "cli-extended-v0.8.1"
WHEEL = b"pretend wheel bytes"
SHA256 = hashlib.sha256(WHEEL).hexdigest()
URL = f"https://github.com/{REPOSITORY}/releases/download/{TAG}/{ASSET}"
LABEL = "org.vbpub.cli-extended.wheel-sha256"
SOURCE = {
    "repository": REPOSITORY,
    "release_tag": "cli-extended-v{version}",
    "asset": "cli_extended-{version}-py3-none-any.whl",
    "internal": True,
}

RESOLVED_TARGET = f'''
[versions.targets."github-release.wheel"]
mode = "single"
constraint = ">=0.8.0,<0.9.0"

[versions.targets."github-release.wheel".github-release]
repository = "{REPOSITORY}"
release_tag = "cli-extended-v{{version}}"
asset = "cli_extended-{{version}}-py3-none-any.whl"
internal = true
label = "org.vbpub.cli-extended.wheel-sha256"

[versions.targets."github-release.wheel".resolved]
version = "0.8.1"
resolved_at = "2026-12-22T00:00:00Z"
age_cutoff = "2026-12-22T00:00:00Z"
age_window_days = 0
internal = true
resolved_regime = "released"

[versions.targets."github-release.wheel".resolved.sources.github-release]
version = "0.8.1"
released_at = "2026-12-18T20:44:10Z"
age_source = "github-release-published-at"
tag = "{TAG}"
asset = "{ASSET}"
url = "{URL}"
sha256 = "{SHA256}"
'''

PROJECT = f'''schema_version = 1

[runtime]
kind = "none"

[project]
id = "demo"
description = "Test project"
prefix = "demo-v"
artifacts = ["wheel"]
template_revision = 4

[project.version]
strategy = "scm"
bump = "conventional"

[project.release]
git_tag = true
build_step = "build"
artifact_dirs = ["dist"]

[steps.run-tests]
quiet = true
commands = [{{ label = "test", argv = ["true"], cwd = "." }}]

[steps.build]
quiet = true
commands = [{{ label = "build", argv = ["true"], cwd = "." }}]

[steps.push]
quiet = true
commands = [{{ label = "push", argv = ["true"], cwd = "." }}]

{RESOLVED_TARGET}
'''

ORCHESTRATION = '''schema_version = 1

[github]
owner = "example"
repo = "example"
owner_type = "user"
token_source = "cmru"

[targets]
host = "github"
registry = ["ghcr.io"]

[orchestration]
project_order = ["demo"]
default_steps = ["run-tests", "build", "push"]
execution_mode = "project-first"

[orchestration.project.demo]
config = "demo/cmru.toml"
depends_on = []

[cleanup]
release_tag_prefixes = ["*"]
keep_release_tags = ["demo-latest"]
ghcr_packages = ["*"]
ghcr_delete_packages = []
'''

def _release(*, tag: str = TAG, published: object = "2026-12-18T20:44:10Z",
             asset_name: str = ASSET, asset_url: str = URL,
             with_sidecar: bool = True, asset_digest: object = None,
             size: object = None) -> dict:
    """ONE release listing entry. Keyword-only and closed on purpose: a misspelled
    or misplaced keyword must be a TypeError here, not a silently ignored extra field."""
    assets: list[dict] = [{
        "name": asset_name,
        "browser_download_url": asset_url,
        "state": "uploaded",
        "size": len(WHEEL) if size is None else size,
        **({"digest": asset_digest} if asset_digest is not None else {}),
    }]
    if with_sidecar:
        assets.append({
            "name": asset_name + ".sha256",
            "browser_download_url": f"https://github.com/{REPOSITORY}/releases/download/{tag}/{asset_name}.sha256",
            "state": "uploaded",
        })
    return {
        "tag_name": tag, "published_at": published, "draft": False,
        "prerelease": False, "assets": assets,
    }


def _transport(releases: list[dict], *, sidecar: object = None, wheel: bytes = WHEEL):
    """A fake registry transport: the release listing, one sidecar, one wheel."""
    calls: list[str] = []

    def request(url: str, headers: object = None):
        calls.append(url)
        if "/releases?" in url:
            return json.dumps(releases).encode("utf-8"), {}
        if url.endswith(".sha256"):
            body = f"{SHA256}  {ASSET}\n" if sidecar is None else sidecar
            return (body if isinstance(body, bytes) else str(body).encode("utf-8")), {}
        if url.endswith(".whl"):
            return wheel, {}
        raise AssertionError(f"the resolver requested an unexpected URL: {url}")

    return request, calls


def test_github_release_candidates_verify_the_wheel_against_its_own_sidecar(monkeypatch):
    """The recorded digest is the digest of bytes this process downloaded and checked."""
    request, calls = _transport([_release()])
    monkeypatch.setattr(registry, "_request", request)
    candidates = registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")
    candidate = candidates["0.8.1"]
    assert candidate.version == "0.8.1"
    assert candidate.released_at == datetime(2026, 12, 18, 20, 44, 10, tzinfo=timezone.utc)
    assert candidate.age_source == "github-release-published-at"
    assert candidate.tag == TAG
    assert candidate.asset == ASSET
    assert candidate.url == URL
    assert candidate.sha256 == SHA256
    # A wheel digest is a wheel digest, not an OCI manifest reference.
    assert candidate.digest is None
    # The listing came first, then exactly the sidecar and the wheel of the matching
    # release: a scan that verified every candidate would download every wheel.
    assert calls[0].startswith(f"https://api.github.com/repos/{REPOSITORY}/releases?")
    assert len(calls) == 3


def test_github_release_refuses_any_wheel_that_is_not_what_its_sidecar_states(monkeypatch):
    request, _calls = _transport([_release()], sidecar=f"{'0' * 64}  {ASSET}\n")
    monkeypatch.setattr(registry, "_request", request)
    with pytest.raises(registry.RegistryError, match="does not match its own sidecar"):
        registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")


def test_github_release_requires_the_sidecar_and_a_release_download_url(monkeypatch):
    request, _calls = _transport([_release(with_sidecar=False)])
    monkeypatch.setattr(registry, "_request", request)
    with pytest.raises(registry.RegistryError, match="publishes no asset named"):
        registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")

    request, _calls = _transport([_release(asset_url="https://elsewhere.example/x.whl")])
    monkeypatch.setattr(registry, "_request", request)
    with pytest.raises(registry.RegistryError, match="is not under"):
        registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")

    # The sidecar must NAME the asset it vouches for: a sidecar describing another
    # file vouches for other bytes, so an agreeing digest is not enough. The
    # transport serves this body for the wheel's OWN `.sha256` URL.
    request, _calls = _transport(
        [_release()], sidecar=f"{SHA256}  other-0.8.1-py3-none-any.whl\n",
    )
    monkeypatch.setattr(registry, "_request", request)
    with pytest.raises(registry.RegistryError, match="names"):
        registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")


def test_github_release_refuses_disagreeing_github_metadata_and_empty_listings(monkeypatch):
    """Two statements about the same bytes must agree; no release is not a resolution."""
    request, _calls = _transport([_release(asset_digest="sha256:" + "1" * 64)])
    monkeypatch.setattr(registry, "_request", request)
    with pytest.raises(registry.RegistryError, match="is described as"):
        registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")

    request, _calls = _transport([_release(size=1)])
    monkeypatch.setattr(registry, "_request", request)
    with pytest.raises(registry.RegistryError, match="declares 1 bytes"):
        registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")

    request, _calls = _transport([_release(tag="cli-extended-v0.7.0")])
    monkeypatch.setattr(registry, "_request", request)
    with pytest.raises(registry.RegistryError, match="has no release whose tag matches"):
        registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")

    # A draft is skipped, never resolved: it carries no publication timestamp.
    request, _calls = _transport([{**_release(), "draft": True, "published_at": None}])
    monkeypatch.setattr(registry, "_request", request)
    with pytest.raises(registry.RegistryError, match="has no release whose tag matches"):
        registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")


def test_versions_config_accepts_the_kind_and_names_an_unknown_one():
    target = {"mode": "single", "constraint": ">=0.8.0,<0.9.0", "github-release": SOURCE}
    parsed = parse_versions_section({"targets": {"github-release.wheel": target}}, "root")
    source = parsed["targets"]["github-release.wheel"]["github-release"]
    assert source["asset"] == "cli_extended-{version}-py3-none-any.whl"
    assert source["internal"] is True
    with pytest.raises(ValueError, match="extension"):
        parse_versions_section(
            {"targets": {"demo": {
                "mode": "single", "constraint": "*",
                "extension": {"endpoint": "https://elsewhere.example"},
            }}},
            "root",
        )
    with pytest.raises(ValueError, match="must name a .whl file"):
        parse_versions_section(
            {"targets": {"demo": {
                "mode": "single", "constraint": "*",
                "github-release": {**SOURCE, "asset": "cli_extended-{version}.tar.gz"},
            }}},
            "root",
        )


def test_a_github_release_record_is_a_three_part_fact_and_not_an_oci_digest():
    record = {
        "version": "0.8.1", "resolved_at": "2026-12-22T00:00:00Z",
        "age_cutoff": "2026-12-22T00:00:00Z", "age_window_days": 0,
        "internal": True, "resolved_regime": "released",
        "sources": {"github-release": {
            "version": "0.8.1", "released_at": "2026-12-18T20:44:10Z",
            "age_source": "github-release-published-at", "tag": TAG,
            "asset": ASSET, "url": URL, "sha256": SHA256,
        }},
    }
    target = {"mode": "single", "constraint": "*", "github-release": SOURCE, "resolved": record}
    parsed = parse_versions_section({"targets": {"wheel": target}}, "root")
    assert parsed["targets"]["wheel"]["resolved"]["sources"]["github-release"]["sha256"] == SHA256

    incomplete = {**record, "sources": {"github-release": {
        "version": "0.8.1", "released_at": "2026-12-18T20:44:10Z",
        "age_source": "github-release-published-at", "tag": TAG,
    }}}
    with pytest.raises(ValueError, match="must record asset"):
        parse_versions_section(
            {"targets": {"wheel": {**target, "resolved": incomplete}}}, "root",
        )
    not_a_wheel_digest = {**record, "sources": {"github-release": {
        **record["sources"]["github-release"], "sha256": "sha256:" + SHA256,
    }}}
    with pytest.raises(ValueError, match="64 lowercase hex digits"):
        parse_versions_section(
            {"targets": {"wheel": {**target, "resolved": not_a_wheel_digest}}}, "root",
        )
    # `internal` in the record is the DECLARED fact, so it must have a table that
    # declares it; a pypi-only target cannot claim the zero window by a record.
    unbacked = {**record, "sources": {"pypi": {
        "version": "0.8.1", "released_at": "2026-12-18T20:44:10Z",
        "age_source": "pypi-upload-time",
    }}}
    with pytest.raises(ValueError, match="no source table declaring it internal"):
        parse_versions_section(
            {"targets": {"wheel": {
                "mode": "single", "constraint": "*",
                "pypi": {"name": "demo", "registry": "https://pypi.org"},
                "resolved": unbacked,
            }}},
            "root",
        )


def test_an_internal_wheel_target_derives_its_zero_age_window_and_keeps_the_record(monkeypatch):
    target = {"mode": "single", "constraint": ">=0.8.0,<0.9.0", "github-release": SOURCE}
    assert versions._target_age_window(target, 14) == 0
    assert versions._target_age_window({**target, "age_window_days": 7}, 14) == 7
    candidate = registry.Candidate(
        "0.8.1", datetime(2026, 12, 18, 20, 44, 10, tzinfo=timezone.utc),
        "github-release-published-at", tag=TAG, asset=ASSET, url=URL, sha256=SHA256,
    )
    monkeypatch.setattr(versions, "candidates", lambda *_a, **_k: {"0.8.1": candidate})
    result = versions._resolve_target(
        "github-release.wheel", target, age_window_days=0, resolved_at=RESOLVED_AT,
        owner="demo", resolved_regime="released",
    )
    assert result.version == "0.8.1"
    assert result.internal is True
    assert result.age_window_days == 0
    assert result.resolved_regime == "released"
    state = result.state()
    assert state["internal"] is True
    source = state["sources"]["github-release"]
    assert source == {
        "version": "0.8.1", "released_at": "2026-12-18T20:44:10Z",
        "age_source": "github-release-published-at", "tag": TAG,
        "asset": ASSET, "url": URL, "sha256": SHA256,
    }


def test_the_drift_verb_is_registered_read_only():
    registry_ = versions.versions_cli()
    drift = next(verb for verb in registry_.registered_verbs if verb.name == "drift")
    assert drift.mutating is False
    assert drift.dry_run is False
    assert any(option.flags == ("--image",) for option in drift.options)


def _estate(tmp_path: Path) -> Path:
    project_root = tmp_path / "demo"
    project_root.mkdir(parents=True, exist_ok=True)
    (project_root / "cmru.toml").write_text(PROJECT, encoding="utf-8")
    root_path = tmp_path / "cmru.orchestration.toml"
    root_path.write_text(ORCHESTRATION, encoding="utf-8")
    return root_path


def _fake_docker(monkeypatch, *, returncode: int = 0, stdout: str = "", stderr: str = "") -> list[list[str]]:
    calls: list[list[str]] = []

    def run_process(argv, **_kwargs):
        calls.append(list(argv))
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(versions, "run_process", run_process)
    return calls


def test_drift_reports_a_matching_image_and_a_drifted_one_with_both_values(tmp_path, monkeypatch, capsys):
    forge = load_forge_config(_estate(tmp_path))
    calls = _fake_docker(monkeypatch, stdout=json.dumps({LABEL: SHA256}))
    assert versions._versions_drift(forge, ["demo"], "tester-unified:local") is None
    matched = capsys.readouterr().out
    assert f"MATCH demo/github-release.wheel: tester-unified:local records {LABEL} = {SHA256}" in matched
    # Exactly one `docker image inspect`: no new persistent state, no polling loop.
    assert calls == [[
        "docker", "image", "inspect", "--format", "{{json .Config.Labels}}", "tester-unified:local",
    ]]

    stale = "8df21b7e" + "0" * 56
    calls = _fake_docker(monkeypatch, stdout=json.dumps({LABEL: stale}))
    with pytest.raises(versions.VersionsRefusedError, match="do not match"):
        versions._versions_drift(forge, ["demo"], "tester-unified:stale")
    drifted = capsys.readouterr().out
    assert f"DRIFT demo/github-release.wheel: tester-unified:stale records {LABEL} = {stale}" in drifted
    assert f"resolved {SHA256} (0.8.1)" in drifted

    # An image with no such label is a MISMATCH, never a silent pass.
    _fake_docker(monkeypatch, stdout=json.dumps({}))
    with pytest.raises(versions.VersionsRefusedError, match="do not match"):
        versions._versions_drift(forge, ["demo"], "tester-unified:unlabelled")
    # The DRIFT line spells the missing label `<no label>` (no quotes): an image
    # without the label must not read as a matching one.
    assert "<no label>" in capsys.readouterr().out


def test_drift_refuses_an_unreadable_image_instead_of_reporting_it_clean(tmp_path, monkeypatch, capsys):
    forge = load_forge_config(_estate(tmp_path))
    _fake_docker(monkeypatch, returncode=1, stderr="Error response from daemon: No such image: gone")
    with pytest.raises(versions.VersionsPrerequisiteError, match="No such image"):
        versions._versions_drift(forge, ["demo"], "gone:local")
    assert "MATCH" not in capsys.readouterr().out

    _fake_docker(monkeypatch, stdout="not json")
    with pytest.raises(versions.VersionsPrerequisiteError, match="unparseable labels"):
        versions._versions_drift(forge, ["demo"], "bad:local")


UNVERIFIABLE_TARGETS = f'''
[versions.targets."github-release.no-label"]
mode = "single"
constraint = ">=0.8.0,<0.9.0"

[versions.targets."github-release.no-label".github-release]
repository = "{REPOSITORY}"
release_tag = "cli-extended-v{{version}}"
asset = "cli_extended-{{version}}-py3-none-any.whl"
internal = true

[versions.targets."github-release.no-record"]
mode = "single"
constraint = ">=0.8.0,<0.9.0"

[versions.targets."github-release.no-record".github-release]
repository = "{REPOSITORY}"
release_tag = "cli-extended-v{{version}}"
asset = "cli_extended-{{version}}-py3-none-any.whl"
label = "{LABEL}"
'''


def test_drift_refuses_an_empty_check_rather_than_passing_it(tmp_path, monkeypatch, capsys):
    """Two unverifiable shapes: a target with no `label`, and a target with no record.

    `label` is optional on a `github-release` source (KI-256), so the no-label shape
    is writable and the SKIPPED branch that names it is live. Neither target can be
    checked, so the verb must refuse (exit 2) rather than report an empty check clean.
    """
    root_path = _estate(tmp_path)
    (tmp_path / "demo" / "cmru.toml").write_text(
        PROJECT.split(RESOLVED_TARGET)[0] + UNVERIFIABLE_TARGETS, encoding="utf-8",
    )
    forge = load_forge_config(root_path)
    calls = _fake_docker(monkeypatch, stdout=json.dumps({}))
    with pytest.raises(versions.VersionsError, match="nothing was verified"):
        versions._versions_drift(forge, ["demo"], "tester-unified:local")
    skipped = capsys.readouterr().out
    assert "SKIPPED demo/github-release.no-label" in skipped
    assert "declares no `label`" in skipped
    assert "SKIPPED demo/github-release.no-record" in skipped
    # Not one docker call: an unverifiable selection refuses BEFORE inspecting an image.
    assert calls == []



def _drift_target_block(name: str, label: str, sha: str) -> str:
    tag = "cli-extended-v0.8.1"
    asset = "cli_extended-0.8.1-py3-none-any.whl"
    return f'''
[versions.targets."github-release.{name}"]
mode = "single"
constraint = ">=0.8.0,<0.9.0"

[versions.targets."github-release.{name}".github-release]
repository = "{REPOSITORY}"
release_tag = "cli-extended-v{{version}}"
asset = "cli_extended-{{version}}-py3-none-any.whl"
internal = true
label = "{label}"

[versions.targets."github-release.{name}".resolved]
version = "0.8.1"
resolved_at = "2026-12-22T00:00:00Z"
age_cutoff = "2026-12-22T00:00:00Z"
age_window_days = 0
internal = true
resolved_regime = "released"

[versions.targets."github-release.{name}".resolved.sources.github-release]
version = "0.8.1"
released_at = "2026-12-18T20:44:10Z"
age_source = "github-release-published-at"
tag = "{tag}"
asset = "{asset}"
url = "https://github.com/{REPOSITORY}/releases/download/{tag}/{asset}"
sha256 = "{sha}"
'''


def _selection_estate(tmp_path: Path) -> Path:
    """Three declared github-release targets; only `one`'s label is in the image."""
    root_path = _estate(tmp_path)
    project_text = PROJECT.split(RESOLVED_TARGET)[0] + (
        _drift_target_block("one", LABEL, SHA256)
        + _drift_target_block("two", "org.vbpub.wheel-two.sha256", "b" * 64)
        + _drift_target_block("three", "org.vbpub.wheel-three.sha256", "c" * 64)
    )
    (tmp_path / "demo" / "cmru.toml").write_text(project_text, encoding="utf-8")
    return root_path


def test_drift_target_selection_checks_only_the_requested_matching_target(
    tmp_path, monkeypatch, capsys,
):
    forge = load_forge_config(_selection_estate(tmp_path))
    _fake_docker(monkeypatch, stdout=json.dumps({LABEL: SHA256}))
    assert versions._versions_drift(
        forge, ["demo"], "tester-unified:local", {"github-release.one"},
    ) is None
    output = capsys.readouterr().out
    assert "MATCH demo/github-release.one" in output
    assert "github-release.two" not in output
    assert "github-release.three" not in output
    assert "DRIFT" not in output


def test_drift_target_selection_refuses_only_the_requested_drifted_target(
    tmp_path, monkeypatch, capsys,
):
    forge = load_forge_config(_selection_estate(tmp_path))
    _fake_docker(monkeypatch, stdout=json.dumps({LABEL: SHA256}))
    with pytest.raises(versions.VersionsRefusedError, match="do not match"):
        versions._versions_drift(
            forge, ["demo"], "tester-unified:local", {"github-release.two"},
        )
    output = capsys.readouterr().out
    assert "DRIFT demo/github-release.two" in output
    assert "github-release.one" not in output
    assert "github-release.three" not in output


def test_drift_target_selection_checks_the_union_and_leaves_others_unchecked(
    tmp_path, monkeypatch, capsys,
):
    forge = load_forge_config(_selection_estate(tmp_path))
    _fake_docker(monkeypatch, stdout=json.dumps({LABEL: SHA256}))
    with pytest.raises(versions.VersionsRefusedError, match="do not match"):
        versions._versions_drift(
            forge, ["demo"], "tester-unified:local",
            {"github-release.one", "github-release.two"},
        )
    output = capsys.readouterr().out
    assert "MATCH demo/github-release.one" in output
    assert "DRIFT demo/github-release.two" in output
    assert "github-release.three" not in output


def test_version_template_refuses_a_placeholder_other_than_version():
    target = {
        "mode": "single", "constraint": ">=0.8.0,<0.9.0",
        "github-release": {
            **SOURCE, "asset": "cli_extended-{version}-{arch}.whl",
        },
    }
    with pytest.raises(ValueError, match="supports only the"):
        parse_versions_section({"targets": {"wheel": target}}, "root")


def test_github_release_source_validates_internal_and_label():
    target = {
        "mode": "single", "constraint": ">=0.8.0,<0.9.0",
        "github-release": {**SOURCE, "internal": "true"},
    }
    with pytest.raises(ValueError, match="internal must be a boolean"):
        parse_versions_section({"targets": {"wheel": target}}, "root")

    target = {
        "mode": "single", "constraint": ">=0.8.0,<0.9.0",
        "github-release": {**SOURCE, "label": ".bad label"},
    }
    with pytest.raises(ValueError, match="label must be an image label name"):
        parse_versions_section({"targets": {"wheel": target}}, "root")


def test_partial_github_release_source_omits_repository_and_templates():
    parsed = parse_versions_section(
        {"targets": {"wheel": {"github-release": {"label": LABEL}}}},
        "root", allow_partial=True,
    )
    table = parsed["targets"]["wheel"]["github-release"]
    assert table["label"] == LABEL
    assert "repository" not in table
    assert "release_tag" not in table
    assert "asset" not in table
    # An invalid repository that IS given is still refused in partial mode.
    with pytest.raises(ValueError, match="OWNER/REPOSITORY GitHub name"):
        parse_versions_section(
            {"targets": {"wheel": {"github-release": {"repository": "not-a-repo"}}}},
            "root", allow_partial=True,
        )


def test_github_releases_refuses_a_non_array_listing_and_skips_non_dict_entries(monkeypatch):
    monkeypatch.setattr(registry, "_json", lambda _url, _headers=None: ({}, {}))
    with pytest.raises(registry.RegistryError, match="is not a JSON array"):
        list(registry._github_releases("a/b", {}))

    def fake_page(_url, _headers=None):
        return ["junk", {"tag_name": "kept"}], {}

    monkeypatch.setattr(registry, "_json", fake_page)
    assert list(registry._github_releases("a/b", {})) == [{"tag_name": "kept"}]


def test_github_releases_refuses_a_listing_still_full_at_the_page_cap(monkeypatch):
    monkeypatch.setattr(registry, "MAX_RELEASE_PAGES", 1)

    def full_page(_url, _headers=None):
        return [{"tag_name": f"release-{index}"} for index in range(100)], {}

    monkeypatch.setattr(registry, "_json", full_page)
    with pytest.raises(registry.RegistryError, match="still returns releases after 100"):
        list(registry._github_releases("a/b", {}))


def test_github_asset_and_asset_url_refuse_missing_shapes(monkeypatch):
    with pytest.raises(registry.RegistryError, match="has no asset list"):
        registry._github_asset({}, ASSET, "where")
    with pytest.raises(registry.RegistryError, match="has no asset list"):
        registry._github_asset({"assets": "not-a-list"}, ASSET, "where")

    release = _release()
    release["assets"][0]["browser_download_url"] = None
    request, _calls = _transport([release])
    monkeypatch.setattr(registry, "_request", request)
    with pytest.raises(registry.RegistryError, match="asset has no download URL"):
        registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")


def test_github_sidecar_digest_refuses_non_text_empty_and_bad_digest():
    with pytest.raises(registry.RegistryError, match="is not text"):
        registry._github_sidecar_digest(b"\xff\xfe", ASSET, "where")
    for body in (b"", b"  \n\n"):
        with pytest.raises(registry.RegistryError, match="asset is empty"):
            registry._github_sidecar_digest(body, ASSET, "where")
    for body in (f"XYZ  {ASSET}\n".encode(), f"{'g' * 64}\n".encode()):
        with pytest.raises(registry.RegistryError, match="not a sha256 digest"):
            registry._github_sidecar_digest(body, ASSET, "where")


def test_github_verified_wheel_refuses_an_asset_that_is_not_uploaded(monkeypatch):
    release = _release()
    release["assets"][0]["state"] = "uploading"
    request, _calls = _transport([release])
    monkeypatch.setattr(registry, "_request", request)
    with pytest.raises(registry.RegistryError, match="is not uploaded"):
        registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")


def test_candidates_dispatches_the_github_release_source(monkeypatch):
    request, _calls = _transport([_release()])
    monkeypatch.setattr(registry, "_request", request)
    result = registry.candidates(
        "github-release", SOURCE, ">=0.8.0,<0.9.0", cutoff=None,
    )
    assert result["0.8.1"].sha256 == SHA256


def test_image_labels_refuses_a_docker_binary_that_cannot_be_run(monkeypatch):
    def raiser(_argv, **_kwargs):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(versions, "run_process", raiser)
    with pytest.raises(versions.VersionsPrerequisiteError, match="cannot run `docker image inspect"):
        versions._image_labels("fake:local")


def test_image_labels_treats_null_as_empty_and_refuses_a_non_table(monkeypatch):
    _fake_docker(monkeypatch, stdout="null")
    assert versions._image_labels("img:local") == {}
    _fake_docker(monkeypatch, stdout="[]")
    with pytest.raises(versions.VersionsPrerequisiteError, match="non-table label set"):
        versions._image_labels("img:local")


def test_drift_skips_non_table_and_non_github_release_declarations(monkeypatch, capsys):
    declaration = {
        "github-release": {"label": "org.vbpub.wheel"},
        "resolved": {
            "version": "0.8.1",
            "sources": {"github-release": {"sha256": "a" * 64}},
        },
    }
    forge = SimpleNamespace(projects={"demo": SimpleNamespace(versions={"targets": {
        "bad": "x",
        "oci.wheel": {
            "mode": "single", "constraint": ">=1.0.0,<2.0.0",
            "oci": {"image": "docker.io/library/x", "tag": "{version}"},
        },
        "github-release.wheel": declaration,
    }})})
    monkeypatch.setattr(versions, "_image_labels", lambda _image: {"org.vbpub.wheel": "a" * 64})
    assert versions._versions_drift(forge, ["demo"], "img:tag") is None
    output = capsys.readouterr().out
    assert "MATCH demo/github-release.wheel" in output
    assert "SKIPPED" not in output
