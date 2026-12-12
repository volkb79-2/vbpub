---
kind: backlog-entry
schema_version: 1
id: NL-93
title: "project extract-report tool facts from rendered events in one pass"
status: open
type: enhancement
severity: low
component: harness
context_estimate: medium
provenance: "Pi Open Design GitHub2 reviews r21-r22 of NL-70, 2026-12-12"
filed_by: "controller"
priority: 3
filed_date: "2026-12-12"
---

## Problem

`_build_call_rows_claude_code` reconstructs tool ownership from source-sequence
maps (`first_row_by_source_seq` and `first_question_row_by_source_seq`) because
the usage reader cannot tell which rendered event owns each tool. It also
hard-codes the `AskUserQuestion` split in the report layer and repeats the
usage-duplicate policy across renderers. The source record can contain prose,
several tools, and a Q&A boundary, while some tool calls are intentionally not
rendered by the active extraction configuration. This makes source-row identity
and rendered-row ownership easy to confuse, as seen in the `isSidechain`
dedupe edge found during NL-70 review. Boundary-only messages also have usage
with no rendered response owner, while duplicate-only blocks currently look
like a measured zero-call, zero-token answer.

## Wanted

Have the Claude adapter annotate emitted tool events with their tool name,
including `QA_PAIR` events. Build one row projection that carries the event,
its usage observation, duplicate or unowned status, and tool names. Where a
source tool has no rendered call event, preserve the current source-row
fallback. Keep tool facts tied to the rendered row that owns them without
retaining tool inputs or transcript content. Render an unowned message with
blank token dimensions, and show duplicate-only blocks with their duplicate
rows excluded from unique call and token totals rather than as measured zero
responses.

## Close when

- `TOOL_CALL` and `QA_PAIR` event metadata identifies the owning tool.
- One projection supplies each report row's usage, duplicate/unowned status, and tool
  names to all relevant renderers.
- Behavioral tests cover prose plus a regular tool and `AskUserQuestion`,
  boundary-only questions, calls hidden by extraction configuration, repeated
  source rows, and discarded sidechain copies.
- Row, CSV, block, and condensed output distinguish unowned usage and copied
  rows while preserving attribution and privacy, and the registered gate passes.
