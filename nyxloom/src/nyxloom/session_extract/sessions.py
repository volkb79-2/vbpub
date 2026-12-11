"""Session/agent-family discovery -- `nyxloom extract-sessions`.

Answers a different question than everything else in this package: not
"what's in this session" but "what sessions/sub-agents EXIST, and how do
they relate" -- the thing you need before you can point `extract` /
`extract-lossless` / `extract-report` at a specific one. Identified as a
real, adapter-generic gap while redesigning Claude Code sub-agent
targeting (docs/design-context-lifecycle-experiments.md E-015): several
CLIs support some form of parent/child session structure, but nothing
listed it without already knowing a child id. Pi is different: its store
has one file per session and no parent/child agent records, so discovery
can list its sessions but cannot claim a family structure.

Each discovery-capable adapter's own `list_agents(path)` returns the real,
format-specific answer (see adapters/claude_code.py, adapters/codex.py,
adapters/opencode.py for how each CLI actually stores this -- verified against
real local data, not guessed); Pi contributes a flat session listing, and
Reasonix is intentionally extraction-only here
because its supplied chat-file shape does not establish parent/child lineage.
This module only defines the shared SessionNode shape and
renders it. `path` for Claude Code or Codex may be a top-level session
file, a specific sub-agent's own file (either way, the whole family it
belongs to is shown, rooted at the top-level session), OR a DIRECTORY
holding many top-level sessions -- a Claude Code project directory
(~/.claude/projects/<project>/) or a Codex sessions root
(the Codex ``$CODEX_HOME/sessions/`` root, default ``~/.codex/sessions/``) -- in which case every family found is combined into
one forest (see `_list_agents_in_directory`, added 2026-09-11 after an
operator hit exactly this: the natural "what's in this project" invocation
failing outright). For opencode, `path` is always the whole SQLite store
(a file or its containing directory), and every root session (plus its
descendants) is shown -- there is no single-file scoping concept there.
"""

from __future__ import annotations

import stat
from dataclasses import dataclass
from pathlib import Path


@dataclass
class SessionNode:
    """One session or sub-agent, generic across adapters.

    `id`/`parent_id` are each adapter's own native identifier (a file path
    string for Claude Code, a thread id for Codex, a `session.id` row value
    for opencode) -- never re-derived or normalized across adapters, since
    "the id you'd pass to --opencode-session or as path" is the whole point.
    `parent_id` is None for a root/top-level session. `path` is what to
    actually hand to `extract`/`extract-lossless`/`extract-report` to
    target this exact node (== `id` for Claude Code/Codex, since a file IS
    the target there; the store path for opencode, paired with `id` as
    --opencode-session).
    """

    id: str
    parent_id: str | None
    depth: int
    label: str
    path: str
    record_count: int | None = None
    first_ts: str | None = None
    last_ts: str | None = None
    cwd: str | None = None


@dataclass(frozen=True)
class PiSessionHeader:
    """The small Pi identity record search needs before parsing a transcript."""

    id: str
    path: str
    cwd: str


def list_agents(
    path: Path, fmt: str | None = None, recurse: bool = True,
) -> list[SessionNode]:
    """path may be a single session-log FILE (the normal case, dispatched
    to the detected/forced adapter's own list_agents -- see each adapter's
    module docstring) OR a DIRECTORY holding MANY top-level sessions --
    added 2026-09-11 after a real operator hit exactly this: pointing
    extract-sessions at a Claude Code PROJECT directory
    (~/.claude/projects/<project>/, which holds one top-level *.jsonl per
    session) failed with "could not detect a session-log format" (an
    error about ONE file's content, on a path that isn't one). That's the
    single most natural "what exists in this project" invocation for the
    whole discovery command's own premise, so it needs to work.

    opencode's SQLite store already accepts a directory (`_db_path()`
    looks for an `opencode.db` inside it) -- that case is dispatched
    exactly as before. With ``fmt="pi"``, a directory is scanned for Pi
    session files; if it is a project working directory, configured Pi
    session roots are searched for headers whose recorded ``cwd`` matches.
    Pi still has no parent/child lineage, so each returned node is a root.
    Any OTHER directory is treated as a project/
    sessions root: every top-level Claude Code *.jsonl file found directly
    in it, or (if none) every Codex rollout-*.jsonl found anywhere under
    it, contributes its own family to one combined forest.
    """
    from .adapters import detect, get_adapter

    if path.is_dir():
        from .adapters import opencode as opencode_adapter

        if fmt in (None, "opencode") and opencode_adapter._db_path(path) is not None:
            return opencode_adapter.list_agents(path)
        if fmt == "pi":
            saw_jsonl: list[bool] = []
            nodes = _list_pi_directory(
                path, recurse=recurse, candidate_jsonl_seen=saw_jsonl,
                reject_malformed_headers=True,
            )
            if nodes:
                return nodes
            if saw_jsonl and saw_jsonl[0]:
                raise ValueError(
                    f"no valid Pi session files found under {path}; "
                    "Pi files must contain a session header and record no parent/child agent lineage."
                )
            from .locate import _pi_sessions_roots

            roots = _pi_sessions_roots()
            supplied_path = path.resolve(strict=False)
            is_configured_root = any(
                root.expanduser().resolve(strict=False) == supplied_path
                for root in roots
            )
            if is_configured_root:
                raise ValueError(
                    f"no Pi sessions found under configured Pi session root {path}; "
                    "the directory is not treated as a project working directory."
                )

            return list_pi_sessions_from_roots(
                roots, project=path, recurse=recurse,
            )
        if fmt in (None, "claude-code", "codex"):
            return _list_agents_in_directory(path, fmt, recurse=recurse)
        raise ValueError(f"extract-sessions does not support {fmt!r} for a directory")

    adapter = get_adapter(fmt) if fmt else detect(path)
    if adapter.name == "pi":
        node = _pi_session_file(path)
        if node is None:
            raise ValueError(
                f"{path} is not a Pi session file with a session header; "
                "Pi stores one file per session and records no parent/child agent lineage."
            )
        return [node]
    if not hasattr(adapter, "list_agents"):
        raise ValueError(f"extract-sessions does not support {adapter.name!r} yet")
    return adapter.list_agents(path)


def list_pi_sessions_from_roots(
    roots: list[Path], *, project: Path | None = None, recurse: bool = True,
) -> list[SessionNode]:
    """List Pi session files under roots, optionally matching recorded cwd.

    Pi records a session id and project cwd in each file's session header,
    but no parent/child agent identifiers. Nodes therefore remain flat with
    ``parent_id=None`` and ``depth=0``.
    """
    project_identity = project.resolve(strict=False) if project is not None else None
    nodes: list[SessionNode] = []
    seen_paths: set[tuple[int, int]] = set()
    for root in roots:
        nodes.extend(_list_pi_directory(
            root, recurse=recurse, project_identity=project_identity,
            seen_paths=seen_paths,
            reject_malformed_headers=True,
        ))
    if not nodes:
        if project is not None:
            searched = ", ".join(str(root) for root in roots)
            raise ValueError(
                f"no Pi sessions for project directory {project}; searched {searched or 'no configured Pi session roots'}. "
                "Pi stores one file per session and records no parent/child agent lineage."
            )
        searched = ", ".join(str(root) for root in roots)
        raise ValueError(
            f"no Pi sessions found under {searched or 'the supplied Pi session roots'}; "
            "Pi stores one file per session and records no parent/child agent lineage."
        )
    return nodes


def list_pi_session_headers_from_roots(
    roots: list[Path], *, recurse: bool = True,
) -> list[PiSessionHeader]:
    """Discover Pi sessions from their headers without parsing every record."""
    nodes: list[PiSessionHeader] = []
    seen_paths: set[tuple[int, int]] = set()
    for root in roots:
        nodes.extend(_list_pi_directory(
            root, recurse=recurse, seen_paths=seen_paths, header_only=True,
            reject_malformed_headers=True,
        ))
    return sorted(nodes, key=lambda node: node.path)


def _list_pi_directory(
    path: Path, *, recurse: bool, project_identity: Path | None = None,
    seen_paths: set[tuple[int, int]] | None = None,
    candidate_jsonl_seen: list[bool] | None = None,
    header_only: bool = False,
    reject_malformed_headers: bool = False,
) -> list[SessionNode | PiSessionHeader]:
    from .adapters import pi
    from .locate import LocateError, _entry_mode_if_present, _scan_directory

    path = Path(path).expanduser()
    try:
        root_mode = _entry_mode_if_present(path)
    except LocateError as exc:
        raise ValueError(str(exc)) from exc
    if root_mode is None or not stat.S_ISDIR(root_mode):
        return []
    nodes: list[SessionNode | PiSessionHeader] = []
    if seen_paths is None:
        seen_paths = set()

    visited_directories: set[tuple[int, int]] = set()
    pending = [path]
    while pending:
        directory = pending.pop()
        try:
            directory_stat = directory.stat()
        except FileNotFoundError:
            # A child can disappear after enumeration and before it is
            # visited. Other metadata errors still make the listing partial.
            continue
        except OSError as exc:
            raise ValueError(
                f"session lookup is indeterminate; could not inspect {directory}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        if not stat.S_ISDIR(directory_stat.st_mode):
            continue
        identity = (directory_stat.st_dev, directory_stat.st_ino)
        if identity in visited_directories:
            continue
        visited_directories.add(identity)
        try:
            entries = _scan_directory(directory, missing_ok=True)
        except LocateError as exc:
            raise ValueError(str(exc)) from exc

        for session_path in entries:
            try:
                mode = _entry_mode_if_present(session_path)
            except LocateError as exc:
                raise ValueError(str(exc)) from exc
            if mode is None:
                continue
            if stat.S_ISDIR(mode):
                if recurse:
                    pending.append(session_path)
                continue
            if not stat.S_ISREG(mode) or session_path.suffix != ".jsonl":
                continue
            try:
                metadata = session_path.stat()
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise ValueError(
                    f"session lookup is indeterminate; could not inspect {session_path}: "
                    f"{type(exc).__name__}: {exc}"
                ) from exc
            physical_identity = (metadata.st_dev, metadata.st_ino)
            if physical_identity in seen_paths:
                continue
            records = None
            header = None
            try:
                if header_only:
                    header, saw_session_record = pi.session_header_info(
                        session_path, strict=True,
                    )
                    if header is None and saw_session_record and reject_malformed_headers:
                        raise ValueError(
                            f"invalid Pi session header in {session_path}; "
                            "the session record must have a valid version, id, and cwd."
                        )
                else:
                    header, saw_session_record = pi.session_header_info(
                        session_path, strict=True,
                    )
                    if (
                        header is None and saw_session_record
                        and reject_malformed_headers
                    ):
                        raise ValueError(
                            f"invalid Pi session header in {session_path}; "
                            "the session record must have a valid version, id, and cwd."
                        )
                    if header is not None and (
                        not isinstance(header.get("id"), str)
                        or not header.get("id", "").strip()
                        or not isinstance(header.get("cwd"), str)
                        or not header.get("cwd", "").strip()
                    ) and reject_malformed_headers:
                        raise ValueError(
                            f"invalid Pi session header in {session_path}; "
                            "the session record must have a valid version, id, and cwd."
                        )
                    if header is not None:
                        records = pi.records(session_path)
            except ValueError:
                raise
            except FileNotFoundError:
                # The candidate can vanish after resolution but before the
                # adapter reads it. It no longer contributes a session.
                continue
            except OSError as exc:
                raise ValueError(
                    f"session lookup is indeterminate; could not read {session_path}: "
                    f"{type(exc).__name__}: {exc}"
                ) from exc
            if candidate_jsonl_seen is not None:
                if candidate_jsonl_seen:
                    candidate_jsonl_seen[0] = True
                else:
                    candidate_jsonl_seen.append(True)
            if header_only:
                if header is None:
                    continue
                session_id = header.get("id")
                cwd = header.get("cwd")
                if (
                    not isinstance(session_id, str) or not session_id.strip()
                    or not isinstance(cwd, str) or not cwd.strip()
                ):
                    if reject_malformed_headers:
                        raise ValueError(
                            f"invalid Pi session header in {session_path}; "
                            "the session record must have a valid version, id, and cwd."
                        )
                    continue
                if project_identity is not None:
                    recorded_project = Path(cwd).expanduser().resolve(strict=False)
                    if recorded_project != project_identity:
                        continue
                node = PiSessionHeader(
                    id=session_id, path=str(session_path), cwd=cwd,
                )
            else:
                if records is None:
                    continue
                node = _pi_session_file(session_path, records=records)
                if node is None:
                    continue
                if project_identity is not None:
                    header_cwd = next((
                        rec.get("cwd") for _index, rec in records
                        if pi.record_type(rec) == "session"
                    ), None)
                    # _pi_session_file() already requires a string cwd before it
                    # returns a node, so this value is established here.
                    recorded_project = Path(header_cwd).expanduser().resolve(strict=False)
                    if recorded_project != project_identity:
                        continue
            seen_paths.add(physical_identity)
            nodes.append(node)
    return sorted(nodes, key=lambda node: node.path)


def _pi_session_file(
    path: Path, *, records: list[tuple[int, dict]] | None = None,
) -> SessionNode | None:
    """Build the flat session node from one Pi file's recorded header."""
    from .adapters import pi

    path = Path(path).expanduser()
    if records is None:
        try:
            if not pi.sniff(path, strict=True):
                return None
            records = pi.records(path)
        except OSError as exc:
            raise ValueError(
                f"session lookup is indeterminate; could not read {path}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
    header = next((rec for _index, rec in records if pi.record_type(rec) == "session"), None)
    if header is None:
        return None
    session_id = header.get("id")
    cwd = header.get("cwd")
    if not isinstance(session_id, str) or not session_id or not isinstance(cwd, str):
        return None
    timestamps = [
        timestamp for _index, rec in records
        if (timestamp := pi.record_timestamp(rec, pi.message_of(rec) or {}))
    ]
    project_name = Path(cwd).name or cwd
    return SessionNode(
        id=session_id,
        parent_id=None,
        depth=0,
        label=f"{project_name} Pi session",
        path=str(path),
        record_count=len(records),
        first_ts=timestamps[0] if timestamps else None,
        last_ts=timestamps[-1] if timestamps else None,
        cwd=cwd,
    )


def _list_agents_in_directory(
    path: Path, fmt: str | None, *, recurse: bool = True,
) -> list[SessionNode]:
    from .adapters import claude_code, codex

    nodes: list[SessionNode] = []

    if fmt in (None, "claude-code"):
        files = path.rglob("*.jsonl") if recurse else path.glob("*.jsonl")
        for f in sorted(files):
            if f.parent.name == "subagents":
                continue
            if claude_code.sniff(f):
                nodes.extend(claude_code.list_agents(f))

    if not nodes and fmt in (None, "codex"):
        # A Codex sessions root ($CODEX_HOME/sessions/, default ~/.codex/sessions/)
        # nests rollout files
        # under YYYY/MM/DD/ -- list_agents() per file already walks every
        # sibling sharing that file's own root session_id, so calling it
        # once per already-seen root (not once per file) avoids re-
        # deriving (and re-printing) the same family N times.
        seen_roots: set[str] = set()
        files = path.rglob("rollout-*.jsonl") if recurse else path.glob("rollout-*.jsonl")
        for f in sorted(files):
            if not codex.sniff(f):
                continue
            meta = codex._first_session_meta(f)
            root_id = meta.get("session_id") if meta else None
            if root_id is None or root_id in seen_roots:
                continue
            seen_roots.add(root_id)
            nodes.extend(codex.list_agents(f))

    if not nodes:
        hint = _one_level_down_hint(path)
        raise ValueError(
            f"{path} is a directory, but no Claude Code or Codex sessions were found "
            f"(recursive search: {str(recurse).lower()})"
            + (f" -- did you mean one of its subdirectories, e.g. {hint}?" if hint else
               " -- pass a specific session-log file instead, or --format to force a reading")
        )
    return nodes


def _one_level_down_hint(path: Path) -> str | None:
    """path itself had no sessions, but this is the single most likely real
    mistake: pointing extract-sessions at the PARENT of every project
    (~/.claude/projects itself) instead of one project's own directory
    (~/.claude/projects/<project>/) -- operator-reported real repro
    (2026-09-11). Cheap, one level deep only -- not a recursive search."""
    try:
        children = sorted(p for p in path.iterdir() if p.is_dir())
    except OSError:
        return None
    matches = [c.name for c in children if any(c.glob("*.jsonl"))]
    if not matches:
        return None
    shown = ", ".join(repr(str(path / m)) for m in matches[:3])
    more = f" (+{len(matches) - 3} more)" if len(matches) > 3 else ""
    return shown + more


def render_tree(nodes: list[SessionNode]) -> str:
    """Indented tree, one line per node, roots first (each root's family
    grouped together, roots ordered by first_ts/id for stable output),
    children depth-first under their parent. A node whose parent_id isn't
    in the node set (shouldn't happen, but a real adapter bug or a
    mid-query deletion could produce one) is treated as its own root
    rather than silently dropped -- discovery output hiding a real node
    would defeat the whole point of this command.
    """
    by_parent: dict[str | None, list[SessionNode]] = {}
    by_id = {n.id: n for n in nodes}
    for n in nodes:
        parent = n.parent_id if (n.parent_id is not None and n.parent_id in by_id) else None
        by_parent.setdefault(parent, []).append(n)
    for children in by_parent.values():
        children.sort(key=lambda n: (n.first_ts or "", n.id))

    lines: list[str] = []

    def _walk(node: SessionNode, level: int) -> None:
        # Indent by ACTUAL tree position (this recursion's level), not
        # node.depth -- node.depth is the adapter's own self-reported value
        # (e.g. Claude Code's spawnDepth), which stays correct even when a
        # parent EDGE couldn't be resolved and the node ends up rendered as
        # its own root; using node.depth for indentation there would draw
        # it indented while positioned among top-level roots, a visually
        # broken tree. node.depth is still shown in the label when it
        # matters (each adapter's own list_agents() embeds it there).
        indent = "  " * level
        bits = [f"{indent}- {node.label}  [{node.id}]"]
        extra = []
        if node.record_count is not None:
            extra.append(f"{node.record_count} records")
        if node.first_ts:
            extra.append(f"first {node.first_ts}")
        if node.last_ts:
            extra.append(f"last {node.last_ts}")
        if extra:
            bits.append(f"{indent}  ({', '.join(extra)})")
        lines.append("\n".join(bits))
        for child in by_parent.get(node.id, []):
            _walk(child, level + 1)

    for root in by_parent.get(None, []):
        _walk(root, 0)

    if not lines:
        return "(no sessions found)\n"
    return "\n".join(lines) + "\n"
