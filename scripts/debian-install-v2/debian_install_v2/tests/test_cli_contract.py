from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from cli_extended import assert_cli_contract, make_invoker

from debian_install_v2.bootstrap import IDENTITY, build_cli, main
from debian_install_v2.config import SUPPORTED_SCHEMA_VERSIONS
from debian_install_v2.installer import InstallerError

PROJECT = Path(__file__).resolve().parents[2]
ENTRYPOINT = PROJECT / "debian-install-v2.py"
VERSION = (PROJECT / "VERSION").read_text(encoding="utf-8").strip()


def test_identity_version_comes_from_the_version_file_not_a_literal():
    assert (PROJECT / "VERSION").read_text(encoding="utf-8") == f"{VERSION}\n"
    assert (IDENTITY.name, IDENTITY.command, IDENTITY.long_name, IDENTITY.version) == (
        "DEBIAN-INSTALL-V2",
        "debian-install-v2",
        "Debian host installer",
        VERSION,
    )
    assert IDENTITY.version_line == f"debian-install-v2 {VERSION}"
    import debian_install_v2

    assert not hasattr(debian_install_v2, "__version__")


def test_executable_obeys_shared_cli_contract_without_touching_host_or_home(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    invoke = make_invoker(ENTRYPOINT, home=home, cwd=tmp_path, env={"VBPUB_STATE_DIR": None})

    assert_cli_contract(
        invoke,
        IDENTITY,
        tuple(build_cli().command_parsers),
        invalid_invocations={
            "wizard requires output": ("wizard",),
            "install requires config": ("install",),
            "verify has no synthetic dry run": (
                "verify", "--config", "unused.json", "--dry-run"
            ),
            "plan is already read-only": (
                "plan", "--config", "unused.json", "--dry-run"
            ),
        },
        known_verb_errors={
            "wizard requires output": "wizard",
            "install requires config": "install",
            "verify has no synthetic dry run": "verify",
            "plan is already read-only": "plan",
        },
    )
    forced_color = invoke(["--help", "--color"])
    assert forced_color.returncode == 0
    assert "\033[" in forced_color.stdout
    forced_plain = invoke(["--help", "--no-color"])
    assert forced_plain.returncode == 0
    assert "\033[" not in forced_plain.stdout
    assert not (home / ".ssh").exists()
    assert not (home / ".config").exists()


def test_bare_invocation_prints_help_without_running_an_action(capsys):
    assert main([]) == 0
    result = capsys.readouterr()
    assert result.err == ""
    assert result.out.startswith(f"DEBIAN-INSTALL-V2 {VERSION} — Debian host installer\n")
    assert "Prepare settings, review the host plan" in result.out
    assert "status (--config FILE | --config-json JSON)" not in result.out
    assert "show installation status" in result.out
    assert "MODIFICATION" in result.out
    assert "EXPLORATION" in result.out


def test_wizard_help_explains_its_optional_prompt_dependency(capsys):
    assert main(["wizard", "--help"]) == 0
    assert "Questionary" in capsys.readouterr().out


def test_config_source_grammar_and_verb_description_are_library_rendered(capsys):
    app = build_cli()
    status = next(verb for verb in app.catalog.verbs if verb.name == "status")
    flattened_usage = " ".join(app.command_parsers["status"].format_usage().split())

    assert status.synopsis is None
    assert status.description == (
        "show persisted installation status, recorded steps, and paths to recent logs"
    )
    assert status.summary_description == "show installation status"
    assert status.display_synopsis == "(--config FILE | --config-json JSON)"
    catalog = app.parser.format_help()
    assert "status (--config FILE | --config-json JSON)" not in catalog
    assert "show installation status" in catalog
    assert status.description not in catalog
    assert "(--config FILE | --config-json JSON)" in flattened_usage
    assert "[--config FILE] [--config-json JSON]" not in flattened_usage


def test_plan_cli_resolves_a_disk_size_without_host_inspection(capsys):
    config = {
        "partitioning": {"root": 160, "data": {"kind": "partitions", "volumes": [
            {"fs": "btrfs", "mount": "/srv/cow", "label": "MDT_COW"},
        ]}},
        "swap_policy": "on",
        "swap_disk_total_gb": 16,
        "swap_partition_count": 4,
    }
    result = main([
        "plan", "--config-json", json.dumps(config), "--disk-size", "512GiB", "--ram-gib", "8",
        "--root-start-sector", "2500608", "--root-number", "3",
    ])
    assert result == 0
    output = capsys.readouterr().out
    assert "Resolved plan table (GiB):" in output
    assert "  3  root" in output and "1.19" in output
    assert "  4  data" in output
    assert "MDT_COW" in output and "swap" in output and "iobench-raw" not in output


def test_plan_on_a_btrfs_root_reports_the_geometry_refusal_not_a_bad_config(monkeypatch, capsys):
    """A btrfs plan needs the live table, so the refusal IS the answer.

    It must not be dressed up as "the resolved table is unavailable": that
    would read as a broken config and prescribe the wrong repair. No invented
    table may be printed in its place either (that was the B1 defect).
    """
    from cli_extended import CliFailure
    from debian_install_v2 import bootstrap

    class RefusingInstaller:
        actions = SimpleNamespace(dry_run=True)

        def show_plan(self):
            raise InstallerError(
                "btrfs_plan_requires_real_geometry: a btrfs root plan needs the live disk "
                "geometry, which a dry run does not have; run the plan against the host"
            )

        def _disk_facts(self):
            raise AssertionError("no fallback table may be invented")

    monkeypatch.setattr(bootstrap, "_make_installer", lambda *_a, **_k: RefusingInstaller())
    runtime = SimpleNamespace(
        output=SimpleNamespace(primary=lambda *_a: None, info=lambda *_a: None, warn=lambda *_a: None),
        json_mode=False,
    )

    with pytest.raises(CliFailure) as refusal:
        bootstrap._plan(SimpleNamespace(disk_size=None), runtime)

    assert refusal.value.exit_code == 2
    assert "btrfs_plan_requires_real_geometry" in str(refusal.value)
    assert "Run `plan` against the host itself" in str(refusal.value)
    assert "Resolved plan table" not in str(refusal.value)


def test_plan_refusal_shows_the_resolvable_gib_table(capsys):
    config = {
        "partitioning": {"root": 5, "data": {
            "kind": "partitions", "volumes": [
                {"fs": "btrfs", "mount": "/srv/cow", "label": "MDT_COW"},
            ],
        }},
        "swap_policy": "off",
        "preserve_root_size_gb": 10,
    }
    result = main(["plan", "--config-json", json.dumps(config), "--disk-size", "512GiB"])
    assert result == 2
    output = capsys.readouterr().err
    assert "below the minimum" in output
    assert "Resolved plan table (GiB):" in output and "MDT_COW" in output

    assert main(["status"]) == 2
    refusal = capsys.readouterr().err
    assert "one of the arguments --config --config-json is required" in refusal
    assert refusal.startswith("[ERROR]")
    assert f"\n\nDEBIAN-INSTALL-V2 {VERSION} — Debian host installer\n\nusage:" in refusal
    assert "\n\nusage:" in refusal

    assert main(["status", "--help"]) == 0
    help_text = capsys.readouterr().out
    assert (
        "\n\nshow persisted installation status, recorded steps, and paths to recent logs"
        "\n\nExamples:" in help_text
    )


def test_wizard_dispatch_treats_omitted_from_config_as_none(monkeypatch, tmp_path):
    import debian_install_v2.wizard as wizard_module

    observed = []
    monkeypatch.setattr(
        wizard_module,
        "run_configuration_wizard",
        lambda **kwargs: observed.append(kwargs) or 0,
    )

    assert main(["wizard", "--output", str(tmp_path / "install.json")]) == 0
    assert len(observed) == 1
    assert observed[0]["from_config"] is None


def test_missing_optional_wizard_dependency_is_a_helpful_cli_error(
    monkeypatch, capsys, tmp_path
):
    from cli_extended import CliOutput

    monkeypatch.setattr(CliOutput, "is_interactive", property(lambda self: True))
    monkeypatch.setitem(sys.modules, "questionary", None)

    result = main(["wizard", "--output", str(tmp_path / "install.json")])
    output = capsys.readouterr()

    assert result == 2
    assert "cannot load its optional Questionary" in output.err
    assert "pip install -r" in output.err
    assert "Traceback" not in output.err


def test_wizard_prompt_cancel_is_reported_as_normal_cli_cancellation(
    monkeypatch, capsys, tmp_path
):
    from cli_extended import CliOutput

    monkeypatch.setattr(CliOutput, "is_interactive", property(lambda self: True))
    questionary = ModuleType("questionary")
    questionary.checkbox = lambda *args, **kwargs: SimpleNamespace(
        ask=lambda **ask_kwargs: None
    )
    monkeypatch.setitem(sys.modules, "questionary", questionary)

    result = main(["wizard", "--output", str(tmp_path / "install.json")])
    output = capsys.readouterr()

    assert result == 130
    assert "[INFO] Cancelled." in output.err
    assert "[ERROR]" not in output.err
    assert "Traceback" not in output.err
    assert not (tmp_path / "install.json").exists()


def test_registered_verbs_are_findable_in_user_docs():
    docs = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (
            PROJECT / "README.md",
            PROJECT / "docs" / "CONSUMERS.md",
            PROJECT / "docs" / "DESIGN-GUIDE.md",
        )
    )
    for verb in build_cli().command_parsers:
        assert f" {verb}" in docs or f"`{verb}`" in docs, verb


def test_documented_config_examples_parse_with_the_shipped_loader():
    from debian_install_v2.config import load_config

    for path in (
        PROJECT / "README.md",
        PROJECT / "docs" / "CONSUMERS.md",
        PROJECT / "docs" / "DESIGN-GUIDE.md",
    ):
        source = path.read_text(encoding="utf-8")
        for example in re.findall(r"```json\s*\n(.*?)\n```", source, re.DOTALL):
            config = load_config(raw_json=example)
            assert config.schema_version in SUPPORTED_SCHEMA_VERSIONS
        for inline_example in re.findall(
            r"--config-json\s+\\\n\s+'([^']+)'", source
        ):
            config = load_config(raw_json=inline_example)
            assert config.schema_version in SUPPORTED_SCHEMA_VERSIONS


def slug(heading: str) -> str:
    """GitHub's heading anchor: lowercase, drop punctuation, each space becomes a hyphen."""
    value = heading.lower().strip()
    value = re.sub(r"[^\w\- ]", "", value)
    return value.replace(" ", "-")


@pytest.mark.parametrize(
    ("heading", "anchor"),
    [
        ("`vm.swappiness` — why low on these hosts", "vmswappiness--why-low-on-these-hosts"),
        ("Disk / swap", "disk--swap"),
        ("Plain heading", "plain-heading"),
    ],
)
def test_slug_follows_github_anchor_rules(heading, anchor):
    assert slug(heading) == anchor


def test_user_guide_relative_links_and_anchors_resolve():
    docs = (
        PROJECT / "README.md",
        PROJECT / "docs" / "CONSUMERS.md",
        PROJECT / "docs" / "DESIGN-GUIDE.md",
        PROJECT / "debian_install_v2" / "README.md",
    )

    for source_path in docs:
        source = source_path.read_text(encoding="utf-8")
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", source):
            if target.startswith(("https://", "http://", "mailto:")):
                continue
            target_path, separator, fragment = target.partition("#")
            resolved = (source_path.parent / target_path).resolve() if target_path else source_path
            assert resolved.is_file(), f"{source_path}: broken link target {target!r}"
            if separator and fragment:
                target_text = resolved.read_text(encoding="utf-8")
                anchors = {
                    slug(match.group(1))
                    for match in re.finditer(r"(?m)^#{1,6}\s+(.+?)\s*#*\s*$", target_text)
                }
                assert fragment in anchors, f"{source_path}: broken anchor {target!r}"
