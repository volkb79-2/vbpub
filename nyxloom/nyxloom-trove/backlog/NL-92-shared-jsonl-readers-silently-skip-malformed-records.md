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

`iter_jsonl_records` silently skips invalid JSON and non-object JSON when its optional malformed-line callback is not supplied. The session-family usage report now passes that callback, but the shared reader's other usage consumers still call it without one. In particular, the Codex readers in `session_extract/stats.py` and `tools/jsonl-metrics.py` can produce numeric output without disclosing skipped source rows. `extract-report` may also have adapter-level parse diagnostics; this entry is about ensuring every consumer's own totals and tables carry an honest coverage status.

## Wanted

Define and implement a content-free malformed-source coverage contract for the remaining shared-reader consumers. Preserve valid rows around malformed input, disclose counts and source positions without printing row contents, and ensure the output cannot be mistaken for a complete measured total. Keep the existing default behavior only where a caller explicitly documents why it does not report coverage.

## Close when

Behavioral tests cover invalid JSON, non-object JSON, blank lines, and valid rows before and after malformed rows for each affected consumer. Each user-facing report or table clearly signals incomplete source coverage, documentation explains its status and totals, and no transcript content is exposed in diagnostics.
