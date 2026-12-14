# DECISION — decisions outlive state; triggers come from the tool, trimming from the controller

**Date:** 2026-12-14 · **Status:** BINDING (operator, this session) · **Owner:** vbpub-agctl
**Supersedes:** the assumption that `STATE.md` is where decisions live (handoff blocks #12-#15 and `ctl compact`'s
STATE rotation treat a rotated section as gone).

## 1. The operator's correction, verbatim

> "`the decisions live in STATE` is this useful? state sounds more like things that happened and get stale. decisions
> should persist until revoked or changed. so trimming state is fine, trimming decisions only when they already resulted
> in code and docs and guidelines."

> "btw, we do need to some auto-trim/archiving for our controller files, the controller could decide about content, but
> the trigger/incentive has to come from our tool. and it should not be hard boundries like a controller 'i have to
> rewrite to save 300 words'"

## 2. What is wrong with the current shape

`STATE.md` holds three different kinds of text and `ctl compact` rotates all of them as one blob:

| kind | example | lifetime |
|---|---|---|
| **event** | "gate PASS `c227c4b66` at 06:32, mutants killed" | stale as soon as it is superseded; safe to trim aggressively |
| **measurement** | "fill 190k on 1b51f133; `final_context=0` because cache_creation is 0" | useful until the tool reports it itself; then re-derivable |
| **decision / constraint** | "delete the aliases, pin `ANTHROPIC_MODEL`; never relabel" | **valid until revoked or changed** |

Only the third kind has a lifetime longer than the file. Rotating it into `STATE-archive.md` on a byte cap makes the
successor read the archive or re-derive the decision — which is exactly the re-orientation cost the context lifecycle
program exists to cut. And a decision that has already landed in code, docs or guidelines is a *fourth* thing: a
**pointer**, because the artefact now enforces it.

So: trimming STATE is fine (it is mostly events and measurements). Trimming DECISIONS is only fine once each one has
**an artefact that carries it** — a commit, a doc section, a guideline in a role template, or an explicit revocation.

## 3. The rule

1. **Decisions live in their own file, never inside the rotating STATE blob.** One decision = one entry, with a
   `status` from a closed set: `binding` / `superseded-by` / `implemented-in` / `revoked`.
2. **A decision is removed from the live decision file only when one of these is true**, and the entry records WHICH:
   - `implemented-in: <path or commit>` — the code/doc/guideline now enforces it and says so;
   - `revoked: <reason>` — the operator withdrew it;
   - `superseded-by: <id>` — a later entry replaced it (and that later entry is present).
   Anything else is not a removal reason. Age is never a removal reason.
3. **The tool supplies the trigger and the incentive; the controller supplies the judgement.** The controller must never
   be told "rewrite to save 300 words". It is told *what* is over-share and *which class* is over-share, and it decides
   what to keep. The incentive is a periodic, mechanical signal — not a hard cap that forces rewriting prose to fit.
4. **Hard caps stay where they are read, not where they are written.** `resume-read.sh` is a *reader* and must have a
   cap (it loads into a successor's context). A writer cap is what produces "invent a shorter wording to fit".

## 4. Consequences for the tooling (implemented with this decision)

- `ctl-hygiene.sh` gains **three rules** that separate the classes instead of measuring one blob:
  - `D1` **decision file over-share**: the live decision file's bytes exceed a share of the resume-read budget;
  - `D2` **unimplemented accumulation**: entries whose text names an artefact but carry no `implemented-in`, or that
    are older than a share-budget *and* still `binding` — the "is this still needed?" prompt;
  - `D3` **decision buried in STATE**: a STATE section containing binding-decision language ("DECIDED", "BINDING",
    "must", "never", "supersedes") that has no matching entry in the decision file — the drift guard, because
    handoff prose is where decisions get lost.
- `ctl compact` keeps rotating STATE by whole sections (that is the read cap) but **stops treating a rotated decision
  as gone**: when a rotated section matches `D3`, it is reported in the compaction JSON so the controller can move it
  into the decision file before it leaves the live file.
- The trigger is **report-only**, exactly like `ctl-hygiene.sh` today: it never edits, never moves, never creates.
  `ctl-doctor.sh` runs it, so the incentive arrives on every doctor pass and in every handoff's read-back.

## 5. Where the new files live

- `~/controller-state/<name>/DECISIONS.md` — the live decision file: newest first, one `## DEC-NNN` entry each,
  with a `status:` line. Shared-format across the estate (the format lives in `docs/BACKLOG-FORMAT.md`'s sibling
  section, not in each controller's prose).
- `<name>/DECISIONS-archive.md` — implemented/revoked entries, exact text, with the pointer line the archive
  convention already uses.
- `STATE.md` stays what it is now: events and measurements, freely rotatable.

Migration is not retroactive: existing STATE sections stay until they rotate; new binding decisions go to `DECISIONS.md` from
today. The `D3` rule finds the old ones that matter.
