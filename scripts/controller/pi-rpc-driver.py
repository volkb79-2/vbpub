#!/usr/bin/env python3
"""Own one `pi --mode rpc` child for one controller run, and carry commands to it
from a per-run control directory (P-plat-3B(a), CTL-95).

The print transport (`pi -p --mode json`) has no input channel: a controller
cannot send a running implementer or reviewer a note, abort it or compact it.
This driver is the OTHER transport. `pi-impl.sh` runs

    python3 -I pi-rpc-driver.py run --run=R --runs-dir=D --prompt=P \
        -- pi --mode rpc ...

for the whole life of one pi invocation, and writes every pi record it does not
consume itself to its own stdout - the run's stream - so the wrapper's
classifier, the liveness sidecar and every stream reader keep working unchanged.
It ends where print mode ends: at `agent_settled`.

Boundaries this driver keeps, and why:

* It never sends a signal, installs no signal handler, never kills its child and
  adds no deadline that ends a run. pi is shut down the documented way (close
  its stdin), and a controller that wants a run to STOP asks for `abort`.
* stdout is read on one thread that only reads, stdin is written on another
  thread fed by a queue: one loop that writes while a pipe is full would block
  forever on a child that writes more than the pipe holds.
* Records are split on LF bytes only, never with `str.splitlines()`: U+2028 and
  U+2029 are valid inside a JSON string and must not end a record.
* Command handling is asynchronous in pi, so every response is correlated by its
  request id, never by arrival order.
* `get_state` and `get_session_stats` responses can carry the model object, and
  a model object can carry HTTP headers. Those two are reduced to a whitelist
  before anything of them reaches the stream, a result file or the journal.
* A compaction cycle does not end the run: `compact` aborts the running agent
  first, so the `agent_settled` it produces arrives INSIDE the cycle. A cycle
  lasts from the `compact` command until the resume prompt (below) is accepted
  or an `abort` ends it. An abort during a cycle produces no further settle, so
  the driver ends the run itself from the settle it saw in the cycle -- and
  waits for the next settle when the cycle carried none.

The run has one control directory, `<runs>/<run>.ctl/`, holding `inbox/`,
`results/`, `lock` and (while pi is working) `open`. `pi-run-ctl.sh` writes one
`inbox/<id>.json` per command and reads `results/<id>.json`. Anyone with the
same user identity who can write the runs directory can queue a command, the
agent included: BY DESIGN, the same boundary as `<run>.done` and the pi-ctl
inbox. It is an audit trail, not a tamper boundary.

Every pass takes every command file in `inbox/`; only `steer` and `compact` are
held while a compaction cycle is open, and `abort` is held while such a cycle's
resume prompt is still unanswered. Every taken command ends in
`results/<id>.json` and one `<run>.control.journal` line. On every end path a
command file still queued is answered `rejected`/`stale` and removed, a command
taken but never answered gets `failed`, and a dot-prefixed file is left to the
sender that is still writing it. The journal is `<run>.control.journal` (JSON
lines with `ts`, `phase`, `id`, `from`, `action`, `ok`, `detail`, `text`), never
a `*.jsonl`, so no reader mistakes it for a second run stream.

Usage: pi-rpc-driver.py run  --run R --runs-dir D --prompt P -- CMD...
       pi-rpc-driver.py send --runs-dir D --run R --action A --from F --wait S
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import queue
import re
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

# The two responses whose `data` must never be republished verbatim.
SECRET_COMMANDS = ("get_state", "get_session_stats")
# get_state -> data keys that may be published, and get_session_stats -> keys.
STATE_KEYS = ("sessionId", "isStreaming", "isCompacting", "messageCount",
              "pendingMessageCount", "thinkingLevel", "toolCalls", "contextUsage")
STATS_KEYS = ("sessionId", "toolCalls", "contextUsage", "messageCount",
              "userMessages", "assistantMessages", "toolResults", "totalMessages",
              "tokens")
# A model object is reduced to these two fields.
MODEL_KEYS = ("provider", "id")
# Fire-and-forget extension UI methods: a client displays them or ignores them,
# and answering one is a protocol error. Everything else is a DIALOG that blocks
# the agent until an answer arrives, so it is cancelled at once: a run must never
# hang on a dialog nobody is sitting in front of.
UI_FIRE_AND_FORGET = ("notify", "setStatus", "setWidget", "setTitle",
                      "set_editor_text")

NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# The ISO UTC form `send` writes into `created`; it goes into the controller-note
# label the agent reads, so nothing else is accepted.
CREATED_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
ACTIONS = ("state", "steer", "abort", "compact")
INBOX_FILE_LIMIT = 32768   # bytes, the whole command file
TEXT_BYTE_LIMIT = 16384    # bytes, the note text itself
POLL_SECONDS = 0.5         # how long one stdout wait may block
DRAIN_POLLS = 20           # idle polls `finish` waits for a late response (10s)
SEND_POLL_SECONDS = 0.5    # how often `send` looks for its result
TEMP_PREFIX = "."

EXIT_BAD_CONFIG = 2
EXIT_DRIVER_FAILURE = 1
EXIT_SEND_OK = 0
EXIT_SEND_REFUSED = 2
EXIT_SEND_BAD_RESULT = 3
EXIT_SEND_TIMEOUT = 4


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_created(value: object) -> bool:
    """`created` must be the ISO UTC time `send` writes, not just any string."""
    if not isinstance(value, str):
        return False
    try:
        datetime.strptime(value, CREATED_FORMAT)
    except ValueError:
        return False
    return True


def now_compact() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def say(message: str) -> None:
    """A diagnostic for the wrapper's stderr. Never a protocol record."""
    sys.stderr.write("pi-rpc-driver: %s\n" % message)
    sys.stderr.flush()


def write_atomic(path: Path, text: str, mode: int = 0o600) -> None:
    """Write a file whole: a reader never sees half of it."""
    data = text.encode("utf-8")
    temporary = path.with_name(TEMP_PREFIX + path.name + ".tmp")
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
                     mode)
    try:
        remaining = data
        while remaining:
            written = os.write(handle, remaining)
            remaining = remaining[written:]
    finally:
        os.close(handle)
    os.rename(temporary, path)


def is_symlink(path: Path) -> bool:
    try:
        return stat.S_ISLNK(os.lstat(path).st_mode)
    except OSError:
        return False


def is_regular(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def whitelist(data: object, keys: tuple) -> dict:
    """Publish only the named keys of a response's `data`."""
    if not isinstance(data, dict):
        return {}
    return {key: data[key] for key in keys if key in data}


def whitelist_state(data: object) -> dict:
    """get_state -> the whitelisted facts, with the model cut to provider+id."""
    result = whitelist(data, STATE_KEYS)
    model = data.get("model") if isinstance(data, dict) else None
    if isinstance(model, dict):
        reduced = {name: model[name] for name in MODEL_KEYS if name in model}
        if reduced:
            result["model"] = reduced
    return result


def message_text(message: object) -> str:
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    text = message.get("text")
    return text if isinstance(text, str) else ""


class Journal:
    """One JSON object per line at `<runs>/<run>.control.journal`, appended."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def write(self, phase: str, **fields: object) -> None:
        record = {"ts": now_iso(), "phase": phase}
        record.update(fields)
        try:
            with self.path.open("a", encoding="utf-8") as log:
                log.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
        except OSError:
            # The stream and the result files are the contract; the journal is
            # the audit trail around them and must not kill a run.
            say("cannot append to the control journal %s" % self.path)


class Control:
    """The `<run>.ctl` directory: creation, validation and the driver lock."""

    def __init__(self, runs_dir: Path, run: str) -> None:
        self.path = runs_dir / ("%s.ctl" % run)
        self.inbox = self.path / "inbox"
        self.results = self.path / "results"
        self.lock_path = self.path / "lock"
        self.open_path = self.path / "open"
        self.lock_fd = -1

    def prepare(self) -> str | None:
        """Create and validate the directory, then take the exclusive lock."""
        for candidate in (self.path, self.inbox, self.results):
            if is_symlink(candidate):
                return "%s is a symlink" % candidate
            if candidate.exists() and not candidate.is_dir():
                return "%s is not a directory" % candidate
        try:
            self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(self.path, 0o700)
            self.inbox.mkdir(mode=0o700, exist_ok=True)
            self.results.mkdir(mode=0o700, exist_ok=True)
        except OSError as error:
            return "cannot create %s: %s" % (self.path, error)
        try:
            self.lock_fd = os.open(self.lock_path,
                                   os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        except OSError as error:
            return "cannot open the control lock: %s" % error
        try:
            fcntl.flock(self.lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(self.lock_fd)
            self.lock_fd = -1
            return "another driver holds %s" % self.lock_path
        return None

    def mark_open(self) -> None:
        try:
            write_atomic(self.open_path, "")
        except OSError as error:
            say("cannot create %s: %s" % (self.open_path, error))

    def mark_closed(self) -> None:
        try:
            os.unlink(self.open_path)
        except FileNotFoundError:
            pass
        except OSError as error:
            say("cannot remove %s: %s" % (self.open_path, error))


class Driver:
    def __init__(self, args: argparse.Namespace, command: list, control: Control,
                 journal: Journal) -> None:
        self.run = args.run
        self.prompt = args.prompt
        self.command = command
        self.control = control
        self.journal = journal
        self.child = None            # subprocess.Popen
        self.writes = queue.Queue()  # bytes | None
        self.records = queue.Queue()  # bytes | None
        self.writer_thread = None
        self.reader_thread = None
        self.responses = {}          # request id -> parsed response
        self.pending = {}            # request id -> {"action","stage"}
        self.owner = {}              # request id -> command id
        self.commands = {}           # command id -> the validated command
        self.state_merged = {}       # command id -> merged whitelist for `state`
        self.session_id = None
        self.buffer = []             # stream lines held until the session header
        self.header_written = False
        self.prompt_accepted = False
        self.settled = False
        self.seen_eof = False
        self.exit_code = 0
        self.compact_cycle = False
        self.abort_requested = False
        self.settle_seen_in_cycle = False
        self.cycle_abort_answer = False
        self.cycle_compact_answer = False
        self.resume_requests = {}    # request id -> command id
        self.steer_labels = {}       # command id -> note label
        self.steer_accepted = set()  # command ids whose steer response was ok
        self.steer_seen = set()      # command ids whose steer was delivered

    # ---- transport plumbing ---------------------------------------------------
    def send(self, record: dict) -> None:
        line = (json.dumps(record, separators=(",", ":")) + "\n").encode("utf-8")
        self.writes.put(line)

    def emit(self, line: bytes) -> None:
        """One stream record, written whole and flushed."""
        if not line.endswith(b"\n"):
            line += b"\n"
        sys.stdout.buffer.write(line)
        sys.stdout.buffer.flush()

    def writer_loop(self) -> None:
        handle = self.child.stdin
        while True:
            item = self.writes.get()
            if item is None:
                try:
                    handle.close()
                except (OSError, ValueError):
                    pass
                return
            try:
                handle.write(item)
                handle.flush()
            except (BrokenPipeError, ValueError, OSError):
                return

    def reader_loop(self) -> None:
        handle = self.child.stdout
        while True:
            try:
                line = handle.readline()
            except (ValueError, OSError):
                line = b""
            if not line:
                self.records.put(None)
                return
            # Binary readline() splits on b"\n" only; a CRLF is tolerated.
            if line.endswith(b"\n"):
                line = line[:-1]
            if line.endswith(b"\r"):
                line = line[:-1]
            self.records.put(line)

    def next_record(self, timeout: float) -> tuple:
        """('line', bytes) | ('eof', b'') | ('timeout', b'') -- EOF is sticky.

        The reader thread pushes one None and then stops, so a second read of an
        empty queue would wait forever; remembering the EOF is what lets every
        loop below end instead of block.
        """
        if self.seen_eof:
            return "eof", b""
        try:
            item = self.records.get(timeout=timeout)
        except queue.Empty:
            return "timeout", b""
        if item is None:
            self.seen_eof = True
            return "eof", b""
        return "line", item

    def spawn(self) -> None:
        self.child = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,       # the wrapper's `$out/$name.err`
            close_fds=True,    # the control lock descriptor must not reach pi
        )
        self.writer_thread = threading.Thread(target=self.writer_loop, daemon=True)
        self.writer_thread.start()
        self.reader_thread = threading.Thread(target=self.reader_loop, daemon=True)
        self.reader_thread.start()

    def close_stdin(self) -> None:
        self.writes.put(None)

    def child_status(self) -> int:
        status = self.child.wait()
        if status < 0:
            return 128 + (-status)
        return status

    # ---- stream records ------------------------------------------------------
    def publish(self, raw: bytes, record: object) -> None:
        """Write one pi record to the run stream, minus what must not be seen."""
        if not self.header_written:
            self.buffer.append(raw)
            return
        if record is None:
            self.emit(raw)          # unparsable lines pass through unchanged
            return
        record_type = record.get("type")
        if record_type == "response" and record.get("command") in SECRET_COMMANDS:
            reduced = dict(record)
            data = record.get("data")
            if record.get("command") == "get_state":
                reduced["data"] = whitelist_state(data)
            else:
                reduced["data"] = whitelist(data, STATS_KEYS)
            self.emit(json.dumps(reduced, separators=(",", ":")).encode("utf-8"))
            return
        if record_type == "extension_ui_request":
            self.answer_ui(record)
        elif record_type in ("message_start", "message_end"):
            self.note_delivery(record)
        self.emit(raw)

    @staticmethod
    def parse(raw: bytes):
        try:
            record = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None
        return record if isinstance(record, dict) else None

    def write_header(self) -> None:
        header = {"type": "session", "id": self.session_id, "cwd": os.getcwd(),
                  "source": "pi-rpc-driver"}
        self.emit(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        self.header_written = True
        held = self.buffer
        self.buffer = []
        for raw in held:
            self.publish(raw, self.parse(raw))

    # ---- extension UI --------------------------------------------------------
    def answer_ui(self, record: dict) -> None:
        method = record.get("method")
        if isinstance(method, str) and method in UI_FIRE_AND_FORGET:
            return      # fire-and-forget: no response is expected or allowed
        identifier = record.get("id")
        if not isinstance(identifier, str):
            return
        self.send({"type": "extension_ui_response", "id": identifier,
                   "cancelled": True})
        self.journal.write("ui-cancelled", id=identifier, ok=True,
                           detail="method %s" % (method,))

    # ---- delivery detection --------------------------------------------------
    def note_delivery(self, record: dict) -> None:
        message = record.get("message")
        if not isinstance(message, dict) or message.get("role") != "user":
            return
        text = message_text(message)
        for identifier, label in self.steer_labels.items():
            if identifier in self.steer_seen:
                continue
            if text.startswith(label) or (" | id %s]" % identifier) in text:
                self.steer_seen.add(identifier)
                command = self.commands.get(identifier, {})
                self.journal.write("delivered", id=identifier, ok=True,
                                   **{"from": command.get("from", "-")})

    # ---- inbox ---------------------------------------------------------------
    def take_inbox(self) -> None:
        try:
            names = sorted(os.listdir(self.control.inbox))
        except OSError:
            return
        for name in names:
            if not name.endswith(".json") or name.startswith(TEMP_PREFIX):
                continue
            path = self.control.inbox / name
            identifier = name[:-len(".json")]
            if is_symlink(path) or not is_regular(path):
                self.reject(identifier, "the command file is not a regular file",
                            "-", "-")
                self.remove(path)
                continue
            parsed = self.read_command(path, identifier)
            if isinstance(parsed, str):
                self.remove(path)
                self.reject(identifier, parsed, "-", "-")
                continue
            record = parsed
            sender = record["from"]
            action = record["action"]
            if self.settled:
                self.remove(path)
                self.reject(identifier, "run settled", sender, action,
                            record.get("text", ""))
                continue
            if action == "abort" and self.resume_requests:
                # Held: an abort may only act on an active run, and this cycle's
                # resume prompt is still unanswered. The file stays; the abort
                # is taken once the resume answer is in.
                continue
            if self.compact_cycle and action in ("steer", "compact"):
                # Held: a command that would restart or steer the aborted agent
                # is looked at again once the cycle ends. The file stays.
                continue
            self.remove(path)
            self.journal.write("received", id=identifier, ok=True,
                               **{"from": sender}, action=action)
            self.commands[identifier] = record
            self.handle(identifier, record)

    def remove(self, path: Path) -> None:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        except OSError as error:
            say("cannot remove %s: %s" % (path, error))

    def read_command(self, path: Path, identifier: str):
        try:
            handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError as error:
            return "cannot open the command file: %s" % error
        try:
            data = os.read(handle, INBOX_FILE_LIMIT + 1)
        finally:
            os.close(handle)
        if len(data) > INBOX_FILE_LIMIT:
            return "the command file is larger than %d bytes" % INBOX_FILE_LIMIT
        try:
            payload = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return "not valid UTF-8 JSON"
        if not isinstance(payload, dict):
            return "the command is not a JSON object"
        if payload.get("id") != identifier:
            return "the id does not match the file name"
        action = payload.get("action")
        if not isinstance(action, str) or action not in ACTIONS:
            return "unknown action %r" % (action,)
        sender = payload.get("from")
        if not isinstance(sender, str) or not NAME_PATTERN.fullmatch(sender):
            return "invalid sender %r" % (sender,)
        created = payload.get("created")
        if not is_created(created):
            return "created is not the ISO UTC time send writes (YYYY-MM-DDTHH:MM:SSZ)"
        text = payload.get("text")
        if action == "steer":
            if not isinstance(text, str) or not text.strip():
                return "steer needs a non-empty text"
        elif action in ("state", "abort"):
            if text not in (None, ""):
                return "%s takes no text" % action
        elif text is not None and not isinstance(text, str):
            return "compact text must be a string"
        if isinstance(text, str) and len(text.encode("utf-8")) > TEXT_BYTE_LIMIT:
            return "text is longer than %d bytes" % TEXT_BYTE_LIMIT
        return payload

    def discard_command(self, identifier: str, detail: str = "run settled",
                        record: dict | None = None) -> None:
        """Refuse a command that was never taken: rejected, with the run's state.

        A file that was still queued when the run ended gets `rejected` with the
        `stale` detail, and its journal line carries the sender, action and text
        when the file could be parsed -- an audit trail of what was thrown away,
        not a bare id.
        """
        source = record or {}
        self.journal.write("rejected", id=identifier, ok=False,
                           **{"from": source.get("from", "-")},
                           action=source.get("action", "-"), detail=detail,
                           text=source.get("text", ""))
        self.write_result(identifier, {"id": identifier, "ok": False,
                                       "status": "rejected",
                                       "detail": detail, "data": {}})

    def reject(self, identifier: str, reason: str, sender: str, action: str,
               text: str = "") -> None:
        self.journal.write("rejected", id=identifier, ok=False,
                           **{"from": sender}, action=action, detail=reason,
                           text=text)
        self.write_result(identifier, {"id": identifier, "ok": False,
                                       "status": "rejected", "detail": reason,
                                       "data": {}})
        say("command %s rejected: %s" % (identifier, reason))

    def write_result(self, identifier: str, result: dict) -> None:
        try:
            write_atomic(self.control.results / (identifier + ".json"),
                         json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n")
        except OSError as error:
            say("cannot write the result for %s: %s" % (identifier, error))

    # ---- command handling ----------------------------------------------------
    def label(self, identifier: str, record: dict) -> str:
        return "[controller note | from %s | %s | id %s]" % (
            record.get("from", "-"), record.get("created", "-"), identifier)

    def handle(self, identifier: str, record: dict) -> None:
        action = record["action"]
        if action in ("steer", "compact") and self.abort_requested:
            # An abort was taken and is not answered yet: a command that would
            # steer or restart the agent now has nothing to act on.
            self.reject(identifier, "abort requested", record["from"], action)
            return
        if action == "state":
            for stage, command in (("state", "get_state"),
                                   ("stats", "get_session_stats")):
                request = "ctl-%s-%s" % (identifier, stage)
                self.owner[request] = identifier
                self.pending[request] = {"action": "state", "stage": stage}
                self.send({"id": request, "type": command})
            return
        if action == "steer":
            request = "ctl-%s" % identifier
            label = self.label(identifier, record)
            self.owner[request] = identifier
            self.pending[request] = {"action": "steer"}
            self.steer_labels[identifier] = label
            self.send({"id": request, "type": "steer",
                       "message": label + "\n" + record["text"]})
            self.journal.write("sent", id=identifier, ok=True,
                               **{"from": record["from"]}, action="steer",
                               text=record["text"])
            return
        if action == "abort":
            self.abort_requested = True
            if self.compact_cycle:
                self.cycle_abort_answer = False
            clear = "ctl-%s-clear" % identifier
            self.owner[clear] = identifier
            self.pending[clear] = {"action": "abort", "stage": "clear"}
            self.send({"id": clear, "type": "clear_queue"})
            request = "ctl-%s" % identifier
            self.owner[request] = identifier
            self.pending[request] = {"action": "abort", "stage": "abort"}
            self.send({"id": request, "type": "abort"})
            self.journal.write("sent", id=identifier, ok=True,
                               **{"from": record["from"]}, action="abort")
            return
        if action == "compact":
            if self.compact_cycle:
                self.reject(identifier, "a compaction cycle is already running",
                            record["from"], action)
                return
            self.compact_cycle = True
            self.settle_seen_in_cycle = False
            self.cycle_compact_answer = False
            self.cycle_abort_answer = False
            request = "ctl-%s" % identifier
            self.owner[request] = identifier
            self.pending[request] = {"action": "compact"}
            command = {"id": request, "type": "compact"}
            text = record.get("text")
            if isinstance(text, str) and text:
                command["customInstructions"] = text
            self.journal.write("sent", id=identifier, ok=True,
                               **{"from": record["from"]}, action="compact",
                               text=text or "")
            self.send(command)

    # ---- responses -----------------------------------------------------------
    def handle_response(self, record: dict) -> None:
        request = record.get("id")
        if not isinstance(request, str):
            return
        self.responses[request] = record
        if request == "drv-state":
            self.read_header(record)
            return
        if request == "drv-prompt":
            self.read_prompt(record)
            return
        if request == "drv-clear":
            self.note_clear(record)
            return
        if request in self.resume_requests:
            self.read_resume(request, record)
            return
        pending = self.pending.pop(request, None)
        if pending is None:
            return
        identifier = self.owner.get(request, "")
        action = pending["action"]
        if action == "state":
            self.handle_state(identifier, pending["stage"], record)
        elif action == "steer":
            self.handle_steer(identifier, record)
        elif action == "abort":
            if pending["stage"] == "clear":
                self.note_clear(record)
            else:
                self.handle_abort(identifier, record)
        elif action == "compact":
            self.handle_compact(identifier, record)

    def handle_state(self, identifier: str, stage: str, record: dict) -> None:
        command = self.commands.get(identifier, {})
        merged = self.state_merged.setdefault(identifier, {})
        data = record.get("data")
        if stage == "state":
            merged.update(whitelist_state(data))
        else:
            merged.update(whitelist(data, STATS_KEYS))
        for request, entry in self.pending.items():
            if entry["action"] == "state" and self.owner.get(request) == identifier:
                return       # the other half of this `state` is still in flight
        self.state_merged.pop(identifier, None)
        ok = bool(record.get("success"))
        detail = "" if ok else str(record.get("error", "state refused"))
        self.journal.write("result", id=identifier, ok=ok,
                           **{"from": command.get("from", "-")}, action="state",
                           detail=detail)
        self.write_result(identifier, {"id": identifier, "ok": ok,
                                       "status": "done" if ok else "failed",
                                       "detail": detail, "data": merged})

    def handle_steer(self, identifier: str, record: dict) -> None:
        command = self.commands.get(identifier, {})
        ok = bool(record.get("success"))
        data = record.get("data") if isinstance(record.get("data"), dict) else {}
        disposition = data.get("disposition", "")
        status = "queued" if ok else "failed"
        detail = disposition if ok else str(record.get("error", "steer refused"))
        if ok:
            self.steer_accepted.add(identifier)
        self.journal.write("result", id=identifier, ok=ok,
                           **{"from": command.get("from", "-")}, action="steer",
                           detail=detail, text=command.get("text", ""))
        self.write_result(identifier, {"id": identifier, "ok": ok,
                                       "status": status, "detail": detail,
                                       "data": data})

    def handle_abort(self, identifier: str, record: dict) -> None:
        command = self.commands.get(identifier, {})
        ok = bool(record.get("success"))
        detail = "" if ok else str(record.get("error", "abort refused"))
        if not ok:
            # pi refused the abort, so the agent was not stopped: a later steer
            # or compact is legitimate again.
            self.abort_requested = False
        if self.compact_cycle:
            self.cycle_abort_answer = True
            self.end_aborted_cycle()
        self.journal.write("result", id=identifier, ok=ok,
                           **{"from": command.get("from", "-")}, action="abort",
                           detail=detail)
        self.write_result(identifier, {"id": identifier, "ok": ok,
                                       "status": "done" if ok else "failed",
                                       "detail": detail, "data": {}})

    def handle_compact(self, identifier: str, record: dict) -> None:
        command = self.commands.get(identifier, {})
        ok = bool(record.get("success"))
        error = "" if ok else str(record.get("error", "compaction failed"))
        detail = "compaction succeeded" if ok else "compaction failed: %s" % error
        self.journal.write("result", id=identifier, ok=ok,
                           **{"from": command.get("from", "-")}, action="compact",
                           detail=detail, text=command.get("text", ""))
        self.write_result(identifier, {"id": identifier, "ok": ok,
                                       "status": "done", "detail": detail,
                                       "data": whitelist(record.get("data"),
                                                         ("tokensBefore",))})
        if self.abort_requested:
            # An abort was asked for during the cycle: it ends without a resume
            # prompt. The abort answer may arrive before or after this one.
            self.cycle_compact_answer = True
            if self.compact_cycle:
                self.end_aborted_cycle()
            return
        request = "drv-resume-%d" % (len(self.resume_requests) + 1)
        label = "[controller note | from controller | %s | id %s]" % (
            command.get("created", "-"), identifier)
        message = "\n".join((
            label,
            "The controller interrupted this run to compact your context (%s). "
            "Continue the task. If a context notice asks you to yield, do "
            "that." % detail,
        ))
        self.resume_requests[request] = identifier
        self.journal.write("sent", id=identifier, ok=True,
                           **{"from": command.get("from", "-")},
                           action="resume", detail=request)
        self.send({"id": request, "type": "prompt", "message": message})

    def end_aborted_cycle(self) -> None:
        """End a compaction cycle an abort stopped, once BOTH answers are in.

        pi emits no further `agent_settled` after an abort during a compaction,
        so the settle this cycle already saw is the run's end and the driver has
        to act on it itself. A cycle that carried NO settle belongs to an idle
        agent: nothing has ended then, so the driver waits for the next settle
        exactly as it does after a normal cycle.
        """
        if not (self.cycle_abort_answer and self.cycle_compact_answer):
            return
        if self.resume_requests:
            return       # a resume prompt is out; the run continues
        self.compact_cycle = False
        if self.settle_seen_in_cycle:
            self.settled = True

    def note_clear(self, record: dict) -> None:
        data = record.get("data") if isinstance(record.get("data"), dict) else {}
        for field in ("steering", "followUp"):
            for text in data.get(field) or []:
                if isinstance(text, str) and text:
                    self.journal.write("undelivered", ok=False,
                                       detail="clear_queue", text=text)

    # ---- start: session header and the first prompt --------------------------
    def read_header(self, record: dict) -> None:
        data = record.get("data")
        identifier = data.get("sessionId") if isinstance(data, dict) else None
        if not record.get("success") or not isinstance(identifier, str) or not identifier:
            say("pi did not answer get_state with a session id; giving up")
            self.exit_code = EXIT_DRIVER_FAILURE
            self.session_id = None
            return
        self.session_id = identifier
        self.write_header()

    def read_prompt(self, record: dict) -> None:
        data = record.get("data") if isinstance(record.get("data"), dict) else {}
        disposition = data.get("disposition", "")
        if not record.get("success"):
            say("pi rejected the prompt: %s" % (record.get("error", "no reason given")))
            self.exit_code = EXIT_DRIVER_FAILURE
            return
        if disposition == "handled":
            say("pi handled the prompt as an extension command; no run started")
            self.exit_code = EXIT_DRIVER_FAILURE
            return
        self.prompt_accepted = True
        self.control.mark_open()

    def read_resume(self, request: str, record: dict) -> None:
        identifier = self.resume_requests.pop(request, "-")
        data = record.get("data") if isinstance(record.get("data"), dict) else {}
        disposition = data.get("disposition", "")
        if not record.get("success") or disposition == "handled":
            say("pi rejected the resume prompt after the compaction (%s); giving up"
                % disposition)
            self.exit_code = EXIT_DRIVER_FAILURE
            return
        self.compact_cycle = False
        self.journal.write("result", id=identifier, ok=True, **{"from": "-"},
                           action="resume", detail="accepted")
        if self.cycle_abort_answer and self.cycle_compact_answer:
            # Every answer of the aborted cycle is in: the run ends if that cycle
            # carried the run's own settle. (An abort held during the cycle is
            # taken by the next inbox pass.)
            self.end_aborted_cycle()

    # ---- the loop ------------------------------------------------------------
    def wait_for(self, request: str) -> bool:
        """Read records until the named response arrives, or the child goes."""
        while request not in self.responses and self.exit_code == 0:
            kind, line = self.next_record(POLL_SECONDS)
            if kind == "eof":
                return False
            if kind == "timeout":
                continue
            self.consume(line)
        return request in self.responses and self.exit_code == 0

    def consume(self, line: bytes) -> None:
        """Handle one stdout record."""
        record = self.parse(line)
        if record is not None and record.get("type") == "response":
            self.handle_response(record)
            self.publish(line, record)
            return
        if record is not None and record.get("type") == "agent_settled":
            self.publish(line, record)
            if self.compact_cycle:
                # `compact` aborts the running agent, so this settle is the run's
                # own; it is END-of-run only together with an abort answer (see
                # end_aborted_cycle).
                self.settle_seen_in_cycle = True
            else:
                self.settled = True
            return
        self.publish(line, record)

    def loop(self) -> None:
        while not self.settled and self.exit_code == 0:
            kind, line = self.next_record(POLL_SECONDS)
            if kind == "eof":
                self.child_gone()
                return
            if kind == "line":
                self.consume(line)
            self.take_inbox()

    # ---- end ----------------------------------------------------------------
    def fail_taken(self, reason: str) -> int:
        """Answer every command already taken and unanswered: `failed`.

        Returns how many were answered this way: a command the child never
        answered is a lost command, and the caller reports it.
        """
        lost = 0
        for identifier in sorted(self.commands):
            if (self.control.results / (identifier + ".json")).exists():
                continue
            command = self.commands[identifier]
            lost += 1
            self.journal.write("result", id=identifier, ok=False,
                               **{"from": command.get("from", "-")},
                               action=command.get("action", "-"), detail=reason,
                               text=command.get("text", ""))
            self.write_result(identifier, {"id": identifier, "ok": False,
                                           "status": "failed",
                                           "detail": reason, "data": {}})
        return lost

    def sweep_inbox(self, detail: str) -> None:
        """Answer and remove every command file still queued, and nothing else.

        Used on EVERY end path (settled run, dead child, error exit, refused
        resume, start failure): a queued command is never executed later by the
        next child of a continued run, or at all -- it is answered here with a
        journal line carrying its sender, action and text when the file could be
        parsed. A dot-prefixed file belongs to a sender that is still writing it
        (L5) and is left alone.
        """
        try:
            names = sorted(os.listdir(self.control.inbox))
        except OSError:
            return
        for name in names:
            if name.startswith(TEMP_PREFIX):
                continue
            path = self.control.inbox / name
            if not name.endswith(".json"):
                self.remove(path)      # never a command: nothing can answer it
                continue
            identifier = name[:-len(".json")]
            if is_symlink(path) or not is_regular(path):
                self.remove(path)
                self.reject(identifier, "the command file is not a regular file",
                            "-", "-")
                continue
            parsed = self.read_command(path, identifier)
            self.remove(path)
            if isinstance(parsed, str):
                self.reject(identifier, parsed, "-", "-")
                continue
            self.discard_command(identifier, detail, parsed)

    def flush_buffer(self) -> None:
        """Write every held record without waiting for a session header.

        A run that fails before `get_state` answers never produces one, and
        dropping what pi already wrote is worse than a stream without a header.
        """
        self.header_written = True
        held = self.buffer
        self.buffer = []
        for raw in held:
            self.publish(raw, self.parse(raw))

    def stop_child(self) -> int:
        """End pi the documented way and keep every record it wrote.

        stdin is closed (never a signal), then pi's stdout is read to EOF BEFORE
        the child is waited for: a record written just before an exit must still
        reach the stream, and the caller must see the child's own status.
        """
        self.close_stdin()
        while True:
            kind, line = self.next_record(POLL_SECONDS)
            if kind == "eof":
                break
            if kind == "line":
                self.consume(line)
        return self.child_status()

    def fail_start(self, reason: str) -> int:
        """End a run that never got under way, keeping what pi wrote."""
        self.flush_buffer()
        status = self.stop_child()
        code = status if status != 0 else EXIT_DRIVER_FAILURE
        say("%s; pi exited (status %d), giving up" % (reason, status))
        self.fail_taken("pi exited")
        # Last thing before the lock is released: nothing stays queued.
        self.sweep_inbox("stale")
        return code

    def fail_run(self) -> int:
        """End a run that stopped on an error, keeping what pi wrote."""
        status = self.stop_child()
        self.control.mark_closed()
        say("pi exited (status %d) before the run settled; giving up" % status)
        self.fail_taken("pi exited")
        # Last thing before the lock is released: nothing stays queued.
        self.sweep_inbox("stale")
        return self.exit_code if self.exit_code != 0 else EXIT_DRIVER_FAILURE

    def child_gone(self) -> None:
        """pi's stdout closed before the run settled; the caller ends the run."""
        self.control.mark_closed()
        status = self.child_status()
        say("pi exited (status %d) before the run settled; giving up" % status)
        self.exit_code = status if status != 0 else EXIT_DRIVER_FAILURE

    def finish(self) -> int:
        self.control.mark_closed()
        # A response for a command sent just before the settle arrives just
        # after it (an abort answer, for one), so the driver keeps reading for
        # them -- bounded, because a command pi never answers must not hold the
        # end of a run for minutes.
        idle = 0
        while self.pending and idle < DRAIN_POLLS:
            kind, line = self.next_record(POLL_SECONDS)
            if kind == "eof":
                break
            if kind == "line":
                idle = 0
                self.consume(line)
                continue
            idle += 1
        lost = self.fail_taken("pi exited" if self.seen_eof
                               else "no response before the run ended")
        if lost and self.seen_eof:
            # pi died while it still owed an answer: the run did not end
            # cleanly, and the driver says so instead of exiting 0.
            self.exit_code = EXIT_DRIVER_FAILURE
        self.send({"id": "drv-clear", "type": "clear_queue"})
        kind, line = self.next_record(POLL_SECONDS)
        if kind == "line":
            self.consume(line)
        for identifier in sorted(self.steer_accepted):
            if identifier in self.steer_seen:
                continue
            command = self.commands.get(identifier, {})
            self.journal.write("undelivered", id=identifier, ok=False,
                               **{"from": command.get("from", "-")},
                               action="steer", detail="accepted, never delivered",
                               text=command.get("text", ""))
        status = self.stop_child()
        # The inbox is swept LAST, before the lock is released, so even a command
        # queued while the child was winding down is answered and removed.
        self.sweep_inbox("stale")
        if self.exit_code != 0:
            return self.exit_code
        return status

    # ---- entry --------------------------------------------------------------
    def start(self) -> int:
        # Every file already in the inbox belongs to an earlier child of the same
        # run name (an empty-completion continuation or a `resume` launch reuses
        # the SAME `<run>.ctl`): it is answered `rejected`/`stale` and removed
        # here, so it is NEVER executed by this child.
        self.sweep_inbox("stale")
        self.spawn()
        self.send({"id": "drv-state", "type": "get_state"})
        if not self.wait_for("drv-state") or self.session_id is None:
            return self.fail_start("pi did not answer get_state with a session id")
        self.send({"id": "drv-prompt", "type": "prompt", "message": self.prompt})
        if not self.wait_for("drv-prompt") or not self.prompt_accepted:
            return self.fail_start("the first prompt was not accepted")
        self.loop()
        if self.exit_code != 0:
            return self.fail_run()
        return self.finish()


def command_run(args: argparse.Namespace, command: list) -> int:
    if not NAME_PATTERN.fullmatch(args.run):
        say("invalid run name: %s" % args.run)
        return EXIT_BAD_CONFIG
    runs_dir = Path(args.runs_dir)
    if not runs_dir.is_dir():
        say("the runs directory does not exist: %s" % runs_dir)
        return EXIT_BAD_CONFIG
    control = Control(runs_dir, args.run)
    error = control.prepare()
    if error is not None:
        say(error)
        return EXIT_BAD_CONFIG
    journal = Journal(runs_dir / ("%s.control.journal" % args.run))
    driver = Driver(args, command, control, journal)
    # The journal is a run RECORD: create it with the control directory, so a
    # run that accepts no command still has the (empty) audit trail beside its
    # other records instead of one that appears only after the first command.
    try:
        with journal.path.open("a", encoding="utf-8"):
            pass
    except OSError as error:
        say("cannot create the control journal %s: %s" % (journal.path, error))
        return EXIT_BAD_CONFIG
    # Files already queued belong to a run that is over: they are journalled,
    # answered `rejected`/`stale` and removed by the driver's own first sweep
    # (fail_start or finish), so they are never executed. Nothing is answered
    # here, before the driver owns the lock.
    control.mark_closed()
    return driver.start()


def command_send(args: argparse.Namespace) -> int:
    if not NAME_PATTERN.fullmatch(args.run):
        say("invalid run name: %s" % args.run)
        return EXIT_SEND_REFUSED
    if not NAME_PATTERN.fullmatch(args.sender):
        say("invalid sender name: %s" % args.sender)
        return EXIT_SEND_REFUSED
    if args.action not in ACTIONS:
        say("unknown action: %s" % args.action)
        return EXIT_SEND_REFUSED
    if args.wait < 1 or args.wait > 3600:
        say("--wait must be between 1 and 3600 seconds")
        return EXIT_SEND_REFUSED
    runs_dir = Path(args.runs_dir)
    control = Control(runs_dir, args.run)
    if (runs_dir / ("%s.done" % args.run)).exists():
        say("run %s has finished (<run>.done exists); nothing was queued" % args.run)
        return EXIT_SEND_REFUSED
    for candidate in (control.path, control.open_path):
        if is_symlink(candidate):
            say("%s is a symlink; refusing" % candidate)
            return EXIT_SEND_REFUSED
    if not control.path.is_dir() or not control.open_path.exists():
        # AGC-50 part 3: a run launched on the PRINT transport has no control directory BY DESIGN,
        # and the old text ("dead or broken") blamed a run that was alive throughout. The launch now
        # records its transport, so this refusal can say WHICH case it is instead of collapsing three
        # distinct states into one sentence that reads as a failure.
        transport_record = runs_dir / ("%s.transport" % args.run)
        if transport_record.is_file() and transport_record.read_text(encoding="utf-8",
                                                                     errors="replace").strip() == "print":
            say("run %s was launched on the PRINT transport, which has no input channel: steering "
                "and abort are unavailable for this run by DESIGN, not because it is dead or broken "
                "(nothing was queued). Relaunch with PI_TRANSPORT=rpc to get a steerable run"
                % args.run)
            return EXIT_SEND_REFUSED
        say("run %s has no live control directory (%s); nothing was queued"
            % (args.run, control.path))
        return EXIT_SEND_REFUSED
    if not is_regular(control.lock_path):
        say("run %s has no control lock; nothing was queued" % args.run)
        return EXIT_SEND_REFUSED
    try:
        lock_fd = os.open(control.lock_path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as error:
        say("cannot open %s: %s" % (control.lock_path, error))
        return EXIT_SEND_REFUSED
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            # The driver holds the exclusive lock, which is what "live" means.
            pass
        else:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
            say("no live driver holds %s; nothing was queued" % control.lock_path)
            return EXIT_SEND_REFUSED
    finally:
        os.close(lock_fd)
    text = sys.stdin.read()
    if args.action in ("state", "abort"):
        # These two take no text, and the empty stdin the wrapper always gives
        # them is a here-string's newline, not a note.
        if text.strip():
            say("%s takes no text" % args.action)
            return EXIT_SEND_REFUSED
        text = ""
    elif args.action == "compact":
        # An empty stdin is "no custom instruction", not one.
        text = text.rstrip("\n")
        if not text.strip():
            text = ""
    elif args.action == "steer":
        if not text.strip():
            say("steer needs a note text on stdin")
            return EXIT_SEND_REFUSED
        text = text.rstrip("\n")
    if len(text.encode("utf-8")) > TEXT_BYTE_LIMIT:
        say("the note text is longer than %d bytes" % TEXT_BYTE_LIMIT)
        return EXIT_SEND_REFUSED
    identifier = "%s-%012x" % (now_compact(), int.from_bytes(os.urandom(6), "big"))
    body = {"id": identifier, "action": args.action, "from": args.sender,
            "created": now_iso()}
    if text != "":
        body["text"] = text
    temporary = control.inbox / (TEMP_PREFIX + identifier + ".json")
    try:
        write_atomic(temporary, json.dumps(body, sort_keys=True, separators=(",", ":")) + "\n")
    except OSError as error:
        say("cannot write the command: %s" % error)
        return EXIT_SEND_REFUSED
    final = control.inbox / (identifier + ".json")
    try:
        os.rename(temporary, final)
    except OSError as error:
        say("cannot queue the command: %s" % error)
        try:
            os.unlink(temporary)
        except OSError:
            pass
        return EXIT_SEND_REFUSED
    result_path = control.results / (identifier + ".json")
    decl_id = identifier
    deadline = time.monotonic() + args.wait
    while True:
        if is_regular(result_path):
            try:
                result = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                say("the result file is unreadable: %s" % error)
                return EXIT_SEND_BAD_RESULT
            print(json.dumps(result, sort_keys=True, separators=(",", ":")))
            return EXIT_SEND_OK if result.get("ok") else EXIT_SEND_BAD_RESULT
        # A free lock is the ONE symptom that says the driver is gone: it is
        # released last, after the driver has answered everything it held, so
        # neither `<run>.ctl/open` nor an absent result may be read as "lost".
        if not is_regular(control.lock_path):
            return send_lost(args.run, decl_id, final, "the driver's control lock is gone")
        try:
            lock_fd = os.open(control.lock_path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError as error:
            say("cannot open %s: %s" % (control.lock_path, error))
            return EXIT_SEND_BAD_RESULT
        try:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except OSError:
                pass
            else:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                return send_lost(args.run, decl_id, final,
                                 "no driver holds the control lock")
        finally:
            os.close(lock_fd)
        if time.monotonic() >= deadline:
            # L6: what is TRUE now. A file the driver already took was sent to
            # pi; one still in the inbox is only queued.
            if final.exists():
                say("no result for %s after %ss; the command is still queued in "
                    "the inbox (%s)" % (decl_id, args.wait, control.inbox))
            else:
                say("no result for %s after %ss; it was sent to pi, no result yet"
                    % (decl_id, args.wait))
            return EXIT_SEND_TIMEOUT
        time.sleep(SEND_POLL_SECONDS)


def send_lost(run: str, identifier: str, final: Path, reason: str) -> int:
    """The driver is gone and left no result: that command was never executed.

    Our own inbox file is removed if it is still there (otherwise it would be
    executed by the next child of a continued run), and the message says the
    command was not executed instead of only naming an id.
    """
    removed = False
    try:
        os.unlink(final)
        removed = True
    except FileNotFoundError:
        pass
    except OSError as error:
        say("cannot remove %s: %s" % (final, error))
    say("the driver for run %s is gone (%s); command %s was not executed%s"
        % (run, reason, identifier,
           " (its inbox file was removed)" if removed else ""))
    return EXIT_SEND_BAD_RESULT


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Own one pi --mode rpc child and carry commands to it.")
    subparsers = parser.add_subparsers(dest="command_name", required=True)
    run = subparsers.add_parser("run", help="own one pi rpc child for one run")
    run.add_argument("--run", required=True)
    run.add_argument("--runs-dir", required=True)
    run.add_argument("--prompt", required=True)
    run.add_argument("child", nargs=argparse.REMAINDER)
    send = subparsers.add_parser("send", help="queue one command and read its result")
    send.add_argument("--runs-dir", required=True)
    send.add_argument("--run", required=True)
    send.add_argument("--action", required=True)
    send.add_argument("--from", dest="sender", default="controller")
    send.add_argument("--wait", type=int, default=120)
    return parser


def main(argv: list) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command_name == "run":
        child = list(args.child)
        if child and child[0] == "--":
            child = child[1:]
        if not child:
            say("run needs the child command after --")
            return EXIT_BAD_CONFIG
        return command_run(args, child)
    return command_send(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
