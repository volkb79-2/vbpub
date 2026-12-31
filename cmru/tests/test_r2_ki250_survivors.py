"""Boundary witnesses for the 22 R2 survivors inside the KI-250 diff.

Each test here is tied to one mutated expression in ``version_config.py``,
``version_registry.py`` or ``versions.py``: reverting the expression to its
mutant form makes the test fail. The 22 candidates are the SURVIVED set of the
KI-250 R2 campaign; L167 carries two mutants and L3606 three, so 19 test
functions cover all 22 sites.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from cmru import version_config
from cmru import version_registry as registry
from cmru import versions
from cmru.version_config import parse_versions_section

SOURCE = {
    "repository": "a/b",
    "release_tag": "cli-extended-v{version}",
    "asset": "cli_ext-{version}-py3-none-any.whl",
}


def _github_target(repository_source, **extra):
    return {
        "targets": {
            "x": {
                "mode": "single",
                "constraint": ">=0.8.0,<0.9.0",
                "github-release": repository_source,
                **extra,
            },
        },
    }


def _resolved_record(**overrides):
    record = {
        "version": "1.0.0",
        "resolved_at": "2026-12-22T00:00:00Z",
        "age_cutoff": "2026-12-22T00:00:00Z",
        "sources": {
            "pypi": {
                "version": "1.0.0",
                "released_at": "2026-12-18T00:00:00Z",
                "age_source": "pypi-upload-time",
            },
        },
        "internal": True,
    }
    record.update(overrides)
    return record


# --- version_config.py -------------------------------------------------------


def test_version_template_rejects_each_malformed_brace_side_alone():
    for tag in ("a{{version}", "{version}}}"):
        with pytest.raises(ValueError, match="malformed placeholders"):
            parse_versions_section(
                _github_target({**SOURCE, "release_tag": tag}), "root",
            )


def test_version_template_refuses_each_plain_name_violation_alone():
    for tag in ("a b-{version}", "a/b-{version}", "a\\b-{version}"):
        with pytest.raises(ValueError, match="plain name"):
            parse_versions_section(
                _github_target({**SOURCE, "release_tag": tag}), "root",
            )


def test_version_template_refuses_a_dotdot_only_name():
    with pytest.raises(ValueError, match="plain name"):
        parse_versions_section(
            _github_target({**SOURCE, "release_tag": "a..b-{version}"}), "root",
        )


def test_github_release_source_without_internal_key_does_not_record_internal():
    for allow_partial in (False, True):
        parsed = parse_versions_section(
            _github_target(dict(SOURCE)), "root", allow_partial=allow_partial,
        )
        table = parsed["targets"]["x"]["github-release"]
        assert "internal" not in table
        assert table.get("internal") is not True


def test_partial_github_release_source_keeps_and_validates_a_given_repository():
    parsed = parse_versions_section(
        {"targets": {"x": {"github-release": {"repository": "a/b"}}}},
        "root", allow_partial=True,
    )
    assert parsed["targets"]["x"]["github-release"]["repository"] == "a/b"
    with pytest.raises(ValueError, match="OWNER/REPOSITORY GitHub name"):
        parse_versions_section(
            {"targets": {"x": {"github-release": {"repository": "a/b/c"}}}},
            "root", allow_partial=True,
        )


def test_github_release_source_validates_a_repository_when_present():
    parsed = parse_versions_section(
        _github_target({**SOURCE, "repository": "a/b"}), "root",
    )
    assert parsed["targets"]["x"]["github-release"]["repository"] == "a/b"
    with pytest.raises(ValueError, match="OWNER/REPOSITORY GitHub name"):
        parse_versions_section(
            _github_target({**SOURCE, "repository": "a/b/c"}), "root",
        )


def test_github_release_repository_refuses_dotdot_segments_and_extra_slashes():
    for repository in ("a/..", "a/b/c"):
        with pytest.raises(ValueError, match="OWNER/REPOSITORY GitHub name"):
            parse_versions_section(
                _github_target({**SOURCE, "repository": repository}), "root",
            )


def test_github_release_source_requires_templates_and_validates_them_partially():
    with pytest.raises(ValueError, match="release_tag"):
        parse_versions_section(
            _github_target({"repository": "a/b"}), "root",
        )
    with pytest.raises(ValueError, match="exactly one"):
        parse_versions_section(
            _github_target({"repository": "a/b", "asset": "no-placeholder.whl"}),
            "root", allow_partial=True,
        )


def test_resolved_validates_target_internal_by_default():
    with pytest.raises(ValueError, match="no source table declaring it internal"):
        version_config._resolved(_resolved_record(), "root.targets.x.resolved")


def test_partial_parse_skips_target_internal_backing_validation():
    parsed = parse_versions_section(
        {"targets": {"x": {"resolved": _resolved_record()}}},
        "root", allow_partial=True,
    )
    assert parsed["targets"]["x"]["resolved"]["internal"] is True


# --- version_registry.py -----------------------------------------------------


def test_github_releases_reads_a_second_page_when_the_first_page_is_full(monkeypatch):
    pages = {
        "page=1": [{"tag_name": f"page-one-{index}"} for index in range(100)],
        "page=2": [{"tag_name": "page-two-release"}],
    }
    requested = []

    def fake_json(url, headers=None):
        requested.append(url)
        for suffix, payload in pages.items():
            if url.endswith(suffix):
                return payload, {}
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(registry, "_json", fake_json)
    entries = list(registry._github_releases("a/b", {}))
    assert len(entries) == 101
    assert entries[-1]["tag_name"] == "page-two-release"
    assert any(url.endswith("page=2") for url in requested)


def test_github_sidecar_digest_accepts_one_field_and_checks_a_named_asset():
    digest = "a" * 64
    assert registry._github_sidecar_digest(
        f"{digest}\n".encode(), "x.whl", "w",
    ) == digest
    assert registry._github_sidecar_digest(
        f"{digest}  x.whl\n".encode(), "x.whl", "w",
    ) == digest
    assert registry._github_sidecar_digest(
        f"{digest} *x.whl\n".encode(), "x.whl", "w",
    ) == digest
    with pytest.raises(registry.RegistryError, match="sidecar names"):
        registry._github_sidecar_digest(
            f"{digest}  other.whl\n".encode(), "x.whl", "w",
        )


def _stub_release_scan(monkeypatch, releases, *, digests=None):
    monkeypatch.setattr(
        registry, "_github_releases", lambda _repository, _source: iter(releases),
    )

    def verified_wheel(release, version, _source, _where):
        tag = release["tag_name"]
        digest = (digests or {}).get(tag, "a" * 64)
        return f"asset-{version}", f"https://example.invalid/{tag}", digest

    monkeypatch.setattr(registry, "_github_verified_wheel", verified_wheel)


def _release_entry(tag, published):
    return {
        "tag_name": tag,
        "published_at": published,
        "draft": False,
        "assets": [],
    }


def test_github_release_scan_stops_at_the_newest_eligible_group(monkeypatch):
    _stub_release_scan(monkeypatch, [
        _release_entry("cli-extended-v0.8.0", "2026-12-18T20:44:10Z"),
        _release_entry("cli-extended-v0.8.1", "2026-12-18T20:44:10Z"),
    ])
    cutoff = datetime(2026, 12, 22, tzinfo=timezone.utc)
    result = registry.github_release_candidates(
        SOURCE, ">=0.8.0,<0.9.0", cutoff=cutoff,
    )
    assert "0.8.1" in result
    assert "0.8.0" not in result


def test_github_release_scan_keeps_the_first_release_on_an_equal_timestamp(monkeypatch):
    first_sha = "1" * 64
    second_sha = "2" * 64
    releases = [
        _release_entry("cli-extended-v0.8.1", "2026-12-18T20:44:10Z"),
        _release_entry("cli-extended-vv0.8.1", "2026-12-18T20:44:10Z"),
    ]
    _stub_release_scan(
        monkeypatch, releases,
        digests={
            "cli-extended-v0.8.1": first_sha,
            "cli-extended-vv0.8.1": second_sha,
        },
    )
    result = registry.github_release_candidates(SOURCE, ">=0.8.0,<0.9.0")
    chosen = result["0.8.1"]
    assert chosen.sha256 == first_sha
    assert chosen.tag == "cli-extended-v0.8.1"


def test_github_release_scan_treats_a_release_at_the_cutoff_as_eligible(monkeypatch):
    cutoff = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    _stub_release_scan(monkeypatch, [
        _release_entry("cli-extended-v0.8.0", "2026-12-18T20:44:10Z"),
        _release_entry("cli-extended-v0.8.1", "2026-12-22T12:00:00Z"),
    ])
    result = registry.github_release_candidates(
        SOURCE, ">=0.8.0,<0.9.0", cutoff=cutoff,
    )
    assert "0.8.1" in result
    assert "0.8.0" not in result


# --- versions.py -------------------------------------------------------------


def test_scan_cutoff_is_not_passed_for_a_single_mode_target_with_two_sources(monkeypatch):
    seen = []

    def fake_candidates(source_type, source, constraint, *scan_args):
        seen.append((source_type, scan_args))
        candidate = registry.Candidate(
            "1.2.3", datetime(2026, 12, 1, tzinfo=timezone.utc), "fixture",
            tag="v1.2.3",
        )
        return {"1.2.3": candidate}

    monkeypatch.setattr(versions, "candidates", fake_candidates)
    target = {
        "mode": "single",
        "constraint": "*",
        "oci": {"image": "ghcr.io/a/app", "tag": "v{version}"},
        "pypi": {"name": "app", "registry": "https://pypi.org"},
    }
    versions._resolve_target(
        "x", target, age_window_days=14,
        resolved_at=datetime(2026, 12, 22, tzinfo=timezone.utc), owner="demo",
    )
    assert seen == [("oci", ()), ("pypi", ())]


def test_image_labels_forwards_the_docker_run_contract(monkeypatch):
    from cmru import process_run

    responses = [
        SimpleNamespace(returncode=0, stdout='{"label": "value"}', stderr=""),
        SimpleNamespace(returncode=1, stdout="", stderr="docker boom"),
    ]

    def fake_run_capture(argv, **kwargs):
        response = responses.pop(0)
        return SimpleNamespace(
            returncode=response.returncode, args=list(argv),
            stdout=response.stdout, stderr=response.stderr,
        )

    monkeypatch.setattr(process_run.procio, "run_capture", fake_run_capture)
    monkeypatch.setattr(
        process_run.subprocess, "run",
        lambda *_args, **_kwargs: pytest.fail(
            "capture=False bypassed the captured process-run seam"
        ),
    )
    original = versions.run_process
    recorded = []

    def recording(argv, **kwargs):
        recorded.append((list(argv), dict(kwargs)))
        return original(argv, **kwargs)

    monkeypatch.setattr(versions, "run_process", recording)

    assert versions._image_labels("img:1") == {"label": "value"}
    _argv, kwargs = recorded[0]
    assert kwargs["text"] is True
    assert kwargs["capture"] is True
    assert kwargs["check"] is False

    with pytest.raises(versions.VersionsPrerequisiteError, match="docker boom"):
        versions._image_labels("img:1")


def test_drift_skips_a_non_string_label_and_reports_no_label(monkeypatch, capsys):
    declaration = {"github-release": {"label": 123}}
    monkeypatch.setattr(
        versions, "_project_local_versions",
        lambda *_args: {"github-release.x": declaration},
    )
    monkeypatch.setattr(
        versions, "_image_labels",
        lambda _image: pytest.fail("an unlabelled target must not inspect an image"),
    )
    with pytest.raises(versions.VersionsError, match="nothing was verified"):
        versions._versions_drift(SimpleNamespace(), ["demo"], "img:1")
    output = capsys.readouterr().out
    assert "SKIPPED demo/github-release.x" in output
    assert "declares no `label`" in output


class _NoAutoFlushStream:
    def __init__(self):
        self.parts = []
        self.flushes = 0

    def write(self, text):
        self.parts.append(text)
        return len(text)

    def flush(self):
        self.flushes += 1


def test_drift_flushes_the_drift_line(monkeypatch):
    declaration = {
        "github-release": {"label": "org.vbpub.wheel"},
        "resolved": {
            "version": "0.8.1",
            "sources": {"github-release": {"sha256": "a" * 64}},
        },
    }
    monkeypatch.setattr(
        versions, "_project_local_versions",
        lambda *_args: {"github-release.x": declaration},
    )
    monkeypatch.setattr(
        versions, "_image_labels", lambda _image: {"org.vbpub.wheel": "b" * 64},
    )
    stream = _NoAutoFlushStream()
    monkeypatch.setattr(sys, "stdout", stream)
    with pytest.raises(versions.VersionsRefusedError):
        versions._versions_drift(SimpleNamespace(), ["demo"], "img:1")
    output = "".join(stream.parts)
    assert "DRIFT demo/github-release.x" in output
    assert stream.flushes >= 1
