# Migration inventory — generated 2026-12-23T20:41Z from /workspaces/vbpub/.controller-state

Writes nothing. One row per role. `STATE BASE` is the directory the READER serves for that
role's STATE/HANDOFF/DECISIONS (a registered session dir with a STATE.md wins). `PLAN` is
always the role directory (AGC-43). SHARED PRIME names the stale programme file a role
would read if it has no own prime.

| role | STATE BASE | own STATE | session STATE | HANDOFF | plan | own PRIME | shared PRIME | needs |
|---|---|---|---|---|---|---|---|---|
| agctl | role dir | 8684 | - | 407990 | 12811 | 2598 | - | ok |
| assay | session vbpub-assay-20261209T204625Z-573920 | 10664 | 11155 | 50806 | - | - | 7410 PRIME-assay.md | PRIME;PLAN; |
| ciu | role dir | 12242 | - | 184940 | 35437 | - | - | PRIME; |
| cmru | session 1b51f133-6891-457d-a531-323b611404ef | 144558 | 7836 | 56845 | - | 2648 | 1168 PRIME-cmru.md | PLAN; |
| core | role dir | 15074 | - | - | - | - | 7264 PRIME-core.md | PRIME;PLAN;HANDOFF; |
| edge | role dir | 3489 | - | - | - | - | 6485 PRIME-edge.md | PRIME;PLAN;HANDOFF; |
| harness-audit | role dir | 5989 | - | 46493 | - | - | - | PRIME;PLAN; |
| hostobs | session vbpub-hostobs-20261128T213401Z-3581770 | 14114 | 14806 | - | - | - | 8308 PRIME-hostobs.md | PRIME;PLAN;HANDOFF; |
| platform | role dir | 5408 | - | 421105 | - | - | 7452 PRIME-platform.md | PRIME;PLAN; |
| rollback | session bd4e7b45-184e-48a6-9f3b-506bfdd0b2c6 | 46895 | 10073 | 431595 | - | - | 7206 PRIME-rollback.md | PRIME;PLAN; |
| rustdesk | role dir | 7905 | - | 31503 | 1131 | 893 | - | ok |
| truenas | role dir | 6877 | - | 13132 | 36625 | - | - | PRIME; |
| wp-aio | role dir | 11729 | - | 82637 | 15380 | - | - | PRIME; |

## Shared programme files (the main-era directory)

### PROGRAM-2026-11-24

| file | bytes | mtime | read by |
|---|---|---|---|
| CODEX-SUMMARIES-2026-11-24.md | 4432 | 2026-11-24 04:48 | nothing |
| compact-2026-12-04-0836.log | 2383 | 2026-12-04 08:47 | nothing |
| COMPACT-GUIDANCE-2026-12-04-0836.md | 2823 | 2026-12-04 08:37 | nothing |
| COMPACT-GUIDANCE-2026-12-04-2357.md | 1638 | 2026-12-04 23:46 | nothing |
| COMPACT-GUIDANCE-2026-12-05-0420.md | 3584 | 2026-12-05 04:08 | nothing |
| compact-resume-model.sh | 3960 | 2026-11-24 12:14 | nothing |
| compact-resume.sh | 2814 | 2026-11-24 10:55 | nothing |
| compact-resume.sh.bak-0952 | 1763 | 2026-11-24 09:52 | nothing |
| DECISIONS-versions-age-window-2026-12-04.md | 36128 | 2026-12-04 10:36 | nothing |
| PLAN-2026-12-04-next-packages.md | 19018 | 2026-12-05 01:52 | nothing (dead; plan is <role>/plan.yaml) |
| PLAN-assay.md | 33560 | 2026-11-28 10:31 | nothing (dead; plan is <role>/plan.yaml) |
| PLAN-core.md | 41094 | 2026-11-26 09:43 | nothing (dead; plan is <role>/plan.yaml) |
| PLAN-edge.md | 35107 | 2026-11-24 06:11 | nothing (dead; plan is <role>/plan.yaml) |
| PLAN-hostobs.md | 35039 | 2026-11-24 05:05 | nothing (dead; plan is <role>/plan.yaml) |
| PLANNER-BRIEF.md | 3320 | 2026-11-24 04:49 | nothing |
| PLAN-platform.md | 34036 | 2026-11-26 09:17 | nothing (dead; plan is <role>/plan.yaml) |
| PLAN-rollback.md | 32419 | 2026-11-24 11:07 | nothing (dead; plan is <role>/plan.yaml) |
| PRIME-assay.md | 7410 | 2026-12-12 06:00 | role assay (STALE) |
| PRIME-cmru.md | 1168 | 2026-12-12 06:00 | NO (role has its own) |
| PRIME-core.md | 7264 | 2026-11-30 01:43 | role core (STALE) |
| PRIME-edge.md | 6485 | 2026-11-30 01:43 | role edge (STALE) |
| PRIME-hostobs.md | 8308 | 2026-12-12 06:00 | role hostobs (STALE) |
| PRIME-main-controller.md | 3676 | 2026-11-30 01:43 | role main (ITS OWN; not stale) |
| PRIME-platform.md | 7452 | 2026-11-30 01:43 | role platform (STALE) |
| PRIME-rollback.md | 7206 | 2026-12-12 06:00 | role rollback (STALE) |
| PROGRAM.md | 197043 | 2026-12-05 17:10 | every role: sections 1-3 headings + section 8 tail |
| RESUME-PROMPT-2026-12-04-0836.md | 1671 | 2026-12-04 08:37 | nothing |
| RESUME-PROMPT-2026-12-04-2357.md | 1848 | 2026-12-04 23:46 | nothing |
| RESUME-PROMPT-2026-12-05-0420.md | 1702 | 2026-12-05 04:08 | nothing |
| self-resume.sh | 1649 | 2026-11-24 07:22 | nothing |
| WORKTREES.md | 7996 | 2026-11-24 04:47 | nothing |

