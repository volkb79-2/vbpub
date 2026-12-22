"""Process-environment hygiene for the whole suite (W3-PREP).

``conftest._restore_process_environment`` snapshots ``os.environ`` around every test.
The ``test_zz`` name sorts this file last in a normal run; the probe below also holds in
any order, because it checks the session-start baseline recorded by ``conftest`` rather
than relying on position.
"""
from __future__ import annotations

import os

from tests import conftest

_LEAK_NAMES = ("PYTHONUNBUFFERED",)


def _leaked(env) -> dict[str, str]:
    return {
        key: value for key, value in env.items()
        if key.startswith("CMRU_INTERNAL_") or key in _LEAK_NAMES
    }


def test_preserved_environ_undoes_additions_changes_and_removals(monkeypatch):
    monkeypatch.setenv("W3PREP_KEEP", "orig")
    monkeypatch.setenv("W3PREP_REMOVE", "x")
    monkeypatch.delenv("W3PREP_ADD", raising=False)
    snapshot = dict(os.environ)

    with conftest.preserved_environ():
        os.environ["W3PREP_ADD"] = "1"
        os.environ["W3PREP_KEEP"] = "changed"
        del os.environ["W3PREP_REMOVE"]
        os.environ["CMRU_INTERNAL_RUN_LOG"] = "/tmp/leak.log"
        os.environ["PYTHONUNBUFFERED"] = "1"

    assert dict(os.environ) == snapshot


def test_preserved_environ_restores_even_when_the_body_raises():
    before = dict(os.environ)
    try:
        with conftest.preserved_environ():
            os.environ["CMRU_INTERNAL_SHOW_RUN_DETAILS"] = "1"
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert dict(os.environ) == before


def test_zz_a_test_that_writes_the_environment_directly_does_not_leak_to_the_next():
    os.environ["CMRU_INTERNAL_LOG_PREFIX_TIME_SHORT"] = "1"
    os.environ["PYTHONUNBUFFERED"] = "1"


def test_zz_no_internal_name_or_pythonunbuffered_leaked_from_any_earlier_test():
    leaked = {
        key: value for key, value in _leaked(os.environ).items()
        if conftest.SESSION_START_ENVIRON.get(key) != value
    }
    assert not leaked, f"an earlier test leaked into the process environment: {leaked}"


# ── the same hygiene for SIGNAL DISPOSITIONS (KI-251's suite, measured 2026-12-22) ────────────
# The installer tests ``exec`` the rendered ``get.py``, whose module body calls
# ``signal.signal(SIGINT|SIGTERM, _cleanup_on_signal)``. Because ``exec`` runs it in THIS process,
# that handler outlives the test, and ``cli_extended.procio._SignalScope`` deliberately never
# replaces a caller's handler (CLI-EXT-51) — so any later test asserting a takeover failed with
# ``<function _cleanup_on_signal at ...> is not <function ...>``. It reproduced in the full suite
# only, in BOTH this devcontainer and the gate container, and cost cmru 8.2.2's release gate.
# ``conftest._restore_signal_dispositions`` is the fix; this is its witness pair.


def test_a_test_that_installs_a_handler_does_not_leak_it_to_the_next():
    """RED before the autouse restore: this handler would reach the next test."""
    import signal as _signal

    _signal.signal(_signal.SIGTERM, lambda _signum, _frame: None)


def test_zz_no_test_is_left_with_a_foreign_signal_handler():
    """The session-start baseline must still hold: nothing else installed a handler."""
    import signal as _signal

    for signum in (conftest._PROCESS_SIGNAL_DISPOSITIONS):
        observed = _signal.getsignal(signum)
        baseline = conftest.SESSION_START_SIGNAL_DISPOSITIONS[signum]
        assert observed is baseline, (
            f"{getattr(signum, 'name', signum)} is {observed!r}, but the session started with "
            f"{baseline!r}: an earlier test leaked a signal handler"
        )
