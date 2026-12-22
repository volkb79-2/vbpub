"""CIU-246 — `ciu down --dir` stops what `ciu up --dir` started, under every selection.

The entry's complaint in one line: the spelling that STARTED a stack could not
STOP it. `up --dir P` deploys P as an explicit one-stack selection and ignores
the profile; `down --dir P` resolved P against the CURRENT profile selection and
refused `[S18]` whenever the profile did not name it.

R1 states the one rule: an EXPLICIT ``--dir`` is an explicit ONE-stack selection
on EVERY verb. The profile is what a BARE invocation deploys; it is never an
authority over a path the caller spelled out by hand.

Arms, each up→down with the SAME spelling (the entry's own oracle):
(a) the stack is in the default profile (worked before — the control arm);
(b) the stack is in NO profile at all;
(c) the stack is in a NON-DEFAULT profile, invoked without naming it;
(d) CIU-231(b): ``down --dir .`` run from INSIDE that stack names that stack;
(e) the stack is a SHIPPED stack (committed compose, no CIU defaults) that no
    profile lists — its one-entry selection is derived from the disk, not guessed.

Guards that must NOT weaken (the brief's own constraint):
- ``resolve_identities`` without ``explicit`` keeps the selection-only `[S18]`
  contract (`ciu resolve --stack` still refuses an unselected path);
- a ``--phases``-narrowed teardown still refuses a stack those phases omit
  (CIU-214: a narrowed teardown never widens).
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import cli, deploy  # noqa: E402
from ciu.config_constants import (  # noqa: E402
    GLOBAL_CONFIG_DEFAULTS,
    SHIPPED_COMPOSE,
    STACK_CONFIG_DEFAULTS,
)

#: The stack every arm stops, except where the arm says otherwise.
SELECTED_STACK = "apps/a"
#: Listed ONLY under the non-default `apps` profile, as an extra stack.
PROFILE_ONLY_STACK = "extras/b"
#: Declared by no profile, in no phase.
UNSELECTED_STACK = "loose/c"

#: The S8.7 compose project of each stack (tags present: ``{project}-{env}-{dir}``).
PROJECT_OF = {
    "apps/a": "demo-test-a",
    "extras/b": "demo-test-b",
    "loose/c": "demo-test-c",
}
CONTAINER_OF = {rel: f"{project}-app-1" for rel, project in PROJECT_OF.items()}


def _write_stack(repo: Path, rel: str, *, shipped: bool = False) -> Path:
    """A stack that renders ONE compose service named after its directory."""
    stack = repo / rel
    stack.mkdir(parents=True)
    if shipped:
        (stack / SHIPPED_COMPOSE).write_text(
            "services:\n  shipped-app:\n    image: example/shipped:1\n",
            encoding="utf-8",
        )
        return stack
    (stack / STACK_CONFIG_DEFAULTS).write_text(
        f'[app]\nstack_name = "{stack.name}"\n'
        '[app.api]\n'
        f'name = "{stack.name}"\n',
        encoding="utf-8",
    )
    (stack / "ciu.compose.yml.j2").write_text(
        "services:\n"
        "  {{ app.api.name }}:\n"
        "    image: example/app:1\n",
        encoding="utf-8",
    )
    return stack


GLOBAL = {
    "deploy": {
        "project_name": "demo",
        "environment_tag": "test",
        "network_name": "demo-test-net",
        "env": {"shared": {"CONTAINER_UID": "1000", "DOCKER_GID": "1000"}},
        "phases": {
            "phase_1": {
                "services": [
                    {"path": SELECTED_STACK, "name": "a", "enabled": True},
                ]
            }
        },
        # The NON-DEFAULT profile: phase_1 plus one extra stack the default
        # profile never selects.
        "profiles": {"apps": {"phases": ["phase_1"], "stacks": [PROFILE_ONLY_STACK]}},
    },
}


class StopDaemon:
    """A fake `docker`: one running container per stack, `ps`/`stop` only."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.stopped: list[str] = []
        self.running = {PROJECT_OF[rel]: name for rel, name in CONTAINER_OF.items()}

    def __call__(self, argv, **_kw):
        argv = list(argv)
        self.calls.append(argv)
        if argv[0] == "ps":
            project = argv[argv.index("--filter") + 1].split(
                "label=com.docker.compose.project=", 1
            )[1]
            name = self.running.get(project, "")
            return SimpleNamespace(returncode=0, stdout=f"{name}\n" if name else "", stderr="")
        if argv[0] == "stop":
            self.stopped.extend(argv[1:])
            for project, name in list(self.running.items()):
                if name in argv[1:]:
                    del self.running[project]
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(f"unhandled docker argv: {argv}")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A root whose three stacks are one selected, one profile-only, one loose."""
    root = tmp_path / "repo"
    root.mkdir(parents=True)
    (root / GLOBAL_CONFIG_DEFAULTS).write_text("[ciu]\n", encoding="utf-8")
    _write_stack(root, SELECTED_STACK)
    _write_stack(root, PROFILE_ONLY_STACK)
    _write_stack(root, UNSELECTED_STACK)

    def load_global_config(_root, *, write_rendered=True):
        if write_rendered:  # pragma: no cover - resolve paths never write
            (Path(_root) / "ciu.global.toml").write_text("# rendered\n", encoding="utf-8")
        return GLOBAL

    monkeypatch.setattr(deploy, "load_global_config", load_global_config)
    return root


def _stop(repo: Path, selector, monkeypatch, **kwargs) -> tuple[int, StopDaemon]:
    daemon = StopDaemon()
    monkeypatch.setattr(deploy.procutil, "docker", daemon)
    return deploy.stop_stack(repo, selector, **kwargs), daemon


@pytest.mark.parametrize(
    ("rel", "label"),
    [
        (SELECTED_STACK, "a-in the default profile"),
        (UNSELECTED_STACK, "b-in NO profile"),
        (PROFILE_ONLY_STACK, "c-only in a NON-DEFAULT profile"),
    ],
)
def test_down_dir_stops_what_up_dir_started_under_every_selection(
    repo, monkeypatch, rel, label
):
    """(a)(b)(c) THE ACCEPTANCE TEST: the same spelling that started it stops it.

    Before CIU-246, arms (b) and (c) raised `[S18] ... not in the current deploy
    selection`; only (a) worked.
    """
    rc, daemon = _stop(repo, rel, monkeypatch)
    assert rc == 0, label
    assert daemon.stopped == [CONTAINER_OF[rel]]
    # ...and it stopped only that one: the other stacks' containers keep running.
    assert CONTAINER_OF[rel] not in daemon.running.values()


def test_down_dir_dot_from_inside_the_stack_names_that_stack(repo, monkeypatch):
    """(d) CIU-231(b): `down --dir .` run in the stack stops THAT stack.

    A relative `--dir` resolves against the invocation's cwd once, at the CLI
    parse site (S1.1); the old code joined it with the ROOT, so `.` became `.`
    and matched no selection entry.
    """
    stack = repo / UNSELECTED_STACK
    monkeypatch.chdir(stack)
    daemon = StopDaemon()
    monkeypatch.setattr(deploy.procutil, "docker", daemon)
    monkeypatch.setattr(
        sys, "argv",
        ["ciu", "down", "--dir", ".", "--root-folder", str(repo)],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 0
    assert daemon.stopped == [CONTAINER_OF[UNSELECTED_STACK]]


def test_down_dir_of_an_unlisted_shipped_stack_resolves_its_identity(tmp_path, monkeypatch):
    """(e) A shipped stack (committed compose, no CIU defaults) is derived from
    the disk: it is a stack, so an explicit `--dir` selects it, and its identity
    comes from its maintainer-owned compose file (S8.5), never a guessed flag."""
    root = tmp_path / "repo"
    _write_stack(root, "apps/shipped", shipped=True)

    def load_global_config(_root, *, write_rendered=True):
        return GLOBAL

    monkeypatch.setattr(deploy, "load_global_config", load_global_config)
    document = deploy.resolve_identities(root, stack="apps/shipped", explicit=True)
    identities = document["resolved"]["identities"]["apps/shipped"]
    assert identities["shipped-app"]["compose_project"] == "demo-test-shipped"


def test_the_selection_only_contract_still_refuses_an_unselected_path(repo, monkeypatch):
    """The controlled-wrong counterpart for (a)-(c): WITHOUT `explicit`, the
    same unselected path is still `[S18]`. That is the mechanism the fix adds,
    and `ciu resolve --stack` keeps its selection-only contract through it."""
    monkeypatch.setattr(
        deploy.procutil, "docker",
        lambda *_a, **_kw: pytest.fail("an unselected path must refuse before Docker"),
    )
    with pytest.raises(ValueError, match=r"\[S18\].*not in the current deploy selection"):
        deploy.resolve_identities(repo, stack=UNSELECTED_STACK)


def test_a_phases_narrowed_teardown_still_refuses_a_stack_the_phases_omit(repo, monkeypatch):
    """CIU-214 is NOT widened: `--phases` is the caller's own narrowing, so an
    explicit `--dir` outside it refuses before Docker."""
    monkeypatch.setattr(
        deploy.procutil, "docker",
        lambda *_a, **_kw: pytest.fail("a stack outside --phases must refuse before Docker"),
    )
    with pytest.raises(ValueError, match=r"\[S18\].*not in the current deploy selection"):
        deploy.stop_stack(repo, SELECTED_STACK, phases={"phase_2"})


def test_explicit_dir_outside_the_root_refuses_with_s10(repo, monkeypatch):
    """The shared `[S10]` refusal: a path outside this root is never a stack."""
    monkeypatch.setattr(
        deploy.procutil, "docker",
        lambda *_a, **_kw: pytest.fail("an outside path must refuse before Docker"),
    )
    with pytest.raises(ValueError, match=r"\[S10\].*must select a stack below CIU root"):
        deploy.stop_stack(repo, "../outside")
