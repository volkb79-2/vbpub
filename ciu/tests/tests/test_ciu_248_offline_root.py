"""CIU-248 — a consumer root's OFFLINE lane exists, and the host lane is still
a host lane.

The witness drives a REAL own-root (its own ``ciu.global.defaults.toml.j2``,
one stack, a real render) through ``env generate`` + the STEP-1 bootstrap every
``check``/``render``/``up`` runs + a render, in an environment with NO candidate
Docker socket, NO ``docker`` group and no ``DOCKER_GID``, and asserts that
NOTHING in that path reaches a daemon.

Three properties are asserted together, because separately each can pass while
the feature is broken:

1. the offline root completes and its render BYTES are identical whether or not
   a socket is reachable — offline identity never consults Docker at all;
2. the CONVERSE: the same root without the declaration still refuses, so the
   signal (not the environment) is what changes the behaviour;
3. suppressing the network CREATE does not suppress the S2.2 network CHECK —
   an empty ``DOCKER_NETWORK_INTERNAL`` still hard-fails.

Plus the placeholder rule from the entry: offline identity writes a
``DOCKER_GID`` marked as a placeholder, and a runtime-start verb REFUSES to
consume it (a copied ``ciu.env`` can no longer carry a wrong gid into a mount).
"""
from __future__ import annotations

import grp
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import config_constants, config_model, deploy, engine, procutil  # noqa: E402
from ciu import workspace_env as we  # noqa: E402
from ciu.deploy_pkg.profiles import Profile  # noqa: E402

# CIU-160: ordinary tests pin the DERIVATION to a value; these fixtures exercise
# the real one (a missing endpoint must still refuse), so they put it back.
_REAL_DETECT_DOCKER_GID = we._detect_docker_gid

ROOT_NAME = "offline-demo"

ROOT_GLOBAL = """\
[ciu]
standalone_root = true
require_fqdn = false
require_certs = false
auto_connect_network = false
@@OFFLINE@@

[deploy]
project_name = "offline-demo"
environment_tag = "$INSTANCE_ID"
network_name = "$DOCKER_NETWORK_INTERNAL"
log_level = "INFO"

[deploy.env.shared]
CONTAINER_UID = "$CONTAINER_UID"
CONTAINER_GID = "$CONTAINER_GID"
DOCKER_GID = "$DOCKER_GID"

[deploy.phases.phase_1]
name = "App"
services = [ { path = ".", name = "app", enabled = true } ]
"""

STACK_DEFAULTS = """\
[app]
name = "app"
image = "alpine:3"

[app.ports]
http = "8080:80"
"""

STACK_COMPOSE = """\
services:
  app:
    image: {{ app.image }}
"""

OFFLINE_LINE = "offline = true"


def _write_root(tmp_path: Path, *, offline: bool) -> Path:
    """A minimal but REAL own-root: committed root config, one stack, no render."""
    root = tmp_path / ROOT_NAME
    root.mkdir(parents=True, exist_ok=True)
    (root / deploy.GLOBAL_CONFIG_DEFAULTS).write_text(
        ROOT_GLOBAL.replace("@@OFFLINE@@", OFFLINE_LINE if offline else ""),
        encoding="utf-8",
    )
    (root / deploy.STACK_CONFIG_DEFAULTS).write_text(STACK_DEFAULTS, encoding="utf-8")
    (root / config_constants.CIU_COMPOSE_TEMPLATE).write_text(STACK_COMPOSE, encoding="utf-8")
    return root


def _forget_docker_env(monkeypatch) -> None:
    for key in ("DOCKER_GID", "DOCKER_HOST", "REPO_ROOT", "PHYSICAL_REPO_ROOT", "DOCKER_NETWORK_INTERNAL"):
        monkeypatch.delenv(key, raising=False)


def _no_host_tmp_probe(monkeypatch) -> None:
    """Pin the devcontainer /tmp bind-mount probe, so the lane is host-independent.

    `_detect_host_mdt_tmp` shells out to `docker inspect <devcontainer name>`
    whenever `DEVCONTAINER_NAME`/`HOSTNAME` is set and `HOST_MDT_TMP` is not —
    a cockpit and a lane container differ on exactly that, so
    `no_docker_socket`'s daemon-call assertion would otherwise hold or fail by
    which machine ran the test.
    The probe is a devcontainer convenience for sibling containers' /tmp bind
    mount, not part of the offline identity or of any network/TLS duty, so this
    file pins its no-devcontainer outcome the way three other suites already do.
    """
    monkeypatch.setattr(we, "_detect_host_mdt_tmp", lambda: "")


@pytest.fixture
def no_docker_socket(monkeypatch):
    """No candidate socket, no `docker` group, and no daemon argv is tolerated."""
    _forget_docker_env(monkeypatch)
    _no_host_tmp_probe(monkeypatch)
    monkeypatch.setattr(
        we, "_docker_socket_candidates",
        lambda: [str(Path("/nonexistent-ciu-248") / "docker.sock")],
    )
    monkeypatch.setattr(we, "_detect_docker_gid", _REAL_DETECT_DOCKER_GID)

    def no_group(_name):
        raise KeyError("docker")

    monkeypatch.setattr(grp, "getgrnam", no_group)

    calls: list = []
    real_run = subprocess.run
    real_run_cmd = procutil.run_cmd

    def _record(argv):
        calls.append(argv)
        executable = str(argv[0]) if isinstance(argv, (list, tuple)) and argv else ""
        if Path(executable).name == "docker":
            raise AssertionError(f"daemon call attempted on an offline lane: {argv}")

    def recording_run(argv, *args, **kwargs):
        _record(argv)
        return real_run(argv, *args, **kwargs)

    def recording_run_cmd(argv, *args, **kwargs):
        # CIU-233: the bounded capture seam is where a Docker probe would now
        # appear, so the offline guard must intercept it too.
        _record(argv)
        return real_run_cmd(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", recording_run)
    monkeypatch.setattr(procutil, "run_cmd", recording_run_cmd)
    return calls


def _daemon_calls(calls: list) -> list:
    """Every recorded argv whose executable is `docker`."""
    return [
        argv for argv in calls
        if argv and Path(str(argv[0])).name == "docker"
    ]


@pytest.fixture
def socket_present(monkeypatch):
    """A derivable socket IS reachable — offline identity must still ignore it."""
    _forget_docker_env(monkeypatch)
    _no_host_tmp_probe(monkeypatch)
    monkeypatch.setattr(
        we, "_docker_socket_candidates",
        lambda: ["/var/run/docker.sock"],
    )

    def real_gid_derivation_must_not_run():
        raise AssertionError(
            "[ciu] offline = true must not consult Docker metadata: an offline "
            "render has to be identical whether a socket exists or not"
        )

    monkeypatch.setattr(we, "_detect_docker_gid", real_gid_derivation_must_not_run)


def _bootstrap(root: Path) -> dict:
    """The exact STEP-1 every `check`/`render`/`up` runs, after `env generate`."""
    we.bootstrap_env_init(root)
    we.bootstrap_workspace_env(
        start_dir=root,
        define_root=root,
        defaults_filename=deploy.GLOBAL_CONFIG_DEFAULTS,
        generate_env=False,
        update_cert_permission=False,
        required_keys=we.REQUIRED_KEYS_CORE,
    )
    return dict(os.environ)


def _render(root: Path) -> dict[str, bytes]:
    """The real render path: global chain + `--render-toml` for the stack."""
    global_config = config_model.render_global_chain(root, root)
    selection = [
        {
            "phase_num": 1,
            "phase_key": "phase_1",
            "path": ".",
            "name": "app",
            "service": {"path": ".", "name": "app", "enabled": True},
        }
    ]
    assert deploy.action_render_toml(root, Profile(name=None, config=global_config), selection) == 0
    rendered = {}
    for name in (deploy.GLOBAL_CONFIG_RENDERED, deploy.STACK_CONFIG_RENDERED):
        path = root / name
        rendered[name] = path.read_bytes()
    return rendered


def test_offline_root_generates_checks_and_renders_with_no_docker(tmp_path, no_docker_socket):
    """The entry's close condition: generate + validate + render, no socket."""
    root = _write_root(tmp_path, offline=True)

    env = _bootstrap(root)

    assert (root / we.ENV_FILE_NAME).is_file()
    assert env["DOCKER_GID"] == we.OFFLINE_GID_PLACEHOLDER
    # S2.2 still validated: the network key is present and non-empty.
    assert env["DOCKER_NETWORK_INTERNAL"]
    assert _daemon_calls(no_docker_socket) == [], "the offline lane must run zero daemon commands"

    rendered = _render(root)
    assert b"DOCKER_GID" in rendered[deploy.GLOBAL_CONFIG_RENDERED]
    assert b"alpine:3" in rendered[deploy.STACK_CONFIG_RENDERED]
    assert _daemon_calls(no_docker_socket) == [], "the render must run zero daemon commands"


def test_offline_render_is_identical_when_a_socket_is_present(tmp_path, no_docker_socket, socket_present, monkeypatch):
    """Offline render bytes do not depend on Docker availability."""
    root = _write_root(tmp_path, offline=True)
    _bootstrap(root)
    without_socket = _render(root)

    # Same root, same files, but a socket IS reachable this time.
    monkeypatch.setenv("DOCKER_HOST", "unix:///var/run/docker.sock")
    _bootstrap(root)
    with_socket = _render(root)

    assert with_socket == without_socket, (
        "a render inside [ciu] offline = true must be identical whether or not "
        "a Docker socket is reachable"
    )


def test_host_root_without_the_declaration_still_requires_a_socket(tmp_path, no_docker_socket):
    """The converse: no declaration ⇒ the host lane keeps the hard refusal."""
    root = _write_root(tmp_path, offline=False)

    with pytest.raises(we.DockerGidUnavailableError) as err:
        we.bootstrap_env_init(root)

    text = str(err.value)
    assert "DOCKER_GID not found" in text
    assert "offline" in text, "the remedy must name the offline declaration"
    assert _daemon_calls(no_docker_socket) == []


def test_offline_mode_suppresses_the_create_but_not_the_network_check(tmp_path, no_docker_socket, monkeypatch):
    """S2.2 survives: an empty DOCKER_NETWORK_INTERNAL is still a hard failure."""
    root = _write_root(tmp_path, offline=True)
    monkeypatch.setattr(
        we, "_compute_network_name",
        lambda *a, **k: {
            "REPO_NAME": ROOT_NAME,
            "INSTANCE_ID": "offline-demo-instance",
            "DOCKER_NETWORK_INTERNAL": "",
        },
    )

    we.bootstrap_env_init(root)  # generation itself must not invent a network

    with pytest.raises(we.WorkspaceEnvError) as err:
        we.ensure_workspace_env(we.REQUIRED_KEYS_CORE)
    assert "DOCKER_NETWORK_INTERNAL" in str(err.value)
    assert _daemon_calls(no_docker_socket) == []


def test_runtime_verb_refuses_the_offline_placeholder_gid(tmp_path, no_docker_socket, monkeypatch):
    """The placeholder is written as a marker, and `ciu up` refuses to consume it."""
    root = _write_root(tmp_path, offline=True)
    _bootstrap(root)
    monkeypatch.setenv("SKIP_DEPENDENCY_CHECK", "1")
    monkeypatch.setenv("CIU_SKIP_DOOD_PREFLIGHT", "1")

    with pytest.raises(we.WorkspaceEnvError) as err:
        engine.main_execution(working_dir=root, define_root=root, yes=True)

    text = str(err.value)
    assert "[ciu] offline = true" in text
    assert "ciu env generate --online" in text
    assert _daemon_calls(no_docker_socket) == []


def test_online_flag_derives_a_real_gid_for_the_host_lane(tmp_path, monkeypatch):
    """`--online` is the explicit per-invocation escape, and only that."""
    root = _write_root(tmp_path, offline=True)
    _forget_docker_env(monkeypatch)

    # The offline declaration is still in the root's committed config; the
    # flag, not the environment, is what changes the behaviour.
    monkeypatch.setattr(we, "_detect_docker_gid", lambda: "2751")
    we.bootstrap_env_init(root, online=True)

    assert os.environ["DOCKER_GID"] == "2751"


def test_a_dry_run_invocation_suppresses_the_daemon_effects(tmp_path, monkeypatch):
    """`--dry-run` must create nothing, whatever the root declares (sub-ask 4).

    The `--generate-env --dry-run` path used to reach both S2.8 side effects.
    This pins the INVOCATION-level suppression, and its converse on the same
    root, so the two cannot collapse into "the test environment never runs them".
    """
    root = _write_root(tmp_path, offline=False)   # a HOST root: declares nothing
    _forget_docker_env(monkeypatch)
    monkeypatch.setattr(we, "_detect_docker_gid", lambda: "2751")

    effects: list[str] = []
    monkeypatch.setattr(
        we, "ensure_workspace_network", lambda *_a, **_k: effects.append("network")
    )
    monkeypatch.setattr(we, "_check_tls_access", lambda: effects.append("tls"))

    we.bootstrap_env_init(root, offline=True)
    assert effects == [], "a dry run must create no network and run no TLS probe"
    assert we.offline_declared(root) is False, "the root itself declared nothing"

    # Converse: the same root, same identity, WITHOUT the invocation override.
    we.bootstrap_env_init(root)
    assert effects == ["network", "tls"], "the real path still performs them"


def test_an_unreadable_root_config_is_not_offline(tmp_path, monkeypatch):
    """An unreadable marker is not a declaration: the walk continues, nothing turns on."""
    root = _write_root(tmp_path, offline=True)

    def unreadable(*_args, **_kwargs):
        raise OSError("permission denied")

    monkeypatch.setattr(Path, "read_text", unreadable)

    assert we.offline_declared(root) is False


def test_generate_ciu_env_detects_the_declaration_when_the_caller_does_not(
    tmp_path, no_docker_socket
):
    """`offline=None` is the detection path a direct caller (a worktree) uses.

    The generated fact is the two DOCUMENTS this call writes, not the ambient
    environment: `generate_ciu_env` is the side-effect-light writer (see its own
    docstring, and `bootstrap_env_init`'s "write file only ... this function
    composes the duties"). The invocation-level agreement between the
    environment and the file belongs to the entry point that composes it, which
    seeds `os.environ` from the record right after writing
    (`bootstrap_env_init` -> `seed_generated_env`); the offline root's version of
    that property is `test_offline_root_generates_checks_and_renders_with_no_docker`.

    With no candidate socket and no `docker` group, the placeholder can only
    come from the DECLARATION (without detection the gid derivation raises),
    and it has to land in the machine-facts record, because that record is what
    later seeds the environment (CIU-160 removed the ``ciu.env`` export of
    ``DOCKER_GID``; that file is no longer one of the destinations).
    """
    root = _write_root(tmp_path, offline=True)

    env_path = we.generate_ciu_env(root)

    assert "DOCKER_GID" not in we.parse_workspace_env(env_path), (
        "CIU-160: the ciu.env writer emits no DOCKER_GID key"
    )
    assert we.read_generated_machine_facts(root)["docker_gid"] == we.OFFLINE_GID_PLACEHOLDER
    assert _daemon_calls(no_docker_socket) == []
