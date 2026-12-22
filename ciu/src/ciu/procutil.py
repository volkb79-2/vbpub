"""Subprocess discipline for CIU.

Bounded reads are shared cli-extended behaviour, not a private ciu loop.
``run_cmd(capture=True)`` delegates to :func:`cli_extended.procio.run_capture`;
``run_streaming`` is used directly by the Compose execution boundary. The
remaining direct subprocess sites are explicit exceptions in the CIU-220 guard
test.

Rules
-----
- ``run_cmd`` MUST NOT call ``sys.exit``; callers decide what to do on failure.
- On ``check=True``, raises ``subprocess.CalledProcessError`` enriched with a
  human-readable message containing the command, returncode, and the last few
  lines of stderr.
- ``FileNotFoundError`` (command not found) and ``subprocess.TimeoutExpired``
  propagate to the caller with their established public shapes.
- An interruption of a captured read (a main-thread ``KeyboardInterrupt``,
  ``SystemExit`` or a caller handler that raises) terminates the child's process
  group before it propagates: no capture outlives its child, and no interrupted
  child outlives its caller (CIU-234). That is ``procio``'s own exception arm,
  and it is why every captured call runs on the MAIN thread: cli-extended
  0.8.1's ``_SignalScope`` installs handlers from the main thread only and takes
  over only a DEFAULT disposition, so a caller's own raising handler survives
  (CLI-EXT-51) while the scope still reaps the group on the exception it raises.
- A capture MUST NOT run in a helper thread. CIU-234's interim workaround ran
  ``run_capture`` in a joined worker and reaped the child group from the worker's
  ``/proc/self/task/<tid>/children`` because a worker never gets a signal scope;
  it was DELETED (L2) once cli-extended 0.8.1 was the gate image, and re-adding
  one reintroduces the orphan it was written to hide.
"""
from __future__ import annotations

import codecs
import io
import subprocess
import sys
from typing import IO, Any

from cli_extended import procio


def _decode_output(value: bytes | str | None) -> str | None:
    """Preserve CIU's UTF-8 replacement and universal-newline text contract."""
    if isinstance(value, bytes):
        decoder = io.IncrementalNewlineDecoder(
            codecs.getincrementaldecoder("utf-8")("replace"),
            translate=True,
        )
        return decoder.decode(value, final=True)
    return value


def run_cmd(
    cmd: list[str],
    *,
    timeout: float | None = None,
    check: bool = False,
    env: dict | None = None,
    cwd: str | None = None,
    capture: bool = True,
    input: str | None = None,
    binary: bool = False,
) -> subprocess.CompletedProcess:
    """Run *cmd* as a subprocess and return the ``CompletedProcess``.

    Parameters
    ----------
    cmd:
        Argument list for the child process (must not be empty).
    timeout:
        Optional wall-clock timeout in seconds.  On expiry,
        ``subprocess.TimeoutExpired`` propagates to the caller.
    check:
        When *True* and the process exits with a non-zero code, raise a
        ``subprocess.CalledProcessError`` whose ``stderr`` attribute and
        ``str()`` include the command, returncode, and the last 20 lines of
        captured stderr.
    env:
        Optional environment dict for the child process.  *None* inherits the
        current process environment.
    cwd:
        Optional working directory for the child process.
    capture:
        When *True* (the default), capture both stdout and stderr
        (``capture_output=True``).  When *False*, both streams are passed
        through to the parent's stdout/stderr.
    input:
        Optional text written to the child's stdin (e.g. a SQL script piped
        to ``psql -f -``). *None* (the default) leaves stdin untouched —
        identical to every pre-existing caller that never passed this.
    binary:
        When *True*, ``stdout``/``stderr`` are the child's bytes exactly as it
        wrote them, with no decoding at all: the byte-preserving path for a
        caller that judges BYTES (a NUL byte or invalid UTF-8 is a fact to
        refuse, not replacement text). Only the capture branch is affected; with
        ``capture=False`` there is no captured stream either way.

    Returns
    -------
    subprocess.CompletedProcess
        Always in text mode (``encoding='utf-8'``, ``errors='replace'``), or
        with the raw ``bytes`` streams when ``binary=True``.

    Raises
    ------
    subprocess.CalledProcessError
        When ``check=True`` and the child exits non-zero.  The exception is
        enriched with a clear message including cmd, returncode and stderr tail.
    FileNotFoundError
        When the executable is not found on PATH.  Propagates unchanged.
    subprocess.TimeoutExpired
        When *timeout* is exceeded. ``output`` and ``stderr`` are text strings
        (``""`` for a stream with no captured bytes), never bytes or ``None``.
    """
    if capture:
        stdin_input = input.encode("utf-8") if input is not None else None
        capture_arguments = {
            "cwd": cwd,
            "env": env,
            "input": stdin_input,
            "timeout": timeout,
            "text": False,
        }
        try:
            # Main thread on purpose: procio's signal scope installs handlers there
            # only, and it keeps a caller's own handler (CLI-EXT-51). Run this in a
            # worker and the caller's question -- "does my handler survive?" -- is
            # answered by nobody, which is the orphan CIU-234 recorded.
            captured = procio.run_capture(cmd, **capture_arguments)
        except subprocess.TimeoutExpired as exc:
            raise subprocess.TimeoutExpired(
                exc.cmd,
                exc.timeout,
                output=_decode_output(exc.output),
                stderr=_decode_output(exc.stderr),
            ) from exc
        if captured.warning is not None:
            print(f"[WARN] {captured.warning}", file=sys.stderr, flush=True)
        result = subprocess.CompletedProcess(
            captured.args,
            captured.returncode,
            captured.stdout if binary else _decode_output(captured.stdout),
            captured.stderr if binary else _decode_output(captured.stderr),
        )
    else:
        result = subprocess.run(
            cmd,
            check=False,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            cwd=cwd,
            input=input,
        )

    if check and result.returncode != 0:
        stderr_text = _decode_output(result.stderr) or ""
        # Include up to the last 20 lines of stderr for context.
        tail_lines = stderr_text.splitlines()[-20:]
        tail = "\n".join(tail_lines)
        cmd_str = " ".join(cmd)
        message = (
            f"Command failed (exit {result.returncode}): {cmd_str}"
            + (f"\nstderr:\n{tail}" if tail else "")
        )
        exc = subprocess.CalledProcessError(
            result.returncode, cmd, output=result.stdout, stderr=result.stderr
        )
        # Attach the enriched message as a string representation aid.
        exc.args = (message,)
        raise exc

    return result


def docker(args: list[str], **kw: Any) -> subprocess.CompletedProcess:
    """Thin wrapper: run ``docker <args>`` via :func:`run_cmd`.

    All keyword arguments are forwarded to :func:`run_cmd` unchanged
    (``timeout``, ``check``, ``env``, ``cwd``, ``capture``, ``input``).
    """
    return run_cmd(["docker", *args], **kw)


def popen(
    cmd: list[str],
    *,
    env: dict | None = None,
    cwd: str | None = None,
    stdin: int | IO | None = None,
    stdout: int | IO | None = None,
    stderr: int | IO | None = None,
    text: bool = True,
    bufsize: int = -1,
    start_new_session: bool = False,
) -> subprocess.Popen:
    """Start a long-lived child whose lifecycle the caller observes.

    This is the streaming companion to :func:`run_cmd`; it exists for CIU's
    foreground one-shot lifecycle, where the controller must inspect and
    signal a container while Compose remains attached to it.
    """
    return subprocess.Popen(
        cmd,
        env=env,
        cwd=cwd,
        stdin=stdin,
        stdout=stdout,
        stderr=stderr,
        text=text,
        bufsize=bufsize,
        start_new_session=start_new_session,
    )
