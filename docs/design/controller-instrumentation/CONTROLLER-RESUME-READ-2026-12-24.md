# The controller resume read — what a successor receives, and the rulings that shaped it

- **Status:** current design record (supersedes the slice list embedded in
  `docs/design/ctlstat/REQUIREMENTS.md` for the read's SHAPE)
- **Date:** 2026-12-24
- **Owner role:** `harness-audit` (the controller/agctl tooling estate)
- **Audience:** a future controller of ANY role, and a maintainer of `scripts/controller/`.

This is the **project** record of the pre-migration shaping work on the controller toolchain. The
controller's own `DECISIONS.md` is the routing table for `harness-audit`; THIS file is the durable
copy that outlives the session, the state directory and the role.

## 1. The one command and its single contract

`scripts/controller/resume-read.sh <role>` prints — in ONE tool call, each slice under a header
carrying its size and cap — the minimum a restarted controller needs:

| role | slices |
|---|---|
| ANY role | its own `PRIME.md` (`$state/<role>/PRIME.md`, else the configured `$state/$PROGRAM/PRIME-<role>.md` as the **fallback**), its own `<role>/plan.yaml` |
| `main` | the above, plus the newest `RESUME HERE #N` block of `HANDOFF.md` + its `(#N …)` update lines, the last 3 sections of its frozen decisions archive, `git log --oneline -8 origin/main`, the worktree count |
| a project role | its `STATE.md`, its `DECISIONS.md` when present, the newest `HANDOFF.md` block **when the file has one** (the file decides, never a list), its successor handover only when newer than `STATE.md`, and its plan |

**Caps are configuration, not code.** Every cap is `RESUME_READ_CAP_<SLICE>` in
`scripts/controller/.env.controller`; `fit_caps` scales the set proportionally when their sum would
exceed `RESUME_READ_TOTAL` (28,000 B — the Bash tool persists output above ~30,000 characters, and a
persisted file turns the one-call orientation into a second read). The arithmetic is mirrored ONCE in
`ctl-compact.py` (`fit_caps`/`effective_cap`) so that `ctl compact`, `ctl persistence` and
`ctl-hygiene.sh` report the cap a successor's read **actually applies**, never the declared one.
`resume-read.sh` is the runtime authority and a test pins the two against one role's real geometry.

## 2. Ruling: a role's OWN state always wins, and `main` is a role like every other

- A `main` "could exist, but it would be a controller like every other, just having different
  tasks. no special deviating persistence" (operator, 2026-12-23). So `main` follows the SAME prime
  resolution as the twelve project roles: its own `$state/main/PRIME.md`, then the configured
  fallback. **No session directory ever supplies a prime** — not for `main`, not for any role.
- This ruling overturned TWO earlier designs of ours (CTL-186 → CTL-187 → CTL-188). The first routed
  `main`'s prime through `session_dir main`, which honours the EXPORTED `CTL_SESSION_DIR` before the
  index; the pi launchers export it on every pane, so `main` read **another role's PRIME as its own
  rules** (reproduced). The lesson is general: **when a helper resolves "the role's directory", know
  which carrier it trusts before trusting the helper.**
- The **fallback stays** while `rollback` is live and has no own prime. Removing it now would
  silently un-prime a running controller.

## 3. Ruling: `PROGRAM-*/PROGRAM.md` is NOT served to any role (CTL-190)

The file was ONE artifact of the single-controller era:

- `§1-7` (9.4 KB): 2026-11-24 binding operator decisions, process rules, and a `T0-T7` owners table.
- `§8` (187.6 KB, 95%): an append-only milestone log from 2026-11-24 to 2026-12-05, ending on an
  `AWAITING OPERATOR` cmru question that nothing else holds.

Its remaining role was **gone**: twelve of thirteen roles read their own `PRIME.md`. What survived
was the harm — every role, on every resume, was handed a 2026-11-24 world-view as its orientation. A
`core` or `edge` controller was told about topical owners and a pre-migration merge discipline that
predated its own state directory.

**The defect was in the READER, not in the directory.** `read_main` served the `§8` tail and
`read_topic` served both the `## 1-3.` headings and the `§8` tail. Those two slices are now removed
from both functions, and `RESUME_READ_CAP_SECTION8` / `RESUME_READ_CAP_HEADINGS` are gone from
`.env.controller` and from the mirror's `READ_SLICE_KEYS`/`MAIN_SLICES`/`TOPIC_SLICES`.

**What this changed arithmetically** (measured): the decided-topic shape's declared sum fell
29,200 ← 32,000, so the freed 2,800 B went back to the slices that remain and **every effective cap
rose**: STATE 12,250 → 13,424, plan/successor 1,312 → 1,438, block 3,500 → 3,835, prime 2,625 →
2,876, updates 1,050 → 1,150, decisions 3,500 → 3,835. The plain-topic shape (no `DECISIONS.md`) now
sums to 25,200 against a 28,000 total, so **it is no longer scaled at all** — previously it summed to
exactly the total. Five tests pinned the old numbers; three of them additionally moved their
fixtures, because a fixed 3,800 B block that used to sit *outside* the effective cap came to sit
*inside* it and the arm went silent on a defect that still existed.

**The file is preserved, not deleted.** The whole of it is tracked verbatim at
`PROGRAM-2026-11-24-FROZEN.md` (198,830 B; the `§8` region's sha256 is identical before and after).
The DIRECTORY stays for now: `PRIME-rollback.md` lives only there, and deleting it would un-prime a
LIVE controller. Retirement is "LAST or never" — see
`DECISION-agctl-migrates-last-20261224.md` and the `rollback` rule.

## 4. Ruling: a handover block's END is decided by the block's own style (CTL-189)

`resume_block` ended a block at ANY `^## ` line. A controller may state `FIRST ACTION` and
`READ FIRST` as section HEADINGS — that is a legitimate and common shape — so the very heading that
INTRODUCES the first action was read as the block's END. Measured on a real 4,308 B block: **295 B
served, with no WARN**, because the truncated body never reached a cap.

Worse, `ctx-hooks.py:read_order` carried the same predicate and had no end bound at all, so the
session-start greeting handed the pane **neither** `FIRST ACTION` nor `READ FIRST`.

The fix is ONE rule shared by both consumers, and it reads the block's OWN vocabulary:

- a block is **divider style** iff it contains a `## FIRST ACTION` / `## READ FIRST` heading;
- divider style ⇒ every `## ` inside is CONTENT; only the next `## RESUME HERE #N` or a LEVEL-1
  `# ` ends it;
- otherwise (plain style) ⇒ the next `## ` ends it, as before.

Anchoring on the block contract's own two labels means a writer's section names never have to be
known by the reader, which is the difference between a rule and a vocabulary list that drifts.

## 5. The witness discipline this arc settled

Every rule above ships with a witness that dies on **its own** mutant, and the mutants live in
`scripts/controller/tests/mutate-sources.py` under the suite's mutation gate:

- `resume-read-program-headings.sh` restores the `## 1-3.` headings slice → dies on the topic arm.
- `resume-read-program-section8.sh` restores the `§8` tail → dies on main's arm.
- the CTL-186/187/188 prime mutants (preference, exported-dir, session-dir, no-fallback) each die on
  their own arm; the two CTL-190 mutants are per-half for the same reason.

**Three traps, each measured here, each initially GREEN on its own bug:**

1. A `not_contains` arm passes vacuously if the fixture has nothing to print. The CTL-190 arms are
   asserted against a `PROGRAM.md` that genuinely contains a `## 1-3.` block and a 60-line `§8`, so
   the absence is proven against a file that would satisfy it.
2. A fixed byte fixture DISARMS a cap arm when the cap moves: a 3,600 B block under a 3,500 B cap
   witnesses the defect; the same 3,600 B under the raised 3,835 B cap witnesses nothing. Derive the
   fixture from the authority (`authority_cap`) instead of restating the number.
3. `python3 tests/test-ctl-compact.py` exits **0 without running a single test** — it is pytest-only.
   A silent green that looks like a pass. The suite runs it through the mutation lane, which is why
   this trap does not bite there; a hand-run does.

## 6. Operator decisions recorded here rather than only in controller state

Verbatim, because these bind future controllers:

- 2026-12-22 — decisions must reach the project's canonical docs: "be sure to not only write our
  dicussion results to controller state, this should probably go to projects cannonical docs. -
  controller state is only our conversation, we did make decisions that belong in the project."
- 2026-12-22 — STATE pruning is judgement, not a quota: "what may be pruned, compacted, updated, …
  is a controller / session decision, we cannot do this mechanical." The cap is a TARGET.
- 2026-12-23 — "a `main` could exist, but it would be a controller like every other, just having
  different tasks. no special deviating persistence."
- 2026-12-24 — the `agctl` role migrates **last**, by an agent that re-reads its state in full,
  because its records describe the tooling this session is changing:
  `DECISION-agctl-migrates-last-20261224.md`.

## 7. Where the live state of this work is

| what | where |
|---|---|
| backlog rows, mechanisms, statuses | `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` (CTL-186..190) |
| the frozen PROGRAM original | `docs/design/controller-instrumentation/PROGRAM-2026-11-24-FROZEN.md` |
| the migration goal + definitions of done | `docs/design/controller-instrumentation/GOAL-migration-2026-12-23.md` |
| the agctl-last ruling | `docs/design/controller-instrumentation/DECISION-agctl-migrates-last-20261224.md` |
| the reader itself | `scripts/controller/resume-read.sh` (its header states the contract) |
| the arithmetic authority | `scripts/controller/ctl-compact.py` (`fit_caps`, `effective_cap`, `read_geometry_config`) |
| caps | `scripts/controller/.env.controller` |

A controller's OWN orientation is its `<role>/PRIME.md`; a maintainer's orientation is this file.
