#!/usr/bin/env python3
"""jsonl-metrics.py — context-growth curves, checkpoint-restart simulation,
and reviewer read-set extraction for Claude Code agent transcript JSONLs.

Built for nyxloom context-lifecycle experiment E-006. Designed to be reused
for later experiments in the same program: every subcommand takes one or
more transcript JSONL paths and prints ONLY small aggregate tables — it
never dumps raw transcript content, because these files are multi-MB and
must never be `cat`/`Read` directly into an agent's own context.
This repository utility requires the Nyxloom source package in the adjacent
`src/` directory; it deliberately imports that checkout's parser instead of
an installed wheel, and copying this file elsewhere is unsupported.

Transcript line schema (Claude Code subagent/session JSONL):
  - one JSON object per line; `type` in {user, assistant, attachment, ...}
  - assistant lines: message.usage = {input_tokens, cache_read_input_tokens,
    cache_creation_input_tokens, output_tokens, ...}; message.content is a
    list of blocks, tool_use blocks carry {type:"tool_use", name, input}
  - top-level `timestamp` is ISO-8601 UTC ("...Z") on every line

Call indices follow the shared Claude usage projection: repeated safe
``message.id`` rows count once, conflicting or unidentified usage is omitted,
and only rows with a complete timestamp and at least one valid token
dimension receive an index. Tool blocks from all copies of a message share
that unique call index.

pi run-stream line schema (`pi --mode json`, the shape the controller keeps
under `artifacts/*/codex/runs/*.jsonl`):
  - version-3 `session` header record, then `turn_start`/`message_*`/`tool_execution_*`
    records; a tool CALL is `tool_execution_start` {toolCallId, toolName,
    args} (toolName is lowercase: bash|read|edit|write|grep|find|ls) and its
    OUTCOME is `tool_execution_end` {toolCallId, result.content[].text}
  - `message_update` and `tool_execution_update` are cumulative PARTIAL
    snapshots (one real run stream carried 210 of them against 88 completed
    calls) and are always ignored here

Subcommands:
  curve     per-agent context-growth summary + percentile growth table
  simulate  checkpoint-restart cost simulation at N%/of-calls checkpoints
  simulate-multi  multi-checkpoint simulation: uniform N-schedules (N=1..max)
            + optimal schedule via dynamic programming over placements
  readset   extract the deduplicated file read-set from Read/Bash tool calls
  orient    the self-directed orientation phase before the first file mutation
            (auto-detects Claude message envelopes and supported pi run streams;
            stored sessions, unsupported pi versions, and unknown JSONL shapes are
            refused). `orient-pi` accepts only a supported pi run stream. It reports
            common Bash writes as boundaries, with the shell scan's heuristic limits
            made explicit.
  overlap   compare a transcript's read-set against an orientation pack
            (read-list.txt + slice headers parsed from pack.md)
  boundaries        (E-008) detect COHERENT checkpoint boundaries from
            transcript CONTENT: gate runs (+green/red verdict), git commits,
            edit-cluster ends, LOG/REPORT writes
  simulate-boundary (E-008) the multi-checkpoint DP restricted to those
            boundaries, side by side with the unconstrained optimum and the
            uniform schedule, plus the "first gate-green/commit after X%" rule
  threshold         (E-008) where the FIRST checkpoint belongs, in context
            size and in calls: marginal-cost crossover, DP first placement,
            boundary-constrained first placement, with median/IQR across the
            given transcripts

Cost model (normalized, input-token-equivalent units):
  input_tokens × 1.0, cache_read_input_tokens × 0.1,
  cache_creation_input_tokens × 1.25, output_tokens × 5.0
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# This repository utility shares its parser with the source checkout. Resolve
# the package beside this file so a globally installed Nyxloom release cannot
# silently provide a stale parser while reviewing an uninstalled worktree.
_SOURCE_ROOT = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(_SOURCE_ROOT))

from nyxloom.session_extract.usage_records import (
    ClaudeDedupeStats,
    claude_usage_record,
    iter_jsonl_records,
    iter_unique_claude_messages,
)

W_INPUT = 1.0
W_CACHE_READ = 0.1
W_CACHE_CREATE = 1.25
W_OUTPUT = 5.0

DEFAULT_BRIEF_TOKENS = 25_000
DEFAULT_CHECKPOINTS_PCT = (25, 50, 75)
GROWTH_PCTS = (10, 25, 50, 75, 100)


# --------------------------------------------------------------------------
# parsing
# --------------------------------------------------------------------------

@dataclass
class Call:
    idx: int
    ts: datetime
    input_tokens: int
    cache_read: int
    cache_creation: int
    output_tokens: int

    @property
    def context(self) -> int:
        return self.input_tokens + self.cache_read + self.cache_creation

    @property
    def cost(self) -> float:
        return (
            self.input_tokens * W_INPUT
            + self.cache_read * W_CACHE_READ
            + self.cache_creation * W_CACHE_CREATE
            + self.output_tokens * W_OUTPUT
        )


def _parse_ts(s: str) -> datetime:
    value = f"{s[:-1]}+00:00" if s.endswith("Z") else s
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return parsed


def load_calls(path: Path) -> list[Call]:
    """Load unique, timestamp-qualified Claude usage in call-index order."""
    calls: list[Call] = []
    for idx, usage, ts in _iter_indexed_claude_calls(path):
        calls.append(Call(
            idx=idx,
            ts=ts,
            input_tokens=usage.input_tokens or 0,
            cache_read=usage.cache_read_tokens or 0,
            cache_creation=usage.cache_creation_tokens or 0,
            output_tokens=usage.output_tokens or 0,
        ))
    return calls


def iter_tool_uses(path: Path):
    """Yield (call_idx, tool_name, tool_input) for every tool_use block,
    in the same idx space as load_calls (sequential assistant-message order)."""
    for idx, _tool_id, name, tool_input in _iter_tool_uses_full_records(path):
        yield idx, name, tool_input


def _iter_tool_uses_full_records(path: Path):
    """Yield indexed tool-use metadata with the same deduped call filter."""
    from nyxloom.session_extract.adapters import claude_code

    index_by_message_id = {
        usage.message_id: idx
        for idx, usage, _timestamp in _iter_indexed_claude_calls(path)
    }
    filtered_position = 0
    for _line_index, record in iter_jsonl_records(path):
        if not claude_code.is_conversation_record(record):
            continue
        marker = str(record.get("uuid") or f"line{filtered_position}")
        filtered_position += 1
        usage = claude_usage_record(record, marker=marker)
        if (
            usage is None
            or not usage.assistant_call
            or usage.message_id not in index_by_message_id
        ):
            continue
        # Membership proves this message ID already has a representative that
        # passed load_calls' timestamp and usage checks. Keep tool blocks from
        # repeated copies even if that copy has a malformed timestamp.
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    yield (
                        index_by_message_id[usage.message_id], block.get("id"),
                        block.get("name"), block.get("input") or {},
                    )


def _iter_indexed_claude_calls(path: Path):
    """Yield unique, timestamp-qualified Claude usage with stable call indices."""
    from nyxloom.session_extract.adapters import claude_code

    usage_records = []
    filtered_position = 0
    for _line_index, record in iter_jsonl_records(path):
        if not claude_code.is_conversation_record(record):
            continue
        marker = str(record.get("uuid") or f"line{filtered_position}")
        filtered_position += 1
        usage = claude_usage_record(record, marker=marker)
        if usage is None:
            continue
        usage_records.append(usage)

    first_qualified_ts_by_message_id: dict[str, datetime] = {}
    for usage in usage_records:
        if not usage.assistant_call or usage.message_id is None or not usage.timestamp:
            continue
        try:
            timestamp = _parse_ts(usage.timestamp)
        except ValueError:
            continue
        first_qualified_ts_by_message_id.setdefault(usage.message_id, timestamp)

    dedupe_stats = ClaudeDedupeStats()
    index = 0
    token_fields = (
        "input_tokens", "cache_creation_tokens", "cache_read_tokens", "output_tokens",
    )
    for usage in iter_unique_claude_messages(usage_records, dedupe_stats):
        if usage.kind != "call" or not usage.assistant_call:
            continue
        if usage.marker in dedupe_stats.ambiguous_markers:
            continue
        if all(getattr(usage, field_name) is None for field_name in token_fields):
            continue
        try:
            timestamp = _parse_ts(usage.timestamp) if usage.timestamp else None
        except ValueError:
            timestamp = None
        if timestamp is None and usage.message_id is not None:
            timestamp = first_qualified_ts_by_message_id.get(usage.message_id)
        if timestamp is None:
            continue
        yield index, usage, timestamp
        index += 1


# --------------------------------------------------------------------------
# curve
# --------------------------------------------------------------------------

def agent_summary(calls: list[Call]) -> dict:
    n = len(calls)
    if n == 0:
        return {}
    wall_min = (calls[-1].ts - calls[0].ts).total_seconds() / 60.0
    tot_input = sum(c.input_tokens for c in calls)
    tot_read = sum(c.cache_read for c in calls)
    tot_create = sum(c.cache_creation for c in calls)
    tot_output = sum(c.output_tokens for c in calls)
    denom = tot_read + tot_create + tot_input
    hit_ratio = tot_read / denom if denom else 0.0
    norm_cost = sum(c.cost for c in calls)
    return dict(
        calls=n,
        wall_min=round(wall_min, 1),
        final_context=calls[-1].context,
        total_input=tot_input,
        total_cache_read=tot_read,
        total_cache_creation=tot_create,
        total_output=tot_output,
        cache_hit_ratio=round(hit_ratio, 4),
        normalized_cost=round(norm_cost, 1),
    )


def growth_table(calls: list[Call]) -> dict:
    n = len(calls)
    final_ctx = calls[-1].context if n else 0
    rows = []
    for pct in GROWTH_PCTS:
        i = max(0, min(n - 1, round(pct / 100 * n) - 1))
        ctx = calls[i].context
        frac = ctx / final_ctx if final_ctx else 0.0
        rows.append(dict(pct=pct, call_idx=i, context=ctx, frac_of_final=round(frac, 3)))
    # knee: call with the largest single-step context delta
    knee_idx, knee_delta = 0, -1
    for i in range(1, n):
        d = calls[i].context - calls[i - 1].context
        if d > knee_delta:
            knee_delta = d
            knee_idx = i
    knee_pct = round(100 * knee_idx / n, 1) if n else 0.0
    # shape classification (heuristic, numbers are exact — label is judgment)
    frac25 = rows[1]["frac_of_final"]
    frac75 = rows[3]["frac_of_final"]
    if frac25 >= 0.5:
        shape = "front-loaded"
    elif frac75 <= 0.6:
        shape = "tail-heavy"
    else:
        shape = "roughly linear"
    return dict(
        rows=rows,
        knee_call_idx=knee_idx,
        knee_pct_of_run=knee_pct,
        knee_delta_tokens=knee_delta,
        shape=shape,
    )


def cmd_curve(args):
    out = {}
    for path_str in args.files:
        path = Path(path_str)
        calls = load_calls(path)
        summ = agent_summary(calls)
        growth = growth_table(calls) if calls else {}
        entry = dict(summary=summ, growth=growth)
        if getattr(args, "raw", False):
            # NL-19: the full per-call series, for an x=call_idx / y=context plot --
            # growth_table()'s 5-point percentile summary can't reconstruct this.
            entry["raw_series"] = [
                dict(idx=c.idx, ts=c.ts.isoformat(), context=c.context) for c in calls
            ]
        out[path.name] = entry

    if args.raw and not args.json:
        print("curve: --raw requires --json (the raw series is not rendered in text mode)",
              file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(out, indent=2))
        return

    for name, d in out.items():
        s = d["summary"]
        g = d["growth"]
        print(f"=== {name} ===")
        if not s:
            print("  (no assistant/usage lines found)")
            continue
        print(
            f"  calls={s['calls']}  wall_min={s['wall_min']}  "
            f"final_context={s['final_context']:,}  cache_hit_ratio={s['cache_hit_ratio']}"
        )
        print(
            f"  totals: input={s['total_input']:,}  cache_read={s['total_cache_read']:,}  "
            f"cache_creation={s['total_cache_creation']:,}  output={s['total_output']:,}"
        )
        print(f"  normalized_cost={s['normalized_cost']:,}")
        print(f"  growth shape: {g['shape']}  "
              f"(knee at call {g['knee_call_idx']} = {g['knee_pct_of_run']}% of run, "
              f"+{g['knee_delta_tokens']:,} tok jump)")
        print("  pct_of_calls  call_idx  context      frac_of_final")
        for r in g["rows"]:
            print(f"  {r['pct']:>10}%  {r['call_idx']:>8}  {r['context']:>10,}  {r['frac_of_final']:>13}")
        print()


# --------------------------------------------------------------------------
# simulate
# --------------------------------------------------------------------------

def simulate_checkpoint(calls: list[Call], n_checkpoint: int, brief_tokens: int) -> dict:
    """Cost of (actual run through call n_checkpoint-1) + (restart: one-time
    brief cache_creation of brief_tokens, then remaining calls re-priced with
    context rebuilt from brief_tokens, growing by the SAME per-call context
    deltas observed in the actual run)."""
    n = len(calls)
    if n_checkpoint <= 0 or n_checkpoint >= n:
        return {}

    actual_pre = sum(c.cost for c in calls[:n_checkpoint])
    actual_post = sum(c.cost for c in calls[n_checkpoint:])
    actual_total = actual_pre + actual_post

    brief_cost = brief_tokens * W_CACHE_CREATE
    rebuilt_ctx = brief_tokens
    restart_post = 0.0
    prev_ctx = calls[n_checkpoint - 1].context
    for c in calls[n_checkpoint:]:
        delta = c.context - prev_ctx
        prev_ctx = c.context
        cache_creation_sim = max(0, delta)
        cache_read_sim = rebuilt_ctx
        rebuilt_ctx = rebuilt_ctx + cache_creation_sim
        restart_post += (
            c.input_tokens * W_INPUT
            + cache_read_sim * W_CACHE_READ
            + cache_creation_sim * W_CACHE_CREATE
            + c.output_tokens * W_OUTPUT
        )
    restart_total = actual_pre + brief_cost + restart_post

    savings_pct = 100.0 * (actual_total - restart_total) / actual_total if actual_total else 0.0
    return dict(
        n_checkpoint=n_checkpoint,
        checkpoint_context=calls[n_checkpoint - 1].context,
        actual_total_cost=round(actual_total, 1),
        restart_total_cost=round(restart_total, 1),
        brief_cost=round(brief_cost, 1),
        savings_pct=round(savings_pct, 2),
    )


def find_breakeven_context(calls: list[Call], brief_tokens: int) -> dict | None:
    """Scan every call index as a candidate checkpoint; return the smallest
    checkpoint context size at which restart savings_pct first turns positive."""
    n = len(calls)
    for i in range(1, n):
        r = simulate_checkpoint(calls, i, brief_tokens)
        if r and r["savings_pct"] > 0:
            return dict(call_idx=i, context=r["checkpoint_context"], savings_pct=r["savings_pct"])
    return None


def cmd_simulate(args):
    checkpoints_pct = tuple(int(x) for x in args.checkpoints.split(","))
    out = {}
    for path_str in args.files:
        path = Path(path_str)
        calls = load_calls(path)
        n = len(calls)
        if n < 4:
            out[path.name] = dict(note="too few calls to simulate")
            continue
        rows = []
        for pct in checkpoints_pct:
            i = max(1, min(n - 1, round(pct / 100 * n)))
            r = simulate_checkpoint(calls, i, args.brief_tokens)
            if r:
                r["pct_of_calls"] = pct
                rows.append(r)
        breakeven = find_breakeven_context(calls, args.brief_tokens)
        out[path.name] = dict(checkpoints=rows, breakeven=breakeven, total_calls=n,
                               final_context=calls[-1].context)

    if args.json:
        print(json.dumps(out, indent=2))
        return

    for name, d in out.items():
        print(f"=== {name} (brief={args.brief_tokens:,} tok) ===")
        if "note" in d:
            print(f"  {d['note']}")
            continue
        print("  pct  call_idx  ckpt_context   actual_cost   restart_cost   savings%")
        for r in d["checkpoints"]:
            print(
                f"  {r['pct_of_calls']:>3}%  {r['n_checkpoint']:>8}  "
                f"{r['checkpoint_context']:>12,}  {r['actual_total_cost']:>12,}  "
                f"{r['restart_total_cost']:>12,}  {r['savings_pct']:>7}"
            )
        be = d["breakeven"]
        if be:
            print(
                f"  break-even: checkpointing at call {be['call_idx']} "
                f"(context={be['context']:,}) is the first point restart beats continuing "
                f"(savings {be['savings_pct']}%)"
            )
        else:
            print("  break-even: restart never beats continuing within this transcript")
        print()


# --------------------------------------------------------------------------
# simulate-multi
# --------------------------------------------------------------------------

def _actual_prefix_costs(calls: list[Call]) -> list[float]:
    """A[j] = actual cost of calls 0..j-1 (A[0]=0, A[n]=full actual cost)."""
    A = [0.0]
    for c in calls:
        A.append(A[-1] + c.cost)
    return A


def _segment_cost_rows(calls: list[Call], brief_tokens: int) -> list[list[float]]:
    """S[j][m-j-1] = cost of calls j..m-1 replayed after a restart at call j
    (context reset to brief_tokens, then growing by the real per-call context
    deltas), for j in 1..n-1, m in j+1..n. Same replay model as
    simulate_checkpoint. Brief cache_creation cost is NOT included here."""
    n = len(calls)
    rows: list[list[float]] = [[] for _ in range(n)]
    for j in range(1, n):
        rebuilt = brief_tokens
        prev_real = calls[j - 1].context
        acc = 0.0
        row = rows[j]
        for k in range(j, n):
            c = calls[k]
            delta = c.context - prev_real
            prev_real = c.context
            creation = delta if delta > 0 else 0
            acc += (
                c.input_tokens * W_INPUT
                + rebuilt * W_CACHE_READ
                + creation * W_CACHE_CREATE
                + c.output_tokens * W_OUTPUT
            )
            rebuilt += creation
            row.append(acc)  # row[k-j] = S(j, k+1)
    return rows


def _schedule_cost(calls: list[Call], A: list[float], S: list[list[float]],
                   brief_cost: float, placements: list[int]) -> float:
    """Total cost of a run with checkpoints placed before each call index in
    `placements` (sorted, each in 1..n-1)."""
    n = len(calls)
    if not placements:
        return A[n]
    total = A[placements[0]]
    for t, c in enumerate(placements):
        nxt = placements[t + 1] if t + 1 < len(placements) else n
        total += brief_cost + S[c][nxt - c - 1]
    return total


def simulate_multi(calls: list[Call], brief_tokens: int, max_n: int) -> dict:
    """Uniform schedules for N=1..max_n, per-N optimal via DP, and the
    unrestricted-N optimal schedule."""
    n = len(calls)
    A = _actual_prefix_costs(calls)
    S = _segment_cost_rows(calls, brief_tokens)
    brief_cost = brief_tokens * W_CACHE_CREATE
    actual_total = A[n]
    INF = float("inf")

    def sav(cost: float) -> float:
        return round(100.0 * (actual_total - cost) / actual_total, 2) if actual_total else 0.0

    # --- uniform schedules ---
    uniform: dict[int, dict] = {}
    for N in range(1, max_n + 1):
        placements = sorted({max(1, min(n - 1, round(t * n / (N + 1)))) for t in range(1, N + 1)})
        cost = _schedule_cost(calls, A, S, brief_cost, placements)
        uniform[N] = dict(cost=round(cost, 1), savings_pct=sav(cost),
                          placements=placements,
                          distinct=len(placements))

    # --- per-N optimal via DP ---
    # D_k[j] = min cost of the tail starting with a restart at call j, using
    # exactly k checkpoints total in the tail (incl. the one at j):
    #   D_1[j] = brief + S(j, n)
    #   D_k[j] = brief + min_{m>j} ( S(j, m) + D_{k-1}[m] )
    # opt(k)  = min_j  A[j] + D_k[j]
    per_n_opt: dict[int, dict] = {}
    args_by_k: dict[int, list] = {}   # args_by_k[k][j] = next checkpoint after j (or None)
    D_prev = [INF] * n
    for k in range(1, max_n + 1):
        D_cur = [INF] * n
        arg_cur: list = [None] * n
        for j in range(1, n):
            row = S[j]
            if k == 1:
                D_cur[j] = brief_cost + row[n - j - 1]
            else:
                best, barg = INF, None
                for m in range(j + 1, n):
                    if D_prev[m] == INF:
                        continue
                    v = row[m - j - 1] + D_prev[m]
                    if v < best:
                        best, barg = v, m
                if best < INF:
                    D_cur[j] = brief_cost + best
                    arg_cur[j] = barg
        args_by_k[k] = arg_cur
        best_total, best_first = INF, None
        for j in range(1, n):
            if D_cur[j] == INF:
                continue
            v = A[j] + D_cur[j]
            if v < best_total:
                best_total, best_first = v, j
        placements: list[int] = []
        if best_first is not None:
            j, kk = best_first, k
            while j is not None:
                placements.append(j)
                j = args_by_k[kk][j]
                kk -= 1
        per_n_opt[k] = dict(cost=round(best_total, 1) if best_total < INF else None,
                            savings_pct=sav(best_total) if best_total < INF else None,
                            placements=placements)
        D_prev = D_cur

    # --- unrestricted optimal ---
    # G[j] = min cost of the tail with a restart at j and ANY number of
    # further checkpoints. Computed backwards.
    G = [INF] * (n + 1)
    argG: list[int | None] = [None] * (n + 1)
    for j in range(n - 1, 0, -1):
        row = S[j]
        best = row[n - j - 1]        # run to the end, no further checkpoint
        barg = None
        for m in range(j + 1, n):
            if G[m] == INF:
                continue
            v = row[m - j - 1] + G[m]
            if v < best:
                best, barg = v, m
        G[j] = brief_cost + best
        argG[j] = barg
    best_total, best_first = actual_total, None
    for j in range(1, n):
        v = A[j] + G[j]
        if v < best_total:
            best_total, best_first = v, j
    placements = []
    j = best_first
    while j is not None:
        placements.append(j)
        j = argG[j]
    unrestricted = dict(
        n_checkpoints=len(placements),
        cost=round(best_total, 1),
        savings_pct=sav(best_total),
        placements=placements,
        placements_pct=[round(100 * p / n, 1) for p in placements],
    )

    return dict(
        total_calls=n,
        actual_total_cost=round(actual_total, 1),
        brief_tokens=brief_tokens,
        uniform=uniform,
        per_n_optimal=per_n_opt,
        unrestricted_optimal=unrestricted,
    )


def cmd_simulate_multi(args):
    out = {}
    for path_str in args.files:
        path = Path(path_str)
        calls = load_calls(path)
        if len(calls) < 4:
            out[path.name] = dict(note="too few calls to simulate")
            continue
        out[path.name] = simulate_multi(calls, args.brief_tokens, args.max_n)

    if args.json:
        # placements lists can be long in unrestricted mode; keep them
        print(json.dumps(out, indent=2))
        return

    for name, d in out.items():
        print(f"=== {name} (brief={args.brief_tokens:,} tok, max_n={args.max_n}) ===")
        if "note" in d:
            print(f"  {d['note']}")
            continue
        print(f"  calls={d['total_calls']}  actual_total_cost={d['actual_total_cost']:,}")
        print("    N   uniform_sav%   optimal_sav%   optimal placements (% of calls)")
        n = d["total_calls"]
        for N in sorted(d["uniform"]):
            u = d["uniform"][N]
            o = d["per_n_optimal"][N]
            opct = ",".join(f"{100 * p / n:.0f}" for p in sorted(o["placements"]))
            note = "" if u["distinct"] == N else f"  (uniform collapsed to {u['distinct']})"
            print(f"  {N:>3}   {u['savings_pct']:>11}   {o['savings_pct']:>11}   [{opct}]{note}")
        ur = d["unrestricted_optimal"]
        pct = ",".join(f"{p:.0f}" for p in ur["placements_pct"])
        print(f"  unrestricted optimum: N={ur['n_checkpoints']}  savings={ur['savings_pct']}%  "
              f"placements=[{pct}]% of calls")
        print()


# --------------------------------------------------------------------------
# readset
# --------------------------------------------------------------------------

REPO_ROOT_PREFIXES = ("/workspaces/dstdns/",)
REPO_TOP_DIRS = (
    "libs/", "applications/", "docs/", "tests/", "infra/", "nyxloom/",
    "nyxloom-trove/", "scripts/", "common/", "ciu.", "assay.toml",
)

BASH_FILE_TOOLS = {"cat", "head", "tail", "sed", "grep", "awk", "wc"}
SPLIT_RE = re.compile(r"&&|\|\||;|\|(?!\|)")
PI_PATH_GLOB_RE = re.compile(r"[*?\[\]{}]")

GATE_ARTIFACT_RE = re.compile(
    r"(LOG\.md$|REPORT\.md$|\.log$|test-runner|pytest|/archive/handoff/|"
    r"coverage|assay.*report|junit|\.xml$)",
    re.IGNORECASE,
)


def _looks_like_repo_path(tok: str) -> bool:
    if PI_PATH_GLOB_RE.search(tok):
        return False
    if tok.startswith(REPO_ROOT_PREFIXES):
        return True
    if tok.startswith(REPO_TOP_DIRS):
        return True
    return False


def _normalize_path(tok: str, extra_prefixes: tuple[str, ...] = ()) -> str:
    """Strip a repo-root prefix so paths are comparable across checkouts.

    `extra_prefixes` carries the Pi stream's own checkout prefix from its
    session header; the Claude-side reader uses only the estate roots.
    """
    for prefix in extra_prefixes:
        if prefix and tok.startswith(prefix):
            return tok[len(prefix):]
    for prefix in REPO_ROOT_PREFIXES:
        if tok.startswith(prefix):
            return tok[len(prefix):]
    return tok


def extract_bash_paths(command: str) -> list[tuple[str, str]]:
    """Return list of (path, subtool) tuples found in a Bash command string.

    This Claude-side reader uses the estate's declared repository roots. Pi
    has a separate reader that can use the stream's recorded cwd.
    """
    found = []
    for sub in SPLIT_RE.split(command):
        sub = sub.strip()
        if not sub:
            continue
        try:
            tokens = shlex.split(sub)
        except ValueError:
            tokens = sub.split()
        if not tokens:
            continue
        prog = Path(tokens[0]).name
        if prog == "sed" and len(tokens) >= 2 and tokens[1] not in ("-n",):
            # e.g. `sed -n '1,5p' file` handled below; bare sed without -n skip
            pass
        if prog not in BASH_FILE_TOOLS:
            continue
        # trailing non-flag args are candidate paths (grep pattern is the
        # first non-flag arg and is excluded)
        rest = tokens[1:]
        non_flags = [t for t in rest if not t.startswith("-")]
        if prog == "grep" and non_flags:
            non_flags = non_flags[1:]  # drop the search pattern
        if prog in {"awk", "sed"} and non_flags:
            non_flags = non_flags[1:]  # drop the program or range expression
        for t in non_flags:
            if _looks_like_repo_path(t) and "." in Path(t).name:
                found.append((_normalize_path(t), prog))
    return found


def _unclassified_absolute_paths(command: str,
                                 extra_prefixes: tuple[str, ...] = ()) -> list[str]:
    """Absolute file-looking Bash arguments outside every known repo prefix."""
    found: list[str] = []
    for tokens in _bash_commands(command):
        for raw in tokens[1:]:
            token = raw.rstrip(",;)")
            if (not token.startswith("/") or token.startswith("/dev/")
                    or PI_PATH_GLOB_RE.search(token)
                    or "/" not in token or "." not in Path(token).name):
                continue
            if token.startswith(extra_prefixes) and extra_prefixes:
                continue
            if token.startswith(REPO_ROOT_PREFIXES):
                continue
            found.append(os.path.normpath(token))
    return list(dict.fromkeys(found))


def _unclassified_python_paths(command: str) -> list[str]:
    """File-looking literals in Python snippets are visible, not guessed reads."""
    found = []
    for raw in re.findall(r"(?:Path|open)\s*\(\s*['\"]([^'\"]+)['\"]", command):
        token = raw.strip()
        if ("/" in token and "." in Path(token).name
                and not PI_PATH_GLOB_RE.search(token)):
            found.append(token)
    return list(dict.fromkeys(found))


def compute_readset(path: Path) -> tuple[Counter, dict]:
    """Returns (Counter[normalized_path] -> access count, provenance dict
    normalized_path -> set of tool names that accessed it)."""
    counts: Counter = Counter()
    provenance: dict[str, set] = {}
    for _idx, name, tool_input in iter_tool_uses(path):
        if name == "Read":
            fp = tool_input.get("file_path")
            if fp:
                norm = _normalize_path(fp)
                counts[norm] += 1
                provenance.setdefault(norm, set()).add("Read")
        elif name == "Bash":
            cmd = tool_input.get("command") or ""
            for norm, subtool in extract_bash_paths(cmd):
                counts[norm] += 1
                provenance.setdefault(norm, set()).add(f"Bash:{subtool}")
    return counts, provenance


def cmd_readset(args):
    out = {}
    for path_str in args.files:
        path = Path(path_str)
        counts, provenance = compute_readset(path)
        out[path.name] = dict(
            unique_files=len(counts),
            total_accesses=sum(counts.values()),
            files=[
                dict(path=p, count=c, via=sorted(provenance.get(p, [])))
                for p, c in counts.most_common()
            ],
        )
    if args.json:
        print(json.dumps(out, indent=2))
        return
    for name, d in out.items():
        print(f"=== {name} ===")
        print(f"  unique_files={d['unique_files']}  total_accesses={d['total_accesses']}")
        for row in d["files"][:30]:
            print(f"    {row['count']:>3}x  {row['path']}  [{','.join(row['via'])}]")
        if len(d["files"]) > 30:
            print(f"    ... ({len(d['files']) - 30} more)")
        print()


# --------------------------------------------------------------------------
# overlap
# --------------------------------------------------------------------------

SLICE_HEADER_RE = re.compile(r"^=== (.*?) ===\s*$")
# grabs a path-looking token: has a '/' or a dot-extension, not pure prose
PATH_TOKEN_RE = re.compile(r"([\w][\w./\-]*\.[A-Za-z0-9_]+)")


def parse_readlist(path: Path) -> list[str]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # read-list rows are `<path>[:<a>-<b>]  <kind>  <why>` (two-space columns,
        # pack.py/E-002 format); older one-column lists are plain paths. Keep ONLY
        # the path column and strip a `:a-b` slice suffix — before 2026-08-20 the
        # whole row was kept as a "path", which inflated the pack file-set in the
        # E-006 Task B overlap tables (pack.py `score` is the superseding measure).
        token = line.split("  ")[0].split()[0]
        token = token.split(":", 1)[0] if re.search(r":\d+-\d+$", token) else token
        out.append(token)
    return out


def parse_pack_slice_headers(path: Path, basename_map: dict) -> tuple[set, list]:
    """Returns (resolved_file_set, unresolved_header_lines)."""
    resolved = set()
    unresolved = []
    if not path.exists():
        return resolved, unresolved
    for line in path.read_text().splitlines():
        m = SLICE_HEADER_RE.match(line)
        if not m:
            continue
        header = m.group(1)
        # strip trailing "@<hash>" markers
        header_wo_hash = re.sub(r"\s*@[0-9a-f]{6,}\s*$", "", header)
        tokmatch = PATH_TOKEN_RE.search(header_wo_hash)
        if not tokmatch:
            unresolved.append(line)
            continue
        tok = tokmatch.group(1).rstrip(":,")
        # SLICE headers embed "path:LINE-RANGE" — strip a trailing :digits-digits
        tok = re.sub(r":\d+(-\d+)?$", "", tok)
        if "/" in tok:
            resolved.add(tok)
        else:
            # bare filename — resolve via basename map from read-list.txt
            full = basename_map.get(tok)
            if full:
                resolved.add(full)
            else:
                resolved.add(tok)  # best-effort, unresolved directory
    return resolved, unresolved


def build_pack_fileset(pack_dir: Path) -> dict:
    readlist = parse_readlist(pack_dir / "read-list.txt")
    basename_map = {Path(p).name: p for p in readlist}
    pack_md = pack_dir / "pack.md"
    slice_files, unresolved = parse_pack_slice_headers(pack_md, basename_map)
    fileset = set(readlist) | slice_files
    return dict(fileset=fileset, readlist=set(readlist), slice_files=slice_files,
                unresolved_headers=unresolved)


def classify_extra(path: str, via: list[str]) -> str:
    if GATE_ARTIFACT_RE.search(path):
        return "gate/test artifact"
    if any(v.startswith("Bash:grep") for v in via):
        return "sweep/probe (grep)"
    if any(v.startswith("Bash:") for v in via):
        return "sweep/probe (cat/head/tail/sed)"
    return "sweep/probe (Read)"


def cmd_overlap(args):
    pack = build_pack_fileset(Path(args.pack_dir))
    pack_dir_norm = str(args.pack_dir).rstrip("/")
    meta_files = {f"{pack_dir_norm}/pack.md", f"{pack_dir_norm}/read-list.txt",
                  f"{pack_dir_norm}/pack-delta.md"}
    out = {}
    for path_str in args.files:
        path = Path(path_str)
        counts, provenance = compute_readset(path)
        read_set = set(counts.keys()) - meta_files
        inter = read_set & pack["fileset"]
        extra = read_set - pack["fileset"]
        dead = pack["fileset"] - read_set

        extra_rows = []
        for p in extra:
            via = sorted(provenance.get(p, []))
            extra_rows.append(dict(path=p, count=counts[p], via=via, category=classify_extra(p, via)))
        extra_rows.sort(key=lambda r: -r["count"])

        cat_totals = Counter(r["category"] for r in extra_rows)

        out[path.name] = dict(
            pack_dir=str(args.pack_dir),
            pack_fileset_size=len(pack["fileset"]),
            pack_unresolved_headers=len(pack["unresolved_headers"]),
            meta_pack_doc_reads_excluded=len(set(counts.keys()) & meta_files),
            read_set_size=len(read_set),
            intersection_size=len(inter),
            extra_size=len(extra),
            dead_size=len(dead),
            extra_by_category=dict(cat_totals),
            top_extra=extra_rows[:20],
            dead_weight=sorted(dead)[:40],
        )
    if args.json:
        print(json.dumps(out, indent=2))
        return
    for name, d in out.items():
        print(f"=== {name}  vs pack {d['pack_dir']} ===")
        print(f"  pack_fileset={d['pack_fileset_size']} (unresolved slice headers: {d['pack_unresolved_headers']}, "
              f"meta pack-doc self-reads excluded: {d['meta_pack_doc_reads_excluded']})")
        print(f"  reviewer_read_set={d['read_set_size']}  intersection={d['intersection_size']}  "
              f"read_set\\pack={d['extra_size']}  pack\\read_set(dead weight)={d['dead_size']}")
        print(f"  extra-by-category: {d['extra_by_category']}")
        print("  top read_set\\pack files:")
        for r in d["top_extra"][:15]:
            print(f"    {r['count']:>3}x  {r['path']}  [{r['category']}]")
        print("  dead-weight (pack files reviewer never touched), first 40:")
        for p in d["dead_weight"]:
            print(f"    {p}")
        print()


# --------------------------------------------------------------------------
# boundaries (E-008) — coherent checkpoint-boundary detection from CONTENT
# --------------------------------------------------------------------------

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SEARCH_PROGS = {"grep", "rg", "ag", "find", "ls", "cat", "head", "tail", "sed", "awk", "wc"}

# Bash-mediated edits: this repo's agents write files far more often through
# Bash (heredoc redirect, `sed -i`, a python heredoc calling write_text) than
# through the Edit/Write tools — the P110 implementer made 333 Bash calls and
# only 5 Write calls — so edit-cluster detection MUST cover them or it sees
# almost no clusters on exactly the runs that matter most.
HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
PY_WRITE_RE = re.compile(r"write_text\s*\(|open\s*\([^)]*['\"][wa]\+?['\"]")
PY_PATH_RE = re.compile(r"Path\s*\(\s*['\"]([^'\"]+)['\"]\s*\)|open\s*\(\s*['\"]([^'\"]+)['\"]")

GATE_CMD_RE = re.compile(r"testing-exec\.sh|schema-gate\.sh|\bpytest\b")
COMMIT_CMD_RE = re.compile(r"\bgit\s+commit\b")
LOGREPORT_RE = re.compile(r"(LOG|REPORT)\.md$", re.IGNORECASE)

# result-text limits: transcripts are multi-MB, so only a bounded window of
# each tool_result is ever held (head+tail), enough for a pass/fail verdict.
RESULT_HEAD = 4000
RESULT_TAIL = 2000

BOUNDARY_KINDS = ("gate_green", "gate_red", "gate_unknown", "commit",
                  "edit_cluster_end", "log_report_write")


@dataclass
class Boundary:
    call_idx: int
    kind: str
    detail: str


def iter_tool_uses_full(path: Path):
    """Yield indexed tool-use metadata with load_calls' exact filter."""
    yield from _iter_tool_uses_full_records(path)


def _tool_result_lengths(path: Path) -> dict[str, int]:
    """tool_use_id -> character length of its result, WITHOUT retaining the
    body (measure-then-discard, same discipline as load_tool_results)."""
    out: dict[str, int] = {}
    with open(path, "r", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("type") != "user":
                continue
            content = (obj.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not (isinstance(block, dict) and block.get("type") == "tool_result"):
                    continue
                raw = block.get("content")
                if isinstance(raw, list):
                    n = sum(len(b.get("text", "")) for b in raw
                            if isinstance(b, dict) and b.get("type") == "text")
                else:
                    n = len(str(raw or ""))
                tid = block.get("tool_use_id")
                if tid:
                    out[tid] = out.get(tid, 0) + n
    return out


_MUTATING_TOOLS = {"Edit", "Write", "NotebookEdit"}
_ORIENT_TOOLS = {"Read", "Grep", "Glob", "Bash"}


def compute_orientation(path: Path) -> dict:
    """Measure tool-result text before the first recognized file mutation.

    Native writes and recognized Bash-mediated writes end the measured
    interval. Bash detection is heuristic; the returned metadata lets the
    printer state that limitation instead of claiming an unbounded stream was
    all orientation. Result bodies are measured and discarded."""
    lengths = _tool_result_lengths(path)
    reads: list[dict] = []      # ordered per-call orientation events
    per_file: dict[str, dict] = {}
    boundary_idx = None
    total_before_boundary = 0
    total_chars = 0
    boundary_kind = None
    boundary_target = None
    mutating_bash_indices: list[int] = []
    bash_calls_before_boundary = 0
    unclassified_paths: list[str] = []
    unclassified_calls: set[int] = set()
    for idx, tid, name, tin in iter_tool_uses_full(path):
        if name not in _ORIENT_TOOLS and name not in _MUTATING_TOOLS:
            continue
        if name == "Bash":
            cmd = tin.get("command") or ""
            targets = _bash_mutation_targets(cmd)
            if targets:
                mutating_bash_indices.append(idx)
                if boundary_idx is None:
                    boundary_idx = idx
                    boundary_kind = "bash_write"
                    boundary_target = targets[0]
            elif boundary_idx is None:
                bash_calls_before_boundary += 1
        elif name in _MUTATING_TOOLS and boundary_idx is None:
            boundary_idx = idx
            boundary_kind = "native_write"
            boundary_target = tin.get("file_path") or tin.get("notebook_path") or ""
        if boundary_idx is not None and idx >= boundary_idx:
            continue
        total_before_boundary += 1
        chars = lengths.get(tid, 0)
        total_chars += chars
        if name == "Read":
            fp = _normalize_path(tin.get("file_path") or "?")
            sliced = ("offset" in tin) or ("limit" in tin)
            reads.append(dict(idx=idx, tool="Read", path=fp,
                               kind="slice" if sliced else "full", chars=chars))
            d = per_file.setdefault(fp, dict(count=0, chars=0, kind="full", first_idx=idx))
            d["count"] += 1
            d["chars"] += chars
            if sliced and d["kind"] == "full" and d["count"] > 1:
                pass  # a later full read still wins; first-read kind is informative enough
            elif not sliced:
                d["kind"] = "full"
            elif d["count"] == 1:
                d["kind"] = "slice"
        elif name == "Grep":
            reads.append(dict(idx=idx, tool="Grep", path=tin.get("path", "."),
                               kind=tin.get("pattern", ""), chars=chars))
        elif name == "Glob":
            reads.append(dict(idx=idx, tool="Glob", path=tin.get("pattern", ""),
                               kind=None, chars=chars))
        elif name == "Bash":
            cmd = tin.get("command") or ""
            bpaths = extract_bash_paths(cmd)
            absolute_unknown = _unclassified_absolute_paths(cmd)
            python_unknown = _unclassified_python_paths(cmd)
            if absolute_unknown or python_unknown:
                unclassified_paths.extend(absolute_unknown + python_unknown)
                unclassified_calls.add(idx)
            if bpaths:
                for pos, (p, subtool) in enumerate(bpaths):
                    fp = _normalize_path(p)
                    reads.append(dict(idx=idx, tool=f"Bash:{subtool}", path=fp,
                                       kind=None, chars=chars if pos == 0 else 0))
                    d = per_file.setdefault(fp, dict(count=0, chars=0, kind="cmd", first_idx=idx))
                    d["count"] += 1
                    d["chars"] += chars if pos == 0 else 0
            else:
                reads.append(dict(idx=idx, tool="Bash", path=cmd[:80],
                                   kind=None, chars=chars))
    return dict(
        boundary_idx=boundary_idx,
        boundary_kind=boundary_kind,
        boundary_target=boundary_target,
        orientation_calls=total_before_boundary,
        total_chars=total_chars,
        total_tokens=total_chars // 4,
        events=reads,
        per_file=per_file,
        mutating_bash_calls=len(mutating_bash_indices),
        first_mutating_bash_call=(mutating_bash_indices[0]
                                  if mutating_bash_indices else None),
        bash_calls_before_boundary=bash_calls_before_boundary,
        unclassified_paths=list(dict.fromkeys(unclassified_paths)),
        unclassified_calls=len(unclassified_calls),
    )


# --------------------------------------------------------------------------
# orient-pi -- the same boundary questions, asked of a pi run stream
# --------------------------------------------------------------------------

PI_MUTATING_TOOLS = {"edit", "write"}
PI_RESULT_TOOLS = {"read", "grep", "find", "ls"}
PI_LINE_PEEK = 16
PI_RUN_STREAM_VERSION = 3
PI_RUN_ONLY_TYPES = frozenset({
    "agent_start", "turn_start", "message_start", "message_update", "message_end",
    "tool_execution_start", "tool_execution_update", "tool_execution_end",
    "turn_end", "agent_end", "agent_settled",
})
# Keep this inventory in step with session_extract/adapters/pi.py. The metric
# only needs the record type vocabulary, not that adapter's rendered events.
PI_KNOWN_RECORD_TYPES = frozenset({
    "session", "agent_start", "agent_before_settle", "agent_end", "agent_settled",
    "auto_retry_end", "auto_retry_start", "branch_summary", "bash_execution_update",
    "compaction", "compaction_end", "compaction_start", "context_edit", "custom",
    "custom_message", "entry_appended", "label", "message", "message_end",
    "message_start", "message_update", "model_change", "model_select",
    "queue_update", "session_before_compact", "session_before_tree", "session_compact",
    "session_compact_failed", "session_info", "session_info_changed", "session_shutdown",
    "session_start", "session_tree", "summarization_retry_attempt_start",
    "summarization_retry_finished", "summarization_retry_scheduled", "thinking_level_change",
    "thinking_level_changed", "thinking_level_select", "tool_execution_end",
    "tool_execution_start", "tool_execution_update", "turn_end", "turn_start", "usage",
})


# --------------------------------------------------------------------------
# pressure (AGC-16) — how full is the window, and is this a good place to compact
# --------------------------------------------------------------------------

# A compaction trigger is set in ABSOLUTE tokens (`context-policy.json`: soft
# 220000, hard 252000, controller force 300000) while the ceiling it is measured
# AGAINST lives in the harness's own settings. Two files carry one, and they
# disagreed on 2026-12-15: `~/.claude/settings.json` top-level 800000 with
# `modelSettings.deepseek-v4.1-flash-eco-1214.autoCompactWindow` 300000, and
# `~/.config/claude-od/settings.json` top-level 300000 with no modelSettings. A
# fill number reported without the ceiling in force, and without WHICH file
# supplied it, is the estate's recurring defect -- a number measured against a
# denominator nobody checked. Hence every pressure row carries `window` plus
# `window_source` naming the file and the key.
#
# `autoCompactWindow` may hold the STRING "auto" (10 of 11 modelSettings entries
# here do): Claude Code reads that as "use the model's real window", which is NOT
# a figure this tool can establish. Reporting it as a default would be the same
# error in a new costume, so it is refused and the row says `unknown`.
WINDOW_SETTINGS_PATHS = ("~/.claude/settings.json", "~/.config/claude-od/settings.json")

# How much of the transcript to consider "filling now" for the rate estimate. Too
# few calls makes the slope noise; too many hides a recent step change.
PRESSURE_RATE_CALLS = 20


def _window_value(raw) -> int | None:
    """A usable autoCompactWindow figure, or None. A bool and a string -- including
    the literal "auto" -- are NOT figures."""
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    return None


def _has_usage(call: Call) -> bool:
    """True unless all four usage buckets are zero (an absent request row)."""
    return any((call.input_tokens, call.cache_read, call.cache_creation, call.output_tokens))


def _positive_window_arg(value: str) -> int:
    """argparse type for a real, positive caller-established token ceiling."""
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("window must be a positive integer") from error
    if parsed <= 0:
        raise argparse.ArgumentTypeError("window must be a positive integer")
    return parsed


def window_for_model(model: str | None, settings_paths=None,
                     home: str | Path | None = None) -> tuple[int | None, str]:
    """(window, source) for a transcript's model, or (None, "unknown").

    Tries each settings file's ``modelSettings.<model>.autoCompactWindow`` -- by
    the written name first, then without its ``[context]`` suffix and without a
    trailing ``-YYYYMMDD`` stamp -- then the file's top-level ``autoCompactWindow``.
    ``source`` names the FILE and KEY that supplied the figure, because "300000"
    from the operator's global settings and "300000" from a launcher override
    are not the same claim, and a later disagreement is only diagnosable if the
    provenance was recorded when it was read.

    An absent, unreadable or malformed file is skipped. A matching model-specific
    or top-level "auto" explicitly delegates the window to the harness, so the
    result is ``(None, "unknown")`` rather than a top-level/lower-priority fallback.
    A miss everywhere is also ``(None, "unknown")``. Never a default.

    TWO DENOMINATORS MUST AGREE, NOT MERELY BE FOUND. ``WINDOW_SETTINGS_PATHS``
    lists two files whose top-level figures disagree on this estate (800000 in
    ``~/.claude/settings.json``, 300000 in ``~/.config/claude-od/settings.json``),
    and the transcript does NOT record which one the session ran under (measured
    2026-12-15: the live process ran ``claude --settings ~/.config/claude-od/…``
    while ``CLAUDE_CONFIG_DIR`` was unset and no record carries the path). So a
    search that stops at the FIRST file with a figure reports a ceiling that may
    simply not be the one in force -- 80,000 fill reads as 10% of 800,000 when its
    real ceiling was 300,000, i.e. 26.7%. Such a number is exactly the
    "denominator nobody checked" this tool exists to refuse. (Review finding 1,
    AGC-16 series review 2026-12-15.)

    The rule that follows: figures from MORE THAN ONE file that DISAGREE are not
    a result. ``(None, "unknown")`` is returned and the source says which files
    disagreed, because a caller can then supply ``--settings`` and get a real
    answer. Agreement (or a single file carrying a figure) is a result, and the
    source names it.
    """
    # Resolved HERE rather than as a default argument, which binds once at import:
    # a witness that wants a fixture tree instead of this host's real settings has
    # to be able to redirect the search, and a call-time read is what makes that
    # seam real rather than decorative.
    if settings_paths is None:
        settings_paths = WINDOW_SETTINGS_PATHS
    base = Path(home) if home is not None else Path.home()
    names = []
    if model:
        bare = re.sub(r"\[[^\]]*\]$", "", model)
        names = [model, bare, re.sub(r"-\d{8}$", "", bare)]
    # A MISSING MODEL is not grounds to use a top-level figure: a per-model setting
    # anywhere would then be silently overridden by a global default that the
    # session may never have had in force (review finding 2). The model is recorded
    # in every usage record this tool reads, so its absence means the transcript is
    # not one this verb can answer for.
    if not names:
        # "No model FOUND", not "names no model": a usage record can lack a
        # model field, so its absence is evidence about what this tool could read,
        # not proof about what the transcript contains. (Paired fix-review.)
        return None, "unknown (no model found in the transcript)"
    agreed: tuple[int, str] | None = None
    disagreed: list[str] = []
    for settings in settings_paths:
        # A leading `~/` resolves under `base`, which IS `Path.home()` in
        # production and a fixture tree in a witness. An absolute path means what
        # it says either way.
        text = str(settings)
        path = base / text[2:] if text.startswith("~/") else Path(text).expanduser()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            continue
        if not isinstance(data, dict):
            continue
        # THE MOST SPECIFIC ENTRY IN THIS FILE DECIDES THIS FILE. "auto" wins over
        # a figure on a later spelling, because `auto` delegates to the harness and
        # a different spelling's number is not the ceiling in force for this model
        # -- but a FIGURE-LESS entry says nothing, so the search continues to the
        # next spelling (this is the branch the coverage lane named: an entry that
        # names the model without an autoCompactWindow key must not stop the loop).
        figure: tuple[int, str] | None = None
        auto_seen = False
        per_model = data.get("modelSettings")
        if isinstance(per_model, dict):
            for name in names:
                entry = per_model.get(name)
                if not isinstance(entry, dict):
                    continue
                raw = entry.get("autoCompactWindow")
                value = _window_value(raw)
                if value is not None:
                    figure = (value, f"{path}:modelSettings.{name}.autoCompactWindow")
                    break
                if raw == "auto":
                    auto_seen = True
                    break
        if auto_seen:
            return None, "unknown"
        if figure is None:
            raw = data.get("autoCompactWindow")
            value = _window_value(raw)
            if value is not None:
                figure = (value, f"{path}:autoCompactWindow")
            elif raw == "auto":
                return None, "unknown"
        if figure is None:
            continue
        value, source = figure
        if agreed is None:
            agreed = figure
        elif agreed[0] != value:
            # Two files, two ceilings. Neither can be shown to be the one in force.
            disagreed = [agreed[1], source]
            break
    if disagreed:
        return None, "unknown (settings disagree: " + ", ".join(disagreed) + ")"
    if agreed is not None:
        return agreed
    return None, "unknown"


def _transcript_model(path: Path) -> str | None:
    """The model named by the transcript's own usage records, newest seen.

    ``iter_jsonl_records`` yields ``(line_index, record)`` PAIRS; unpacking it as
    records alone silently finds no model, and the lookup then falls through to
    the top-level ``autoCompactWindow`` -- the wrong denominator rather than an
    unknown one, which is why this is pinned by a witness on a real shape.
    """
    from nyxloom.session_extract.usage_records import claude_usage_record

    model = None
    marker = str(path)
    for _index, record in iter_jsonl_records(path):
        usage = claude_usage_record(record, marker=marker)
        if (usage is not None and usage.usage_payload_observed
                and usage.model):
            model = usage.model
    return model


def growth_rate(calls: list[Call]) -> dict:
    """(tokens per call, call index, basis) for the run's RECENT growth.

    Two choices matter and both are forced by the data rather than by taste:

    1. Calls whose ENTIRE usage is zero are excluded. Measured on this session's
       own transcript 2026-12-15: 527 of 4500 calls carry ``context == 0``, and
       every one of them is also zero in ``output_tokens`` -- they are not empty
       requests, they are usage blocks absent from the record. Including them
       makes the growth series DIVE to zero at a percentile point and turns a
       fill rate into nonsense (the 25 %-of-calls row of that very run reads 0
       tokens while the 10 % row reads 237,035).
    2. The slope is measured over the LAST ``PRESSURE_RATE_CALLS`` kept calls,
       not over the whole run, because a long session's average growth says
       nothing about what the next few calls will cost.

    ``basis`` names how many calls the slope used, so a caller can tell a
    measured rate from a two-point guess.

    3. A fill that DROPS is a compaction (or a context edit), not a negative
       growth rate. Measured on the same transcript: idx 4491 reads 203,429 and
       idx 4494 reads 49,342 -- the session's own `/compact`, minutes before this
       tool was run. Left in, it drags the slope to -5,408 tok/call, and a
       controller told "you are shrinking" never compacts. The rate is therefore
       measured over the current FILLING SEGMENT only: the calls from the newest
       reset onward, where a reset is any step that drops the fill by more than
       half. When that segment is too short to slope, tokens_per_call is None and
       ``since_reset`` says why rather than reporting a post-compaction ramp as
       the session's growth.
    """
    all_calls = calls
    kept = [c for c in calls if _has_usage(c)]
    reset_idx = None
    for i in range(1, len(kept)):
        if kept[i].context < kept[i - 1].context / 2:
            reset_idx = i
    segment = kept[reset_idx:] if reset_idx is not None else kept
    basis = {"kept": len(kept), "skipped": len(all_calls) - len(kept),
             "segment": len(segment), "since_reset": reset_idx is not None}
    if len(segment) < 2:
        return {"tokens_per_call": None, "from_idx": None, "to_idx": None,
                "basis": basis}
    tail = segment[-PRESSURE_RATE_CALLS:]
    first, last = tail[0], tail[-1]
    span = last.idx - first.idx
    rate = (last.context - first.context) / span
    return {
        "tokens_per_call": round(rate, 1),
        "from_idx": first.idx,
        "to_idx": last.idx,
        "basis": basis,
    }


def pressure_row(path: Path, window: int | None = None, source: str = "",
                 all_boundaries: bool = False, settings_paths=None) -> dict:
    """One transcript's compaction pressure: fill, ceiling, headroom, rate, boundaries.

    ``fill`` is the numerator -- ``Call.context``, i.e. input plus cache read plus
    cache creation, the tokens actually re-sent -- and ``window`` is the
    denominator actually in force. When the denominator cannot be established
    ``window`` is None and every derived ratio is None too: an unknown fill
    PERCENTAGE is the honest answer, and 0 % or some default would read as
    "room to spare" in exactly the case where a session may be about to compact.
    """
    if window is not None:
        if _window_value(window) is None:
            raise ValueError("window must be a positive integer")
        if not source.strip():
            raise ValueError("window-source is required with window")
    calls = load_calls(path)
    shape = _pi_stream_header(path)["shape"]
    kept = [c for c in calls if _has_usage(c)]
    fill = kept[-1].context if kept else None

    if window is None:
        detected, detected_source = window_for_model(_transcript_model(path),
                                                     settings_paths=settings_paths)
        window, source = detected, detected_source

    headroom = None
    percent = None
    if window is not None and fill is not None:
        headroom = window - fill
        percent = round(100 * fill / window, 1)

    rate = growth_rate(calls)

    bounds = []
    boundary_error = ""
    try:
        bounds = detect_boundaries(path)
    except Exception as error:
        # A scanner that could not run has NOT found "no boundary ahead" -- the
        # two look identical to a caller and mean opposite things. The row says
        # which happened.
        bounds, boundary_error = [], str(error) or type(error).__name__
    near = "UNKNOWN" if boundary_error else None
    if kept and bounds:
        rows = [b for b in sorted(bounds, key=lambda b: b.call_idx)
                if b.call_idx >= kept[-1].idx]
        if all_boundaries:
            near = [{"call_idx": b.call_idx, "kind": b.kind, "detail": b.detail}
                    for b in rows[:10]]
        elif rows:
            near = {"call_idx": rows[0].call_idx, "kind": rows[0].kind,
                    "detail": rows[0].detail, "calls_ahead": rows[0].call_idx - kept[-1].idx}

    return {
        "calls": len(calls),
        "kept_calls": len(kept),
        "shape": shape,
        "fill": fill,
        "window": window,
        "window_source": source or "unknown",
        "headroom": headroom,
        "percent": percent,
        "growth": rate,
        "next_boundary": near,
        "boundary_error": boundary_error,
    }


def cmd_pressure(args) -> None:
    out = {}
    # One entry per file that could not be read, so the run can REPORT them and
    # set an exit status without losing the files that did read.
    failures: list[str] = []
    settings_paths = (WINDOW_SETTINGS_PATHS if getattr(args, "settings", None) is None
                      else args.settings)
    for path_str in args.files:
        path = Path(path_str)
        # An UNREADABLE transcript is a fact about THAT FILE, not the end of the
        # report (series review, non-blocking finding): `pressure` takes several
        # files, and one bad path used to end the run with a traceback, losing
        # every file after it. Each file now answers for itself.
        #
        # The paired fix-review CORRECTED a claim I made here: I wrote that the
        # old path "exited 0", and it did not -- an uncaught OSError exits 1.
        # My 0 came from reading `$?` AFTER A PIPE (the pipe's status was `tail`'s),
        # which is the L4 measurement mistake. Measured unpiped, it is 1. So the
        # exit code is NOT what this fix improves (1 -> 2 is not a regression
        # repair); what it improves is that the REMAINING files are still
        # reported, and that the count goes to stderr.
        try:
            row = pressure_row(path, args.window, getattr(args, "window_source", "") or "",
                               args.boundaries, settings_paths=settings_paths)
        except (OSError, ValueError, UnicodeError) as error:
            failures.append(f"{path.name}: {error}")
            row = None
        if args.json:
            out[path.name] = row if row is not None else {"error": failures[-1]}
            continue
        print(f"=== {path.name} ===")
        if row is None:
            print(f"  UNREADABLE: {failures[-1]}")
            continue
        # A transcript with NO usage-bearing call has no fill to format, so this
        # guard must stay ABOVE the window branch: with `fill=None` the UNKNOWN
        # branch below formats None with `:,` and raises TypeError. (It is also
        # the branch an empty fixture takes, which is why the tests caught it.)
        if row["fill"] is None:
            print("  (no assistant/usage lines found)")
            continue
        window = row["window"]
        if window is None:
            print(f"  fill={row['fill']:,} tok  window=UNKNOWN  headroom=UNKNOWN  fill%=UNKNOWN")
            print(f"  window source: {row['window_source']}")
            print("  (no settings file names a usable autoCompactWindow for this model; "
                  "a percentage would be a number measured against a denominator nobody checked)")
        else:
            print(f"  fill={row['fill']:,} tok of {window:,} "
                  f"({row['percent']}%, headroom {row['headroom']:,})")
            print(f"  window source: {row['window_source']}")
        g = row["growth"]
        note = (f"kept {g['basis']['kept']}, skipped {g['basis']['skipped']} with no usage"
                + (", measured since the last compaction" if g["basis"]["since_reset"] else ""))
        if g.get("tokens_per_call") is None:
            reason = ("too few calls since the last compaction" if g["basis"]["since_reset"]
                      else "too few usable calls to measure a slope")
            print(f"  growth: UNKNOWN ({reason}; {note})")
        else:
            print(f"  growth: {g['tokens_per_call']:+,} tok/call over calls "
                  f"{g['from_idx']}..{g['to_idx']} ({note})")
            if (window is not None and row["headroom"] > 0
                    and g["tokens_per_call"] > 0):
                left = row["headroom"] / g["tokens_per_call"]
                print(f"  calls-to-ceiling at that rate: {left:.0f}")
        b = row["next_boundary"]
        if row["boundary_error"]:
            print(f"  next boundary: UNKNOWN — the scanner could not run "
                  f"({row['boundary_error']}); this is not the same as 'none'")
        elif isinstance(b, list):
            print(f"  boundaries ahead: {len(b)}")
            for r in b:
                print(f"    call {r['call_idx']:>6}  {r['kind']:<17} {r['detail'][:50]}")
        elif b:
            print(f"  next boundary: call {b['call_idx']} ({b['calls_ahead']} ahead) "
                  f"{b['kind']} — {str(b['detail'])[:50]}")
        else:
            print("  next boundary: none detected ahead")
        print()
    if args.json:
        print(json.dumps(out, indent=2))
    if failures:
        # A non-zero exit is the ONLY way a scripted caller learns that a file it
        # named was not answered for; printing each failure and exiting 0 is the
        # defect. stdout already carries the per-file rows, so this goes to stderr.
        print(f"pressure: {len(failures)} of {len(args.files)} transcript(s) unreadable",
              file=sys.stderr)
        raise SystemExit(2)


def _pi_stream_header(path: Path) -> dict:
    """Inspect only the head needed to distinguish a pi run from stored data."""
    session = None
    run_marker = False
    claude_marker = False
    try:
        with open(path, "r", errors="replace") as f:
            for _ in range(PI_LINE_PEEK):
                line = f.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                typ = obj.get("type")
                if not isinstance(typ, str):
                    continue
                if typ == "session" and session is None:
                    session = obj
                if typ in PI_RUN_ONLY_TYPES:
                    run_marker = True
                if typ in {"assistant", "user"} and isinstance(obj.get("message"), dict):
                    claude_marker = True
    except OSError:
        return {"shape": "unreadable", "version": None, "cwd": ""}
    if run_marker:
        return {"shape": "run", "version": session.get("version") if session else None,
                "cwd": str(session.get("cwd") or "") if session else ""}
    if session is not None:
        return {"shape": "stored", "version": session.get("version"),
                "cwd": str(session.get("cwd") or "")}
    if claude_marker:
        return {"shape": "claude", "version": None, "cwd": ""}
    return {"shape": "other", "version": None, "cwd": ""}


def is_pi_stream(path: Path) -> bool:
    """True only for a pi run stream, never a stored pi session or a quote."""
    return _pi_stream_header(path)["shape"] == "run"


def _pi_result_chars(obj: dict) -> int | None:
    """Character length of a `tool_execution_end` result's text, measured and
    discarded -- the result body is never retained. ``None`` means the result
    shape is not one this reader can measure."""
    result = obj.get("result")
    if not isinstance(result, dict):
        return None
    content = result.get("content")
    if isinstance(content, list):
        chars = 0
        for block in content:
            if not isinstance(block, dict) or not isinstance(block.get("type"), str):
                return None
            if block["type"] == "text":
                if not isinstance(block.get("text"), str):
                    return None
                chars += len(block["text"])
        return chars
    if isinstance(content, str):
        return len(content)
    return None


def _pi_bash_paths(command: str, extra_prefixes: tuple[str, ...] = (),
                   ) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Return classified ``(path, subtool, kind)`` and unclassified file paths.

    This is pi-specific because a run stream supplies its cwd and Bash commands
    commonly ``cd`` before reading relative paths. Each shell segment is parsed
    separately, so a sed range on one file does not label a later ``cat`` as a
    slice. Absolute paths outside the stream cwd and the known repository roots
    remain visible in ``unclassified`` instead of disappearing from the report.
    """
    classified: list[tuple[str, str, str]] = []
    unclassified: list[str] = []
    root = next((p.rstrip("/") for p in extra_prefixes if p), "")
    current_dir = root

    def normalize_candidate(token: str) -> tuple[str | None, str | None]:
        token = _strip_shell_closing_punctuation(token)
        if not token or token.startswith("-") or PI_PATH_GLOB_RE.search(token):
            return None, None
        basename = Path(token).name
        if "." not in basename or basename in {".", ".."}:
            return None, None
        if "/" not in token and not current_dir:
            return None, token
        if token.startswith("/"):
            absolute = token
        elif current_dir:
            absolute = os.path.join(current_dir, token)
        else:
            # With no run cwd, only the explicit repository roots are safe to
            # classify; an arbitrary relative path has no known base directory.
            if _looks_like_repo_path(token):
                return _normalize_path(token), None
            return None, token
        absolute = os.path.normpath(absolute)
        if root and (absolute == root or absolute.startswith(root + "/")):
            return _normalize_path(absolute, (root + "/",)), None
        for prefix in REPO_ROOT_PREFIXES:
            if absolute.startswith(prefix):
                return _normalize_path(absolute), None
        return None, absolute

    for tokens in _bash_commands(command):
        prog = Path(tokens[0]).name
        rest = tokens[1:]
        if prog == "cd":
            target = next((t for t in rest if not t.startswith("-")), "")
            if not target or target in {"~", "-"} or "$" in target:
                current_dir = ""
            else:
                current_dir = os.path.normpath(
                    target if target.startswith("/") else os.path.join(current_dir, target)
                )
            continue
        if prog not in BASH_FILE_TOOLS:
            continue
        non_flags = [t for t in rest if not t.startswith("-")]
        if prog == "grep" and non_flags:
            non_flags = non_flags[1:]
        if prog in {"awk", "sed"} and non_flags:
            # The first non-flag argument is the program/range expression.
            non_flags = non_flags[1:]
        kind = "full"
        if prog == "sed" and any(t == "-n" or t.startswith("-n") or t == "--quiet"
                                 for t in rest):
            kind = "slice"
        elif prog == "awk" and any("NR" in t or "FNR" in t for t in rest[:1]):
            kind = "slice"
        for token in non_flags:
            path, outside = normalize_candidate(token)
            if path:
                classified.append((path, prog, kind))
            elif outside:
                unclassified.append(outside)
    return classified, list(dict.fromkeys(unclassified))


def _bash_mutation_targets(command: str) -> list[str]:
    """Recognize common Bash-mediated file and repository mutations.

    ``extract_bash_writes`` classifies redirects, Perl/sed in-place edits,
    ``tee``, ``cp``/``mv`` and Python write calls as file paths. This broader
    boundary scan also retains extensionless and glob targets for common shell
    mutators and recognizes Git worktree mutations. It remains a heuristic;
    arbitrary programs can write in ways a command-line scan cannot see, so
    callers are told when Bash calls are in the measured interval.
    """
    stripped = strip_heredoc_bodies(command)
    redirect_targets = _bash_redirect_targets(stripped)
    commands = _bash_commands(stripped)
    # The path extractor handles redirects and Python write calls here. The
    # writer-command loop below keeps glob/extensionless targets and performs
    # the Perl/sed option parse once for this scan.
    targets = _extract_bash_writes(command, redirect_targets, [])
    targets.extend(_normalize_path(target) for target in redirect_targets)
    for tokens in commands:
        prog = Path(tokens[0]).name
        rest = tokens[1:]
        non_flags = [
            _strip_shell_closing_punctuation(t) for t in rest if not t.startswith("-")
        ]
        if prog in {"perl", "sed"}:
            in_place, operands = _parse_in_place_options(rest, prog)
            for token in operands if in_place else []:
                if not token.startswith("/dev/"):
                    targets.append(_normalize_path(token))
        elif prog == "tee":
            for token in non_flags:
                if token and not token.startswith("/dev/"):
                    targets.append(_normalize_path(token))
        elif prog in {"cp", "mv", "install"} and len(non_flags) >= 2:
            target = non_flags[-1]
            if not target.startswith("/dev/"):
                targets.append(_normalize_path(target))
        elif prog == "git" and _git_subcommand(rest) in {
            "apply", "checkout", "cherry-pick", "commit", "merge", "rebase",
            "reset", "restore", "revert", "stash",
        }:
            targets.append("<git worktree>")
        elif prog in {"rm", "touch", "truncate", "mkdir", "rmdir", "chmod"}:
            for token in non_flags:
                if token and not token.startswith("/dev/"):
                    targets.append(_normalize_path(token))
    return list(dict.fromkeys(targets))


def _parse_in_place_options(tokens: list[str], program: str) -> tuple[bool, list[str]]:
    """Return a recognized in-place flag and only its file input operands.

    This deliberately parses just the Perl and sed option grammars used by
    shell-write detection. Unknown switches make the result conservative:
    callers do not claim a write based on an ambiguous command line.
    """
    if program not in {"perl", "sed"}:
        return False, []

    operands: list[str] = []
    has_in_place = False
    explicit_perl_code = False
    explicit_sed_script = False
    index = 0

    if program == "perl":
        no_value = {
            "a", "c", "f", "g", "h", "n", "p", "P", "s", "S",
            "t", "T", "u", "U", "v", "w", "W", "X",
        }
        # -I, -M and -m accept a separate value. -F has an optional attached
        # pattern; a bare -F does not consume the next argv element.
        required_value = set("IMm")
        while index < len(tokens):
            token = tokens[index]
            token_index = index
            if token == "--":
                rest = tokens[index + 1:]
                if not explicit_perl_code:
                    rest = rest[1:]
                operands.extend(rest)
                break
            if token == "-" or not token.startswith("-"):
                rest = tokens[index:]
                if not explicit_perl_code:
                    rest = rest[1:]
                operands.extend(rest)
                break
            if token.startswith("--"):
                return False, []

            letters = token[1:]
            option_index = 0
            while option_index < len(letters):
                option = letters[option_index]
                if option == "i":
                    has_in_place = True
                    # The rest of this token is the optional backup suffix.
                    option_index = len(letters)
                    break
                if option in {"e", "E"}:
                    explicit_perl_code = True
                    if option_index + 1 < len(letters):
                        # Attached code occupies the rest of this argv token;
                        # later argv tokens are still parsed as interpreter
                        # switches until Perl reaches its first non-option.
                        option_index = len(letters)
                        break
                    if index + 1 >= len(tokens):
                        return False, []
                    index += 2
                    break
                if option in required_value:
                    if option_index + 1 < len(letters):
                        index += 1
                    elif index + 1 < len(tokens):
                        index += 2
                    else:
                        return False, []
                    break
                if option == "F":
                    # Perl's -Fpattern is attached; it does not take a second
                    # argv element. A bare -F uses the documented default.
                    option_index = len(letters)
                    break
                if option == "l":
                    while (option_index + 1 < len(letters)
                           and letters[option_index + 1] in "01234567"):
                        option_index += 1
                    option_index += 1
                    continue
                if option == "0":
                    next_index = option_index + 1
                    if next_index < len(letters) and letters[next_index] == "x":
                        next_index += 1
                        digits_start = next_index
                        while (next_index < len(letters)
                               and letters[next_index] in "0123456789abcdefABCDEF"):
                            next_index += 1
                        if next_index == digits_start:
                            return False, []
                    else:
                        while next_index < len(letters) and letters[next_index] in "01234567":
                            next_index += 1
                    option_index = next_index
                    continue
                if option == "d":
                    next_index = option_index + 1
                    if next_index < len(letters) and letters[next_index] in ":=":
                        option_index = len(letters)
                        break
                    if (
                        next_index < len(letters)
                        and letters[next_index] == "t"
                        and (
                            next_index + 1 == len(letters)
                            or not (
                                letters[next_index + 1].isalnum()
                                or letters[next_index + 1] == "_"
                            )
                        )
                    ):
                        option_index = next_index + 1
                        continue
                    option_index += 1
                    continue
                if option in "CDx":
                    # Optional attached arguments consume the rest of this
                    # token. Without one, parsing resumes at the next argv.
                    option_index = len(letters)
                    break
                if option in {"V", "h"}:
                    # These switches exit without running a program.
                    return False, []
                if option not in no_value:
                    return False, []
                option_index += 1
            else:
                index += 1
                continue
            if index == token_index:
                index += 1
        cleaned = [
            _strip_shell_closing_punctuation(value)
            for value in operands
            if value and value != "-"
        ]
        return has_in_place, cleaned

    no_value = set("bEnrsuz")
    required_value = set("efl")
    positionals: list[str] = []
    while index < len(tokens):
        token = tokens[index]
        token_index = index
        if token == "--":
            positionals.extend(tokens[index + 1:])
            break
        if token == "-" or not token.startswith("-"):
            positionals.append(token)
            index += 1
            continue
        if token.startswith("--"):
            if token == "--in-place" or token.startswith("--in-place="):
                has_in_place = True
                index += 1
                continue
            name, has_value, _value = token.partition("=")
            if name in {"--expression", "--file"}:
                explicit_sed_script = True
                if not has_value:
                    if index + 1 >= len(tokens):
                        return False, []
                    index += 2
                else:
                    index += 1
                continue
            if name == "--line-length":
                if not has_value:
                    if index + 1 >= len(tokens):
                        return False, []
                    index += 2
                else:
                    index += 1
                continue
            if not has_value and name in {
                "--binary", "--debug", "--follow-symlinks", "--help",
                "--null-data", "--posix", "--quiet", "--regexp-extended",
                "--sandbox", "--separate", "--silent", "--unbuffered",
                "--version",
            }:
                index += 1
                continue
            return False, []

        letters = token[1:]
        option_index = 0
        while option_index < len(letters):
            option = letters[option_index]
            if option == "i":
                has_in_place = True
                # GNU sed accepts an attached optional backup suffix.
                option_index = len(letters)
                break
            if option in required_value:
                if option in {"e", "f"}:
                    explicit_sed_script = True
                if option_index + 1 < len(letters):
                    index += 1
                elif index + 1 < len(tokens):
                    index += 2
                else:
                    return False, []
                break
            if option not in no_value:
                return False, []
            option_index += 1
        else:
            index += 1
            continue
        if index == token_index:
            index += 1

    if not explicit_sed_script and positionals:
        positionals = positionals[1:]  # first positional operand is the script
    operands.extend(positionals)
    cleaned = [
        _strip_shell_closing_punctuation(value)
        for value in operands
        if value and value != "-"
    ]
    return has_in_place, cleaned


def _git_subcommand(tokens: list[str]) -> str | None:
    """Find Git's subcommand after global options such as ``-C <path>``."""
    value_options = {
        "-C", "-c", "--exec-path", "--git-dir", "--namespace",
        "--super-prefix", "--work-tree", "--config-env",
    }
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in value_options:
            index += 2
            continue
        if token == "--":
            return tokens[index + 1] if index + 1 < len(tokens) else None
        if token.startswith(("--exec-path=", "--git-dir=", "--namespace=",
                             "--super-prefix=", "--work-tree=", "--config-env=")):
            index += 1
            continue
        if token.startswith(("-C", "-c")) and len(token) > 2:
            index += 1
            continue
        if token.startswith("-"):
            index += 1
            continue
        return token
    return None


def _bash_redirect_targets(command: str) -> list[str]:
    """Return redirect targets from valid shell syntax, with quotes respected.

    This is the single redirect scanner for both ``extract_bash_writes`` and
    ``_bash_mutation_targets``. A POSIX validation pass rejects malformed
    quoting before the quote-preserving lexer separates punctuation, so a
    ``>`` inside a quoted grep/awk pattern cannot become a write boundary.
    """
    stripped = strip_heredoc_bodies(command)
    scripts = [(stripped, False), *_bash_nested_script_targets(stripped)]
    targets: list[str] = []
    for script, is_find_exec in scripts:
        try:
            shlex.split(script, comments=True, posix=True)
            lexer = shlex.shlex(script, posix=False, punctuation_chars="();<>|&")
            lexer.whitespace_split = True
            lexer.commenters = "#"
            shell_tokens = list(lexer)
        except ValueError:
            continue

        redirect_ops = {">", ">>", ">|", "&>", "&>>"}
        shell_operators = {
            ";", "&&", "||", "|", "&", ")", "(", "<", "<<", ">", ">>",
            ">|", "&>", "&>>", ">&", ">>&",
        }
        for index, operator in enumerate(shell_tokens[:-1]):
            if operator not in redirect_ops:
                continue
            raw_target = shell_tokens[index + 1]
            if raw_target in shell_operators or raw_target.startswith(("/dev/", "&")):
                continue
            # A quoted empty word is valid syntax but is not a file target. The
            # split is inside its own guard because `raw_target` here is already
            # LEXED by the punctuation-preserving pass above, so it can carry an
            # unbalanced quote that the whole-script validation never saw: a real
            # multi-line command with `echo '=== x ==='; git log --format='%h'`
            # raised "No closing quotation" out of this line and aborted
            # `boundaries` for the entire transcript (measured 2026-12-15). A
            # target that cannot be unquoted is still a target, just unquoted.
            try:
                target = next(iter(shlex.split(raw_target, posix=True)), "")
            except ValueError:
                target = raw_target.strip("'\"")
            target = _strip_shell_closing_punctuation(target)
            if is_find_exec and target in {"{}", r"\{}"}:
                target = "<find target>"
            if target and not target.startswith(("/dev/", "&")):
                targets.append(target)
    return list(dict.fromkeys(targets))


def _pi_relevant_lines(f, wanted: str):
    """Yield the parsed `wanted` records of a pi run stream, in file order.

    The pre-filter keeps the cost of a 90k-line stream low and drops every cumulative
    PARTIAL snapshot (`tool_execution_update`, `message_update`) before it is
    parsed -- those carry the same call hundreds of times, never its outcome.
    `wanted` is an exact record type, so a `tool_execution_end` never matches a
    `tool_execution_start` and no call is lost."""
    needle = '"' + wanted + '"'
    for line in f:
        if needle not in line:
            continue
        line = line.strip()
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict) or obj.get("type") != wanted:
            continue
        yield obj


def _pi_stream_prefixes(path: Path) -> tuple[str, ...]:
    """The path prefixes this stream's own checkout lives under: its `session`
    record's `cwd`, plus that cwd with a trailing slash. A pi run usually works
    in a WORKTREE (`.worktrees/<branch>/`), so without this a real `cat
    /abs/worktree/path` classifies as no file at all and the cost silently reads
    as zero."""
    try:
        with open(path, "r", errors="replace") as f:
            for _ in range(PI_LINE_PEEK):
                line = f.readline()
                if not line:
                    break
                line = line.strip()
                if not line or '"session"' not in line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict) and obj.get("type") == "session":
                    cwd = str(obj.get("cwd") or "").rstrip("/")
                    if cwd:
                        return (cwd + "/",)
                    break
    except OSError:
        pass
    return ()


def _pi_args_repr(tin: dict) -> str:
    """A short, single-line label for a call whose tool has no path semantics --
    the arguments only, never a result body. Unknown extension-tool arguments
    can still contain sensitive values; this bounded summary is not a redactor."""
    return ", ".join(f"{k}={str(v)[:40]}" for k, v in sorted(tin.items()))


def compute_orientation_pi(path: Path) -> dict:
    """What a pi implementer run did BEFORE its first file mutation, measured
    from a `pi --mode json` run stream.

    Pairing is BY `toolCallId`, never by adjacency: a killed call can leave a
    `tool_execution_start` with no `..._end`. `tool_execution_update` is a
    cumulative PARTIAL snapshot and is ignored outright -- measured on a real
    run stream, 210 partial records against 88 completed calls, each partial
    potentially larger than the final result, so counting them multiplies the
    orientation cost by several times. Likewise `message_update` (a delta
    carrying partial tool-call arguments) is ignored; the finished call is
    already in `tool_execution_start.args`.

    The boundary is the first native `edit`/`write` or recognized Bash-mediated
    write. Bash detection is deliberately described as a heuristic: arbitrary
    programs can mutate files without exposing that in their command line, so
    the printer never claims the whole stream is orientation merely because no
    recognized mutation was found.

    Returns a dict shaped like `compute_orientation`'s (boundary_idx /
    orientation_calls / events / per_file) plus `total_chars`, `total_tokens`,
    `tool_split` and `engine`, so one printer serves both.
    """
    header = _pi_stream_header(path)
    end_chars: dict[str, int] = {}
    end_positions: dict[str, int] = {}
    duplicate_end_positions: list[tuple[str, int]] = []
    duplicate_start_positions: list[tuple[str, int]] = []
    unmeasured_result_positions: list[int] = []
    end_ids: set[str] = set()
    start_ids: set[str] = set()
    start_rows: list[tuple[int, str]] = []
    unknown_positions: list[tuple[int, str]] = []
    malformed_positions: list[tuple[int, int]] = []
    seen_starts = 0
    unclassified_paths: list[str] = []
    unclassified_calls: set[int] = set()
    bash_call_indices: list[int] = []
    mutating_bash_indices: list[int] = []
    events: list[dict] = []
    per_file: dict[str, dict] = {}
    tool_split: dict[str, dict] = {}
    boundary_idx = None
    boundary_kind = None
    boundary_target = None
    prefixes = _pi_stream_prefixes(path)

    def bump(path_key: str, kind: str, chars: int, idx: int) -> None:
        d = per_file.get(path_key)
        if d is None:
            d = per_file[path_key] = dict(kind=kind, count=0, chars=0, first_idx=idx)
        d["count"] += 1
        d["chars"] += chars
        if d["count"] == 1:
            d["kind"] = kind
        elif kind == "full":
            d["kind"] = "full"

    # Pass 1 audits record types and measures END results. Results follow their
    # starts, so this pass must precede the call-order pass. Each JSON object is
    # decoded once and discarded immediately; result bodies are measured only.
    with open(path, "r", errors="replace") as f:
        for line_no, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                malformed_positions.append((line_no, seen_starts))
                continue
            if not isinstance(obj, dict) or not isinstance(obj.get("type"), str):
                malformed_positions.append((line_no, seen_starts))
                continue
            record_type = obj["type"]
            if record_type not in PI_KNOWN_RECORD_TYPES:
                unknown_positions.append((seen_starts, record_type))
            if record_type == "tool_execution_start":
                raw_name = obj.get("toolName")
                raw_args = obj.get("args")
                raw_tid = obj.get("toolCallId")
                malformed = (not isinstance(raw_name, str)
                             or not isinstance(raw_args, dict)
                             or not isinstance(raw_tid, str)
                             or not raw_tid)
                if (isinstance(raw_name, str) and raw_name.lower() == "bash"
                        and isinstance(raw_args, dict)):
                    raw_command = raw_args.get("command") or ""
                    malformed = malformed or bool(
                        raw_command and not isinstance(raw_command, str)
                    )
                if malformed:
                    malformed_positions.append((line_no, seen_starts))
                seen_starts += 1
                continue
            if record_type != "tool_execution_end":
                continue
            raw_tid = obj.get("toolCallId")
            tid = raw_tid if isinstance(raw_tid, str) else ""
            if not tid:
                malformed_positions.append((line_no, seen_starts))
                continue
            if tid in end_ids:
                duplicate_end_positions.append((tid, seen_starts))
                continue
            end_ids.add(tid)
            end_positions[tid] = seen_starts
            result_chars = _pi_result_chars(obj)
            if result_chars is None:
                unmeasured_result_positions.append(seen_starts)
                result_chars = 0
            end_chars[tid] = result_chars

    # Pass 2 (the CALLs), in order. Continue after the boundary to count later
    # Bash mutations for the audit line, but do not add them to orientation.
    call_no = 0
    with open(path, "r", errors="replace") as f:
        for obj in _pi_relevant_lines(f, "tool_execution_start"):
            raw_name = obj.get("toolName")
            name = raw_name.lower() if isinstance(raw_name, str) else ""
            raw_args = obj.get("args")
            tin = raw_args if isinstance(raw_args, dict) else {}
            raw_tid = obj.get("toolCallId")
            tid = raw_tid if isinstance(raw_tid, str) else ""
            idx = call_no
            call_no += 1
            duplicate_start = bool(tid and tid in start_ids)
            if duplicate_start:
                duplicate_start_positions.append((tid, idx))
            elif tid:
                start_ids.add(tid)
            start_rows.append((idx, tid))
            mutation_targets = []
            if name == "bash":
                bash_call_indices.append(idx)
                raw_command = tin.get("command") or ""
                cmd = raw_command if isinstance(raw_command, str) else ""
                mutation_targets = _bash_mutation_targets(cmd)
                if mutation_targets:
                    mutating_bash_indices.append(idx)
                    if boundary_idx is None:
                        boundary_idx = idx
                        boundary_kind = "bash_write"
                        boundary_target = mutation_targets[0]
            elif name in PI_MUTATING_TOOLS and boundary_idx is None:
                boundary_idx = idx
                boundary_kind = name
                boundary_target = tin.get("path") or tin.get("filePath") or ""
            if duplicate_start:
                # One result is paired to this ID. Counting it again would
                # silently charge the same result twice.
                continue
            if boundary_idx is not None and idx >= boundary_idx:
                continue
            chars = end_chars.get(tid, 0)
            slot = tool_split.setdefault(name or "?", dict(calls=0, chars=0))
            slot["calls"] += 1
            slot["chars"] += chars
            if name == "read":
                raw_path = tin.get("path") or tin.get("filePath") or "?"
                fp = _normalize_path(str(raw_path), prefixes)
                kind = "slice" if ("offset" in tin or "limit" in tin) else "full"
                events.append(dict(idx=idx, tool="Read", path=fp, kind=kind, chars=chars))
                bump(fp, kind, chars, idx)
            elif name in PI_RESULT_TOOLS:
                # a discovery call, not a read of a file: it contributes its
                # cost to the total and to the per-tool split, and no per_file
                # entry -- the same rule compute_orientation applies to Grep/Glob
                arg = tin.get("pattern") or tin.get("path") or ""
                fp = _normalize_path(str(arg), prefixes) if arg else name
                events.append(dict(idx=idx, tool=name, path=fp, kind=None, chars=chars))
            elif name == "bash":
                raw_command = tin.get("command") or ""
                cmd = raw_command if isinstance(raw_command, str) else ""
                bpaths, outside_paths = _pi_bash_paths(cmd, prefixes)
                outside_paths.extend(_unclassified_absolute_paths(cmd, prefixes))
                outside_paths.extend(_unclassified_python_paths(cmd))
                outside_paths = list(dict.fromkeys(outside_paths))
                if outside_paths:
                    unclassified_paths.extend(outside_paths)
                    unclassified_calls.add(idx)
                if bpaths:
                    # A bash call's single result covers every file the command
                    # named, and its length cannot be divided honestly. So the
                    # call's characters are attributed to the FIRST file the
                    # command names (the one a reader actually opened first) and
                    # the segment's other files are listed with 0 chars. The
                    # run-wide `total_chars` is unaffected -- it comes from the
                    # per-call `tool_split`, not from this per-file table.
                    for pos, (fp, subtool, kind) in enumerate(bpaths):
                        share = chars if pos == 0 else 0
                        events.append(dict(idx=idx, tool=f"Bash:{subtool}", path=fp,
                                           kind=kind, chars=share))
                        bump(fp, kind, share, idx)
                else:
                    events.append(dict(idx=idx, tool="Bash", path=cmd[:80],
                                       kind=None, chars=chars))
            else:
                events.append(dict(idx=idx, tool=name,
                                   path=str(tin.get("path") or _pi_args_repr(tin))[:80],
                                   kind=None, chars=chars))

    relevant_ids = {tid for idx, tid in start_rows
                    if tid and (boundary_idx is None or idx < boundary_idx)}
    unpaired_calls = sorted(relevant_ids - end_ids)
    orphan_ends = sorted(tid for tid in end_ids - start_ids
                         if boundary_idx is None or end_positions[tid] <= boundary_idx)
    relevant_unknown = Counter(typ for idx, typ in unknown_positions
                              if boundary_idx is None or idx <= boundary_idx)
    relevant_malformed = len({record_no for record_no, idx in malformed_positions
                              if boundary_idx is None or idx <= boundary_idx})
    relevant_duplicates = sorted(tid for tid, idx in duplicate_end_positions
                                 if tid in relevant_ids
                                 and (boundary_idx is None or idx <= boundary_idx))
    relevant_duplicate_starts = sorted(tid for tid, idx in duplicate_start_positions
                                       if boundary_idx is None or idx <= boundary_idx)
    relevant_unmeasured_results = sum(
        1 for idx in unmeasured_result_positions
        if boundary_idx is None or idx <= boundary_idx
    )
    unique_unclassified = list(dict.fromkeys(unclassified_paths))
    record_complete = not (relevant_unknown or relevant_malformed or unpaired_calls
                           or orphan_ends or relevant_duplicates
                           or relevant_duplicate_starts or relevant_unmeasured_results
                           or header.get("version") != PI_RUN_STREAM_VERSION)
    path_complete = not unique_unclassified
    bash_before_boundary = [idx for idx in bash_call_indices
                            if boundary_idx is None or idx < boundary_idx]

    for row in tool_split.values():
        row["tokens"] = row["chars"] // 4
    total_chars = sum(row["chars"] for row in tool_split.values())
    orientation_calls = sum(row["calls"] for row in tool_split.values())
    return dict(
        engine="pi",
        boundary_idx=boundary_idx,
        boundary_kind=boundary_kind,
        boundary_target=boundary_target,
        orientation_calls=orientation_calls,
        total_chars=total_chars,
        total_tokens=total_chars // 4,
        events=events,
        per_file=per_file,
        tool_split=tool_split,
        schema_version=header.get("version"),
        measurement_complete=record_complete and path_complete,
        records_complete=record_complete,
        paths_complete=path_complete,
        unknown_record_types=dict(sorted(relevant_unknown.items())),
        malformed_records=relevant_malformed,
        unpaired_calls=unpaired_calls,
        orphan_ends=orphan_ends,
        duplicate_end_ids=relevant_duplicates,
        duplicate_start_ids=relevant_duplicate_starts,
        unmeasured_results=relevant_unmeasured_results,
        mutating_bash_calls=len(mutating_bash_indices),
        first_mutating_bash_call=(mutating_bash_indices[0]
                                  if mutating_bash_indices else None),
        bash_calls_before_boundary=len(bash_before_boundary),
        unclassified_paths=unique_unclassified,
        unclassified_calls=len(unclassified_calls),
    )


def _handoff_touch_paths(text: str) -> set[str]:
    """`scope.touch` entries only — never regex the whole file, `escalate_if`
    is the same `- "..."` YAML-list shape and would pollute the set. Frontmatter
    extraction must be LINE-anchored (`line.strip() == "---"`), not a bare
    substring split — a `# --- section header ---` comment inside scope.touch
    itself contains the delimiter string and truncates a naive split after the
    first entry (measured: 875 of ~12k chars, cutting off after `touch:` alone)."""
    lines = text.splitlines()
    fm_start, fm_end = None, None
    for i, line in enumerate(lines):
        if line.strip() == "---":
            if fm_start is None:
                fm_start = i
            else:
                fm_end = i
                break
    lines = lines[fm_start + 1:fm_end] if fm_start is not None and fm_end else lines
    out: list[str] = []
    in_touch = False
    touch_indent = None
    for line in lines:
        stripped = line.strip()
        if re.match(r"^touch\s*:\s*$", stripped):
            in_touch = True
            touch_indent = len(line) - len(line.lstrip())
            continue
        if in_touch:
            indent = len(line) - len(line.lstrip())
            if stripped and indent <= touch_indent:
                break
            m = re.match(r'^-\s*"([^"]+)"', stripped)
            if m:
                out.append(m.group(1))
    return set(out)


def _print_orientation(name: str, d: dict, handoff_scope: set[str] | None,
                       as_json: bool, boundary_phrase: str, calls_noun: str,
                       tool_split: bool, boundary_unit: str = "call"):
    """The shared printer for both engines: the boundary line, the IN ORDER
    FIRST-SEEN table, the optional --handoff diff and --json, and (pi only)
    the per-tool split. Never prints a tool RESULT body, only its length."""
    per_file = d["per_file"]
    print(f"=== {name} ===")
    if d["boundary_idx"] is None:
        if d.get("bash_calls_before_boundary"):
            print(f"  no recognized file mutation found; {d['orientation_calls']} "
                  f"{calls_noun}, {len(per_file)} distinct files/paths, "
                  f"~{d['total_tokens']:,} tokens read; {d['bash_calls_before_boundary']} "
                  "Bash calls were scanned heuristically, so a complete boundary "
                  "is not established")
        else:
            print(f"  no recognized file mutation found; {d['orientation_calls']} "
                  f"{calls_noun}, {len(per_file)} distinct files/paths, "
                  f"~{d['total_tokens']:,} tokens read (chars/4 estimate)")
    else:
        target = d.get("boundary_target")
        target_text = f" -> {target}" if target else ""
        before_text = f"{d['orientation_calls']} {calls_noun} before it"
        if boundary_unit == "assistant message":
            before_text += " (including earlier calls in the boundary message)"
        print(f"  orientation ends at {boundary_unit} #{d['boundary_idx']} "
              f"({boundary_phrase}{target_text}); {before_text}, "
              f"{len(per_file)} distinct files/paths, "
              f"~{d['total_tokens']:,} tokens read (chars/4 estimate)")
    if d.get("mutating_bash_calls"):
        first = d.get("first_mutating_bash_call")
        first_at = f"#{first}" if boundary_unit == "call" else f"{boundary_unit} #{first}"
        print(f"  mutating bash: {d['mutating_bash_calls']} calls "
              f"(first at {first_at})")
    if d.get("bash_calls_before_boundary"):
        print("  Bash boundary scan is heuristic; unrecognized commands may also write files")
    if d.get("engine") == "pi":
        records_complete = d.get("records_complete", d["measurement_complete"])
        print(f"  Pi record measurement: {'complete' if records_complete else 'incomplete'} "
              f"(schema version {d.get('schema_version')!r})")
        unclassified = len(d.get("unclassified_paths") or [])
        print(f"  Path report: {unclassified} unclassified file path(s) reported")
        unknown = d.get("unknown_record_types") or {}
        if unknown:
            print("  unrecognized pi record types: " + ", ".join(
                f"{kind}={count}" for kind, count in sorted(unknown.items())))
        if d.get("malformed_records"):
            print(f"  malformed pi records: {d['malformed_records']}")
        for key, label in (("unpaired_calls", "tool calls without results"),
                           ("orphan_ends", "results without tool calls"),
                           ("duplicate_end_ids", "duplicate tool results"),
                           ("duplicate_start_ids", "duplicate tool-call starts")):
            values = d.get(key) or []
            if values:
                print(f"  {label}: {len(values)}")
        if d.get("unmeasured_results"):
            print(f"  tool results with unrecognized shape: {d['unmeasured_results']}")
    elif "unclassified_paths" in d:
        unclassified = len(d.get("unclassified_paths") or [])
        print(f"  Path report: {unclassified} unclassified file path(s) reported")
    if d.get("unclassified_paths"):
        print(f"  unclassified file paths from "
              f"{d.get('unclassified_calls', len(d['unclassified_paths']))} calls:")
        for fp in d["unclassified_paths"]:
            print(f"    {fp}")
    print(f"\n  IN ORDER FIRST-SEEN (kind, calls, ~tokens, path):")
    seen = set()
    for ev in d["events"]:
        fp = ev["path"]
        if fp in seen or ev["tool"] not in ("Read",) and not ev["tool"].startswith("Bash:"):
            continue
        seen.add(fp)
        fd = per_file.get(fp, {})
        flag = ""
        if handoff_scope is not None:
            flag = "  [in scope.touch]" if fp in handoff_scope else "  [NOT in scope.touch]"
        print(f"    {fd.get('kind', '?'):<5}  {fd.get('count', 1):>2}x  "
              f"~{fd.get('chars', ev['chars']) // 4:>6,}tok  {fp}{flag}")
    if tool_split and d.get("tool_split"):
        parts = [f"{tool} {row['calls']} calls ~{row['tokens']:,} tok"
                 for tool, row in sorted(d["tool_split"].items(),
                                         key=lambda kv: -kv[1]["chars"])]
        print(f"\n  tool split: " + " | ".join(parts))
    if handoff_scope is not None:
        derived = set(per_file)
        missing_from_scope = sorted(derived - handoff_scope)
        unread_in_scope = sorted(handoff_scope - derived)
        print(f"\n  READ BUT NOT IN scope.touch ({len(missing_from_scope)}) — "
              f"candidates pack.py's derivation is missing:")
        for fp in missing_from_scope:
            print(f"    {fp}")
        print(f"\n  IN scope.touch BUT NEVER READ during orientation "
              f"({len(unread_in_scope)}):")
        for fp in unread_in_scope:
            print(f"    {fp}")
    if as_json:
        print(json.dumps(d, indent=2, default=str))
    print()


def cmd_orient(args):
    handoff_scope: set[str] | None = None
    if args.handoff:
        try:
            text = Path(args.handoff).read_text()
        except (OSError, UnicodeError, ValueError) as exc:
            raise SystemExit(f"cannot read handoff file {args.handoff}: {exc}") from None
        handoff_scope = _handoff_touch_paths(text)
    force_pi = getattr(args, "force_pi", False)
    for path_str in args.files:
        path = Path(path_str)
        header = _pi_stream_header(path)
        if header["shape"] == "unreadable":
            raise SystemExit(f"cannot read session file: {path}")
        if header["shape"] == "stored":
            raise SystemExit("orient measures pi --mode json run streams; this is a stored pi session")
        if force_pi and header["shape"] != "run":
            raise SystemExit("orient-pi requires a recognized pi --mode json run stream")
        if header["shape"] == "run":
            if header.get("version") != PI_RUN_STREAM_VERSION:
                raise SystemExit(
                    f"unsupported pi run-stream schema version {header.get('version')!r}; "
                    f"supported version is {PI_RUN_STREAM_VERSION}"
                )
            d = compute_orientation_pi(path)
            phrase = ("recognized Bash-mediated write" if d["boundary_kind"] == "bash_write"
                      else "first edit/write")
            _print_orientation(path.name, d, handoff_scope, args.json,
                               boundary_phrase=phrase,
                               calls_noun="tool calls", tool_split=True,
                               boundary_unit="call")
        elif header["shape"] == "claude":
            d = compute_orientation(path)
            d = dict(d, engine="claude")
            phrase = ("recognized Bash-mediated write" if d["boundary_kind"] == "bash_write"
                      else "first Edit/Write/NotebookEdit")
            _print_orientation(path.name, d, handoff_scope, args.json,
                               boundary_phrase=phrase,
                               calls_noun="read-tool calls", tool_split=False,
                               boundary_unit="assistant message")
        else:
            raise SystemExit(
                "unrecognized session JSONL; expected a supported pi run stream "
                "or a Claude Code transcript"
            )


def load_tool_results(path: Path) -> dict:
    """tool_use_id -> dict(text=<bounded head+tail snippet>, is_error=bool).
    Never retains a full result body."""
    out: dict[str, dict] = {}
    with open(path, "r", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("type") != "user":
                continue
            msg = obj.get("message") or {}
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not (isinstance(block, dict) and block.get("type") == "tool_result"):
                    continue
                raw = block.get("content")
                if isinstance(raw, list):
                    parts = [b.get("text", "") for b in raw
                             if isinstance(b, dict) and b.get("type") == "text"]
                    text = "\n".join(parts)
                else:
                    text = str(raw or "")
                if len(text) > RESULT_HEAD + RESULT_TAIL:
                    text = text[:RESULT_HEAD] + "\n...\n" + text[-RESULT_TAIL:]
                out[block.get("tool_use_id")] = dict(
                    text=text, is_error=bool(block.get("is_error"))
                )
    return out


def strip_heredoc_bodies(command: str) -> str:
    """Remove heredoc BODIES, keeping the command lines themselves.

    Without this, any `python3 - <<'PY' ... PY` whose body merely *mentions*
    pytest (a comment being written into a test file, say) is misread as a
    gate run. Verified against the P110 implementer: 2 of its 18 apparent
    pytest runs were heredoc text, not executions."""
    lines = command.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        m = HEREDOC_RE.search(line)
        if m:
            delim = m.group(2)
            i += 1
            while i < len(lines) and lines[i].strip() != delim:
                i += 1
        i += 1
    return "\n".join(out)


def _is_write_path(tok: str) -> bool:
    if not tok or tok.startswith("/dev/") or tok.startswith("&"):
        return False
    if _looks_like_repo_path(tok):
        return True
    return "/" in tok and "." in Path(tok).name


def _extract_bash_writes(command: str, redirect_targets: list[str],
                         commands: list[list[str]]) -> list[str]:
    """Filter known redirect and writer-command scans to ordinary file paths."""
    targets: list[str] = []
    for tok in redirect_targets:
        if _is_write_path(tok):
            targets.append(_normalize_path(tok))
    for tokens in commands:
        prog = Path(tokens[0]).name
        rest = tokens[1:]
        non_flags = [t for t in rest if not t.startswith("-")]
        if prog in {"perl", "sed"}:
            in_place, operands = _parse_in_place_options(rest, prog)
            for t in operands if in_place else []:
                if _is_write_path(t):
                    targets.append(_normalize_path(t))
        elif prog == "tee":
            for t in non_flags:
                if _is_write_path(t):
                    targets.append(_normalize_path(t))
        elif prog in ("cp", "mv") and len(non_flags) >= 2:
            t = non_flags[-1]
            if _is_write_path(t):
                targets.append(_normalize_path(t))
    if PY_WRITE_RE.search(command):
        for a, b in PY_PATH_RE.findall(command):
            t = a or b
            if _is_write_path(t):
                targets.append(_normalize_path(t))
    seen, uniq = set(), []
    for t in targets:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq


def extract_bash_writes(command: str) -> list[str]:
    """Normalized paths this Bash command WRITES (heredoc/redirect, Perl or
    sed in-place edits, `tee`, `cp`/`mv` destination, or a python heredoc
    calling write_text/open-w). Read-only commands return []."""
    stripped = strip_heredoc_bodies(command)
    redirect_targets = _bash_redirect_targets(stripped)
    commands = _bash_commands(stripped)
    return _extract_bash_writes(command, redirect_targets, commands)


BASH_OPERATORS = {"&&", "||", ";", "|", "&"}
BASH_OPERATOR_CHARS = frozenset(";&|")
MAX_SHELL_NESTING = 32
SHELL_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
WRAPPER_OPTIONS_WITH_VALUE = {
    "sudo": {"-u", "--user", "-g", "--group", "-h", "--host", "-p", "--prompt",
             "-C", "--close-from", "-D", "--chdir", "-R", "--chroot"},
    "env": {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"},
    "time": {"-o", "--output"},
    "xargs": {"-a", "--arg-file", "-d", "--delimiter", "-E", "--eof", "-e",
              "-I", "--replace", "-L", "--max-lines", "-n", "--max-args",
              "-P", "--max-procs", "-s", "--max-chars"},
}


def _bash_segments(command: str) -> list[list[str]]:
    """Split a Bash command into per-program token segments, QUOTE-AWARE.

    Punctuation-aware splitting keeps quoted grep patterns intact while
    separating `;`, `&&`, `||`, and `|` chains into their actual commands.
    Invalid shell quoting produces no segments: an invalid command cannot
    establish a recognized read, write, or gate boundary."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        lexer.commenters = "#"
        tokens = list(lexer)
    except ValueError:
        return []
    segs: list[list[str]] = []
    cur: list[str] = []
    for tok in tokens:
        if tok and all(char in BASH_OPERATOR_CHARS for char in tok):
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        segs.append(cur)
    return segs


def _unwrap_shell_prefix(tokens: list[str]) -> list[str]:
    """Remove leading shell control words and common command wrappers."""
    command = list(tokens)
    while command:
        word = command[0]
        if word.startswith("("):
            word = word.lstrip("(")
            if not word:
                command.pop(0)
                continue
            command[0] = word
        if word in {"fi", "done", "}"} or word == "for":
            return []
        if word in {"do", "then", "else", "elif", "if", "while", "until", "!", "{"}:
            command.pop(0)
            continue
        if SHELL_ASSIGNMENT_RE.match(word):
            command.pop(0)
            continue
        if word not in WRAPPER_OPTIONS_WITH_VALUE and word not in {"sudo", "env", "time", "xargs", "nohup"}:
            break
        command.pop(0)
        if word in {"sudo", "env", "time", "xargs"}:
            option_values = WRAPPER_OPTIONS_WITH_VALUE.get(word, set())
            while command and command[0].startswith("-"):
                option = command.pop(0)
                if option == "--":
                    break
                if option in option_values and command:
                    command.pop(0)
        elif word == "nohup" and command and command[0] == "--":
            command.pop(0)
        while command and SHELL_ASSIGNMENT_RE.match(command[0]):
            command.pop(0)
    return command


def _shell_c_script(tokens: list[str]) -> str | None:
    """Return the script argument of a shell ``-c`` invocation, if present."""
    if not tokens or Path(tokens[0]).name not in {"bash", "sh", "dash", "zsh", "ksh"}:
        return None
    for index, token in enumerate(tokens[1:], 1):
        if token == "--":
            continue
        if token == "-c" or (token.startswith("-") and "c" in token[1:]):
            return tokens[index + 1] if index + 1 < len(tokens) else ""
    return None


def _find_exec_commands(tokens: list[str]) -> list[list[str]]:
    commands: list[list[str]] = []
    for index, token in enumerate(tokens):
        if token not in {"-exec", "-execdir"}:
            continue
        target = tokens[index + 1:]
        for end, word in enumerate(target):
            if word in {";", "+"}:
                target = target[:end]
                break
        if not target:
            continue
        if target[-1] in {"{}", r"\{}"}:
            target[-1] = "<find target>"
        commands.append(target)
    return commands


def _bash_commands_from_tokens(
    tokens: list[str], *, depth: int = 0,
) -> list[list[str]]:
    if depth > MAX_SHELL_NESTING:
        return []
    command = _unwrap_shell_prefix(tokens)
    if not command:
        return []
    script = _shell_c_script(command)
    if script is not None:
        return _bash_commands(script, depth=depth + 1)
    commands = [command]
    if Path(command[0]).name == "find":
        for nested in _find_exec_commands(command):
            commands.extend(_bash_commands_from_tokens(nested, depth=depth + 1))
    return commands


def _bash_commands(command: str, *, depth: int = 0) -> list[list[str]]:
    """Return command segments after unwrapping common shell syntax."""
    if depth > MAX_SHELL_NESTING:
        return []
    return [
        effective
        for segment in _bash_segments(command)
        for effective in _bash_commands_from_tokens(segment, depth=depth)
    ]


def _strip_shell_closing_punctuation(token: str) -> str:
    """Trim unmatched closing parens from a shell file token."""
    while token.endswith(")") and token.count(")") > token.count("("):
        token = token[:-1]
    return token


def _nested_shell_script_targets_from_tokens(
    tokens: list[str], *, depth: int, find_exec: bool = False,
) -> list[tuple[str, bool]]:
    # This is entered once per discovered nested script. Keep the final
    # script at the configured depth; the caller will refuse to descend again.
    if depth > MAX_SHELL_NESTING:
        return []
    command = _unwrap_shell_prefix(tokens)
    if not command:
        return []
    script = _shell_c_script(command)
    if script is not None:
        return [
            (script, find_exec),
            *_bash_nested_script_targets(script, depth=depth, find_exec=find_exec),
        ]
    if Path(command[0]).name == "find":
        return [
            script_target
            for nested in _find_exec_commands(command)
            for script_target in _nested_shell_script_targets_from_tokens(
                nested, depth=depth + 1, find_exec=True,
            )
        ]
    return []


def _bash_nested_script_targets(
    command: str, *, depth: int = 0, find_exec: bool = False,
) -> list[tuple[str, bool]]:
    """Return nested scripts and whether ``{}`` names a find target.

    Nesting stops at ``MAX_SHELL_NESTING``. The Bash boundary remains a
    heuristic, and this explicit ceiling prevents command text from exhausting
    the Python call stack.
    """
    # A depth of MAX means MAX nested scripts have already been collected.
    if depth >= MAX_SHELL_NESTING:
        return []
    scripts: list[tuple[str, bool]] = []
    seen: set[tuple[str, bool]] = set()
    for segment in _bash_segments(command):
        for script in _nested_shell_script_targets_from_tokens(
            segment, depth=depth + 1, find_exec=find_exec,
        ):
            if script not in seen:
                seen.add(script)
                scripts.append(script)
    return scripts


def _bash_nested_scripts(command: str) -> list[str]:
    """Return unique nested ``-c`` script text, including ``find -exec``."""
    return list(dict.fromkeys(script for script, _ in _bash_nested_script_targets(command)))


def is_gate_command(command: str) -> bool:
    """True when the command RUNS a gate, not when it merely mentions one.
    Heredoc bodies are stripped first, and a segment whose program is a
    search/inspection tool (grep, cat, ...) is ignored even if the gate token
    appears in its arguments."""
    command = strip_heredoc_bodies(command)
    if not GATE_CMD_RE.search(command):
        return False
    for tokens in _bash_commands(command):
        prog = Path(tokens[0]).name
        if prog in SEARCH_PROGS:
            continue
        if GATE_CMD_RE.search(" ".join(tokens)):
            return True
    return False


def gate_verdict(text: str, is_error: bool) -> str:
    """green / red / unknown, from the tool_result body of a gate run."""
    if is_error:
        return "red"
    if not text:
        return "unknown"
    if re.search(r"Command running in background", text):
        return "unknown"
    fails = sum(int(m) for m in re.findall(r"(\d+)\s+failed", text))
    errs = sum(int(m) for m in re.findall(r"(\d+)\s+errors?\b", text))
    passes = sum(int(m) for m in re.findall(r"(\d+)\s+passed", text))
    if fails or errs:
        return "red"
    # Gate output reaching the transcript is often a filtered excerpt with no
    # summary line (measured: 4 of the P110 implementer's pytest results), so
    # fall back to pytest's own failure markers.
    if re.search(r"^E {3,}\S", text, re.MULTILINE) or \
            re.search(r"^FAILED \S|^ERROR \S", text, re.MULTILINE) or \
            re.search(r"^_{5,} .* _{5,}$", text, re.MULTILINE) or \
            re.search(r"Traceback \(most recent", text):
        return "red"
    if passes:
        return "green"
    m = re.search(r"exit(?:\s+|_)?code[:= ]+(\d+)", text, re.IGNORECASE)
    if m:
        return "green" if m.group(1) == "0" else "red"
    if re.search(r"\bPASSED\b|\ball tests pass", text, re.IGNORECASE):
        return "green"
    return "unknown"


def _edit_target(tool_input: dict) -> str | None:
    fp = tool_input.get("file_path") or tool_input.get("notebook_path")
    return _normalize_path(fp) if fp else None


def detect_boundaries(path: Path, cluster_mode: str = "file",
                      min_cluster: int = 1) -> list[Boundary]:
    """Candidate COHERENT checkpoint boundaries, by call index:
      gate_green / gate_red / gate_unknown — a Bash gate run + its verdict
      commit                              — a Bash `git commit`
      edit_cluster_end                    — last edit of a maximal run of
                                            edit ops (Edit/Write/MultiEdit
                                            tools AND Bash-mediated writes)
                                            on ONE
                                            file (cluster_mode=file) or one
                                            directory (cluster_mode=dir),
                                            ended by an edit op on a
                                            different target
      log_report_write                    — an edit of a *LOG.md / *REPORT.md
    """
    results = load_tool_results(path)
    bounds: list[Boundary] = []
    cur_key: str | None = None
    cur_len = 0
    cur_last_idx = -1

    def close_cluster():
        nonlocal cur_key, cur_len, cur_last_idx
        if cur_key is not None and cur_len >= min_cluster and cur_last_idx >= 0:
            bounds.append(Boundary(cur_last_idx, "edit_cluster_end",
                                   f"{cur_key} ({cur_len} edit{'s' if cur_len > 1 else ''})"))
        cur_key, cur_len, cur_last_idx = None, 0, -1

    for idx, tuid, name, tin in iter_tool_uses_full(path):
        if name in EDIT_TOOLS:
            target = _edit_target(tin)
            if target is None:
                continue
            key = str(Path(target).parent) if cluster_mode == "dir" else target
            if key != cur_key:
                close_cluster()
                cur_key, cur_len, cur_last_idx = key, 0, -1
            cur_len += 1
            cur_last_idx = idx
            if LOGREPORT_RE.search(target):
                bounds.append(Boundary(idx, "log_report_write", target))
            continue
        if name == "Bash":
            cmd = tin.get("command") or ""
            writes = extract_bash_writes(cmd)
            if writes:
                target = writes[0]
                key = str(Path(target).parent) if cluster_mode == "dir" else target
                if key != cur_key:
                    close_cluster()
                    cur_key, cur_len, cur_last_idx = key, 0, -1
                cur_len += 1
                cur_last_idx = idx
                for w in writes:
                    if LOGREPORT_RE.search(w):
                        bounds.append(Boundary(idx, "log_report_write", w))
                        break
            if COMMIT_CMD_RE.search(strip_heredoc_bodies(cmd)):
                bounds.append(Boundary(idx, "commit", "git commit"))
            if is_gate_command(cmd):
                r = results.get(tuid) or {}
                v = gate_verdict(r.get("text", ""), r.get("is_error", False))
                token = ("testing-exec.sh" if "testing-exec.sh" in cmd
                         else "schema-gate.sh" if "schema-gate.sh" in cmd else "pytest")
                bounds.append(Boundary(idx, f"gate_{v}", token))
    close_cluster()

    seen = set()
    uniq = []
    for b in sorted(bounds, key=lambda b: (b.call_idx, b.kind)):
        k = (b.call_idx, b.kind)
        if k in seen:
            continue
        seen.add(k)
        uniq.append(b)
    return uniq


def cmd_boundaries(args):
    out = {}
    for path_str in args.files:
        path = Path(path_str)
        calls = load_calls(path)
        n = len(calls)
        bl = detect_boundaries(path, args.cluster_mode, args.min_cluster)
        rows = []
        for b in bl:
            i = min(b.call_idx, n - 1) if n else 0
            rows.append(dict(call_idx=b.call_idx, kind=b.kind, detail=b.detail,
                             context=calls[i].context if n else 0,
                             pct_of_run=round(100 * b.call_idx / n, 1) if n else 0.0))
        out[path.name] = dict(total_calls=n, boundaries=rows,
                              by_kind=dict(Counter(r["kind"] for r in rows)))
    if args.json:
        print(json.dumps(out, indent=2))
        return
    for name, d in out.items():
        print(f"=== {name} (calls={d['total_calls']}) ===")
        print(f"  by kind: {d['by_kind']}  total={len(d['boundaries'])}")
        print("   call_idx  %run   context      kind               detail")
        shown = d["boundaries"] if args.all else [
            r for r in d["boundaries"] if r["kind"] != "edit_cluster_end"]
        for r in shown:
            print(f"  {r['call_idx']:>8}  {r['pct_of_run']:>5}  {r['context']:>10,}  "
                  f"{r['kind']:<17}  {r['detail'][:60]}")
        if not args.all:
            hid = len(d["boundaries"]) - len(shown)
            if hid:
                print(f"  ({hid} edit_cluster_end rows hidden; --all to show)")
        print()


# --------------------------------------------------------------------------
# simulate-boundary (E-008) — DP constrained to detected boundaries
# --------------------------------------------------------------------------

def _dp_constrained(calls, A, S, brief_cost, allowed: list[int], max_n: int) -> dict:
    """Per-N optimal placement restricted to `allowed` call indices (each in
    1..n-1). Same recurrence as simulate_multi's DP, over the allowed set."""
    n = len(calls)
    INF = float("inf")
    actual_total = A[n]
    allowed = sorted({j for j in allowed if 1 <= j <= n - 1})
    per_n: dict[int, dict] = {}
    if not allowed:
        return per_n
    pos = {j: k for k, j in enumerate(allowed)}
    D_prev = {j: INF for j in allowed}
    args_by_k: dict[int, dict] = {}
    for k in range(1, max_n + 1):
        D_cur = {j: INF for j in allowed}
        arg_cur: dict[int, int | None] = {j: None for j in allowed}
        for j in allowed:
            row = S[j]
            if k == 1:
                D_cur[j] = brief_cost + row[n - j - 1]
            else:
                best, barg = INF, None
                for m in allowed[pos[j] + 1:]:
                    if D_prev[m] == INF:
                        continue
                    v = row[m - j - 1] + D_prev[m]
                    if v < best:
                        best, barg = v, m
                if best < INF:
                    D_cur[j] = brief_cost + best
                    arg_cur[j] = barg
        args_by_k[k] = arg_cur
        best_total, best_first = INF, None
        for j in allowed:
            if D_cur[j] == INF:
                continue
            v = A[j] + D_cur[j]
            if v < best_total:
                best_total, best_first = v, j
        placements = []
        if best_first is not None:
            j, kk = best_first, k
            while j is not None:
                placements.append(j)
                j = args_by_k[kk][j]
                kk -= 1
        per_n[k] = dict(
            cost=round(best_total, 1) if best_total < INF else None,
            savings_pct=(round(100.0 * (actual_total - best_total) / actual_total, 2)
                         if best_total < INF and actual_total else None),
            placements=sorted(placements),
        )
        D_prev = D_cur
    return per_n


def first_boundary_after(bounds: list[Boundary], n: int, pct: int,
                         kinds: tuple) -> Boundary | None:
    cut = pct / 100.0 * n
    for b in bounds:
        if b.call_idx >= cut and b.kind in kinds:
            return b
    return None


def first_boundary_at_context(bounds: list[Boundary], calls, ctx: int,
                              kinds: tuple) -> Boundary | None:
    """The operational rule stated in CONTEXT SIZE: the first coherent
    boundary of an allowed kind at or above `ctx` carried tokens."""
    for b in bounds:
        if b.kind in kinds and calls[min(b.call_idx, len(calls) - 1)].context >= ctx:
            return b
    return None


def simulate_boundary(calls, path: Path, brief_tokens: int, max_n: int,
                      kinds: tuple, cluster_mode: str, min_cluster: int,
                      ctx_rule_list: tuple = ()) -> dict:
    n = len(calls)
    A = _actual_prefix_costs(calls)
    S = _segment_cost_rows(calls, brief_tokens)
    brief_cost = brief_tokens * W_CACHE_CREATE
    actual_total = A[n]
    bounds = detect_boundaries(path, cluster_mode, min_cluster)
    sel = [b for b in bounds if b.kind in kinds]
    allowed = sorted({min(max(b.call_idx + 1, 1), n - 1) for b in sel})
    constrained = _dp_constrained(calls, A, S, brief_cost, allowed, max_n)
    unconstrained = simulate_multi(calls, brief_tokens, max_n)

    rule_kinds = ("gate_green", "commit")
    rules = {}
    ctx_rules = {}
    for C in ctx_rule_list:
        b = first_boundary_at_context(bounds, calls, C, kinds)
        if b is None:
            ctx_rules[C] = None
            continue
        j = min(max(b.call_idx + 1, 1), n - 1)
        r = simulate_checkpoint(calls, j, brief_tokens)
        ctx_rules[C] = dict(call_idx=b.call_idx, kind=b.kind,
                            pct_of_run=round(100 * b.call_idx / n, 1),
                            context=calls[b.call_idx].context,
                            savings_pct=r["savings_pct"] if r else None)
    for pct in (25, 33, 50):
        b = first_boundary_after(bounds, n, pct, rule_kinds)
        if b is None:
            rules[pct] = None
            continue
        j = min(max(b.call_idx + 1, 1), n - 1)
        r = simulate_checkpoint(calls, j, brief_tokens)
        rules[pct] = dict(call_idx=b.call_idx, kind=b.kind, detail=b.detail,
                          pct_of_run=round(100 * b.call_idx / n, 1),
                          context=calls[b.call_idx].context,
                          savings_pct=r["savings_pct"] if r else None)
    return dict(total_calls=n, actual_total_cost=round(actual_total, 1),
                brief_tokens=brief_tokens,
                n_boundaries=len(sel), n_allowed=len(allowed),
                by_kind=dict(Counter(b.kind for b in sel)),
                constrained=constrained,
                unconstrained=unconstrained["per_n_optimal"],
                uniform=unconstrained["uniform"],
                rules=rules, ctx_rules=ctx_rules)


def cmd_simulate_boundary(args):
    kinds = tuple(args.kinds.split(",")) if args.kinds else BOUNDARY_KINDS
    out = {}
    for path_str in args.files:
        path = Path(path_str)
        calls = load_calls(path)
        if len(calls) < 4:
            out[path.name] = dict(note="too few calls to simulate")
            continue
        ctx_rule_list = tuple(int(x) for x in args.ctx_rules.split(",")) if args.ctx_rules else ()
        out[path.name] = simulate_boundary(calls, path, args.brief_tokens,
                                           args.max_n, kinds, args.cluster_mode,
                                           args.min_cluster, ctx_rule_list)
    if args.json:
        print(json.dumps(out, indent=2))
        return
    for name, d in out.items():
        print(f"=== {name} (brief={args.brief_tokens:,} tok, kinds={','.join(kinds)}) ===")
        if "note" in d:
            print(f"  {d['note']}")
            continue
        n = d["total_calls"]
        print(f"  calls={n}  boundaries={d['n_boundaries']} "
              f"(distinct placements={d['n_allowed']})  by_kind={d['by_kind']}")
        print("    N   bounded_sav%   optimal_sav%   uniform_sav%   gap(opt-bnd)   bounded placements (% of calls)")
        for N in range(1, args.max_n + 1):
            c = d["constrained"].get(N)
            u = d["unconstrained"].get(N)
            un = d["uniform"].get(N)
            if not c or c["savings_pct"] is None:
                print(f"  {N:>3}   {'n/a':>12}   {u['savings_pct']:>12}   {un['savings_pct']:>12}   {'—':>12}")
                continue
            gap = round(u["savings_pct"] - c["savings_pct"], 2)
            ppct = ",".join(f"{100 * p / n:.0f}" for p in c["placements"])
            print(f"  {N:>3}   {c['savings_pct']:>12}   {u['savings_pct']:>12}   "
                  f"{un['savings_pct']:>12}   {gap:>12}   [{ppct}]")
        print("  rule 'first gate_green|commit after X% of run':")
        for pct, r in d["rules"].items():
            if r is None:
                print(f"    X={pct}%: no such boundary")
            else:
                print(f"    X={pct}%: call {r['call_idx']} ({r['pct_of_run']}% of run, "
                      f"{r['kind']}, context={r['context']:,}) -> 1-ckpt savings {r['savings_pct']}%")
        if d.get("ctx_rules"):
            print("  rule 'first coherent boundary at context >= C':")
            for C, r in d["ctx_rules"].items():
                if r is None:
                    print(f"    C={C:,}: never reached")
                else:
                    print(f"    C={C:,}: call {r['call_idx']} ({r['pct_of_run']}% of run, "
                          f"{r['kind']}, context={r['context']:,}) -> 1-ckpt savings {r['savings_pct']}%")
        print()


# --------------------------------------------------------------------------
# threshold (E-008) — where does the FIRST checkpoint belong?
# --------------------------------------------------------------------------

def _quartiles(xs: list[float]) -> dict:
    if not xs:
        return dict(n=0)
    s = sorted(xs)

    def q(p):
        if len(s) == 1:
            return s[0]
        pos = p * (len(s) - 1)
        lo = int(pos)
        hi = min(lo + 1, len(s) - 1)
        return s[lo] + (s[hi] - s[lo]) * (pos - lo)

    return dict(n=len(s), min=s[0], q1=q(0.25), median=q(0.5), q3=q(0.75), max=s[-1])


def marginal_threshold(calls, brief_tokens: int) -> dict | None:
    """First call whose per-call CARRYING cost (cache_read x W_CACHE_READ)
    exceeds what the same call would cost after a restart: the post-restart
    carrying cost (brief x W_CACHE_READ) plus the one-time brief write
    amortized over the remaining calls (brief x W_CACHE_CREATE / remaining).
    Returns that call index and its context size."""
    n = len(calls)
    for i, c in enumerate(calls):
        remaining = n - i
        if remaining <= 0:
            break
        carry = c.cache_read * W_CACHE_READ
        amortized = brief_tokens * W_CACHE_READ + brief_tokens * W_CACHE_CREATE / remaining
        if carry > amortized:
            return dict(call_idx=i, pct_of_run=round(100 * i / n, 1),
                        context=c.context,
                        carry_cost=round(carry, 1),
                        amortized_restart_cost=round(amortized, 1))
    return None


def threshold_row(path: Path, brief_list: tuple, max_n: int,
                  cluster_mode: str, min_cluster: int, kinds: tuple) -> dict:
    calls = load_calls(path)
    n = len(calls)
    A = _actual_prefix_costs(calls)
    row = dict(calls=n, final_context=calls[-1].context if n else 0,
               marginal={}, dp_first={}, bounded_first={})
    bounds = detect_boundaries(path, cluster_mode, min_cluster)
    sel = [b for b in bounds if b.kind in kinds]
    allowed = sorted({min(max(b.call_idx + 1, 1), n - 1) for b in sel})
    for B in brief_list:
        row["marginal"][B] = marginal_threshold(calls, B)
        S = _segment_cost_rows(calls, B)
        brief_cost = B * W_CACHE_CREATE
        m = simulate_multi(calls, B, max_n)
        ur = m["unrestricted_optimal"]["placements"]
        if ur:
            j = min(ur)
            row["dp_first"][B] = dict(call_idx=j, pct_of_run=round(100 * j / n, 1),
                                      context=calls[j - 1].context,
                                      n_checkpoints=len(ur))
        else:
            row["dp_first"][B] = None
        cons = _dp_constrained(calls, A, S, brief_cost, allowed, max_n)
        best_N, best_sav = None, None
        for N, d in cons.items():
            if d["savings_pct"] is None:
                continue
            if best_sav is None or d["savings_pct"] > best_sav:
                best_N, best_sav = N, d["savings_pct"]
        if best_N is not None:
            j = min(cons[best_N]["placements"])
            row["bounded_first"][B] = dict(call_idx=j, pct_of_run=round(100 * j / n, 1),
                                           context=calls[j - 1].context,
                                           best_n=best_N, best_savings_pct=best_sav)
        else:
            row["bounded_first"][B] = None
    return row


def cmd_threshold(args):
    brief_list = tuple(int(x) for x in args.briefs.split(","))
    kinds = tuple(args.kinds.split(",")) if args.kinds else BOUNDARY_KINDS
    rows = {}
    for path_str in args.files:
        path = Path(path_str)
        if len(load_calls(path)) < 4:
            continue
        rows[path.name] = threshold_row(path, brief_list, args.max_n,
                                        args.cluster_mode, args.min_cluster, kinds)
    if args.json:
        print(json.dumps(rows, indent=2))
        return
    for B in brief_list:
        print(f"=== brief={B:,} tok ===")
        print("  transcript                          calls   marg_call  marg_ctx    dpfirst_call  dpfirst_ctx   bnd_call  bnd_ctx    bnd_bestN")
        for name, r in rows.items():
            mg = r["marginal"][B]
            dp = r["dp_first"][B]
            bd = r["bounded_first"][B]
            print(
                f"  {name[:34]:<34}  {r['calls']:>5}   "
                f"{(mg['call_idx'] if mg else -1):>9}  {(mg['context'] if mg else 0):>9,}    "
                f"{(dp['call_idx'] if dp else -1):>11}  {(dp['context'] if dp else 0):>10,}   "
                f"{(bd['call_idx'] if bd else -1):>8}  {(bd['context'] if bd else 0):>8,}   "
                f"{(bd['best_n'] if bd else 0):>8}"
            )
        for key, label in (("marginal", "marginal-threshold context"),
                           ("dp_first", "DP first-checkpoint context"),
                           ("bounded_first", "boundary-constrained first-checkpoint context")):
            ctxs = [r[key][B]["context"] for r in rows.values() if r[key][B]]
            calls_ = [r[key][B]["call_idx"] for r in rows.values() if r[key][B]]
            qc = _quartiles([float(x) for x in ctxs])
            qk = _quartiles([float(x) for x in calls_])
            if qc.get("n"):
                print(f"  {label}: n={qc['n']}  median={qc['median']:,.0f} tok "
                      f"(IQR {qc['q1']:,.0f}-{qc['q3']:,.0f}, range {qc['min']:,.0f}-{qc['max']:,.0f})"
                      f"  |  calls median={qk['median']:.0f} (IQR {qk['q1']:.0f}-{qk['q3']:.0f})")
        print()

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_curve = sub.add_parser("curve", help="per-agent context-growth summary")
    p_curve.add_argument("files", nargs="+")
    p_curve.add_argument("--json", action="store_true")
    p_curve.add_argument("--raw", action="store_true",
                          help="also emit the full per-call (idx, ts, context) series "
                               "for point-by-point plotting (NL-19, 2026-09-22) -- "
                               "requires --json; the percentile summary alone cannot "
                               "reconstruct an x=call-index/y=context-size curve")
    p_curve.set_defaults(func=cmd_curve)

    p_sim = sub.add_parser("simulate", help="checkpoint-restart cost simulation")
    p_sim.add_argument("files", nargs="+")
    p_sim.add_argument("--checkpoints", default=",".join(str(x) for x in DEFAULT_CHECKPOINTS_PCT),
                        help="comma-separated percentages of call count, e.g. 25,50,75")
    p_sim.add_argument("--brief-tokens", type=int, default=DEFAULT_BRIEF_TOKENS)
    p_sim.add_argument("--json", action="store_true")
    p_sim.set_defaults(func=cmd_simulate)

    p_sm = sub.add_parser("simulate-multi",
                           help="multi-checkpoint simulation: uniform N-schedules + optimal DP")
    p_sm.add_argument("files", nargs="+")
    p_sm.add_argument("--brief-tokens", type=int, default=DEFAULT_BRIEF_TOKENS)
    p_sm.add_argument("--max-n", type=int, default=12,
                       help="largest checkpoint count for the uniform/per-N tables")
    p_sm.add_argument("--json", action="store_true")
    p_sm.set_defaults(func=cmd_simulate_multi)

    p_rs = sub.add_parser("readset", help="extract deduplicated file read-set")
    p_rs.add_argument("files", nargs="+")
    p_rs.add_argument("--json", action="store_true")
    p_rs.set_defaults(func=cmd_readset)

    p_ov = sub.add_parser("overlap", help="compare read-set against an orientation pack")
    p_ov.add_argument("files", nargs="+")
    p_ov.add_argument("--pack-dir", required=True)
    p_ov.add_argument("--json", action="store_true")
    p_ov.set_defaults(func=cmd_overlap)

    orient_help = ("derive what a pack SHOULD contain from a vanilla (no pre-built "
                   "pack) agent's own self-directed orientation reads, up to its "
                   "first recognized file mutation. AUTO-DETECTS a pi run stream from "
                   "run-only record types in the file's head; stored pi sessions are "
                   "refused rather than routed as Claude transcripts. Claude Code "
                   "transcript records are recognized by their message envelope; "
                   "unrecognized JSONL shapes are refused.")
    p_or = sub.add_parser("orient", help=orient_help,
                          description=orient_help + " For a pi stream it prints one "
                          "extra `tool split:` line, because a pi run's orientation cost "
                          "is almost all bash. Common Bash-mediated writes also end the "
                          "boundary; the shell scan is heuristic and is reported as such. "
                          "Unknown pi record types and unclassified paths remain visible. "
                          "`orient-pi` selects the pi reader for a supported run stream.")
    p_or.add_argument("files", nargs="+")
    p_or.add_argument("--handoff", help="a handoff .md to diff the derived read-set "
                       "against its scope.touch (shows curation gaps both directions)")
    p_or.add_argument("--json", action="store_true")
    p_or.set_defaults(func=cmd_orient, force_pi=False)

    p_opi = sub.add_parser("orient-pi", help="the pi-only alias of `orient`: read a "
                            "supported pi --mode json run stream; stored sessions and "
                            "unsupported schema versions are refused",
                            description="Force the pi engine for each given supported pi run stream. "
                            "Stored pi sessions and unsupported run-stream schema versions "
                            "are refused. Output, --handoff and --json match `orient`.")
    p_opi.add_argument("files", nargs="+")
    p_opi.add_argument("--handoff", help="a handoff .md to diff the derived read-set "
                        "against its scope.touch (shows curation gaps both directions)")
    p_opi.add_argument("--json", action="store_true")
    p_opi.set_defaults(func=cmd_orient, force_pi=True)

    p_b = sub.add_parser("boundaries",
                          help="detect coherent checkpoint boundaries from transcript content")
    p_b.add_argument("files", nargs="+")
    p_b.add_argument("--cluster-mode", choices=("file", "dir"), default="file",
                      help="group edit clusters by exact file (default) or by directory")
    p_b.add_argument("--min-cluster", type=int, default=1,
                      help="minimum edits in a cluster for its end to count as a boundary")
    p_b.add_argument("--all", action="store_true",
                      help="print edit_cluster_end rows too (hidden by default)")
    p_b.add_argument("--json", action="store_true")
    p_b.set_defaults(func=cmd_boundaries)

    p_sb = sub.add_parser("simulate-boundary",
                           help="multi-checkpoint DP constrained to detected boundaries")
    p_sb.add_argument("files", nargs="+")
    p_sb.add_argument("--brief-tokens", type=int, default=DEFAULT_BRIEF_TOKENS)
    p_sb.add_argument("--max-n", type=int, default=10)
    p_sb.add_argument("--kinds", default="",
                       help="comma-separated boundary kinds to allow as placements "
                            f"(default: all of {','.join(BOUNDARY_KINDS)})")
    p_sb.add_argument("--cluster-mode", choices=("file", "dir"), default="file")
    p_sb.add_argument("--min-cluster", type=int, default=1)
    p_sb.add_argument("--ctx-rules", default="",
                       help="comma-separated context sizes: report the first coherent "
                            "boundary at or above each, and its single-checkpoint savings")
    p_sb.add_argument("--json", action="store_true")
    p_sb.set_defaults(func=cmd_simulate_boundary)

    p_th = sub.add_parser("threshold",
                           help="first-checkpoint threshold analysis (context size and calls)")
    p_th.add_argument("files", nargs="+")
    p_th.add_argument("--briefs", default="25000,50000,100000",
                       help="comma-separated brief sizes in tokens")
    p_th.add_argument("--max-n", type=int, default=10)
    p_th.add_argument("--kinds", default="",
                       help="boundary kinds allowed for the constrained DP")
    p_th.add_argument("--cluster-mode", choices=("file", "dir"), default="file")
    p_th.add_argument("--min-cluster", type=int, default=1)
    p_th.add_argument("--json", action="store_true")
    p_th.set_defaults(func=cmd_threshold)

    p_pr = sub.add_parser("pressure",
                           help="how full the window is: fill, the ceiling IN FORCE and "
                                "where it came from, growth rate, and the next coherent "
                                "boundary ahead",
                           description="Report compaction pressure for each transcript. "
                           "`fill` is the tokens actually re-sent (input + cache read + "
                           "cache creation); `window` is the autoCompactWindow the "
                           "harness's own settings files name for this transcript's "
                           "MODEL, searched in ~/.claude/settings.json then "
                           "~/.config/claude-od/settings.json (modelSettings.<model> "
                           "first, then top-level). A matching \"auto\" explicitly asks "
                           "the harness for that model's real window and blocks fallback. "
                           "When no usable figure can be established -- absent, unreadable, "
                           "or \"auto\" -- the percentage is UNKNOWN rather than measured "
                           "against a guessed denominator. --window states a figure the "
                           "caller HAS established and must be paired with "
                           "--window-source, so a reported percentage always names where "
                           "its denominator came from. `next boundary` is the first "
                           "detected coherent checkpoint at or after the newest usable "
                           "call.")
    p_pr.add_argument("files", nargs="+")
    p_pr.add_argument("--window", type=_positive_window_arg, default=None,
                       help="a ceiling the caller has established, in tokens")
    p_pr.add_argument("--window-source", default="",
                       help="where --window came from; required with --window")
    p_pr.add_argument("--boundaries", action="store_true",
                       help="list the first boundaries ahead instead of only the next")
    p_pr.add_argument("--settings", action="append", default=None,
                       metavar="PATH",
                       help="a settings file to search for autoCompactWindow, in order; "
                            "repeatable. Default: ~/.claude/settings.json then "
                            "~/.config/claude-od/settings.json")
    p_pr.add_argument("--json", action="store_true")
    p_pr.set_defaults(func=cmd_pressure)

    args = ap.parse_args()
    if args.cmd == "pressure":
        if args.window is not None and not args.window_source.strip():
            ap.error("pressure --window requires --window-source")
        if args.window is None and args.window_source:
            ap.error("pressure --window-source requires --window")
    args.func(args)


if __name__ == "__main__":
    main()
