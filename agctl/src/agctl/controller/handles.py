"""The durable placement handle store and its operations (AGC-84, review row 2).

A handle is a durable record of ONE placed agent: the resolved `LaunchSpec`, the pid/pane,
the conversation identity, the protocol version and a status. It reuses the `jobs.py`
registry patterns (a directory under `$CONTROLLER_HOME`, an atomic temp-file + rename write,
one flock per record, a corrupt record refused by name rather than guessed).

Operations:

* `start(store, spec, ...)` — place the spec through the harness adapter (`harnesses.pi`
  over `scripts/controller/pi-rpc-driver.py`), write the handle record. `start` NEVER builds
  a spec itself: the caller passes the one `build_launch_spec` produced.
* `steer(store, handle_id, text, ...)` — send a steer through the driver and return a
  POSITIVE delivery receipt: the driver's queued result plus the journal's `delivered` line
  for that command id. A queued-but-undelivered steer is reported as such, never as delivered.
* `state(store, handle_id, ...)` — ask the driver for the live state and merge it with the
  durable record. Reconnect: a second process reads the record and queries the same driver.
* `exit_handle(store, handle_id, ...)` — send the adapter's exit action (`abort`) and mark
  the record exited.
"""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from ..config import ConfigError
from ..controller.lifecycle import LaunchSpec

SCHEMA = "agctl-handle/1"
PROTOCOL_VERSION = 1
STATUSES = ("starting", "running", "exited", "lost")
DEFAULT_PYTHON = "python3"
DEFAULT_SENDER = "agctl-handle"


class HandleError(Exception):
    """A handle-store or handle-operation refusal; the CLI maps it to exit 2."""

    exit_code = 2


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def handles_dir(home: str | Path) -> Path:
    return Path(home) / "handles"


def _validate_id(handle_id: str) -> str:
    if not handle_id or any(ch in handle_id for ch in "/\\") or handle_id.startswith("."):
        raise HandleError(
            f"invalid handle id {handle_id!r}: use a plain name, not a path"
        )
    return handle_id


def _record_path(home: str | Path, handle_id: str) -> Path:
    return handles_dir(home) / f"{_validate_id(handle_id)}.json"


def _read_record(path: Path) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as source:
            record = json.load(source)
    except FileNotFoundError:
        raise HandleError(f"no handle record at {path}") from None
    except (OSError, json.JSONDecodeError) as error:
        raise HandleError(f"cannot read {path}: {error}") from None
    if not isinstance(record, dict) or record.get("schema") != SCHEMA:
        raise HandleError(f"{path}: not a {SCHEMA} handle record")
    return record


def _write_record(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as target:
            json.dump(record, target, sort_keys=True, indent=2)
            target.write("\n")
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


@contextmanager
def _lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class HandleStore:
    """One directory of handle records; every read/write is atomic and per-record locked."""

    def __init__(self, home: str | Path) -> None:
        self.home = Path(home)

    def path(self, handle_id: str) -> Path:
        return _record_path(self.home, handle_id)

    def read(self, handle_id: str) -> dict[str, Any]:
        record = _read_record(self.path(handle_id))
        version = record.get("protocol_version")
        if version != PROTOCOL_VERSION:
            raise HandleError(
                f"handle {handle_id!r} was created on protocol version {version!r}; this "
                f"reader speaks {PROTOCOL_VERSION} only and a handle stays tied to its "
                "creating protocol"
            )
        if record.get("id") != handle_id:
            raise HandleError(
                f"{self.path(handle_id)}: record id {record.get('id')!r} does not match "
                f"its file name {handle_id!r}"
            )
        return record

    def exists(self, handle_id: str) -> bool:
        return self.path(handle_id).is_file()

    def write(self, record: dict[str, Any]) -> dict[str, Any]:
        handle_id = _validate_id(str(record.get("id", "")))
        path = self.path(handle_id)
        with _lock(path.with_suffix(".json.lock")):
            record = dict(record)
            record["updated"] = _now()
            _write_record(path, record)
        return record

    def create(self, record: dict[str, Any]) -> dict[str, Any]:
        """Write a NEW record; refuse an existing id (two handles never share one id)."""

        handle_id = _validate_id(str(record.get("id", "")))
        path = self.path(handle_id)
        with _lock(path.with_suffix(".json.lock")):
            if path.exists():
                raise HandleError(f"handle {handle_id!r} already exists at {path}")
            created = dict(record)
            created.setdefault("created", _now())
            created["updated"] = created["created"]
            _write_record(path, created)
        return created

    def list(self) -> list[dict[str, Any]]:
        base = handles_dir(self.home)
        if not base.is_dir():
            return []
        rows: list[dict[str, Any]] = []
        for path in sorted(base.glob("*.json")):
            try:
                rows.append(self.read(path.stem))
            except HandleError:
                rows.append(
                    {"schema": SCHEMA, "id": path.stem, "status": "unreadable", "path": str(path)}
                )
        rows.sort(key=lambda row: (str(row.get("updated", "")), str(row.get("id", ""))), reverse=True)
        return rows


# --- the driver boundary: injectable for a fake driver in tests ---------------------------


def _run_driver(argv: list[str], *, stdin_text: str | None, timeout: int) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            argv,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return -1, "", f"driver could not be run ({error})"
    return completed.returncode, completed.stdout, completed.stderr


def _parse_result(exit_code: int, stdout: str, stderr: str) -> dict[str, Any]:
    text = stdout.strip()
    if text:
        try:
            result = json.loads(text.splitlines()[-1])
            if isinstance(result, dict):
                return result
        except json.JSONDecodeError:
            pass
    raise HandleError(
        f"the driver answered no result receipt (exit {exit_code}): {stderr.strip() or 'no detail'}"
    )


def _spawn_detached(argv: list[str], env: Mapping[str, str], log_path: Path) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as log:
        process = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            env=dict(env),
            start_new_session=True,
        )
    return process.pid


def _delivered_in_journal(journal: Path, identifier: str) -> bool:
    """Whether the driver journalled a `delivered` line for `identifier` (bounded scan)."""

    try:
        with open(journal, encoding="utf-8") as source:
            for line in source:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (
                    isinstance(event, dict)
                    and event.get("phase") == "delivered"
                    and event.get("id") == identifier
                    and event.get("ok") is True
                ):
                    return True
    except OSError:
        return False
    return False


def _send(
    spec_send: Callable[..., list[str]],
    *,
    driver: str,
    python: str,
    runs_dir: str,
    run: str,
    action: str,
    sender: str,
    wait: int,
    stdin_text: str | None,
    run_driver: Callable[..., tuple[int, str, str]],
) -> dict[str, Any]:
    argv = spec_send(
        driver=driver,
        python=python,
        runs_dir=runs_dir,
        run=run,
        action=action,
        sender=sender,
        wait=wait,
    )
    exit_code, stdout, stderr = run_driver(argv, stdin_text=stdin_text, timeout=wait + 30)
    return _parse_result(exit_code, stdout, stderr)


def _adapter_for(spec: LaunchSpec):
    if spec.harness != "pi":
        raise HandleError(
            f"harness {spec.harness!r} has no placement driver in this change; only 'pi' is "
            "implemented"
        )
    from ..harnesses import pi as pi_adapter

    return pi_adapter


def start(
    store: HandleStore,
    handle_id: str,
    spec: LaunchSpec,
    *,
    prompt: str,
    runs_dir: str | Path,
    driver: str | Path,
    pi_bin: str = "pi",
    python: str = DEFAULT_PYTHON,
    pane: str | None = None,
    conversation: str | None = None,
    session_dir: str | None = None,
    env: Mapping[str, str] | None = None,
    spawn: Callable[..., int] = _spawn_detached,
) -> dict[str, Any]:
    """Place `spec`, start its driver, and return the durable handle record."""

    handle_id = _validate_id(handle_id)
    adapter = _adapter_for(spec)
    from ..harnesses import get as get_adapter

    get_adapter(spec.harness).require("launch")
    environment = adapter.environment(spec.credential, os.environ if env is None else env)
    argv = adapter.driver_argv(
        driver=str(driver),
        python=python,
        runs_dir=str(runs_dir),
        run=handle_id,
        prompt=prompt,
        spec=spec,
        pi_bin=pi_bin,
        session_dir=session_dir,
    )
    log_path = Path(runs_dir) / f"{handle_id}.handle.log"
    pid = spawn(argv, environment, log_path)
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "id": handle_id,
        "protocol_version": PROTOCOL_VERSION,
        "status": "running",
        "spec": spec.as_dict(),
        "pid": pid,
        "pane": pane if pane is not None else spec.pane,
        "conversation": conversation,
        "run": handle_id,
        "runs_dir": str(runs_dir),
        "driver": str(driver),
        "python": python,
        "pi_bin": pi_bin,
        "journal": str(Path(runs_dir) / f"{handle_id}.control.journal"),
        "created": _now(),
        "updated": _now(),
    }
    return store.create(record)


def _context(record: dict[str, Any]) -> dict[str, Any]:
    spec_doc = record.get("spec")
    if not isinstance(spec_doc, dict):
        raise HandleError(f"handle {record.get('id')!r} carries no spec")
    return {
        "driver": str(record["driver"]),
        "python": str(record.get("python", DEFAULT_PYTHON)),
        "runs_dir": str(record["runs_dir"]),
        "run": str(record.get("run", record["id"])),
        "journal": Path(str(record["journal"])),
    }


def _dispatch(
    store: HandleStore,
    handle_id: str,
    action: str,
    *,
    stdin_text: str | None,
    sender: str,
    wait: int,
    run_driver: Callable[..., tuple[int, str, str]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    record = store.read(handle_id)
    adapter = _adapter_for(_spec_from(record))
    context = _context(record)
    result = _send(
        adapter.send_argv,
        driver=context["driver"],
        python=context["python"],
        runs_dir=context["runs_dir"],
        run=context["run"],
        action=action,
        sender=sender,
        wait=wait,
        stdin_text=stdin_text,
        run_driver=run_driver,
    )
    return record, result


def _spec_from(record: dict[str, Any]) -> LaunchSpec:
    """Rebuild the LaunchSpec view the adapter needs (harness, credential, model, effort)."""

    from ..controller.lifecycle import Credential

    doc = record["spec"]
    credential = doc["credential"]
    credential_obj = Credential(
        account=credential["account"],
        harness=credential["harness"],
        provider=credential["provider"],
        home=credential["home"],
        key_var=credential["key_var"],
        env_file=credential["env_file"],
        credential_file=credential["credential_file"],
    )
    return LaunchSpec(
        operation=doc["operation"],
        topic=doc["topic"],
        role=doc["role"],
        session_kind=doc["session_kind"],
        harness=doc["harness"],
        provider=doc["provider"],
        account=doc["account"],
        model=doc["model"],
        effort=doc["effort"],
        credential=credential_obj,
        state_root=doc["state_root"],
        conversation=doc["conversation"],
        pane=doc["pane"],
        config_revision=doc["config_revision"],
        route=doc["route"],
        selection_source=doc["selection_source"],
        substitution=doc["substitution"],
    )


def steer(
    store: HandleStore,
    handle_id: str,
    text: str,
    *,
    sender: str = DEFAULT_SENDER,
    wait: int = 30,
    confirm_delivery: bool = True,
    poll_seconds: float = 0.2,
    run_driver: Callable[..., tuple[int, str, str]] = _run_driver,
) -> dict[str, Any]:
    """Steer the handle and return a POSITIVE delivery receipt.

    `delivered` is True only when the driver's journal carries `delivered` for this command
    id. A steer accepted (`queued`) but without that line is returned `delivered: False`
    with the reason, so a caller can never read acceptance as delivery.
    """

    if not text.strip():
        raise HandleError("steer needs a non-empty note text")
    record, result = _dispatch(
        store,
        handle_id,
        "steer",
        stdin_text=text,
        sender=sender,
        wait=wait,
        run_driver=run_driver,
    )
    identifier = result.get("id")
    receipt: dict[str, Any] = {
        "schema": "agctl-handle-receipt/1",
        "handle": handle_id,
        "action": "steer",
        "accepted": bool(result.get("ok")),
        "status": result.get("status"),
        "detail": result.get("detail"),
        "command_id": identifier,
        "delivered": False,
    }
    if not receipt["accepted"] or not isinstance(identifier, str):
        return receipt
    journal = _context(record)["journal"]
    deadline = time.monotonic() + max(0.0, float(wait))
    while True:
        if _delivered_in_journal(journal, identifier):
            receipt["delivered"] = True
            receipt["detail"] = "delivered"
            break
        if not confirm_delivery or time.monotonic() >= deadline:
            if not receipt["detail"]:
                receipt["detail"] = "accepted, delivery not confirmed"
            break
        time.sleep(poll_seconds)
    return receipt


def state(
    store: HandleStore,
    handle_id: str,
    *,
    sender: str = DEFAULT_SENDER,
    wait: int = 15,
    run_driver: Callable[..., tuple[int, str, str]] = _run_driver,
) -> dict[str, Any]:
    """Ask the handle's driver for its live state; a dead driver is reported, not guessed."""

    record = store.read(handle_id)
    live: dict[str, Any] = {"ok": False, "status": "lost", "detail": None, "data": {}}
    try:
        _record, result = _dispatch(
            store,
            handle_id,
            "state",
            stdin_text=None,
            sender=sender,
            wait=wait,
            run_driver=run_driver,
        )
        live = {
            "ok": bool(result.get("ok")),
            "status": result.get("status"),
            "detail": result.get("detail"),
            "data": result.get("data") if isinstance(result.get("data"), dict) else {},
        }
    except HandleError as error:
        live["detail"] = str(error)
    record_status = record.get("status")
    if record_status == "exited":
        live["status"] = "exited"
    return {
        "schema": "agctl-handle-state/1",
        "handle": handle_id,
        "record": record,
        "live": live,
    }


def exit_handle(
    store: HandleStore,
    handle_id: str,
    *,
    sender: str = DEFAULT_SENDER,
    wait: int = 30,
    run_driver: Callable[..., tuple[int, str, str]] = _run_driver,
) -> dict[str, Any]:
    """Stop the handle through the adapter's exit action, then mark the record exited."""

    record = store.read(handle_id)
    context = _context(record)
    adapter = _adapter_for(_spec_from(record))
    action = adapter.exit_action()
    result = _send(
        adapter.send_argv,
        driver=context["driver"],
        python=context["python"],
        runs_dir=context["runs_dir"],
        run=context["run"],
        action=action,
        sender=sender,
        wait=wait,
        stdin_text=None,
        run_driver=run_driver,
    )
    record = dict(record)
    record["status"] = "exited" if result.get("ok") else "lost"
    store.write(record)
    return record


def basename_for_spec(spec: LaunchSpec) -> str:
    """A default handle id derived from the spec's topic and operation (safe characters only)."""

    raw = f"{spec.topic}-{spec.operation}"
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "-" for ch in raw).strip(".-")
    if not safe:
        raise ConfigError("a handle id cannot be derived from an empty topic")
    return safe[:64]
