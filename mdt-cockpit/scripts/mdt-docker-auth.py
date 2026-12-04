#!/usr/bin/env python3
"""mdt-docker-auth - keep the Docker credential source working in a devcontainer.

Measured in this devcontainer on 2026-12-04, and the reason this tool exists:
VS Code Dev Containers writes a credential helper of *its own window's*
generation into `~/.docker/config.json` as `credsStore`. The helper is a shim
that forwards the request over the Unix socket named by
`$REMOTE_CONTAINERS_IPC` to that window's server process - and the server only
answers requests from the generation it serves. With several VS Code windows
attached to one devcontainer, the window that connected last owns
`config.json`; a terminal belonging to an older window exports the *other*
generation's socket, so every credential lookup there fails with
`error getting credentials - err: exit status 255`. Plain pulls and every
BuildKit base-image resolve fail with it, and `docker login` cannot store
anywhere.

The store itself is a full credential store when reached with the right
socket (measured: `store`, `get`, `erase`, `list` all work), and a
`credsStore` outranks the config's own `auths` (docker/cli
`resolveAuthConfigFromImage`), so no inline login can paper over a broken
helper. This tool therefore repairs the *environment* rather than the config:

* `env` prints the export line that points `REMOTE_CONTAINERS_IPC` at the
  generation `config.json` names, when this shell points elsewhere and that
  socket answers; `customization/profile.sh` applies it to interactive shells.
* `check` classifies the source, probing the helper the way docker will call
  it (this shell's env first, then the configured generation's), with `list`
  only - `get` returns the secret and is never used. `--record` writes the
  state file `mdt doctor` reads.
* `repair --source PATH` logs in once from `DOCKERHUB_USERNAME` /
  `DOCKERHUB_TOKEN` in an estate credential file (values never printed) -
  through the configured store's socket while it is reachable, so the login
  lives in Docker's own credential store. Only a store whose socket is gone
  entirely is detached (0600 backup first) and the login written to `auths`.
* `sessions` lists the Dev Containers server generations and whether their
  socket still answers; `--end-stale` SIGTERMs the ones that do not (the leak
  that makes every later window's helper fail).

Exit codes: 0 ok / action done; 1 failing; 2 no login configured (and none
derivable); 3 usage.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HUB_URLS = {
    "docker.io",
    "index.docker.io",
    "registry-1.docker.io",
    "registry.hub.docker.com",
    "https://index.docker.io/v1/",
    "https://docker.io",
    "https://registry-1.docker.io",
}
STORE_NAME = re.compile(r"[A-Za-z0-9_.-]{1,64}")
GENERATION_PREFIX = "dev-containers-"
SERVER_JS = re.compile(r"/tmp/vscode-remote-containers-server-([0-9a-f-]{36})\.js(?:\s|$)")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def config_path() -> Path:
    return Path(os.environ.get("DOCKER_CONFIG") or (Path.home() / ".docker")) / "config.json"


def state_path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "mdt" / "docker-auth.json"


def credentials_default() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")
    return Path(base) / "dockerhub" / "credentials.env"


def load_config(path: Path) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def configured_helper(config: dict) -> tuple[str | None, str | None]:
    """(helper name, store name) docker consults for docker.io; None when inline only."""
    helpers = config.get("credHelpers") if isinstance(config.get("credHelpers"), dict) else {}
    if helpers and HUB_URLS & set(helpers):
        store = helpers[sorted(HUB_URLS & set(helpers))[0]]
        return "docker-credential-" + store, store
    store = config.get("credsStore")
    if isinstance(store, str) and store:
        return "docker-credential-" + store, store
    return None, None


def generation_socket(store: str | None) -> Path | None:
    """The IPC socket of the generation the config names, if any."""
    if not store or not store.startswith(GENERATION_PREFIX):
        return None
    generation = store[len(GENERATION_PREFIX):]
    if not STORE_NAME.fullmatch(generation):
        return None
    return Path("/tmp") / f"vscode-remote-containers-ipc-{generation}.sock"


def ipc_generation() -> str | None:
    value = os.environ.get("REMOTE_CONTAINERS_IPC", "")
    match = re.search(r"vscode-remote-containers-ipc-([0-9a-f-]{36})\.sock", value)
    return match.group(1) if match else None


def store_generation(value: str) -> str:
    return value[len(GENERATION_PREFIX):] if value.startswith(GENERATION_PREFIX) else value


def configured_generation(config: dict | None = None) -> str | None:
    """The generation the credential config names, else the one this shell serves.

    Without a config-named store (after a repair moved the login to `auths`),
    `env` falls back to `$REMOTE_CONTAINERS_IPC` so an older-window shell is
    pointed at the socket this container actually serves.
    """
    _, store = configured_helper(config if config is not None else load_config(config_path()))
    if store:
        return store_generation(store)
    return ipc_generation()


def corrected_env(store: str | None) -> str | None:
    """REMOTE_CONTAINERS_IPC value docker needs, when this shell points elsewhere."""
    sock = generation_socket(store)
    if sock is None or not sock.exists():
        return None
    if ipc_generation() == store[len(GENERATION_PREFIX):]:
        return None
    return str(sock)


def helper_list(helper: str, env_value: str | None = None) -> tuple[int, str]:
    """Run a credential helper's `list` (URLs only; never `get`)."""
    env = None
    if env_value is not None:
        env = {**os.environ}
        if env_value:
            env["REMOTE_CONTAINERS_IPC"] = env_value
        else:
            env.pop("REMOTE_CONTAINERS_IPC", None)
    try:
        done = subprocess.run([helper, "list"], capture_output=True, text=True, timeout=10, env=env)
    except (OSError, subprocess.SubprocessError) as error:
        return 255, type(error).__name__
    return done.returncode, done.stdout


def _list_holds_docker(done: tuple[int, str]) -> bool:
    code, listing = done
    if code != 0:
        return False
    try:
        known = json.loads(listing)
    except ValueError:
        return False
    return isinstance(known, dict) and bool(HUB_URLS & set(known))


def classify(config: dict, env_value: str | None = None) -> tuple[str, str]:
    """(state, detail): ok | ok-inline | absent | env | failing | unknown.

    `env_value` probes with that REMOTE_CONTAINERS_IPC instead of this process'.
    """
    auths = config.get("auths") if isinstance(config.get("auths"), dict) else {}
    helper, store = configured_helper(config)
    if helper is None:
        if auths and HUB_URLS & set(auths):
            return "ok-inline", "an auths entry in the active config"
        return "absent", "no docker.io credential configured"
    if not STORE_NAME.fullmatch(store or ""):
        return "unknown", "invalid credential helper name in the config"
    if not shutil.which(helper):
        # docker reports a missing helper as an error on lookup; an inline entry does not help
        return "unknown", f"{helper} is not installed"
    if auths and HUB_URLS & set(auths) and not store.startswith(GENERATION_PREFIX):
        # Any OTHER configured helper may simply hold no docker.io entry, and docker then
        # uses the config's auths. No probe here on purpose: `check` runs at every interactive
        # shell start (profile.sh), and a 10 s helper timeout there is worse than the residual
        # risk of a third-party helper that errors outright - which `docker pull` itself will
        # report precisely. A Dev Containers store never takes this path (see SM-01 below).
        return "ok-inline", "an auths entry in the active config (its helper is not the editor's)"
    first = helper_list(helper, env_value)
    if _list_holds_docker(first):
        return "ok", f"{helper} holds a docker.io entry"
    # a non-latching override: also probe with the generation socket the config names
    second = None
    if env_value is None:
        fixed = corrected_env(store)
        if fixed is not None:
            second = helper_list(helper, fixed)
            if _list_holds_docker(second):
                return "env", (f"{helper} answers only with the generation socket of window "
                               f"{store[len(GENERATION_PREFIX):]} (this shell points elsewhere)")
    if (first[0] != 0 and (second is None or second[0] != 0)) or (second is not None and second[0] != 0):
        # Fail closed (SM-01): docker consults the store first and aborts with exit 255, so an
        # inline `auths` entry cannot make a failing helper usable.
        detail = f"exit {first[0]}" if second is None else f"exit {first[0]}/{second[0]}"
        return "failing", f"{helper} list failed ({detail})"
    if auths and HUB_URLS & set(auths):
        return "ok-inline", "an auths entry in the active config (the helper reports no docker.io)"
    return "absent", f"{helper} holds no docker.io entry"


def record(state: str, detail: str, config_file: Path | None = None) -> Path:
    target = state_path()
    payload = {
        "checked_at": _now(),
        "state": state,
        "detail": detail,
        "config": str(config_file if config_file is not None else config_path()),
        "credentials_file": str(credentials_default()),
    }
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload) + "\n", encoding="utf-8")
        os.replace(temporary, target)
    except OSError:
        pass
    return target


def credentials_advice(state: str) -> str:
    path = credentials_default()
    if state == "env":
        return 'export the configured socket: eval "$(mdt-docker-auth env)"'
    if not path.exists():
        return "log in once: docker login docker.io --username <user> --password-stdin"
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        return f"log in once, and tighten {path} to 0600 (it is {mode:04o})"
    return f"repair from the estate credential file: mdt-docker-auth repair --source {path}"


def cmd_check(args) -> int:
    config_file = config_path()
    config = load_config(config_file)
    state, detail = classify(config)
    advice = credentials_advice(state) if state in ("absent", "env", "failing") else ""
    if args.record:
        record(state, detail, config_file)
    if not args.quiet and state in ("absent", "env", "failing"):
        line = f"docker auth: {state} ({detail}); {advice}"
        print(f"  {line}" if args.hook else line, file=sys.stderr)
    return {"ok": 0, "ok-inline": 0}.get(state, 1 if state == "failing" else 2)


def _ipc_from_env() -> str | None:
    return os.environ.get("REMOTE_CONTAINERS_IPC") or None


def cmd_env(args) -> int:
    """The export, only when the configured generation's socket answers AND this shell differs."""
    config = load_config(config_path())
    generation = configured_generation(config)
    sock = Path("/tmp") / f"vscode-remote-containers-ipc-{generation}.sock" if generation else None
    if (sock and sock.exists() and _ipc_from_env() != str(sock)
            and (ipc_generation() != generation or _ipc_from_env() is None)):
        current = _ipc_from_env()
        if current is not None:
            template = current.replace(f"ipc-{ipc_generation()}", f"ipc-{generation}")
            print(f'export REMOTE_CONTAINERS_IPC="{_shell_double(template)}"')
        else:
            print(f'export REMOTE_CONTAINERS_IPC="{_shell_double(str(sock))}"')
    return 0


def _shell_double(value: str) -> str:
    """The value safe between shell double quotes: profile.sh evaluates this output.

    `REMOTE_CONTAINERS_IPC` is VS Code's to write, but a `$(...)` in it would run
    when the line is evaluated (`eval`) - keep interpolation from ever happening.
    """
    return re.sub(r'[\\$`"]', lambda match: "\\" + match.group(0), value)


def read_credentials(source: Path) -> tuple[str, str] | None:
    user = token = None
    try:
        text = source.read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export "):].strip()
        for name in ("DOCKERHUB_USERNAME", "DOCKERHUB_TOKEN"):
            if line.startswith(name + "="):
                value = line[len(name) + 1:].strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                    value = value[1:-1]
                if name == "DOCKERHUB_USERNAME":
                    user = value
                else:
                    token = value
    return (user, token) if user and token else None


def _login(user: str, token: str, env_value: str | None) -> tuple[int, str]:
    env = None
    if env_value is not None:
        env = {**os.environ, "REMOTE_CONTAINERS_IPC": env_value}
    try:
        done = subprocess.run(
            ["docker", "login", "docker.io", "--username", user, "--password-stdin"],
            input=token, capture_output=True, text=True, timeout=120, env=env,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return 1, type(error).__name__
    if done.returncode == 0:
        return 0, "ok"
    return done.returncode, (done.stderr or done.stdout or "no output").strip().splitlines()[-1]


def detach_store(config_file: Path, config: dict) -> Path:
    """Remove an unreachable `credsStore`, keeping a 0600 backup of the config."""
    backup = config_file.with_name(config_file.name + ".bak-" + _now().replace(":", ""))
    shutil.copyfile(config_file, backup)
    os.chmod(backup, 0o600)
    config.pop("credsStore", None)
    if isinstance(config.get("credHelpers"), dict):
        config["credHelpers"].pop("docker.io", None)
    config_file.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    os.chmod(config_file, 0o600)
    return backup


def cmd_repair(args) -> int:
    source = Path(args.source).expanduser()
    config_file = config_path()
    config = load_config(config_file)
    state, detail = classify(config)
    if state in ("ok", "ok-inline") and not args.force:
        print(f"docker auth: already ok ({detail}); nothing to repair")
        return 0
    pair = read_credentials(source)
    if pair is None:
        print(f"docker auth: {source} has no usable DOCKERHUB_USERNAME/DOCKERHUB_TOKEN pair", file=sys.stderr)
        return 2
    user, token = pair
    _, store = configured_helper(config)
    fixed_env = corrected_env(store)
    if args.dry_run:
        action = "detach the unreachable store, then " if state == "failing" else ""
        via = f" through window {store[len(GENERATION_PREFIX):]}" if fixed_env else ""
        print(f"docker auth: dry run; would {action}docker login docker.io as {user}{via}")
        return 0
    if state == "failing" and config_file.exists():
        backup = detach_store(config_file, config)
        print(f"docker auth: detached the unreachable credential store (backup {backup})")
        fixed_env = None
    code, last = _login(user, token, fixed_env)
    if code != 0:
        print(f"docker auth: docker login failed: {last}", file=sys.stderr)
        return 1
    # docker writes the config itself (through the named store, or into `auths` when there
    # is none); only its mode is ours to guarantee. The verification below is what decides,
    # not a config edit this tool guessed at.
    if config_file.exists():
        os.chmod(config_file, 0o600)
    after = load_config(config_file)
    verified, verified_detail = classify(after, env_value=fixed_env)
    record(verified, verified_detail, config_file)
    if verified in ("ok", "ok-inline"):
        holder = "the configured store" if verified == "ok" else "the active config's auths"
        print(f"docker auth: ok; the login now lives in {holder} ({verified_detail})")
        return 0
    print(f"docker auth: login returned success but the source reads {verified} ({verified_detail})",
          file=sys.stderr)
    return 1


def ipc_alive(path: Path) -> bool:
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(2)
    try:
        client.connect(str(path))
        return True
    except OSError:
        return False
    finally:
        client.close()


def server_generations(proc_root: Path = Path("/proc")) -> dict[str, list[int]]:
    """generation -> [pid, ...] for `node .../vscode-remote-containers-server-<gen>.js`."""
    found: dict[str, list[int]] = {}
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        match = SERVER_JS.search(cmdline)
        if match:
            found.setdefault(match.group(1), []).append(int(entry.name))
    return found


def cmd_sessions(args) -> int:
    config = load_config(config_path())
    _, store = configured_helper(config)
    generations = server_generations()
    rows = []
    for generation, pids in sorted(generations.items()):
        path = Path("/tmp") / f"vscode-remote-containers-ipc-{generation}.sock"
        alive = ipc_alive(path)
        rows.append({
            "generation": generation,
            "pids": pids,
            "ipc_alive": alive,
            "config_names_it": store == GENERATION_PREFIX + generation,
            "stale": not alive,
        })
    if args.json:
        print(json.dumps({"configured_store": store, "generations": rows}, indent=2))
    else:
        print(f"{'STATE':10} {'GENERATION':38} {'PIDS':24} IPC")
        for row in rows:
            state = "config" if row["config_names_it"] else ("stale" if row["stale"] else "live")
            print(f"{state:10} {row['generation']:38} {','.join(map(str, row['pids'])):24} "
                  f"{'answers' if row['ipc_alive'] else 'gone'}")
    stale = [row for row in rows if row["stale"]]
    if not args.end_stale:
        if stale:
            print(f"mdt-docker-auth: {len(stale)} stale generation(s); --end-stale terminates them (SIGTERM)")
        return 0
    ended = survived = 0
    for row in stale:
        for pid in row["pids"]:
            try:
                os.kill(pid, 15)
            except OSError:
                continue
        for _ in range(50):
            if not any(Path("/proc", str(pid)).exists() for pid in row["pids"]):
                break
            time.sleep(0.1)
        if any(Path("/proc", str(pid)).exists() for pid in row["pids"]):
            survived += 1
            print(f"mdt-docker-auth: generation {row['generation']} survived SIGTERM; left running")
        else:
            ended += 1
    print(f"mdt-docker-auth: ended {ended} stale generation(s), {survived} survived")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="mdt-docker-auth", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")
    check = sub.add_parser("check", help="classify the docker.io credential source (list only, read-only)")
    check.add_argument("--record", action="store_true", help="write the state file the shell banner reads")
    check.add_argument("--quiet", action="store_true")
    check.add_argument("--hook", action="store_true", help="prefix the status line like a shell banner")
    env = sub.add_parser("env", help="print the REMOTE_CONTAINERS_IPC export that makes the configured store answer")
    repair = sub.add_parser("repair", help="log in once from an estate credential file into Docker's own store")
    repair.add_argument("--source", required=True, type=Path)
    repair.add_argument("--dry-run", action="store_true")
    repair.add_argument("--force", action="store_true", help="re-login even when the source is ok")
    sessions = sub.add_parser("sessions", help="VS Code Dev Containers server generations and their IPC sockets")
    sessions.add_argument("--json", action="store_true")
    sessions.add_argument("--end-stale", action="store_true")
    args = parser.parse_args(argv)
    handlers = {"check": cmd_check, "env": cmd_env, "repair": cmd_repair, "sessions": cmd_sessions}
    handler = handlers.get(args.command)
    if handler is None:
        parser.print_help()
        return 3
    return handler(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
