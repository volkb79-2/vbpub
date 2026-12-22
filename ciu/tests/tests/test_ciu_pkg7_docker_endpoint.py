"""PKG-7 / CIU-160 + CIU-239: the Docker endpoint is DERIVED, not exported.

Invariant (SPEC S2.2): the Docker group id is a property of the ENDPOINT, not
of this host's ``/etc/group``. Two endpoints may legitimately belong to
different groups; the one that matters is the socket the client will use.

Every oracle here states its NEGATIVE half too — a witness that cannot fail on
the condition's absence is not a witness:

- the derived gid is the real socket's own group, and it follows whatever
  number the socket carries (so a hard-coded ``2751`` fails);
- the host's group NAME is never consulted (``getgrnam`` is a counter here);
- an exported ``DOCKER_GID`` is not an escape: with no socket the command still
  refuses, naming every path tried and both supported remedies;
- ``ciu.env`` no longer carries the key, and the derived fact reaches a later
  bootstrap through the machine-facts record instead;
- ``ciu worktree create`` completes without a gid and says so BEFORE any Git
  side effect, while a refusal at that same point leaves no directory, no
  branch and no record behind.
"""
from __future__ import annotations

import grp
import os
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import worktree, workspace_env  # noqa: E402
from test_ciu_worktree import fake_generate_env, tmp_repo  # noqa: E402,F401

# The suite pins the DERIVATION for ordinary tests (conftest
# `_default_docker_gid`); every test in this file is ABOUT that derivation, so
# it runs the real function, captured here before any fixture applies its patch.
_REAL_DETECT_DOCKER_GID = workspace_env._detect_docker_gid


def _git(args, cwd):
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)


def _bound_socket(path: Path) -> Path:
    """A REAL AF_UNIX socket at *path* — a derivation, not a stub.

    ``stat`` of it answers with the group the kernel gave the file, which is the
    only thing the derivation is allowed to read.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(str(path))
    finally:
        sock.close()
    return path


@pytest.fixture(autouse=True)
def _no_docker_inputs(monkeypatch):
    """Neither input this package removes may leak in from the runner.

    Also puts the REAL derivation back: the suite pins it to a constant for
    ordinary tests, and a constant is exactly what these witnesses must not see.
    """
    for name in ("DOCKER_GID", "DOCKER_HOST", workspace_env.DOCKER_GID_OPTIONAL_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(workspace_env, "_detect_docker_gid", _REAL_DETECT_DOCKER_GID)


@pytest.fixture
def group_name_recorder(monkeypatch):
    """Records every ``getgrnam`` call; CIU must never make one (CIU-160)."""
    calls: list[str] = []

    def record(name, *args, **kwargs):
        calls.append(name)
        raise KeyError(name)

    monkeypatch.setattr(grp, "getgrnam", record)
    return calls


class TestDerivedFromTheEffectiveSocket:
    def test_a_real_socket_yields_its_own_group(self, tmp_path, monkeypatch, group_name_recorder):
        """A plain install with no mdt-docker group and no cockpit (operator criterion).

        The socket is real and its group is the kernel's, so a hard-coded 2751
        fails here on every host whose temporary directory is not group 2751
        (the gate's is not); the `stat`-override case below kills any constant
        outright. The group NAME lookup is never made — the negative half.
        """
        sock_path = _bound_socket(tmp_path / "docker.sock")
        monkeypatch.setenv("DOCKER_HOST", f"unix://{sock_path}")

        derived = workspace_env._detect_docker_gid()

        assert derived == str(sock_path.stat().st_gid)
        assert group_name_recorder == [], "the host's `docker` group must not be consulted"

    def test_the_socket_number_is_used_verbatim_not_a_constant(self, tmp_path, monkeypatch):
        """Whatever the endpoint's group is, that is the answer.

        Companion to the real-socket case: it pins the ARITHMETIC (the value
        comes from the stat'd file) rather than this host's accidental group.
        """
        sock_path = _bound_socket(tmp_path / "docker.sock")
        monkeypatch.setenv("DOCKER_HOST", f"unix://{sock_path}")
        real_stat = Path.stat
        statted: list[str] = []

        def controlled_stat(path, *args, **kwargs):
            statted.append(str(path))
            if str(path) == str(sock_path):
                return SimpleNamespace(st_gid=12345)
            return real_stat(path, *args, **kwargs)

        monkeypatch.setattr(Path, "stat", controlled_stat)

        assert workspace_env._detect_docker_gid() == "12345"
        assert statted == [str(sock_path)], "the answer is the ENDPOINT's own file"

    def test_docker_host_wins_then_the_client_default_then_the_relay(self, tmp_path, monkeypatch):
        sock_path = _bound_socket(tmp_path / "relay.sock")
        monkeypatch.setenv("DOCKER_HOST", f"unix://{sock_path}")
        assert workspace_env._docker_socket_candidates() == [
            str(sock_path), "/var/run/docker.sock", "/var/run/docker-host.sock",
        ]

    def test_an_ignored_export_is_named_once_when_it_disagrees(self, tmp_path, monkeypatch, capsys):
        """No alias: the input is ignored — never silently honoured, never silent."""
        sock_path = _bound_socket(tmp_path / "docker.sock")
        monkeypatch.setenv("DOCKER_HOST", f"unix://{sock_path}")
        monkeypatch.setenv("DOCKER_GID", "2751")

        derived = workspace_env._detect_docker_gid()

        captured = capsys.readouterr()
        assert derived == str(sock_path.stat().st_gid)
        assert derived != "2751", "the exported input must not win"
        assert captured.err.count("[WARN]") == 1 and "IGNORED" in captured.err, (
            "one WARNING per derivation, not one per candidate, and not silence"
        )
        assert captured.out == "", (
            "the notice must not pollute stdout: a caller's stdout may be a "
            "single JSON document or a 'silent' contract"
        )

    def test_an_agreeing_export_adds_no_noise(self, tmp_path, monkeypatch, capsys):
        sock_path = _bound_socket(tmp_path / "docker.sock")
        monkeypatch.setenv("DOCKER_HOST", f"unix://{sock_path}")
        monkeypatch.setenv("DOCKER_GID", str(sock_path.stat().st_gid))

        assert workspace_env._detect_docker_gid() == str(sock_path.stat().st_gid)
        assert "IGNORED" not in capsys.readouterr().err


class TestTheAbsentEndpoint:
    def test_refusal_names_every_path_and_both_escapes(self, monkeypatch, capsys):
        """NEGATIVE half of the derivation: no socket ⇒ a refusal, not a guess.

        A stale exported ``DOCKER_GID`` is present here on purpose: it must not
        be an escape (the input is gone), and the text must not advise one.
        """
        monkeypatch.setattr(
            workspace_env, "_docker_socket_candidates",
            lambda: ["/tmp/none-a.sock", "/tmp/none-b.sock"],
        )
        monkeypatch.setenv("DOCKER_GID", "994")

        with pytest.raises(workspace_env.DockerGidUnavailableError) as err:
            workspace_env._detect_docker_gid()

        text = str(err.value)
        assert "DOCKER_GID not found" in text
        for path in ("/tmp/none-a.sock", "/tmp/none-b.sock"):
            assert path in text, f"the refusal must name the path it tried: {path}"
        assert "DOCKER_HOST=unix://" in text, "escape 1: point at the endpoint"
        assert "offline = true" in text, "escape 2: a render-only root needs no gid"
        assert "export DOCKER_GID=" not in text, "the input has no alias and no remedy"
        assert capsys.readouterr().out == "", "a refusal is not an INFO-only path"

    def test_an_unstatable_socket_names_the_path_and_the_os_error(self, monkeypatch):
        monkeypatch.setattr(
            workspace_env, "_docker_socket_candidates",
            lambda: ["/tmp/unreadable.sock", "/tmp/none-b.sock"],
        )
        real_exists = Path.exists

        def exists(path):
            return str(path) == "/tmp/unreadable.sock" or real_exists(path)

        def stat(path, *args, **kwargs):
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(Path, "exists", exists)
        monkeypatch.setattr(Path, "stat", stat)

        with pytest.raises(workspace_env.DockerGidUnavailableError) as err:
            workspace_env._detect_docker_gid()

        text = str(err.value)
        assert "/tmp/unreadable.sock" in text and "Permission denied" in text
        assert "offline = true" in text


class TestTheGeneratedRecord:
    def _stub(self, monkeypatch):
        monkeypatch.setenv("ENV_TYPE", "native")
        monkeypatch.setenv("PUBLIC_FQDN", "localhost")
        monkeypatch.setattr(workspace_env, "_detect_physical_repo_root", lambda root: root)
        monkeypatch.setattr(workspace_env, "_detect_host_mdt_tmp", lambda: "")

    def test_env_generate_writes_no_key_and_the_fact_still_reaches_the_environment(
        self, tmp_path, monkeypatch, group_name_recorder
    ):
        """CIU-160's removal, end to end: no ciu.env key, fact still seeded.

        The removal is only safe because the machine-facts record carries the
        derived ``docker_gid`` and a later bootstrap seeds it — asserted here,
        because deleting the key without that half would silently drop hostdir
        ownership.
        """
        self._stub(monkeypatch)
        sock_path = _bound_socket(tmp_path / "host" / "docker.sock")
        monkeypatch.setenv("DOCKER_HOST", f"unix://{sock_path}")
        expected = str(sock_path.stat().st_gid)

        env_path = workspace_env.generate_ciu_env(tmp_path)

        assert "DOCKER_GID" not in env_path.read_text(encoding="utf-8"), (
            "the ciu.env writer emits no DOCKER_GID key (the input is gone, no alias)"
        )
        assert group_name_recorder == [], (
            "CIU-160 removed getgrnam(\"docker\") from the derivation"
        )
        assert workspace_env.read_generated_machine_facts(tmp_path)["docker_gid"] == expected

        os.environ.pop("DOCKER_GID", None)
        workspace_env.seed_generated_env(tmp_path)
        assert os.environ["DOCKER_GID"] == expected, (
            "the derived fact must reach a child/template environment via the record"
        )


class TestWorktreeCreate:
    """CIU-239's remaining arm: `create` on a root that needs no gid."""

    def test_create_completes_without_a_gid_and_reports_it_first(
        self, tmp_repo, fake_generate_env, monkeypatch, capsys
    ):
        """`create` completes without a gid (CIU-161's contract, unchanged).

        What was wrong is the ORDER and the WORDING: the operator used to learn
        it after the checkout existed, from a message advising an exported
        ``DOCKER_GID``. The line must appear, name the path tried and the
        ``offline`` escape, and create must not advise the removed input.
        """
        monkeypatch.setattr(
            workspace_env, "_docker_socket_candidates",
            lambda: ["/nonexistent-ciu-239/docker.sock"],
        )

        record = worktree.create(tmp_repo, "no-gid-239", branch="no-gid-239")

        captured = capsys.readouterr()
        assert "preparing this worktree without a Docker group id" in captured.out
        assert "/nonexistent-ciu-239/docker.sock" in captured.out
        assert "offline = true" in captured.out
        assert "export DOCKER_GID=" not in captured.out
        assert "partial allocation" not in captured.err

        assert record.state == "ready"
        assert record.branch == "no-gid-239"
        assert Path(record.git_worktree_path).is_dir()
        assert "no-gid-239" in _git(
            ["branch", "--format=%(refname:short)"], tmp_repo
        ).stdout.split()

    def test_the_endpoint_check_runs_before_the_git_family_touches_anything(
        self, tmp_repo, fake_generate_env, monkeypatch, capsys
    ):
        """ORDERING, positively: at the moment the endpoint is checked, nothing exists.

        The real preflight runs; only the derivation it calls is a spy that
        records the Git family's state and then answers "no endpoint". So this
        fails if the call site is ever moved below any creation step — which is
        what the ticket measured (the operator learned it after the checkout
        and both records existed).
        """
        display = "ordered-239"
        observed: dict[str, object] = {}

        def spy() -> str:
            observed["worktrees_dir"] = (tmp_repo / ".worktrees").exists()
            observed["branches"] = _git(
                ["branch", "--format=%(refname:short)"], tmp_repo
            ).stdout.split()
            observed["record"] = worktree.find_instance_record(tmp_repo, display) is not None
            raise workspace_env.DockerGidUnavailableError("no endpoint")

        monkeypatch.setattr(workspace_env, "_detect_docker_gid", spy)

        record = worktree.create(tmp_repo, display, branch=display)

        assert observed == {
            "worktrees_dir": False, "branches": ["main"], "record": False,
        }, f"the endpoint is checked before any Git work: {observed}"
        assert "preparing this worktree without a Docker group id" in capsys.readouterr().out
        assert record.state == "ready"

    def test_an_offline_root_gets_no_endpoint_report_at_all(
        self, tmp_repo, fake_generate_env, monkeypatch, capsys
    ):
        """A root that declares `[ciu] offline = true` needs no socket (CIU-248).

        The preflight must not even ask: the declaration is read as text from
        the root's own committed defaults, before any derivation. Otherwise an
        offline lane would still print a Docker remedy it does not need.
        """
        (tmp_repo / "ciu.global.defaults.toml.j2").write_text(
            "[ciu]\noffline = true\n", encoding="utf-8"
        )
        assert _git(["commit", "-am", "offline"], tmp_repo).returncode == 0
        monkeypatch.setattr(
            workspace_env, "_docker_socket_candidates",
            lambda: ["/nonexistent-ciu-248/docker.sock"],
        )

        record = worktree.create(tmp_repo, "offline-248", branch="offline-248")

        captured = capsys.readouterr()
        assert "without a Docker group id" not in captured.out + captured.err
        assert record.state == "ready"

    def test_the_endpoint_check_runs_before_the_git_family_touches_anything_NEGATIVE(
        self, tmp_repo, fake_generate_env, monkeypatch
    ):
        """NEGATIVE half: a refusal at that same point leaves NOTHING behind.

        The refusal reason is stubbed (the shipped path reports instead of
        refusing, see the test above); what is under test is the CALL SITE. The
        filesystem is inspected afterwards, not the code: no worktree directory,
        no branch, no CIU record, no shared worktree entry.
        """
        display = "refused-239"

        def refuse(_repo_root):
            raise workspace_env.DockerGidUnavailableError("no endpoint")

        monkeypatch.setattr(worktree, "_report_docker_endpoint_for_preparation", refuse)

        with pytest.raises(workspace_env.DockerGidUnavailableError):
            worktree.create(tmp_repo, display, branch=display)

        assert not (tmp_repo / ".worktrees" / display).exists(), "no worktree directory"
        assert display not in _git(
            ["branch", "--format=%(refname:short)"], tmp_repo
        ).stdout.split(), "no branch"
        assert worktree.find_instance_record(tmp_repo, display) is None, "no CIU record"
        assert "worktrees" not in _git(["worktree", "list"], tmp_repo).stdout.replace(
            str(tmp_repo), ""
        ), "no shared worktree entry"
        instances = tmp_repo / ".git" / ".workspace-instances"
        assert not instances.exists() or not list(instances.iterdir()), (
            "no shared allocation record"
        )
