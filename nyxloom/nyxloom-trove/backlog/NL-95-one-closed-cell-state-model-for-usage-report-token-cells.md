---
kind: backlog-entry
schema_version: 1
id: NL-95
title: "One closed cell-state model for usage-report token cells"
status: open
type: "enhancement"
severity: "low"
component: "harness"
context_estimate: "medium"
provenance: "Pi Open Design GitHub2 series-final review of NL-70, 2026-12-13"
filed_by: "controller"
priority: 3
filed_date: "2026-12-13"
---

## Problem

NL-70's usage report renders token-cell state in one formatter and repeats the
same distinctions as a hand-written legend line. `NO_RECORDS`, `ALL_MISSING`,
`PARTIAL`, `LATEST_OMITTED`, and measured values are implicit in separate
branches and strings, so a new state or wording change can update the renderer
and the legend independently.

## Wanted

Represent the report's count-like cell states as one internal closed model
(`NO_RECORDS`, `ALL_MISSING`, `PARTIAL`, `LATEST_OMITTED`, and a measured value),
then derive token-cell rendering and the legend from that same state model.
Keep the public JSON/schema shape and existing rendered output byte-identical.

## Close when

- One internal closed cell-state model names every token-cell state the report
  can emit.
- Token cells and the legend are rendered from that model rather than parallel
  branches and prose.
- Existing text output, JSON, and schema remain unchanged, with behavioral
  tests covering each state and the legend.
