# Per-role migration report — 2026-12-24

The per-role half of `GOAL-migration-2026-12-23.md`'s definition of done (item 6). One
deliberately narrow agent per role; each wrote ONLY its role's missing file, none committed,
none edited another role. `agctl` is deliberately last (`DECISION-agctl-migrates-last-20261224.md`).
Committed `b368b5f31` for the tooling fixes this reports on; the state files themselves are
git-ignored (`.gitignore:394 /.controller-state/`), so this record is their durable copy.

## What was migrated, measured

| role | file | size | reader cap |
|---|---|---|---|
| assay | `plan.yaml` | 1,436 B | 1,500 |
| cmru | `plan.yaml` | 1,434 B | 1,500 |
| core | `plan.yaml` | 1,090 B | 1,500 |
| edge | `plan.yaml` | 1,430 B | 1,500 |
| hostobs | `plan.yaml` | 1,436 B | 1,438 |
| platform | `plan.yaml` | 1,436 B | 1,500 |
| truenas | `DECISIONS.md` | 3,829 B | 3,835 |
| wp-aio | `DECISIONS.md` | 3,814 B | 3,835 |

**The cap in the brief was wrong for 6 of 8 roles, and the agents caught it.** `1,438 B` is
`harness-audit`'s *scaled* plan cap; a role with no `DECISIONS.md` gets the plain-topic geometry
and is **not scaled at all** (1,500). Both are stated by the reader's own header, which the agents
quoted rather than the brief. A role's cap is a FUNCTION of which files it has, not a constant.

**`truenas`/`wp-aio` prove that cap is dynamic.** ADDING `DECISIONS.md` moved the role's whole
geometry: STATE 14,000 → 13,424, BLOCK 4,000 → 3,835, PRIME 3,000 → 2,876. truenas's newest block
now truncates 162 B purely because a DECISIONS file appeared. A fixed byte fixture disarms a cap
arm when the cap moves; here it happened to a ROLE, not a test.

## Every `ctl resume-prose <role>` REFUSED — 8 of 8

Not one role but `main` had a session id in `sessions/index.tsv`, so the verb shipped
`2a3cde046` for exactly this purpose could not serve the roles it was built for:

```
ctl resume-prose: no session id recorded for role 'core' in .../sessions/index.tsv
  remedy: record the role's session id, or serve --transcript PATH
```

This is a **defect in the verb, not the roles**, and it had three parts, all now fixed
(`d8d114292`, `tests/test-ctl-resume-prose.py`), each found by an agent rather than a lane:

1. the header raised `UnboundLocalError` whenever the render already fit the budget — the
   common successor case (`--words 400 --budget 9000`);
2. a namespaced pi id (`vbpub-assay-20261209T204625Z-573920`) matched neither id pattern, so
   the verb refused while two transcripts existed (assay's agent found this);
3. `sorted(hits)[0]` served the OLDEST match — a pi store filename starts with an ISO stamp,
   so lexicographic order is oldest-first.

## The role directory is NOT always the state the reader serves

Three agents independently measured this, and it invalidated the brief I gave them:

- **hostobs**: `.controller-state/hostobs/STATE.md` is FROZEN history and says so in its own
  line 1; the reader serves `sessions/vbpub-hostobs-.../STATE.md` (14,806 B vs a 13,424 cap).
- **cmru**: `.controller-state/cmru/STATE.md` is **144,558 B**, mtime Dec 10, and describes the
  8.0.0 era. The reader serves `sessions/1b51f133-.../STATE.md` (7,836 B, rewritten 12-22).
- **assay**: the role-dir STATE is frozen 2026-12-10 lineage; the role's own session STATE
  *claims* the reader prints the role dir, and that claim is now stale in the opposite
  direction. Two files in one directory contradict each other.

The rule: **the reader decides from the file, not from a list** — a role with a registered
session gets its SESSION dir for STATE/DECISIONS/HANDOFF, and the ROLE dir only for
`plan.yaml` and PRIME. A brief naming the role dir for STATE is wrong for every such role.

## Over-cap files found and LEFT ALONE (the operator's rule: judgement, not shaving)

| role | file | size | cap | served |
|---|---|---|---|---|
| core | `STATE.md` | 15,717 B | 14,000 | middle 1,717 B omitted, unmarked |
| core | `PRIME.md` | 3,859 B | 3,000 | 78% |
| ciu | `plan.yaml` | 35,437 B | ~1,438 | ~4% |
| wp-aio | `plan.yaml` | 15,380 B | 1,438 | 9% (`ctl-hygiene.sh` confirms 91% unserved) |
| truenas | `plan.yaml` | 36,625 B | 1,438 | ~4% |
| rollback | `STATE.md` | 46,895 B | 14,000 | chronological, newest end served |

None trimmed. A WARN naming a byte count is a signal to decide, not a quota to satisfy.

## Retired-doctrine references still in role files

- `platform`: `HANDOFF.md:26, :181, :272, :285, :802, :1401, :1428, :1460, :1481, :1512` name
  `PROGRAM-2026-11-24/PRIME-*.md` and `self-resume.sh` as LIVE paths. `:26` is doubly stale: it
  claims the reader prints PROGRAM §1-3/§8, which CTL-190 removed.
- `edge`: `HANDOVER.md:139` (a LIVE read pointer into `../PROGRAM-2026-11-24/`) — unread only
  because the reader skips it as older than STATE, not by any rule.
- `cmru`: `PRIME.md:4` names `PROGRAM-2026-11-24/PLAN-cmru.md`; `STATE.md:64` repeats it.
- `core`: `STATE.md:104` still points into `PROGRAM-2026-11-24`.
- `assay`: `PRIME.md:33-34` claims the reader prints "the estate headings" (removed by CTL-190).

Retirement is owned by AGC-87/CTL-163 (~35 sites) and is **blocked** until the launcher default
moves: `pi-ctl-launch.sh:335` REFUSES when the default prime is missing, so deleting PROGRAM
breaks every role's next relaunch.

## Main-authority wording that contradicts PRIME

`edge` (5 STATE lines), `cmru` (6 lines incl. "report it to main controller"), `platform`
(3 dead-authority rules), `core` (2 negations that still name the phrase), `assay` (`STATE.md:9`
"there is no `main`" while `.controller-state/main/` exists). PRIME/CTL-163 makes any `main`
a PEER. These are stale rules a successor could obey.

## Files recorded but not created

Neither `truenas` nor `wp-aio` nor any other role got a `HANDOFF.md` written: the verb prepends
and each role's own session dir already carries the newest block. `hostobs` has no role-dir
`HANDOFF.md` and the reader serves the session dir's — the brief said "no HANDOFF", true at the
role dir, false where it matters.

## Still open

`agctl` (LAST: HANDOFF is 407,990 B with holes #28,41,42,44,46,62), `ciu` (plan 35,437 B,
DECISIONS 7,870 B), `rollback` (plan 1,372 B, no DECISIONS; the operator stopped its session and
authorized migration). The agents' findings above are **filed nowhere** — they exist only here
and in the state files.
