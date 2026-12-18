"""CIU-226 — the defaults-side ``required_hooks`` lockdown (S9.1a).

The defect: a stack's hooks are read from the MERGED config, and S3.3's
``deep_merge`` replaces a list wholesale, so a site override writing
``[<root>.hooks] pre_secrets = []`` silently drops the validator hook the
shipped defaults declare — and nothing reports it, because the check the hook
performs runs INSIDE the hook the override removed.

The decided shape: the DEFAULTS declare, per hook point, hook NAMES no override
may remove; ``ciu check`` refuses a merged config that no longer declares one,
naming the hook and its point; an override may still APPEND.

Three directions, each asserted by RUNNING ``ciu check`` and reading its exit
code and message — never by reading the code:

  1. an override that EMPTIES a required hook list is REFUSED, naming the hook;
  2. an override that APPENDS a hook still works (not refused);
  3. with ``required_hooks`` ABSENT from the defaults, the SAME emptying
     override is NOT refused — so what is proven is the DECLARED rule, not a
     blanket rule.

Every merged stack config these tests check comes from the SHIPPED loader
(``config_model.render_stack``), so the defaults/override merge under test is
the one a real checkout performs.
"""
from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import config_model, deploy  # noqa: E402
from ciu.deploy_pkg.profiles import Profile  # noqa: E402

GLOBAL_CONFIG = {"deploy": {"project_name": "p", "environment_tag": "t"}}
COMPOSE = "services:\n  app:\n    image: busybox\n"
VALIDATOR_HOOK = """\
def run(config, ctx):
    return {}


def validate_config(config, ctx):
    return []
"""


def _check_profile(config: dict | None = None) -> Profile:
    return Profile(
        name=None,
        phase_keys=None,
        config=config if config is not None else {"deploy": dict(GLOBAL_CONFIG["deploy"])},
    )


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text), encoding="utf-8")


def _project(tmp_path: Path, defaults: str, override: str | None) -> tuple[str, dict]:
    """Write real defaults + override templates, then render with the shipped loader."""
    rel = "applications/app"
    stack_dir = tmp_path / rel
    _write(stack_dir / "ciu.defaults.toml.j2", defaults)
    if override is not None:
        _write(stack_dir / "ciu.toml.j2", override)
    _write(stack_dir / "ciu.compose.yml.j2", COMPOSE)
    _write(stack_dir / "hooks" / "validate.py", VALIDATOR_HOOK)
    _write(stack_dir / "hooks" / "extra.py", VALIDATOR_HOOK)
    rendered = config_model.render_stack(
        stack_dir, GLOBAL_CONFIG, preserve_state=False, write_rendered=False
    )
    return rel, rendered


def _check(tmp_path: Path, rel: str, rendered: dict, capsys) -> tuple[int, dict]:
    rc = deploy.action_check(
        tmp_path,
        _check_profile(),
        [{"path": rel}],
        {rel: rendered},
        json_output=True,
    )
    return rc, json.loads(capsys.readouterr().out)


def _stage(doc: dict, name: str) -> dict:
    return next(entry for entry in doc["stages"] if entry["stage"] == name)


DEFAULTS_WITH_REQUIRED = """\
[app_stack.hooks]
pre_secrets = ["hooks/validate.py"]

[app_stack.required_hooks]
pre_secrets = ["hooks/validate.py"]
"""

DEFAULTS_WITHOUT_REQUIRED = """\
[app_stack.hooks]
pre_secrets = ["hooks/validate.py"]
"""

EMPTYING_OVERRIDE = """\
[app_stack.hooks]
pre_secrets = []
"""

APPENDING_OVERRIDE = """\
[app_stack.hooks]
pre_secrets = ["hooks/validate.py", "hooks/extra.py"]
"""


# ---------------------------------------------------------------------------
# Direction 1 — the emptying override is REFUSED, naming hook and point
# ---------------------------------------------------------------------------


def test_emptying_override_is_refused_naming_the_hook_and_point(tmp_path, capsys):
    rel, rendered = _project(tmp_path, DEFAULTS_WITH_REQUIRED, EMPTYING_OVERRIDE)

    # The defect is REAL at this point: the shipped loader replaced the list.
    assert rendered["app_stack"]["hooks"]["pre_secrets"] == []
    assert rendered["app_stack"]["required_hooks"]["pre_secrets"] == ["hooks/validate.py"]

    rc, doc = _check(tmp_path, rel, rendered, capsys)

    assert rc == 2
    stage = _stage(doc, "hooks-required")
    assert stage["status"] == "fail"
    finding = stage["findings"][0]
    assert finding["hook"] == "hooks/validate.py"
    assert finding["stack"] == rel
    assert "'hooks/validate.py'" in finding["message"]
    assert "'pre_secrets'" in finding["message"]
    assert "[S9.1a]" in finding["message"]
    # Nothing else refused: the drop is the ONLY finding.
    failed_stages = [entry["stage"] for entry in doc["stages"] if entry["status"] == "fail"]
    assert failed_stages == ["hooks-required"]


# ---------------------------------------------------------------------------
# Direction 2 — an APPENDING override still works
# ---------------------------------------------------------------------------


def test_override_that_appends_a_hook_is_not_refused(tmp_path, capsys):
    rel, rendered = _project(tmp_path, DEFAULTS_WITH_REQUIRED, APPENDING_OVERRIDE)

    assert rendered["app_stack"]["hooks"]["pre_secrets"] == [
        "hooks/validate.py",
        "hooks/extra.py",
    ]

    rc, doc = _check(tmp_path, rel, rendered, capsys)

    assert rc == 0
    assert doc["status"] == "pass"
    assert _stage(doc, "hooks-required")["findings"] == []


# ---------------------------------------------------------------------------
# Direction 3 — without the declaration the SAME override is NOT refused
# ---------------------------------------------------------------------------


def test_without_required_hooks_the_same_override_is_not_refused(tmp_path, capsys):
    rel, rendered = _project(tmp_path, DEFAULTS_WITHOUT_REQUIRED, EMPTYING_OVERRIDE)

    assert "required_hooks" not in rendered["app_stack"]
    assert rendered["app_stack"]["hooks"]["pre_secrets"] == []

    rc, doc = _check(tmp_path, rel, rendered, capsys)

    assert rc == 0, _stage(doc, "hooks-required")
    assert doc["status"] == "pass"


# ---------------------------------------------------------------------------
# Load-time SHAPE validation — malformed declarations refuse like their
# siblings (`validate_user_tables` / `validate_stack_provisioning`)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "required, fragment",
    [
        ("pre_secrets", "must be a table of hook point -> list of hook names"),
        ({"pre_compose": "hooks/x.py"}, "required_hooks.pre_compose must be a list"),
        ({"whenever": ["h.py"]}, "unknown hook point 'whenever'"),
        ({"pre_secrets": [3]}, "required_hooks.pre_secrets[0] must be a string"),
        ({"pre_secrets": [""]}, "required_hooks.pre_secrets[0] must be a non-empty"),
        ({"pre_secrets": ["a.py", "a.py"]}, "repeats the hook name 'a.py'"),
    ],
)
def test_malformed_required_hooks_is_refused(required, fragment):
    root_table = {"required_hooks": required}
    with pytest.raises(ValueError) as excinfo:
        config_model.validate_required_hooks(root_table)
    message = str(excinfo.value)
    assert "[S9.1a]" in message
    assert fragment in message


def test_malformed_required_hooks_reports_every_violation_in_one_pass():
    root_table = {
        "required_hooks": {
            "whenever": ["h.py"],
            "pre_secrets": "hooks/x.py",
        }
    }
    with pytest.raises(ValueError) as excinfo:
        config_model.validate_required_hooks(root_table)
    message = str(excinfo.value)
    assert "unknown hook point 'whenever'" in message
    assert "required_hooks.pre_secrets must be a list" in message


@pytest.mark.parametrize(
    "root_table",
    [
        {},                                   # absent -> complete no-op
        {"required_hooks": {}},               # empty table -> nothing required
        {"required_hooks": {"pre_secrets": ["hooks/validate.py"]}},  # valid
    ],
)
def test_absent_or_valid_required_hooks_is_accepted(root_table):
    assert config_model.validate_required_hooks(root_table) is None


def test_a_non_table_root_table_is_a_no_op():
    assert config_model.validate_required_hooks([]) is None


def test_a_malformed_required_hooks_land_on_the_shape_stage(tmp_path, capsys):
    """The check reports the SHAPE defect once, on `shape` (its siblings'
    stage), and the `hooks-required` stage reads defensively instead of
    inventing a second finding or raising."""
    rel = "applications/app"
    _write(tmp_path / rel / "ciu.compose.yml.j2", COMPOSE)
    rendered = {
        "app_stack": {
            "hooks": {"pre_secrets": ["hooks/validate.py"]},
            "required_hooks": {"pre_secrets": "hooks/validate.py"},
        }
    }

    rc, doc = _check(tmp_path, rel, rendered, capsys)

    assert rc == 2
    shape = _stage(doc, "shape")
    assert shape["status"] == "fail"
    assert "[S9.1a]" in shape["findings"][0]["message"]
    assert _stage(doc, "hooks-required")["findings"] == []


def test_a_malformed_member_is_skipped_by_the_required_stage(tmp_path, capsys):
    rel = "applications/app"
    _write(tmp_path / rel / "ciu.compose.yml.j2", COMPOSE)
    rendered = {
        "app_stack": {
            "hooks": {"pre_secrets": ["hooks/validate.py"]},
            "required_hooks": {"pre_secrets": ["", 3]},
        }
    }

    rc, doc = _check(tmp_path, rel, rendered, capsys)

    assert rc == 2
    shape_messages = [f["message"] for f in _stage(doc, "shape")["findings"]]
    # One collective finding, exactly as the sibling validators report.
    assert len(shape_messages) == 1
    assert "required_hooks.pre_secrets[0] must be a non-empty" in shape_messages[0]
    assert "required_hooks.pre_secrets[1] must be a string, got int" in shape_messages[0]
    assert _stage(doc, "hooks-required")["findings"] == []


def test_a_non_table_hooks_value_still_refuses_a_missing_required_hook(tmp_path, capsys):
    """A malformed `hooks` value cannot hide a dropped required hook: the
    required stage treats the missing table as declaring nothing."""
    rel = "applications/app"
    _write(tmp_path / rel / "ciu.compose.yml.j2", COMPOSE)
    rendered = {
        "app_stack": {
            "hooks": [],
            "required_hooks": {"pre_secrets": ["hooks/validate.py"]},
        }
    }

    rc, doc = _check(tmp_path, rel, rendered, capsys)

    assert rc == 2
    finding = _stage(doc, "hooks-required")["findings"][0]
    assert finding["hook"] == "hooks/validate.py"
    assert "'pre_secrets'" in finding["message"]


def test_the_required_stage_is_a_no_op_when_the_root_table_is_not_a_table():
    """The stage reads ``merged.get(root_key)`` defensively.

    A stack whose root key is not a table is already refused at stage 2 (S3.5)
    and `continue`d there, so `ciu check` never reaches this stage with such a
    merged config. The guard is therefore pinned here, at its own contract:
    given one anyway it records nothing — no traceback and, above all, no
    invented `hooks-required` finding for hook lists the config does not have.
    """
    report = deploy._CheckReport()
    deploy._check_required_hooks(
        rel="applications/app",
        root_key="app_stack",
        merged={"app_stack": "not-a-table"},
        report=report,
    )
    assert report._stages["hooks-required"]["findings"] == []
