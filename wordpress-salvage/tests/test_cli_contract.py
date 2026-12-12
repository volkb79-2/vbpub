"""Contract tests for the wpsalvage CLI surface.

These assert the *black-box* grammar and exit-code contract the reviewed
surface promised: every verb discoverable, help on stdout with a clean stderr,
usage errors exit 2, retired flags rejected, ``--json`` emitting exactly one
document. They run the real CLI in a subprocess through ``tests/_invoke.py``
(pinned identity), so nothing here depends on the test process's argv handling.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cli_extended import CliIdentity
from cli_extended.testing import invoke_script

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
INVOKE = PROJECT_ROOT / "tests" / "_invoke.py"
IDENTITY = CliIdentity(
    name="wpsalvage", version="0.0.0", long_name="WordPress Salvage", command="wpsalvage"
)

VERBS = ("run", "crawl", "verify", "serve", "inspect-wxr", "export-wxr", "doctor")


@pytest.fixture()
def invoke(tmp_path: Path):
    def run(argv, *, timeout: float = 60):
        return invoke_script(
            INVOKE, list(argv), home=tmp_path / "home", pythonpath=[SRC],
            library_path=True, cwd=tmp_path, timeout=timeout,
        )
    return run


def test_help_starts_with_identity_and_lists_every_verb(invoke):
    result = invoke(["--help"])
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(IDENTITY.headline), result.stdout[:120]
    assert not result.stderr
    for verb in VERBS:
        assert verb in result.stdout, f"{verb} missing from --help"


def test_help_verb_exits_zero_for_every_verb(invoke):
    for verb in VERBS:
        result = invoke(["help", verb])
        assert result.returncode == 0, f"help {verb}: {result.stderr}"
        assert verb in result.stdout


def test_version_prints_the_pinned_version(invoke):
    result = invoke(["version"])
    assert result.returncode == 0, result.stderr
    assert "0.0.0" in result.stdout
    assert not result.stderr


def test_unknown_verb_is_a_usage_error(invoke):
    result = invoke(["frobnicate"])
    assert result.returncode == 2, result.stdout + result.stderr
    assert "frobnicate" in result.stderr


def test_retired_numeric_verbosity_is_rejected(invoke):
    result = invoke(["-v", "doctor"])
    assert result.returncode == 2, result.stdout + result.stderr
    assert "-v" in result.stderr


def test_run_needs_a_url(invoke):
    result = invoke(["run"])
    assert result.returncode == 2
    assert "url" in result.stderr.lower()


def test_non_http_url_is_refused_before_any_network_use(invoke):
    result = invoke(["run", "ftp://example.org"])
    assert result.returncode == 2, result.stdout + result.stderr
    assert "http" in (result.stderr + result.stdout).lower()


def test_json_doctor_is_one_document_on_stdout(invoke):
    result = invoke(["--json", "doctor"])
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    assert document["checks"] and "failed" in document


def test_dry_run_export_wxr_writes_nothing(invoke, tmp_path):
    wxr = PROJECT_ROOT / "tests" / "fixtures" / "mini.xml"
    content = tmp_path / "content"
    result = invoke(["--dry-run", "export-wxr", str(wxr), "--content-dir", str(content)])
    assert result.returncode == 0, result.stdout + result.stderr
    assert not content.exists()
    assert "dry-run" in result.stdout.lower()


def test_verify_without_a_report_is_a_refusal(invoke, tmp_path):
    result = invoke(["verify", "--work-dir", str(tmp_path / "salvage")])
    assert result.returncode == 2, result.stdout + result.stderr
    assert "not found" in (result.stdout + result.stderr)
