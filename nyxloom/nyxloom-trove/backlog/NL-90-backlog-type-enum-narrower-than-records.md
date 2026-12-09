---
kind: backlog-entry
schema_version: 1
id: NL-90
title: "backlog `type` is a two-value closed enum while troves write five values, so the validator rejects valid records"
status: fixed
closed_date: "2026-12-09"
closed_reason: "Widened the closed vocabulary to the six values the estate writes (feature, bugfix, docs, cleanup, decision, enhancement) in the schema, the wizard and the CLI registry, with tests that compare the three declarations by reading them and a docs test that every value appears in a user-facing document; merged 2026-12-09 (branch nl90-type-vocabulary, lane tester-unified PASS on v1001). cgprofile then lints clean with no relabelled entry."
type: bugfix
severity: medium
component: nyxloom-lint
context_estimate: small
provenance: "cgprofile trove lint cleanup 2026-12-09: after the slug and closed_reason clusters were fixed, the only remaining BLG2 findings in cgprofile (5 of an original 53) were `type` values the schema forbids."
filed_by: "vbpub-hostobs controller"
filed_date: "2026-12-09"
---

## Problem

`backlog-entry.schema.json` declares

```
"type": {"enum": ["feature", "bugfix"]}
```

while the estate's troves write more than two. A count over every tracked
backlog file in vbpub on 2026-12-09 (`.worktrees/`, `artifacts/` and build
copies excluded) gives

| value | entries |
|---|---|
| `feature` | 4080 |
| `bugfix` | 3581 |
| `docs` | 114 |
| `cleanup` | 99 |
| `decision` | 55 |
| `enhancement` | 23 |

Every entry in the last four rows fails BLG2 with
`type: 'docs' is not one of ['feature', 'bugfix']`. Nothing has to be wrong
with the entry: an entry that records a documentation change, a cleanup, or a
recorded decision is rejected because the vocabulary has no word for it. This
is a **superset refusal** in the estate's sense: the refusal's condition also
matches an ordinary, legitimate state, and the only way to satisfy it is to
relabel the record into a category it is not.

The consumer-visible effect in cgprofile was that a trove-wide `nyxloom lint`
could not go green without lying about five entries
(`docs` x2, `cleanup` x2, `decision` x1). They were deliberately left red
rather than relabelled.

## Wanted

One of two, decided as a product call:

1. **Widen the enum** to the vocabulary the troves actually use
   (`feature`, `bugfix`, `docs`, `cleanup`, `decision`, `enhancement`), or a
   documented subset of it; or
2. **Make `type` a documented free string** with a recommended set, so a trove
   can name a new kind of work without a schema release.

Recommendation: (1), because the six words are descriptive and stable, they
carry meaning for filtering, and they were adopted independently by several
troves without coordination. (2) is the smaller schema change but it removes
the check rather than widening it.

Whichever is chosen, the closed vocabulary must be widened **wherever it is
declared**, or the CLI and the validator will disagree:

- `src/nyxloom/schemas/backlog-entry.schema.json` (the enum above, and the
  installed copy under `site-packages/nyxloom/schemas/` follows on install);
- `src/nyxloom/backlog_wizard.py:25`, the wizard's `TYPE_CHOICES`;
- `src/nyxloom/cli_registry.py:655`, the CLI's `type` choices.

## Tests

- A schema test that every value of the enum round-trips through the loader, so
  the wizard, the CLI and the schema cannot disagree (a third copy of the
  vocabulary is exactly how this drifted).
- A lint fixture per new value: an entry with `type: docs` is accepted, and an
  unknown value (`type: doc`) is still refused with the value named.
- The estate rule from AGENTS.md applies to this change as to any other
  closed-vocabulary change: every value a consumer must type appears in the
  README, the DESIGN-GUIDE and CONSUMERS.md, and a test can go red if one does
  not.

## Priority

Medium: the data is valid and the validator is wrong, so no trove is
endangered; the cost is that a trove-wide lint cannot be green, which is how a
lint stops being read at all.
