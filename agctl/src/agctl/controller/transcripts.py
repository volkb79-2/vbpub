"""Transcript store resolution for the controller's read side (AGC-84, review row 4).

ONE resolver from a session id to its transcript file and harness format, across the default
stores and the alternate credential homes the account registry declares. Stdlib only (plus
``agctl.config``/``agctl.accounts``), so the controller scripts load it by path exactly as they
load ``persistence.py``.

Defaults: ``~/.claude/projects`` (claude-code), ``~/.pi/agent/sessions`` (pi; ``PI_CTL_SESSION_DIR``
overrides), ``~/.codex/sessions`` (codex).

Alternate homes come from ``accounts.toml``'s ``auth_home`` values. The registry's ``harness``
field is the pi model-provider registry, NOT the transcript writer: ``codex:github2`` declares
``harness = "pi"`` yet its home holds codex ``rollout-*`` files written by the codex CLI with
``CODEX_HOME``. Each home's layout is therefore probed first (``projects/`` = claude-code;
``sessions/`` with ``rollout-*`` files or a year directory = codex; flat ``*.jsonl`` or
``--<cwd>--`` project dirs = pi), and the declared harness is only the fallback when the layout
is empty.

Resolution refuses ambiguity: a session id that matches transcripts in more than one store is
an error unless the caller names the harness (e.g. the session's ``binding.json`` does).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from .. import accounts, config

CLAUDE_KIND = "claude-code"
PI_KIND = "pi"
CODEX_KIND = "codex"
FORMATS = (CLAUDE_KIND, PI_KIND, CODEX_KIND)
HARNESS_TO_KIND = {"claude": CLAUDE_KIND, "pi": PI_KIND, "codex": CODEX_KIND}
# The declared harness is a fallback only for the homes whose sessions/ layout is a transcript
# store of their own; claude-code's store is `projects/`, never `sessions/`.
_SESSIONS_HARNESS_KIND = {"pi": PI_KIND, "codex": CODEX_KIND}
UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I
)
TAIL_RE = re.compile(r"([0-9a-f]{17,})$")
ACCOUNTS_NAME = "accounts.toml"


class Refusal(Exception):
    """A session id this resolver cannot map to exactly one transcript."""


@dataclass(frozen=True)
class Store:
    """One transcript store directory: which harness wrote it, where it lives, and who declared it."""

    kind: str
    root: Path
    source: str = "default"


def session_id_from_name(path: Path | str) -> str | None:
    """The session id a pi-style file name encodes: ``<UTC>_<uuid>.jsonl`` -> ``<uuid>``.

    A name without an underscore or whose tail is not a 36-character, four-dash uuid has no
    derivable id and answers ``None`` (never a guess handed to ``--resume``).
    """
    stem = Path(path).name
    if stem.endswith(".jsonl"):
        stem = stem[: -len(".jsonl")]
    if "_" not in stem:
        return None
    _, _, tail = stem.rpartition("_")
    return tail if len(tail) == 36 and tail.count("-") == 4 else None


def _newest(hits: list[Path]) -> Path | None:
    """The NEWEST match, by mtime. Never `sorted(...)[0]`: a store filename starts with an
    ISO-UTC stamp, so lexicographic order is CHRONOLOGICAL OLDEST-FIRST, and a role whose
    work spans two sessions was served the stale one (measured on assay: the 2026-12-09
    transcript, 801 B of monitor chatter, instead of the 2026-12-12 one with the substance)."""
    return max(hits, key=lambda path: path.stat().st_mtime) if hits else None


def pi_uuid(session_id: str) -> str:
    """The uuid a pi store filename carries for ``session_id``, or '' when nothing is derivable.

    THREE shapes are recorded in ``sessions/index.tsv`` and all three must resolve: a real uuid
    (the CTL-193 production shape), a trailing ``-<digits>`` pi suffix, and a plain namespaced
    name such as ``vbpub-assay-20261209T204625Z-573920`` (its tail matches neither uuid nor
    ``([0-9a-f]{17,})$``). The name itself is the filename's suffix on every recorded shape, so
    it is the LAST fallback, not an error.
    """
    uuid_match = UUID_RE.search(session_id) or TAIL_RE.search(session_id)
    uuid = uuid_match.group(0).lower() if uuid_match else session_id.strip()
    if not uuid:
        return ""
    return uuid


def _claude_hits(session_id: str, root: Path) -> list[Path]:
    if not session_id:
        return []
    return sorted(root.glob(f"*/*{session_id}*.jsonl"))


def _pi_hits(session_id: str, root: Path) -> list[Path]:
    token = pi_uuid(session_id)
    if not token:
        return []
    return sorted(root.glob(f"*/*{token}*.jsonl")) + sorted(root.glob(f"*{token}*.jsonl"))


def _codex_hits(session_id: str, root: Path) -> list[Path]:
    if not session_id:
        return []
    return sorted(root.glob(f"**/rollout-*-{session_id}.jsonl"))


_FINDERS = {
    CLAUDE_KIND: _claude_hits,
    PI_KIND: _pi_hits,
    CODEX_KIND: _codex_hits,
}


def store_hits(session_id: str, store: Store) -> list[Path]:
    """Every transcript in ``store`` whose path matches ``session_id``."""
    return _FINDERS[store.kind](session_id, Path(store.root))


def _home(home: Path | str | None, environment: Mapping[str, str]) -> Path:
    if home is not None:
        return Path(home).expanduser()
    declared = (environment.get("HOME") or "").strip()
    return Path(declared).expanduser() if declared else Path.home()


def default_stores(
    home: Path | str | None = None, env: Mapping[str, str] | None = None
) -> tuple[Store, ...]:
    """The three default transcript stores under ``$HOME`` (``PI_CTL_SESSION_DIR`` overrides pi)."""
    environment = os.environ if env is None else env
    base = _home(home, environment)
    pi_declared = (environment.get("PI_CTL_SESSION_DIR") or "").strip()
    pi_root = Path(pi_declared).expanduser() if pi_declared else base / ".pi/agent/sessions"
    return (
        Store(CLAUDE_KIND, base / ".claude/projects"),
        Store(PI_KIND, pi_root),
        Store(CODEX_KIND, base / ".codex/sessions"),
    )


def _layout_kind(sessions: Path) -> str | None:
    """Which harness wrote a home's ``sessions/`` directory, from its layout, or None.

    ``rollout-*`` files (flat here, normally under year directories) are codex's; flat
    ``*.jsonl`` files or ``--<mangled-cwd>--`` subdirectories are pi's.
    """
    try:
        names = os.listdir(sessions)
    except OSError:
        return None
    for name in names:
        if os.path.isdir(sessions / name):
            if name.startswith("--") and name.endswith("--"):
                return PI_KIND
            if len(name) == 4 and name.isdigit():
                return CODEX_KIND
        elif name.endswith(".jsonl"):
            return CODEX_KIND if name.startswith("rollout-") else PI_KIND
    return None


def _probe_home(auth_home: Path, harness: str, label: str) -> Store | None:
    """The transcript store inside one alternate credential home, or None when it holds none."""
    projects = auth_home / "projects"
    if projects.is_dir():
        return Store(CLAUDE_KIND, projects, label)
    sessions = auth_home / "sessions"
    if sessions.is_dir():
        kind = _layout_kind(sessions) or _SESSIONS_HARNESS_KIND.get(harness)
        if kind is not None:
            return Store(kind, sessions, label)
    return None


def alternate_stores(
    home: Path | str | None = None, env: Mapping[str, str] | None = None
) -> tuple[Store, ...]:
    """Transcript stores inside the account registry's ``auth_home`` directories.

    Read-only and credential-free: only the resolved registry path and each account's
    ``auth_home`` are used. A missing, unreadable or malformed registry contributes nothing
    (the default stores still answer).
    """
    environment = os.environ if env is None else env
    base = _home(home, environment)
    try:
        source = config.resolve(
            ACCOUNTS_NAME,
            env=environment,
            base=base,
            home=base / "controller",
            live=base / ".config" / "agctl",
            warn=lambda _message: None,
            required=False,
        )
    except config.ConfigError:
        return ()
    if source.layer == config.LAYER_NONE or not source.path.is_file():
        return ()
    try:
        registry = accounts.load(source.path)
    except config.ConfigError:
        return ()
    found: list[Store] = []
    for label, account in registry.accounts.items():
        if account.auth_home is None:
            continue
        store = _probe_home(Path(account.auth_home), account.harness, label)
        if store is not None:
            found.append(store)
    return tuple(found)


def all_stores(
    home: Path | str | None = None, env: Mapping[str, str] | None = None
) -> tuple[Store, ...]:
    """Default stores followed by alternate registry stores, deduplicated by resolved root."""
    defaults = default_stores(home, env)
    seen: set[tuple[str, str]] = set()
    ordered: list[Store] = []
    for store in defaults + alternate_stores(home, env):
        key = (store.kind, str(Path(store.root).resolve()))
        if key in seen:
            continue
        seen.add(key)
        ordered.append(store)
    return tuple(ordered)


def find(
    session_id: str,
    stores: Sequence[Store],
    *,
    harness: str = "",
) -> tuple[str, Path]:
    """(format, transcript) for ``session_id`` across ``stores``; refuses zero or many matches.

    Within one store the NEWEST hit wins. ACROSS stores, more than one store holding a
    transcript for the same id is AMBIGUITY: a named ``harness`` (e.g. from the session's
    binding) selects that harness's store; without one, or when it does not disambiguate, the
    resolver REFUSES with every matching store named. The same store is never counted twice
    (its root may appear under two default spellings or two registry labels).
    """
    matched: dict[str, tuple[Store, list[Path]]] = {}
    for store in stores:
        hits = store_hits(session_id, store)
        if not hits:
            continue
        key = str(Path(store.root).resolve())
        if key in matched:
            existing = matched[key][1]
            seen = {str(path) for path in existing}
            combined = existing + [path for path in hits if str(path) not in seen]
            matched[key] = (matched[key][0], combined)
        else:
            matched[key] = (store, hits)
    entries = list(matched.values())
    if harness and len(entries) > 1:
        wanted = HARNESS_TO_KIND.get(harness, harness)
        preferred = [pair for pair in entries if pair[0].kind == wanted]
        if preferred:
            entries = preferred
    if len(entries) > 1:
        where = ", ".join(f"{store.kind}@{store.root}" for store, _ in entries)
        raise Refusal(
            f"session {session_id!r} matches transcripts in more than one store ({where}); "
            "binding.json names no harness to choose between them"
        )
    if not entries:
        roots = ", ".join(str(store.root) for store in stores)
        raise Refusal(f"session {session_id!r} has no transcript under {roots}")
    store, hits = entries[0]
    chosen = _newest(hits)
    assert chosen is not None  # hits is non-empty; _newest returns one of them
    return store.kind, chosen
