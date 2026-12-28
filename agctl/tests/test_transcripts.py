"""Behavioural coverage for the shared transcript-store resolver (AGC-84, review row 4).

The resolver answers one question across the three default stores and the account registry's
alternate credential homes: which transcript file, written by which harness, belongs to this
session id. Every branch is exercised here directly, including the ambiguity refusal and the
layout probe that decides an alternate home's writer by the shape of its `sessions/` directory
(the registry's `harness` field is the pi model-provider registry, not the transcript writer).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agctl.controller import transcripts as T

UUID = "01a278ad-d2e9-7405-96ab-6ed20f077608"
UUID2 = "11111111-2222-3333-4444-555555555555"


def touch(path: Path, stamp: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}\n", encoding="utf-8")
    if stamp is not None:
        os.utime(path, (stamp, stamp))
    return path


def registry(home: Path, body: str) -> Path:
    """Write a live `~/.config/agctl/accounts.toml` under `home` and return its path."""
    path = home / ".config" / "agctl" / "accounts.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("schema_version = 1\n" + body, encoding="utf-8")
    return path


def account(label: str, harness: str, provider: str, home: Path | None = None) -> str:
    lines = [
        "[[account]]",
        f'label = "{label}"',
        f'id = "{label.split(":")[1]}"',
        f'harness = "{harness}"',
        f'provider = "{provider}"',
    ]
    if home is not None:
        lines.append(f'auth_home = "{home}"')
    else:
        lines.append(f'key_var = "SOME_KEY_{label.upper().replace(":", "_").replace("-", "_")}"')
    return "\n".join(lines) + "\n"


# ── session_id_from_name ───────────────────────────────────────────────────
def test_session_id_from_name_takes_the_uuid_after_the_last_underscore() -> None:
    assert T.session_id_from_name(f"2026-12-09T20-52-51-818Z_{UUID}.jsonl") == UUID
    assert T.session_id_from_name(f"2026-12-09_{UUID}") == UUID
    assert T.session_id_from_name(Path(f"a_b_{UUID}.jsonl")) == UUID


def test_session_id_from_name_refuses_names_without_a_derivable_uuid() -> None:
    assert T.session_id_from_name("2026-12-09T20-52-51-818Z.jsonl") is None
    assert T.session_id_from_name("2026-12-09T20-52-51-818Z_unnamed.jsonl") is None
    assert T.session_id_from_name("x_not-a-uuid-but-36-chars-long.jsonl") is None


# ── pi_uuid ────────────────────────────────────────────────────────────────
def test_pi_uuid_accepts_uuid_tail_and_namespaced_shapes() -> None:
    assert T.pi_uuid(UUID) == UUID
    # a trailing `-<digits>` suffix resolves to the uuid before it
    assert T.pi_uuid(f"anything-{UUID}-573920") == UUID
    # a plain namespaced name (no uuid, tail contains T and -) is kept verbatim
    assert T.pi_uuid("vbpub-assay-20261209T204625Z-573920") == "vbpub-assay-20261209T204625Z-573920"
    # an empty id derives nothing
    assert T.pi_uuid("") == ""


# ── default stores ─────────────────────────────────────────────────────────
def test_default_stores_use_home_and_the_pi_env_override(tmp_path: Path) -> None:
    stores = T.default_stores(home=tmp_path, env={})
    assert [(s.kind, s.root) for s in stores] == [
        (T.CLAUDE_KIND, tmp_path / ".claude/projects"),
        (T.PI_KIND, tmp_path / ".pi/agent/sessions"),
        (T.CODEX_KIND, tmp_path / ".codex/sessions"),
    ]
    assert all(s.source == "default" for s in stores)
    override = tmp_path / "elsewhere"
    stores = T.default_stores(home=tmp_path, env={"PI_CTL_SESSION_DIR": str(override)})
    assert stores[1].root == override


def test_default_stores_read_home_from_the_environment_when_not_passed(tmp_path: Path) -> None:
    stores = T.default_stores(env={"HOME": str(tmp_path)})
    assert stores[0].root == tmp_path / ".claude/projects"
    stores = T.default_stores(env={"HOME": str(tmp_path), "PI_CTL_SESSION_DIR": ""})
    assert stores[1].root == tmp_path / ".pi/agent/sessions"


def test_default_stores_fall_back_to_the_real_home_when_no_env_home(monkeypatch) -> None:
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path("/nonexistent-home-probe")))
    stores = T.default_stores(env={"PI_CTL_SESSION_DIR": "   "})
    assert stores[0].root == Path("/nonexistent-home-probe/.claude/projects")


# ── store_hits ─────────────────────────────────────────────────────────────
def test_store_hits_find_each_kind(tmp_path: Path) -> None:
    claude = touch(tmp_path / "c" / "proj" / f"{UUID}.jsonl")
    pi_flat = touch(tmp_path / "p" / f"2026-12-09_{UUID}.jsonl")
    pi_nested = touch(tmp_path / "p" / "--cwd--" / f"2026-12-09_{UUID}.jsonl")
    codex = touch(tmp_path / "x" / "2026" / "12" / "28" / f"rollout-2026-12-28T00-00-00-{UUID}.jsonl")

    assert T.store_hits(UUID, T.Store(T.CLAUDE_KIND, tmp_path / "c")) == [claude]
    assert set(T.store_hits(UUID, T.Store(T.PI_KIND, tmp_path / "p"))) == {pi_flat, pi_nested}
    assert T.store_hits(UUID, T.Store(T.CODEX_KIND, tmp_path / "x")) == [codex]


def test_store_hits_empty_session_id_matches_nothing(tmp_path: Path) -> None:
    touch(tmp_path / "c" / "proj" / f"{UUID}.jsonl")
    touch(tmp_path / "x" / "2026" / f"rollout-2026-12-28T00-00-00-{UUID}.jsonl")
    assert T.store_hits("", T.Store(T.CLAUDE_KIND, tmp_path / "c")) == []
    assert T.store_hits("", T.Store(T.CODEX_KIND, tmp_path / "x")) == []


# ── alternate_stores: layout probe and registry handling ───────────────────
def test_alternate_stores_probe_codex_homes_by_layout_not_declared_harness(tmp_path: Path) -> None:
    codex_home = tmp_path / "codex-home"
    touch(codex_home / "sessions" / "2026" / "12" / f"rollout-2026-12-28T00-00-00-{UUID}.jsonl")
    pi_home = tmp_path / "pi-home"
    touch(pi_home / "sessions" / f"2026-12-09_{UUID}.jsonl")
    # both declared harness="pi": the codex-shaped home must still be probed as codex
    registry(
        tmp_path,
        account("codex:github2", "pi", "openai-codex", codex_home)
        + account("pi:openai-codex-github2", "pi", "openai-codex", pi_home),
    )
    stores = T.alternate_stores(home=tmp_path, env={"HOME": str(tmp_path)})
    assert [(s.kind, s.root, s.source) for s in stores] == [
        (T.CODEX_KIND, codex_home / "sessions", "codex:github2"),
        (T.PI_KIND, pi_home / "sessions", "pi:openai-codex-github2"),
    ]


def test_probe_home_reads_projects_as_claude_and_flat_rollout_as_shape(tmp_path: Path) -> None:
    claude_home = tmp_path / "claude"
    touch(claude_home / "projects" / "p" / f"{UUID}.jsonl")
    assert T._probe_home(claude_home, "claude", "anthropic:subscription") == T.Store(
        T.CLAUDE_KIND, claude_home / "projects", "anthropic:subscription"
    )
    rollout_home = tmp_path / "rollout"
    touch(rollout_home / "sessions" / f"rollout-2026-12-28-{UUID}.jsonl")
    assert T._probe_home(rollout_home, "claude", "x") == T.Store(
        T.CODEX_KIND, rollout_home / "sessions", "x"
    )
    project_home = tmp_path / "proj"
    (project_home / "sessions" / "--mangled--").mkdir(parents=True)
    assert T._probe_home(project_home, "claude", "x") == T.Store(
        T.PI_KIND, project_home / "sessions", "x"
    )
    year_home = tmp_path / "year"
    (year_home / "sessions" / "2026").mkdir(parents=True)
    assert T._probe_home(year_home, "claude", "x") == T.Store(
        T.CODEX_KIND, year_home / "sessions", "x"
    )


def test_probe_home_falls_back_to_declared_harness_or_none(tmp_path: Path) -> None:
    empty_sessions = tmp_path / "empty"
    (empty_sessions / "sessions").mkdir(parents=True)
    assert T._probe_home(empty_sessions, "codex", "codex:x") == T.Store(
        T.CODEX_KIND, empty_sessions / "sessions", "codex:x"
    )
    assert T._probe_home(empty_sessions, "claude", "claude:x") is None
    nowhere = tmp_path / "nowhere"
    nowhere.mkdir()
    assert T._probe_home(nowhere, "pi", "pi:x") is None


def test_layout_kind_refuses_an_unreadable_sessions_dir(tmp_path: Path) -> None:
    assert T._layout_kind(tmp_path / "absent") is None
    junk = tmp_path / "junk"
    (junk / "notes.txt").parent.mkdir(parents=True)
    (junk / "notes.txt").write_text("x", encoding="utf-8")
    assert T._layout_kind(junk) is None
    (junk / "otherdir").mkdir()
    assert T._layout_kind(junk) is None


def test_alternate_stores_skip_key_accounts_and_non_store_homes(tmp_path: Path) -> None:
    key_home = tmp_path / "key-only"
    key_home.mkdir()
    registry(
        tmp_path,
        account("opendesign:github2", "pi", "opendesign", None)
        + account("pi:empty", "pi", "openai-codex", key_home),
    )
    assert T.alternate_stores(home=tmp_path, env={"HOME": str(tmp_path)}) == ()


def test_alternate_stores_absent_or_malformed_registry_contributes_nothing(tmp_path: Path) -> None:
    assert T.alternate_stores(home=tmp_path, env={"HOME": str(tmp_path)}) == ()
    bad = tmp_path / ".config" / "agctl" / "accounts.toml"
    bad.parent.mkdir(parents=True)
    bad.write_text("schema_version = 99\n", encoding="utf-8")
    assert T.alternate_stores(home=tmp_path, env={"HOME": str(tmp_path)}) == ()
    # a resolve that refuses (ConfigError) is also an empty contribution
    bad.unlink()
    bad.mkdir()
    assert T.alternate_stores(home=tmp_path, env={"HOME": str(tmp_path)}) == ()


def test_alternate_stores_use_legacy_controller_home_when_live_absent(tmp_path: Path) -> None:
    legacy = tmp_path / "controller" / "accounts.toml"
    legacy.parent.mkdir(parents=True)
    pi_home = tmp_path / "pi-home"
    touch(pi_home / "sessions" / f"2026-12-09_{UUID}.jsonl")
    legacy.write_text(
        "schema_version = 1\n" + account("pi:legacy", "pi", "openai-codex", pi_home),
        encoding="utf-8",
    )
    stores = T.alternate_stores(home=tmp_path, env={"HOME": str(tmp_path)})
    assert len(stores) == 1 and stores[0].source == "pi:legacy"


# ── all_stores ─────────────────────────────────────────────────────────────
def test_all_stores_puts_defaults_first_and_deduplicates_by_kind_and_root(tmp_path: Path) -> None:
    pi_home = tmp_path / ".pi/agent"  # same root as the default pi store
    touch(pi_home / "sessions" / f"2026-12-09_{UUID}.jsonl")
    alt = tmp_path / "alt-pi"
    touch(alt / "sessions" / f"2026-12-09_{UUID}.jsonl")
    registry(
        tmp_path,
        account("pi:same", "pi", "openai-codex", pi_home)
        + account("pi:alt", "pi", "openai-codex", alt),
    )
    stores = T.all_stores(home=tmp_path, env={"HOME": str(tmp_path)})
    kinds = [(s.kind, s.root) for s in stores]
    assert kinds.count((T.PI_KIND, pi_home / "sessions")) == 1
    assert (T.PI_KIND, alt / "sessions") in kinds
    assert kinds[0] == (T.CLAUDE_KIND, tmp_path / ".claude/projects")


# ── find ───────────────────────────────────────────────────────────────────
def test_find_returns_newest_within_one_store(tmp_path: Path) -> None:
    older = touch(tmp_path / "p" / f"2026-12-09_{UUID}.jsonl", 1_000_000)
    newer = touch(tmp_path / "p" / f"2026-12-12_{UUID}.jsonl", 2_000_000)
    assert T.find(UUID, [T.Store(T.PI_KIND, tmp_path / "p")]) == (T.PI_KIND, newer)
    os.utime(older, (3_000_000, 3_000_000))
    assert T.find(UUID, [T.Store(T.PI_KIND, tmp_path / "p")]) == (T.PI_KIND, older)


def test_find_refuses_when_no_store_holds_the_session(tmp_path: Path) -> None:
    stores = [T.Store(T.CLAUDE_KIND, tmp_path / "c"), T.Store(T.PI_KIND, tmp_path / "p")]
    with pytest.raises(T.Refusal) as caught:
        T.find(UUID, stores)
    assert "has no transcript under" in str(caught.value)
    assert str(tmp_path / "c") in str(caught.value)


def test_find_refuses_two_stores_holding_one_id_unless_harness_settles_it(tmp_path: Path) -> None:
    # the same-looking id in a default claude store and an alternate pi store
    c = touch(tmp_path / "c" / "proj" / f"{UUID}.jsonl")
    p = touch(tmp_path / "p" / f"2026-12-09_{UUID}.jsonl")
    stores = [T.Store(T.CLAUDE_KIND, tmp_path / "c"), T.Store(T.PI_KIND, tmp_path / "p")]
    with pytest.raises(T.Refusal) as caught:
        T.find(UUID, stores)
    assert "more than one store" in str(caught.value)
    assert f"{T.CLAUDE_KIND}@{tmp_path / 'c'}" in str(caught.value)
    assert f"{T.PI_KIND}@{tmp_path / 'p'}" in str(caught.value)
    # the binding's harness selects its own store (declared name or format name)
    assert T.find(UUID, stores, harness="pi") == (T.PI_KIND, p)
    assert T.find(UUID, stores, harness="claude") == (T.CLAUDE_KIND, c)
    assert T.find(UUID, stores, harness="claude-code") == (T.CLAUDE_KIND, c)
    # a harness that names neither store does not settle it -> still refused
    with pytest.raises(T.Refusal):
        T.find(UUID, stores, harness="codex")


def test_find_counts_one_store_once_even_when_listed_twice(tmp_path: Path) -> None:
    hit = touch(tmp_path / "p" / f"2026-12-09_{UUID}.jsonl")
    stores = [T.Store(T.PI_KIND, tmp_path / "p"), T.Store(T.PI_KIND, tmp_path / "p")]
    assert T.find(UUID, stores) == (T.PI_KIND, hit)
    # two spellings of the same root through a symlink also collapse to one store
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "p")
    stores = [T.Store(T.PI_KIND, tmp_path / "p"), T.Store(T.PI_KIND, link)]
    assert T.find(UUID, stores) == (T.PI_KIND, hit)


def test_find_handles_empty_stores_and_second_hit_in_same_root(tmp_path: Path) -> None:
    a = touch(tmp_path / "p" / f"a_{UUID}.jsonl", 1_000_000)
    b = touch(tmp_path / "p" / f"b_{UUID}.jsonl", 2_000_000)
    empty = T.Store(T.PI_KIND, tmp_path / "empty")
    assert T.find(UUID, [empty, T.Store(T.PI_KIND, tmp_path / "p")]) == (T.PI_KIND, b)
    # same root listed twice, each spelling returning one of the two files: the second hit is
    # merged into the same store, not counted as a second store (which would be an ambiguity)
    original = T.store_hits
    calls: list[int] = []

    def one_each(session_id: str, store: T.Store) -> list[Path]:
        calls.append(1)
        return [a] if len(calls) == 1 else [b]

    T.store_hits = one_each  # type: ignore[assignment]
    try:
        stores = [T.Store(T.PI_KIND, tmp_path / "p"), T.Store(T.PI_KIND, tmp_path / "p")]
        assert T.find(UUID, stores) == (T.PI_KIND, b)
    finally:
        T.store_hits = original  # type: ignore[assignment]


def test_store_hits_pi_with_an_underivable_id_is_empty(tmp_path: Path) -> None:
    touch(tmp_path / "p" / f"2026-12-09_{UUID}.jsonl")
    assert T.store_hits("", T.Store(T.PI_KIND, tmp_path / "p")) == []


def test_alternate_stores_none_source_and_config_refusal_contribute_nothing(tmp_path: Path, monkeypatch) -> None:
    missing = tmp_path / "missing.toml"
    monkeypatch.setattr(
        T.config, "resolve", lambda *a, **k: T.config.Source(missing, T.config.LAYER_NONE)
    )
    assert T.alternate_stores(home=tmp_path, env={"HOME": str(tmp_path)}) == ()

    def refuse(*a, **k):
        raise T.config.ConfigError("cannot resolve")

    monkeypatch.setattr(T.config, "resolve", refuse)
    assert T.alternate_stores(home=tmp_path, env={"HOME": str(tmp_path)}) == ()


def test_home_helper_prefers_an_explicit_home(tmp_path: Path) -> None:
    assert T._home(tmp_path, {"HOME": "/elsewhere"}) == tmp_path
    assert T._home(None, {"HOME": str(tmp_path)}) == tmp_path
