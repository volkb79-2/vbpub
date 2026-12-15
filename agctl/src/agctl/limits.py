"""Allowance observations, each labelled with its own class and observation time.

AGC-11's binding rule (record §12.2, superseding §11.7) is the whole design of this
module, and it is a rule about what may be RENDERED, not merely about what is stored:

* **`live`** — read now over the provider's own non-generating channel. The figure is a
  `used_percent`, which is something the provider itself said at `observed_at`. For OpenAI
  this is the Codex app-server's `account/rateLimits/read`; it costs no inference.
* **`unknown`** — there is no live reader. It **may rank and must be labelled**, and it
  is never rendered as a figure and never first by default. `used_percent` is `None`, not
  `0`: "we do not know" and "nothing is used" are different claims and a 0% would be
  read as the second one.
* **A recorded `rate_limits` snapshot is NOT a class at all.** It says what a window
  looked like when some turn reached the server, it cannot attribute consumption to one
  controller, and it is stale by construction (record §12.2). The operator removed that
  rendering outright (§13.1: "plain useless to be removed"), so this module has no
  snapshot path to remove again.
* **A local block is a HINT.** Open Design's `blocked_until_epoch` orders candidates; it
  never refuses one and never outranks the provider's 402 (record §12.2, CTL-42). It is
  rendered as its own field with its own staleness, not folded into a percentage.
* **No generation, no retry loop, no probe.** Reading allowance must not spend inference:
  a launch gate that queries the provider is the "dead-account hand probe" the record
  forbids, and a retry loop against a 402 spends the very window it measures.

The app-server channel is injected (`query`), so every branch here is exercised by a fake
in the tests and the real call has exactly one untested line rather than a whole path.
"""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from .accounts import Account, AccountRegistry

LIVE = "live"
UNKNOWN = "unknown"

# The app-server method that answers the window, measured 2026-12-15 on codex-cli 0.177.4.
# `account/rateLimits` (without `/read`) is REFUSED by the server, so the name is pinned to
# the one that answered rather than composed from the neighbouring `account/read`.
RATE_LIMITS_METHOD = "account/rateLimits/read"
# A Codex subscription is a ChatGPT login with a home; the app-server reports these plan
# types. Anything else logged into that home is not a plan this reader can attribute.
PLAN_TYPES = frozenset({"free", "plus", "pro", "team", "business", "enterprise", "edu"})
# `codex app-server` answers in under a second locally; the cap exists so a wedged local
# process cannot hang a read-only verb. It is a LOCAL process, never a host.
APP_SERVER_TIMEOUT_S = 30


@dataclass(frozen=True)
class Window:
    """One limit window as the provider stated it: a percentage and its own reset.

    `used_percent` is what the provider said at the observation time; `window_minutes` is
    the width the provider declared for it (300 = the 5-hour window, 10080 = the weekly
    one), so a reader never has to recognise a window by its duration alone.
    """

    used_percent: float
    window_minutes: float | None
    resets_at: float | None


@dataclass(frozen=True)
class Observation:
    """One account's allowance fact, or the reason it has none.

    BOTH windows are carried. Measured 2026-12-15: a Codex response reported primary 0 %
    (5 h) while secondary was 72 % (weekly), so reporting only `primary` would have
    rendered a nearly-exhausted account as untouched — the exact "number that looks like
    an allowance and is not one" the operator removed from the estate (§13.1). Whichever
    window bounds the next launch is the SELECTOR's question (P3); this reader's job is to
    report every window the provider stated, each with its own reset.
    """

    account: str
    source: str
    observed_at: float
    primary: Window | None
    secondary: Window | None
    detail: str | None

    @property
    def used_percent(self) -> float | None:
        """The highest stated percentage across windows, or None when nothing was stated.

        A single number for callers that want one, chosen as the WORST case on purpose: a
        caller that ignores the windows must still not understate exhaustion.
        """

        stated = [
            window.used_percent
            for window in (self.primary, self.secondary)
            if window is not None
        ]
        return max(stated) if stated else None


@dataclass(frozen=True)
class Hint:
    """A local ordering fact. It never refuses and never becomes a percentage."""

    account: str
    blocked_until_epoch: float | None
    window_end_epoch: float | None
    observed_at: float | None


@dataclass(frozen=True)
class LimitsView:
    """The whole answer for one registry: live observations plus hints, side by side."""

    registry: Path
    observations: list[Observation] = field(default_factory=list)
    hints: list[Hint] = field(default_factory=list)


def _app_server_query(home: str, *messages: str, timeout_s: int = APP_SERVER_TIMEOUT_S) -> list[dict[str, Any]]:
    """Speak the Codex app-server JSON-RPC over stdio and return its JSON objects.

    This is the ONE line of real process code in this module: everything above it takes
    `query` as an argument, so the parsing, the classes and the rendering are all
    exercised without a Codex installation. The exchange follows `codex-models.sh`'s
    measured order — `initialize`, `initialized`, then the method — because the server
    closes the pipe before it answers a method sent ahead of `initialized`.
    """

    # The lines are written ONE AT A TIME with a pause between them, exactly as
    # `codex-models.sh` measured: a single write of all three lets the server read
    # `initialized` (and the method) before it has answered `initialize`, and it then
    # closes the pipe — the call returns no answer at all rather than an error.
    import os
    import threading

    try:
        process = subprocess.Popen(
            ["codex", "app-server", "--stdio"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env={"CODEX_HOME": home, "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
    except OSError as error:
        return [{"__error": f"app-server could not be started ({error})"}]
    assert process.stdin is not None and process.stdout is not None
    lines: list[str] = []
    reader = threading.Thread(
        target=lambda: lines.extend(process.stdout.read().splitlines()), daemon=True
    )
    reader.start()
    try:
        for index, message in enumerate(messages):
            process.stdin.write(message)
            process.stdin.flush()
            # 1 s before `initialized`, 1 s before the method (measured in the shell probe),
            # and the last pause lets the answer arrive before the pipe closes.
            if index + 1 < len(messages):
                _pause(1.0)
        _pause(3.0)
    except (BrokenPipeError, OSError) as error:
        return [{"__error": f"the app-server closed its stdin ({error})"}]
    finally:
        try:
            process.stdin.close()
        except OSError:  # pragma: no cover - already closed is not a failure
            pass
        try:
            process.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:  # pragma: no cover - a wedged local process
            process.kill()
    reader.join(timeout=timeout_s)
    objects: list[dict[str, Any]] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            objects.append(value)
    return objects


def _pause(seconds: float) -> None:
    """The one clock the exchange waits on, named so a test can replace it."""

    import time as _time

    _time.sleep(seconds)


def _path() -> str:
    import os

    return os.environ.get("PATH", "/usr/bin:/bin")


def _handshake(method: str, call_id: int) -> list[str]:
    """The three lines that make one method call, in the measured order."""

    return [
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"clientInfo": {"name": "agctl-limits", "version": "1"}},
            }
        )
        + "\n",
        json.dumps({"jsonrpc": "2.0", "method": "initialized", "params": {}}) + "\n",
        json.dumps({"jsonrpc": "2.0", "id": call_id, "method": method, "params": {}}) + "\n",
    ]


def _result_for(objects: list[dict[str, Any]], call_id: int) -> dict[str, Any] | None:
    for value in objects:
        if value.get("id") == call_id:
            return value
    return None


def _error_text(answer: Mapping[str, Any] | None) -> str | None:
    """The server's own refusal text, verbatim, when it refused."""

    if answer is None:
        return "the app-server returned no answer for the method"
    error = answer.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        return str(message) if message is not None else json.dumps(error)
    return None


def _epoch(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _window(body: Any) -> Window | None:
    """One limit window from the server's own object, or `None` when it stated no percentage."""

    if not isinstance(body, dict):
        return None
    used = body.get("usedPercent")
    if isinstance(used, bool) or not isinstance(used, (int, float)):
        return None
    return Window(
        used_percent=float(used),
        window_minutes=_epoch(body.get("windowDurationMins")),
        resets_at=_epoch(body.get("resetsAt")),
    )


def codex_observation(
    account: Account, *, query: Callable[..., list[dict[str, Any]],], clock: Callable[[], float]
) -> Observation:
    """One Codex-home account's LIVE windows, or an `unknown` carrying the server's reason.

    Both windows the server states are reported (`primary` is the short one and `secondary`
    the long one, each carrying its own `windowDurationMins`), because a response measured
    2026-12-15 reported primary 0 % beside secondary 72 %; dropping either would misstate
    the account. When the home has no usable login the server answers with an error and
    that error's own text becomes the detail — it names the URL and the 401, so an operator
    can tell "Pi's auth, not Codex's" from "no login at all".
    """

    home = account.auth_home
    if home is None:  # pragma: no cover - a registry account is checked to carry a source
        return unknown_observation(
            account,
            clock=clock,
            reason="the account declares no auth_home, so no Codex home is reachable",
        )
    if not Path(home).exists():
        return unknown_observation(
            account,
            clock=clock,
            reason=f"the Codex home {home} does not exist, so there is no login to read",
        )
    objects = query(home, *_handshake(RATE_LIMITS_METHOD, 2))
    answer = _result_for(objects, 2)
    error = _error_text(answer)
    if error is not None:
        return unknown_observation(account, clock=clock, reason=error)
    result = answer.get("result") if answer is not None else None
    limits = result.get("rateLimits") if isinstance(result, dict) else None
    if not isinstance(limits, dict):
        return unknown_observation(
            account,
            clock=clock,
            reason="the app-server answered without a rateLimits object",
        )
    plan = limits.get("planType")
    if plan is not None and str(plan) not in PLAN_TYPES:
        # A gateway login (Open Design) answered on a ChatGPT channel; its window is not
        # this account's allowance, so it is labelled unknown rather than mis-attributed.
        return unknown_observation(
            account,
            clock=clock,
            reason=f"the app-server reported plan type {plan!r}, which is not a Codex subscription",
        )
    primary = _window(limits.get("primary"))
    secondary = _window(limits.get("secondary"))
    if primary is None and secondary is None:
        return unknown_observation(
            account,
            clock=clock,
            reason="the app-server answered without a window carrying a used percentage",
        )
    return Observation(
        account=account.label,
        source="codex-app-server",
        observed_at=clock(),
        primary=primary,
        secondary=secondary,
        detail=None,
    )


def state_path(*, env: Mapping[str, str]) -> Path | None:
    """The Open Design local state file, or `None` when the host has not configured one.

    `opendesign-accounts.py` resolves `$CONTROLLER_OD_STATE` first and then
    `$CONTROLLER_RUNS_DIR/opendesign-accounts.json`; both unset means no local state exists
    yet, which is a normal first run and not an error.
    """

    configured = env.get("CONTROLLER_OD_STATE")
    if configured:
        return Path(configured).expanduser()
    runs_dir = env.get("CONTROLLER_RUNS_DIR")
    if runs_dir:
        return Path(runs_dir).expanduser() / "opendesign-accounts.json"
    return None


def hints_from_state(path: Path, *, clock: Callable[[], float]) -> list[Hint]:
    """Read the local Open Design block/window facts as HINTS, or none when unreadable.

    An unreadable or schema-violating file yields no hints: a hint is an ordering
    convenience, and refusing a read-only view because a convenience file is corrupt would
    make the view fail exactly when a caller is trying to diagnose that file.
    """

    try:
        text = path.read_text(encoding="utf-8")
        document = json.loads(text) if text.strip() else {}
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(document, dict):
        return []
    observed = clock()
    hints: list[Hint] = []
    for account_id, entry in document.items():
        if account_id == "threads" or not isinstance(entry, dict):
            continue
        blocked = _epoch(entry.get("blocked_until_epoch"))
        window = _epoch(entry.get("window_end_epoch"))
        # `0` is `opendesign-accounts.py`'s sentinel for "nothing recorded" (its
        # `fresh_state` writes `blocked_until_epoch: 0`), so a zero is NOT a hint: printing
        # `blocked_until_epoch=0` would show a fact where the file records none.
        blocked = blocked if blocked is not None and blocked > 0 else None
        window = window if window is not None and window > 0 else None
        if blocked is None and window is None:
            continue
        hints.append(Hint(account_id, blocked, window, observed))
    return hints


def unknown_observation(account: Account, *, clock: Callable[[], float], reason: str) -> Observation:
    """An account with no live reader: `unknown`, labelled, and never a figure."""

    return Observation(account.label, reason, clock(), None, None, reason)


def view(
    registry: AccountRegistry,
    *,
    env: Mapping[str, str],
    query: Callable[..., list[dict[str, Any]]] | None = None,
    clock: Callable[[], float] | None = None,
) -> LimitsView:
    """Assemble the whole view: live where a channel exists, unknown where it does not.

    The rule that decides a class is the PROVIDER, not the harness: an `openai-codex`
    account is read over the app-server (a Codex home), and every other provider is
    `unknown` because nothing in this milestone can ask it without either a login
    (Open Design) or a generation (nobody). That keeps the classes honest when a route
    arrives on the same provider through a different harness.
    """

    query = _app_server_query if query is None else query
    clock = time.time if clock is None else clock
    observations: list[Observation] = []
    for account in registry.accounts.values():
        if account.provider == "openai-codex":
            observations.append(codex_observation(account, query=query, clock=clock))
            continue
        observations.append(
            unknown_observation(
                account,
                clock=clock,
                reason=f"no live reader for provider {account.provider!r}",
            )
        )
    path = state_path(env=env)
    hints = [] if path is None else hints_from_state(path, clock=clock)
    return LimitsView(registry=registry.path, observations=observations, hints=hints)


def render(viewed: LimitsView) -> str:
    """Human rows. Every figure names its class and its observation time; unknown says so.

    The time is printed in UTC seconds so a reader can see staleness without this module
    growing a date formatter; the JSON form carries the same numbers.
    """

    lines: list[str] = []
    for observation in sorted(viewed.observations, key=lambda item: item.account):
        if observation.used_percent is None:
            lines.append(
                f"{observation.account} {UNKNOWN} source={observation.source} "
                f"observed_at={int(observation.observed_at)} ({observation.detail})"
            )
            continue
        parts = [f"{observation.account} {LIVE}"]
        for name, window in (("primary", observation.primary), ("secondary", observation.secondary)):
            if window is None:
                continue
            minutes = (
                "unknown"
                if window.window_minutes is None
                else str(int(window.window_minutes))
            )
            reset = "none" if window.resets_at is None else str(int(window.resets_at))
            parts.append(
                f"{name}_used_percent={window.used_percent:g} {name}_window_minutes={minutes} "
                f"{name}_resets_at={reset}"
            )
        parts.append(f"source={observation.source} observed_at={int(observation.observed_at)}")
        lines.append(" ".join(parts))
    for hint in sorted(viewed.hints, key=lambda item: item.account):
        lines.append(
            f"{hint.account} hint blocked_until_epoch="
            f"{'none' if hint.blocked_until_epoch is None else int(hint.blocked_until_epoch)} "
            f"window_end_epoch="
            f"{'none' if hint.window_end_epoch is None else int(hint.window_end_epoch)} "
            "(ordering only; the provider's 402 is authority)"
        )
    if not lines:
        return "no account is declared"
    return "\n".join(lines)


def _window_payload(window: Window) -> dict[str, Any]:
    """One window in JSON: the same three facts the human row prints."""

    return {
        "used_percent": window.used_percent,
        "window_minutes": window.window_minutes,
        "resets_at": window.resets_at,
    }


def payload(viewed: LimitsView) -> dict[str, Any]:
    """The JSON form: the same classes, the same `None`s, and the hint kept separate."""

    return {
        "schema": "agctl-limits/1",
        "registry": str(viewed.registry),
        "observations": [
            {
                "account": item.account,
                "class": UNKNOWN if item.used_percent is None else LIVE,
                "source": item.source,
                "observed_at": item.observed_at,
                # The worst stated window, so a naive caller still cannot read an exhausted
                # account as untouched; the windows below are the authoritative detail.
                "used_percent": item.used_percent,
                "primary": None if item.primary is None else _window_payload(item.primary),
                "secondary": None if item.secondary is None else _window_payload(item.secondary),
                "detail": item.detail,
            }
            for item in sorted(viewed.observations, key=lambda entry: entry.account)
        ],
        "hints": [
            {
                "account": item.account,
                "blocked_until_epoch": item.blocked_until_epoch,
                "window_end_epoch": item.window_end_epoch,
                "observed_at": item.observed_at,
            }
            for item in sorted(viewed.hints, key=lambda entry: entry.account)
        ],
    }
