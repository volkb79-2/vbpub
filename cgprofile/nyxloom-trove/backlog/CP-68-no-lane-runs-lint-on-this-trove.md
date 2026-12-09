---
kind: backlog-entry
schema_version: 1
id: CP-68
title: "No lane runs `nyxloom lint` on this trove, so 53 backlog findings (26 of them slug-length, 22 missing closed_reason) accumulated unnoticed"
status: open
type: "bugfix"
severity: "medium"
component: "guard"
context_estimate: "small"
provenance: "cgprofile trove lint cleanup 2026-12-09 (operator asked for the slug errors to be fixed 'also for older things so we are clean'); every finding was pre-existing on origin/main, and run-gate.toml named nyxloom only in prose"
filed_by: "vbpub-hostobs sub-controller"
spec_owner: "run-gate.toml (lane declaration); nyxloom-trove/nyxloom.toml [gates]"
priority: 2
filed_date: "2026-12-09"
---

## Dependency resolved (2026-12-09)

NL-90 landed the same day: `type` now accepts the six values the estate writes, so this trove lints clean (`nyxloom lint` from `cgprofile/` exits 0, measured against the repo source). The five findings that could not be fixed without relabelling a record are therefore gone for the right reason, and the remaining work in this entry is only the lane.

## Problem

`nyxloom lint` on this trove reported **53** `BLG2` errors, and every one of
them was already on `origin/main`. Nothing regressed; nothing noticed either,
because no registered lane runs the lint. `run-gate.toml` mentions `nyxloom`
only inside comments describing intent.

The two clusters are both mechanical and both were fixed by hand:

| cluster | count | what it was |
|---|---|---|
| slug longer than 63 characters | 26 | `_SLUG_RE`'s bound (63) is not in the message, so the renames needed the regex read first |
| `status: fixed` without `closed_reason` | 22 | the schema requires a reason for a terminal status; each entry's own body carried the `FIXED <date> (<commit>)` line the reason was derived from |

A trove whose lint nobody runs does not stay clean, it becomes unread; and the
first person to run it by hand meets a wall of findings they cannot tell from
regressions.

## Wanted

Register a lane that runs `nyxloom lint` against this trove, so red is a lane
verdict rather than a discovery. Two shapes, either acceptable:

1. a lane in this project's `run-gate.toml` (a `command` lane calling
   `nyxloom lint` from the cgprofile directory; it is seconds of work and needs
   no container beyond the declared environment); or
2. `estate-lint/suite` — the estate-wide home for cross-project graph and
   provenance checks — if the answer is "every trove, one place", in which case
   the cgprofile lane is unnecessary and the estate rule should say so.

The lane must fail on the lint's exit status, not on a grep of its output, and
it must run against the worktree being judged so a stale installed copy cannot
answer for the tree.

## Open dependency

Five findings cannot go green until the vocabulary is widened: `type: docs x2`,
`cleanup x2`, `decision x1` are outside the schema's `feature|bugfix`
(NL-90 in nyxloom). Until NL-90 lands, either the lane carries those five as a
named, counted exception (never a bare "known failures" filter) or the lane is
registered after NL-90. Relabelling the five entries is not an option: it would
satisfy the validator by mislabelling the records.

## Tests

- The lane runs and is red when a fixture entry breaks a rule (a slug of 64
  characters and a `fixed` entry with no `closed_reason` are the two cheapest).
- The lane is green on the tree after the 2026-12-09 cleanup plus (once NL-90
  lands) the five widened types.
- `nyxloom backlog index` idempotence is worth asserting in the same lane:
  a regenerated `INDEX.md` that differs from the committed one means somebody
  edited entries without regenerating it.

## Priority

Medium: the trove is readable today (48 of 53 are fixed), but without a lane the
next drift is invisible again, and the same 53 findings took an hour to
reconstruct by hand.
