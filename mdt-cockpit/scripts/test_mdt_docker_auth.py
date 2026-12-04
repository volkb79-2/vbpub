"""mdt-docker-auth against scripted helpers, sockets and a fake docker CLI.

The script has no .py suffix (like mdt-perms and mdt-tmux), so it is loaded as
a module. Every test drives the real code with fake helper binaries, a real
temporary config, and a fake `docker` for `login`; the classes under test are
the ones the measurement of 2026-12-04 produced:

* a `credsStore` whose helper answers for the origin window only, so a shell
  exporting another generation's `$REMOTE_CONTAINERS_IPC` gets exit 255 on
  every lookup while the config says a login exists (`env`, not `ok`);
* a store whose socket is gone entirely (`failing`; repair detaches it);
* a working store (`ok`, repair logs in through it and writes nothing to auths);
* precedence: an `auths` entry does not make a failing store `ok` (docker
  consults the store first - SM-01).
"""
from __future__ import annotations

import base64
import importlib.machinery
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_LOADER = importlib.machinery.SourceFileLoader("mdt_docker_auth", str(ROOT / "scripts" / "mdt-docker-auth.py"))
SPEC = importlib.util.spec_from_loader("mdt_docker_auth", _LOADER)
mdt_docker_auth = importlib.util.module_from_spec(SPEC)
sys.modules["mdt_docker_auth"] = mdt_docker_auth
_LOADER.exec_module(mdt_docker_auth)

GEN_A = "11111111-2222-3333-4444-555555555555"
GEN_B = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def helper_script(directory: Path, generation: str, *, delivers: bool) -> Path:
    """A helper that answers only when $REMOTE_CONTAINERS_IPC is ITS generation and delivers
    only when `delivers` (a store that answers `list` but whose `get` returns the seed, like
    an older window). Every other invocation exits 255 like the real shim."""
    target = directory / f"docker-credential-dev-containers-{generation}"
    listing = ('{"ghcr.io":"someone","docker.io":"hubuser"}' if delivers
               else '{"ghcr.io":"someone"}')
    target.write_text(
        "#!/bin/sh\n"
        f"gen={generation}\n"
        'case "$REMOTE_CONTAINERS_IPC" in\n'
        '  */vscode-remote-containers-ipc-$gen.sock) ;;\n'
        '  *) exit 255 ;;\n'
        "esac\n"
        'case "$1" in\n'
        f"  list) printf '%s\\n' '{listing}' ;;\n"
        '  get) printf \'{"ServerURL":"docker.io","Username":"hubuser","Secret":"from-store"}\' ;;\n'
        "esac\n",
        encoding="utf-8",
    )
    target.chmod(0o755)
    return target


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """A private HOME/DOCKER_CONFIG, PATH carrying the fake helpers, a fake docker, and the
    sockets a generation's helper accepts (created as plain files: the checks only stat/exec)."""
    home = tmp_path / "home"
    docker = home / ".docker"
    docker.mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    realpath = os.environ["PATH"]
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{bindir}:{realpath}")
    monkeypatch.delenv("DOCKER_CONFIG", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local/state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    for generation in (GEN_A, GEN_B):
        Path("/tmp", f"vscode-remote-containers-ipc-{generation}.sock").touch(exist_ok=True)
    yield {"home": home, "config": docker / "config.json", "bin": bindir}
    for generation in (GEN_A, GEN_B):
        Path("/tmp", f"vscode-remote-containers-ipc-{generation}.sock").unlink(missing_ok=True)


def write_config(path: Path, **keys) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(keys, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o644)


def loader_module(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path.resolve()))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module


# ── classify ──────────────────────────────────────────────────────────────
def test_a_working_store_is_ok_from_its_own_window(env, monkeypatch):
    helper_script(env["bin"], GEN_A, delivers=True)
    write_config(env["config"], credsStore=f"dev-containers-{GEN_A}")
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_A}.sock")
    state, detail = mdt_docker_auth.classify(mdt_docker_auth.load_config(env["config"]))
    assert state == "ok", detail


def test_a_store_from_another_window_is_env_not_ok(env, monkeypatch):
    """The measured failure: list answers for the store's window, this shell has the other's socket."""
    helper_script(env["bin"], GEN_A, delivers=True)
    write_config(env["config"], credsStore=f"dev-containers-{GEN_A}")
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_B}.sock")
    state, detail = mdt_docker_auth.classify(mdt_docker_auth.load_config(env["config"]))
    assert state == "env", detail
    assert GEN_A in detail


def test_a_store_whose_socket_is_gone_is_failing(env, monkeypatch):
    helper_script(env["bin"], GEN_A, delivers=True)
    Path("/tmp", f"vscode-remote-containers-ipc-{GEN_A}.sock").unlink()
    write_config(env["config"], credsStore=f"dev-containers-{GEN_A}")
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_B}.sock")
    state, detail = mdt_docker_auth.classify(mdt_docker_auth.load_config(env["config"]))
    assert state == "failing"
    assert "exit 255" in detail


def test_an_auths_entry_does_not_make_a_failing_store_ok(env, monkeypatch):
    """SM-01: docker consults the store first; a login in auths cannot paper over it."""
    helper_script(env["bin"], GEN_A, delivers=True)
    Path("/tmp", f"vscode-remote-containers-ipc-{GEN_A}.sock").unlink()
    auth = base64.b64encode(b"hubuser:tok").decode()
    write_config(env["config"], credsStore=f"dev-containers-{GEN_A}",
                 auths={"https://index.docker.io/v1/": {"auth": auth}})
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_B}.sock")
    assert mdt_docker_auth.classify(mdt_docker_auth.load_config(env["config"]))[0] == "failing"


def test_inline_auths_without_a_store_is_ok_inline(env):
    auth = base64.b64encode(b"hubuser:tok").decode()
    write_config(env["config"], auths={"docker.io": {"auth": auth}})
    assert mdt_docker_auth.classify(mdt_docker_auth.load_config(env["config"]))[0] == "ok-inline"


def test_no_config_is_absent(env):
    assert mdt_docker_auth.classify({}) [0] == "absent"


def test_an_invalid_store_name_is_unknown_and_never_echoed(env):
    write_config(env["config"], credsStore="bad name; rm -rf /")
    state, detail = mdt_docker_auth.classify(mdt_docker_auth.load_config(env["config"]))
    assert state == "unknown"
    assert "rm -rf" not in detail


# ── env ───────────────────────────────────────────────────────────────────
def test_env_prints_the_configured_generation_only_when_this_shell_differs(env, monkeypatch, capsys):
    write_config(env["config"], credsStore=f"dev-containers-{GEN_A}")
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_B}.sock")
    assert mdt_docker_auth.main(["env"]) == 0
    assert f"REMOTE_CONTAINERS_IPC='/tmp/vscode-remote-containers-ipc-{GEN_A}.sock'" in capsys.readouterr().out
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_A}.sock")
    mdt_docker_auth.main(["env"])
    assert capsys.readouterr().out == ""


def test_env_falls_back_to_this_shell_after_a_repair_left_no_store(env, monkeypatch, capsys):
    write_config(env["config"], auths={})
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_B}.sock")
    assert mdt_docker_auth.main(["env"]) == 0
    assert capsys.readouterr().out == ""      # this shell already serves that generation


def test_env_rewrites_only_the_generation_in_the_exported_literal(env, monkeypatch, capsys):
    """VS Code exports a literal socket path (here under a prefix and a private suffix, as
    the far side spells it); the store's generation replaces the encoded one, the rest stays."""
    write_config(env["config"], credsStore=f"dev-containers-{GEN_A}")
    encoded = f"/run/hook/vscode-remote-containers-ipc-{GEN_B}.sock.private"
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", encoded)
    assert mdt_docker_auth.main(["env"]) == 0
    line = capsys.readouterr().out.strip()
    assert line == (f"export REMOTE_CONTAINERS_IPC='"
                    f"/run/hook/vscode-remote-containers-ipc-{GEN_A}.sock.private'")


def test_check_quiet_records_the_state(env, monkeypatch):
    write_config(env["config"], auths={"docker.io": {"auth": "x"}})
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_A}.sock")
    assert mdt_docker_auth.main(["check", "--record", "--quiet"]) == 0
    payload = json.loads((env["home"] / ".local/state/mdt/docker-auth.json").read_text())
    assert payload["state"] == "ok-inline"


# ── repair ────────────────────────────────────────────────────────────────
def fake_docker(bindir: Path, log: Path, code: int = 0) -> None:
    target = bindir / "docker"
    target.write_text(
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >> {log}\n'
        "cat >/dev/null\n"  # stdin: the token, deliberately not recorded
        f"exit {code}\n",
        encoding="utf-8",
    )
    target.chmod(0o755)


def credentials_file(home: Path) -> Path:
    target = home / ".config/dockerhub/credentials.env"
    target.parent.mkdir(parents=True)
    target.write_text("# test\nexport DOCKERHUB_USERNAME=hubuser\nexport DOCKERHUB_TOKEN=secret-token\n")
    target.chmod(0o600)
    return target


def test_repair_detaches_a_dead_store_then_logs_into_auths(env, monkeypatch, capsys):
    helper_script(env["bin"], GEN_A, delivers=True)
    Path("/tmp", f"vscode-remote-containers-ipc-{GEN_A}.sock").unlink()
    write_config(env["config"], credsStore=f"dev-containers-{GEN_A}")
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_B}.sock")
    log = env["home"] / "docker.log"
    fake_docker(env["bin"], log)

    def fake_login(user, token, env_value):
        # docker writes the entry itself when no store is configured
        write_config(env["config"], auths={"https://index.docker.io/v1/": {"auth": "written"}})
        return 0, "ok"

    monkeypatch.setattr(mdt_docker_auth, "_login", fake_login)
    assert mdt_docker_auth.main(["repair", "--source", str(credentials_file(env["home"]))]) == 0
    config = json.loads(env["config"].read_text())
    assert "credsStore" not in config
    assert stat.S_IMODE(env["config"].stat().st_mode) == 0o600
    backups = list(env["config"].parent.glob("config.json.bak-*"))
    assert backups and stat.S_IMODE(backups[0].stat().st_mode) == 0o600
    assert capsys.readouterr().out.count("detached") == 1


def test_repair_with_a_working_store_logs_in_through_it_and_keeps_it(env, monkeypatch):
    helper_script(env["bin"], GEN_A, delivers=True)
    write_config(env["config"], credsStore=f"dev-containers-{GEN_A}")
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_B}.sock")
    calls = []

    def fake_login(user, token, env_value):
        calls.append((user, token, env_value))
        return 0, "ok"

    monkeypatch.setattr(mdt_docker_auth, "_login", fake_login)
    assert mdt_docker_auth.main(["repair", "--source", str(credentials_file(env["home"]))]) == 0
    # state was `env`: log in through the store's own socket, do not detach it
    assert calls == [("hubuser", "secret-token", f"/tmp/vscode-remote-containers-ipc-{GEN_A}.sock")]
    assert json.loads(env["config"].read_text())["credsStore"] == f"dev-containers-{GEN_A}"
    assert not list(env["config"].parent.glob("config.json.bak-*"))


def test_repair_dry_run_changes_nothing(env, monkeypatch, capsys):
    write_config(env["config"], credsStore=f"dev-containers-{GEN_A}")
    monkeypatch.setenv("REMOTE_CONTAINERS_IPC", f"/tmp/vscode-remote-containers-ipc-{GEN_B}.sock")
    before = env["config"].read_text()
    assert mdt_docker_auth.main(["repair", "--source", str(credentials_file(env["home"])), "--dry-run"]) == 0
    assert env["config"].read_text() == before
    assert "hubuser" in capsys.readouterr().out


def test_repair_needs_both_credential_values_and_prints_no_secret(env, capsys):
    source = env["home"] / ".config/dockerhub/credentials.env"
    source.parent.mkdir(parents=True)
    source.write_text("DOCKERHUB_USERNAME=only\n")
    assert mdt_docker_auth.main(["repair", "--source", str(source)]) == 2
    assert "secret" not in capsys.readouterr().err.lower()


def test_repair_already_ok_is_a_no_op(env):
    auth = base64.b64encode(b"hubuser:tok").decode()
    write_config(env["config"], auths={"docker.io": {"auth": auth}})
    assert mdt_docker_auth.main(["repair", "--source", str(credentials_file(env["home"]))]) == 0


# ── sessions ──────────────────────────────────────────────────────────────
def test_sessions_lists_stale_generations_and_never_kills_without_the_flag(env, monkeypatch, capsys):
    fake_proc = env["home"] / "proc"
    for pid, generation in ((11, GEN_A), (22, GEN_B)):
        entry = fake_proc / str(pid)
        entry.mkdir(parents=True)
        (entry / "cmdline").write_bytes(
            f"/node\0/tmp/vscode-remote-containers-server-{generation}.js\0".encode())
    Path("/tmp", f"vscode-remote-containers-ipc-{GEN_B}.sock").unlink()
    mocked = mdt_docker_auth.server_generations.__wrapped__ if hasattr(
        mdt_docker_auth.server_generations, "__wrapped__") else mdt_docker_auth.server_generations
    monkeypatch.setattr(mdt_docker_auth, "server_generations", lambda root=Path("/proc"): mocked(fake_proc))
    killed = []
    monkeypatch.setattr(mdt_docker_auth.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    assert mdt_docker_auth.main(["sessions"]) == 0
    assert killed == []          # reporting never signals
    out = capsys.readouterr().out
    assert "stale" in out and GEN_B in out


def test_check_for_tests_never_calls_get(env, monkeypatch):
    """Read-only invariant: `get` returns the secret, so the script must not use it anywhere."""
    text = (ROOT / "scripts" / "mdt-docker-auth.py").read_text()
    assert '"get"' not in text and "'get'" not in text
