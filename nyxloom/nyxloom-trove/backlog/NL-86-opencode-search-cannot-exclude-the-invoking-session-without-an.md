---
kind: backlog-entry
schema_version: 1
id: NL-86
title: "OpenCode search cannot exclude the invoking session without an available ID"
status: open
type: "bugfix"
severity: "medium"
component: "session-extract"
context_estimate: "small"
provenance: "Independent Volker review, 2026-12-09: OpenCode ID export and self-call shape are not verified; current search rows have no per-session file mtime."
filed_by: "Codex"
filed_date: "2026-12-09"
---

## Problem

OpenCode current-session exclusion currently depends on a session ID being present in a recognized environment variable. The repository does not establish that OpenCode exports the variable the search code recognizes. OpenCode search rows also have no per-session filesystem modification time, so the five-minute JSONL fallback cannot select the invoking OpenCode session. When no usable ID is present, the code filters the matching search call/result rows but can still return other matching records from the invoking session.

The self-call filter also recognizes fixture-backed OpenCode tool-call/result shapes that have not been verified against a real store. A store shape mismatch could leave the invocation in counts or make the documented guarantee too strong.

## Wanted

Use authoritative OpenCode documentation or a privacy-safe real-store fixture to establish how the invoking session ID and tool-call/result records are represented. Then exclude the invoking session reliably without dropping unrelated historical sessions, add tests for the no-environment-ID path and real record shape, and document the remaining boundary.

## Priority

Medium: a search can return the session that is currently issuing it, which weakens NL-80's current-session exclusion contract.

## Updates

**2026-12-10** — OpenCode IDs, known tool-call/result fixtures and activity-based fallback are documented and tested. Verifying the invoking search-call shape in a live OpenCode store remains open.
