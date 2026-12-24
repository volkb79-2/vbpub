# DECISION — the `agctl` role's state is migrated LAST, by an agent that re-reads it in full

- **Status:** binding
- **Date:** 2026-12-24
- **Decided by:** operator (session `vbpub-harness-audit`), verbatim below
- **Context:** the per-project state migration (`GOAL-migration-2026-12-23.md`, definition-of-done
  item 2), executed by the `harness-audit` controller — the one that is itself rewriting the
  controller tooling.

## The decision

The `agctl` role is migrated **after every other role**, not in project-name order.

## Operator's words (verbatim)

> the agctl controller itself is a special case as it has overlap with your work. you have been
> working hours on agctl and controller scripts so agctl controller's work and state might be
> stale/superseded/already done now. you need to put special care when migrating agctl, to read
> files in full and update all agctl state files so it align with your finished work. so you need
> to migrate/update agctl last i think.

## Why it is a rule and not a preference

`agctl` is the role whose project IS the controller tooling. Its state files describe the state of
the very code this session is changing, so its records go stale **by construction** whenever the
tooling moves:

- its `plan.yaml` items can be **already done** under a different label (the tool shipped from
  another role's commit), which is the `backlog-heading-is-a-claim-not-a-fact` failure — a status
  read from a plan is a claim to MEASURE, not a fact to copy;
- its `PRIME.md` and `STATE.md` can name slices, verbs or rules that this session **removed**
  (e.g. the PROGRAM slices retired by CTL-190), which is the `ask-the-readers-rule-not-an-echo`
  failure — a prime that restates the reader's slice list drifts from the reader;
- its `HANDOFF.md` (measured 2026-12-24: **407,990 B, and HOLES** — `ctl handoff --check` reports
  missing `#28,41,42,44,46,62`) cannot even accept a new block until the sequence is repaired, so
  migrating it is a repair job, not a prepend.

Migrating it early would therefore write a **fresh-looking** state file whose content is older than
the migration itself — the exact opposite of the goal.

## How to apply

1. **After** every other role is migrated AND the tooling change that touches agctl is committed and
   gated. Migrating agctl against a moving reader is wasted work by definition.
2. **Read every agctl state file in full** — `STATE.md`, `STATE-archive.md`, `HANDOFF.md`,
   `DECISIONS.md`, `plan.yaml`, `PRIME.md`, and the `DECISION-*.md` files beside them. Do not page
   it or sample it: the stale claim is precisely the entry nobody looked at.
3. **Check each claim against the code, not against the plan.** An item marked `open` whose verb
   already exists is `done` with that commit as `evidence`; an item marked `done` whose verb was
   REMOVED by this session is not done, it is reversed. Cite `file:line` or a commit sha for each.
4. **Update all agctl state files in the same pass** so they agree with each other and with the
   finished tooling: `PRIME.md` must describe the reader's CURRENT slices (never the slice list it
   used to have), `plan.yaml` statuses must match measured reality, `DECISIONS.md` keeps the binding
   rules with their implemented-in hashes, and `HANDOFF.md` gets its sequence repaired before any
   new block is prepended.
5. **Move superseded detail to `STATE-archive.md`** rather than shaving it (the cap is a target —
   `DECISION-2026-12-22-state-is-judgement-not-quota.md`), and see
   [[prune-by-durable-home-not-byte-count]]: a section is relocated to where it is READ, not
   deleted because it is large.

## Related

- `GOAL-migration-2026-12-23.md` — definition-of-done items 2 and 6 (per-role report).
- `DECISION-2026-12-22-state-is-judgement-not-quota.md` — the cap is a target; a controller decides
  what to prune.
- `MIGRATION-AGENT-BRIEF.md` — the per-role brief this decision modifies for `agctl` only.
- CTL-190 — the PROGRAM-slice removal that makes agctl's records stale in the first place.
