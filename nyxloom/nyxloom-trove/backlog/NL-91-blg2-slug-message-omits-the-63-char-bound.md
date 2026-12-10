---
kind: backlog-entry
schema_version: 1
id: NL-91
title: "BLG2 slug refusal says \"must be kebab\" for a valid kebab slug that is only too long, so the reader is sent after the wrong cause"
status: open
type: bugfix
severity: low
component: nyxloom-lint
context_estimate: small
provenance: "cgprofile trove lint cleanup 2026-12-09: 26 of the 53 BLG2 findings were 64+-character slugs that are valid kebab; the message named a rule they already satisfied."
filed_by: "vbpub-hostobs controller"
filed_date: "2026-12-09"
---

## Problem

`_check_stem` (`src/nyxloom/backlog_entries.py`, the `BLG2` slug check) folds
three different conditions into one message:

```python
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
...
if (not stem.startswith(entry_id) or not slug or not _SLUG_RE.match(slug)):
    message=(f"filename stem {stem!r} must be <id>-<slug> with kebab slug (id {entry_id!r})")
```

`_SLUG_RE` enforces a **63-character bound** (`{0,62}` after the first
character) as well as the kebab alphabet. A slug that is lowercase, digits and
hyphens but 64 characters long therefore fails a rule it visibly satisfies, and
the message tells the reader to make it kebab — which it already is. The
reader's next move is to look at the characters, find nothing wrong, and
conclude either that the rule is broken or that lint is noise.

This is the estate's "a check is only as strong as what it actually compares"
shape in its mildest form: the condition is right, the message names a
different condition. Measured in cgprofile on 2026-12-09, 26 of 53 findings were
exactly this. The renames that fixed them were only possible because the bound
was recovered from `_SLUG_RE` by hand.

## Wanted

Three messages, one per cause, each naming the value the reader has to change:

- stem does not start with the entry id: `filename stem 'X' must start with
  '<id>-'`;
- slug is empty or not kebab: name the offending slug and the alphabet
  (lowercase `a-z`, digits, `-`, no leading `-`);
- slug is kebab but too long: `<id> slug is N characters; the bound is 63`,
  naming the bound as a number and, in the same line, where it comes from
  (`_SLUG_RE`). A reader who sees the number can shorten the slug; a reader who
  sees "kebab" cannot.

Keep the rule code `BLG2` and the severity: consumers and troves already gate on
those, and a renamed rule would be a compatibility change for every trove.

## Tests

- One fixture per cause, asserting the message names that cause and not the
  others (a 63-character kebab slug passes; a 64-character one reports the
  length bound, not "kebab").
- A fixture asserting the reported number is derived from `_SLUG_RE` (its
  group bound), so a future change to the regex cannot leave the message
  stating an old bound — the cheap way to repeat this defect.

## Priority

Low: nothing is misjudged; the cost is a misleading message that makes a
mechanical fix look like a judgement call, which is how it survived long enough
to accumulate 26 instances in one trove.
