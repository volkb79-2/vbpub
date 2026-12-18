"""CIU-242 — `ciu clean --dir PATH` (one stack) and `status --dir` (one report).

R4 is the post-condition this module pins: ``clean --dir A`` leaves B's
containers and volumes intact and empties A's, and a second ``up --dir A``
starts from scratch. Two of a full clean's passes are selection-SWEEPING by
design — the S7.8 ``{project}-{env}-*`` name prefix and the CIU-171 tagged
network sweep — so "shrink the selection" is NOT enough: both would still reach
the sibling. The controlled-wrong arm below proves exactly that, by running the
SAME one-stack selection through ``action_clean`` WITHOUT ``stack_scoped`` and
showing the sibling loses its containers and volumes.

R3 is pinned separately: ``status --dir`` without ``--gate`` is the same
per-stack REPORT scoped to one stack — not a third mode — and ``--gate`` keeps
its verdict.

Engine-side seams that are NOT this package's subject are given their own
stand-ins (``reset_refusal``/``guard_clean_stack``/``reset_service``/
``_clean_network_targets``): their behaviour belongs to CIU-200/CIU-141/CIU-43
and their own modules. What is asserted here is WHICH stack each scoped pass
names, and what it must never name.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import cli, deploy  # noqa: E402
from ciu.config_constants import (  # noqa: E402
    GLOBAL_CONFIG_DEFAULTS,
    STACK_CONFIG_DEFAULTS,
)

STACK_A = "apps/a"
STACK_B = "apps/b"
PROJECT_A = "demo-test-a"
PROJECT_B = "demo-test-b"
HOSTED = {PROJECT_A: f"{PROJECT_A}-app-1", PROJECT_B: f"{PROJECT_B}-app-1"}
VOLUMES = {
    f"{PROJECT_A}-app-data": PROJECT_A,
    f"{PROJECT_B}-app-data": PROJECT_B,
}

GLOBAL = {
    "deploy": {
        "project_name": "demo",
        "environment_tag": "test",
        "network_name": "demo-test-net",
        "env": {"shared": {"CONTAINER_UID": "1000", "DOCKER_GID": "1000"}},
        "phases": {
            "phase_1": {
                "services": [
                    {"path": STACK_A, "name": "a", "enabled": True},
                    {"path": STACK_B, "name": "b", "enabled": True},
                ]
            }
        },
    },
}


class CleanDaemon:
    """A stateful fake `docker` for the container and volume passes.

    It answers BOTH the selection-sweeping spellings (name prefix, bare
    ``volume ls``) and the exact per-project spellings, so one fake can witness
    the scoped clean AND its controlled-wrong counterpart.
    """

    def __init__(self) -> None:
        self.containers = dict(HOSTED)
        self.volumes = dict(VOLUMES)
        self.calls: list[list[str]] = []

    MARKER = "label=com.docker.compose.project="

    def _project_filter(self, argv: list[str]) -> str | None:
        for part in argv:
            if part.startswith(self.MARKER):
                return part[len(self.MARKER):]
        return None

    def __call__(self, argv, **_kw):
        argv = list(argv)
        self.calls.append(argv)
        if argv[0] == "ps":
            project = self._project_filter(argv)
            if project is not None:
                names = [n for n in self.containers.values() if n.startswith(f"{project}-")]
            else:
                names = list(self.containers.values())
            return SimpleNamespace(returncode=0, stdout="".join(f"{n}\n" for n in names), stderr="")
        if argv[0] == "rm":
            for name in argv[2:]:
                self.containers = {k: v for k, v in self.containers.items() if v != name}
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if argv[:2] == ["volume", "ls"]:
            project = self._project_filter(argv)
            names = [
                name for name, owner in self.volumes.items()
                if project is None or owner == project
            ]
            return SimpleNamespace(returncode=0, stdout="".join(f"{n}\n" for n in names), stderr="")
        if argv[:2] == ["volume", "rm"]:
            for name in argv[2:]:
                self.volumes.pop(name, None)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(f"unhandled docker argv: {argv}")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A root with TWO stacks in the default selection, and hermetic engine seams."""
    root = tmp_path / "repo"
    root.mkdir(parents=True)
    (root / GLOBAL_CONFIG_DEFAULTS).write_text("[ciu]\n", encoding="utf-8")
    for rel in (STACK_A, STACK_B):
        stack = root / rel
        stack.mkdir(parents=True)
        (stack / STACK_CONFIG_DEFAULTS).write_text(
            f'[app]\nstack_name = "{stack.name}"\n[app.api]\nname = "{stack.name}"\n',
            encoding="utf-8",
        )
        (stack / "ciu.compose.yml.j2").write_text(
            "services:\n  {{ app.api.name }}:\n    image: example/app:1\n",
            encoding="utf-8",
        )

    def load_global_config(_root, *, write_rendered=True):
        return GLOBAL

    monkeypatch.setattr(deploy, "load_global_config", load_global_config)
    # CIU-250's root seeding is its own subject (test_ciu_250_status_seeds_root_env);
    # here it would only re-read a root this fixture deliberately keeps minimal.
    monkeypatch.setattr(cli, "_seed_selected_root_env", lambda _root: None)
    # Engine preconditions/reset are CIU-200/CIU-141/CIU-43's subject; here they
    # are recorded so the test can say WHICH stack each pass named.
    reset_calls: list[Path] = []
    monkeypatch.setattr(deploy.engine, "reset_refusal", lambda _config: None)
    monkeypatch.setattr(
        deploy.engine, "guard_clean_stack",
        lambda _config, _dir, **_kw: None,
    )
    monkeypatch.setattr(
        deploy.engine, "reset_service",
        lambda _config, stack_dir, **_kw: reset_calls.append(Path(stack_dir)),
    )
    monkeypatch.setattr(
        deploy, "_clean_network_targets",
        lambda *_a, **_kw: ([], {}, [], ""),
    )
    return root, reset_calls


def _daemon(monkeypatch) -> CleanDaemon:
    daemon = CleanDaemon()
    monkeypatch.setattr(deploy.procutil, "docker", daemon)
    return daemon


def test_clean_dir_empties_one_stack_and_leaves_its_sibling_alone(repo, monkeypatch):
    """R4: `clean --dir A` removes A's containers and volumes, B's stay.

    A second `up --dir A` then starts from scratch: with A's volumes gone there
    is no stale state to inherit, while B keeps running untouched.
    """
    root, reset_calls = repo
    daemon = _daemon(monkeypatch)
    assert deploy.clean_stack(root, STACK_A) == 0

    # A's containers and volumes are gone; the sibling's are exactly as they were.
    assert HOSTED[PROJECT_A] not in daemon.containers.values()
    assert daemon.containers == {PROJECT_B: HOSTED[PROJECT_B]}
    assert daemon.volumes == {f"{PROJECT_B}-app-data": PROJECT_B}
    # The per-stack reset (vol-* hostdirs + rendered artifacts) ran for A ONLY.
    assert reset_calls == [(root / STACK_A).resolve()]

    # The selection-sweeping spellings were never issued: no bare `volume ls`
    # (a name pass over every stack) and no `ps` without a project filter.
    assert not [
        call for call in daemon.calls
        if call[:2] == ["volume", "ls"] and call[2:3] != ["--filter"]
    ]
    assert all(call[0] != "ps" or "label=com.docker.compose.project=" in " ".join(call)
               for call in daemon.calls)


def test_a_scopeless_clean_over_the_same_selection_takes_the_sibling(repo, monkeypatch):
    """CONTROLLED-WRONG counterpart: the difference IS `stack_scoped`.

    The same ONE-stack selection through `action_clean` WITHOUT `stack_scoped`
    enumerates containers and volumes by the S7.8 name prefix, which every
    stack of this checkout shares, so the sibling loses its containers AND its
    volumes. Nothing but the scope flag separates these two runs.
    """
    root, reset_calls = repo
    daemon = _daemon(monkeypatch)
    profile = deploy.resolve_profiles(GLOBAL, None)
    selection = deploy.single_stack_selection(root, STACK_A, profile)

    assert deploy.action_clean(root, profile, selection, ignore_errors=False) == 0

    assert daemon.containers == {}
    assert daemon.volumes == {}
    assert reset_calls == [(root / STACK_A).resolve()]


def test_clean_dir_dry_run_plans_one_stack_and_removes_nothing(repo, monkeypatch):
    """The `--dry-run` plan is the same report as the destructive passes, scoped."""
    root, reset_calls = repo
    daemon = _daemon(monkeypatch)
    assert deploy.clean_stack(root, STACK_A, dry_run=True) == 0
    assert reset_calls == []
    assert daemon.containers == HOSTED and daemon.volumes == VOLUMES
    assert not [call for call in daemon.calls if call[0] in ("rm",) or call[:2] == ["volume", "rm"]]


def test_clean_dir_outside_the_root_refuses_with_s10(repo, monkeypatch):
    root, _reset_calls = repo
    monkeypatch.setattr(
        deploy.procutil, "docker",
        lambda *_a, **_kw: pytest.fail("an outside path must refuse before Docker"),
    )
    with pytest.raises(ValueError, match=r"\[S10\].*must select a stack below CIU root"):
        deploy.clean_stack(root, "../elsewhere")


def test_clean_dir_honours_the_protected_instance_refusal(repo, monkeypatch):
    """CIU-105 applies to the scoped form exactly as to the project-wide one."""
    root, reset_calls = repo
    GLOBAL["deploy"]["protected"] = True
    try:
        _daemon(monkeypatch)
        assert deploy.clean_stack(root, STACK_A) == 1
        assert reset_calls == []
        assert deploy.clean_stack(root, STACK_A, protected_ack=True) == 0
    finally:
        del GLOBAL["deploy"]["protected"]


@pytest.mark.parametrize(
    "flags",
    [
        pytest.param(["--identity", "old-id"], id="identity"),
        pytest.param(["--phases", "1"], id="phases"),
        pytest.param(["--vanilla"], id="vanilla"),
    ],
)
def test_clean_dir_refuses_a_combination_it_would_silently_ignore(monkeypatch, tmp_path, flags):
    monkeypatch.setattr(
        cli, "_resolve_repo_root_deploy",
        lambda _root: pytest.fail("a declared conflict must refuse before any handler"),
    )
    monkeypatch.setattr(sys, "argv", ["ciu", "clean", "--dir", STACK_A, *flags])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2


def test_clean_dir_help_names_the_option_and_the_rule():
    """The help a consumer reads names the option and states the selection rule."""
    import io
    from contextlib import redirect_stdout

    monkeypatch_argv = sys.argv
    sys.argv = ["ciu", "clean", "--help"]
    try:
        out = io.StringIO()
        with redirect_stdout(out), pytest.raises(SystemExit):
            cli.main()
    finally:
        sys.argv = monkeypatch_argv
    usage = out.getvalue()
    assert "--dir PATH" in usage
    assert "reset ONE stack directory, selected explicitly" in usage


def test_clean_dir_cli_dispatch_reaches_the_scoped_teardown(repo, monkeypatch):
    """The spelling a consumer types reaches `clean_stack`, scoped by `--dir`.

    R4's post-condition, driven through the verb itself (the dispatch block
    above `clean_stack` is what a consumer spells, so it is exercised here
    rather than bypassed): A's containers and volumes go, B's are untouched,
    and the per-stack reset names A only.
    """
    root, reset_calls = repo
    daemon = _daemon(monkeypatch)
    monkeypatch.setattr(
        sys, "argv",
        ["ciu", "clean", "--dir", str(root / STACK_A), "--root-folder", str(root)],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 0
    assert daemon.containers == {PROJECT_B: HOSTED[PROJECT_B]}
    assert daemon.volumes == {f"{PROJECT_B}-app-data": PROJECT_B}
    assert reset_calls == [(root / STACK_A).resolve()]


def test_clean_dir_cli_dispatch_carries_the_dry_run_flag(repo, monkeypatch, capsys):
    """`--dry-run` reaches the scoped teardown, which then plans and removes nothing."""
    root, reset_calls = repo
    daemon = _daemon(monkeypatch)
    monkeypatch.setattr(
        sys, "argv",
        ["ciu", "clean", "--dir", str(root / STACK_A), "--root-folder", str(root),
         "--dry-run"],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 0
    assert reset_calls == []
    assert daemon.containers == HOSTED and daemon.volumes == VOLUMES
    assert f"containers to remove (1): {HOSTED[PROJECT_A]}" in capsys.readouterr().out


def test_clean_dir_cli_dispatch_maps_the_s10_refusal_to_exit_2(repo, monkeypatch, capsys):
    """A path outside the root is the shared `[S10]` refusal, never a traceback."""
    root, _reset_calls = repo
    monkeypatch.setattr(
        deploy.procutil, "docker",
        lambda *_a, **_kw: pytest.fail("an outside path must refuse before Docker"),
    )
    monkeypatch.setattr(
        sys, "argv",
        ["ciu", "clean", "--dir", str(root.parent), "--root-folder", str(root)],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "[S10]" in capsys.readouterr().err


@pytest.mark.parametrize("raised, code", [
    pytest.param(OSError("daemon socket gone"), 1, id="oserror"),
    pytest.param(RuntimeError("compose failed"), 1, id="runtimeerror"),
])
def test_clean_dir_cli_dispatch_maps_a_teardown_failure_to_exit_1(
    repo, monkeypatch, capsys, raised, code
):
    """The scoped teardown's own failures keep their exit status through the seam."""
    root, _reset_calls = repo

    def clean_stack(*_a, **_kw):
        raise raised

    monkeypatch.setattr(deploy, "clean_stack", clean_stack)
    monkeypatch.setattr(
        sys, "argv",
        ["ciu", "clean", "--dir", str(root / STACK_A), "--root-folder", str(root)],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == code
    assert f"[ERROR] {raised}" in capsys.readouterr().err


# --- R3: `status --dir` without `--gate` is the same REPORT, one stack ---------


class StatusDaemon:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, argv, **_kw):
        argv = list(argv)
        self.calls.append(argv)
        raise AssertionError(f"the report must not enumerate containers by itself: {argv}")


def test_status_dir_without_gate_is_a_report_of_that_one_stack(repo, monkeypatch, capsys):
    """R3: the read-only per-stack inspection, available without a verdict."""
    root, _reset_calls = repo
    inspected: list[str] = []

    def inspect(project):
        inspected.append(project)
        return [{"Name": f"/{project}-app-1", "State": {"Status": "running"}, "Config": {"Image": "img"}}]

    monkeypatch.setattr(deploy.diagnose, "_inspect", inspect)
    monkeypatch.setattr(
        sys, "argv",
        ["ciu", "status", "--dir", str(root / STACK_A), "--root-folder", str(root), "--json"],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 0
    document = json.loads(capsys.readouterr().out)
    assert [row["path"] for row in document["stacks"]] == [STACK_A]
    assert document["stacks"][0]["compose_project"] == PROJECT_A
    # Exactly the one stack was inspected: no sibling entered the report.
    assert inspected == [PROJECT_A]


def test_status_dir_outside_the_root_is_the_shared_s10_refusal(repo, monkeypatch, capsys):
    root, _reset_calls = repo
    monkeypatch.setattr(
        sys, "argv",
        ["ciu", "status", "--dir", str(root.parent), "--root-folder", str(root)],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "[S10]" in capsys.readouterr().err


def test_status_dir_with_gate_keeps_its_verdict_meaning(repo, monkeypatch):
    """`--gate --dir` is still the health gate over that one stack (CIU-170)."""
    root, _reset_calls = repo
    gated: list[Path] = []

    def single_stack_healthcheck(path, _root, _config):
        gated.append(Path(path))
        return 1

    monkeypatch.setattr("ciu.engine._run_single_stack_healthcheck", single_stack_healthcheck)
    monkeypatch.setattr(
        sys, "argv",
        ["ciu", "status", "--gate", "--dir", str(root / STACK_B), "--root-folder", str(root)],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1  # the verdict, unchanged
    assert gated == [root / STACK_B]


# --- the scoped NETWORK rule (R4's third pass) --------------------------------


class NetworkDaemon:
    """Answers the exact per-project network enumeration only."""

    MARKER = "label=com.docker.compose.project="

    def __init__(self) -> None:
        self.enumerated: list[str] = []

    def __call__(self, argv, **_kw):
        argv = list(argv)
        if argv[:2] != ["network", "ls"]:
            raise AssertionError(f"a scoped clean must not touch networks beyond ls: {argv}")
        project = next(part[len(self.MARKER):] for part in argv if part.startswith(self.MARKER))
        self.enumerated.append(project)
        return SimpleNamespace(returncode=0, stdout=f"{project}_default\n", stderr="")


def _network_repo(monkeypatch):
    monkeypatch.setattr(deploy, "_workspace_identity_network", lambda _root: "shared-net")
    monkeypatch.setattr(deploy, "_workspace_network_attached", lambda _net: False)
    monkeypatch.setattr(deploy, "_is_worktree_instance", lambda _root: False)


def test_scoped_clean_keeps_the_shared_network_and_never_sweeps_a_sibling(
    tmp_path, monkeypatch
):
    """R4: the workspace network is the CHECKOUT's, not the stack's.

    It is kept and named, and the CIU-171 sweep (which finds networks of stacks
    deployed outside the selection) is not run at all: those belong to the
    siblings this clean is leaving alone.
    """
    _network_repo(monkeypatch)
    daemon = NetworkDaemon()
    monkeypatch.setattr(deploy.procutil, "docker", daemon)
    monkeypatch.setattr(
        deploy, "_tagged_project_networks",
        lambda *_a, **_kw: pytest.fail("a scoped clean must not sweep other stacks' networks"),
    )
    targets, keeps, errors, identity = deploy._clean_network_targets(
        tmp_path, GLOBAL, [PROJECT_A], tagged=True, stack_scoped=True,
    )
    assert identity == "shared-net"
    assert targets == [f"{PROJECT_A}_default"]
    assert daemon.enumerated == [PROJECT_A]
    assert keeps == {
        "shared-net": "workspace network of this checkout (a scoped clean leaves the other stacks alone)"
    }
    assert errors == []


def test_the_unscoped_clean_still_targets_the_shared_network_and_sweeps(
    tmp_path, monkeypatch
):
    """CONTROLLED-WRONG counterpart: without `stack_scoped` the same call both
    TARGETS the workspace network and runs the tagged sweep."""
    _network_repo(monkeypatch)
    daemon = NetworkDaemon()
    monkeypatch.setattr(deploy.procutil, "docker", daemon)
    swept: list[list[str]] = []
    monkeypatch.setattr(
        deploy, "_tagged_project_networks",
        lambda _root, _config, known: (swept.append(list(known)), ([], []))[1],
    )
    targets, keeps, errors, _identity = deploy._clean_network_targets(
        tmp_path, GLOBAL, [PROJECT_A], tagged=True,
    )
    assert targets == ["shared-net", f"{PROJECT_A}_default"]
    assert keeps == {}
    assert swept == [[PROJECT_A]]


def test_a_scoped_clean_without_a_workspace_network_keeps_nothing(tmp_path, monkeypatch):
    """`stack_scoped` keeps the workspace network only when this checkout HAS one.

    A root whose identity facts name no network keeps nothing and names nothing,
    and still targets only the one stack's own networks.
    """
    monkeypatch.setattr(deploy, "_workspace_identity_network", lambda _root: "")
    monkeypatch.setattr(deploy, "_is_worktree_instance", lambda _root: False)
    daemon = NetworkDaemon()
    monkeypatch.setattr(deploy.procutil, "docker", daemon)
    monkeypatch.setattr(
        deploy, "_tagged_project_networks",
        lambda *_a, **_kw: pytest.fail("a scoped clean must not sweep other stacks' networks"),
    )
    targets, keeps, errors, identity = deploy._clean_network_targets(
        tmp_path, GLOBAL, [PROJECT_A], tagged=True, stack_scoped=True,
    )
    assert identity == ""
    assert targets == [f"{PROJECT_A}_default"]
    assert keeps == {}
    assert errors == []
