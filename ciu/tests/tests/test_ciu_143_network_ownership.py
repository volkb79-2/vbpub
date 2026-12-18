"""CIU-143 — `ciu check` reports a Compose network that collides with CIU's own.

`ciu env generate` creates the workspace network (S2.8) before Compose runs, and
that network carries no `com.docker.compose.network` label. A stack that gives a
network the SAME Docker name while declaring it `external: false` asks Compose to
own a network CIU created, and Compose rejects exactly that at
`docker compose up` — after the image pull. `ciu check` used to certify it
(`grep -c network_name ciu/src/ciu/composefile.py` = 0: the check had no
ownership notion of the network at all).

The arms below are the three the entry requires, plus the negatives that stop the
finding from firing on every stack:

1. rendered `name:` == the workspace network, `external: false`  -> ERROR
2. `external: true`                                            -> VALID
3. a distinctly-named Compose-owned network                    -> VALID

They drive the REAL `action_check` (no stage is stubbed), so the finding travels
the same pipeline `ciu up`'s S13.4c preflight runs. Docker is never contacted:
`procutil.docker` is doubled to fail loudly if it ever is.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import deploy, procutil  # noqa: E402
from ciu.deploy_pkg.profiles import Profile  # noqa: E402

REL = "infra/app"
WS = "checkout-2nqhkw-network"


def _compose(*, network_name: str = WS, external: bool | None = False,
             key: str = "default") -> str:
    """A rendered Compose document whose single network is the subject."""
    lines = [f"networks:\n  {key}:\n    name: {network_name}\n"]
    if external is not None:
        lines.append(f"    external: {'true' if external else 'false'}\n")
    lines.append("services:\n  app:\n    image: busybox:1.36\n    networks:\n"
                 f"      - {key}\n")
    return "".join(lines)


def _profile(network_name: str | None = WS) -> Profile:
    deploy_cfg: dict = {"project_name": "p", "environment_tag": "t"}
    if network_name is not None:
        deploy_cfg["network_name"] = network_name
    return Profile(name=None, phase_keys=None, config={"deploy": deploy_cfg})


@pytest.fixture(autouse=True)
def _no_docker(monkeypatch):
    """A static finding never asks the daemon: this fails the test if it does."""
    monkeypatch.setattr(
        procutil, "docker",
        lambda *_a, **_k: pytest.fail("ciu check must not contact Docker"),
    )


def _check(repo_root: Path, profile: Profile, compose_text: str, *,
           identity_network: str | None = None, json_output: bool = False) -> int:
    stack_dir = repo_root / REL
    stack_dir.mkdir(parents=True, exist_ok=True)
    (stack_dir / "ciu.compose.yml.j2").write_text(compose_text, encoding="utf-8")
    if identity_network is not None:
        (repo_root / "ciu.instance.generated.toml").write_text(
            "[ciu.instance.generated]\n"
            "schema_version = 2\n"
            'repo_name = "repo"\n'
            'instance_id = "2nqhkw"\n'
            f'network = "{identity_network}"\n'
            'physical_repo_root = "/tmp"\n'
            'repo_root = "/tmp"\n'
            'public_fqdn = "example.test"\n',
            encoding="utf-8",
        )
    selection = [{"path": REL, "service": {"name": "app"}, "phase": 1}]
    return deploy.action_check(
        repo_root, profile, selection, {REL: {"app_stack": {}}},
        live=False, json_output=json_output,
    )


# ---------------------------------------------------------------------------
# Arm 1 — the contradiction: the workspace name claimed as Compose-owned
# ---------------------------------------------------------------------------


def test_the_workspace_network_declared_external_false_is_an_error(tmp_path, capsys):
    rc = _check(tmp_path, _profile(), _compose(external=False))
    assert rc == 2
    out = capsys.readouterr().out
    assert "[CIU-143]" in out
    assert "network-ownership" in out
    assert f"{WS!r}" in out
    assert "deploy.network_name" in out
    # Both valid fixes are named, so the operator is not told "it is broken".
    assert "declare `external: true`" in out
    assert "different name" in out
    assert REL in out, "the finding carries the owning stack"


def test_an_absent_external_key_is_the_same_ownership_claim(tmp_path, capsys):
    """`external` defaults to false in Compose: omitting it claims ownership."""
    rc = _check(tmp_path, _profile(), _compose(external=None))
    assert rc == 2
    assert "[CIU-143]" in capsys.readouterr().out


def test_the_finding_is_one_json_stage_not_prose_only(tmp_path, capsys):
    rc = _check(tmp_path, _profile(), _compose(external=False), json_output=True)
    assert rc == 2
    document = json.loads(capsys.readouterr().out)
    stages = {entry["stage"]: entry for entry in document["stages"]}
    assert stages["network-ownership"]["status"] == "fail"
    assert REL in stages["network-ownership"]["findings"][0]["stack"]


# ---------------------------------------------------------------------------
# Arm 2 — `external: true` is the accepted shape
# ---------------------------------------------------------------------------


def test_an_external_workspace_network_is_valid(tmp_path, capsys):
    rc = _check(tmp_path, _profile(), _compose(external=True))
    assert rc == 0
    assert "[CIU-143]" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Arm 3 — a Compose-owned network under a distinct name is valid
# ---------------------------------------------------------------------------


def test_a_distinctly_named_compose_owned_network_is_valid(tmp_path, capsys):
    rc = _check(tmp_path, _profile(), _compose(network_name="app-internal", external=False))
    assert rc == 0
    assert "[CIU-143]" not in capsys.readouterr().out


def test_a_network_whose_compose_KEY_matches_is_valid_without_a_name(tmp_path, capsys):
    """Compose names an entry without `name:` as `<project>_<key>`.

    The KEY alone therefore cannot collide with the workspace network, and flagging
    it would be a superset refusal on an ordinary Compose-owned network.
    """
    text = (
        "networks:\n"
        f"  {WS}:\n"
        "    driver: bridge\n"
        "services:\n  app:\n    image: busybox\n"
    )
    rc = _check(tmp_path, _profile(), text)
    assert rc == 0
    assert "[CIU-143]" not in capsys.readouterr().out


def test_the_rendered_NAME_is_compared_whatever_the_key_is(tmp_path, capsys):
    """The key is Compose's internal handle; the `name:` is the Docker name."""
    rc = _check(tmp_path, _profile(), _compose(external=False, key="unrelated-key"))
    assert rc == 2
    out = capsys.readouterr().out
    assert "'unrelated-key'" in out
    assert f"{WS!r}" in out


# ---------------------------------------------------------------------------
# The negatives that keep the stage from firing on ordinary documents
# ---------------------------------------------------------------------------


def test_a_document_without_networks_is_valid(tmp_path, capsys):
    rc = _check(tmp_path, _profile(), "services:\n  app:\n    image: busybox\n")
    assert rc == 0
    assert "[CIU-143]" not in capsys.readouterr().out


def test_a_non_mapping_document_is_valid(tmp_path, capsys):
    """A render that is not a Compose mapping has no networks to compare.

    It is already somebody else's finding (`scope_worktree_compose_images`
    refuses a list render before this stage on the check pipeline), so the
    shape guard is exercised directly: this stage must stay silent about it.
    """
    assert deploy._check_network_ownership([], _profile().config, {}) == []
    assert deploy._check_network_ownership("not-a-mapping", _profile().config, {}) == []


def test_a_non_mapping_networks_block_is_valid(tmp_path, capsys):
    rc = _check(tmp_path, _profile(), "networks:\n  - default\nservices:\n  app:\n    image: busybox\n")
    assert rc == 0
    assert "[CIU-143]" not in capsys.readouterr().out


def test_a_network_entry_with_no_body_is_valid(tmp_path, capsys):
    """A `null` network table asks for no name at all — nothing to collide."""
    text = (
        "networks:\n"
        f"  {WS}:\n"
        "services:\n  app:\n    image: busybox\n"
    )
    rc = _check(tmp_path, _profile(), text)
    assert rc == 0
    assert "[CIU-143]" not in capsys.readouterr().out


def test_no_declared_network_and_no_identity_has_nothing_to_compare(tmp_path, capsys):
    rc = _check(tmp_path, _profile(network_name=None), _compose(external=False))
    assert rc == 0
    assert "[CIU-143]" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The identity-derived half: the same precedence ciu itself resolves
# ---------------------------------------------------------------------------


def test_the_generated_identity_network_is_compared_when_nothing_is_declared(
    tmp_path, capsys,
):
    """`deploy.network_name or facts.get("network")` — the same precedence
    `ensure_workspace_network` resolves, so the finding follows what CIU creates."""
    rc = _check(
        tmp_path, _profile(network_name=None), _compose(external=False),
        identity_network=WS,
    )
    assert rc == 2
    out = capsys.readouterr().out
    assert "[CIU-143]" in out
    assert "generated identity network" in out


def test_a_declared_name_wins_over_the_identity_fact(tmp_path, capsys):
    """The declaration is the authority; the identity fact never overrides it."""
    rc = _check(
        tmp_path, _profile(network_name="declared-net"),
        _compose(network_name="declared-net", external=False),
        identity_network=WS,
    )
    assert rc == 2
    out = capsys.readouterr().out
    assert "deploy.network_name" in out
    assert "generated identity network" not in out
