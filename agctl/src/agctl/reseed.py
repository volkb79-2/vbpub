"""Re-seed a Pi account's `auth.json` from its Codex home, refusing an unusable source.

AGC-8's third bullet: `agctl auth --from-account <codex-label> --to-account
<pi-label>` ports `scripts/controller/pi-auth-reseed.py` — dry-run first, and no token
on stdout. (`reseed` is NOT a subcommand: `auth` is a top-level verb whose options are
`--from-account`/`--to-account`. The former wording here appended `reseed` to that verb
until 2026-12-18 and would have exited 2 if typed.)

Why the copy exists at all (`scripts/controller/pi-auth-reseed.py`'s own header states it):
the pi agent directory deliberately holds its OWN `auth.json`, a separate file from the
codex CLI's. Sharing one file invites silent refresh-token clobbering, so a `codex login`
refreshes only the codex copy and pi keeps its stale token until it is re-seeded from it.

This module ports that behaviour rather than shelling out to it, for two reasons AGC-6 and
AGC-8 both give: agctl is the DECISION layer and the bash kit is the execution layer, and a
subprocess would make agctl depend on a shared-main script that is still rollback-owned.
The refusals are the script's own, kept verbatim in meaning:

* a source that does not exist;
* a source whose `auth_mode` is not `chatgpt` — an API key cannot refresh;
* a source with no access/refresh token;
* a source token that is not a JWT, or carries no `exp`, so no expiry can be derived;
* a source token that is ALREADY EXPIRED — the fix is a `codex login`, not a reseed.

**Two additions this port makes, both structural rather than behavioural:**

1. **Both ends come from the account registry**, not from string concatenation:
   the source is the account's `auth_home` and the target is the pi account's. The script
   derives `~/.pi-codex-<account>` by building a string, which is the same class of drift
   AGC-11 removed from account identity. `--from-account`/`--to-account` take LABELS.
2. **Planning and writing are separate functions.** `plan()` reads both files and decides;
   `apply()` writes. A verb can print the plan, and a test can assert the plan without ever
   pointing at a real credential directory.

**No token value is ever printed or returned.** `Plan` carries presence booleans and the
derived expiry only; `describe()` formats those. A test asserts a sentinel token never
reaches the output, because that is the one leak the script's docstring warns about.
"""

from __future__ import annotations

import base64
import datetime
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .accounts import Account, AccountRegistry
from .config import ConfigError

PROVIDER = "openai-codex"
CHATGPT_MODE = "chatgpt"

REFUSED = "refused"
READY = "ready"


@dataclass(frozen=True)
class Plan:
    """What a reseed would do, and why it will not.

    `status` is `ready` or `refused`. `reason` is the refusal's own sentence. `old_expires`
    and `new_expires` are epoch seconds, so a caller compares numbers rather than parsing
    dates. `has_access`/`has_refresh`/`has_account_id` are PRESENCE only: the values never
    enter this object, so they cannot enter a log line either.
    """

    status: str
    reason: str | None
    source: Path
    target: Path
    has_access: bool
    has_refresh: bool
    has_account_id: bool
    new_expires: float | None
    old_expires: float | None
    source_mode: str | None

    @property
    def writes(self) -> bool:
        return self.status == READY


def _refuse(reason: str, source: Path, target: Path, **extra: Any) -> Plan:
    return Plan(
        status=REFUSED,
        reason=reason,
        source=source,
        target=target,
        has_access=False,
        has_refresh=False,
        has_account_id=False,
        new_expires=None,
        old_expires=None,
        source_mode=None,
        **extra,
    )


def _auth_path(account: Account, what: str) -> Path:
    """The credential file of an account, as `(auth_home, credential_file)` resolves it."""

    if account.auth_home is None:
        raise ConfigError(
            f"{what} account {account.label}: declares no auth_home, so it has no credential "
            "file to read or write"
        )
    return Path(account.auth_home) / account.credential_file


def jwt_expiry(token: str) -> float:
    """The `exp` claim in epoch seconds, or a refusal if the token is not a readable JWT."""

    parts = token.split(".")
    if len(parts) != 3:
        raise ConfigError("the source access token is not a JWT (expected 3 dot-separated segments)")
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (ValueError, json.JSONDecodeError) as error:
        raise ConfigError(f"the source access token's payload cannot be decoded ({error})") from None
    expiry = claims.get("exp") if isinstance(claims, dict) else None
    if isinstance(expiry, bool) or not isinstance(expiry, (int, float)):
        raise ConfigError(
            "the source access token has no numeric exp claim, so expires cannot be derived"
        )
    return float(expiry)


def _old_expiry(target: Path) -> float | None:
    """The target's current expiry in EPOCH SECONDS, normalised from its millisecond form.

    The pi file stores `expires` in MILLISECONDS (the script multiplies by 1000 on the way
    out), and its predecessor may have stored seconds; the script sniffs with `> 1e12`.
    Same sniff, named once.
    """

    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    block = document.get(PROVIDER) if isinstance(document, dict) else None
    value = block.get("expires") if isinstance(block, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) / 1000 if value > 1e12 else float(value)


def plan(
    registry: AccountRegistry,
    *,
    from_label: str,
    to_label: str,
    now: float | None = None,
) -> Plan:
    """Decide whether this reseed is possible, without writing anything.

    Every refusal is the script's own, and each names WHAT is wrong rather than returning a
    bare code: an operator reading `auth_mode='apikey'` knows to log in, while `exit 2` does
    not say that.
    """

    if from_label == to_label:
        raise ConfigError(
            f"the source and target are the same account ({from_label}); a reseed copies a "
            "Codex home into a pi agent directory, so they must be different accounts"
        )
    source_account = registry.by_label(from_label)
    target_account = registry.by_label(to_label)
    source = _auth_path(source_account, "source")
    target = _auth_path(target_account, "target")
    clock = datetime.datetime.now(datetime.UTC).timestamp() if now is None else now

    if not source.is_file():
        return _refuse(f"the source {source} does not exist", source, target)
    try:
        document = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return _refuse(f"the source {source} cannot be read as JSON ({error})", source, target)
    mode = document.get("auth_mode") if isinstance(document, dict) else None
    if mode != CHATGPT_MODE:
        return _refuse(
            f"the source auth_mode is {mode!r}, not {CHATGPT_MODE!r}: an API key cannot refresh",
            source,
            target,
        )
    tokens = document.get("tokens") if isinstance(document, dict) else None
    tokens = tokens if isinstance(tokens, dict) else {}
    access = tokens.get("access_token")
    refresh = tokens.get("refresh_token")
    account_id = tokens.get("account_id")
    if not (isinstance(access, str) and access and isinstance(refresh, str) and refresh):
        return _refuse(
            "the source has no tokens.access_token/refresh_token", source, target
        )
    try:
        expiry = jwt_expiry(access)
    except ConfigError as error:
        return _refuse(str(error), source, target)
    if expiry <= clock:
        return _refuse(
            "the source access token is ITSELF expired; log in again with the codex CLI first, "
            "then reseed",
            source,
            target,
        )
    return Plan(
        status=READY,
        reason=None,
        source=source,
        target=target,
        has_access=True,
        has_refresh=True,
        has_account_id=isinstance(account_id, str) and bool(account_id),
        new_expires=expiry,
        old_expires=_old_expiry(target),
        source_mode=mode,
    )


def apply(planned_plan: Plan) -> str:
    """Write the reseed. Only a READY plan may be applied, and the caller must have said so.

    The write is the script's own shape: a 0700 directory, a 0600 file, a temp file and
    `os.replace` so a partial write cannot leave a half-written credential, and any other
    provider already in the file is KEPT — a reseed must not erase a login it was not asked
    about.
    """

    if planned_plan.status != READY:
        raise ConfigError(
            f"refusing to apply a {planned_plan.status} plan: {planned_plan.reason}"
        )
    source_document = json.loads(planned_plan.source.read_text(encoding="utf-8"))
    tokens = source_document.get("tokens") or {}
    block = {
        "type": "oauth",
        "access": tokens["access_token"],
        "refresh": tokens["refresh_token"],
        "expires": int(planned_plan.new_expires or 0) * 1000,
        "accountId": tokens.get("account_id"),
    }
    try:
        existing = json.loads(planned_plan.target.read_text(encoding="utf-8"))
        if not isinstance(existing, dict):
            existing = {}
    except (OSError, json.JSONDecodeError):
        existing = {}
    merged = dict(existing)
    merged[PROVIDER] = block
    directory = planned_plan.target.parent
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    temporary = planned_plan.target.with_suffix(".tmp")
    old_umask = os.umask(0o077)
    try:
        temporary.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
        os.chmod(temporary, 0o600)
        os.replace(temporary, planned_plan.target)
    finally:
        os.umask(old_umask)
    return str(planned_plan.target)


def payload(planned_plan: Plan, *, applied: bool = False, wrote: str | None = None) -> dict[str, Any]:
    """The JSON form: presence booleans and expiries, and never a token."""

    return {
        "schema": "agctl-auth-reseed/1",
        "status": planned_plan.status,
        "reason": planned_plan.reason,
        "source": str(planned_plan.source),
        "target": str(planned_plan.target),
        "source_mode": planned_plan.source_mode,
        "has_access": planned_plan.has_access,
        "has_refresh": planned_plan.has_refresh,
        "has_account_id": planned_plan.has_account_id,
        "old_expires": planned_plan.old_expires,
        "new_expires": planned_plan.new_expires,
        "applied": applied,
        "wrote": wrote,
    }


def describe(planned_plan: Plan) -> str:
    """The human report. It states presence and expiry; it never states a value."""

    parts = [f"{planned_plan.status}: source {planned_plan.source} -> {planned_plan.target}"]
    if planned_plan.reason is not None:
        parts.append(f"({planned_plan.reason})")
    else:
        detail = [
            f"source_mode={planned_plan.source_mode}",
            "access/refresh/accountId: "
            + ("all present" if planned_plan.has_access and planned_plan.has_refresh
               and planned_plan.has_account_id else "INCOMPLETE")
            + " (values not printed)",
        ]
        if planned_plan.old_expires is not None:
            detail.append(
                "old expires: "
                + datetime.datetime.fromtimestamp(
                    planned_plan.old_expires, datetime.UTC
                ).isoformat()
            )
        if planned_plan.new_expires is not None:
            detail.append(
                "new expires: "
                + datetime.datetime.fromtimestamp(
                    planned_plan.new_expires, datetime.UTC
                ).isoformat()
            )
        parts.append("; ".join(detail))
    return " ".join(parts)
