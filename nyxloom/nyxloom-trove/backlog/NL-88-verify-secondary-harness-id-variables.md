---
kind: backlog-entry
schema_version: 1
id: NL-88
title: "Verify secondary harness ID variables for current-session search exclusion"
status: fixed
type: bugfix
severity: medium
component: session-extract
context_estimate: small
provenance: "Independent Volker review, 2026-12-09: CODEX_SESSION_ID and CODEX_THREAD_ID are recognized but not verified against Codex's invocation contract."
filed_by: "Codex"
filed_date: "2026-12-09"
closed_date: "2026-12-10"
closed_reason: "Supported current-session identity variables are documented and the tests pin the Codex thread ID contract without accepting the unsupported alias."
---

## Problem

Nyxloom recognizes `CLAUDE_SESSION_ID`, `CODEX_SESSION_ID`, and `CODEX_THREAD_ID` for current-session exclusion, but the repository has no authoritative evidence that these harnesses export those names to a child CLI process. Only `CLAUDE_CODE_SESSION_ID` is confirmed by the repository's controller integration. A missing or differently named variable leaves exclusion to the five-minute transcript heuristic, which can mistake a unique historical search invocation for the current session.

## Wanted

Verify the environment contract against authoritative harness documentation or privacy-safe invocation fixtures. Keep only names the harnesses actually provide, add tests for the supported contracts, and document caller requirements and the heuristic fallback boundary. OpenCode ID validation remains tracked separately by NL-86.

## Priority

Medium: an unsupported variable silently weakens current-session exclusion while making the recognized-name list appear authoritative.
