---
kind: backlog-entry
schema_version: 1
id: NL-89
title: "Add Pi support to nyxloom-harness extract-debug"
status: fixed
type: feature
severity: low
component: session-extract
context_estimate: small
provenance: "Independent Volker review, 2026-12-09: Pi is supported by extraction, listing and reporting, while extract-debug remains Claude Code only."
filed_by: "Codex"
filed_date: "2026-12-09"
closed_date: "2026-12-10"
closed_reason: "Pi extract-debug support was already implemented and is verified by the registered behavioral suite; the backlog entry was stale."
---

## Problem

Pi sessions can be extracted, listed, followed and reported, but `nyxloom-harness extract-debug` does not provide Pi-specific selection diagnostics. When investigating a Pi extraction boundary, users must inspect the raw JSONL or use a different harness's diagnostic surface.

## Wanted

Define the Pi-specific selection diagnostics that `extract-debug` should expose, including how record-order bounds and Pi's flat session model are represented. Add the adapter path and behavior tests, then update the generated CLI surface and user documentation.

## Priority

Low: ordinary Pi extraction works; this would make troubleshooting consistent across supported adapters.
