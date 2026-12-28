"""The doctrine manifest cannot drift from the wrappers (AGC-42).

Two spellings of one fact are what drift: the manifest's claim about which file is appended
by the wrapper, and the wrapper's own `SCRIPT_DIR/<name>.md`. This test reads BOTH and
refuses any disagreement, in both directions -- an appended file missing from the manifest,
and a manifest entry claiming to be appended that no wrapper appends.

It deliberately does NOT assert that every `*.md` in the directory is a manifest entry: project
records (CHANGES.md, KNOWN_ISSUES_TODO_BACKLOG.md, README.md) are not doctrine. It asserts that
every file a WRAPPER RESOLVES is accounted for, which is the machine-readable half of the ticket.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

import yaml

CONTROLLER = Path(__file__).resolve().parents[1]
MANIFEST = CONTROLLER / "doctrine-manifest.yaml"
WRAPPERS = ("h-pi-job.sh", "h-codex-job.sh", "h-claude-job.sh", "h-claude-review.sh", "codex-review.sh")


def _manifest() -> dict:
    return yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))


def _wrapper_md_files() -> dict[str, set[str]]:
    """{basename: {wrapper, ...}} for every `SCRIPT_DIR/<x>.md` a wrapper resolves."""
    found: dict[str, set[str]] = {}
    for wrapper in WRAPPERS:
        path = CONTROLLER / wrapper
        assert path.is_file(), f"a manifest wrapper is missing: {wrapper}"
        text = path.read_text(encoding="utf-8")
        for name in re.findall(r"SCRIPT_DIR/([A-Za-z0-9_.-]+\.md)", text):
            found.setdefault(name, set()).add(wrapper)
    return found


def test_manifest_parses_and_every_entry_is_a_real_file():
    data = _manifest()
    assert data["schema"] == "agctl-doctrine/1"
    artifacts = data["artifacts"]
    assert artifacts, "the manifest lists no artifacts"
    for entry in artifacts:
        name = entry["name"]
        assert (CONTROLLER / name).is_file(), f"manifest names a file that does not exist: {name}"
        assert entry["delivery"] in ("appended-by-wrapper", "written-by-controller"), entry
        assert entry["workflow_step"], entry


def test_every_file_a_wrapper_resolves_is_in_the_manifest():
    """The direction that catches a NEW doctrine file the wrapper starts appending."""
    manifest_names = {entry["name"] for entry in _manifest()["artifacts"]}
    missing = {name: sorted(where) for name, where in _wrapper_md_files().items() if name not in manifest_names}
    assert not missing, (
        "a wrapper resolves a .md that the doctrine manifest does not list; whoever added it owns "
        f"the manifest entry too: {missing}"
    )


def test_every_entry_claiming_to_be_appended_is_actually_appended():
    """The opposite direction: a manifest entry that lies about how it is delivered."""
    resolved = _wrapper_md_files()
    lying = [
        entry["name"]
        for entry in _manifest()["artifacts"]
        if entry["delivery"] == "appended-by-wrapper" and entry["name"] not in resolved
    ]
    assert not lying, (
        "the manifest says these are appended by a wrapper, but no wrapper resolves them -- so a "
        f"controller would paste them and no wrapper would send them: {lying}"
    )


def test_an_appended_entry_names_the_wrappers_that_really_append_it():
    resolved = _wrapper_md_files()
    for entry in _manifest()["artifacts"]:
        if entry["delivery"] != "appended-by-wrapper":
            assert entry["wrappers"] == [], entry
            continue
        claimed = set(entry["wrappers"])
        actual = resolved[entry["name"]]
        assert claimed <= actual, (
            f"{entry['name']} claims wrappers it is not appended by: claimed {sorted(claimed)} "
            f"but resolved by {sorted(actual)}"
        )


def test_the_implementer_and_review_rule_files_are_the_wrapper_chain():
    """The (mode, role) -> file join the manifest documents, checked against the wrapper text.

    Step 7A: the wrapper composes the paragraph through the packaged blocks
    (`ctl-templates.py` via `lib.sh`'s `controller_rules_text`), and the flat `.md` files
    named here are the no-agctl fallback/rollback that the helper reads when the packaged
    composer is unavailable. Both halves must stay: the fallback names in h-pi-job.sh's
    chain (so a deployed flat tree still resolves its rule file), and the composer call.
    """
    text = (CONTROLLER / "h-pi-job.sh").read_text(encoding="utf-8")
    for expected in ("implementer-prompt-rules.md", "review-prompt-rules.md", "series-review-prompt-rules.md"):
        assert f"$SCRIPT_DIR/{expected}" in text, (
            f"h-pi-job.sh no longer resolves {expected}; the manifest's (mode, role) chain is stale"
        )
    # and the ORDER: series-reviewer must be able to override review, so it comes last.
    i_impl = text.index("implementer-prompt-rules.md")
    i_rev = text.index("review-prompt-rules.md")
    i_series = text.index("series-review-prompt-rules.md")
    assert i_impl < i_rev < i_series, (
        "the selection chain order changed: implementer, then review, then series-reviewer (last wins)"
    )
    # Step 7A: the paragraph is composed through the packaged blocks (lib.sh helper).
    assert 'controller_rules_text "$rules_file" rules_text' in text, (
        "h-pi-job.sh no longer composes its rule paragraph through controller_rules_text; "
        "the packaged-template wiring is gone and only the flat fallback remains"
    )
    lib_text = (CONTROLLER / "lib.sh").read_text(encoding="utf-8")
    assert "ctl-templates.py" in lib_text and "controller_template_helper" in lib_text, (
        "lib.sh no longer routes the rule paragraph through ctl-templates.py"
    )
    for wrapper in ("h-codex-job.sh", "h-claude-job.sh"):
        wrapper_text = (CONTROLLER / wrapper).read_text(encoding="utf-8")
        assert 'controller_rules_text "$rule_file" rules_text' in wrapper_text, (
            f"{wrapper} no longer composes its rule paragraph through controller_rules_text"
        )
