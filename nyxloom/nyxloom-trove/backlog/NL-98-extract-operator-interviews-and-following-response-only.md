---
kind: backlog-entry
schema_version: 1
id: NL-98
title: "extract: a deterministic \"operator interviews + following response only\" view (prose-only must honour --answer-length, keep INTERVIEW options + answers, drop [STOP: tool-call-rejected] lines)"
status: open
type: enhancement
severity: medium
component: harness
context_estimate: medium
provenance: "harness-audit controller measurement 2026-12-25 on nyxloom-harness 0.13.1.dev7954+g61e67476f (old agctl controller sessions f3ed8304 and 5c5f14c4)"
filed_by: "controller (harness-audit)"
priority: 3
filed_date: "2026-12-25"
---

## Problem

A controller asked to preserve operator design-goal interviews from a long session needs ONE
deterministic view: every OPERATOR turn, every AskUserQuestion (question, options, answer), and the
assistant's following summary/response — with tool calls/results dropped and only short gap markers.
`nyxloom-harness extract` has no such view, and the pieces it has contradict each other when combined
(each number below was measured on the old agctl controller session `f3ed8304-31de-4486-a5f6-cb3a34488e19`
and its successor `5c5f14c4-9d9b-486b-9e9e-f8d693a6b7ee`; a 1.7 MB hand-written post-filter was needed to
produce the list, reading 2696 of 3875 blocks).

## Observed vs wanted

Wanted: OPERATOR turns + AskUserQuestion Q&A (question, options, answer) + the assistant's following
summary/response, no tool calls/results, no `[STOP]` lines, no API/compaction markers.

Observed:

- **`--prose-only` IGNORES `--answer-length`.** `--profile all --prose-only --no-color` with
  `--answer-length 180/400/600/800` gives 1,676,723 / 1,420,175 / 1,404,374 / 1,396,986 bytes — it keeps
  short one-liners regardless; the option is applied only in `select.decide()`, which prose-only bypasses
  (`watch.py:164 format_all` keeps every prose event).
- **`--prose-only` drops INTERVIEW formatting** (question line only, no options, no answer line) because
  `watch.items()` is not used.
- **`--tool-errors hide` is refused for pi** (`--tool-errors is not supported for 'pi' yet`) while
  `--prose-only` on pi works.
- **With `--profile operator-review` (default) the budget stops the backward walk at the newest epoch
  only** unless `--epochs all --max-checkpoints -1 --max-words -1`; the default gives only the tail
  (3,445 B of `5c5f14c4`) and prints `[older session content exists but was not included -- word budget reached]`.
- **`[STOP: tool call rejected by the harness...]` lines are emitted even with `--tool-errors hide`**
  (12 in f3ed8304); `--prose-only` hides them but then loses interviews-as-options and answer-length.
- **No way to select "operator turns only" or "operator turn plus its following response"** — the
  operator-review profile keeps mid-work asides.

## Wanted

- An option (e.g. `--only operator+interview+response`, or a profile) that emits OPERATOR turns,
  INTERVIEW blocks with question line, options and the chosen answer, and the assistant response that
  follows each.
- `--answer-length` (or an equivalent `--min-answer-length`) that applies to `--prose-only` AND to the
  non-prose profiles, so short asides can be dropped in both modes.
- Option `--hide-stop-markers` (or make `--tool-errors hide` also hide the `[STOP: ...]` notice lines)
  so ignored-refusal lines do not get pasted into a preserved record.
- Status parity: `--tool-errors hide` should work for pi sessions, or tell which profiles/options
  apply.

## Evidence command

```
extract f3ed8304 --profile all --prose-only --answer-length 180 | wc -c        # 1,676,723 (no filtering)
extract f3ed8304 --profile operator-review --tool-errors hide --answer-length 180 | wc -c   # 1,697,877; STOP lines still present
```

The post-filter that produced the usable extract is described in
`.controller-state/harness-audit/PREP-agctl-triage-20261225.md` §4.

Related: NL-97 (pressure verb over the same transcript reader); the harness-audit controller's
old-agctl triage (2026-12-25).
