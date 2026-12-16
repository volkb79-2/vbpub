"""CIU-250 — `ciu status` seeds from the root's own `ciu.env` like every other verb.

`ciu status` was the one verb that never called `_seed_selected_root_env`, so in
a root whose `ciu.env` is present and complete it rendered the global chain from
AMBIENT environment alone and refused with four "missing" values that were
already on disk — while `ciu check`/`ciu show` worked in the same root. Its
remedy then told the operator to run `ciu env generate`, which would REWRITE a
working root's identity.

Two halves, two witnesses:
- the SEED: `_status` driven through the same `_seed_selected_root_env` seam
  (`resolve`/`exec`/`run` use) in a generated root with a CLEAN shell;
- the REMEDY: `config_model.expand_env_vars_or_fail` distinguishes "a `ciu.env`
  exists but this process did not read it" (a CIU defect) from "no `ciu.env`
  exists" (`ciu env generate` is then correct).

Cross-verb acceptance (adopted from the wp-aio controller): `status`, `env print`
and `env generate` point at each other, so asserting only the entry's own
close-when can go green while unseating a neighbour. All three are asserted here.

The root is a REAL generated root (`_build_repo` renders the shipped test-repo
global chain and runs the generate), never a fake typed into one file: the
witness's subject is the whole render path, so driving it through
`deploy.load_global_config`'s own seams is what makes it one.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import cli, config_model, deploy  # noqa: E402
from tests.test_ciu_render_selection_context import _build_repo  # noqa: E402

# The identity + machine facts `ciu.env` carries and a verb seeds from its
# generated record. A "clean shell" has NONE of them.
CLEAN_SHELL_KEYS = (
    "REPO_ROOT",
    "PHYSICAL_REPO_ROOT",
    "REPO_NAME",
    "INSTANCE_ID",
    "PUBLIC_FQDN",
    "DOCKER_NETWORK_INTERNAL",
    "CONTAINER_UID",
    "CONTAINER_GID",
    "DOCKER_GID",
)


def _clean_shell(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in CLEAN_SHELL_KEYS:
        monkeypatch.delenv(key, raising=False)
    # Prove it: an inherited export would silently satisfy the render and make
    # this witness green for the wrong reason.
    leaked = [key for key in CLEAN_SHELL_KEYS if os.environ.get(key)]
    assert leaked == [], leaked


def _status_with_stub(
    monkeypatch: pytest.MonkeyPatch, root: Path, report: dict | None = None
) -> int:
    """Drive `_status` itself, stubbing only the Docker-facing report action.

    `_status` imports `action_status` from `deploy` AT CALL TIME, so patching the
    module attribute stubs the verb's last step while `_seed_selected_root_env`
    and `load_global_config` stay REAL — that is the seam under test.
    """
    def fake_action_status(repo_root, profile, selection, *, json_output):
        if report is not None:
            report.update(repo_root=repo_root, profile=profile,
                          selection=selection, json_output=json_output)
        return 0

    monkeypatch.setattr(deploy, "action_status", fake_action_status)
    return cli._status(["--root-folder", str(root)])


# ---------------------------------------------------------------------------
# The seed: `ciu status` works with a populated ciu.env and a clean shell
# ---------------------------------------------------------------------------


def test_status_seeds_from_the_roots_own_ciu_env_with_a_clean_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    root = _build_repo(tmp_path, monkeypatch)
    report: dict = {}
    _clean_shell(monkeypatch)
    assert (root / "ciu.env").is_file()

    rc = _status_with_stub(monkeypatch, root, report)

    captured = capsys.readouterr()
    assert rc == 0, captured.err
    assert "Missing required environment values" not in captured.err
    # The verb reached its own report step on the resolved root, so the seeding
    # happened BEFORE `load_global_config` and the chain rendered.
    assert report["repo_root"] == root
    assert report["selection"], "the shipped test-repo chain selects stacks"


def test_a_deleted_ciu_env_refuses_naming_the_missing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """The other half of the same seam: no record is a FILE problem, not 4 variables."""
    root = _build_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(
        deploy, "action_status",
        lambda *args, **kwargs: pytest.fail("a refused seed must not report stacks"),
    )
    _clean_shell(monkeypatch)
    (root / "ciu.env").unlink()

    rc = cli._status(["--root-folder", str(root)])

    captured = capsys.readouterr()
    assert rc == 2, captured.out
    assert "Missing required environment values" not in captured.err
    assert f"{root / 'ciu.env'} is missing" in captured.err


# ---------------------------------------------------------------------------
# Cross-verb acceptance: the neighbour verb still works, and the remedy is honest
# ---------------------------------------------------------------------------


def test_env_print_still_works_in_the_same_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    root = _build_repo(tmp_path, monkeypatch)
    _clean_shell(monkeypatch)

    rc = cli._env_print(["--root-folder", str(root)])

    captured = capsys.readouterr()
    assert rc == 0, captured.err
    assert "export REPO_ROOT=" in captured.out


def test_a_populated_ciu_env_never_recommends_env_generate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Case (i): the values ARE on disk; the advice must say the verb did not read them."""
    root = tmp_path / "root"
    root.mkdir()
    (root / "ciu.env").write_text('export CONTAINER_UID="1003"\n', encoding="utf-8")
    template = root / "ciu.global.defaults.toml.j2"
    template.write_text("[deploy]\n", encoding="utf-8")
    source = str(template)

    with pytest.raises(ValueError) as caught:
        config_model.expand_env_vars_or_fail('uid = "$CONTAINER_UID"\n', source)

    message = str(caught.value)
    assert "CONTAINER_UID" in message
    assert "ciu env generate" not in message
    assert str(root / "ciu.env") in message
    assert config_model.MISSING_ENV_SEEDING_DEFECT_TOKEN in message


def test_without_a_ciu_env_the_remedy_is_env_generate(tmp_path: Path) -> None:
    """Case (ii): nothing on disk, so generating it is the correct advice."""
    root = tmp_path / "root"
    root.mkdir()
    (root / "ciu.global.defaults.toml.j2").write_text("[deploy]\n", encoding="utf-8")
    source = str(root / "ciu.global.defaults.toml.j2")

    with pytest.raises(ValueError) as caught:
        config_model.expand_env_vars_or_fail('uid = "$CONTAINER_UID"\n', source)

    message = str(caught.value)
    assert "CONTAINER_UID" in message
    assert "ciu env generate" in message
    assert config_model.MISSING_ENV_SEEDING_DEFECT_TOKEN not in message


def test_a_value_ciu_env_does_not_carry_keeps_the_existing_advice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Case (iii), deliberately unchanged: a checkout `.env*` value (CIU-176).

    `$NAF_GUARD_USER` lives in the checkout's own `.env*` files, never in
    `ciu.env`, so a present `ciu.env` must not turn its absence into a "CIU did
    not seed" claim — that would be a false defect report, and the CIU-176 hint
    is the guidance that already belongs there.
    """
    root = tmp_path / "root"
    root.mkdir()
    (root / "ciu.env").write_text('export CONTAINER_UID="1003"\n', encoding="utf-8")
    template = root / "ciu.global.defaults.toml.j2"
    template.write_text("[deploy]\n", encoding="utf-8")
    source = str(template)

    with pytest.raises(ValueError) as caught:
        config_model.expand_env_vars_or_fail('guard = "$NAF_GUARD_USER"\n', source)

    message = str(caught.value)
    assert "NAF_GUARD_USER" in message
    assert config_model.MISSING_ENV_SEEDING_DEFECT_TOKEN not in message
