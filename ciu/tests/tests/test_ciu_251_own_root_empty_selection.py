"""CIU-251 — a bare `ciu up` in a standalone single-stack root is not a silent rc-0 no-op.

Reported against `voice-screen-share/jitsi-server`: that root declares
`[ciu] standalone_root = true`, carries its ONE stack AT THE ROOT
(`ciu.defaults.toml.j2` + `ciu.compose.yml.j2`), and declares neither
`[deploy.phases]` nor `[deploy.profiles]`. `ciu up` there therefore built an
empty selection, warned `No phases/stacks selected to deploy` and exited 0 —
automation saw a successful deploy that deployed nothing. `ciu up --dir .`
deployed. CIU-231(a) fixed only the multi-stack shape (its
`_implicit_stack_remedy` opens with `cwd == root: return None`), so an
OWN-ROOT could never reach that refusal.

Every case is driven through the real seams: the root's config is loaded by
`deploy.load_global_config`, the profile by `deploy.resolve_profiles`, and the
empty selection is handed to `deploy.action_deploy`. The arm is asserted by
`deploy.OWN_ROOT_EMPTY_SELECTION_TOKEN` (a constant the product emits), never
by matching prose, because two arms can both refuse while the fix is keyed on
neither.

The controls pin the arms that must NOT change: a multi-stack root keeps
CIU-231(a)'s refusal and ITS token, a root that DECLARES phases with every
service disabled keeps the rc-0 no-op, a stackless root keeps it (widening the
arm there would revive the bug it cannot fix), and a topos-shaped root
(`[deploy.profiles.default] stacks = []`, the counterexample that killed a
subdirectory-counting predicate) keeps it too.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import deploy  # noqa: E402
from ciu.deploy_pkg.profiles import Profile  # noqa: E402
from ciu.config_constants import (  # noqa: E402
    GLOBAL_CONFIG_DEFAULTS,
    SHIPPED_COMPOSE,
    STACK_CONFIG_DEFAULTS,
)



def _token() -> str:
    """The product's stable reason token, read late (a missing one is a real failure).

    Read at assertion time on purpose: with the token hoisted to a module constant
    the whole file would fail at COLLECTION, which proves nothing about the
    behaviour under test.
    """
    return deploy.OWN_ROOT_EMPTY_SELECTION_TOKEN

STANDALONE = (
    "[ciu]\n"
    "standalone_root = true\n"
    "\n"
    "[deploy]\n"
    'project_name = "own"\n'
    'environment_tag = "dev"\n'
)

NOT_STANDALONE = (
    "[deploy]\n"
    'project_name = "own"\n'
    'environment_tag = "dev"\n'
)


def _root(tmp_path: Path, global_body: str, files: dict[str, str] | None = None) -> Path:
    root = tmp_path / "root"
    root.mkdir()
    (root / GLOBAL_CONFIG_DEFAULTS).write_text(global_body, encoding="utf-8")
    for name, body in (files or {}).items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return root


def _deploy_empty(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    cwd: Path | None = None,
    names: list[str] | None = None,
) -> tuple[int, str]:
    """Run the real config -> profile -> action_deploy chain on an EMPTY selection.

    The selection is empty by construction (the resolved profile selects
    nothing), which is exactly the reported shape; `profile_env` is a tripwire
    so a refusal can never be mistaken for work that ran.
    """
    monkeypatch.chdir(cwd or root)
    config = deploy.load_global_config(root, write_rendered=False)
    profile = deploy.resolve_profiles(config, names)
    monkeypatch.setattr(
        deploy, "profile_env",
        lambda _profile: pytest.fail("an empty selection must not build a stack env"),
    )
    rc = deploy.action_deploy(
        root,
        profile,
        [],
        dry_run=False,
        ignore_errors=False,
        health_after_phase=False,
        update_cert_permission=False,
    )
    captured = capsys.readouterr()
    return rc, captured.out + captured.err


# ---------------------------------------------------------------------------
# The defect: an own-root (standalone, stack AT the root, no phases/profiles)
# ---------------------------------------------------------------------------


def test_own_root_stack_at_the_root_refuses_with_the_own_root_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """THE ORACLE: jitsi's shape refuses rc 2 and names the working command."""
    root = _root(
        tmp_path, STANDALONE,
        {STACK_CONFIG_DEFAULTS: "[own]\nport = 8443\n"},
    )
    rc, text = _deploy_empty(root, monkeypatch, capsys)

    assert rc == 2, text
    assert _token() in text
    assert "--dir ." in text
    # It is the OWN-ROOT arm, not CIU-231(a)'s invocation-directory arm.
    assert "[S10.3]" not in text
    assert "No phases/stacks selected to deploy" not in text


def test_own_root_shipped_compose_at_the_root_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """A shipped stack (`docker-compose.yml`, no defaults template) counts."""
    root = _root(tmp_path, STANDALONE, {SHIPPED_COMPOSE: "services: {}\n"})
    rc, text = _deploy_empty(root, monkeypatch, capsys)

    assert rc == 2, text
    assert _token() in text
    assert "--dir ." in text


# ---------------------------------------------------------------------------
# Controls: the states the arm must leave exactly as they were
# ---------------------------------------------------------------------------


def test_a_root_declaring_all_disabled_phases_keeps_the_rc_zero_no_op(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """(c) A root that DECLARES phases selecting nothing is a deliberate no-op.

    Distinguishable structurally, without consulting the profile: case (a) has
    NO `[deploy.phases]` at all; this one declares it and every service is
    disabled.
    """
    body = STANDALONE + (
        "\n[deploy.phases.phase_1]\n"
        'name = "Apps"\n'
        'services = [\n'
        '  { path = ".", name = "own", enabled = false },\n'
        "]\n"
    )
    root = _root(tmp_path, body, {STACK_CONFIG_DEFAULTS: "[own]\nport = 8443\n"})
    rc, text = _deploy_empty(root, monkeypatch, capsys)

    assert rc == 0, text
    assert _token() not in text
    assert "No phases/stacks selected to deploy" in text


def test_a_stackless_standalone_root_keeps_the_rc_zero_no_op(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """No stack anywhere: there is nothing to deploy, so this is not the bug."""
    root = _root(tmp_path, STANDALONE)
    assert not (root / STACK_CONFIG_DEFAULTS).exists()
    assert not (root / SHIPPED_COMPOSE).exists()
    rc, text = _deploy_empty(root, monkeypatch, capsys)

    assert rc == 0, text
    assert _token() not in text


def test_a_topos_shaped_root_keeps_the_rc_zero_no_op(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """The counterexample that killed a subdirectory-counting predicate.

    topos declares `[deploy.profiles.default] stacks = []` — a DELIBERATE empty
    selection — and says so in its own config. It must never be refused.
    """
    body = STANDALONE + "\n[deploy.profiles.default]\nstacks = []\n"
    root = _root(tmp_path, body, {STACK_CONFIG_DEFAULTS: "[own]\nport = 8443\n"})
    rc, text = _deploy_empty(root, monkeypatch, capsys)

    assert rc == 0, text
    assert _token() not in text
    assert "No phases/stacks selected to deploy" in text


def test_a_non_standalone_root_with_a_stack_at_the_root_keeps_the_rc_zero_no_op(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """The predicate's `[ciu] standalone_root = true` clause, on its own."""
    root = _root(tmp_path, NOT_STANDALONE, {STACK_CONFIG_DEFAULTS: "[own]\nport = 8443\n"})
    rc, text = _deploy_empty(root, monkeypatch, capsys)

    assert rc == 0, text
    assert _token() not in text


def test_a_multi_stack_root_keeps_the_ciu231_refusal_and_its_own_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """(b) CIU-231(a) still owns the invocation-inside-a-stack-dir refusal."""
    body = STANDALONE + "\n[deploy.profiles.empty]\nstacks = []\n"
    root = _root(
        tmp_path, body,
        {
            f"apps/one/{STACK_CONFIG_DEFAULTS}": "[one]\nport = 8080\n",
            f"apps/two/{STACK_CONFIG_DEFAULTS}": "[two]\nport = 8081\n",
        },
    )
    rc, text = _deploy_empty(
        root, monkeypatch, capsys, cwd=root / "apps" / "one", names=["empty"],
    )

    assert rc == 2, text
    assert "[S10.3]" in text
    assert "--dir ." in text
    assert _token() not in text


def test_a_profile_with_no_resolved_config_is_inert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """The arm is keyed on the RESOLVED root's facts, never on a directory listing.

    A `Profile` carrying no resolved config cannot answer `standalone_root` or
    the two declarations, so it must not refuse: the markers at the root alone
    are not evidence of anything.
    """
    root = _root(tmp_path, STANDALONE, {STACK_CONFIG_DEFAULTS: "[own]\nport = 8443\n"})
    monkeypatch.chdir(root)
    monkeypatch.setattr(
        deploy, "profile_env",
        lambda _profile: pytest.fail("an empty selection must not build a stack env"),
    )
    rc = deploy.action_deploy(
        root, Profile(config=None), [],
        dry_run=False, ignore_errors=False, health_after_phase=False,
        update_cert_permission=False,
    )
    text = capsys.readouterr().out

    assert rc == 0, text
    assert _token() not in text
