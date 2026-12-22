"""Pi route readiness: ONE closed status per account, probed the RIGHT way.

AGC-8 records two decisions a caller had to get exactly right in shell, and both were
measured wrong on 2026-12-09. This module owns the first one so no caller has to.

**The probe is `PI_CODING_AGENT_DIR`, never `HOME`.** pi selects its credential file from
`PI_CODING_AGENT_DIR`; a probe written `HOME=~/.pi-codex-github2 pi auth check` answers
`not_ready` / `credentials_not_configured` for a healthy account — the same answer a dead
route gives. An agent read that as "all automated reviewer routes are dead" while github2
was ready. So this module passes `PI_CODING_AGENT_DIR` and NEVER sets `HOME`, and
`probe_argv` has no `HOME` in it for a test to assert.

**Measured 2026-12-15 on pi 1.10.0** (`pi auth check --provider openai-codex --json`):

    PI_CODING_AGENT_DIR=~/.pi-codex-github2  exit 0  {"status":"ready","authType":"oauth"}
    PI_CODING_AGENT_DIR=~/.pi-codex-volker   exit 2  {"status":"invalid","reason":"invalid_state"}
    PI_CODING_AGENT_DIR=~/.pi                exit 1  {"status":"not_ready",
                                                      "reason":"credentials_not_configured"}

**The JSON is the authority, not the exit code.** `pi auth check --help` documents 0/1/2,
but a status read from the exit code cannot distinguish `invalid` from a process that
died, and it discards `authType` and `reason` — the two fields that make
"not configured" distinguishable from "dead" (AGC-8's whole requirement). An unparseable
answer is `unreachable`, which is its own state rather than a guess.

**A closed vocabulary, and no aliasing between its members:**

    ready              credential resolves; `auth_type` says oauth or api-key
    invalid            pi says the stored state is invalid (re-login), never "dead"
    not-configured     no credential is configured for that agent directory
    not-ready-other    pi said not_ready for a reason other than not-configured
    unreachable        pi could not be run, or its answer could not be read

`not-configured` and `invalid` are deliberately separate: the backlog's measured harm was
folding them together. Nothing here launches a run or spends inference; `pi auth check`
resolves and refreshes a credential and nothing else.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from .accounts import Account, AccountRegistry
from .config import ConfigError

READY = "ready"
INVALID = "invalid"
NOT_CONFIGURED = "not-configured"
NOT_READY_OTHER = "not-ready-other"
UNREACHABLE = "unreachable"

STATUSES = frozenset({READY, INVALID, NOT_CONFIGURED, NOT_READY_OTHER, UNREACHABLE})

# The provider pi resolves for a Codex subscription account. A Pi account on a compatible
# API (Open Design) resolves a different provider, so the caller's account decides it.
CODEX_PROVIDER = "openai-codex"
CHECK_TIMEOUT_S = 60


@dataclass(frozen=True)
class Readiness:
    """One account's readiness, with the evidence that produced it.

    `status` is from the closed set above. `auth_type` is pi's own `oauth`/`api-key` and
    is `None` for every non-ready status. `detail` carries pi's `reason` verbatim when it
    gave one, so an operator sees `invalid_state` or `credentials_not_configured` rather
    than a paraphrase this module invented.
    """

    account: str
    status: str
    auth_type: str | None
    detail: str | None
    agent_dir: str | None


def probe_argv(agent_dir: str, provider: str) -> list[str]:
    """The argv of the correct probe. It is a FUNCTION so a test can assert `HOME` is absent.

    `PI_CODING_AGENT_DIR` is passed in the ENVIRONMENT (see `environment`), not as an
    argument, because that is how pi reads it; the assertion that matters is on
    `environment`, and this argv must never carry a `-e HOME=...` of its own.
    """

    return ["pi", "auth", "check", "--provider", provider, "--json"]


def environment(agent_dir: str, base: Mapping[str, str]) -> dict[str, str]:
    """The probe's environment: pi's own variable SET, and `HOME` never rewritten.

    `HOME` is copied through unchanged from `base` when present. Overriding it is the
    wrong method AGC-8 names: it points pi at a home it does not read and turns a healthy
    account into `not_ready`.
    """

    env = {key: value for key, value in base.items() if key != "PI_CODING_AGENT_DIR"}
    env["PI_CODING_AGENT_DIR"] = agent_dir
    return env


def _run(argv: list[str], env: Mapping[str, str]) -> tuple[int, str]:
    """Run the probe once. No retry: a retry loop against a resolved credential is a loop."""

    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=CHECK_TIMEOUT_S,
            env=dict(env),
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return -1, f"pi could not be run ({error})"
    return completed.returncode, completed.stdout


def interpret(answer: str, *, exit_code: int) -> tuple[str, str | None, str | None]:
    """pi's `--json` answer as `(status, auth_type, detail)`; never a guess from the exit code.

    A non-JSON answer is `unreachable` and carries the exit code and the first line of what
    pi said, because "the process answered with something unreadable" is the only honest
    description of it.
    """

    text = answer.strip()
    if not text:
        return UNREACHABLE, None, f"pi answered nothing (exit {exit_code})"
    try:
        document = json.loads(text.splitlines()[-1])
    except json.JSONDecodeError:
        first = text.splitlines()[0][:120]
        return UNREACHABLE, None, f"pi's answer is not JSON (exit {exit_code}): {first}"
    if not isinstance(document, dict):
        return UNREACHABLE, None, f"pi's answer is not a JSON object (exit {exit_code})"
    status = document.get("status")
    auth_type = document.get("authType")
    reason = document.get("reason")
    if status == READY:
        return READY, str(auth_type) if auth_type is not None else None, None
    if status == INVALID:
        return INVALID, None, None if reason is None else str(reason)
    if status == "not_ready":
        # The ONE split this module exists to make: a credential that is not configured is
        # a different fact from a credential that is dead, and neither is `invalid`.
        if reason == "credentials_not_configured":
            return NOT_CONFIGURED, None, str(reason)
        return NOT_READY_OTHER, None, None if reason is None else str(reason)
    return UNREACHABLE, None, f"pi reported an unknown status {status!r}"


def check(
    account: Account,
    *,
    provider: str | None = None,
    env: Mapping[str, str],
    run: Callable[[list[str], Mapping[str, str]], tuple[int, str]] | None = None,
) -> Readiness:
    """One account's readiness. The harness and the agent directory are both CHECKED.

    A non-pi account is refused rather than probed: asking pi about a Claude account would
    produce `not-configured`, which reads exactly like a dead Pi route. That is the wrong
    method again, one layer up.
    """

    if account.harness != "pi":
        raise ConfigError(
            f"account {account.label}: harness is {account.harness!r}; `pi check` reads only "
            "a pi account, and asking pi about another harness reports not-configured for an "
            "account that harness may hold ready"
        )
    agent_dir = account.auth_home
    if agent_dir is None:
        raise ConfigError(
            f"account {account.label}: declares no auth_home, so there is no agent directory "
            "to point PI_CODING_AGENT_DIR at"
        )
    if not Path(agent_dir).is_dir():
        # A missing directory is NOT a probe: pi would answer not_configured for a path it
        # never reached, and "the directory does not exist" is a different, sharper fact.
        return Readiness(
            account=account.label,
            status=NOT_CONFIGURED,
            auth_type=None,
            detail=f"the agent directory {agent_dir} does not exist",
            agent_dir=agent_dir,
        )
    resolved_provider = CODEX_PROVIDER if provider is None else provider
    runner = _run if run is None else run
    exit_code, output = runner(probe_argv(agent_dir, resolved_provider), environment(agent_dir, env))
    status, auth_type, detail = interpret(output, exit_code=exit_code)
    return Readiness(
        account=account.label,
        status=status,
        auth_type=auth_type,
        detail=detail,
        agent_dir=agent_dir,
    )


def all_accounts(
    registry: AccountRegistry,
    *,
    env: Mapping[str, str],
    run: Callable[[list[str], Mapping[str, str]], tuple[int, str]] | None = None,
) -> list[Readiness]:
    """Every declared account that this check can answer about.

    A non-pi account is skipped rather than refused, so `agctl pi` reports the Pi
    fleet instead of failing on the first Claude account a registry happens to declare.
    Naming it explicitly with `--account` DOES refuse (see `check`).

    (Both this line and the former wording above appended a `check` subcommand until
    2026-12-18. `pi` is a TOP-LEVEL verb with no subcommands, so those spellings exit 2.)
    """

    rows: list[Readiness] = []
    for account in registry.accounts.values():
        if account.harness != "pi" or account.auth_home is None:
            continue
        rows.append(check(account, env=env, run=run))
    return rows


def payload(rows: list[Readiness]) -> dict[str, Any]:
    """The JSON form: the closed status, pi's own auth type and reason, and the directory."""

    return {
        "schema": "agctl-pi-check/1",
        "accounts": [
            {
                "account": row.account,
                "status": row.status,
                "auth_type": row.auth_type,
                "detail": row.detail,
                "agent_dir": row.agent_dir,
            }
            for row in rows
        ],
    }


def render(rows: list[Readiness]) -> str:
    """Human rows: one per account, the status first, then only the evidence that exists."""

    if not rows:
        return "no pi account is declared"
    lines: list[str] = []
    for row in rows:
        parts = [f"{row.account} {row.status}"]
        if row.auth_type is not None:
            parts.append(f"auth_type={row.auth_type}")
        if row.agent_dir is not None:
            parts.append(f"agent_dir={row.agent_dir}")
        if row.detail is not None:
            parts.append(f"({row.detail})")
        lines.append(" ".join(parts))
    return "\n".join(lines)
