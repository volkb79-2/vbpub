---
kind: backlog-entry
schema_version: 1
id: NL-92
title: "shared JSONL readers silently skip malformed records"
status: open
type: "bugfix"
severity: "low"
component: "harness"
context_estimate: "medium"
provenance: "Volker Open Design review r13 of NL-70, 2026-12-12"
filed_by: "controller"
priority: 3
filed_date: "2026-12-12"
---

## Problem

`iter_jsonl_records` silently skips invalid JSON and non-object JSON when its optional malformed-line callback is not supplied. The session-family usage report now passes that callback, but other consumers still call it without one. In particular, the Codex readers in `session_extract/stats.py` and `tools/jsonl-metrics.py` can produce numeric output without disclosing skipped source rows. `tools/jsonl-metrics.py` also has raw JSONL readers in `_tool_result_lengths`, `_pi_stream_header`, `_pi_relevant_lines`, `_pi_stream_prefixes`, `compute_orientation_pi`, and `load_tool_results`; these bypass the shared reader, and `compute_orientation_pi` already has a separate malformed-position counter that should be made part of a consistent contract. Include raw readers added since this entry was filed. The SQLite reader `session_extract/stats.py::_opencode_raw_scan` parses `message.data` independently: invalid JSON is skipped, while valid non-object JSON raises when the reader attaches `_id`. `extract-report` may have adapter-level parse diagnostics; this entry is about ensuring every consumer's own totals and tables carry an honest coverage status.

The shared Claude reader now deduplicates `jsonl-metrics.py` calls by safe
`message.id` and omits conflicting or unidentified usage, but the tool does not
yet report those intentional omissions as a count. Include them in the same
coverage contract.

The Claude adapter's `_load_records` and the shared usage reader also accept
different source universes for valid non-object JSON: `_load_records` calls
`.get()` while classifying the decoded value and raises, while the shared JSONL
reader skips it. Their UTF-8 error policies differ too: `_load_records` decodes
with `errors="ignore"`, while the shared reader uses `errors="replace"`; a
corrupt byte can therefore disappear in one consumer but become a replacement
character (and possibly invalid JSON) in another, changing source positions and
coverage counts. Align both behaviors with the documented malformed-row
contract rather than letting consumers see different source records.

The Claude projection in `jsonl-metrics.py` indexes only safe, non-conflicted
message IDs with a qualified timestamp and at least one valid core token
dimension. Its tool-use pass rebuilds that call index, then associates tool
blocks from every matching copy (including a copy with an invalid timestamp)
with the indexed call. Conflicted, unidentified, timestamp-unqualified, and
all-unknown-usage rows are omitted without a count; record this exclusion policy
and share the content-free projection where possible. `load_calls` also maps
missing token dimensions to zero (`value or 0`), so unknown usage can appear as a
measured zero; preserve unknowns or disclose that conversion.

## Progress

On 2026-12-12, the Claude transcript adapter's `_load_records` was switched to
the shared `iter_jsonl_records` reader used by the session-family usage
projection. Tests cover a corrupt UTF-8 byte that would shift source indexes
under the former `errors="ignore"` behavior and a valid non-object JSON row
that previously raised. NL-92 remains open for its broader consumer-by-consumer
coverage contract.

## Wanted

Define and implement a content-free malformed-source coverage contract for the remaining shared-reader consumers. Preserve valid rows around malformed input, disclose counts and source positions without printing row contents, and ensure the output cannot be mistaken for a complete measured total. Keep the existing default behavior only where a caller explicitly documents why it does not report coverage.

Also report intentional row exclusions separately from malformed input where
they affect measurement scope. In particular, retain counts for timestamp-
unqualified and conflicting or unidentified Claude usage excluded from
`jsonl-metrics.py` indices, and consider excluded-row counts in readset,
orientation, and boundary reports.

Record the `_iter_indexed_claude_calls` exclusion for rows whose core token
dimensions are all absent; an omitted call must not silently shift later call
indices. Avoid rebuilding the same Claude message-ID/index projection in
`load_calls` and `_iter_tool_uses_full_records`; share one content-free index
while preserving its timestamp and usage qualification rules.

Track the existing `jsonl-metrics.py` projection that converts absent Claude
token dimensions to zero (`value or 0`) as an intentional-omission issue: a
call with unknown input, cache, or output usage can currently appear as a
numeric zero in the index. Preserve unknown dimensions or disclose the
projection so consumers cannot mistake it for a measured zero.

## Close when

Behavioral tests cover invalid JSON, non-object JSON, blank lines, and valid rows before and after malformed rows for every listed consumer and any new raw JSONL or SQLite reader added since. Each user-facing report or table clearly signals incomplete source coverage, documentation explains its status and totals, and no transcript content is exposed in diagnostics.
