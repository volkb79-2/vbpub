"""Step 1 validates its API key through tnt's pinned transport."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest

GOLDEN_ROOT = Path(__file__).resolve().parents[1]
TRUENAS_ROOT = GOLDEN_ROOT.parent
TNT_SRC = TRUENAS_ROOT.parent.parent / "truenas" / "tnt" / "src"
sys.path.insert(0, str(TNT_SRC))

from tnt import transport  # noqa: E402


def _load_step1():
    spec = importlib.util.spec_from_file_location(
        "golden_step1_api_validation", GOLDEN_ROOT / "step1-install-prepare-truenas.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


STEP1 = _load_step1()


def test_validate_api_key_uses_the_pinned_tnt_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[tuple[str, object]] = []

    class Client:
        def call(self, method: str):
            events.append(("call", method))
            return {"version": "27.0.0-RC.1"}

        def close(self) -> None:
            events.append(("close", None))

    def connect(profile, secret, *, insecure_ack=False, **_kwargs):
        events.append(("profile", (profile.name, profile.url, profile.username, profile.tls, profile.auth)))
        events.append(("secret", secret))
        events.append(("insecure_ack", insecure_ack))
        return Client()

    key = "fake-api-key-value"
    monkeypatch.setattr(transport, "connect", connect)

    assert STEP1.validate_api_key(key, "wss://127.0.0.1:8443/api/current") == {
        "version": "27.0.0-RC.1"
    }
    assert events[0] == (
        "profile", ("golden-source", "wss://127.0.0.1:8443/api/current", "truenas_admin", "insecure", "api_key")
    )
    assert events[1][0] == "secret"
    assert events[2:] == [("insecure_ack", True), ("call", "system.info"), ("close", None)]
    assert key not in repr(events[1][1])


def test_validate_api_key_closes_and_never_echoes_a_transport_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    key = "fake-api-key-value"

    class Client:
        def call(self, method: str):
            events.append(method)
            raise RuntimeError(f"server echoed {key}")

        def close(self) -> None:
            events.append("closed")

    monkeypatch.setattr(transport, "connect", lambda *_args, **_kwargs: Client())

    with pytest.raises(STEP1.StepError, match=r"tnt transport authentication \(RuntimeError\)") as error:
        STEP1.validate_api_key(key, "wss://127.0.0.1:8443/api/current")
    assert events == ["system.info", "closed"]
    assert key not in str(error.value)
