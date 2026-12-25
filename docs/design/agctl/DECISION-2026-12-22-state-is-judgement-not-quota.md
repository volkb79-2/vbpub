# DECISION — STATE pruning is a CONTROLLER JUDGEMENT; the tool may only act where it can PROVE obsolescence

**Date:** 2026-12-22 · **Owner:** vbpub-agctl · **Trigger:** operator correction while a role's
STATE.md was over its cap and `resume-read` served it at 31%.

## Status

Binding.

## Operator wording (verbatim)

> `STATE.md is 45,530 B against a 14,000 B cap — resume-read truncates it at 31%, so a successor would
> get old entries and miss everything important.` — this seems insane. what may be pruned, compacted,
> updated, ... is a controller / session decision, we cannot do this mechanical. - except if agctl would
> own some state entries and *can* mechanically verify it is obsolete and irrelevant now. you need to
> judge this. controller prompt/instruction need maybe updating. resume-read should not truncate but
> inform how to treat things the right way.

And, on the same day, on the handoff-insertion failures:

> `hand-assembly bypassing a verb that would have made it impossible` — sounds like we miss / need a
> update and rollout to our skills?

## The decision

1. **What STATE.md keeps is the controller's judgement.** A cap is a TARGET, never a quota. A WARN that
   names bytes is a signal to decide — never an instruction to shave paragraphs until the number fits.
   The tool must not present a mechanical edit as the required course.
2. **The tool acts mechanically ONLY where obsolescence is PROVABLE.** Today exactly one class qualifies:
   a pointer stub whose body already exists in `STATE-archive.md` (produced by `ctl persistence --move`).
   The archive is the positive control. A section that merely *looks* old, or whose content might be
   superseded, is NOT mechanically removable — and the tool must not claim it is.
3. **The reader INFORMS; it does not silently choose.** When a slice is over cap it must say which end it
   served and what it omitted (it partly does), and it must stop prescribing "shorten it" as if a byte
   count decided the content.
4. **Doctrine ships to where sessions actually read it.** A rule that lives only in a design doc or a
   controller's head does not bind. It goes into the `controller-handover` skill, and the skill is
   ROLLED OUT with `agctl skills install` (see the rollout finding below).

### Refinement — 2026-12-25: overshoot is allowed; "truncate" is the wrong word

Operator correction, verbatim:

> we explicitly do allow overshoot. numbers are just targets. any size reduction is the responsibility
> of the controller. mechanical advisement only.

This sharpens point 1/3: (a) **OVER-TARGET IS ALLOWED** — keeping a file above its cap is a valid
controller decision, not a defect; (b) **any size reduction is the controller's judgement**, never a
mechanical trigger; (c) the reader does **not** truncate as a correctness failure — it SERVES a slice
(newest / both ends by the file's declared direction), prints the over-target WARN, and **NAMES what it
omitted** (a `[... TRUNCATED: N B omitted ... (omitted below: <headings>)]` marker), so a successor sees
the loss and reads the file. Calling that "truncation" is what drove a reflex byte-shave; the settled
wording is *"the reader served the first/tail N B and named the omission"*. The mechanical relief the tool
owns stays narrow (point 2: pointer stubs whose body is in `STATE-archive.md`); otherwise the disposition
is KEEP or MOVE-a-unit-with-a-verb. The one genuine silent-loss case is a hand ASSEMBLY (an old
`tail -n +2`/`>` rewrite of HANDOFF.md), never the reader — use `ctl handoff --block-file`.

## The measured findings behind it

- **Direction, not size, was the worst part.** `ctl-compact.py` `append_state_section` writes the NEWEST
  section at the END (`merged = current + section`), while `resume-read.sh` serves STATE as a HEAD slice.
  Over cap the reader served the OLDEST sections and cut the newest — reproduced in a 7-section fixture:
  served SECTION 1–5, omitted 6–7. The real 45,530 B file had its cleared GOAL at the top precisely
  because it was written first, so the successor would have received old entries and missed the goal.
- **A blind tail-slice is NOT the fix**: hand-curated STATES legitimately put standing blocks
  (GOAL STATUS, OPEN OPERATOR DECISIONS) at the top. Direction must be derived from the file's own
  structure, not assumed. Filed as **CTL-156** with a two-fixture witness (chronological AND
  standing-block-at-top).
- **"Shorten it" was the mechanical instruction the operator rejected.** Filed with it.

## The rollout finding (second half of the operator's question)

`agctl skills check` reported the installed `controller-handover` skill as **`stale`** in
`~/.claude/skills` (8,864 B installed vs 16,025 B in the repo — missing whole sections including §5a and
the correct "PREPENDS … never append by hand"), and **`modified`** in `~/.agents/skills` (an older
version, 11,913 B). Both were overwritten from the repo and now report `current`.
**The gap is that nobody runs the check as a gate**: a skill can be months stale while its repo copy is
correct, so a session follows doctrine that was superseded. `agctl skills check` in a controller's
start-up pass (or `ctl-doctor`) would catch it. Filed as part of **CTL-157**'s rollout note.

## What a fix must satisfy

- **CTL-156:** A 7-section chronological fixture over cap serves the NEWEST and names the omitted OLDEST;
  a standing-block-at-top fixture serves the standing block; both state which end was served. A test
  that only asserts "some sections appear" is vacuous and passes today.
- **CTL-157:** A standalone prepend verb plus an ENUMERATED-contiguity refusal; a fixture reproducing the
  `tail -n +2` failure as the failing baseline. A count-based check is not a witness.

## Links

- Tickets: `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` **CTL-156**, **CTL-157**, **CTL-153**.
- Skill: `agctl/src/agctl/skills/controller-handover/SKILL.md` §1 (never-by-hand + the block-only case)
  and the size-limit paragraph (judgement-not-quota).
- Related decisions: `DECISION-decisions-vs-state-20261214.md` (what outlives STATE),
  `DECISION-2026-12-22-state-vs-project.md` (state is the conversation, docs are the project).
