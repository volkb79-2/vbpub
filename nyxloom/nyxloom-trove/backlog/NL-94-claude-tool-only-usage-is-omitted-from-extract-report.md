---
kind: backlog-entry
schema_version: 1
id: NL-94
title: "Claude tool-only usage is omitted from extract-report"
status: open
type: "bugfix"
severity: "medium"
component: "harness"
context_estimate: "medium"
provenance: "Pi Open Design GitHub2 review R24 of NL-70, 2026-12-12"
filed_by: "controller"
priority: 3
filed_date: "2026-12-12"
---

## Problem

Claude `extract-report` builds rows from rendered events. With the default
`tool_calls="none"`, an assistant message containing usage and only an ordinary
`tool_use` block can produce no event and therefore no row. Its usage exists in
the source ledger, but neither an owning row nor an `usage_unowned` row exists
for it. The call and its tokens disappear from the report without a disclosure,
while `extract-usage` counts the source message. The existing unowned counter
covers only messages that produced a row.

## Wanted

Make every usage-bearing Claude message visible in the report accounting, even
when it produced no rendered event. Prefer emitting a content-free
`api_call`-style row, as the Pi adapter does, so call and token totals remain
aligned. If the event-only row contract must remain, expose an explicit
content-free no-row omission count in JSON, text, and CSV and mark the affected
totals accordingly. Keep row identity, duplicate handling, and privacy rules
consistent with the existing usage ledger.

## Close when

A behavioral fixture contains an assistant message with recorded usage and only
a non-`AskUserQuestion` `tool_use` block, followed by a normal assistant
message. `extract-report` counts the first message exactly once or explicitly
reports it as excluded in each output format; no output silently omits it.
The contract, aggregate behavior, and distinction from boundary-only
`usage_unowned` rows are documented, and the registered gate passes.
