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

The usage-report `_table_cell` and CLI `_terminal_safe` independently sanitize
text, while the usage-report tests copy `_table_cell`'s character loop into
`_escaped_table_value` to construct expected output. Their policies are
asymmetric: the table boundary visibly escapes `Cc` (`\r`, `\n`, and `\t`
for CR, LF, and TAB; other controls as `\xhh`), `Zl`, `Zp`, and `Cs` as
`\uXXXX`, and escapes `|` as `\|`, but leaves `Cf` unchanged (so U+202E
remains in emitted text). The `_terminal_safe` stage
replaces C0/C1 controls and `Cf` format characters other than U+200C and U+200D
with U+FFFD, but does not replace `Zl`, `Zp`, or `Cs`. Its one-line caller
collapses whitespace before sanitizing, so separators such as U+2028 and U+2029
may already be normalized there. Separate implementations and a copied test
expectation can drift, so one output boundary can miss a safety fix applied to
another.

## Wanted

Introduce a shared text-safety classification/helper in
`session_extract/display.py` and use it at the usage-report table-cell and CLI
one-line terminal boundaries, with an explicit policy for each boundary.
"Shared" must not impose one identical unsafe-character set: table cells keep
their visible escapes for `Cc`, `Zl`, `Zp`, and `Cs` while leaving `Cf`
unchanged; `_terminal_safe` keeps replacing C0/C1 and `Cf` other than U+200C
and U+200D, without replacing `Zl`, `Zp`, or `Cs`. Callers may normalize
whitespace before invoking that terminal policy. Escaping `|` for the table
remains a thin format wrapper around the shared safety handling. Keep current
emitted output unchanged. Tests should assert emitted table and terminal
boundary behavior rather than copying the helper's classification or escaping
logic.

## Close when

- Both output boundaries use the shared safety classification/helper in
  `session_extract/display.py`, with distinct table and terminal policies.
- Behavioral assertions check the strings emitted by the table boundary and
  `_terminal_safe`: table control and pipe escapes plus a bidi/`Cf` case
  (U+202E is still emitted unchanged); terminal line-separator and surrogate
  cases (U+2028, U+2029, and a `Cs` such as U+D800 pass through unchanged at
  this stage) plus the existing replacement behavior for controls and `Cf`
  while preserving U+200C and U+200D.
- Tests no longer duplicate the table-cell character-classification loop to
  construct expected output.
- Existing table and terminal output remains byte-identical, and the registered
  gate passes.
