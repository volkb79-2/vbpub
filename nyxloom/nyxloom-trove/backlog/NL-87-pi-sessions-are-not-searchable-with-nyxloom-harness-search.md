---
kind: backlog-entry
schema_version: 1
id: NL-87
title: "Pi sessions are not searchable with nyxloom-harness search"
status: fixed
type: "feature"
severity: "medium"
component: "session-extract"
context_estimate: "medium"
provenance: "Independent Volker review, 2026-12-09; Pi extraction now supported, while search clients remain Codex/Claude/OpenCode."
filed_by: "Codex"
filed_date: "2026-12-09"
closed_date: "2026-12-10"
closed_reason: "Pi session discovery and transcript search are implemented for explicit and default client selection, with behavioral coverage."
---

## Problem

`nyxloom-harness search` currently searches Codex, Claude Code, and OpenCode stores. Pi sessions can be extracted, listed, and reported, but are absent from both explicit client selection and the default search set. This leaves Pi controller conversations undiscoverable by query even though the adapter can read their JSONL records.

## Wanted

Add Pi session discovery and transcript-word search with the same ranking, query, and current-session behavior as supported JSONL clients. Reuse Pi's session discovery and record schema where appropriate. Preserve precise store-error reporting, avoid loading full transcripts into memory, and add tests for default/explicit client selection, record counting, malformed rows, and current-session filtering. Document the supported store roots and any limits specific to Pi.

## Priority

Medium: Pi is now a supported extraction source and review harness, so excluding it from transcript search leaves a common session-recovery path unavailable.
