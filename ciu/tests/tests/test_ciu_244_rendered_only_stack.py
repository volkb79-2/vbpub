"""CIU-244 — a RENDERED-ONLY stack directory is named, not discovered later.

The renderer is the first thing every verb that reads a stack goes through, so
the diagnostic lives there: it says which file is GENERATED output, which SOURCE
file is missing, and what to do. The converse (the same directory WITH its
source) renders, so the refusal cannot be a blanket failure of stack renders.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import deploy  # noqa: E402
from ciu.deploy_pkg.profiles import Profile  # noqa: E402

SELECTION = [
    {
        "phase_num": 1,
        "phase_key": "phase_1",
        "path": "applications/web",
        "name": "web",
        "service": {"path": "applications/web", "name": "web", "enabled": True},
    }
]


def _root(tmp_path: Path, *, with_source: bool) -> Path:
    root = tmp_path / "shop"
    stack = root / "applications" / "web"
    stack.mkdir(parents=True)
    # The generated pair: exactly what a converted stack keeps by mistake.
    (stack / deploy.STACK_CONFIG_RENDERED).write_text('[web]\n', encoding="utf-8")
    (stack / "ciu.compose.yml").write_text("services: {}\n", encoding="utf-8")
    if with_source:
        (stack / deploy.STACK_CONFIG_DEFAULTS).write_text(
            '[web]\nname = "web"\n', encoding="utf-8"
        )
    return root


def _render(root: Path) -> dict:
    return deploy.render_selected_stacks(root, Profile(name=None, config={}), SELECTION)


def test_rendered_only_stack_directory_is_named_with_its_missing_source(tmp_path):
    root = _root(tmp_path, with_source=False)

    with pytest.raises(ValueError) as err:
        _render(root)

    text = str(err.value)
    assert "[CIU-244]" in text
    assert "RENDERED-ONLY" in text
    assert "applications/web" in text
    assert deploy.STACK_CONFIG_DEFAULTS in text, "the refusal must name the source file"
    assert deploy.STACK_CONFIG_RENDERED in text, "it must say what it found instead"


def test_the_same_directory_with_its_source_renders(tmp_path):
    root = _root(tmp_path, with_source=True)

    rendered = _render(root)

    assert rendered["applications/web"]["web"]["name"] == "web"


def test_a_directory_with_neither_source_nor_render_keeps_the_plain_missing_template_error(tmp_path):
    """The refusal is specific to a rendered-only directory, not to any empty one."""
    root = tmp_path / "shop"
    stack = root / "applications" / "web"
    stack.mkdir(parents=True)

    with pytest.raises(FileNotFoundError, match=deploy.STACK_CONFIG_DEFAULTS):
        _render(root)
