---
kind: backlog-entry
schema_version: 1
id: NL-96
title: "Shared text-boundary sanitization for session reports"
status: open
type: enhancement
severity: low
component: harness
context_estimate: medium
provenance: "Pi Open Design Volker high follow-up series review, 2026-12-13 (design critique)"
filed_by: "controller"
priority: 3
filed_date: "2026-12-13"
---

## Problem

The usage-report `_table_cell` and CLI `_terminal_safe` independently classify
unsafe text, while the usage-report tests copy `_table_cell`'s character loop
into `_escaped_table_value` to construct expected output. The table renderer
uses visible escapes for control and separator characters; one-line terminal
output replaces unsafe controls and format characters with a replacement
glyph. Separate implementations and a copied test expectation can drift, so
one output boundary can miss a safety fix applied to another.

## Wanted

Introduce a shared text-safety classification/helper in
`session_extract/display.py` and use it at the usage-report table-cell and CLI
one-line terminal boundaries. Preserve their format-specific behavior:
table cells keep visible escapes, one-line terminal output keeps the
replacement-glyph behavior, and escaping `|` for the table remains a thin
format wrapper around the shared safety handling. Keep current emitted output
unchanged. Tests should assert emitted table and terminal behavior rather than
copying the helper's classification or escaping logic.

## Close when

- Both output boundaries use the shared safety classification/helper in
  `session_extract/display.py`.
- Behavioral tests assert table-cell visible escapes, table pipe escaping, and
  one-line terminal replacement behavior for the relevant control, format,
  separator, and surrogate characters.
- Tests no longer duplicate the table-cell character-classification loop to
  construct expected output.
- Existing table and terminal output remains byte-identical, and the registered
  gate passes.
