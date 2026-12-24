# FROZEN — every other artifact of the 2026-11-24 programme directory

> **STATUS: FROZEN HISTORY. Not a live document, not a read target for any role.**
>
> The sibling `PROGRAM-2026-11-24-FROZEN.md` preserves `PROGRAM.md` itself. This file preserves
> EVERY REMAINING FILE of `.controller-state/PROGRAM-2026-11-24/`, verbatim, so the directory could
> be retired without losing anything. Operator instruction 2026-12-24: "ensure all content is
> triaged and incorporated in other files/plans/docs as needed before" deleting it.
>
> **Why preserve rather than summarise:** the `PLAN-<topic>.md` files below are 32-41 KB each, while
> the migrated per-role `plan.yaml` files are 1,090-1,436 B. The gap is NOT automatically obsolete —
> a role plan carries FORWARD items, and these files carry the era's full reasoning. Summarising
> them would have required deciding, item by item, what a future reader might want; preservation
> costs disk and decides nothing. Each role's LIVE authority is now `STATE.md` + `plan.yaml` under
> `.controller-state/<role>/`, per the sibling file's index.
>
> **Do not act on anything here.** The authority model (a `main` controller coordinating every
> topic) is the single-controller era and has been superseded (CTL-163).

Preserved 2026-12-24. 31 files, 553996 bytes.

## Contents

- `CODEX-SUMMARIES-2026-11-24.md` (4432 B)
- `COMPACT-GUIDANCE-2026-12-04-0836.md` (2823 B)
- `COMPACT-GUIDANCE-2026-12-04-2357.md` (1638 B)
- `COMPACT-GUIDANCE-2026-12-05-0420.md` (3584 B)
- `DECISIONS-versions-age-window-2026-12-04.md` (36128 B)
- `PLAN-2026-12-04-next-packages.md` (19018 B)
- `PLAN-assay.md` (33560 B)
- `PLAN-core.md` (41094 B)
- `PLAN-edge.md` (35107 B)
- `PLAN-hostobs.md` (35039 B)
- `PLAN-platform.md` (34036 B)
- `PLAN-rollback.md` (32419 B)
- `PLANNER-BRIEF.md` (3320 B)
- `PRIME-assay.md` (7410 B)
- `PRIME-cmru.md` (1168 B)
- `PRIME-core.md` (7264 B)
- `PRIME-edge.md` (6485 B)
- `PRIME-hostobs.md` (8308 B)
- `PRIME-main-controller.md` (3676 B)
- `PRIME-platform.md` (7452 B)
- `PRIME-rollback.md` (7206 B)
- `RESUME-PROMPT-2026-12-04-0836.md` (1671 B)
- `RESUME-PROMPT-2026-12-04-2357.md` (1848 B)
- `RESUME-PROMPT-2026-12-05-0420.md` (1702 B)
- `WORKTREES.md` (7996 B)
- `compact-2026-12-04-0836.log` (2383 B)
- `compact-resume-model.sh` (3960 B)
- `compact-resume.sh` (2814 B)
- `compact-resume.sh.bak-0952` (1763 B)
- `self-resume.sh` (1649 B)

---

## `CODEX-SUMMARIES-2026-11-24.md`

<!-- verbatim, 4432 B, mtime preserved in the archived directory -->

# Last summaries of the idle Codex sessions (pasted by the operator 2026-11-24, verbatim)

Use these only as input; the controller decides how to proceed (operator: "take recommendations/plan from their summaries only into consideration, you decide how to proceed").

## assay
- Nothing is running: no agents, monitors or wakeups. I stopped the B557 run by its exact pid before it wrote anything. All assay worktrees are clean.
- Handed over as they are: the v1001 host lanes were not run, so both stay as branches.
  - WP2: assay-20261118_212147-wp2-locus-record at 7a76e3beac5356d0ce7a164b3cc28df6a0e14189. Main is merged, the tooling-tests gate passed bound to that head, and the review verdict is MERGE.
  - B556: assay-20261118_222103-b556-oserror at ab76d8785c3004ce400668fecf09527342224262. Main is merged, the tooling-tests gate passed bound to that head, and the review verdict is MERGE.
- Not ready to merge:
  - WP3a is committed at 257b3c2553df7f784db52beb6014b07ec9c5fcf6, stacked on WP2. Its tests were never run, and it has no gate and no review.
  - The cmru P2 branch still needs main merged and run-gate r0-r1 rerun.
- Written down: HANDOFF.md has the new "RESUME HERE #7" block, and assay-plan.yaml has a drain entry.
- Successor prompt: /workspaces/vbpub/.controller-state/handovers/vbpub-assay-successor.md. It lists the suspended v1001 queue with exact commands.

## cmru (c5, older)
- P6b (cmru run_process slice 2) at 015bdb7bb: not ready to merge (pipe-holder test failure; two Low review items). [Later merged by the Codex controller as 7d8418727 with KI-187 fixed.]
- P7-design (procio adoption note) at c36f25cdd: not ready (8 design points). [Later merged as e0c23b928.]
- Handover: .controller-state/handovers/vbpub-29-successor.md and .controller-state/c5/HANDOFF.md.

## debian-rollback (Codex)
- Status and RAM plan: 3072 MiB guest RAM for the TCG ZFS install run (not an established minimum). Guest was still running at 03:56:56 UTC, no completion/failure marker, no OOM. Next: test installed-system boot and recovery at 2048 MiB with the no-swap layout. Later experiment D25: 1024/1536/2048 MiB, no swap vs ZRAM vs Zswap with a dedicated swap partition outside the ZFS pool.
- Prebuilt installation ISO: feasible; needs per-machine identity setup (machine ID, SSH host keys, ZFS host ID, pool identity; whole-disk clone duplicates pool GUIDs: compare with sending root datasets into a new pool); redistribution needs a payload licence audit (Debian components, zfs-dkms contrib, OpenZFS CDDL, ZFSBootMenu MIT/OFL, firmware). Recorded in the ZFS plan's later-experiments section.
- The progress report is updated; git diff --check clean; no tests run in that turn.
- [Controller note: worktree .worktrees/debian-rollback-20261118_182328-sdboot is on branch debian-rollback-zfs-poc-20261123 head 12e72c953 with 29 UNCOMMITTED files (docs, dr-serial.py, tests): commit them first.]

## hostobs (Codex)
- P5b-3 is at clean commit 07e04988. Registered lint, selftest and Assay R1 passed on that exact SHA, no OOM. The required Sol high review hit an account usage limit (available again Nov 27). Local main untouched; no push.
- Plan: P5b-3 Sol review; Sol xhigh P5b-4 design challenge; DeepSeek implements P5b-4; gates; Sol review; series review; merge.
- [Controller note: worktree .worktrees/hostobs-20261121_195652-p5b34-20261121, head 07e04988e, 31 commits ahead of origin/main. Design review says PARK P5b-3 (serves a contract the store cannot supply); operator accepted the recommendations.]

## cmru / run-gate P7.0a (Codex)
- Blocked before build and gates: reviewed trees clean (main 313ae9d, candidate dc47f99e, observer c9c773b), Sol xhigh READY on candidate and observer; nothing merged.
- The frozen base identity could not be carried through the Skopeo copy: Docker API base config ID sha256:a99d0d... vs copied manifest config sha256:3187ca...; the r2/r4 contract requires them equal; evidence and stop condition in BLOCKED.md; artifacts under /home/vscode/controller/runs/run-gate-p70a-acceptance-20261123T071910Z-869149/.
- Asked: prepare a Sol-reviewed addendum for a read-only investigation, or leave blocked?
- [Controller note: design review + operator decision Q4 = containment by effective cgroup caps (TP-13) instead of the run-gate lane-cap fact: P7.0a / RG-293 (branch run-gate-p7a-caps-20261122, head dc47f99e2) is PARKED; the Skopeo identity investigation is NOT pursued.]

---

## `COMPACT-GUIDANCE-2026-12-04-0836.md`

<!-- verbatim, 2823 B, mtime preserved in the archived directory -->

Compaction guidance for vbpub-main-controller, 08:36Z 2026-12-04.

Preserve verbatim, in this order:
1. The two live implementer runs and how to check each: `cmru-agewindow-20261204-y3`, wrapper pid
   2299099, worktree `.worktrees/cmru-versions-agewindow`, head `3fb9d082a`, owed ONE `r0-r1` lane
   PASS bound to that exact sha; and `nyx-jsonl-metrics-pi-20261204-y1`, wrapper pid 2334173,
   worktree `.worktrees/nyx-jsonl-metrics-pi`, head `753950f28`, `bcb84e6f6` already LANE-GREEN via
   `rgw-tester-unified-20261204T083152-r1002` and `753950f28` is report-only. Both route
   `deepseek-pi-github2`, both PRINT transport and therefore unsteerable, both detached (`nohup`) and
   both survive this compaction.
2. The exact monitor recipe: runs dir `artifacts/release-program-20261027/codex/runs`, poll
   `<run>.done` and `kill -0 <pid>`, report only on a terminal state or a `commits_ahead` change.
3. F1 — the decisive open item: `cmru/docs/SPEC.md:2266` claims the applied age window is persisted
   as `resolved.age_window_days`, but `TargetResult.state()` (`versions.py:101-119`) does not emit it
   and `_resolved()` (`version_config.py:192-194`) would reject it as an unknown key (exit 2). The
   decision to hand it to the independent review rather than fix it inside this chain, the preferred
   fix (add the key + a witness that resolves a `0` target and reads it back from the written
   `cmru.toml`) and the one-commit fallback (delete the claim, keep the `AGE WINDOW` column and
   `check --json`, both true).
4. The next steps after the lanes: controller reads both diffs; independent reviews on volker (the
   account neither implementer used) with `scripts/controller/pi-review.sh`; the cmru review brief
   `.controller-state/briefs/REVIEW-cmru-agewindow-2026-12-04.md` rendered by
   `.controller-state/briefs/render-cmru-review.sh <sha>` (must be given F1 as a stated finding);
   a nyx review brief does not exist yet and must be written; then BRIEF 2 (KI-232) at
   `.controller-state/briefs/BRIEF2-rendered-2026-12-04.md`, folding in F1.
5. The verified `orient-pi` result: it reproduces the hand-derived baseline exactly
   (60 calls/~60,110 tok · 38/~47,483 · 32/~39,012) and the Claude path is unchanged; the controller
   re-verified this twice, including after the fix commit `2ff5b4aed`.
6. That RESUME HERE #77 in `.controller-state/HANDOFF.md` is the authoritative handover, and that
   `.controller-state/PROGRAM-2026-11-24/DECISIONS-versions-age-window-2026-12-04.md` (newest
   sections) plus `.controller-state/briefs/FINDINGS-cmru-agewindow-controller-2026-12-04.md` carry
   the binding decisions.

Drop: the tool-by-tool narration of this session, the repeated lane-log greps whose conclusions are
already written down, and any intermediate restatement of the monitor events.

---

## `COMPACT-GUIDANCE-2026-12-04-2357.md`

<!-- verbatim, 1638 B, mtime preserved in the archived directory -->

Keep all of these verbatim; the successor must not have to re-derive any of them.

1. The cmru age-window package is MERGED on main as `83a7c474b`. Verified by RUNNING the merged source.
   The nyx `orient-pi` branch is HELD UNMERGED (review FIX-FIRST; metric invalid).
2. P1 `cmru-followup-20261204` is RUNNING: worktree `.worktrees/cmru-agewindow-followup`,
   route deepseek-pi-volker, brief `.controller-state/briefs/BRIEF-P1-cmru-followup-2026-12-04.md`,
   report path `.controller-state/briefs/REPORT-P1-cmru-followup-2026-12-04.md`.
3. P1 had 3 commits and a lane FAIL whose ONLY failing test is
   `test_written_record_carries_the_effective_window_and_its_reader_accepts_it` — a FIXTURE defect
   (P1-F1 in the FINDINGS file), NOT a missing feature. Do not let anyone "fix" the product for it.
4. Your own answers stand: reviews go to codex luna via `codex-impl.sh` with `CODEX_ROUTE=luna` plus
   `CODEX_SQLITE_HOME=$HOME/.codex/sqlite-shared CODEX_HOME=$HOME/.codex2` (xhigh default, max when
   risk needs it). `codex-review.sh` is NOT the route (it hardforces sol/~/.codex).
5. Install: our tools are GitHub-Releases-only, never PyPI. `/opt/mdt/venv` is group-writable by
   `mdt`; `pip install -e /workspaces/vbpub/cmru` is the local-latest install, AFTER P1's code freezes.
6. Never pre-copy `<run>.prime.md` before launching — pi-impl.sh writes it. A stale `.lock` must go too.
7. Print transport cannot be steered. Let the lane and self-review do the correcting.
8. Read `.controller-state/HANDOFF.md` `## RESUME HERE #79` and
   `.controller-state/PROGRAM-2026-11-24/PLAN-2026-12-04-next-packages.md` before acting.

---

## `COMPACT-GUIDANCE-2026-12-05-0420.md`

<!-- verbatim, 3584 B, mtime preserved in the archived directory -->

You are vbpub-main-controller (session name "vbpub-cmru"), continuing after a voluntary /compact.

KEEP VERBATIM (the successor must not re-derive these):
1. P1 `cmru-followup` is COMPLETE: worktree `.worktrees/cmru-agewindow-followup`, HEAD `38667798e`,
   clean, 12 commits from `83a7c474b`. All 7 subtasks. Code head is `bb6ae48e7` (its subject says
   `docs(cmru)` but it edits source). Lanes verified: `rgw-r0-r1-20261205T031617-r1002` and
   `...T032827-r1002`, both PASS. Its report was RECOVERED from the run log into
   `.controller-state/briefs/REPORT-P1-cmru-followup-2026-12-04.md` because the run printed DONE but
   wrote no file. MERGE-READY.
2. P2 `nyxloom-versions-p2` worktree @ `83a7c474b`, HEAD `b4bbb6949`, subtasks 1-6 done. Its ONLY
   blocker is P2-F6: `test_versions_image_pins.py:217` calls the PRIVATE cmru helper
   `_oci_tag_matcher`, which the lane IMAGE's cmru 7.5.0 does not have. THE FIX IS TO REWRITE THE TEST
   to public cmru surface (`version_satisfies` + a local regex). The "add cmru/src to the lane
   PYTHONPATH" fix is REJECTED — it fails `test_packaging_cli_extended.py:141`.
3. `merge-tree` shows NO CONFLICTS between `38667798e` and `b4bbb6949`; the shared files are
   `cmru/docs/CONSUMERS.md` and `cmru/docs/SPEC.md`, whose combined prose must be READ for a semantic
   clash (both edited the refusal/prerelease paragraphs).
4. Reviews go to codex LUNA via `codex-impl.sh` with `CODEX_ROUTE=luna` plus
   `CODEX_SQLITE_HOME=$HOME/.codex/sqlite-shared CODEX_HOME=$HOME/.codex2` (xhigh default, max when
   risk needs it). `codex-review.sh` is NOT the route (it hardforces sol/~/.codex). ONE review at the
   END OF THE SERIES only.
5. Install sequence AFTER both merge: `pip install -e /workspaces/vbpub/cmru` into `/opt/mdt/venv`
   (our tools are GitHub-Releases-only, never PyPI; mdt group-writable). This is what finally changes
   `$ cmru versions resolve` for the operator.
6. Then P3 (base pins; corrected site table + settled doctrine in
   `PROGRAM-2026-11-24/PLAN-2026-12-04-next-packages.md`), then P4 (the operator's version-policy
   package: `allow = stable|rc|any`, same plan file).
7. The operator's version policy (verbatim in `operator-decisions.md`): own tools = latest local even
   unreleased; external = latest STABLE with the 14-day window AUTOMATICALLY; majors (debian/node) =
   manual pin PLUS a report of what was skipped; RC/beta/nightly must be expressible in config;
   `versions check` must NOT stop at the first failing target. MEASURED: stable-ness is NOT a range
   (`>=3.7.0` is True for 3.8.0, 3.8.0-rc.3 AND 3.9.0-nightly), so it needs a real filter.
8. Operational traps: `pi-impl.sh` needs ABSOLUTE paths; never `pkill -f` a pattern in your own argv;
   `ps -eo args` truncates -> `pgrep -f "[name"`; check `<run>.done` BEFORE diagnosing a quiet run
   (I left P2 unwatched 3h and misread its completion as a stall); a `docs(...)` subject can touch
   source; `grep` is ugrep; resolve runs from the REPO ROOT with `PYTHONPATH=/workspaces/vbpub/cmru/src`;
   `age_window_days` is a TARGET key; Docker Hub = 100 reads/hour (a 429 leaves a resume file).

FIRST ACTIONS: read HANDOFF `## RESUME HERE #81` and the P2-F6 / P2-F5 / P2-F4 / P2-F1 blocks in
`.controller-state/briefs/FINDINGS-cmru-agewindow-controller-2026-12-04.md`. Then check reality:
`<run>.done` for `nyxloom-versions-p2-20261205-s3`, its lane binding in a FINISHED log, the two
worktrees' `git log`/`status`. Re-arm exactly ONE monitor (bjguien0n may still be live — check before
arming a second). Do not re-verify P1; it is done.

---

## `DECISIONS-versions-age-window-2026-12-04.md`

<!-- verbatim, 36128 B, mtime preserved in the archived directory -->

# Decisions — CMRU versions age window / OCI base pins (2026-12-04)

Trigger: `cmru versions resolve` (estate) failed on nyxloom:

```
[ERROR] CMRU versions: target 'oci.node-agent' rolling OCI tag '26-slim' is newer than the
14-day age cutoff (2026-12-01T01:31:39Z > 2026-11-20T02:15:17Z); CMRU versions: warning:
nyxloom:oci.node-agent uses publisher-supplied OCI image-created time because the registry
has no Last-Modified timestamp
```

Exit 2 (CONFIG_ERROR). Operator interviewed 2026-12-04; answers below are verbatim, then the
decisions derived from them.

## Operator answers (verbatim)

1. node-agent tracking:
   "all given options are bad. we *do* want to track the moving 26 line. cant we get the
   newest releases so we dont have to care about `MAX_REGISTRY_ITEMS = 5000`, then even
   fetching 100 would be enough? do we have more possible solutions? --- also the dockerfile
   should use the resolved version."
   Follow-up choice: **Semver-vetted**.

2. own-artifact exemption:
   "is this about our own product? own tools/release are supposed to be the latest. the 14
   day windows only shall apply to external tools by default."
   Follow-up choice: **Per-target window in cmru**.

3. cmru message/behaviour defects:
   "revisit this once we have decision how to fix correctly" — deferred to this record.

4. routing:
   "2, but wait for complete decisions" (= I make the config edits directly; cmru source work
   goes to an implementer).

5. Dockerfile consumption:
   "as far as i understand (1) would not update the image to be used automatically on next
   builds so this is a no go. (2) sounds fine, check all our images we build dont have this
   fixed/pinned version trap."
   → **outputs template + build ARG** (option 2), plus an estate audit for the same trap.

6. sequencing: **cmru first, then the nyxloom config edits**.

## Decisions

### D1 — node-agent tracks the moving 26 line, SemVer-vetted
`nyxloom/cmru.toml` `oci.node-agent` becomes `selection` default (semver):
`tag = "{version}-slim"`, `constraint = ">=26,<27"`. Resolves to the newest version at least 14
days old (today `26.13.0-slim`, 2026-11-05), advances as `26.13.1`/`26.14.0` age past the
window, records the digest. Blocked on the KI-123 fix below (today it refuses with
`OCI registry listed more than 5000 tags for library/node`; library/node lists 9357).

### D2 — age window is per target; 0 = no minimum age
`age_window_days` gains a per-target key (0 = record the digest only, no age minimum).
Project-level value stays as today. Then `oci.mdt-base` (ghcr
`trixie-py3.14-php8.5-latest`, our own image, stamped 2026-11-24, currently 4 days too young)
declares `age_window_days = 0`. Rule: the 14-day window applies to external tools by default;
our own artifacts may opt out explicitly, in the config, reviewably.
`oci.pwmcp` (our product, semver-tagged) is unaffected but may use 0 if it ever blocks.

### D3 — cmru: filter tags before the item cap (KI-123), plus remediation text
- `tag_list` counts every raw tag against `MAX_REGISTRY_ITEMS` (version_registry.py:618-657),
  before the template is known. Filter per page against template + constraint, count only
  matches, keep a documented hard ceiling on matches. Unblocks D1 and fixes KI-123.
- Every age-window refusal states the concrete ways out and their numbers: cutoff date, days
  remaining, "pin a literal tag", "semver selection", "raise age_window_days", "per-target
  age_window_days", and explicitly "an exact override is not supported for rolling targets".
  Do not recommend semver selection without checking the tag cap first.
- Deferred for a later decision: report all refusals in one run (not first-failure abort) and
  exit code 2 vs REFUSED=4 for a policy refusal.

### D4 — Dockerfile consumes the resolved version (automatic at build)
`nyxloom/infra/agent-cli` adopts `[versions.outputs]` + `ARG NODE_IMAGE` +
`FROM ${NODE_IMAGE} AS node-source`, same interface shape as tester-unified's
`TESTER_UNIFIED_BASE_IMAGE`. The build script always supplies the arg from the generated
output, so a resolved record is what the next build uses. First adoption of `outputs` in the
estate (needs the `versions-templates` extra; check the gate image has jinja2).

## Estate audit — base-pin "fixed/pinned version trap" (live Dockerfiles)

Published images with a MUTABLE base, no digest and no record/enforcement (the trap):
| file:line | base | note |
|---|---|---|
| nyxloom/infra/agent-cli/Dockerfile:19 | `node:26-slim` | the defect under decision; D4 fixes it |
| nyxloom/nyxloomd/Dockerfile:33 | `mirror.gcr.io/library/python:3.14-slim` (wheelbuild) | builder stage |
| nyxloom/nyxloomd/Dockerfile:75 | `ARG NYXLOOM_BASE=…/mdt-cockpit-devcontainer:…-latest` | our own image; exempt by D2 rule but unrecorded |
| cgprofile/Dockerfile:35,51 | `python:3.14-slim` ×2 | builder + final; published to ghcr |
| pwmcp/containers/pwmcp/Dockerfile:47 | `debian:bookworm-slim` (ksm builder) | reproducibility |
| tester-unified-go/Dockerfile:61 | `golang:1.25` | published gate image |
| vm-lab/src/vm_lab/qemu-image/Dockerfile:10 | `debian:trixie-slim` | internal tool image |
| scripts/debian-install-v2/testing/vm/Dockerfile:28 | `debian:trixie-slim` | test fixture |
| wings-cgroups/v1-legacy/… | `golang:1.25`, `distroless/static:latest`, `debian:13-slim` | v1-legacy |

Already correct (digest-pinned, record or ARG): tester-base/Dockerfile:26 + test_pins.py;
tester-unified/Dockerfile:41 (node tag+digest, test-enforced); tester-unified-rust/Dockerfile:5
(`rust@sha256:…` ARG default); pwmcp ocr + pwmcp playwright (tag+digest via ARG);
mdt-cockpit/Dockerfile:8 (`BASE_IMAGE` ARG over 8 recorded rolling targets + versions/).

Second trap, independent of the above: a committed literal record never expires. `test_pins.py`
compares `released_at` against `resolved_at`-derived cutoff, both historical, so a stale record
passes forever. Only mdt-cockpit has a staleness check (28-day, stage_tool_artifacts.py). Worth
one finding: a record-age check for every project with `versions/oci-images.json`.

## Sequencing
1. cmru implementer package: D3 (KI-123 filter + per-target window + remediation text + docs +
   tests). Runs the cmru gate.
2. Then I edit `nyxloom/cmru.toml` (D1, D2), run `cmru versions resolve nyxloom`, commit the
   record.
3. nyxloom implementer package: D4 (outputs template, Dockerfile ARG, build script, test) and
   the estate-trap filings for the table above.

## Decisions taken at the second interview (2026-12-04, after the run launched)

- **KI-232: both changes now.** (a) an age-window (policy) refusal exits 4 `REFUSED`, not 2
  `CONFIG_ERROR`; (b) one `resolve` reports **all** blocking targets in a single run, writing
  nothing. This supersedes the "deferred" line in D3 and the brief's Task 4 instruction. It is a
  **second implementer package** in the same worktree, launched after the first returns DONE.
- **Review: both.** I read every diff hunk myself and launch an independent pi review on the other
  route (`deepseek-pi-volker`) before merging.
- **Own images: explicit.** `0` is written per target in the config
  (`oci.mdt-base` gets `age_window_days = 0`); there is no origin-based default exemption.
- **Steps 2+3: one combined nyxloom package** — the `cmru.toml` change (D1 semver, D2 `0`), the
  resolve record, the `[versions.outputs]` template, the Dockerfile `ARG NODE_IMAGE` wire-up and
  the build-script supply, reviewed as one series.

## Status (2026-12-04)
- DONE: decisions D1-D4 recorded; audit complete.
- DONE: cmru backlog filed and committed — `b9c401dec` on main (KI-229, KI-230, KI-232,
  KI-233; KI-123 extended). No other files staged (the mdt-cockpit edits in the shared
  checkout belong to another session).
- LAUNCHED: pi implementer, route `deepseek-pi-github2`, run name `cmru-agewindow-20261204`,
  worktree `/workspaces/vbpub/.worktrees/cmru-versions-agewindow` (branch
  `cmru-versions-agewindow`, at `b9c401dec`), brief
  `.controller-state/briefs/BRIEF-cmru-versions-agewindow-2026-12-04.md`.
  Logs: `.controller-state/runs/cmru-agewindow-20261204.{jsonl,route,last.txt}`.
  Reads back with `scripts/controller/job-check.sh cmru-agewindow-20261204 <worktree> deepseek-pi-github2`.
  Scope: Task 1 (KI-123), Task 2 (KI-229), Task 3 (KI-230); Task 4 (KI-232) files nothing.
  Gate: the brief-prescribed `cmru tester-gate` (parallel gate lane NOT chosen because the image
  identity it depends on is pending verification on main).
- YIELDED: run `cmru-agewindow-20261204` (pi `deepseek-v4.1-flash-eco`, `set -a && . ~/.env.ai` +
  `PI_ROUTE=deepseek-pi-github2`) ended `EXIT=0 OUTCOME=UNCOMMITTED` at 04:38Z after 86 turns /
  110 calls / 126k tokens. It completed Task 1 (KI-123 page filter in `version_registry.py` +
  single match ceiling + seam-renamed tests) and the Task 2 GRAMMAR only, then wrote a 13617-byte
  priming brief and stopped. Four files uncommitted, no report, **no lane ever run on this branch.**
- MEASURED DEFECTS in my BRIEF 1 (root causes, both mine): (a) it carried no §5a batching rule and
  no start-priming `file:line` list — 60 of 86 turns used exactly ONE tool call, 51 of 99 bash
  calls were single-range `sed -n` reads; (b) `## Task 1..4` headings were not declared to be yield
  boundaries, so the E-021 block had no boundary to fire at and the run yielded mid-task. The
  wrapper DOES inject `implementer-prompt-rules.md` (batching paragraph) and the yield block
  (soft 120000 / hard 250000, `[context]` notes present 4×) — the brief was the missing piece.
  `implementer-run-and-selfcheck-block.md` is NOT injected and BRIEF 1 did not carry it either.
- LAUNCHED successor: `cmru-agewindow-20261204-y1` (same worktree, same route, `new` mode — never a
  resume). Prompt `.controller-state/briefs/cmru-agewindow-20261204-y1.prompt.md` = successor head
  (rendered from `implementer-successor-block.md`) + BRIEF 1 + the run-and-selfcheck block with
  `@PROJECT@=cmru` / `@LANES@=release-gate` + the predecessor's priming brief (`check-prime` → `PRIME
  OK`) + `cmru-agewindow-20261204-y1.amendment.md`, which AMENDS rather than repeats: A = the working
  gate command, B = batching with the measured numbers, C = SEVEN numbered subtask boundaries
  (commit-existing → KI-229 plumbing → window visible in the report → KI-230 text → docs lockstep →
  backlog status → report + final gate), D = the inherited position.
- VERIFIED before launch: `remote-gate.sh v1001 cmru release-gate b9c401dec` dry-run resolves
  (slot 1 of 8, weight 4096 MiB). `cmru tester-gate` and bare `pytest` are cockpit-impossible;
  the successor is told so explicitly so it does not spend 18 calls rediscovering it.
- NOT YET DONE: BRIEF 2 (KI-232 both halves) is written but not launched and not yet amended with
  §5a/boundaries — do that before launching it. Steps 2 and 3 (the nyxloom `cmru.toml` edits,
  resolve record, `[versions.outputs]` + `ARG NODE_IMAGE`) are untouched.
- MEASURED GATE FACTS (for the successor and for BRIEF 2; both are cockpit/estate facts, not product
  defects):
  - The gate is `remote-gate.sh <host> cmru r0-r1 <sha>` from `/workspaces/vbpub`. `r0-r1` IS a
    declared lane and works on r1002 (admission weight 4096 MiB, ~10 min/lane). `cmru tester-gate`
    is cockpit-impossible; bare `pytest` dies in `process_guard` on `/proc/5/task`.
  - `bb38ecaeb` (the KI-123 commit) FAILs `r0-r1` as `UNCOVERED_LINES`, and that is EXPECTED:
    the only uncovered items are `version_config.py` missing_lines [278,279] /
    missing_branch_lines [277,278] — the new `age_window_days` validation branch, whose tests
    (red-first) land in the NEXT commit. Only a lane on the final sha must be green.
  - `7b0111124` (tests only, plumbing not yet written) FAILs as `COMMAND_FAILED`, which is the
    red-first witness working. Nothing is wrong.
- Operator node raised `~/.config/claude-od/settings.json` `autoCompactWindow` 200000 → 300000
  (sanctioned 2026-12-04; the per-model 300k in `~/.claude/settings.json` is now what applies,
  since the project-level override no longer caps below it).

## Live position of the successor (updated 05:41Z 12-04)
`cmru-agewindow-20261204-y1` is ACTIVE, 84 calls, ~130k tokens, clean worktree, HEAD `80708bc27`.
Four commits so far: `bb38ecaeb` KI-123 page filter · `7b0111124` KI-229 tests (red-first) ·
`4ac345491` KI-229 plumbing (fingerprint + cutoff=resolved_at + report AGE WINDOW column) ·
`80708bc27` test fixture fix (each fake image gets its own release history, so the mixed-project
witness observes both targets instead of aborting on the strict one).
Main has READ and approved the shape of 4ac345491: `_target_age_window` defaulting to the
inherited window, the effective value in the fingerprint, `cutoff = resolved_at` for `0`,
project/root `0` still refused, one shared `_too_young_error` helper. Open nit for the review:
no test pins the WIDTH of the new `AGE WINDOW` report column.
Still owed by the run: KI-230 remediation text, docs (SPEC/DESIGN-GUIDE/CONSUMERS/CHANGES),
backlog status lines, the report file, and a lane on the final sha.
Both of its lane runs were triaged as EXPECTED reds and must not be chased: `bb38ecaeb` =
UNCOVERED_LINES (version_config.py 277-279, tests land in the next commit); `7b0111124` =
COMMAND_FAILED (the red-first witness working).

## Lane history of the chain (updated 05:52Z 12-04; ALL runs on r0-r1)
| commit | what | verdict |
|---|---|---|
| bb38ecaeb | KI-123 code+tests | FAIL `UNCOVERED_LINES` — only version_config.py 277-279 (grammar branch; its tests land next commit) |
| 7b0111124 | KI-229 tests only | FAIL `COMMAND_FAILED` — the red-first witness working |
| 4ac345491 | KI-229 plumbing | FAIL `COMMAND_FAILED` — ONE uncovered line, `_target_age_window`'s guard raise (versions.py:538 in that tree) |
| 80708bc27 | fixture fix | FAIL `UNCOVERED_LINES` — the SAME single line survives |
| 4c77247b3 | the guard test | in flight at 05:50Z (started 05:49Z) — expected to close that line |

DIAGNOSIS for the successor/reviewer, so nobody re-derives it: `_target_age_window`'s
`raise VersionsError(...)` is a single statement coverage treats as BOTH a line and a branch,
and `test_target_age_window_guard_refuses_a_value_the_grammar_would_have_refused` (commit
4c77247b3) asserts the whole loop of invalid values, so it should cover the raise on its first
iteration. If 4c77247b3's run still shows versions.py uncovered, the cause is the branch arm,
not the raise: coverage wants one invalid value that takes `value is None` FALSE and reaches the
raise, plus one that takes `isinstance` TRUE through the `return value` path — which the same
test's 0/30 assertions already do. Check the verdict before concluding anything.
IMPORTANT: a PASS appeared in the log list at commit `dd469f54f` — that is ANOTHER session's
rollback work (`debian-rollback-layout-20261204` branch: debian-install-v2 seam), NOT this chain.
Never attribute a lane verdict to this chain without reading its `run-gate.commit=` binding.
`estate-lint/suite` PASS on `c5bd82795` (main's docs commit) is also unrelated to the chain and is
the only gate that docs change needed.

## Chain status (updated 05:58Z 12-04)
- `cmru-agewindow-20261204` — YIELDED at 04:38Z (UNCOMMITTED, 4 files, no report; my BRIEF 1 had no
  boundaries and no priming list).
- `cmru-agewindow-20261204-y1` — YIELDED at 05:52Z at a CLEAN boundary, `OUTCOME=SUCCESS`:
  `r0-r1` PASS bound to `4c77247b3` (R0 PASS, R1 100.0%, covered 17775/17775). Five commits:
  `bb38ecaeb` KI-123 · `7b0111124` KI-229 tests red-first · `4ac345491` KI-229 plumbing ·
  `80708bc27` fixture fix · `4c77247b3` guard test. **KI-123 and KI-229 are DONE and lane-green.**
- `cmru-agewindow-20261204-y2` — LAUNCHED 05:57Z (same worktree, github2, print transport, pid 2187166).
  Prompt `.controller-state/briefs/cmru-agewindow-20261204-y2.prompt.md` (28540 bytes, zero
  placeholders): successor head + BRIEF 1 + run-and-selfcheck block rendered `@PROJECT@=cmru`
  `@LANES@=r0-r1` + y1's check-prime'd priming brief (`PRIME OK`, 11646 bytes) + y2 amendment
  (4 boundaries: KI-230 text → docs lockstep → backlog with KI-232 untouched → report + final lane).
  Chain cap is 3 yields; y2 is the second successor, so one more is permitted after this.
  Remaining scope: KI-230 refusal text + tests, docs (SPEC/DESIGN-GUIDE/CONSUMERS/CHANGES), backlog
  status lines, the report file, and a lane PASS on the final sha.

## Lane history, y2 (07:00Z 12-04) — READ THE BINDING LINE, TWO RUNS OVERLAP
| run | commit | verdict |
|---|---|---|
| rgw-r0-r1-20261204T063742-r1002 | `b0a054fcb` (the FIRST, since-amended red-first commit) | FAIL `COMMAND_FAILED` on `assay-r0-r1` — the red-first witness working. `release-preconditions` PASSed. |
| rgw-r0-r1-20261204T065041-r1002 | `8e870d3eb` (the amended red-first commit) | y2's own re-run, started 06:50:54Z. |
| rgw-r0-r1-20261204T065652-v1001 | `694913b9` | **NOT THIS CHAIN** — project `debian-install-v2`, rollback's work, on v1001. |

`b0a054fcb` no longer exists as a ref: y2 amended the red-first commit into `8e870d3eb` mid-run
(its own re-run is in flight). Both commit SHAs are the same content-shape "tests first, red",
which is why the amended commit was re-gated. Do not read either as a defect.
Confirmed 07:04Z: `rgw-r0-r1-20261204T065041-r1002` FAIL `COMMAND_FAILED` is bound
`run-gate.commit=8e870d3eb` — the red-first witness on the amended tests. y2 then committed
`c395a0333` (KI-230 implementation: +189 lines in `versions.py`, +3 in `version_registry.py`)
and started lane `rgw-r0-r1-20261204T070244-r1002` on it, plus a parallel
`rgw-r0-r1-20261204T070124-v1001` bound to `ab57549d7` (NOT this chain — another session;
again the same-directory trap).
`rgw-suite-20261204T064234-v1001` (v1001, `scripts/controller suite`, sha `248be3e13`) is MINE,
started 06:42:54Z against a 90m lane budget; its remote tracker (`remote-gate-main.py`, pid
2228980) was still running at 17m elapsed. Its local `job.log` is empty because the runner
streams only at the end.

## NEXT after the run reports DONE: review the diff (one independent review per series, per the
  house rule), merge, then do step 2 (the `nyxloom/cmru.toml` edits: D1 semver + D2 `oci.mdt-base`
  `age_window_days = 0`), then step 3.
  The review brief is written and ready at `.controller-state/briefs/REVIEW-cmru-agewindow-2026-12-04.md`
  (six questions + the verbatim "Beyond the questions" block + verdict/output shape). Launch it with
  `scripts/controller/pi-review.sh <worktree> <rendered-prompt> <run-name> --report <path>
  --implementer-run cmru-agewindow-20261204-y2` so the account is the OTHER one (volker), and
  tell it the implementer's self-review outcome when that exists.
  BRIEF 2 is rendered and parked at `.controller-state/briefs/BRIEF2-rendered-2026-12-04.md`
  (11004 bytes, lane corrected to `r0-r1` in all three places its predecessor text said
  `release-gate`, with the expected-red note added); launch only after this package is committed,
  reviewed and merged.

## Controller housekeeping done while y2 runs (06:35Z 12-04)
- `docs/AGENT-INFRA-FACTS.md` gained §0 "Your context window, before you start" and a successor-
  prompt paragraph in §4; `AGENTS.md`'s pointer to it now names that half. Committed
  `c1eb0b8f8`, pushed to main, `estate-lint/suite` PASS bound to `run-gate.commit=c1eb0b8f8232`
  on v1001. Three numbers are now separated there: `autoCompactWindow` (harness, read at process
  start), the 200k/250k/300k ladder (`ctx-hooks.py`, does NOT read the window), pi yield
  (context-policy.json). Verified the hook source has no `autoCompactWindow` reference.
- vbpub-rollback DID receive and READ both my facts message and the correction: its transcript
  172665b9 shows the cross-session turns at 05:25:38Z and 05:34:06Z, followed by its own
  compaction at 05:28:31Z and a STATE.md write at 05:31:13Z. It is a live session, context ~142k
  on the pre-compaction fill, busy on its layout package.
- y2 health at 06:34Z: 24 turns, 36 calls, ~89k, 1 uncommitted file = writing boundary 1 (KI-230
  text). Monitor `bz15ajj7o` armed (30m, re-arm on expiry) with a wrapper-death branch so a crash
  is not silent.

## Audit correction (measured after the first draft)
`tester-base/tests/test_pins.py` is **stronger** than the draft said, and the draft's claim that it
"never expires" was wrong in a measurable way: it compares the record to the Dockerfile
(missing record fails, tag/digest must match, `age_source` window checked against the record's own
`resolved_at`), and the record in the repo is from 2026-10-19 while `tester-unified/Dockerfile`
pins `node:26.9.0-trixie`. What it does NOT check is that the record is recent: a record that was
correct when written passes forever. That is KI-233's exact point — keep it, but the table entry
below describing it must say "no record-age signal", not "the check passes forever".

## Operator turn 2026-12-04 (verbatim, main pane, mid-y2)
"add a instruction if not present already to be sent to every implementer, that it performs a
self-review after it deems its impl to be done - or have the controller send it after the
implementer yielded after it is done, which might be better. the idea is a self-review step
before (if) a external independant review is run"
-> DELIVERED as the wrapper route, not the brief route: `pi-impl.sh` already appends
   `implementer-prompt-rules.md` to every implementer prompt, so adding the step there means no
   brief can forget it and a yielded successor inherits it too (the operator's second option —
   the controller sends it after the run — would only reach runs a controller is watching, and it
   arrives after the work is already committed).
   Commits: `b4fa52708` (rule + README + BRIEF-TEMPLATE 9h + AGENT-INFRA-FACTS + 3 content tests)
   and `248be3e13` (the first lane FAILED on one of the new assertions: `contains` is `grep -F`
   and the needle wrapped across two lines — fixed by asserting a one-line fragment, with a
   comment; gate re-run on `248be3e13`, `scripts/controller suite`).
   The rule text: whole-diff read as a reviewer, reachability, "does each new test fail when its
   behaviour is reverted", message/doc accuracy, unintended changes; fix, commit, lane again on
   the fixed head; report what was fixed and what was consciously left; explicitly NOT a
   substitute for the independent review.
   In-flight y2 (launched 05:57Z) carries the OLD rule text: the wrapper snapshots the rule at
   launch. Its independent review still runs, unchanged.

## Operator turn (07:1xZ 12-04, verbatim, vbpub-main-controller pane)
"could/should i quite this session now and restart/resume it? claude code warns there are backgroud
jobs running...

earlier you said a implementer needed lots of tool calls for orientation, reading partial things
with `sed`. start a separate agent to investigate if adopting `https://github.com/Graphify-Labs/
graphify` would help us make things more efficient. maybe search for this URL / `graphify` in this
repo, afaik we already discussed this as a experiment. anything else we could do to make things
more efficient?"
-> (a) Restart: SAFE once my own shell children end. `scripts/controller suite`
   `rgw-suite-20261204T064234-v1001` PASSED (exit 0, `run-gate.commit=248be3e13…`, so
   `b4fa52708`+`248be3e13` are now gated AND pushed; main==origin `248be3e13`). The pi chain y2 is
   `nohup`-detached (pid 2187168 under 2187166) and SURVIVES a session restart; its verdict is read
   from `<runs>/cmru-agewindow-20261204-y2.done` + `.last.txt`, not from this session.
   (b) graphify: dispatch → the investigator agent (see below); the prior decision is
   `.controller-state/design-review-2026-11-24/TOOLS-EVAL.md` §2.1 = TRIAL with a measurement
   protocol. NO graphify reference exists in any tracked file (confirmed by grep today): the
   decision lives only in that controller-state file.
   (c) Baseline measured today for the investigator, from the chain's own run JSONLs (pairing
   `tool_execution_end` results up to the first edit/write):
   `cmru-agewindow-20261204` 60 calls/~60k tokens · `-y1` 38/~47k · `-y2` 33/~39k before the first
   edit; totals 440/376/216 calls. Also: `nyxloom/tools/jsonl-metrics.py orient` returns 0 for pi
   runs — it only parses Claude transcripts, so the estate has no pi-aware orientation metric.
   Also: earlier `sed` diagnosis CORRECTED by measurement — y2's first 31 calls are ~100%
   **bash**, and its 0 pre-edit `sed -n` ranges; the cost is cat/grep/ls of whole files, git log,
   and docs, not partial-range reads.

## Controller's own readback of y3's docs commit `98e3ad839` (07:48Z 12-04) — F1 is a REAL defect
Full text with the commands: `.controller-state/briefs/FINDINGS-cmru-agewindow-controller-2026-12-04.md`.
- **F1 (docs claim a key the code refuses):** SPEC S2.7 (y3) says the applied window "is recorded per
  target (`resolved.age_window_days`)". TRUE half: `_report_record()` emits it
  (`versions.py:1156`) and `check --json` prints it (`:2811-2815`); the `AGE WINDOW` column is
  `:1568-1580`. FALSE half: `TargetResult.state()` (`versions.py:101-119`) writes only version/
  resolved_at/age_cutoff/sources, and `_resolved()` (`version_config.py:192-194`) fails on unknown
  keys (`_keys()` `:36-39`) — so writing that key would make every later config load exit 2.
  PREFERRED FIX (a): add it to `state()`, to `_resolved()`'s allowed keys and its output, plus a
  witness test (resolve a `0` target, read the value back out of the written `cmru.toml`).
  Fallback (b): delete the parenthesised claim from SPEC and CONSUMERS, keep the two true ones.
- **F2 (verified TRUE, do not re-derive):** project/root `age_window_days = 0` IS refused
  (`version_config.py:248-251`; `versions.py:1539-1542`) while a target's `>= 0` is accepted
  (`version_config.py:276-279`); the SemVer remedy is gated on the measured match status
  (`versions.py:640-662`: `under` advises, `over` prints count+ceiling+refusal, `unknown` declines);
  CONSUMERS' DESIGN-GUIDE anchor matches `_slug()`; the ```toml``` pin stays at 6 (new example is a
  plain fenced fragment).

## Controller resume pointers (07:02Z 12-04, written as context passes 150k)
Everything a successor needs is in files; this session's prose is not load-bearing:
- **The chain**: runs `cmru-agewindow-20261204` (yielded 04:38Z) → `-y1` (yielded 05:52Z, lane PASS
  4c77247b3) → `-y2` (in flight, pid 2187168, worktree `.worktrees/cmru-versions-agewindow`).
  y2's scope = the four boundaries in `.controller-state/briefs/cmru-agewindow-20261204-y2.amendment.md`.
- **Lane truth**: read `run-gate.commit=` in `artifacts/release-program-20261027/logs/<run>.log`.
  Three unrelated lane runs share that directory today (rollback's `debian-install-v2`, the
  `694913b9` run, and mine) — table above.
- **My own open gate**: `rgw-suite-20261204T064234-v1001` (v1001, `scripts/controller suite`,
  `248be3e13`, started 06:42:54Z, 90m budget). Tracker pid 2228980; result lands in
  `artifacts/release-program-20261027/logs/rgw-suite-20261204T064234-v1001.log`. If this session is
  restarted before it lands, check that log for `run-gate.commit=248be3e13…` + a PASS.
- **Committed on main today, all pushed/gated**: `b9c401dec` (cmru backlog rows) · `c5bd82795`
  (AGENT-INFRA-FACTS) · `c1eb0b8f8` (§0 context-window half, estate-lint PASS) · `b4fa52708`
  (implementer self-review rule + README/BRIEF-TEMPLATE/AGENT-INFRA-FACTS + 3 content tests;
  its first lane run FAILED on a wrapped grep -F needle) · `248be3e13` (that fix).
- **Decided, not started**: BRIEF 2 (KI-232, parked and lane-corrected), step 2 (`nyxloom/cmru.toml`
  D1 semver + D2 `0`), step 3 (nyxloom `[versions.outputs]` + `ARG NODE_IMAGE` + estate-trap filings).
- **Review**: brief ready at `.controller-state/briefs/REVIEW-cmru-agewindow-2026-12-04.md`;
  launch on the OTHER account (`--implementer-run cmru-agewindow-20261204-y2` → volker).

## y3's report verified by the controller (08:20Z 12-04) — F1 is STILL OPEN and goes to the review
- Report committed `25c4ea666` (`cmru/REPORT-cmru-versions-agewindow.md`, 274 lines); its head
  `7e289841a` scoped the `eligible from` SPEC rule to refusals that name ONE failed candidate (the
  aligned path has none) — a genuine self-review catch, correct.
- **Controller verified the report's lane binding rather than trusting it:** the verdict JSON at
  `artifacts/.../rgw-r0-r1-20261204T075625-r1002.verdict-1.json` carries
  `"commit": "7c4e04d0d46860a98fe8302b5ace499399215ce7"` and `cmru-r0-r1`. So that claim is real.
- **F1 REMAINS:** `cmru/docs/SPEC.md:2266` still says "The applied window is recorded per target
  (`resolved.age_window_days`)". It is NOT persisted (`TargetResult.state()` writes only version/
  resolved_at/age_cutoff/sources) and `_resolved()` would REJECT that key as unknown (exit 2).
  The report does not mention it; y3 did not address it. **Decision: do not add a persisted-state
  change to this chain (last permitted yield, report already written).** Hand F1 to the independent
  review as a stated finding, and fix it in the FOLLOW-ON package (BRIEF 2), which touches the same
  files: preferred fix = add `age_window_days` to `TargetResult.state()`, to `_resolved()`'s allowed
  keys and its output, plus a witness test that resolves a `0` target and reads the value back out of
  the written `cmru.toml`; ONE-COMMIT FALLBACK = delete the parenthesised claim from SPEC, keep the
  `AGE WINDOW` column and `check --json` claims (both true).
- Minor report defect to fix in the same follow-on: the report's line ~241 says "a final PASS on the
  exact head `7e289841a` is reported below", but the head is `25c4ea666` and no table row exists for
  either. The lane in flight IS on `25c4ea666`; the sentence needs correcting with the real run id.
- Remaining face-value numbers in the report the REVIEW should check, not the controller: the live
  Docker Hub `count=9357` / `name=slim 2898` / OCI 10 pages / template 1079 / `>=26,<27` → 36 matches.

## 2026-12-04T09:0xZ — controller: my own diff read is COMPLETE for both chains

Recorded so the next session does not re-read what I already read, and so the two numbers I
corrected stop propagating.

1. **A statistic I originated and must retract: "99.2 % of tool records are partials."** False.
   Measured on the three archived streams: `cmru-agewindow-20261204` 254 partials / 110 starts /
   110 ends (**53.6 %**), `-y1` 255/94/94 (**57.6 %**), `-y2` 210/88/88 (**54.4 %**). The
   docstring's "210 of them against 88 completed calls", which is y2 exactly, is CORRECT. The
   99.2 % figure was my own pre-compaction prose; the orient-pi brief quoted it and the
   implementer repeated it in its report. The conclusion it supported ("ignore the partials")
   stands — it is the ratio that was wrong, by roughly a factor of two.
2. **F4 (new defect).** `_age_window_remedies()`'s non-rolling branch interpolates
   `_count_label(count, …)` where `count` is `None` whenever the cap status is `"unknown"`, so a
   SemVer OCI refusal with an unreadable listing prints "(None matching tags)". Untested: the
   unknown-status witness drives a ROLLING target, which takes the `else` branch.
3. **F5 (efficiency, for the reviewer to rule).** A SemVer OCI refusal pages the registry twice:
   `oci_candidates` always consumes the full listing (its `cutoff` only truncates the
   manifest-fetch loop), then `_oci_match_cap_status` re-pages via a fresh client.
4. **F1 re-confirmed at the code.** `_apply_resolved_state()` persists `result.state()`, whose
   keys are exactly version/resolved_at/age_cutoff/sources(/provenance). The SPEC's
   `resolved.age_window_days` claim is false as written; the decision stands (state it to the
   review, fix in BRIEF 2).
5. **Both chains independently fixed the same self-reference trap** (a report cannot name the
   sha it creates): cmru `843c7ff73`, nyx `cb6a1e484`. nyx then landed a CODE fix after its lane
   PASS (`09b3623c5`, `--help` descriptions), which invalidates its report's byte-identical
   claim and needs a fresh lane on the new head.

## 2026-12-04T10:20Z — THE ORIENTATION BASELINE IS INVALID (independent review, controller-confirmed)

The volker review of `orient-pi` returned **FIX-FIRST**, and its central finding is not a code
style matter: **the accepted baseline is not an orientation measurement.**

`PI_MUTATING_TOOLS = {"edit","write"}` ends orientation only on pi's two native mutating tools. The
estate's implementers do most of their edits through **bash**, so a `bash` call that writes a file
is costed as a *read* and its result enters `total_chars`. The controller re-read the two records
the reviewer cited and CONFIRMED both, verbatim:

- `cmru-agewindow-20261204-y1.jsonl:2587` — pre-edit call 10:
  `cd …/cmru && for n in 718 732 …; do perl -i -pe 's/…/…/ if $.==…' …`
- `…-y1.jsonl:10635` — pre-edit call **38, the LAST call before the boundary**:
  `cd …/cmru && /opt/mdt/venv/bin/python - <<'PY' … p = Path("src/cmru/versions.py"); s = p.read_text() … s.replace …`

So y1's "38 calls / ~47,483 tokens" contains the agent's **implementation phase**, including one
mutation in the final counted call. **My own hand-derived baseline had the same blind spot**, which
is exactly why the tool and I agreed — we shared one error, and agreement between two measurements
with a common flaw is not validation. I presented that agreement to the operator as verification.
It was not.

Consequences that bind from here:
1. **The graphify acceptance figure (≥30 % fewer orientation tokens) cannot be computed from these
   numbers.** Any trial run on the current instrument would measure edit-plus-orient, and the
   perverse incentive is real: an agent that starts mutating early through bash looks *cheaper*.
2. `docs/AGENT-INFRA-FACTS.md:150` currently points readers at this number. That must change with
   the fix, not before it.
3. The minimum fix is a mutating-bash detector (`>`/`>>`/`tee`/`sed -i`/`perl -i`/`cat >`/heredoc
   `write_text`/`open(…,'w')`/`git apply|commit|stash`/`cp|mv|rm` on a source path) that prints
   `mutating bash: N calls (first at #k)` and either moves the boundary or refuses to call the run
   "all orientation". The instrument must never report a fact it determined to be otherwise.

Also confirmed by the same review and adopted: `is_pi_stream` accepts a **stored pi session**
(`{"type":"session"}` first record, `toolCall` blocks, no `tool_execution_*` records — the estate's
own `session_extract/adapters/pi.py` supports that shape), which then reports
`no file mutation … 0 tool calls` — a confident false zero, one file type over from the C1 defect
that was just fixed. And `orient --help`'s claim is true but the tool has no schema-version or
unknown-record accounting, so a renamed event yields silence rather than a refusal.

### The overstated figure, MEASURED (controller, 10:38Z)
A minimal mutating-bash detector over the three archived streams (native boundary = first
`edit`/`write`; true boundary = first mutation by ANY means):

| stream | native boundary | TRUE boundary | first mutation | verdict |
|---|---|---|---|---|
| `cmru-agewindow-20261204` | 60 | **60** | `edit` | unaffected |
| `cmru-agewindow-20261204-y1` | 38 | **9** | `bash:perl -i` | **overstated by 29 calls = 76 %** |
| `cmru-agewindow-20261204-y2` | 32 | **32** | `edit` | unaffected |

So two of the three baseline rows survive, and the row I called the strongest corroboration
("y1 agrees exactly, which confirms the tool") is the one that is 76 % wrong. The agreement I
reported was an agreement between two measurements carrying the same blind spot.

**This is why the detector must land before the graphify trial spends anything.** A trial comparing
"orientation tokens" where one arm edits through bash and the other through `edit` would score the
bash arm as ~4x leaner for no real reason.

---

## `PLAN-2026-12-04-next-packages.md`

<!-- verbatim, 19018 B, mtime preserved in the archived directory -->

# PLAN 2026-12-04 — cmru age-window close-out + estate base-pin package

Operator answers recorded verbatim (main pane, 2026-12-04):
1. Merge: "Merge cmru only; hold nyx (Recommended)". **DONE** — merge `83a7c474b` on main.
2. Review account: "for review you can use codex with `export CODEX_SQLITE_HOME=$HOME/.codex/sqlite-shared
   CODEX_HOME=$HOME/.codex2` using luna max or xhigh as difficulty requires."
3. Base-pin trap: "Fix all 8 in one package now".
4. Next package: "1, and adhere to giving intent and overall goal with subtasks, allow impl to self yield
   with successor brief and list for optimized follow up orientation. self-review. independent review only
   on the end of series."

## What is already done this session
- cmru age-window branch merged to main as `83a7c474b` (17 commits, no conflicts).
- Verified by running the MERGED source (PYTHONPATH=cmru/src): the age refusal now names
  cutoff, `eligible from`, days remaining and four remedies with live numbers
  (`library/node` `{version}-slim` = 2834 matches, at or below the 5000 ceiling). KI-230 delivered.
- nyx `orient-pi` branch HELD unmerged (review verdict FIX-FIRST; its metric is invalid).

## The binding dependency nobody can skip
`cmru` on PATH is **7.5.0 installed from site-packages on 2026-11-24 by pip**, NOT a source
install. So the merged fix does not reach `cmru versions resolve` in the field until cmru is
released (or reinstalled from source). Step 2's config change can be *written and verified*
against source, but the operator's own reported failure stays red on PATH until a release lands.
Decision the package must carry: release 7.6.0 after the follow-up package, or source-install.

## Package sequence (operator chose option 1: three sequenced packages)

### P1 — cmru follow-up (F1, F4, 429, override path, KI-232)
One worktree `.worktrees/cmru-agewindow-followup` off main@`83a7c474b`. Closes the cmru story.
Mandatory subtasks, each a declared yield boundary:
1. F1(a): add `age_window_days` to `TargetResult.state()`, to `_resolved()`'s allow-list, and to the
   returned dict; witness resolves a `age_window_days = 0` target and reads the value back out of the
   WRITTEN `cmru.toml`. Note the CHANGES caveat the reviewer raised: an OLDER installed cmru reading a
   file a NEWER one wrote would exit 2 on the unknown key — state it, do not hide it.
2. F4: gate the `elif not rolling` branch of `_age_window_remedies` on `status`, so a count that was
   never obtained is never printed as `(None matching tags)`.
3. REV-C3: re-raise `RegistryRateLimitedError` BEFORE the broad `except RegistryError` in
   `_oci_match_cap_status`, so a Docker Hub 429 exits 5 with the saved-resume message, not 2. Witness:
   `iter_pages` raises `RegistryRateLimitedError`, CLI exits 5.
4. REV-C2: the override bypass (`versions.py:789-798`) either uses `_too_young_error` or SPEC's "every"
   is scoped, exactly as `7e289841a` scoped the eligible-from half. Staying honest either way.
5. KI-232(a): policy refusals exit 4 `REFUSED`; genuine config errors stay 2; registry 3; rate limit 5.
    Witness both directions through the real CLI.
6. KI-232(b): one `resolve` reports ALL blocking targets in one run, writing nothing (KI-176 shape).
7. Report + code-head lane (r0-r1) + the empty-output proof after it. No per-head lane table (F6).

### P2 — nyxloom config + outputs + Dockerfile (unblocks the operator's original failure)
One worktree. The operator's `cmru versions resolve` failure is ONLY fixed by this step.
1. `nyxloom/cmru.toml`: `oci.node-agent` → `tag = "{version}-slim"`, `constraint = ">=26,<27"` (D1).
2. `oci.mdt-base` → `age_window_days = 0` explicitly (D2, our own ghcr image).
3. Run `cmru versions resolve nyxloom` FROM SOURCE, commit `nyxloom/versions/oci-images.json`.
4. D4: `[versions.outputs]` Jinja template emitting the full image ref; `infra/agent-cli/Dockerfile`
   → `ARG NODE_IMAGE` + `FROM ${NODE_IMAGE} AS node-source`; build script always supplies the arg.
   Must NOT be a fixed pin in the Dockerfile — the operator rejected that explicitly.
5. A test asserting the Dockerfile consumes the generated output (the "no fixed/pinned version trap" rule).

### P3 — estate base-pin package (operator: "fix all 8 in one package now")
The 8 trap sites, each with its own record/digest discipline. Grouped by whether their project is a
cmru project with a gate:
  - cmru projects WITH a gate: `nyxloom` (nyxloomd:33 `python:3.14-slim`, :75 `NYXLOOM_BASE`),
    `cgprofile` (:35,:51 `python:3.14-slim`, published to ghcr), `pwmcp` (:47 `debian:bookworm-slim`),
    `vm-lab` (qemu Dockerfile:10 `debian:trixie-slim`), `scripts/debian-install-v2` (vm/Dockerfile:28).
  - NOT adopted by cmru, no gate file: `tester-unified-go` (:61 `golang:1.25`),
    `wings-cgroups/v1-legacy` (`golang:1.25`, `distroless/static:latest`, `debian:13-slim`).
    These need a direct `remote-gate.sh` lane choice or an explicit no-gate decision recorded.
Each site: pin to a digest (or an ARG default to a digest), and either a record or a test that fails on
drift. Do NOT silently widen an age window to make a build pass.

## How every brief in this plan is written (operator's rule 4, binding)
- **Intent + overall goal first**, then numbered subtasks. A brief that lists only subtasks makes an
  agent optimise the wrong thing.
- **Each numbered subtask IS a declared yield boundary.** `pi-impl.sh` appends the E-021 yield block,
  but it cannot invent boundaries — an undeclared task 3-of-4 produced a yield at "task 1 done" with
  four files uncommitted and no lane (2026-12-04 measured).
- **Start-priming list of `file:line` pointers.** Measured: a primed agent makes its first edit at
  ~7 tool calls; an unprimed one spent 60 one-call turns on single-range `sed` reads. This is the
  single biggest cost lever, ahead of graphify.
- **Self-yield with a successor brief**: the yielding run writes a priming brief checked by
  `check-prime.sh` (`PRIME OK`), and the successor is launched from it — never resumed across a
  user-stop.
- **Self-review before reporting** (`scripts/controller/implementer-prompt-rules.md`, `b4fa52708`):
  read `git diff <base>..HEAD` whole, ask per hunk "is this reachable / does this test fail when the
  behaviour is reverted / does this message say what the code does", fix, commit, lane the fixed head.
  Today's self-reviews caught real defects on both chains — it earns its keep.
- **One independent review per SERIES, at the end** — not per step. Reviews go to **codex luna**
  (`~/.codex2`), `xhigh` by default and `max` where the reviewer says the risk needs it, via
  `codex-impl.sh` with `CODEX_ROUTE=luna` (NOT `codex-review.sh`, which hardforces sol/`~/.codex`).
- **Gate the code head, not "the final sha"** (`241c277d7`): a lane PASS bound to the newest commit
  touching judged paths, plus `git diff --name-only <code-head>..HEAD -- <judged paths>` printing empty.
- **Read the binding line in a FINISHED log**, never a directory listing — three foreign lanes
  (rollback's debian-install-v2) shared that directory today and were nearly misattributed.

## Sequencing dependencies (honest, not workaround)
- P1 is independent and can start immediately.
- P2's step 3 (committing the resolve record) needs P1 for a clean semver resolve? **NO** — the
  merged KI-123 filter already makes semver resolvable (verified: 2834 matches under the 5000 ceiling,
  resolves against the merged source today). So P2 does NOT depend on P1. It depends only on cmru
  being run from source, not on PATH.
- P3 is independent of P1/P2 but touches `nyxloom/` and `pwmcp/` which P2 also touches →
  **do P2 before P3** to avoid a same-project overlap.

## What stays held / not done
- nyx `orient-pi` stays UNMERGED. Its detector work is a separate package NOT in this plan; the
  graphify trial is blocked until it lands. `docs/AGENT-INFRA-FACTS.md` still points at the invalid
  number — that sentence is corrected in the detector package, not here.
- cmru release decision (7.6.0 vs source-install) recorded in P1's report, executed after P2 proves
  the config change works.

## Resume anchors
- `.controller-state/HANDOFF.md` newest `## RESUME HERE` block.
- `.controller-state/PROGRAM-2026-11-24/DECISIONS-versions-age-window-2026-12-04.md`
- `.controller-state/briefs/FINDINGS-cmru-agewindow-controller-2026-12-04.md`
- Review reports: `REVIEW-cmru-…5ded76716.report.md` (MERGE-WITH-FOLLOWUP),
  `REVIEW-nyx-…faa3d9e5.report.md` (FIX-FIRST).

## P3 exact sites, measured now (this is the start-priming list — give it to the implementer verbatim)
| file:line | current base | disposition |
|---|---|---|
| `nyxloom/infra/agent-cli/Dockerfile:19` | `FROM node:26-slim` | D4 — `ARG NODE_IMAGE` from the generated output; NOT a fixed pin (operator rejected that) |
| `nyxloom/nyxloomd/Dockerfile:33` | `FROM mirror.gcr.io/library/python:3.14-slim AS wheelbuild` | digest pin (builder) |
| `nyxloom/nyxloomd/Dockerfile:75` | `FROM ${NYXLOOM_BASE}`, `ARG NYXLOOM_BASE=…:…-latest` (:30) | our own image → `age_window_days = 0` record, ARG default to a digest |
| `cgprofile/Dockerfile:35` | `FROM python:3.14-slim AS builder` | digest pin |
| `cgprofile/Dockerfile:51` | `FROM python:3.14-slim` (PUBLISHED final stage) | digest pin + record; highest value of the set |
| `pwmcp/containers/pwmcp/Dockerfile:47` | `FROM debian:bookworm-slim AS ksm-optin-builder` | digest pin (builder, reproducibility) |
| `vm-lab/src/vm_lab/qemu-image/Dockerfile:10` | `FROM debian:trixie-slim` (only FROM) | digest pin; vm-lab is a cmru project WITH a gate |
| `scripts/debian-install-v2/testing/vm/Dockerfile:28` | `FROM debian:trixie-slim` | digest pin; gate = its declared lane |
| `tester-unified-go/Dockerfile:61` | `FROM golang:1.25` | **not a cmru project, no `run-gate.toml`**; built by `shared-ramdisk-depot-manager/tools/go-base.sh:29` |
| `wings-cgroups/build/wings-pterodactyl/Dockerfile:2,19` | `golang:1.27.2-alpine`, `gcr.io/distroless/static:latest` | not a cmru project, no gate; `:latest` distroless is the worst case |
| `wings-cgroups/v1-legacy/t3a-slice-manager/Dockerfile:1,8` | `golang:1.25`, `distroless/static:latest` | same; v1-legacy may be a "record the limitation" decision |

Note `pwmcp` already carries `PLAYWRIGHT_IMAGE_DIGEST` for its playwright stage — that project has the
right idiom in-tree already; the package should copy it rather than invent a second one. Similarly
`tester-unified/Dockerfile:41` and `tester-base` + `test_pins.py` are the enforced pattern to imitate.

**Open decision for the operator (P1's report must state it, P2 depends on it):** `cmru` on PATH is 7.5.0
from site-packages. Choose (a) release cmru 7.6.0 after P1 and reinstall, or (b) source-install the
merged tree into the venv now (`pip install -e`? NO — the venv is root-owned `/opt/mdt/venv`; needs
host-escape or a package rebuild), or (c) leave PATH alone and verify everything through
`PYTHONPATH=cmru/src`. (c) unblocks the package work but does NOT fix the operator's `$ cmru versions
resolve` until a release.

### P3 SITE CORRECTIONS (measured 2026-12-05, before the P3 brief was written)
The paths in P3 above were drafted from memory and TWO DO NOT EXIST. Corrected, verified by `find`:
| plan said | actually |
|---|---|
| `vm-lab` "qemu Dockerfile:10" | `vm-lab/src/vm_lab/qemu-image/Dockerfile:10` — `debian:trixie-slim` |
| `scripts/debian-install-v2` "vm/Dockerfile:28" | `scripts/debian-install-v2/testing/vm/Dockerfile:28` — `debian:trixie-slim` |
Real sites (10, in 7 files — the "8 in 9 files" count was also approximate):
1. `nyxloom/nyxloomd/Dockerfile:33` `python:3.14-slim` (via **mirror.gcr.io**) — wheelbuild stage
2. `nyxloom/nyxloomd/Dockerfile:75` `FROM ${NYXLOOM_BASE}`, ARG default at `:30` — our own ghcr `-latest`
3. `cgprofile/Dockerfile:35` `python:3.14-slim` (builder)  4. `cgprofile/Dockerfile:51` (runtime)
5. `pwmcp/containers/pwmcp/Dockerfile:47` `debian:bookworm-slim`
6. `vm-lab/src/vm_lab/qemu-image/Dockerfile:10`  7. `scripts/debian-install-v2/testing/vm/Dockerfile:28`
8. `tester-unified-go/Dockerfile:61` `golang:1.25`
9. `wings-cgroups/v1-legacy/t3a-slice-manager/Dockerfile:1` `golang:1.25`
10. same file `:8` `gcr.io/distroless/static:latest`
**DO NOT INVENT THE PATTERN — this estate already has it**, and P3 must imitate it:
`pwmcp/containers/ocr/Dockerfile:21-22` is a correct example (`ARG DEBIAN_IMAGE_DIGEST=sha256:…` +
`FROM debian:${DEBIAN_RELEASE}-slim@${DEBIAN_IMAGE_DIGEST}`), as is
`tester-unified/Dockerfile:41` (`FROM …/node:26.9.0-trixie@sha256:…`). `grep` is **ugrep** here —
`grep -E '^(FROM|ARG)'` works; a pattern with `\${` fails as an invalid repeat.

### P3 DECISIONS SETTLED (derived from doctrine already in the repo — no operator question needed)
The doctrine is NOT new and must not be re-invented: `cmru/docs/DESIGN-GUIDE.md:41-55` already says
the age window covers external tools, not our own releases; an own artefact opts out with an
explicit `age_window_days = 0` on its TARGET, and CMRU never infers ownership. That settles both
open questions:
(a) **Own images (`NYXLOOM_BASE` → our ghcr `…-latest`, `tester-unified`'s `tester-base:local`)
    become cmru-resolved targets with `age_window_days = 0`** — exactly what P2 does to
    `oci.mdt-base`. The digest is then RECORDED in `versions/oci-images.json`, so "latest" stops
    being an invisible move while still tracking latest. Do NOT digest-freeze our own images.
(b) **External base images get a digest pin**: `ARG <X>_IMAGE_DIGEST=sha256:…` +
    `FROM image:${TAG}@${DIGEST}`, the pattern already in
    `pwmcp/containers/ocr/Dockerfile:21-22` and `tester-unified/Dockerfile:41`.
(c) **No-gate files** (`tester-unified-go`, `wings-cgroups/v1-legacy`): record an explicit
    "no gate declared for this file" line in the P3 report rather than inventing a lane.
P3 WAITS FOR P2 to finish before its brief is written: both change nyxloom, and P2 owns the
agent-cli Dockerfile while P3 owns `nyxloomd/Dockerfile` — briefing both at once invites a
conflicting edit of the same project's version contract.

## P4 — VERSION POLICY RULES (operator 2026-12-05; supersedes the "-0 spelling" fix as the real answer)
Operator's spec, verbatim in `operator-decisions.md` (2026-12-05T01:3xZ). FOUR policies + reporting:
| | policy | example | expressible today? |
|---|---|---|---|
| A | own tools: **latest local, even unreleased** | our wheels | **NO** — sources are npm/pypi/go/oci only; no local/workspace source |
| B | external default: **latest STABLE, 14-day window, automatic** | traefik -> 3.8.0 once 14d old | **NO** — constraints cannot express stable-ness |
| C | majors: **manual major pin, REPORT what it skipped** | `debian 13`, `node 26` | partly — `>=13,<14` works, but NOTHING reports that 14 exists |
| D | **allow/deny RC, beta, nightly explicitly** | traefik `-rc.3` | **NO** |
| E | `versions check` must not stop at the first failing target | operator's pasted failure | **NO** (but P1 subtask 6 KI-232(b) is the same shape) |

**MEASURED (do not re-derive):** `>=3.7.0` satisfies `3.8.0`, `3.8.0-rc.3` AND `3.9.0-nightly` — all
True. So "latest stable" is NOT a range problem; it needs a real filter. That is why `-0` feels like a
workaround: it only bounds prereleases of the version NAMED in the bound.
`-` `3.8.0` is excluded by `>=3.7.0,<3.8.0` AND by `>=3.7.0,<3.8.0-0` alike (plain SemVer range
semantics); traefik `v3.8.0` is ALREADY a plain stable tag on Docker Hub, so tls-edge staying on 3.7
is a deliberate minor-track choice, not a forced one.

### Design (one key, defaults chosen so both traps die at the root)
1. **`allow` on a target source, values `stable` | `rc` | `any`, DEFAULT `stable`** for OCI and for
   npm/go/pypi. Docker Hub variant tags (`-windowsservercore-*`, `-nanoserver-*`) are not versions at
   all, so an OCI default of `stable` removes them by construction — the traefik Windows selection
   cannot recur, and `allow = ["rc"]` opts a product into RCs deliberately.
2. **This kills the SemVer trap globally**: `version_satisfies` keeps its literal SemVer meaning, but
   the candidate set is filtered by `allow` BEFORE the constraint. A naive `>=26,<27` is then SAFE
   (the only way it admitted `27.0.0-alpha` was prerelease admission). `-0` becomes unnecessary and
   should be REMOVED from our configs once `allow` exists, not kept as folklore.
3. **Policy C = existing constraint + a reporting column.** `>=13,<14` stays the major pin; the
   resolve gains a `SKIPPED`/`AVAILABLE` disclosure naming the newest version the bound or the age
   window rejected ("debian 14.2 available, pinned to 13"). The design precedent is already in
   `cmru/docs/SPEC.md` (`discovery`, and the "not obtained / could not be assessed" vocabulary);
   do NOT invent a second vocabulary.
4. **Policy E** = the same collect-and-continue shape P1 is delivering as KI-232(b); extend it to
   `versions check` so one run names every failing target and the exit code reflects the combination.
5. **Policy A (own local) is the largest piece and needs a source-type decision first**: either a
   `local`/`workspace` source that reads the version setuptools_scm/the workspace would produce, or
   reuse of the existing `scm_dist`/`tool_deps` machinery. Investigate before designing; do not
   promise an implementation in the brief.
**Sequencing:** P4 comes AFTER P1/P2/P3 — P1 already builds the refusal-classification and
collect-and-continue machinery P4 reuses, and P2 proves the config shape. P4 is a PRODUCT package
(cmru code + SPEC + CONSUMERS), so it gets its own independent review at the END OF THE SERIES.
**Interim decision, binding until P4 lands:** configs keep `<X.0.0-0` ONLY where a variant-tag or
prerelease hazard is PROVEN (tls-edge traefik, and nyxloom node while `>=26,<27` is a live trap);
no other config adopts it as decoration, because it will be removed when `allow` exists.

### P4 note for the P1/P2 merge review (do not lose this)
- P2 committed `<X.0.0-0` defensively to `pwmcp/cmru.toml` with a comment explaining it is "safe
  either way". Under the operator's 12-05 spec that is EXACTLY the decoration P4 forbids
  ("no other config adopts it as decoration"). **P4 removes it.** Do not let a reviewer treat its
  removal as a regression: the no-decoration rule is the operator's, and `allow = stable` supersedes.
- P1's KI-232(a) chose `RefusedBeforeChange` from `cmru/errors.py` (existing house shape) and
  deliberately kept ONE aligned-source case at exit 2 with the reason "a code that said rerun after the
  window for the disjoint case would be a false promise". That judgement is CORRECT and must survive
  review — it is the both-sides proof the brief demanded, not an omission.
- P4 policy E (`versions check` must not stop at the first failing target) is the SAME shape as
  KI-232(b) which P1 is implementing now; reuse its collector rather than writing a second one.

---

## `PLAN-assay.md`

<!-- verbatim, 33560 B, mtime preserved in the archived directory -->

# PLAN-assay (T3: assay R2 cost reduction) — programme 2026-11-24

Owner: sub-controller `vbpub-assay` (Opus). Main controller: `vbpub-main-controller` (merge queue, host leases, cross-topic order). Written 2026-11-24 by an Opus planner from: PROGRAM.md, design-review `assay.md` (findings H1-H6, M1-M6, L1), SYNTHESIS.md (§3.7, §3.8, §4, §5 assay block, Q8), CODEX-SUMMARIES (assay), WORKTREES.md, `.controller-state/assay/{HANDOFF.md #7, assay-plan.yaml}`, `handovers/vbpub-assay-successor.md`, and git (verified 2026-11-24, origin/main = `313ae9dcb`). M = measured, C = computed, E = estimate.

## 1. Goal and scope

Goal: make cmru's (then ciu's and run-gate's) whole-source R2 affordable and trustworthy by (a) measuring first, (b) building one complete whole-source store of record and backfilling it, (c) reusing prior results through `--carry-forward` with one isolated-run primitive, (d) one explicit provenance object and one store-combine algebra, (e) one native R2 path per project.

In scope:
- `assay/` (src, tests, tools, docs, `nyxloom-trove/4-backlog.md`, `assay.toml`, `run-gate.toml`, `CHANGES.md`), `assay/analysis/` (campaign analysis).
- cmru R2 lane configuration and test order (`cmru/assay.toml` lane `cmru-first-release-r2`, `cmru/run-gate.toml` lanes `assay-first-release-r2`, `mutation`, `r2`, `cmru/tests/conftest.py`, `cmru/tools/mutation_campaign.py`, `cmru/src/cmru/gate_snapshot.py` seeding). cmru is T2's product: every cmru edit is agreed with `vbpub-core` first.
- Host runs on v1001/r1002 for the WP0b pilot, the cmru P2 measurement, the backfill and the B534 host self-qualification lanes, all by lease.
- Open assay branches (§3) and their worktrees.

Out of scope: run-gate code (T2: RG-296/297/298); remote-gate transport and the dev container (T1: CTL-50/51); hostobs (T4; its `assay-r2` rerun is only coordinated); B549/B550; WP7/D6 (parked); removing merged worktrees (T1 hygiene; list in §3).

## 2. Binding decisions

From PROGRAM §1/§2 and operator Q8 (SYNTHESIS §6, accepted 2026-11-24, all as recommended):
- D-A1 Store of record: a gitignored durable per-lane store `<project>/.assay/r2-store/<lane>/`, shipped with the remote-gate artifacts and re-seeded into the next run; after a complete run the store is self-sufficient and older generations are pruned (H1, Q5). Transport is T1's (remote-gate), semantics are assay's.
- D-A2 Backfill: about 3 days × 6 workers on v1001 + r1002 for the cmru whole-source store, started right after WP2 (amended) merges, before WP4 exists (H1, Q6).
- D-A3 Any `carried-unverified` kill means R2 is not PASS (PARTIAL or FAIL by the v21 rule, count disclosed). No claim-type axis. This REPLACES design-note D2 ("release claims refuse, exploratory allow") (M2, Q1).
- D-A4 Survivor probing R-a moves into Phase 1: WP8 is promoted into WP4 (H2, Q2).
- D-A5 Phase 2 / WP7 and D6 are parked; re-open only if WP0b measures an isolated replay above ~20 s (H2, Q3).
- D-A6 One R2 path per project: after WP4 is in production, retire `changed_lines` R2 lanes and cmru's `tools/mutation_campaign.py` (H6, Q4; cmru KI-199).
- D-A7 Measure first: the WP0b pilot (20 isolated replays + distinct and null witness-node counts) runs before any WP4 code (H1).
- D-A8 One provenance object `{kind: fresh|resumed|imported|carried|replayed, from_candidate_id, from_judge_sha256, match: exact-id|locus|window|hint, replay_node_id?, reason?}` in the state record, projected unchanged into verdict v21; a replayed kill is a FRESH current-judge record (`kind: replayed`, no `carry_over` block); schema 1 read-only (H3).
- D-A9 The locus and window key are advisory: an unknown or mismatching stored value is dropped and counted (`locus_unavailable`), never `MutationStateError` (H4). F14 becomes "a tampered locus is ignored, never trusted".
- D-A10 One store-combine `combine(sources, policy)` with named policies `same-judge`, `strict-shard`, `owner-manifest`, `carry-forward`, `import-unverified`; existing flags become aliases; `--carry-forward` composes with `--shard`; `--reuse-from` becomes a hint source (H5; folds B544 and the B106 prefix path).
- D-A11 run-gate stops re-validating assay flags: assay offers `assay capabilities --json`; run-gate forwards assay args after `--` and checks mounts and shard names only (H5, RG-297, T2). Order: RG-296 → CLI-EXT-45 → RG-297 (SYNTHESIS §3.7).
- D-A12 v21 is the single verdict cut, owned by WP5: B532, B545, B556 `SNAPSHOT_IO_FAILED`, B559, P4 provenance. No other package touches the verdict schema, `ReasonCode` or the closed vocabularies (M3).
- D-A13 B556 is simplified before merge to `f"{phase}: {exc}"` plus the fd-to-path note when `filename` is an int; 3-4 tests (M5).
- D-A14 cmru P2 (heavy-last) is kept as the backfill interim and not replicated; the generic form is `judge.mutation.test_order = "fast-first"` (M4, B568).
- D-A15 Extract `mutation_store.py` with a `RecordContext` before WP4 (M1, B566).
- D-A16 WP6 F-tests F1-F9, F12 (R-a variant), F16 land WITH WP4 (they are its acceptance tests); WP3b shrinks to the survivor-loop notice, `--rejudge-carried` becomes an alias of `--rejudge-outcome survived` or is dropped.

Still binding from 2026-11-18 (design note §7): D1 (isolated kill acceptable, `witness-isolated`), D3 (S1), D5 demoted (key B = hint ranking only), KI-141 whole-source claim. The keep list in assay.md §4 binds every package (unchanged `candidate_id`/`plan_sha256`/shards; asymmetry rule; pure fail-closed `candidate_locus.py`; untrusted data never raises; `judge_sha256` = executing judge; per-candidate disclosure re-derived by `assay verify`; `--list-pending` first-token format). Process: PROGRAM §2.

## 3. Current state (verified from git 2026-11-24, origin/main `313ae9dcb`)

Fact: origin/main has NO commit touching `assay/` since the WP2/WP3a merge-base `ea5dced16`; merging main into the assay branches is conflict-free for `assay/` (check `CHANGES.md` and the backlog anyway). All worktrees below are clean (0 dirty files). Nothing runs (`~/controller/runs-assay/` holds only finished runs; recheck locks).

| Branch (worktree `.worktrees/<name>`) | Head | vs main | Content | Disposition | Reason |
|---|---|---|---|---|---|
| `assay-20261118_212147-wp2-locus-record` | `7a76e3bea` | +10 / -112, unmerged | WP2: locus+window_key in progress/state records, carry_over schema 2, `record_effective_judge`, `_validate_record_locus` (raises), campaign analysis; 14 files +898/-49; tooling-tests PASS + review MERGE bound (old process), host lane never run | **amend then merge** (P-assay-02) | H3/H4: add the provenance object and make the locus advisory BEFORE any schema-2 record exists anywhere; schema 2 never shipped, so it is redefined in place (no schema 3) |
| `assay-20261118_222103-b556-oserror` | `ab76d8785` | +5 / -94, unmerged | B556 formatter (errors.py +115, runner.py phase tracking +83, 521 test lines); gate + review bound, host lane never run | **amend then merge** (P-assay-01) | M5: reduce to the one-line formatter; reason code stays `GIT_FAILED` until v21 |
| `assay-20261118_230323-wp3a-carry-forward` | `257b3c255` | +12 (stacked on WP2), unmerged | `--carry-forward DIR`, cross-judge eligibility, survivors carried, kills requeued for full re-run, 8 pairwise CLI refusals incl. `--shard`; +2056/-21; tests NEVER run, no gate, no review | **amend then merge** (P-assay-06) after P-assay-02 | rebase on amended WP2, write the provenance object, allow `--shard`, fix stale docs (M6), run its tests |
| `assay-20261118_202922-cmru-r2-p2-order` | `d6410615e` | +2 / -177 (P1 merged in), unmerged | cmru P2: `CMRU_TEST_ORDER=heavy-last` conftest sort + lane env + drift-guard test; review MERGE + r0-r1 PASS bound to `d6410615e` (main not merged since) | **amend (merge main, r0-r1) then measure then merge** (P-assay-04) | interim for the backfill (M4); P2 env enters judge_sha256, so it must merge BEFORE the backfill starts |
| `assay-ad2-4-20261105` | `8a3efa01c` | +4 / -2907, unmerged | B230 AD2-4 provisioning ladder (`_ladder.py`, isolation, `--jobs` without btrfs), B231/B232 (only on this branch), 1808 lines, never Opus-read | **archive** (tag `archive/assay-ad2-4-20261105`, remove worktree + branch; file B570) | 19 days and 2907 commits stale; cheap worker trees are not the measured cost driver (test execution is); re-decide only if the backfill measures provisioning as a cost share |
| `assay-20261119_001425-b557-window` | `ef3ce10e6` | merged (empty) | B557 never started | **drop + remove**; recreate fresh for P-assay-05 | empty, 94 behind; a fresh ciu worktree keeps the fork-point record correct |
| `assay-20261118_222108-b557-waiver-window` | `8dcba5895` | merged (empty) | duplicate | **drop + remove** | unused duplicate |
| `archive-b556-luna-860a238a3` (branch only) | `860a238a3` | unmerged, 75 files | rejected luna B556 attempt (own schema cut) | **drop** (delete branch) | superseded by D-A12; reason recorded in B556 |

Merged assay worktrees, free for T1's hygiene package (tell `vbpub-platform`, do not remove them yourself): `assay-20261118_151450-k15-hostobs-shakedown`, `assay-20261118_151803-u8b-cargo-jobs`, `assay-20261118_170642-cmru-r2-p1`, `assay-20261118_175429-p4-subfile-identity-design`, `assay-20261118_175516-b558-pathspec`, `assay-20261118_181307-wp0-locus-churn`, `assay-20261118_192238-p4-decisions`, `assay-20261118_192701-wp1-candidate-locus`.

Facts that shape the packages (verified):
- Released `assay-v12.2.0`; the provisional host lane refuses at a release ≥ 12.3.0 (`tools/self-qualification-gate.sh:827` `WINDOW`), so B557 lands before the next release.
- Internal `kind = "assay"` lanes run assay from the judged worktree's `assay/src` (run_gate.py `assay_source_setup` ~10226): the backfill uses the assay of the commit it runs at; no release needed.
- run-gate already keeps durable stores outside the worktree, PER HOST: `<repo>/.run-gate/assay-state/<project>/` and shards `<repo>/.run-gate/assay-shards/<project>/<rg-lane>/<assay-lane>/<K>of<N>` (RG-38/49/265), merged by `--merge-shards N`.
- remote-gate's `artifacts.tgz` packs only `verdict*.json`, `progress*.jsonl`, `coverage*.json`, `*.log`, `*.xml` (`~/controller/tools/remote-gate-main.py` ~632): mutation-state records are NOT shipped, so r1002 and v1001 shard stores cannot meet on one host without a transport.
- run-gate does not know `--carry-forward` (0 hits); `attach_r2_flex` (run_gate.py:14491) refuses unknown assay-only flags → carry-forward through run-gate needs RG-297 (T2).
- `tooling-tests` (assay/run-gate.toml:63) runs a fixed list, `accepts_args = true`: new `tests/core/*` files run only when passed after `--`; full `tests/core` 100 % line+branch runs in host `self-qualification-provisional` (bare-host, 210m, shared lock `assay-self-qualification`).
- cmru `assay-first-release-r2` → assay lane `cmru-first-release-r2`: whole_target, `candidate_fail_fast = true` (P1), 7h, 4g, jobs auto (2), cpus 3. P1 (M, v1001): 21 candidates mean 304 s, kills 182 s (median 76), survivors 608 s (57 % of time), 1.24 GiB, 201 % CPU.
- cmru KI-141 part 6 plans `follow_up_lane = "r2"` (the lane D-A6 retires); part 7 retires `cmru-first-release`/`assay-first-release` (§6 R6).
- Backlog (1.17 MB): front-matter index stops at B554; B558's body still says "merge pending" (it is `900609e3f` on main); highest ID on main and all branches = B561 → next free **B562**.

## 4. Packages

Common to every package: own `ciu worktree create <name> --prefix assay --feature <f> [--base <branch>] --json` off fresh origin/main (cmru packages too, prefix `assay`); brief = contract + target diff size + explicit DO-NOT-TOUCH list (verdict schema/version, `ReasonCode`, vocabularies unless the package owns them) + the two traps (`tests/fixtures/b105-coverage-exclusions.json` pins TYPE_CHECKING line numbers of edited src files; every new `src/assay/*.py` must be added to the four judge target lists in `assay/assay.toml`); `git diff --stat` checked the moment a run returns; route = volker max implementer, Opus fresh reviewer (cap 2 rounds, then one Opus decision); hand-over = branch + exact head + gate evidence bound to the head + review verdict bound to the head + (src) host lane bound to the head, origin/main merged first. "src gates" = `cd <wt>/assay && run-gate tooling-tests --fresh [-- <new test files>]` + host `remote-gate.sh v1001 assay self-qualification-provisional <sha>` (binding: `B105_REPORT_ACCEPTED commit=<sha>` in lane.log). "cmru gate" = `cd <wt>/cmru && run-gate r0-r1`. Read verdicts in a separate step.

### Wave 0 (start now; cockpit + first lease)

**P-assay-00 — decision and backlog sync (docs only).** Goal: the repo states the 2026-11-24 decisions before any code. Acceptance: backlog entries B562-B570 exist (§5 text), index rows B555-B570 added, B556/B558/B561 amended (§5); design note `DESIGN-SUBFILE-CANDIDATE-IDENTITY.md` §7 gains an "AMENDED 2026-11-24" paragraph (D-A3..A5, A8..A10, A12, A16; D2 replaced; WP7/D6 parked; R-a in WP4; order WP0b → WP2' → backfill ∥ WP3a → B566 → WP4(+WP6 F-tests) → WP5) and §5.3 F14 reads "ignored and counted". Size S. Implement-direct (the sub-controller writes it itself; volker optional). Deps: none. Files: `assay/nyxloom-trove/4-backlog.md`, `assay/docs/DESIGN-SUBFILE-CANDIDATE-IDENTITY.md`. Gate: tooling-tests (docs vocabulary test). Review: one Opus faithful-read against this §2. Closes nothing; creates B562-B570.

**P-assay-01 — B556 simplified (amend `ab76d8785`).** Goal: D-A13. Acceptance: a non-git `OSError` in snapshot prep/cleanup reports `GIT_FAILED` with message `"<phase>: <str(exc)>"`; an int `filename` adds the `/proc/self/fd/<n>` path when resolvable at raise time, else the fd number; `errors.py` stays a leaf (no `os` import; resolution happens at the raise site); phase = "last stage entered, best effort"; 3-4 tests (EPERM with int fd, path filename, phase label, unresolvable fd); test file ≤ ~120 lines; total diff vs main ≤ ~200 lines. Size S. Implement-direct. Deps: none. Files: `assay/src/assay/errors.py`, `runner.py`, `tests/core/test_b556_snapshot_oserror_message.py`, `CHANGES.md` (1-3 lines). Gates: src gates. Closes the B556 message part; reason code + cleanup a/b/c ride B567.

**P-assay-02 — WP2 amended: provenance object + advisory locus (amend `7a76e3bea`; B563).** Goal: D-A8, D-A9 before any store accumulates schema 2. Acceptance (behavioural): (1) every `carry_over` block written by `--carry-over` has `provenance.kind = "imported"`, `from_candidate_id`, `from_judge_sha256`, `match = "exact-id"`; schema-1 blocks are still READ by resume and analysis, never written; (2) `record_effective_judge` and the campaign analysis read `provenance.kind` instead of inferring import/replay from judge equality, and the from==into ambiguity comment and its special case are gone; (3) a stored locus/window_key that is unknown-schema or mismatching is dropped and counted as `locus_unavailable` in the run's progress/summary, resume proceeds by exact id, no `MutationStateError` (removes ~40 lines, `_validate_record_locus` raises nowhere); (4) the state-record provenance object is defined once (one constructor/validator) and documented in CONSUMERS as the object v21 will project; (5) existing WP2 behaviours stay (span binding, bisect index 1.3 s at 5,000 sites, dedup by candidate_id). Design-first: a ≤1-page Opus contract note appended to the design note §3.3 (field table, which writer sets which kind, validation = shape only, unknown kind ⇒ record ignored for carry, never raise) written by the sub-controller before the brief. Size S-M. Deps: P-assay-00. Files: `mutation.py` (the WP2 sites), `candidate_locus.py`, `assay/analysis/src/assay_analysis/campaign.py` + its schema + tests, `tests/core/test_mutation_locus_records.py`, CONSUMERS/DESIGN-GUIDE (contract in CONSUMERS, rationale link in DESIGN-GUIDE), fixture lines. Gates: src gates (+ pass `tests/core/test_mutation_locus_records.py tests/core/test_candidate_locus.py` to tooling-tests). Closes B563; WP2 part of B561.

**P-assay-03 — WP0b replay pilot (B562 part 1).** Goal: D-A7. Two parts. (a) Offline in the cockpit (light JSON reads only): count over every committed cmru store (`cmru/docs/evidence/r2-cmru-s12`, `r2-shard-s4`, `r2-shard-s13`, `r2-cmru-r2c-s1`) the killed records, distinct `first_failing_test` values, null ones, and kills per distinct witness file. (b) On v1001: a tool `assay/tools/replay_pilot.py` (tool, not src, like `locus_churn.py`) plus a registered command lane `replay-pilot` in `assay/run-gate.toml` (environment tester-unified, memory 2g, cpus 2, no network, artifacts `.assay/replay-pilot/`), run by `remote-gate.sh v1001 assay replay-pilot <sha>`: for 20 kills stratified over witness files, materialise the historic tree (`git archive <commit> cmru`) and the mutant, run `pytest <file>::<node>` alone on the mutant M (expect fail) and on the pristine tree P (expect pass), with the node's FILE on argv (one-file collection); record wall time split into collection and call, plus the one-file vs full-collection difference (full collection 8.3 s M). Acceptance: `.controller-state/assay/wp0b-pilot-<date>/REPORT.md` + a 1-page M section in `assay/nyxloom-trove/MEASUREMENTS.md`: r (median, p90), node-baseline cost, replay-confirms-kill rate (n/20), distinct/null witness counts, the per-release cost table at measured r, a D4/WP7 call (park if r ≤ 10 s; tell the main controller if r > 20 s) and an L1 call (null > ~10 % ⇒ fix the recorder in B564). Size S-M; volker writes tool + lane, the sub-controller runs it. Deps: v1001 lease (~1-2 h). Gate: tooling-tests. Closes B562 part 1.

**P-assay-04 — cmru P2 finished (amend `d6410615e`).** Goal: the backfill config is final. Steps: merge origin/main, `run-gate r0-r1` (cmru) bound to the new head, then on v1001 `remote-gate.sh v1001 cmru assay-first-release-r2 <head> -- --shard 1/64`, stop after ~20 candidates (cancel by run id), compare with P1 (mean 304 s; kills 182 / median 76; survivors 608). Acceptance: numbers in the hand-over and a 2-line KI note in cmru backlog; merge if mean ≤ P1 (else drop P2 and say so). Size S. Deps: lease; agree with `vbpub-core` (cmru owner) before hand-over. Gates: cmru gate. Closes nothing; feeds B562/B568.

**P-assay-05 — B557: drop assay's own R2 waiver window.** Brief exists: `~/vbpub-release-program-20261027/codex/assay-b557-brief.md` (re-check it against the backlog entry). Acceptance: B557 "Close when" (no version window in `tools/self-qualification-gate.sh`, `cmru.toml`, `run-gate.toml` comment, README; postponement record unchanged; tests cover the removal). Size S. Implement-direct. Deps: none; must merge before the next assay release. Gates: src gates (the gate script is exercised by the provisional lane). Closes B557.

### Wave 1 (single sources of truth)

**P-assay-06 — WP3a finished (amend `257b3c255` onto P-assay-02).** Goal: `--carry-forward` usable for the next cmru release. Acceptance: rebased on the merged amended WP2; carried survivors are written with `provenance {kind: carried, from_candidate_id, from_judge_sha256, match}`; kills requeued for a full re-run (until WP4) and recorded as fresh records; `--carry-forward` composes with `--shard` (each shard carries forward its own jobs only; F17-style test: shard runs then `--merge-shard-store` keep provenance and re-derive counts); remaining refusals only where semantics truly conflict (`--carry-over`, `--carry-over-reason`), others removed or justified in one line each; the run output states the survivor-loop notice (design §8 gap 5); stale CONSUMERS sentence (WP3a `docs/CONSUMERS.md:2091` "requires the exact same whole-tree judge hash") removed, CONSUMERS = contract, DESIGN-GUIDE = rationale + link, CHANGES 1-3 lines; tests F10, F11, F13 (ambiguous locus ignored), F17 pass. Size M. Implement-direct. Deps: P-assay-02 merged. Gates: src gates (+ pass `tests/core/test_mutation_carry_forward.py`). Closes WP3a part of B561.

**P-assay-07 — store of record design + interim transport (B562 part 3; with T1).** Design-first (Opus note `assay/docs/DESIGN-R2-STORE-OF-RECORD.md`, ≤3 pages). Decide: (1) canonical store `<project>/.assay/r2-store/<lane>/` in the cockpit checkout (gitignored, D-A1); per-host working copy = run-gate's existing `.run-gate/assay-state|assay-shards` (no third layout); (2) a manifest (project, lane, assay commit, judge set, totals, outcome counts, complete flag, generations); (3) the self-sufficiency invariant and the prune rule (drop `judges/<old>/` generations no carried provenance references); (4) the T1 interface (pack after a lane, re-seed before the next: RG-298/CTL-51) and the manual interim recipe (tar the host store via `hx.sh`, copy to the cockpit store, check with `assay plan --list-pending`). Acceptance: Opus-reviewed, agreed in writing by `vbpub-platform` and `vbpub-core`. Size S. Deps P-assay-00. Gate: tooling-tests. Closes B562 part 3.

**P-assay-08 — cmru whole-source backfill (B562 part 2; host time, no code).** Goal: D-A2. Preconditions: P-assay-01/02/04 merged (records carry locus + provenance; P2 env is in the judge); lease (~3 days × 6 workers). Plan: one fixed origin/main commit X; `remote-gate.sh <host> cmru assay-first-release-r2 X -- --shard K/64`, K = 1..64 (≈78 candidates, ≈3.3 h per shard at 2 workers (C), inside the 7 h budget), three lanes at once, placement per the lease, PSI rule. Shard 1 on each host first; equal `judge_sha256` (R3) before scaling. Then bring the 64 shard stores together (P-assay-07 recipe), `--merge-shards 64`, copy the merged store into the store of record with its manifest. Acceptance: ~5,022 records under one judge, counts re-derived by `assay verify`, survivors list to `vbpub-core`, wall/CPU per shard recorded (input for B570). Size L host time, S effort. Closes B562 part 2.

**P-assay-09 — v21 delta list (B567 part 1, doc).** Goal: M3. One section in the design note (or `docs/VERDICT-V21-DELTA.md`): the exhaustive v21 list (B532, B545, B556 `SNAPSHOT_IO_FAILED` + cleanup a/b/c decision, B559 precedence decision, provenance projection, modes `carried`/`carried-unverified`/`witness-isolated`/`replayed`, D-A3 rule, verify rules incl. "refuse `witness-isolated` without a node-baseline reference" and F15). Opus writes it; B559 and B556 a/b/c recommendations included for the main controller to confirm with the operator if they change tested behaviour. Size S. Deps: P-assay-02. Gates: tooling-tests.

**P-assay-10 — `assay capabilities --json` (B565 part 0; for T2 RG-297).** Goal: run-gate can stop probing `assay --help` tokens. Acceptance: `assay capabilities --json` prints a versioned, closed document of supported flags/policies/verdict schema; test pins it; documented in CONSUMERS; announced to `vbpub-core`. Size S. Implement-direct. Deps: none (can run in wave 0 if a volker slot is free). Gates: src gates.

### Wave 2 (consolidate)

**P-assay-11 — B566 extract `mutation_store.py`.** Goal: M1. Acceptance: records, validation, `record_effective_judge`, generations, provenance object, carry-forward/merge combinators move to `src/assay/mutation_store.py` with a `RecordContext` dataclass replacing the threaded judge facts (`cold_witness`, `equivalence_artifact`, `baseline_equivalence_sha256`, `kill_signal_artifact`); zero behaviour change (full existing tests green, host lane PASS); `mutation.py` shrinks accordingly; fixture lines and the four target lists updated. Size M, mechanical. Implement-direct. Deps: P-assay-06 merged. Gates: src gates.

**P-assay-12 — B565 one store-combine.** Design-first (Opus note, 1-2 pages: policy table, which flag maps to which policy, refusal matrix collapsed to policy preconditions). Acceptance: `combine(sources, policy)` in `mutation_store.py` with the five D-A10 policies; `--carry-over`, `--merge-state`, `--merge-shard-store`, `--carry-forward` are aliases with unchanged CLI behaviour (existing tests pass unchanged); B544 owner-manifest is one policy; `--reuse-from` feeds hints (consumed by P-assay-13) and the B106 prefix path is retired; `capabilities --json` lists the policies. Size M. Deps: P-assay-11, P-assay-10; T2 RG-297 lands after it (tell `vbpub-core` the flag surface is final). Gates: src gates. Closes B565, B544.

**P-assay-13 — B564 WP4: one isolated-run primitive.** Design-first (Opus note, after the WP0b numbers: `run_isolated(tests, tree) -> outcome` with a per-run node-baseline cache; one-file collection; mode recorded in `provenance.kind`, not in `judge_sha256`; the three callers and their budgets; fallbacks F8/F9/F16; hint ranking: same qualname, then file, window key B as a ranking feature; LocusIndex tie-break = flat record then newest generation, L1). Acceptance: (1) carried kill: T = {X}; replay fails on M and passes on P ⇒ fresh record `kind: replayed`, outcome killed (`witness-isolated`); otherwise full judge; (2) pending candidate with prior witnesses in the same qualname/file: top-k hints first, then full judge; (3) carried survivor: tests changed since its judge, budget-capped ⇒ on kill `witness-isolated`, else stays carried (R-a, F12 variant); (4) WP6 tests F1-F9, F12, F16 land in this package and pass; F14 per D-A9; (5) measured on the backfill store: one cmru release carry-forward run's wall time vs the C model. Size L. Deps: P-assay-03 (numbers), P-assay-11, P-assay-06, P-assay-08 (a real store to measure on). Gates: src gates. Closes B564, WP4/WP6/WP8 parts of B561.

**P-assay-14 — WP3b shrunk.** `--rejudge-carried` = alias of `--rejudge-outcome survived` (or removed; decide in the brief); notice documented; `--list-pending` shows `carry_forward=<exact-id|locus|window|hint|none>`. S. Deps P-assay-13. src gates.

**P-assay-15 — B568 fast-first.** `judge.mutation.test_order = "fast-first"` (baseline durations, prior witnesses first); cmru switches from `CMRU_TEST_ORDER`, conftest list + drift test removed (agree with `vbpub-core`). S-M. Deps P-assay-13. src + cmru gates. Closes B568.

**P-assay-16 — B560 (optional filler, any wave).** Per B560 "Close when"; hostobs rerun ~5-6 min instead of 17, coordinated with `vbpub-hostobs`. S-M. src gates.

### Wave 3 (consumers adopt, one cut)

**P-assay-17 — B567 WP5: verdict v21, the single cut.** Goal: D-A12 + D-A3. Acceptance: everything on the P-assay-09 list, verify re-derives provenance counts, F15 refused, any `carried-unverified` kill ⇒ R2 not PASS, schema pin test, v20→v21 migration note; the P4 note marked historical. Size M. Design-first = P-assay-09. Deps: P-assay-13. Gates: src gates. Closes B567, B532, B545, B559 (as decided), B556 (reason code), B561 (remaining).

**P-assay-18 — one R2 path per project (cmru KI-199).** Goal: D-A6. Acceptance: cmru runs R2 only through the native whole-target lane with `--carry-forward <store of record>`; lanes `mutation` and `r2`, `tools/mutation_campaign.py` + `tools/test_mutation_campaign.py`, and the `gate_snapshot.py` seeding (`:44-47`, `:1020-1023`) are deleted; release-preconditions / survivor-regressions lane lists updated; KI-141 becomes a pointer; ciu and run-gate audited for `changed_lines` R2 lanes and a retirement list filed. Size M. Deps: P-assay-13 in production on cmru (one release run with carry-forward), T2 RG-297 (carry-forward through run-gate), agreement with `vbpub-core` on the surviving lane name (§6 R6). Gates: cmru gate. Closes KI-199 (T2 files it).

**P-assay-19 — backlog archive + B569 (optional).** Closed items to `assay/nyxloom-trove/archive/<YYYY-QN>.md` (T1 generator); B569 after cmru KI-141 part 7. M.

**Assay release (conditional, after P-assay-17):** owed full tester-unified 5 h run, R0/R1 + R3 + review, `cmru release` via the main controller. In-repo consumers do not need it (they run from source).

## 5. Backlog work (`assay/nyxloom-trove/4-backlog.md`, done in P-assay-00)

Format: body `## BNNN — title` then `**Status: OPEN (filed 2026-11-24 from the Opus design review); severity: X.**` + body, ending `Source: .controller-state/design-review-2026-11-24/assay.md <finding>.`; append after B561. Index row in the front matter (after B554, add the missing B555-B561 rows too): `  - {id: BNNN, title: "…", type: feature|bugfix, component: mutation|evidence|gate, context_estimate: small|medium}`.

Add (next free B562, verified):
Bodies = the SYNTHESIS §5 assay text, adjusted as noted; one paragraph each plus "Close when" taken from the closing package's acceptance in §4:
- B562 (medium) `B561 economics unmeasured; backfill and store of record unscheduled` (H1) → P-assay-03/07/08; store at `<project>/.assay/r2-store/<lane>/`, RG-298.
- B563 (medium) `WP2 before merge: explicit provenance, advisory locus` (H3/H4) → P-assay-02; add "schema 2 redefined in place (never shipped)".
- B564 (medium) `WP4 = one isolated-run primitive` (H2, L1) → P-assay-13/14; add F12 to the F-tests that land with it.
- B565 (medium) `five store-combination mechanisms` (H5) → P-assay-10/12; add `assay capabilities --json` for RG-297; folds B544 + the B106 prefix path.
- B566 (low) `mutation state store has no module boundary` (M1) → P-assay-11.
- B567 (medium) `v21 is the single verdict cut` (M2/M3) → P-assay-09/17; "replaces design-note D2".
- B568 (low) `per-project heavy-test lists` (M4) → P-assay-15.
- B569 (low) `hand-maintained lane target lists` (SYNTHESIS T13) → P-assay-19.
- B570 (low) `AD2-4 provisioning ladder (B230-B232) archived unmerged`: branch `assay-ad2-4-20261105` (`8a3efa01c`) kept only as tag `archive/assay-ad2-4-20261105`; re-decide only if the backfill measures worker-tree provisioning as a material share of R2 wall time.

Amend:
- B556 status: "message part = simplified formatter (`f"{phase}: {exc}"` + fd path), merged with P-assay-01; reason code `SNAPSHOT_IO_FAILED` and the cleanup a/b/c decision ride B567. The 75-file luna attempt is dropped."
- B558 status: "FIXED (merged to main as `900609e3f`, 2026-11-18)."
- B561 status: append "2026-11-24 (operator, design review accepted): B562 precedes WP4; WP2 amended by B563; WP4 per B564 with R-a promoted; WP5 per B567 (D2 replaced: any carried-unverified kill ⇒ not PASS); WP7/D6 parked; store combine B565; extraction B566 before WP4."
- B557, B559, B560: unchanged until their packages close them.

Cross-backlog (filed by the owners, T3 sends the text): cmru KI-199 (T2, text in SYNTHESIS §5), run-gate RG-297/RG-298 (T2), CTL-51 (T1). On close, the closing package edits its entry to one status line with the closing commit.

## 6. Risks, unknowns, first measurements

- R1 r unknown → P-assay-03 before the P-assay-13 design (r = 5 s ⇒ ~6 h of kill replays per release, 30 s ⇒ ~35 h, C).
- R2 null `first_failing_test` share unknown → P-assay-03(a); high share ⇒ fix the recorder in B564.
- R3 `judge_sha256` may differ between v1001 and r1002 (image/env drift) → compare on shard 1 per host before scaling.
- R4 shard stores are per host and not in `artifacts.tgz` → interim recipe (P-assay-07) until T1 ships; never in `/tmp`.
- R5 carry-forward through run-gate needs RG-297 or a T2 stop-gap; until then only direct `assay` runs in a capped host container, never gate evidence.
- R6 cmru KI-141 part 6 sets `follow_up_lane = "r2"` (deleted by D-A6), part 7 retires first-release lanes → agree with `vbpub-core` now that native `assay-first-release-r2` survives as the follow-up lane.
- R7 the debian-rollback Codex session (not under the controller) may hold v1001 (TCG ZFS guests); ask the main controller for the lease; r1002 timings are not comparable with v1001, so WP0b and P2 measure on v1001.
- R8 review drift (WP2 5 rounds, B556 3): cap 2, contract + size, out-of-contract findings closed "by design".
- R9 new `tests/core` files run in tooling-tests only when passed after `--`; the host lane is the coverage evidence (never two self-qualification lanes at once).
- R10 B557 must merge before any assay release ≥ 12.3.0.

## 7. Done criteria (this programme)

1. WP2 (amended), B556 (simplified), WP3a (finished), cmru P2, B557, `capabilities --json` merged with bound gates, reviews and host lanes; ad2-4/b557/archive-b556 branches dispositioned; backlog B562-B570 filed and B556/B558/B561 amended.
2. WP0b report with measured r, distinct/null witness counts and the D4/WP7 recommendation, delivered to the main controller.
3. Store-of-record note agreed with T1/T2; cmru whole-source backfill complete, merged, verified and copied to `cmru/.assay/r2-store/<lane>/` with a manifest; survivors list handed to T2.
4. `mutation_store.py` extracted; one store-combine merged; WP4 primitive with WP6 F-tests merged and measured on one real cmru carry-forward run.
5. Stretch (wave 3, may slip past the 2-day sub-controller window): v21 single cut, cmru `mutation_campaign.py` retired, backlog archive.
6. `.controller-state/assay/STATE.md` current; old HANDOFF.md and assay-plan.yaml archived; successor handover current.

## Waiver: SPEC edits by non-Opus (main controller, 2026-11-28 ~10:30Z)
Peer message from vbpub-main-controller, verbatim: "I WAIVE the plan's Opus-only rule for SPEC edits for the period of the operator's no-Claude-subagents ruling. Record the waiver in PLAN-assay."
Applies to package A5 SPEC and the TIM-030 SPEC fix. Writer: Codex luna high (cap 80) with code citations for every changed normative line; review: one sol xhigh review of normative accuracy against the code (cap 40). The waiver ends with the operator's no-Claude-subagents ruling.

---

## `PLAN-core.md`

<!-- verbatim, 41094 B, mtime preserved in the archived directory -->

# PLAN-core (T2 "Estate core libraries", sub-controller `vbpub-core`)

Written 2026-11-24 by an Opus planner (read-only), verified against git at origin/main `313ae9dcb`. This file is executable without other context. History stays in the files named in section 3; this plan holds current state and next steps only.

## 1. Goal and scope

**Goal.** A small, single-owner, adoptable estate core: one process-supervision helper (procio 0.8); one colour and severity renderer; one test guard plus a containment marker (`estate_test_policy`); run-gate owning its scratch lifetime and only its own rules; a cmru engine without estate-specific gate knowledge, with documents that hold current behaviour only.

**Yours:** `cmru/`; `libraries/cli-extended/`; `libraries/test-policy/` (`estate_test_policy`, `flakehunt`); `run-gate-project/`; `ciu/` (renderer and procio adoption, CIU-220/224/225); `tester-unified/` (image pins, plus the image tests moved from cmru); and in `topos/cmru.toml` only the one-line release-gate switch for KI-191.

**Out of scope (owner):**
- T3 `vbpub-assay`: assay; every R2 campaign; `cmru/assay.toml`; KI-141 parts 6/7/9; KI-199; `.assay/r2-store`; the cmru P2 branch `assay-20261118_202922-cmru-r2-p2-order`.
- T1 `vbpub-platform`: the remote dev container; agctl, routes and the run registry; mdt-cockpit; worktree-hygiene tooling; removal of the 45 merged worktrees; the one-off scratch cleanup (CTL-41). NL-83 and MDT-104 (procio adoption) are T1's by default: offer them when procio 0.8 is released, and take them only if the main controller assigns them.
- T5 `vbpub-edge`: tls-edge. You supply the cmru items it consumes (P-core-14).
- The topos PoC worktrees `topos-{ratatui-poc,sampler-poc,singleview}-20261105` are product work: tell the main controller they belong to T4 or the topos owner, and do not touch them.
- debian-rollback, hostobs, fleetd.

## 2. Binding decisions for this topic

All review recommendations and all 17 synthesis questions were accepted as recommended (PROGRAM sections 1 and 2):
- **Q4, review H2:** containment for process-killing tests is a local fact checked by `estate_test_policy` (TP-13), not a Run-Gate lane-cap fact. P7.0a, RG-293 and the `capped_container` allowlist are dropped. The branch `run-gate-p7a-caps-20261122` stays PARKED and is archived (section 3). The Skopeo investigation in BLOCKED.md is NOT pursued.
- **cmru P7 is ONE package** (H2(3)): P7.0b becomes a pin bump plus an import smoke; `progress_paths=()`; `run_process(capture=True)` delegates to `procio.run_capture` with a new `stdin` parameter (H3); KI-180 and KI-178 items 3-4 close in the same package (L1). The design note is cut to its decisions (H2(5)).
- **P6c/P6d are retired as slices** (H3). The remaining `subprocess.run` sites migrate on touch. `_git` helpers fold into `git_auth.run_local_git` on touch. `tester_gate.py` is frozen.
- **Three supervision tiers** (H1, CLI-EXT-44): (a) CLIs use `cli_extended.procio`, which imports nothing else from the package; (b) assay and run-gate keep their own supervision ("judge independence", stated in their SPECs); (c) tests use `estate_test_policy`.
- **procio 0.8 API polish before any downstream adoption** (L3, CLI-EXT-43): `StreamResult.abandoned: bool`, a `Literal` outcome, `run_capture(stdin=)`.
- **Colour policy (Q14, M3, CLI-EXT-42):** a non-empty `NO_COLOR` disables colour, an empty one does not, and `TERM=dumb` disables. Only cli-extended is wrong today (`output.py:224` tests the presence of NO_COLOR and ignores TERM). cmru and ciu `output.py:28-30` already match the rule.
- **Renderer scope (Q14, M3):** do CLI-EXT-35, 38 and 39, plus a ciu adoption item (CIU-224); keep input-escape sanitisation. Defer 36 and 37 (no consumer). CLI-EXT-40 becomes a rule: touched call sites use the renderer.
- **Engine boundary (Q12, H4/H6):** a declared `[steps.preflight]` (JSON rows `{check,status,detail,remedy}`) replaces `release_preconditions`' exec/regex identity check and the bootstrap literal (KI-190); `gate_snapshot` takes its lanes from config. `cmru tester-gate` is retired: ciu and topos move to run-gate lanes; it is deprecated in the next cmru minor, removed in the next major with KI-182 (KI-191, CIU-225), and frozen until then.
- **Tests (Q15, M2):** oracles assert behaviour at a fake boundary, never call kwargs. A shape-only mutant is recorded as equivalent. New tests go in module-named files; round-named files are folded in when touched.
- **Each tool validates only its own rules (T12):** RG-296 `run-gate lanes --check`, then the per-project copies are deleted; RG-297 forwards assay flags opaquely; cross-project facts go to one estate lint lane.
- **Scratch (Q9):** producer-owned. The parent removes the per-run dir in `finally`; `run-gate doctor --prune` is the backstop (RG-294/295). The one-off cleanup of the 79k existing dirs runs after RG-294 merges, with the operator's OK (T1 CTL-41).
- **Shared infrastructure stays in its owner library** (M1): one GitHub transport (`hosts/github.py`), one freshness implementation (`tool_deps`, KI-198), one bundle builder (cmru `bundle-build`, consumed by T5).
- **Documents (PROGRAM section 6, M8):** no database. Backlogs keep OPEN items only, in a fixed entry shape; closed items go to `archive/<YYYY-QN>.md`, one line each. SPEC is split by chapter and holds current behaviour only (P-core-15).

## 3. Current state (verified 2026-11-24 from git; origin/main = main = `313ae9dcb`)

| Worktree / branch | Head | Merged | Dirty | Disposition | Reason |
|---|---|---|---|---|---|
| `.worktrees/cmru-release-20261106_123441-ciu-yh40ow` (also on origin) | `cf063357a` | no (1 ahead, 2770 behind) | 0 | **DROP + REMOVE** (P-core-00) | Abandoned ciu 7.24.0 candidate: `ciu-v7.24.0` was released from `62d8b67c6`, and this diff is only an older CHANGES.md source-end plus one already-released line. |
| `.worktrees/run-gate-p7a-caps-20261122` | `dc47f99e2` (`a824dab9c` RG-293 caps, `386537023` inflight races, `dc47f99e2` acceptance; run-gate-project only, +5.5k/-0.7k) | no (3 ahead, 0 behind) | 0 | **PARKED, ARCHIVE** (P-core-00) | Q4. `386537023` cannot be salvaged: its record-snapshot revalidation exists only on this branch (0 hits on main) and builds on the lane-caps record fields. |
| `/home/vscode/controller/runs/run-gate-p70a-acceptance-20261123T071910Z-869149/` (BLOCKED.md; 1.1 GB, almost all `image/base-oci`; `candidate-venv` 17 MB) | n/a | n/a | n/a | **DROP the investigation, ARCHIVE the text, DELETE the OCI layout and venv** (P-core-00) | The Skopeo config-ID mismatch mattered only for the dropped P7.0b evidence chain; `fetch-cli-extended.py` already enforces SHA-256. |
| `cmru-20261118_225536-p6a-run-process-wrapper` | `9cf2a0733` | yes | 0 | remove (T1 hygiene) | merged |
| `cmru-20261118_233854-p7-runner-procio-design` | `7f381a2c7` | yes (`e0c23b928`) | 0 | remove (T1 hygiene) | merged |
| `cmru-20261118_233933-p6b-run-process-slice2` | `7d8418727` | yes (ff) | 0 | remove (T1 hygiene) | merged |
| `ciu-20261118_140252-docs-for-7-26-20261118` | `0f6923bde` | yes | 0 | remove (T1 hygiene) | merged |
| `tur-20261118_130712-buildcg-20261118` | `7e7ab22a9` | yes | 0 | remove (T1 hygiene) | merged |
| `origin/cmru-release-*` without a worktree: `pwmcp-fph6g2` (merged), `run-gate-project-ol0i63` and `-jgenqt` (run-gate-v25.2.0 tag exists), `ciu-x6exhz` (ciu-v7.24.0 exists), `cmru-bh5yyw` (merged), `mdt-cockpit-1m25tj` (merged) | various | see left | n/a | **DROP** (main controller deletes the remote refs; P-core-00 lists them) | All superseded release candidates. KI-179 (`cmru abandon` withholds a superseded candidate) is the product defect behind them. |

No agents, runs or containers of this topic are live (the Codex sessions are idle; c5 is drained).

**Facts the packages rely on:**
- cli-extended's latest tag is `cli-extended-v0.7.0` (contains procio). `tester-unified/Dockerfile:259-260` still pins 0.5.0, and cmru lanes import `cli_extended` from the image, not from source. cmru declares `cli-extended>=0.3.0`.
- `estate_test_policy` was never released (TP-01); its entry point defaults to `--estate-policy=fail` (TP-10a).
- run-gate `_make_private_dir` (`run_gate.py:15697`, callers `:15782`, `:15846`) tries system temp, then `<repo>/.run-gate`, and cleans up only via `atexit`. Measured in `.run-gate`: 79,301 `run-gate-gitcfg-*` dirs, about 4.7k `run-gate-test-bin-*` and 253 `run-gate-test-invoke-*` (the last two from `tests/test_run_gate.py:56,731` `tempfile.mkdtemp`); `/tmp` holds 216 more.
- `cmru tester-gate` users are `ciu/cmru.toml:74-87` (ciu-gate and `--enable-docker` enroll) and `topos/cmru.toml:29`. `ciu/run-gate.toml` already has the lanes `ciu-gate`, `enroll` (needs an isolated DinD via `DOCKER_HOST`) and `ciu-run-os-integration`; `topos/run-gate.toml` has `topos-suite`.
- cmru tests read `docs/SPEC.md` (`test_cli_spec_inventory`, `test_docs_config_examples`, `test_release_notes`, `test_installer_w1_round1`) and the backlog text (`test_docs_config_examples.py:295,382-385`, `test_release_gate_provisional.py:349`).
- Sizes: SPEC.md is 744 KB in 3,785 lines (the generated CLI surface is lines 539-1442); backlogs are cmru 460 KB, ciu 756 KB, run-gate 774 KB.
- KI-187 still says "closure pending", but the evidence exists: P6b `7d8418727` passed registered `r0-r1` (HANDOFF #38, 16:31Z). Close it in P-core-00.

**History, read only if needed:** `.controller-state/c5/{HANDOFF.md,c5-plan.yaml}`, `handovers/vbpub-29-successor.md`, `HANDOFF.md` #38 and its UPDATEs, `artifacts/release-program-20261027/reports/{p6b-*,p7-cmru-design-*}`, `~/c5-runs/`.

## 4. Packages (waves)

Conventions for every package:
- **Route:** "I" = implement-direct by volker max (`CODEX_ROUTE=deepseek-volker CODEX_EFFORT=max`; Sonnet subagents on a limit error). "D" = a short Opus design note first (decisions and contract only, at most about 2 pages).
- **Review:** a fresh Opus subagent, at most 2 rounds, then one Opus decision.
- **Gates:** every touched project dir passes its registered lane on the exact head, via `scripts/controller/gate-run.sh <lane>` from the project dir; read the verdict in a separate step. Lanes: cmru, cli-extended and test-policy `r0-r1`; run-gate `--base origin/main gate-full` (selftest, assay-r1, assay-r3); ciu `ciu-gate`; topos `topos-suite`; tester-unified the new lane from P-core-12.
- **Backlog:** each package adds or closes its own entries in the same branch.
- **Briefs** state the contract, the target diff size, the allowed files, the fake-boundary oracle rule, and the containment rule (process-signalling tests only in a capped container with a private PID namespace; never in the devcontainer).

### Wave 0 (start now; all S)

**P-core-00: dispositions, archive and backlog filing.** S, I (controller or a Sonnet agent; docs and git only).

Actions:
1. Ask the main controller to delete the 7 `origin/cmru-release-*` refs of section 3. For the local candidate, first try `cmru abandon` (no argument lists the retained transactions); if KI-179 refuses, run `ciu worktree rm cmru-release-20261106_123441-ciu-yh40ow --yes` and `git branch -D` on that exact name.
2. Ask the main controller to push the annotated tag `archive/run-gate-p7a-caps-20261122` at `dc47f99e2` (message names RG-293, Q4, TP-13). Then remove the worktree and branch by exact name.
3. Archive the P7.0a run dir: tar everything except `image/base-oci/` and `candidate-venv/` into `.controller-state/core/archive/p70a-acceptance-20261123.tar.zst` and record its sha256. Delete the run dir by exact path after the main controller's OK (it is in the controller's runs dir).
4. One docs-only cmru branch: add KI-188..KI-200, close KI-187, amend KI-178/180/183/185/186 (section 5). Gate: cmru `r0-r1`, because the docs tests read the backlog.
5. RG-293 is recorded as WITHDRAWN in P-core-01's branch, so the ID stays unique.

Acceptance: no inactive topic worktree remains; the tag is on origin, with its sha in STATE.md; `tar -tf` opens the archive; the cmru gate passes on the exact head. Closes KI-187.

**P-core-01: run-gate scratch lifetime (RG-294 + RG-295).** S-M, I. Files: `run-gate-project/run_gate.py`, `tests/test_run_gate.py` (and the lane-caps-free test files), SPEC, CHANGES, backlog.

Contract:
- Each run has ONE scratch root (`.run-gate/tmp/<run-id>/`, or the temp root when it is host-visible), created and removed by the parent in `try/finally`. SIGTERM and SIGINT become exceptions, so `finally` runs on them too.
- `_make_private_dir` allocates inside that root and loses its `atexit`. Tests use `tmp_path`, not `tempfile.mkdtemp` (`test_run_gate.py:56,731`).
- `run-gate doctor --prune [--older-than DUR] [--dry-run]` removes `run-gate-gitcfg-*`, `run-gate-test-*` and `tmp/<run-id>` dirs that no live inflight record names and that are older than the longest declared lane budget (the default). It prints counts and never deletes what a live run owns.

Acceptance (behavioural, fake root): no per-run dir remains after a normal, a failing or a SIGTERM'd run; `--prune` keeps a live-record dir and a young dir and removes an old orphan; `--dry-run` deletes nothing.

Gate: run-gate `gate-full`. It unblocks T1's one-off cleanup. Closes RG-294/295; files RG-296/297/298 and the RG-293 WITHDRAWN line in the same branch.

**P-core-02: TP-13 design (D, S, Opus).** Write the design note `libraries/test-policy/docs/DESIGN-CONTAINMENT-MARKER.md`. See risk R1: the caps-only predicate from the review does NOT protect the devcontainer.

Required content:
- **Measure first in two places.** The devcontainer is already measured (2026-11-24: `memory.max`=12884901888, `pids.max`=19116, PID 1 is `sh`, cgroup `/`, many foreign processes). Still to measure: a gate container, through a capped `docker run --init` with lane caps or a tiny probe lane.
- **The predicate.** Proposed: refuse unless effective `memory.max` and `pids.max` (walked up the cgroup chain) are finite AND the PID namespace is private, i.e. every pid in `/proc` is PID 1, an ancestor of the test process, or a descendant of it.
- A marked test fails, not skips, under `--estate-policy=fail`. The marker is `requires_contained_cgroup`, with no lane identity. TP-10(a): the entry point defaults to `off`; a project opts in via `pytest.ini`.

Acceptance: an Opus review MERGE, plus the main controller's acknowledgement of the PID-namespace extension (it follows PROGRAM rule 3: pid-signalling tests only with a private PID namespace).

### Wave 1

**P-core-03: cli-extended 0.8.0 (CLI-EXT-42, 43, 44).** M, I. Files: `cli_extended/output.py`, `procio.py`, SPEC section 16, CHANGES, BACKLOG, tests.

Contract:
- CLI-EXT-42: `color_enabled` follows the section 2 rule. Tests cover `NO_COLOR` unset, `""` and `"1"`, `TERM=dumb`/`xterm`, and explicit `--color`/`--no-color` winning.
- CLI-EXT-43: `StreamResult.abandoned: bool` (and on `CaptureResult`); `outcome: Literal[...]` with the string values unchanged; `run_capture(..., stdin=None|DEVNULL|bytes)`.
- CLI-EXT-44: SPEC section 16 records the three tiers; a test proves `procio` imports only the stdlib.

Then request the release `cli-extended-v0.8.0` from the main controller, with the exact `cmru release` command. If P-core-07 (CLI-EXT-35/38) is mergeable within about 2 days, ship both as 0.8.0, which saves one image rebuild; otherwise the renderer ships as 0.9.0.

Gate: cli-extended `r0-r1`. Closes CLI-EXT-42, 43 and 44.

**P-core-04: `estate_test_policy` guard and marker (TP-12, TP-13, TP-10a) plus cli-extended adoption.** M, I, after P-core-02.

Contract:
- TP-12 upstreams P11's guard (`libraries/cli-extended/tests/conftest.py:22-111`): subreaper on, direct-child and zombie detection, pidfd-pinned kill and reap, fail even after cleanup. Plus the TP-13 marker as designed; the entry point defaults to `off`.
- cli-extended loads the plugin from source through conftest (`sys.path` plus `pytest_plugins`) until the wheel is in the image, and deletes its own guard. The children rule runs in `fail` mode (as P11 does today); the other rules run in `warn`. procio's process-killing tests carry the marker.
- Then request the TP-01 release `test-policy-v0.1.0` from the main controller.

Acceptance: a leaked child fails the test and a zombie is reported. With fake `/proc` and `/sys/fs/cgroup` roots, the marker refuses an uncapped cgroup or a shared namespace and passes capped, private ones.

Gates: test-policy `r0-r1`, cli-extended `r0-r1`. Closes TP-12, TP-13 and TP-10(a).

**P-core-05: tester-unified pin bump (the reduced P7.0b).** S, I, after the P-core-03 release (and TP-01 if it is ready).

Contract: bump `CLI_EXTENDED_WHEEL_URL`/`SHA256` (`Dockerfile:259-260`) to 0.8.0 together with cmru's pin oracle; optionally add the estate-test-policy wheel with the same fetch-and-verify pattern. After the build, smoke-test with `docker run --rm tester-unified:<new> /opt/tester-venv/bin/python -c 'import cli_extended.procio, cli_extended; print(cli_extended.__version__)'`. The main controller schedules the rebuild of the shared tag `tester-unified:local` (one capped build; every topic's gates see it).

Gate: cmru `r0-r1`, because the pin oracle lives in cmru (until P-core-12 moves it).

**P-core-06: cmru P7, one package (KI-188; closes KI-178 items 3-4, KI-180, KI-186 as re-scoped, KI-189 routing part).** M.
- Step 1 (D, S, Opus): cut `cmru/docs/DESIGN-RUNNER-PROCIO-ADOPTION.md` to its decisions (D-178, D-179, the 1800 s finite default with no off value, precedence, source diagnostics). Delete P7.0a/P7.0b, `capped_container` and the mutation and presentation tables; state that the merge unit is P7.1-P7.3.
- Step 2 (I):
  - delete runner.py's procio copy (`runner.py:384-620`) and call `procio.run_streaming(..., progress_paths=())`;
  - add `[runner] no_progress_timeout_seconds` (default 1800, per-step override, also on the `cleanup_project_step`/`clean` path); template revision stays 5;
  - `tester_gate.py` only keeps importing (switch to `cli_extended.procio.terminate_as_exit` or a thin wrapper);
  - `run_process(capture=True)` uses `procio.run_capture`, plus a new `stdin` parameter;
  - raise the floor to `cli-extended>=0.8.0` in pyproject and in `tools/installed_wheel_smoke.py`, `tests/test_packaging_cli_extended.py` and `tests/test_release_gate_interpreter.py`;
  - process-signalling tests carry `requires_contained_cgroup`, loaded from source.
- It does NOT edit `cmru/assay.toml`: no lane env keys are needed once P7.0a is gone, so the review's "KI-141 part 7 first" order no longer constrains P7. If an edit proves unavoidable, ask T3.

Acceptance (under the marker, in the gate container): a fake-clock watchdog expiry gives exit 1; a pipe-holding grandchild returns within the drain period with a holder WARN; malformed UTF-8 never fails a step whose child exited 0 (D-179); `cleanup --policy` honours the per-step override; a captured probe with a lingering grandchild times out and reaps its group.

Dependencies: P-core-03 released, P-core-04 marker, P-core-05 image. Gate: cmru `r0-r1`. After the merge, request a cmru minor release from the main controller.

**P-core-07: line-stream renderer (CLI-EXT-35, CLI-EXT-38 and input-escape sanitisation).** S-M, I, after P-core-03 has merged (same file, `output.py`).

Contract (`docs/DESIGN-LINE-STREAM-RENDERER.md` cut to severity rendering only): one engine; `CliOutput.line_stream()`; the `[INFO]/[WARN]/[ERROR]` prefix stays the machine contract and is decorated only on a TTY; multi-line writes are processed per line (copy the KI-184 regression set).

Gate: cli-extended `r0-r1`. Defer CLI-EXT-36/37 and close 40 as a rule in this branch.

**P-core-08: `run-gate lanes --check` (RG-296).** S-M, I. It validates shardability and budget margins (outer budget at least the inner budget plus 5 m) for one project or all of them. It runs in the estate lint lane once that exists (P-core-12); until then it is run by hand. Gate: run-gate `gate-full`.

### Wave 2

**P-core-09: cmru renderer adoption (CLI-EXT-39, KI-185).** S, I, after the renderer is in the image. cmru `output.py` becomes a thin adapter over the shared engine, with the same text prefixes. Gate: cmru `r0-r1`.

**P-core-10: ciu adoption (CIU-224, CIU-220).** M, I.
Replace ciu's `SeverityStream` copy (`ciu/src/ciu/output.py:25-111`, which carries the KI-184 defect) with the renderer. Route `procutil.run_cmd` through `procio.run_capture` and the `engine.py:1600` loop through `run_streaming`. Process-killing tests carry TP-13. Raise ciu's floor to `cli-extended>=0.8.0` (ciu vendors the wheel: update `vendor/` and the installer wheel list).

Acceptance: CIU-220's close test (a command exits while a background `sleep` holds stdout; ciu returns within the drain period) and a multi-line severity test. Gate: ciu `ciu-gate`; then request a ciu release.

**P-core-11: tester-gate retirement (KI-191, CIU-225).** M, D then I.
- Design note: how the ciu `enroll` and `ciu-run-os-integration` lanes get an isolated Docker daemon without cmru (a run-gate DinD-sidecar environment, or a host-mode lane on a remote worker with its own daemon), plus the deprecation text.
- Implementation: `topos/cmru.toml` runs `run-gate topos-suite`; `ciu/cmru.toml` runs `run-gate ciu-gate` and the chosen enroll lane; `cmru tester-gate` prints a deprecation WARN (next minor). Removal with KI-182 is a later major, recorded, not done now.
- Gates: cmru `r0-r1`, ciu `ciu-gate` plus `enroll` on the chosen host, topos `topos-suite`. Host time only by lease.

**P-core-12: cmru judges only cmru (KI-194; also CLI-EXT-45).** S-M, D (S: where the estate lint lane lives) then I.
- Proposed: a small root-level `estate-lint/` project (`run-gate.toml` plus tests) holding the bootstrap-doc order test, `test_dependency_levels_pyproject.py::TestRealEstate`, `run-gate lanes --check --all`, and the bootstrap-literal check moved out of `release_preconditions` (with P-core-13). The main controller confirms the new top-level dir.
- Move `cmru/tests/test_tester_unified_image.py` (5,441 lines) to `tester-unified/tests/`, with a `tester-unified/run-gate.toml` holding one lane in the `tester-unified` env.
- Delete `cmru/tests/test_gate_budgets.py` and `libraries/cli-extended/tests/test_r2_lane_contract.py` once RG-296 covers them.

Acceptance: no cmru test reads another project's files; the new lanes pass; adding a project to the PROJECTS list in `tester-unified/gen-requirements.py` turns only the tester-unified lane red.

Gates: cmru, cli-extended, tester-unified and estate-lint lanes.

**P-core-13: declared preflight (KI-190; closes KI-183).** M, D then I.
The grammar gains `[steps.preflight]`, run for every project in scope before dispatch and emitting JSON rows `{check,status,detail,remedy}`; `cmru/cmru.toml` declares `python tools/run_release_gate.py --preflight --json`. The `release_preconditions.py:84-235` exec/regex and the private `gate._current_run_gate_identity` call go away; the bootstrap literal moves to estate-lint. `gate_snapshot._ASSAY_CLOSEOUT_LANES` comes from config (coordinate with T3: KI-141 part 7 retires `cmru-first-release`).

Acceptance: a release whose scope excludes cmru still runs the declared rows; a FAIL row blocks dispatch with its remedy; one real `cmru release --dry-run` is requested from the main controller. Gate: cmru `r0-r1`.

**P-core-14: cmru release-surface items for T5 (KI-196, KI-197, KI-198; KI-192 for the touched clients).** M, I. Agree the order with `vbpub-edge` (TE-05 consumes it).
KI-196: the installer wheel set comes from the verified manifest (drop `[[project.installer.wheels]]`). KI-197: per SYNTHESIS section 5. KI-198: one freshness implementation in `tool_deps`. KI-192 + M7: move `cli.py`'s GHCR and asset cleanup into `cleanup.py` on `hosts/github.py` (one transport, one timeout and retry policy; tests fake the transport). Gate: cmru `r0-r1`.

**P-core-15 (start the design in wave 2, execute in wave 3): cmru SPEC rewrite plus backlog archive.** D (Opus, S) then I (Sonnet or volker; mechanical).
- **Layout:** `cmru/docs/SPEC.md` becomes a short index that keeps every `S-xx` ID as an anchor and links to `docs/spec/<chapter>.md` (S-CLI, S0-S16, S-REL). The generated surface (`SPEC.md:539-1442`) is replaced by a link to `docs/cli-surface.json` and a generated Markdown view. Prose is rewritten to current behaviour; history moves to `docs/archive/SPEC-history-2026Q4.md`.
- **Backlog:** `KNOWN_ISSUES_TODO_BACKLOG.md` keeps OPEN entries only, each with one header shape: `## KI-NNN - title`, then `**Status:** OPEN|PARKED (date); severity: X; owner: <topic>; links: ...`. FIXED, WITHDRAWN and SHIPPED entries become one line in `cmru/archive/2026-Q4.md`: `- KI-NNN title, closed <date>, <commit>`. The full narratives stay in git history.
- **Tests:** the SPEC and backlog readers (section 3) move to the new paths in the same branch. KI-171: the skill's verb and flag list is generated from `cli-surface.json`.
- **INDEX.md** (by state, owner, blocked; freshness-checked in CI) comes from T1's backlog-hygiene generator (agctl verb). Ask the main controller; never write a second generator; ship without INDEX.md if it is not ready.
- **Then** run the same archive pass on the `ciu/` and `run-gate-project/` backlogs (one mechanical branch each).

Acceptance: SPEC.md at most about 40 KB; every `S-xx` cited in src, tests and docs resolves (add a test); the backlog holds only open items; archive lines = closed IDs; all cmru docs tests pass. Gate: every touched project's lane.

### Wave 3 (as capacity allows; each S, I unless marked)
- KI-195: delete `cmru/src/cmru/process_guard.py` and adopt TP-12 in cmru via conftest. This drops 4 `targets` lines in `cmru/assay.toml`, so coordinate with T3, ideally after KI-141 part 7.
- KI-189 rest: fold the 13 private `_git` helpers into `git_auth.run_local_git`, on touch or in one mechanical pass.
- KI-200: split `cli.py` on touch; an explicit env mapping instead of `os.environ` mutation (M, after P7).
- RG-297: after T3's B565 design, with `vbpub-assay`.
- The real defects the review kept: KI-158, 160, 167, 179 (root of the stale candidates), 181, RG-292.
- P10d: a run-gate full-source R1 floor; measure and report before building.
- CLI-EXT-41: the first sharded R2 run; send the exact command and a host proposal to the main controller.

## 5. Backlog work (next free IDs verified on main and on every branch, 2026-11-24)

The bodies are SYNTHESIS.md section 5 verbatim unless a delta is stated. Each body ends with "Source: `.controller-state/design-review-2026-11-24/cmru-cli-extended.md` <finding>".

**`cmru/KNOWN_ISSUES_TODO_BACKLOG.md`** (`## KI-NNN - title`, then `**Status:** OPEN (filed 2026-11-24); severity: X.`, plus a row in the "Latest closeout status" table: `| KI-NNN | OPEN (...) | — |`):
- KI-188 (low): P7 as one package. Delta: "P7 does not edit cmru/assay.toml; TP-13 predicate per libraries/test-policy/docs/DESIGN-CONTAINMENT-MARKER.md".
- KI-189 (low), KI-190 (medium), KI-191 (medium), KI-192 (low), KI-193 (low), KI-194 (medium), KI-195 (low).
- KI-196 (medium) and KI-197 (low): consumer T5.
- KI-198 (low), KI-200 (low).
- KI-199 (medium): owner T3; file it, do not work it.

Close and amend in the same file: KI-187 → FIXED (P6b `7d8418727` registered `r0-r1` PASS); KI-178 items 3-4 and KI-180 are delivered by KI-188; KI-183 is solved by KI-190; KI-185's scope is CLI-EXT-35/38/39 (36/37 deferred, 40 a rule); KI-186 takes KI-189's close condition (P6c/P6d retired); KI-171 is generated from the surface (P-core-15); KI-182 goes with KI-191's major. Do NOT edit KI-141: T3 turns it into a pointer to its ledger (KI-199).

**`libraries/cli-extended/BACKLOG.md`** (`## CLI-EXT-NN — title`, then `**Status:** OPEN. **Type:** X. **Area:** Y.`):
- CLI-EXT-42 (colour policy; delta: "only cli-extended's `color_enabled` is wrong; cmru/ciu already treat an empty NO_COLOR as unset and TERM=dumb as off"), CLI-EXT-43 (procio 0.8), CLI-EXT-44 (tiers; procio imports only the stdlib), CLI-EXT-45 (delete `test_r2_lane_contract.py` after RG-296), CLI-EXT-46 (per-run scratch helper; "OPEN, waits for a consumer (T1 agctl)").
- Amend: CLI-EXT-36/37 → `**Status:** Deferred (no consumer, 2026-11-24 review M3)`; CLI-EXT-40 → `Closed — rule: touched call sites use the renderer`; CLI-EXT-34 adoption order = CLI-EXT-43, then cmru P7, CIU-220, NL-83, MDT-104; the P11 guard note → moved to TP-12.

**`libraries/test-policy/BACKLOG.md`** (`* **TP-NN title.** text`):
- TP-12: leftover-children guard (P11 semantics), adopted in cli-extended (P-core-04) and cmru (KI-195).
- TP-13: `requires_contained_cgroup`. Delta: the predicate adds a private PID namespace; see the design note. "Supersedes RG-293."
- Amend TP-10(a): the entry point defaults to off and projects opt in.
- Amend TP-01: release `test-policy-v0.1.0` after TP-10(a).

**`run-gate-project/KNOWN_ISSUES_TODO_BACKLOG.md`** (`## RG-NNN — title`, then `**Status:** OPEN 2026-11-24 (Opus design review). Severity:`, plus an index row `| RG-NNN | title | severity | OPEN 2026-11-24 (Opus design review) |`):
- RG-293: index row and a one-paragraph entry: `WITHDRAWN 2026-11-24: superseded by TP-13 (operator Q4); work archived at tag archive/run-gate-p7a-caps-20261122 (dc47f99e2), not merged`.
- RG-294 (Major; delta: also the `tests/test_run_gate.py` mkdtemp dirs, with the measured counts of section 3), RG-295 (Minor), RG-296 (Minor), RG-297 (Minor; waits for B565 with T3), RG-298 (Minor; owner T3/T1: file it, do not work it).

**`ciu/KNOWN_ISSUES_TODO_BACKLOG.md`** (`## CIU-NNN — title`, then `**Status:** OPEN (filed 2026-11-24); severity: X.`, plus an index row): CIU-224 (Minor), CIU-225 (Minor). Amend CIU-220: the design is `procio.run_capture`/`run_streaming` (helper home decided: cli-extended 0.8), and process-killing tests carry TP-13. File these in P-core-10's branch, because the ciu gate takes 100 min and a separate docs gate is not worth it.

**tester-unified** has no backlog file. Its items are tracked as cmru KI-194 and P-core-05/12; do not create a new backlog.

## 6. Risks, unknowns, measurements first

- **R1 (highest): a caps-only TP-13 predicate does not protect the devcontainer.** Measured here: `memory.max`=12 GiB and `pids.max`=19116, both finite; PID 1 is `sh`; the pid namespace is shared with every cockpit process. The recorded hazard (the container died twice) is a test signalling PID 1's child, which caps do not prevent. P-core-02 measures a gate container too and picks a predicate that refuses here and passes there.
- **R2: `tester-unified:local` is a shared mutable tag** on a host shared with a production game server. A rebuild changes every topic's gate inputs, so only the main controller schedules it: one capped build, with no other heavy work running.
- **R3: P7 changes behaviour.** D-179 replacement decoding and a finite default watchdog can turn a silent hang into exit 1. The release notes say so (cmru minor bump).
- **R4: release cycle.** cmru releases cli-extended, and cmru's tests use the image's cli-extended. The order is fixed: release 0.8.0, then the image, then P7. Never raise the cmru floor before the image carries the wheel.
- **R5:** the ciu DinD enroll lane has no run-gate-native isolated daemon today. P-core-11 checks run-gate's environment grammar first; ciu enroll may keep the frozen tester-gate longer than topos.
- **R6:** archiving breaks the docs tests (section 3). Migrate them in the same branch and prove it with the full cmru gate.
- **R7:** `cmru/assay.toml` belongs to T3. KI-141 parts 6/7 decide when `cmru-first-release` disappears, which affects KI-190's lane list and KI-195's target lines.
- **R8:** volker's parallel-session limit is unknown. Run at most 2 implementers at once; on a limit error, use Sonnet.
- **R9:** `finally` cannot run on SIGKILL or OOM, so `doctor --prune` is the backstop. Its test covers an orphan left by a killed run (fake root).
- **Measure before building:** the TP-13 predicate (R1); the P10d R1 floor; the leak sources by prefix after RG-294 (expect only killed-run orphans).

## 7. Done criteria for this programme

1. The stale worktree and the 7 superseded remote release refs are gone. The P7.0a branch exists only as an archive tag, and its run dir is archived (without the OCI layout).
2. Merged to main, each with exact-head gate evidence and an Opus MERGE: RG-294/295, cli-extended 0.8.0 (released), estate_test_policy TP-12/13 (released v0.1.0, or loaded from source with the release requested), the tester-unified image on 0.8.0, and cmru P7 (KI-188; KI-178 and KI-180 closed).
3. The renderer is in cli-extended and adopted by cmru and ciu. CIU-220 and CIU-224 are closed. `color_enabled` follows no-color.org with `TERM=dumb`.
4. `run-gate lanes --check` exists, and cmru and cli-extended no longer restate run-gate rules. cmru's suite judges only cmru, and the tester-unified and estate-lint lanes exist.
5. KI-190 (declared preflight) is merged, and KI-191 has a merged design with topos migrated and tester-gate deprecated (ciu enroll may still be pending under R5).
6. The cmru SPEC is split and current, and the cmru backlog holds only open items with a quarter archive. ciu and run-gate backlogs are archived in the same format, or scheduled with a named owner.
7. Every entry of section 5 is filed. `.controller-state/core/STATE.md` lists only open items, and each of them has an owner and a next step.

## P-fd-05 design follow-ups (2026-11-26; design handed to main at d577d07ee)
Open after the last review round; fix inside the named package, not as a design round. Full text with file:line and the wanted change:
`/home/vscode/core-runs/pfd05-review-opus-r2.md` "Follow-ups for the plan"; list in `docs/design/fleetd-runner/DESIGN.md` "Known follow-ups" (packages A-H there).
- A: FU1 event channel across docker exec; FU2 (A/C) verdict/exit consistency vs forged line; FU3 thrashguard registration single owner.
- C: FU4 exit-code 73 collision; FU8 remote executor user; FU9 waiter liveness; FU10 socket activation/mount/GID; FU11 SSH framing/idle bound; FU12 job-id grammar; FU14 legacy charge key; FU15 guard enforce vs report/off; FU16 progress keyed by assay lane; FU17 cpu_set semantics; FU18 (C/G) doc contradictions.
- C+F: FU5 campaign candidate lists; FU6 global queue home + shared aged reservation. F: FU7 unknown submit outcome resolved on the same host; FU13 aging threshold + pinned target.
- C/F: fleetd-placed controller-host jobs wait for a host cockpit runner.

## P-fd-05 implementation carve (2026-11-26 09:2xZ, vbpub-core; asked by main after q319)
Design: `docs/design/fleetd-runner/DESIGN.md` (merged d85cc6355). Order follows its "Migration order". Sizes are effort, not time limits.
Routes: impl + r1 pi DeepSeek volker; "luna" = Codex luna github2 for short, well-specified work; Opus only for H if its r1 shows risk.
(PLAN-platform.md:406 still lists P-fd-05 under platform; main's later asks put it with core.)

| id | scope (design clauses; FU; parity rows) | files | gate | after | route |
|---|---|---|---|---|---|
| A1 | RG-321: `--oom-score-adj 500` on ephemeral lanes (row i, run-gate half) | run-gate-project | gate-full | built: core-rg-oom ff706061b, waits pi r1 + merge | done |
| A2 | job event record + verdict/exit agreement (§2.2 event, §4.4; FU1, FU2; rows b, h) | run-gate-project (run_gate.py, SPEC, tests) | gate-full + estate-lint | A1 merged (then integrate ntb whichever merges second) | luna |
| C1 | `host-facts/2`: every §3.2 field with unit/source/null+reason, `validate` accepts /1 one release; FU17, FU18 (facts names), FD-049; rows f, g (facts half) | fleetd facts.py, contracts.py, cli.py, docs | fleetd r0-r1 + campaign-contract | now | pi |
| C2 | host admission core as a new pure module: §3.3 fit formula and classes, §3.4 book, queue order, priority clamp, aged reservation, waiter/charge liveness by flock, lease records (accounting only), N4 freeze refusal, job-id grammar, exit-code table; FU4, FU9, FU12, FU13, FU14, FU15, FU6 (host half); rows a, d, e, n (host half), l (charge half) | fleetd new module + tests only (no contracts.py edits while C1 is open) | fleetd r0-r1 | now (input = mapping with the §3.2 names) | pi |
| B1 | NOT a separate package (main, 2026-11-26): hostobs builds it once as its M3 B3-B6 + B8 (`annotate` + `events` + freeze sample; hostobs plan §6.5). The two superseded design points (annotate at observer; issuer uid + unverified label, no pidfd) are folded into thrashguard-p1-fix1 and C2 docs | hostobs (Rust) | hostobs contract gate | accepted by hostobs; A3 unblocks when B6 merges (+ thrashguard P2) | owner's |
| B2 | host-setup persistent `MemoryLow` for dev-interactive.slice | mdt-cockpit/host-setup | host setup render gate | owner ask (platform) | owner's |
| C3a | agent socket/ssh framing and verbs probe/facts/have/put/submit/status/progress/cancel/fetch/lease; §5 server-side validation; FU5 (candidates put), FU11, FU16; rows j, m (protocol half) | fleetd | fleetd gate + socket lifecycle probe | C1, C2 | pi |
| C3b | executor in a transient scope, stop-collect-teardown, reaper for restart/dead executor/reboot (§4.3, §4.5); FU8 (runner user does checkout/collect); rows c, l | fleetd | fleetd gate + live probe on a worker | C3a | pi |
| C3c | host service: systemd socket+service units, tmpfiles dir, `fleetd-clients` group, devcontainer mount, forced command relay; FU8, FU10; row m (host half) | fleetd + mdt-cockpit host-setup (agree with platform) | socket lifecycle probe, host lease from main | C3a | luna |
| C4 | CIU-218 restricted forced-command enrollment (FD-009) | ciu | ciu-gate | C3a (fixes the wrapper command name) | luna |
| A3 | freeze-aware stall watch + `max_park_s` shared key + run-gate registrant (FU3: run-gate stays the only registrant; agent only deregisters/thaws on cancel/reap). Same cut as thrashguard P4 | run-gate-project | gate-full | B1 + thrashguard P2 | pi |
| H | local run-gate lease client: create stopped, bind immutable ID, ack before start, durable reattach record (§3.4 lease + failure table); row n | run-gate-project | lease protocol + restart parity gate | A2, C3a-c | pi; Opus review only if r1 shows risk |
| D | result byte ranges + remote-gate client switch, legacy slots kept; row k | scripts/netcup, scripts/controller (agree with platform) | remote-gate parity rows + live lane | H | pi |
| E | `dev` as agent job: payload, pty, workspace lock, OOM adj, remove `max_s` | scripts/controller/dev (agree with platform) | dev contract gate + live job | D | luna |
| F | fleetd campaigns + dr runner, R2 store carry (RG-298); FU5, FU6, FU7, FU13 | fleetd, dr runner (agree with rollback) | campaign gate + live batch | E | pi |
| G | remove legacy flags, slots, snapshot; FU18 rest | fleetd, scripts | compatibility gate | all clients migrated | luna |

Controller rulings for the follow-ups (reversible; put in briefs):
- FU1/FU2: no inherited fd. `run-gate --event-file <abs path outside the checkout>` appends JSON lines (lane started: lane, container id, image id, job id, api; final verdict: lane, verdict, exit code). A consumer takes a verdict only when the event, the anchored line and the exit code agree.
- FU4: prerequisite-missing exit = 79 (73 is taken by fleetd's runner).
- FU6/FU13: one reservation rule on the host; fleetd's aged head waits with wait>0 on its pinned target; `aging_s` is a required `/etc` value.
- FU14: required `/etc legacy_charge_bytes`.  FU15: only guard `enforce` needs `frozen_units`.
- FU17: in /1 a non-null `cpu_set` is refused (2, reserved like `shard`); "designated CPUs" = the worker slice allow-list. NARROWS the design: tell main at C1 hand-over.

Order agreements (platform, 2026-11-26 09:2xZ): B2 is folded into P-plat-32. Before D/E: P-plat-26b (RG-315) and P-plat-29 (cancel keeps the resume store) land in scripts/netcup/runner/remote-gate.py; nothing open on scripts/controller/dev or remote-gate.sh. C3c: platform has open mdt-cockpit/host-setup changes (19m, P-plat-32): agree dispatch with platform then.

B1 owner answer (hostobs, 2026-11-26 09:2xZ): B1 = hostobs M3 packages B1-B6 + B8 (no separate package); B8 freeze sample (HOB-102) in review, B1 in progress; hostobs tells core when B6 merges. Full plan .controller-state/hostobs/PLAN-M3-carve.md §6.5. Binding for A3, thrashguard P4 and the fleetd frozen_units reader (C3):
- `annotate` is on the OBSERVER socket (group hostobs-observer); control answers `unknown-verb` until M6 (thrashguard DESIGN §4/§6c say control: fix text there).
- Issuer = `uid:<n>` + unverified peer label; no SO_PEERPIDFD incarnation; a reader accepts `thrashguard.*` only from uid 0 or the configured thrashguard uid.
- Names open/append-only, only the `thrashguard.` prefix closed; freeze/thaw are points sharing boot_id+seq; `seconds` only on thaw.
- Events ring is RAM only: a window is complete only if it starts at/after the probe's `started_real_ns` and nothing in it was displaced, else unknown (never 0). Query at least `max_park_s` back; cross-check sampled `cgevents.frozen` where it matters.

---

## `PLAN-edge.md`

<!-- verbatim, 35107 B, mtime preserved in the archived directory -->

# PLAN-edge (T5): tls-edge and its consumers

Owner: sub-controller `vbpub-edge` (Opus). Main controller: `vbpub-main-controller` (merges, releases, host leases, cross-topic order). Written 2026-11-24 from: PROGRAM.md, design review `../design-review-2026-11-24/tls-edge.md` (finding IDs H1..L4 below refer to it), SYNTHESIS.md sections 2-6, WORKTREES.md, and the repo at origin/main `313ae9dcb`. This file is the topic's source of truth; history goes to `.controller-state/edge/archive/`, current state to `.controller-state/edge/STATE.md`.

## 0. Operator re-scope (2026-11-24 ~06:00Z, via the main controller) — overrides any conflicting text below

- O1. The older tls-edge running LIVE on the controller host at `/root/tls-edge-LIVE` is never touched. It may serve as external reachability for real e2e tests.
- O2. There is NO production Mattermost and nothing to migrate.
  - P-edge-L1 (live cut-over) is WITHDRAWN, and so is the rule "no live Mattermost redeploy before P-edge-L1"; M-1 is moot.
  - Mattermost is ignored from now on. Keep P-edge-01 only because it is already done: finish its review, and reword its cut-over notes generically. They become: "a tls-edge 3.x edge with its Calls preset enabled holds 8443 on that host, so disable it before `ciu up`". Mattermost is no longer a lane in later packages unless a change touches its files (P-edge-06/07 still gate it if they do).
- O3. Repo tls-edge may be installed and tested on r1002/v1001 at any time: proxy, cert services, h2/h3, demo services. Everything running there may be removed or reused, including r1002's tls-edge-936kml-*, tls-edge-demo-1/-2 and jitsi-xb1peu-*.
  - The r1002 lease for this is GRANTED (exact names; tell the main controller what is removed).
  - Never print or commit the real domain.
- O4. NEW package P-edge-11 (demo services): voice-screen-share `fluxer-server` and `jitsi-server` run as demo services behind the repo tls-edge.
  - Each has an admin plus 2 regular users, created up front by ciu hooks.
  - Credentials are random and stored in ciu secret storage (`GEN_LOCAL` entries in the project store), readable by the operator through one documented, exact command.
  - Split:
    - P-edge-11a: repo changes, lanes `fluxer-server suite` + `jitsi-server suite`.
    - P-edge-11b: deploy on r1002 behind a fresh repo tls-edge install (replacing tls-edge-936kml), with e2e evidence: each user signs in, HTTPS through the edge works on h2 and h3, and media ports are reachable. A transcript goes in a report, with no domain and no credentials in it.
  - P-edge-11b reruns once after tls-edge 4.0.0 (P-edge-10) as the upgrade acceptance, and also carries the P-edge-02 manual `ciu check` transcript.
- O5. Hosts: RAM overcommit is intended and swap is used. The only stop signal is PSI memory full avg10 >= 3.
- O6. Implementers: volker budget 1 concurrent run (binding). Overflow +1 on github2 (`CODEX_ROUTE=deepseek-github2`, key `OPENDESIGN_API_KEY_GITHUB2`). On `tier_limit_exceeded`, resume the same thread later; never relaunch fresh.
- Releases (approved 06:40Z): get.py installs releases only. 11b(1) = a fresh get.py install of v3.1.1 on r1002. 3.2.0 (non-breaking) is cut by main after P-edge-02 + 04b and accepted on r1002 by `get.py update` + the real `ciu check` transcript. 4.0.0 (P-edge-10) is accepted the same way. Each release hand-over gives main the exact `cmru release` command.
- Order: P-edge-11a runs now on the github2 slot, parallel to P-edge-02 on volker (no shared files). P-edge-11b follows after 11a is merged, with the lease above. The rest of the waves stay as below.

## 1. Goal and scope

Goal: tls-edge becomes one schema, one validator enforced on every path, one supported deployment path (get.py instance + ciu), a cmru-built bundle, release data in one place, and a consumer contract that consumers test against instead of reading tls-edge internals. Mattermost Calls media leaves the edge and is published directly by Mattermost (like Jitsi JVB). First fix: the red consumer test on main.

In scope (directories):
- `tls-edge/` (whole product: `ciu-stack/`, `src/tls_edge_cli/`, `scripts/`, `edge-proxy/`, `installer/`, `get.py`, `cmru.toml`, `assay.toml`, `run-gate.toml`, docs, backlog).
- `voice-screen-share/mattermost-server/` (Calls media path, consumer tests, docs, MIGRATION.md).
- `voice-screen-share/jitsi-server/tests/test_project.py` (imports `tls-edge/scripts/render_standalone.py`; must follow the consumer-contract change).
- `voice-screen-share/README.md` (port plan and "Calls defaults" section).
- Top-level `/workspaces/vbpub/mattermost-server/`: NOT a product. It is gitignored pre-move residue (old rendered `ciu.toml` with the live instance identity, `hooks/__pycache__`), kept as the MIGRATION.md rollback aid. Disposition: park, never delete; ask the main controller whether MIGRATION phase 2 is done before proposing removal.

Out of scope: live host cut-over and any live Mattermost redeploy (operator-gated, P-edge-L1); cmru-side changes (T2: KI-194/196/197/198); assay root `unsafe_symlink_omissions` (T3: B569); the estate AGENTS.md "Tests" rule text; FEAT-01, metrics, dev-cert hook (stay in backlog); mattermore, fluxer. Other consumers (pwmcp, nyxloom/ntfy, topos/pwmcp-instance) use only `ingress_public`/`websecure`/`secure-headers@file`; unchanged, documented by P-edge-05.

## 2. Binding decisions

From PROGRAM sections 1-2 and the operator (2026-11-24, "tls-edge questions: as recommended, rework as you see fit. coverage gate, make reasonable decision"); SYNTHESIS Q10, Q11, Q15 accepted as recommended.

- D1 (H1, H3; TE-01). One validator, `tls_edge_cli.config`, on every path: a ciu hook in `ciu-stack/` (`validate_config(config, ctx)` preflight per ciu SPEC S9.5, so `ciu check` and `ciu up`'s automatic preflight refuse; `run()` under `[tls_edge.hooks] pre_secrets` re-checks), `render_standalone.py` (its copy deleted) and the CLI. Unknown override keys refused (open tables: `acme.dns.environment`, `secrets`, `hooks`). `[tls_edge] schema = 1`; newer refused, older migrated by `migrate()`.
- D2 (H2; TE-02). One field table drives prompts, answers, override writing and the proposed merge. `--answers` = sparse override in schema shape (`[tls_edge.http3] enabled = true`). `_ANSWER_KEYS`, `_FIELDS`, the hand-built `proposed` and every `value_at(..., default=...)` fallback go; defaults come only from the rendered defaults file.
- D3 (H4, H5, Q10; TE-03/04). Only get.py + ciu instance is supported; `scripts/install.sh` deleted; the CLI takes a stack dir (dir containing `ciu-stack/`), so it serves a checkout (`consumer.env` optional); `edge-proxy/` not committed, generated by `render_standalone.py --out DIR` as a trial artifact; certbot hook on the instance restarts the resolved Traefik container, never writes synced files.
- D4 (H6; TE-05). cmru `bundle.toml` + `cmru handler bundle-build` (KI-126, cmru 7.3.1). Delete `build-artifact.sh`, `write-bundle-manifest.py`, most of `stage-wheels.py`; keep the unlisted-wheel refusal; one GitHub fetcher; no maintainer scripts in the bundle; one equivalence build as proof.
- D5 (M2; TE-06). `TLS_EDGE_RELEASE_NOTES` version-agnostic (install + verify); version prose only in pending notes before the tag; released CHANGES sections immutable from now on (existing post-tag edits stay); no history in INSTALL.md. Bundled versions from the manifest: cmru KI-197 (T2).
- D6 (M7, Q11; TE-09). Mattermost publishes Calls media directly (host `public_port` TCP+UDP to container `port`). tls-edge deletes its Calls preset (table, `mattermost-calls-*` entrypoints and ports, CLI questions, agreement tests) in the next major; schema 2 `migrate()` drops `calls` with `enabled = false` silently and refuses `enabled = true` with a pointer to the Mattermost stack.
- D7 (M8; TE-10). New instances keep ACME state where `ciu --reset`, `down -v` and `ciu clean` cannot delete it: an explicit hostdir outside `stack/` (`<instance root>/shared/acme`), or an adapter-created external volume if P-edge-D1 finds that unworkable. `acme.volume_name` adoption stays.
- D8 (M4; TE-07). `consumer_contract(effective) -> dict` renders `consumer.env` and `tls-edge show --json`: `TLS_EDGE_DOMAIN`, `TLS_EDGE_NETWORK`, `TLS_EDGE_HTTPS_ENTRYPOINT`, `TLS_EDGE_HEADERS_MIDDLEWARE`, `TLS_EDGE_HTTP3`, `TLS_EDGE_PUBLIC_PORTS`. Consumer tests import it from `tls-edge/src`, never defaults files or the standalone renderer.
- D9 (Q3). Keep ciu for the stack (secrets for DNS-01, naming, health gate). Revisit only if CIU-162/163 stay open past the live migration.
- D10 (M6, Q15; TE-08). Coverage rule for tls-edge (concrete, binding for every package that touches `src/tls_edge_cli/`):
  1. R1 stays whole-target, line + branch, `fail_under = 100.0` over every module in `src/tls_edge_cli/` (new modules join `targets`).
  2. `allow_excluded = true`. A line or branch may be excluded only by an inline pragma of the form `# pragma: no cover -- <class>: <reason>` with `<class>` one of `os-error` (an `OSError`/fsync/replace failure path), `main-guard` (`if __name__ == "__main__"`), `tty-only` (code reached only with a real interactive prompt backend).
  3. Budget: at most 12 excluded lines in the whole package. `tests/test_coverage_policy.py` (a lint, not a behaviour test) parses the sources, fails on a pragma without a valid class and reason, and fails over budget. A budget raise needs the package reviewer's explicit approval in the verdict.
  4. Tests drive public boundaries only: `tls_edge_cli.cli.main([...])` against a temporary instance or stack dir with the cli-extended fake prompt backend, or public functions of `tls_edge_cli.config`. Forbidden: monkeypatching `tls_edge_cli.*` attributes to reach a branch, asserting template source text, asserting a config literal equals itself. An unreachable branch is deleted, not tested.
  5. Mutants that change only call shape are recorded as equivalent (estate rule, SYNTHESIS T4).
  The assay `release-gate` lane enforces 1-2; the policy test enforces 2-3; reviewers enforce 4.
- D11 (process, PROGRAM section 2). Implementers: Open Design volker at MAX effort (explicit `CODEX_EFFORT=max`); fallback Sonnet subagents. Design and review: fresh Opus subagents, never forks; at most 2 review rounds per package, then one Opus decision (merge / fix-forward / drop). Merge only by the main controller.
- D12 (docs, L1; TE-11). Facts (ports, keys, defaults) live in `ciu.defaults.toml.j2` and `tls-edge show`; docs link there. ARCHITECTURE keeps rationale only. Backlog keeps open items only; closed ones go one line each to `tls-edge/archive/2026-Q4.md` (PROGRAM section 6).

## 3. Current state (verified 2026-11-24 from git; origin/main = main = 313ae9dcb)

tls-edge VERSION 3.1.1 (tag via 5ce76d3dc, 2026-11-21). Last tls-edge/vss commit on main: 5ce76d3dc. No unmerged tls-edge or vss branch exists.

| Worktree | Branch, head | State | Disposition |
|---|---|---|---|
| `.worktrees/tls-edge-acme-volume-path-20261121` | same name, b5984c7f0 | merged, 0 ahead, clean | drop+remove via T1's merged-worktree hygiene package (tell the main controller; do not race T1) |
| `.worktrees/tls-edge-config-cli` | tls-edge-config-cli-20261120, 9ba90bb43 | merged, clean | same |
| `.worktrees/tls-edge-jitsi-default` | tls-edge-jitsi-default-20261121, 5e6a00842 | merged, clean | same |
| `.worktrees/feat-vss-jitsi-20261104` | none: NOT a registered worktree (no `.git`) | stray 82 MB copy of 2026-11-03; feature merged in f80080ed5 | drop: report to T1/main for removal by exact path after `diff -rq` of its `voice-screen-share/` vs main shows nothing unique |
| `/workspaces/vbpub/mattermost-server/` | ignored dir | pre-move residue | park (section 1) |

Ignored main-checkout state, never touch/print/commit: `tls-edge/ciu-stack/ciu.toml.j2` (local site override, real domain), `tls-edge/{dist,artifacts,logs,.run-gate}`, `voice-screen-share/mattermost-server/{.ciu,vol-*,*.pre-vss-move}` (live state, secrets), `voice-screen-share/jitsi-server/{.ciu,vol-*}`.

Red on main by reading: `voice-screen-share/mattermost-server/tests/test_calls_defaults_agree.py:50` asserts `tls["calls"]["enabled"] is True`; tls-edge 3.1.0 defaults `[tls_edge.calls] enabled = false`. Lane: `cd voice-screen-share/mattermost-server && run-gate suite`. `voice-screen-share/README.md` "Calls defaults" still says ON in both places.

Live facts (docs only; see M-1): live edge = hand-made compose project `edge-proxy` from `/root/tls-edge-LIVE` (`edge-traefik`, `edge-dockerproxy`; ports 80, 443, 9443, 8443 TCP+UDP Calls). Live Mattermost moved to `voice-screen-share/mattermost-server` (MIGRATION.md phase 1 done; phase 2 and the new-path `ciu up` unknown). No get.py instance exists anywhere, so nobody depends on `install.sh`, the Calls preset or the 3.1 answer keys.

Cross-project test couplings: `cmru/tests/test_cli_build_output_semantics.py:481-494` reads `tls-edge/cmru.toml` and `scripts/build-artifact.sh`; `cmru/tests/test_installer_getpy_fresh_render.py:65` re-renders `tls-edge/get.py` (an installer-config change needs a re-rendered committed `get.py`); `cmru/tests/test_installer_asset_names.py`, `ciu/tests/tests/test_ciu_202_global_only_roots.py:118-119` name tls-edge files; `voice-screen-share/jitsi-server/tests/test_project.py:211-227` imports `render_standalone.py`; `voice-screen-share/mattermore/tests/test_isolation.py:53` checks mattermore has no tls-edge Calls routers.

## 4. Packages and waves

Common to every package: implementer brief states contract, target size, forbidden shortcuts (D10.4), files touched; implementer compiles/tests in the remote capped dev container once T1 delivers it (until then capped one-off containers on v1001/r1002 under a lease from the main controller, exact container names; never pytest in the devcontainer). Evidence = the registered lanes listed, run on the exact head, log carrying `run-gate.commit=<head>`. Review = fresh Opus subagent given `tls-edge.md`, this plan's package text and the diff; cap 2 rounds. Gate every project dir the merge touches.

Lane names: tls-edge `tests`, `release-gate` (assay R0/R1/R3; required whenever `src/tls_edge_cli/` or `tests/` changes); vss `mattermost-server suite`, `jitsi-server suite`; cmru `r0-r1` (verify the ordinary-suite lane name in `cmru/run-gate.toml` before use); ciu `ciu`.

### Wave 0 (now)

**P-edge-00: file the backlog (docs only)**. Goal: the backlog entries of section 5 land on main so every later package closes a numbered item. Acceptance: entries exactly as section 5; no other file changed. Size S. Implement direct by the sub-controller itself (docs-only commit on branch `edge-backlog-20261124`, trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`); one fresh Opus read (cap 1 round). Deps none. Files: `tls-edge/KNOWN_ISSUES_TODO_BACKLOG.md`, new `tls-edge/archive/2026-Q4.md`. Lanes: tls-edge `tests`. Closes nothing; creates TE-01..TE-12.

**P-edge-01: Mattermost owns its Calls media path (fixes the red test)**. Goal: Mattermost publishes Calls media directly, no longer depends on tls-edge L4 entrypoints; its consumer test checks the real contract instead of tls-edge defaults.
Acceptance (behavioural, on the RENDERED compose parsed as YAML, never template text):
- With defaults (`calls.enabled = true`, `expose_public = true`), the `mattermost` service publishes `<public_port>:<port>/tcp` and `<public_port>:<port>/udp` (8443:8443) on the host and carries no `traefik.tcp.*` / `traefik.udp.*` labels; `MM_CALLS_ICE_HOST_PORT_OVERRIDE == public_port`; `MM_CALLS_UDP_SERVER_PORT == MM_CALLS_TCP_SERVER_PORT == port`.
- With `calls.enabled = false` or `expose_public = false`: no published Calls ports and no Calls env. (Parity with today: no public exposure means no public media.)
- The Mattermost public media port is disjoint from every port tls-edge can publish without its Calls preset (80/tcp, 443/tcp, 443/udp), computed from `tls_edge_cli.config.validate_config` on the rendered tls-edge defaults with `http3.enabled = true` (public function, imported from `tls-edge/src`); skip only if tls-edge is absent from the checkout.
- `test_calls_defaults_agree.py` becomes `test_calls_media_contract.py`; the tls-edge-template entrypoint test is deleted. Render via ciu's library render if importable in tester-unified, else Jinja2 over the stack's own template with the rendered defaults and one stub `deploy` namespace in a helper.
- Docs to the new path, no history: vss README (8443 row "Mattermost, direct publish"; "Calls defaults" rewritten), Mattermost README, `docs/DESIGN-GUIDE.md` "Calls media path" (drop 9443/8444), `docs/CONSUMERS.md`, and in `MIGRATION.md`/`CONSUMER.md` a "Calls cut-over" note: the live hand-made edge holds 8443, so Mattermost is not `ciu up`-ed from this revision until the edge's 8443 listeners are removed in the same window (P-edge-L1).
Size S. Implement direct. Deps none. Files: `voice-screen-share/mattermost-server/{ciu.compose.yml.j2,ciu.defaults.toml.j2 (comment),tests/,*.md,docs/}`, `voice-screen-share/README.md`. No tls-edge file (its cross-read test still holds at 8443; it goes in P-edge-06). Lanes: `mattermost-server suite`. Closes the red test; vss side of TE-07/TE-09.

### Wave 1 (after P-edge-01 is in the merge queue)

**P-edge-02: one validator on every path, unknown keys, schema (TE-01)**. Goal: D1.
Decisions fixed here (no design note):
- Validation core needs only stdlib + Jinja2 (move `tomlkit` imports into the writers), so it runs in ciu's venv in a checkout and in the instance venv.
- Public functions in `tls_edge_cli.config`: `load_site(stack_dir) -> (defaults, overlay, effective)`; `check_override(defaults, overlay)` (unknown keys, open-table types, schema); `validate_config(effective)` (cross-field, unchanged semantics, returns the port plan).
- The override `ciu.toml.j2` is plain TOML, not templated; Jinja markers in it are refused. Documented in INSTALL.md section 4.
- Hook `ciu-stack/hooks/validate_edge.py`: imports `tls_edge_cli.config`, on `ImportError` prepends `Path(__file__).resolve().parents[2] / "src"` and retries; `validate_config(config, ctx) -> list[str]` (S9.5) and `run(config, ctx) -> dict` (raises on the same findings, else `{}`); re-reads defaults and override from `parents[1]` for the key check; declared `[tls_edge.hooks] pre_secrets = ["hooks/validate_edge.py"]`.
- `render_standalone.validate` = shared functions + its standalone-only rule (no `[tls_edge.secrets]`); keeps its public names (`load_config`, `validate`, `render_outputs`) for Jitsi's test until P-edge-05.
- `[tls_edge] schema = 1`; `configure` writes it; absent = 1; greater than the release's = refused; `migrate()` exists with no rules yet.
Acceptance: each of five bad overrides (`acme-tls` + `ports.https = 8443`; Calls port = HTTPS port; `static` without lineages; typo `[tls_edge.http3] enable = true`; `schema = 99`) fails `ciu check` (exit 2, in memory, no Docker), `render_standalone.py --check`, `tls-edge validate` and `configure --dry-run` with the same message text; a good override passes all four. If `ciu check` cannot run in tester-unified, the test calls the hook's `validate_config` on a config from ciu's library render and a manual `ciu check` transcript goes with the hand-over. Size S-M. Implement direct. Deps P-edge-00. Files: `src/tls_edge_cli/`, `ciu-stack/{hooks/,ciu.defaults.toml.j2}`, `scripts/render_standalone.py`, tests, `docs/INSTALL.md`. Lanes: tls-edge `tests` + `release-gate`; `jitsi-server suite`. Closes TE-01.

**P-edge-03: behavioural oracles first (TE-08 part 1)**. Goal: pin the bugs that happened before the refactors of wave 2. Acceptance: (a) for a matrix {http on/off, http3 on/off, calls on/off (until P-edge-06), https 443/8443 where valid}, `sorted(port plan from validate_config) == sorted(rendered compose ports)` for both the standalone render and ciu's library render; (b) through ciu's library render (no Docker): no volume target lies under a configfile target's parent directory (the 3.0.0 ACME failure, 2d8a0b825), and ciu and standalone produce the same `traefik.yml` (parsed YAML equality, after normalising `base_dir` mount prefixes); (c) `tests/test_coverage_policy.py` implements D10.2-3; `assay.toml` flips to `allow_excluded = true` with a comment citing D10. Size S-M. Implement direct. Deps: P-edge-02. Files: `tests/`, `assay.toml`, `pyproject.toml` test extra only if ciu must be added (see section 6 M-3). Lanes: tls-edge `tests` + `release-gate`. Closes part of TE-08.

**P-edge-D1: Opus design note (decisions only, ~2 pages)**: `tls-edge/docs/design/2026-11-schema-and-contract.md`. Decides: (1) field-table shape and sparse answers grammar (INSTALL section 8 example rewritten in schema keys); (2) `consumer_contract()` keys, value formats, `show --json` envelope, consumer import path; (3) schema 2 migrate rules; (4) ACME location (D7): path, owner/mode, resolution in a checkout, upgrade of a 3.1 `acme-data` instance, and whether ciu S6 allows an explicit hostdir outside the stack dir (read `ciu/docs/SPEC.md` S6). Size S. Fresh Opus writes, a second fresh Opus reviews (1 round). Deps P-edge-02 queued. Unblocks P-edge-04/04b/05/06.

**P-edge-04b: ACME state outside compose's reach (TE-10)**. Goal: D7 per P-edge-D1. Acceptance: a new instance's rendered compose mounts ACME state from the decided location, and a render-level test shows the source is neither a project volume nor a stack `vol-*` dir (so ciu SPEC S6.4 reset/clean cannot remove it); `acme.volume_name` adoption unchanged; 3.1 upgrade path in INSTALL.md section 6. Size S. Implement direct. Deps P-edge-D1. Files: `ciu-stack/`, `installer/adapter.py` (if it creates the dir/volume), tests, INSTALL. Lanes: tls-edge `tests` + `release-gate`. Closes TE-10.

### Wave 2

**P-edge-04: one field table, sparse answers (TE-02)**. Goal: D2 per P-edge-D1. Acceptance: adding a hypothetical setting needs one field-table row plus the defaults key (shown in the note, not tested); `configure --answers` with a sparse override changes exactly the named keys and keeps comments; an answers file with an unknown key or a 3.1 flat key (`http_enabled`) is refused with a message naming the schema key; every managed field is still written explicitly (keep-list property); `configure --dry-run` prints the diff and port plan; CLI tests rebased on the CLI boundary per D10.4 (the private-helper tests in `test_cli_config.py`/`test_cli_runtime.py` are rewritten or deleted). Size M. Implement direct. Deps: P-edge-D1, P-edge-03. Files: `src/tls_edge_cli/{cli,config}.py` (a new `fields.py` allowed), tests, `docs/INSTALL.md` sections 3-4 and 8. Lanes: tls-edge `tests` + `release-gate`. Closes TE-02; rest of TE-08 (CLI side).

**P-edge-05: rendered consumer contract (TE-07)**. Goal: D8. Acceptance: `configure` writes all contract keys to `consumer.env` from `consumer_contract(effective)`; a hand edit of `domain` followed by `tls-edge configure` (or `validate`) re-syncs or refuses, never silently drifts; `tls-edge show --json` prints the same dict; Jitsi's `test_project.py` and Mattermost's media-contract test use `consumer_contract` (and the validator's port plan) instead of `render_standalone` internals and defaults files; `docs/CONSUMERS.md` + `CONSUMER_GUIDE.md` state the contract once and link to `show --json`. Size S-M. Implement direct. Deps: P-edge-04 (field table), P-edge-01. Files: `src/tls_edge_cli/`, tests, `voice-screen-share/jitsi-server/tests/test_project.py`, `voice-screen-share/mattermost-server/tests/test_calls_media_contract.py`, tls-edge consumer docs. Lanes: tls-edge `tests` + `release-gate`; `jitsi-server suite`; `mattermost-server suite`. Closes TE-07.

**P-edge-06: delete the Calls preset (TE-09)**. Goal: D6. Acceptance: no `calls` key, entrypoint, port or CLI question remains in tls-edge; schema = 2; an override with `[tls_edge.calls] enabled = false` (what every 3.1 `configure` wrote) migrates silently and validates; `enabled = true` is refused naming `voice-screen-share/mattermost-server` direct publish; `tests/test_calls_defaults_agree.py` deleted; port-plan oracle matrix drops the calls axis; backlog limitations "Mattermost Calls media requires explicit edge opt-in" and "One media pair per edge" removed (archive lines); `docs/CONSUMERS.md` says L4 media is published by the app directly (examples: Jitsi JVB, Mattermost Calls); `consumer-examples/pattern-e-media-udp` re-expressed as direct publish or deleted (implementer picks, states why). Release impact: breaking -> next tls-edge release is 4.0.0 (`feat!:` commit). Size S-M. Implement direct. Deps: P-edge-01 merged, P-edge-04. Files: `ciu-stack/`, `src/tls_edge_cli/`, tests, docs, `consumer-examples/`. Lanes: tls-edge `tests` + `release-gate`; `mattermost-server suite`; `mattermore suite` (its isolation test names tls-edge Calls routers: update if it reads tls-edge files). Closes TE-09.

**P-edge-07: one deployment path (TE-03, TE-04)**. Goal: D3. Acceptance: `scripts/install.sh` deleted, named nowhere (`traefik.yml.j2:45-46` fixed); the CLI takes a stack dir (dir containing `ciu-stack/`) on a checkout or instance, `consumer.env` optional for a checkout; `edge-proxy/` removed from git, gitignored, generated by `render_standalone.py --out` (tests render into `tmp_path`); bundle ships neither; certbot hook on an instance restarts the container resolved like `verify.sh` does (~3 s, documented) and changes no synced file (test: fake `docker` on PATH records the restart of the resolved name; stack tree hash unchanged); standalone re-renders certs with `--stamp`; README Quickstarts B-E become links into INSTALL.md, A says "trial, generated". Size M. Implement direct. Deps P-edge-02, -04. Files: `scripts/`, `src/tls_edge_cli/`, `edge-proxy/`, `.gitignore`, README, INSTALL, CONSUMER_GUIDE, ARCHITECTURE (paths only), tests, and the external citations of `edge-proxy/conf.d/middlewares.yml` (R-3). Lanes: tls-edge `tests` + `release-gate`; `jitsi-server suite`; `mattermost-server suite` (R-3); ciu `ciu` if `test_ciu_202_global_only_roots.py` reads a removed file. Closes TE-03, TE-04.

**P-edge-08: cmru bundle builder (TE-05)**. Goal: D4. Acceptance: `tls-edge/bundle.toml` with `[vendor]` (requirements generated from the ciu + CLI + interactive closure), allowlisted operator-only members, `[stage]` only for the first-party wheel fetch (ciu, cli-extended, tls-edge-cli) through one fetcher; `steps.build` calls `cmru handler bundle-build`; equivalence build on one commit: old vs new manifests list the same operator files and wheel distributions/versions (differences explained), two new builds byte-identical (SOURCE_DATE_EPOCH); `tests/test_installer_offline.py` passes on the new bundle; an extra wheel is still refused. Cross-topic: T2 changes or deletes `cmru/tests/test_cli_build_output_semantics.py:481-494` in or before this merge (KI-194; ask via the main controller). `[[project.installer.wheels]]` stays until cmru KI-196 ships; then a follow-up drops it and re-renders `get.py`. Size M, medium risk. Implement direct. Deps P-edge-07; cmru >= 7.3.1 (bundle-build exists). Files: `tls-edge/{bundle.toml,cmru.toml,scripts/,get.py}`, tests. Lanes: tls-edge `tests` + `release-gate`; cmru `r0-r1`. Closes TE-05.

### Wave 3

**P-edge-09: release data, docs, small duplication (TE-06, TE-11, TE-12)**. Acceptance: `TLS_EDGE_RELEASE_NOTES` version-agnostic; INSTALL.md without release history; ARCHITECTURE one socket-proxy allowlist, no "single source of truth" claim, ports stated only by link to defaults/`show`; backlog per section 5 cleaned (resolved items archived, drops done, middleware library folded into FEAT-01, mkcert item moved to T1's MDT-106); `requirements-test.txt` deleted (pyproject `test` extra is the one list; check `run-gate.toml`/docs references); `scripts/release.sh` deleted (README points to `cmru release`); `tests/test_release_config.py` config-literal tests removed (the variants test goes when cmru KI-197 lands). Size S. Implement direct (Sonnet fallback fine). Deps: P-edge-06, P-edge-07, P-edge-08. Lanes: tls-edge `tests` + `release-gate`. Closes TE-06, TE-11, TE-12.

**P-edge-10: release tls-edge 4.0.0**. Sub-controller prepares: CHANGES pending notes (breaking: Calls preset removed, install.sh removed, edge-proxy generated, answers grammar, schema 2, ACME state location; upgrade steps), gates bound to the release head, Opus series review of all T5 merges (one review over the series). Main controller runs `cmru release tls-edge` (never `--resume`). Deps: P-edge-09. Closes: programme release.

**P-edge-L1: live cut-over (operator-gated, not scheduled)**. Prerequisites in this order: TE-01, TE-10, TE-04, TE-09 released. One window: install the 4.0.0 instance (adopt `ingress_public` + the ACME volume), stop the hand-made edge, `ciu up` the instance (no 8443), then `ciu up` Mattermost from `voice-screen-share/mattermost-server` (publishes 8443 directly). INSTALL.md section 8 is rewritten for this in P-edge-09. Runs only on the operator's explicit order through the main controller.

Dependency summary: P-edge-00 -> 01 (wave 0, parallel OK) -> 02 -> 03 and D1 -> 04b; D1 + 03 -> 04 -> 05, 06 (06 also needs 01 merged) -> 07 -> 08 -> 09 -> 10. Parallelism: at most 2 implementers at once (02 then 03 overlap little; 04b runs beside 04; 05 beside 06 only if they do not both edit `config.py` heavily: serialise 05 after 06 if the diff overlaps).

## 5. Backlog work

File: `tls-edge/KNOWN_ISSUES_TODO_BACKLOG.md` (format: `## Known limitations` and `## Roadmap`, entries `### <ID> — title` then prose). No TE- IDs exist yet (verified with `git grep`), so TE-01 is next. P-edge-00 adds under `## Roadmap`, before FEAT-01, each with a final line "Source: `.controller-state/design-review-2026-11-24/tls-edge.md` <finding>":

Body of each = the matching decision in section 2, two to four sentences, current state only:
- `### TE-01 — validation never runs on the ciu path` (D1; H1, H3)
- `### TE-02 — config schema exists three times` (D2; H2)
- `### TE-03 — four deployment paths` (D3; H4)
- `### TE-04 — certbot hook inert on the instance` (D3; H5)
- `### TE-05 — hand-rolled bundle build` (D4; H6)
- `### TE-06 — three release-notes sources` (D5; M2)
- `### TE-07 — implicit consumer contract` (D8; M4; note the vss red test is fixed by P-edge-01)
- `### TE-08 — tests exercise the wrong renderer; coverage rule` (D10; M5, M6)
- `### TE-09 — Calls media through Traefik` (D6, decided 2026-11-24; M7)
- `### TE-10 — ACME state deletable by routine commands` (D7; M8)
- `### TE-11 — docs restate facts` (D12; L1 and the plans table: drop DOCKER-USER, multi-Traefik, log aggregation; fold the middleware library into FEAT-01; mkcert to mdt-cockpit)
- `### TE-12 — small duplication` (L4: `requirements-test.txt` vs the pyproject `test` extra; `scripts/release.sh` vs `cmru release`; the override is plain TOML)

Also in P-edge-00: in "Instance packaging follow-ups" delete the KI-115 bullet (done) and change the live-migration bullet to "after TE-01, TE-10, TE-04, TE-09 (see TE-09 for the Calls cut-over)". Create `tls-edge/archive/2026-Q4.md` with one line per removed item: `- KI-115 publication note — done (cmru KI-115, 489bdb8c8)`.

Closing (each package in its own commit): remove the TE entry, add archive line `- TE-NN title — closed by <merge commit>`. Limitations removed: "Mattermost Calls media requires explicit edge opt-in", "One media pair per edge" (P-edge-06), "acme-data volume loss" (P-edge-04b). Roadmap removed in P-edge-09: DOCKER-USER, multiple Traefik, log aggregation (archive "dropped: host setup / no demand / host logging"), middleware library (into FEAT-01), mkcert (moved); the east-west limitation loses its DOCKER-USER sentence. vss has no backlog file; do not create one.

Cross-topic (filed by owners; tell the main controller if missing): cmru KI-194, KI-196, KI-197, KI-198 (T2; SYNTHESIS section 5 text); assay B569 (T3; tls-edge `assay.toml` drops its omission copy when it lands); MDT-106 takes mkcert (T1).

## 6. Risks, unknowns, measurements first

- M-1 (first action): ask the main controller for the live facts it can read (exact-name `docker ps`/`docker port` on `edge-traefik` and on the Mattermost containers; whether MIGRATION phase 2 and the new-path `ciu up` happened). Risk: after P-edge-01 merges, a routine `ciu up` of Mattermost on the live host would try to bind host 8443 while the hand-made edge holds it, and Mattermost would fail to start. Mitigation: MIGRATION/CONSUMER notes (P-edge-01), the main controller records "no Mattermost redeploy before P-edge-L1" in its operator-facing state.
- M-2: confirm ciu's hook `config` argument shape (root table or `tls_edge` subtree) and that `ciu check` runs `validate_config` of a `pre_secrets`-listed module (SPEC S9.5/S13.4a) before writing P-edge-02's brief; read `ciu/src` call sites, do not guess.
- M-3: is ciu importable in the tester-unified venv (`/opt/tester-venv`)? P-edge-03(b) needs ciu's library render; if absent, add ciu from `ciu/` source via the pyproject test extra or a path import, and say which in the brief.
- M-4: the cmru test coupling (section 3) can turn cmru's lane red from a tls-edge-only diff; every T5 package touching `tls-edge/cmru.toml`, `get.py` or `scripts/build-artifact.sh` gates cmru `r0-r1` too.
- R-1: schema 2 migration must not drop a live setting silently: only `calls.enabled = false` (and its port keys) is dropped; everything else unknown is refused.
- R-2: P-edge-08 changes the release path; the equivalence build is required evidence, run in a capped container, never in the devcontainer.
- R-3: removing `edge-proxy/` breaks any doc or consumer pointing at its committed files (nyxloom P110 report, Mattermost README:338 and `ciu.compose.yml.j2:245` cite `edge-proxy/conf.d/middlewares.yml`): P-edge-07 repoints them at `ciu-stack/conf.d/middlewares.yml` (gate those project dirs).
- R-4: a real domain lives in ignored local files (`tls-edge/ciu-stack/ciu.toml.j2`, Mattermost generated files); never print, copy into briefs, or commit them.
- U-1: whether ciu S6 allows an explicit hostdir outside the stack dir (decided in P-edge-D1).

## 7. Done criteria (this programme)

All of P-edge-00..10 merged (each with lanes bound to its head and an Opus verdict), so: the Mattermost suite is green with the direct-publish contract; all four config paths refuse the same bad overrides with one message; one field table and schema-shaped answers; one deployment path (`install.sh` gone, `edge-proxy/` generated, certbot hook correct); bundles from cmru `bundle-build`, reproducible; Calls preset removed with a migration; consumers test against `consumer_contract()`; ACME state survives reset/clean; D10 enforced by `assay.toml` + `test_coverage_policy.py`, no source-grep or config-literal tests left; backlog has open items only, archive the closed lines; tls-edge 4.0.0 released by the main controller after a series review; `.controller-state/edge/STATE.md` says DONE with heads and tag; merged worktrees reported to T1.

---

## `PLAN-hostobs.md`

<!-- verbatim, 35039 B, mtime preserved in the archived directory -->

# PLAN-hostobs (T4), 2026-11-24 clean-up programme

Owner: sub-controller `vbpub-hostobs` (Opus). Main controller: `vbpub-main-controller` (SendMessage). Written by the T4 planner from a read-only survey; heads verified ~06:00Z (origin/main = local main = `313ae9dcb`). This file is the topic's source of truth; re-read it after any compaction. Live state: `.controller-state/hostobs/STATE.md`.

## 1. Goal and scope

**Goal:** turn hostobs from a protocol refined against a fake into a probe that serves real samples over a real socket. Order: producer-first (live slice before history), on one vocabulary, with a simpler protocol (no server-side waiting; JSON only where JSON consumers live).

**In scope:**
- `hostobs/` (crates, `bins/probe`, `python/`, `docs/`, `fixtures/`, `tools/`, backlog); `docs/design/hostobs/` (cite; edit only where a package says so).
- The parked branch `hostobs-20261121_195652-p5b34-20261121`.
- The hostobs side of the cgprofile boundary (docs and backlog pointers only).
- iogovmon (controller addendum 2026-11-24): the IGM-FILL write-up of the r1002 fill experiment, IGM-19/20/21, importing the validation tooling, and the iogovmond timer decision (P-20/P-21).
- Dispositions of the three stale topos worktrees (§3.3).

**Out of scope:** act (M2b), install/spans (M3), observer (M5), sessions (M6), `bins/tui`, cgprofile/iogovmon code, T1's generic dev container, the `tester-unified-rust` image itself (T2; T4 only requests a crate-cache addition, P-08), assay B569 (T3), removal of merged worktrees (T1 hygiene; T4 supplies its list), merging to main (main controller only).

## 2. Binding decisions

These come from PROGRAM §1/§2 (all review recommendations and synthesis questions accepted) and from the findings in `.controller-state/design-review-2026-11-24/hostobs.md`.

- **D1. P5b-3/4 stays PARKED** (§2.7, F1). It is never merged as is; whatever survives is ported in P-17 (§3.2).
- **D2. Live vertical slice next** (F1, Q5): a minimal driver and a sampler feeding `current`/`subscribe`, shown on a VM, before any history work.
- **D3. History read view producer-first** (F1). HOB-28/39 fold into it, and the HOB-62 ceilings are re-derived there.
- **D4. Crate/vocabulary unification before P5c** (F2).
- **D5. No server-side waiting** (F3, Q5). Every request finishes in its own turn:
  - history pages end early with `END reason page` + `next`;
  - a one-block reply is refused with `too-many-requests` when the connection's own Query pool is non-empty, and with `budget {"pool":"query"}` when the global pool is full;
  - the retry pass, outstanding `current`, D-W30 and uid rotation are deleted.
- **D6. `docs/PROBE-PROCESS.md` before driver code** (F10). Backend calls never block.
- **D7. P5b-4 shrunk** (review §3) to named `LISTEN_FDS`, `SO_PEERCRED`, a poll loop, config and socketpair acceptance. `SO_PEERPIDFD`/issuer handling moves to M3/M5.
- **D8. Sizing** (F7, Q13):
  - workload: ≤500 cgroups, 5k PIDs, ≤16 telemetry clients;
  - `max_rows` 1024; history concurrency 2 per connection and 8 per probe;
  - unified keys are probe-wide;
  - per-uid Live/Query pools: P-03 decides (default: drop them, keep the per-uid connection and selection caps).
- **D9. JSON only at observer/control** (F11, Q13). Span emission is a documented JSON line on the observer socket (synthesis §3.3).
- **D10. Implementers compile and test before each commit** (F4, Q1). Through `hostobs/tools/dev` until the T1 container exists, one call at a time:
  - `fmt -- --check`;
  - `clippy --workspace --all-targets -- -D warnings`;
  - `test -p <crate>`;
  - `python3 -I hostobs/tools/check-lints.py hostobs`.

  Only lanes on the exact head count as evidence.
- **D11. Review cap ≤2 Opus rounds** against the acceptance criteria and size, then one Opus decision (Q2). Out-of-contract findings go to the backlog.
- **D12. Oracles test behaviour at a fake boundary.** Sizes come from the encoder helpers, never from copied literals (F5, Q15).
- **D13. Keep list** (review §4): the sans-IO core; `finish(id)`; shared selection streams; typed columns with quality; the version prefix; strict parsing; the codec fixtures; the store write lint; the `QueryBackend` seam shape; `tools/dev`.
- **D14. Boundaries** (plan v4 §A.1, §G):
  - cgprofile is frozen to fixes plus the M4 `mark` forwarder until hostobs 1.0, and shares no code;
  - act never writes `io.cost`, `io.weight` or sysctl;
  - iogovmon reads hostobs only after M3 (H2).
- **D15. Current state only** (F14). The Codex HANDOFF.md (96 KB) and plan.yaml are archived.
- **D16. Obsolete:** "local main +47 is the target" (local main = origin/main `313ae9dcb`, which contains `9bd4e5dcd`); the Sol/Luna/github2 routing; "do not run tools/dev".

## 3. Current state (verified from git 2026-11-24)

### 3.1 Main
No hostobs, cgprofile, iogovmon or topos commits since `3ff249e93` (#12).

- **Probe:** the sans-IO core lives in `bins/probe/src/*` with a retry pass (`server.rs:586`, `conn.rs:459/515`); `main.rs` is the M0 scaffold; `Peer{uid,pid}` exists; there is no `Pool::Query`.
- **Dependencies:** `client`→`proto`; the probe's declared deps (kernel, ruzstd, serde, serde_json, toml) are unused; kernel/model/store/eval depend on nothing. `Cargo.lock` has 32 packages, none of libc/rustix/nix. `unsafe_code = "forbid"`; `deny.toml` allows MIT/Apache/BSD/ISC and denies multiple versions.
- **Lanes:** lint, selftest, conformance, assay-r1, plus the hand-run assay-r2 (HOB-45).
- **Backlog:** highest ID on main is HOB-61; HOB-62 exists only on the branch; HOB-63+ is unused on every ref.
- **Clients:** `crates/client` and `python/hostobs_client/conn.py` both have `subscribe`; there is no `hostobsctl` (M3).

### 3.2 hostobs branches and worktrees
| Item | Head | State | Disposition |
|---|---|---|---|
| `hostobs-20261121_195652-p5b34-20261121` (worktree and branch) | `07e04988e` | 31 ahead / 48 behind; base `3ff249e93`; clean. lint/selftest/assay-r1 PASS on this exact head (`rgw-{lint-20261123T083442,selftest-20261123T083547,assay-r1-20261123T083808}-v1001`). Review never completed. +8.8k lines (`query.rs` 3.9k, `server.rs` +3.0k, WIRE +549 D-W31..48, HOB-62). | **PARK, then PORT-AND-DROP.** Tag `archive/hostobs-p5b3-20261123`; the worktree may go now (T1). Delete the branch after P-17 (the tag stays). Not mergeable: it serves a contract no store supplies (F1) and carries the machinery D5 removes. |
| "P5b-4 planned by Codex" | none | Only `.controller-state/hostobs/prompts/p5b4-design-review-prompt.md` | **SUPERSEDED** by P-02/P-09. Keep it as input; its `SO_PEERPIDFD` optlen notes matter at M3/M5. |
| 21 merged `hostobs-20261118_*` worktrees | WORKTREES.md | Ancestors of origin/main, 0 dirty (re-verified) | **Remove** via T1 (exact names). |
| v1001 dev leftovers (`/home/runner/hostobs-dev/<id>`, volume `hostobs-dev-target-<id>`) | | | `tools/dev clean`, after their worktrees are gone. |

- **Survives** as input to P-15/17, to be ported, never blind-cherry-picked:
  - the `query.rs` planner and cursor tokens;
  - from `codes.rs`: `DataGap`, `Pool::{Cursors,Procs,Provenance,Block}` and `Detail::Feature`;
  - the 384-cell classify grid and `p5b3-series-plans.json`;
  - the WIRE §4.8-4.11 history text;
  - the Sol reviews v2-v9.
- **Dropped:**
  - retry/pending/uid rotation and D-W30/38/47;
  - the call-tuple `FixedBackend`;
  - the HOB-62 ceilings;
  - `Peer.cgroup_inc` and `Issuer`.

### 3.3 topos worktrees (they relate to hostobs, so T4 decides)
Plan v4 §G: the sampler was imported into `hostobs/` and never merges into `topos/`. The ratatui PoC becomes `bins/tui` if D-028 = ratatui, and D-028 is still "TO CONFIRM" (`docs/design/hostobs/DECISIONS-2026-11-07.md:38`). All three branches are local-only and clean.

| Branch | Head | Content | Disposition |
|---|---|---|---|
| `topos-sampler-poc-20261105` | `193bf601f` (+23) | Rust sampler, already ported to `crates/kernel` (cited at `README.md:73` and `kernel/src/lib.rs:7`). Its thread model (`Arc<Snapshot>` publish, stall watchdog, capped writer) is the reference for P-02/P-10. | **ARCHIVE.** Tag it; P-01 repoints the citations; then remove the worktree and branch (T1). |
| `topos-ratatui-poc-20261105` | `636dfb955` (+25) | ratatui screen on the sampler protocol; 0.84-1.69 ms/frame vs Textual 72-88 ms | **ARCHIVE.** Tag, remove. A future `bins/tui` ports from the tag once D-028 is confirmed (Q-T4-1). |
| `topos-singleview-20261105` | `ab5d5f491` (+32) | Python Textual single view (`topos/src/topos/ui/*`), a dead sampler-protocol client, and the sampler crate | **ARCHIVE, never merge** (it carries `topos/sampler`). Tag, remove. Salvage of the UI half is topos-owner work: **for T2**. |

FYI for T2: `origin/host-sockets-topos-20261105` exists but is not in WORKTREES.md.

### 3.4 Boundary products
- **cgprofile:** its backlog is nyxloom-format (`cgprofile/nyxloom-trove/backlog/CP-NN-*.md` plus a generated `INDEX.md`); the next free ID is CP-66.
- **iogovmon:** its backlog is `iogovmon/BACKLOG.md` (`## IGM-NN - title` / `**Status:** OPEN. Filed <date> from …`); the highest ID is IGM-18. Lanes: `r0-r1`, `gate`. Neither product mentions hostobs.
- **IGM-FILL** (root `plan.yaml`): the fill experiment on r1002.
  - Run: T0 2026-11-18T01:19Z; units `iog-a2-stage` and `iogov-a2-refprobe`; A0, then B1..B5; stage cleanup 2026-11-19T04:08Z ok=True.
  - Results (root-only): `/root/iogovmon-accept2/{stage-summary.txt,stage.log,snap/ (25),calib*.jsonl,refprobe/*.csv}`.
  - iogovmond timers still run recommend-only (`.cond-v2`).
  - Tooling: `~/vbpub-release-program-20261027/reports/iogov-accept2-files/` (`stage-v3.1.*`, `refprobe.py`, `synth_shift_check.py`, `test_stage.py`); runbook `…/reports/iogovmon-r1002-acceptance2-RUNBOOK.md`.
  - Known findings (`.controller-state/HANDOFF.md` #24): the recognizer keys on window medians only (tail-only ×8 and ×1.5 median changes go unseen); r_cold yields 5.2% non-zero blocks.

## 4. Packages

**Conventions:**
- **Routes.** I = volker max implementer (PRIME has the launch command; Sonnet subagent as fallback). D = Opus design note (the sub-controller or a fresh Opus subagent). Review = fresh Opus subagent, ≤2 rounds.
- **Gates.** "all4" = `hostobs:lint`, `hostobs:selftest`, `hostobs:assay-r1` and `hostobs:conformance` on the exact head, serially, via `scripts/controller/remote-gate.sh v1001 hostobs <lane> <sha>`. "docs" = lint + conformance. Also gate every other project dir a package touches.
- **assay.toml.** New `src` files must be added to `hostobs/assay.toml` `targets` (R26) until B569.
- **Sizes.** S < 300 changed lines, M < 900, L more.

### Wave 0 (now)

**P-hostobs-00: state, evidence, measurements.** S. The sub-controller does it itself; no repo commit.
1. Copy the P5b-3 review evidence (F14):
   - copy `/tmp/hostobs-p5b3-*.md`, `*.before-head`, `*.after-head` and `*.invocation.txt` to `.controller-state/hostobs/reviews/p5b3/`;
   - skip the large `.stderr`/`.stdout` files.
2. Archive and restart state:
   - move `HANDOFF.md` and `hostobs-plan.yaml` to `.controller-state/archive/hostobs-2026-11-23/`, plus a copy of `handovers/vbpub-03-successor.md`;
   - write `.controller-state/hostobs/STATE.md`.
3. Create the archive tags (local refs, existing `archive/*` convention) and tell the main controller:
   - `git tag archive/hostobs-p5b3-20261123 07e04988e`;
   - `archive/topos-sampler-poc-20261105` on `193bf601f`;
   - `archive/topos-ratatui-poc-20261105` on `636dfb955`;
   - `archive/topos-singleview-20261105` on `ab5d5f491`.
4. Take measurements M1-M6 (§6) and record them in STATE.md.
5. Send the main controller the worktree list for T1:
   - the 21 merged hostobs worktrees, the p5b34 worktree and the 3 topos worktrees;
   - topos branch deletion waits until P-01 is merged.

**P-hostobs-01: backlog filing and archive.** S. Route: I, or the sub-controller directly (docs only). Review: Opus, "docs-only". Gates: docs.

Acceptance:
- The backlog holds only OPEN items; every FIXED/CLOSED item is one line in `hostobs/archive/2026-Q4.md`.
- HOB-62..74 are filed exactly per §5.
- HOB-49 is fixed (`python/reference/hostobs_wire_ref.py` cites `docs/WIRE.md`).
- The sampler citations name `archive/topos-sampler-poc-20261105` (`193bf601f`).
- The README line "image does not exist yet" is corrected per M1.

Files: the backlog, `hostobs/archive/2026-Q4.md` (new), `hostobs_wire_ref.py`, `README.md`, `crates/kernel/src/lib.rs` (doc comment).

**P-hostobs-20: IGM-FILL write-up, IGM-19/20/21, timer decision.** M. Done by the sub-controller, with an implementer for the commit. Review: Opus ("docs/evidence"). Gates: `iogovmon:r0-r1`, `iogovmon:gate`. Needs an **r1002 lease from the main controller**; read-only access through `R1002_USER=root ~/vbpub-release-program-20261027/codex/r1002-ssh.sh '<cmd>'`. It has no dev-container dependency.

Acceptance:
1. **Copy the raw data.** Measure sizes first. The raw files (summary, log, snap, calib, refprobe CSVs, and the iogovmond journal export T0..now) go to the gitignored `~/vbpub-release-program-20261027/reports/iogovmon-accept2-stage/raw/` with sha256 sums. Only summaries and data under ~1 MiB are committed.
2. **Per-phase statistics.** Compute p50/p95/p99 per lane for A0, B1..B5 and the quiet windows, from the raw journal records and refprobe CSVs, plus the non-zero-block fraction.
3. **Report:** `iogovmon/docs/evidence/ACCEPT2-STAGE-2026-11-19.md`, covering:
   - latency vs fill;
   - the probe-population confound;
   - discard facts (/ ext4 has no discard; `/srv/cow` btrfs uses `discard=async`; a daily `fstrim -a` cron job);
   - the consequence for the debian-install-v2 discard default;
   - a verdict: usable, or discarded or trimmed with the reason;
   - re-run notes.
4. **Backlog entries** in `iogovmon/BACKLOG.md`:
   - **IGM-19:** r_cold yield on a thin disk. 5.2% non-zero blocks invalidates 1 h windows at the default `read_max_attempts`; `.cond-v2` uses 128; the population shifts with fill.
   - **IGM-20:** the recognizer is blind to tail-only and <2× median shifts. Decide: a tail statistic, or a documented limit.
   - **IGM-21:** the `HARD_MIN`/`HARD_MAX` clamps in `config.py` (tick ≥30 s, bench ≥1 h, read 256 MiB/d, write 2 GiB/d, pressure 5/25) are code constants. They become a documented limits profile with an explicit override.
5. **Cleanup on r1002**, verified read-only first, fixed only if it is not already clean:
   - refprobe files (~26 GiB) removed with `refprobe.py --cleanup`;
   - `fstrim.timer` and the cron line restored;
   - `/srv/cow` mount options restored;
   - `/root/iogovmon-accept2/synth` deleted.
6. **Timers.** Default decision:
   - keep the post-stage journal (11-19..now, more than 48 h of recommend-only ticks) as IGM-01 "48 h of ticks" evidence;
   - then stop and disable the iogovmond tick/bench timers, archiving the install and state, so r1002 serves leases (T6) without background IO;
   - record the decision in the report and in IGM-01.

   They keep running only if the main controller gives a reason.
7. **Release.** Tell the main controller where the data lives (it relays to vm-storage-path-conventions), then release the lease.

**P-hostobs-21: import the validation tooling into iogovmon.** S-M. Route I. Review: Opus. Gates: the iogovmon lanes. Needs P-20.

Acceptance:
- `stage` v3.1, `refprobe.py`, `synth_shift_check.py` and `test_stage.py` live in `iogovmon/tools/accept/`, stdlib only; tests that need no host run in the lane.
- A README with re-run notes: lease, units, STOP files, cleanup.
- Reviewer a945fc881's `stage.py` minors are fixed or filed: systemctl timeouts, the substring orphan match, the files allowlist.

### Wave 1: designs and single-source refactors

**P-hostobs-02: `hostobs/docs/PROBE-PROCESS.md` (HOB-66).** S. Route D. Review: Opus. Gates: docs. Needs P-00 (M2, M3, M6).

The note decides each point with its strongest alternative:
- **(a) Threads:** a sampler thread owns `kernel` and publishes an immutable `Arc<Tick>`; a store writer thread (placed now, unused by the slice); the server loop owns `Server`; cmdline reads never run on the server thread.
- **(b) Backend rule:** reads of published immutable state only; history from an in-RAM index or refused.
- **(c) Tick wakeup:** eventfd vs a `UnixStream::pair()` self-pipe.
- **(d) Syscall surface (R1):** std has no `poll`; `peer_cred` is unstable (M2); `LISTEN_FDS` adoption needs one `unsafe OwnedFd::from_raw_fd`. Default: `rustix` (safe poll/peercred/eventfd, MIT/Apache) plus one audited `unsafe` line in `kernel` (§A.3 allows it; a local `deny` there). Alternatives: libc plus an unsafe module; std thread-per-connection (insufficient, still needs credentials).
- **(e) Activation:** `LISTEN_FDS`/`LISTEN_PID`/`LISTEN_FDNAMES` map to levels; an unknown name is refused; the probe never binds; tests use a socketpair or an env harness.
- **(f) Shutdown:** for the slice, exiting so clients see EOF is acceptable.
- **(g) Config:** minimal TOML of required keys (levels, tick_ms, cgroup root, D8 limits).
- **(h) check-lints:** where tests may spawn the probe (`Command::new` is banned outside store/act).
- **(i)** Fix the stale "one SendHub in one mutex" text.

Acceptance: P-08/09/10 are left no open choice. Closes HOB-66.

**P-hostobs-03: WIRE edit for D5/D8/D9 (text of HOB-65/71/72).** S-M. Route D. Review: Opus. Gates: docs. Needs P-01; runs in parallel with P-02.

Acceptance:
- §2.3, §4, §5.1, §5.3, §5.4, §8, §11.4 and the decisions table are consistent.
- "Outstanding" counts live subscriptions only.
- D-W30 is retired; D-W18 is amended if the per-uid pools go.
- New decision rows: no pending; the refusal rules; the JSON level restriction (exact code and the point of refusal: hello or first request); probe-wide keys; defaults `max_rows` 1024 and history 2/8 (recorded now, applied when history is served).
- The §11.4 retry/pending cases are rewritten or removed.
- The per-uid pool decision is stated with its reason.

Files: `docs/WIRE.md`, plus the matching paragraphs of `P5B2-LIVE-STREAMS-DESIGN.md` and `P5B-SERVER-DESIGN.md`, marked historical where WIRE now rules.

**P-hostobs-04: workspace unification (HOB-64).** M. Route I. Review: Opus. Gates: all4. Needs P-00 (M1); runs in parallel with P-02/03. Collides with P-05 only at `bins/probe/Cargo.toml`; whichever merges later rebases.

Acceptance:
- `kernel` and `store` depend on `model`/`proto`.
- Deleted: `kernel/src/{value,quality}.rs`, `store/src/quality.rs` and store's own frame-header checks (it calls `proto` instead).
- One metric fact table: `proto::dict` facts derived from `model::metric`.
- The probe's unused deps are removed (P-09 may re-add `toml`).
- The `fixtures/wire/quality.json` assertions still pass in Rust and Python.
- `Cargo.lock` changes are workspace-member only (registry-set identity unchanged; `tools/dev check`).
- No behaviour change; the deleted copies' tests move to the surviving type.

Files: `crates/{kernel,store,model,proto}`, `bins/probe/Cargo.toml`, `Cargo.lock`, `assay.toml`, the README and DESIGN-GUIDE paragraphs on HOB-3/17/27.

Closes HOB-3/10/17/26/27/64.

**P-hostobs-05: HOB-65 implementation.** M (mostly deletion). Route I. Review: Opus. Gates: all4. Needs P-03 merged.

Acceptance:
- No request record survives its turn.
- Deleted: `retry_pass`, `retry_pending`/`has_pending`, re-resolution and the pending cleanup.
- `current` is refused with `too-many-requests` (own Query pool holds unread replies) or `budget {"pool":"query"}` (new `Pool::Query`); otherwise it is answered in the same turn.
- Every close path still zeroes every counter and pool.
- Tests assert client-visible frames and counters; tests that only pin the deleted machinery are deleted.
- The net line count of `bins/probe/src` drops.

Files: `bins/probe/src/{conn,server,codes,classify,limits}.rs`, `tests/serving_hostile.rs`, `proto/src/hub.rs` (only where code goes dead).

**P-hostobs-06: probe-wide limits, defaults, binary-only block levels (HOB-71/72).** S-M. Route I. Review: Opus. Gates: all4. Needs P-05.

Acceptance:
- The unified keys are probe-wide in `limits.rs`.
- D8 defaults, plus one test that derives the worst-case query RAM (single-digit MiB).
- Per-uid pools are removed if P-03 so decided.
- JSON mode at observe/operator is refused exactly as WIRE says, and the classify grid shrinks to match.
- The Python client and conformance agree.

### Wave 2: the live vertical slice (M2a live exit) and structure

**P-hostobs-07: bounded `IncarnationRegistry` (HOB-7).** S-M. Route I. Review: Opus. Gates: all4. Needs P-04.

Acceptance:
- Memory is bounded by `dict_active_max`.
- `end_round` is O(ids touched in the round).
- A fake-clock churn test (10 cgroups/s created and destroyed over 10^5 rounds) holds a constant bound.

File: `crates/model/src/identity.rs` (plus store dictionary callers if the API changes).

**P-hostobs-08: syscall crate into the lock and the image (cross-topic).** S. Route I for the lock edit; T2 and the main controller rebuild the image. Gates: lint and selftest on the new image tag. Needs the P-02 decision. Start it as soon as P-02 is approved: it has the longest lead time.

Acceptance:
- The chosen crate (default `rustix`, minimal features) is in `Cargo.lock`; `cargo deny` passes.
- The `tester-unified-rust` and `-dev` images carry it under a new registry-set identity.
- `run-gate.toml` and `tools/dev` point at the new tag.
- Lanes pass on main with only the dependency added.

T4 sends a one-paragraph request; the main controller routes it to T2.

**P-hostobs-09: minimal driver (P5b-4 shrunk).** M-L. Route I. Review: Opus, brief = activation mapping, loop bounds, close ownership, shutdown, evidence mapping. Gates: all4. Needs P-02, P-05, P-06, P-08; preferably P-12 first, so the driver imports `crates/serve` once.

Acceptance:
- `main` reads the config and adopts named `LISTEN_FDS` (observe/operator).
- `SO_PEERCRED` fills `Peer{uid,pid}`.
- One poll loop covers listeners, connections, tick wakeup and timers, with bounded reads and writes per turn.
- Shutdown follows P-02(f); the probe never binds.
- Rust socketpair/harness tests run in `tools/dev` (private PID namespace): hello, `current`, `subscribe` over a real socket on `FixedBackend`, slow client, EOF, unknown fd name refused.
- One `hostobs_client.conn` run over a real socket.
- No `SO_PEERPIDFD`.

Files: new `bins/probe/src/{driver,config}.rs` and `main.rs` (names per P-02), `bins/probe/Cargo.toml`, tests, `assay.toml`, the single allowlist line in `tools/check-lints.py` that P-02 decided.

**P-hostobs-10: sampler and production `Backend::current` (P5c-live).** M. Route I. Review: Opus. Gates: all4. Needs P-02, P-04, P-07. Can be built in parallel with P-09; it is library-only until P-09 wires it.

Acceptance:
- A sampler thread from the existing `kernel` readers (cgroup walk under the configured root, cpu/memory/io/pids/pressure, host metrics): `Reading` → `model::Sample` → `TickData` with per-value quality.
- Identity comes from `IncarnationRegistry`; absence is never zero.
- It publishes `Arc<Tick>` every `tick_ms`.
- `ProbeBackend::current` reads the latest tick without blocking and returns `TooManyRows` at `max_rows + 1`.
- Tests use the committed fixture trees and `ManualClock`, with hand-derived oracles.

Closes HOB-19. HOB-21: unknown device topology stays a quality state.

**P-hostobs-11: live demo, container first, then VM (closes HOB-54 and the live half of HOB-63).** S. The sub-controller runs it; an implementer writes `crates/client/examples/watch.rs` (connect, `current`, `subscribe` N ticks, print decoded rows; Opus review; all4). Needs P-09 and P-10 merged.

Acceptance:
- **(a) Container.** `tools/dev run` on v1001: the probe gets harness `LISTEN_FDS` and reads its own cgroupfs and `/proc`. Expect 10 live ticks with changing CPU counters and correct quality codes. Transcript: `.controller-state/hostobs/evidence/live-container-<date>.txt`.
- **(b) VM.**
  - Setup: a vm-lab Debian guest under a main-controller host lease (r1002 or v1001, never nano1), with systemd `.socket` units for observe/operator.
  - The probe runs as user `hostobs` with the applicable §A.1 hardening.
  - A `hostobs-observe` member runs `current` plus 60 s of `subscribe`.
  - The transcript and units go to `evidence/`.

Close HOB-54 only on (b). If (b) is blocked by R1/R2, record the named dependency and keep the live part of HOB-63 OPEN.

**Structure packages P-12/13/14/18/19.** Each is Route I (P-19 may be done by the sub-controller), has an Opus review, and gates all4 (P-19 gates docs only).

| Pkg | Size, needs | Goal and acceptance | Closes |
|---|---|---|---|
| P-12 | M (move-only), needs P-05/06 | Move to `crates/serve`: hub (out of `proto`), conn, server, classify, args, lines, codes, encode, limits, verbs, `Backend` traits. `proto` keeps the codec, envelope, `FrameReader` and `StreamDicts`. Same test count. | HOB-67 |
| P-13 | S-M, needs P-12 | `proto::envelope` gets `Obj::{string,uint,object,elements}` with `Surrogates::{Refuse,Replace}`. Delete the duplicates in probe `args.rs` and client `json.rs`. | HOB-68, HOB-61 |
| P-14 | M, needs P-12 | Inline `server.rs`/`conn.rs` tests move to `tests/` by concern. `FixedBackend` becomes a small model fake. No copied frame-size literals. Every deleted test is named, with its reason, in the commit message. | HOB-69 (main part) |
| P-18 | S-M, needs P-06 (fill-in) | WIRE = §1-§11 plus one decisions table; §12 moves to rustdoc/DESIGN-GUIDE; review logs move out; P5B/P5B2 docs headed "historical". Hub cases become Rust table tests; drop `make_hub_fixtures.py` and its byte check; the Python reference becomes the fixture encoder only. | HOB-70, HOB-73 |
| P-19 | S docs, needs P-03 | CONSUMERS.md "Boundaries" section: D14; span emission is one JSON line on the observer socket (shape fixed at M3), judges emit it themselves, and `hostobs_client`/`hostobs-mark` serve importers. File CP-66 (§5.2). | HOB-74 |

### Wave 3: history, producer-first (design in this programme, implementation as stretch)

**P-hostobs-15: store history read view.** M, Route D, Opus review, gates docs. Needs P-02 and P-04.

`hostobs/docs/HISTORY-READ-VIEW.md` fixes:
- the committed watermark;
- an immutable or versioned read index (HOB-28);
- decoded `model` values with quality (HOB-39);
- bucket assignment, coverage union, eviction generation and invalidation;
- bounded process-scan publication;
- the `QueryBackend` contract derived from all of the above;
- bounds derived from D8, replacing the HOB-62 ceilings;
- which P5b-3 rules survive (input: `reviews/p5b3/`).

**P-hostobs-16: read-view implementation.** M-L, Route I, Opus review, all4. Needs P-15. Stretch goal.

**P-hostobs-17: P5b-3 reconciled by port.** L, Route I, Opus review, all4. Needs P-15, P-16, P-05 and P-12. Stretch goal.
- Serve `snapshot_at`, `series_batch` and `procs` from P-16 with D5 applied.
- Port the planner from `archive/hostobs-p5b3-20261123`, with a `MemHistory` fake.
- Fold the surviving WIRE rules into WIRE.md.
- Then delete the branch; the tag remains.

Closes HOB-62 and the history half of HOB-63.

### Order and parallelism
```
W0: P-00 -> P-01 ; P-20 (r1002 lease) -> P-21
W1: P-02 || P-03 || P-04 ;  P-03 -> P-05 -> P-06
W2: P-02 -> P-08 (early, cross-topic) ; P-04 -> P-07 ; P-05,P-06 -> P-12 -> {P-13,P-14}
    P-02,P-05,P-06,P-08,(P-12) -> P-09 ; P-02,P-04,P-07 -> P-10 ; P-09,P-10 -> P-11 ; P-06 -> P-18 ; P-03 -> P-19
W3: P-02,P-04 -> P-15 -> P-16 -> P-17
```
- At most 2 implementers at once in this topic (devcontainer RAM; shared v1001 slots).
- Never run two packages on the same file at once. The colliding pairs: P-04 with P-05; P-12 with P-09/13/14.

## 5. Backlog work

### 5.1 `hostobs/KNOWN_ISSUES_TODO_BACKLOG.md`

**Format:**
- an index row `| HOB-NN | summary | Severity | Status |`;
- a body `## HOB-NN — title`, then `**Where:**`, the text and `**Exit criteria.**`;
- each body ends with `Source: .controller-state/design-review-2026-11-24/hostobs.md <finding>`, naming the finding in words as well.

The next free ID on main is HOB-62. The branch's HOB-62 is replaced by the short form below, and P-17 keeps main's text.

**New entries:** take HOB-63..HOB-73 verbatim from `../design-review-2026-11-24/SYNTHESIS.md` §5 (the "hostobs/KNOWN_ISSUES_TODO_BACKLOG.md" block). IDs were verified free on every local ref. Apply three deltas:

- **(a) HOB-62 (Major) on main, short form.** Title: "No production history, process or provenance source". Body: the store lacks a committed watermark, an immutable read index and decoded values; there are no published `/proc` scans. Numeric ceilings are re-derived in `docs/HISTORY-READ-VIEW.md` (P-15), and no M2 history claim is made until then. Exit: P-16/P-17. (F1)
- **(b) HOB-72** is unconditional: Q13 was answered yes.
- **(c) HOB-74 (Minor), new.** Title: "Consumer boundary contract unwritten". Body: CONSUMERS.md gets a "Boundaries" section covering four points:
  - cgprofile is frozen to fixes and the M4 `mark` forwarder;
  - span emission is one documented JSON line on the observer socket, with `hostobs_client`/`hostobs-mark` for importers;
  - act never writes `io.cost`/`io.weight`/sysctl;
  - iogovmon H2.

  Exit: P-19. (review §3 M5 row; synthesis §3.3)

Each entry's Exit criteria names its closing package: HOB-63 → P-11 (live part) and P-17 (history part); HOB-64 → P-04; HOB-65 → P-05; HOB-66 → P-02; HOB-67 → P-12; HOB-68 → P-13; HOB-69 → P-14 + P-17; HOB-70/73 → P-18; HOB-71/72 → P-06.

**Amendments (status cell only):**
- HOB-3, HOB-10, HOB-17, HOB-26, HOB-27: `OPEN (closed by HOB-64)`.
- HOB-7: `OPEN (before the live sampler; HOB-63)`.
- HOB-19: `OPEN (HOB-63 sampler package)`.
- HOB-28, HOB-39: `OPEN (folded into the HOB-62 history read-view design)`.
- HOB-54: replace the paragraph-long status with `OPEN (closes at the HOB-63 live slice)`.
- HOB-61: `OPEN (accepted; moot after HOB-68)`.
- HOB-45: unchanged.
- HOB-49: fixed in P-01, and the entry moves to the archive.

**Archive:** each FIXED/CLOSED entry becomes one line, `HOB-NN — title — closed by <package or commit>`, in `hostobs/archive/2026-Q4.md`. Its body leaves the backlog; git keeps the history.

### 5.2 `cgprofile/nyxloom-trove/backlog/CP-66-cgprofile-frozen-until-hostobs-1-0.md`

Front matter in the CP-65 shape:
- `id: CP-66`
- `title: "cgprofile is frozen to fixes and the M4 mark forwarder until hostobs 1.0 replaces its collector and observer verbs"`
- `status: open`, `type: "cleanup"`, `severity: "low"`, `component: "docs"`
- `provenance: "hostobs design review 2026-11-24 §3 (M5 row); plan v4 §G"`
- `spec_owner: "docs/design/hostobs/PLAN-v4-2026-11-08.md §G"`
- `priority: 3`, `filed_date: "2026-11-24"`

Body:
- new collector and observer features route to hostobs;
- at hostobs M4, `cgprofile mark` forwards marks as points/spans;
- after hostobs 1.0 runs on both hosts with one R2 campaign each, a final "retired" release.

Then run `nyxloom backlog index`.

### 5.3 Other topics (send, do not write)
- **T3:** B569 glob targets replaces the 56+ hand-listed hostobs `assay.toml` targets (F13).
- **T2:** the P-08 crate-cache request.
- **T1:** CTL-50 brief rules are already applied in this topic's prompts.

## 6. Risks, unknowns, first measurements

**Measurements (P-00; record in STATE.md):**
- **M1.** `hostobs/tools/dev status`, `--dry-run test -p hostobs-model`, then one real run with wall time. The README says the image does not exist yet; the vbpub-03 handover reports dev runs. On failure, use T1's container or capped one-off v1001 containers (PROGRAM §2.3), and tell the main controller.
- **M2.** `tools/dev run -- rustc --version`; is `UnixStream::peer_cred` stable (expected: no); is rustix in the cache (expected: no).
- **M3.** `tools/dev run -- sh -c 'cat /proc/self/cgroup; ls /sys/fs/cgroup; cat /sys/fs/cgroup/cpu.stat'` decides whether P-11(a) can read real data without privilege.
- **M4.** Grep-count `retry_pass|retry_pending|has_pending|outstanding` in `bins/probe` to size P-05.
- **M5.** Ask the main controller (and T6) when a vm-lab Debian/systemd guest can run on r1002/v1001 under a lease (TCG-only, slow boot).
- **M6.** Read `tools/check-lints.py` (Command::new, unsafe, writes) as input to P-02(h).

**Risks:**
- **R1.** The syscall crate needs an image rebuild (T2). Start P-08 right after P-02. If it slips, P-11(b) is blocked, which is not done.
- **R2.** The VM demo needs vm-lab guest tooling (T6). P-11(a) de-risks the code; (b) stays the exit.
- **R3.** Merge collisions in `bins/probe`: follow the §4 order, and merge origin/main into the branch before every hand-over.
- **R4.** Consumers wait until P-11 (`RUN_GATE_PROFILE=off`, agctl, thrashguard, topos); say so in every milestone report.
- **R5.** R26 hand-listed targets until B569: check every diff.
- **R6.** Branch drift: the reconcile is a port from the tag, never a rebase or merge.
- **R7.** Exit 75 (PSI or slots busy) or 76 (OOM) is inconclusive: retry, never FAIL. Never start two remote-gate chains in the same second.
- **R8.** Review inflation: hold reviews to the acceptance criteria and size.

**Operator questions (via the main controller; none blocks waves 0-2):**
- **Q-T4-1.** Confirm D-028: ratatui is the TUI target (`bins/tui` from `archive/topos-ratatui-poc-20261105`), and the Python topos stays as is until M3.
- **Q-T4-2.** Plan v4 §I Q2: should hostobs (observe-only) go on the controller host? Not needed before M3.

## 7. Done criteria (T4, this programme)

1. **Wave 0 is done:**
   - review evidence copied;
   - old HANDOFF and plan.yaml archived; STATE.md current;
   - the four archive tags exist;
   - the topos worktrees and branches and the 21 merged hostobs worktrees are removed via T1 (exact names);
   - backlog filed and archived per §5 (HOB-62..74, CP-66).
1b. **IGM-FILL is closed:**
   - report merged, IGM-19/20/21 filed, the tooling imported (P-21);
   - r1002 cleanup verified;
   - the timers stopped (or kept, with a reason);
   - the lease released;
   - root `plan.yaml` IGM-FILL set to done by the main controller.
2. **Merged to main, each with lanes PASS and an Opus verdict bound to its head:** P-02, P-03, P-04, P-05, P-06, P-07. HOB-3/7/10/17/26/27/49/64/65/66/71/72 are closed.
3. **Live slice merged** (P-09, P-10, the P-11 example) with evidence in `.controller-state/hostobs/evidence/`:
   - the container transcript is required;
   - the VM transcript is required to close HOB-54 and the live part of HOB-63;
   - if the VM is blocked by R1/R2, the dependency is named in STATE.md and reported.
4. **P-12 and P-13 merged.** Stretch: P-14, P-18, P-19.
5. **P-15 reviewed and merged.** P-16/P-17 briefs are written in `.controller-state/hostobs/prompts/` and are next in STATE.md.
6. **The parked branch** is unmerged and tagged; nothing from it reached main except through a package of this plan.
7. **STATE.md is current**, plus a successor handover if the session ends before item 5.

---

## `PLAN-platform.md`

<!-- verbatim, 34036 B, mtime preserved in the archived directory -->

# PLAN T1 "platform" (sub-controller `vbpub-platform`, Opus), 2026-11-24

This is the source of truth for T1. Read it after PROGRAM.md.

All facts were verified read-only at origin/main `313ae9dcb` (2026-11-24 ~06:00Z).

Finding IDs refer to the review files:
- H1-H7, M1-M6 and L1: `../design-review-2026-11-24/controller-tooling.md`
- fd-H1..H5, fd-M1..M5 and fd-L1/L2: `fleetd.md`
- F4: `hostobs.md`
- T3/T10/T11/T14 and Q1-Q17: `SYNTHESIS.md`

For the detail behind any finding, read the review file. This plan holds decisions, order and acceptance only.

## 1. Goal and scope

**Goal.** Give every agent an efficient, safe working environment. Give controllers one source of truth per fact. In priority order:
1. **Remote capped dev container.** Implementers compile and test in it before each commit. Operator: "we *need* efficient environments for agents to work". Every other topic waits on it.
2. **Brief house rules** (CTL-50).
3. **One fact, one owner:** routes.toml, a run registry, the `agctl` package.
4. **Handover cycle:** a single current HANDOFF, the reconciled ctx hook, READY plus a startup primer.
5. **fleetd and its host agent.** The agent becomes the shared remote runner (CTL-51). fleetd joined T1 on 2026-11-24 by controller decision.
6. **Hygiene:** worktrees, scratch remnants, backlog format plus generated views.

**In scope:**
- `scripts/controller/`: all tools, tests, docs, `hooks/ctx-hooks.py`, the backlog, `BRIEF-TEMPLATE.md`, `rules.md`.
- The live hook `.controller-state/hooks/ctx.py` and its wiring in `.claude/settings.local.json`.
- `.claude/skills/controller-handover/`.
- `docs/design/agctl/DESIGN.md` (rev 4) and a new `agctl/` project.
- `scripts/controller/remote-gate.sh` and `scripts/netcup/runner/{remote-gate.py,run-job,run-r2-campaign.sh}`, for the transport and admission side.
- The generic dev tool. `hostobs/tools/dev` becomes a shim; T4 acks it. Also `tester-unified-rust/docs/DEV.md` and `tests/test_dev_environment.py`.
- **`fleetd/`**: the whole product and `fleetd/KNOWN_ISSUES_TODO_BACKLOG.md`.
- mdt-cockpit: `.env.ai`/`shell-start.d` docs, `docs/AI-HARNESSES.md`, `templates/vscode/`, its backlog.
- Worktree hygiene, the one-off `.run-gate` cleanup, and `docs/BACKLOG-FORMAT.md` plus the generator.

**Out of scope:**
- run-gate code: T2 owns RG-294/295 and NC-52.
- cmru, cli-extended and the image builds: T2.
- The assay store format, B561/B565 and `assay-merge-manifest/1` ownership: T3. T1 carries the store and deletes fleetd's copies.
- hostobs code: T4.
- The dr runner's own code: T6 adopts the shared runner.
- Merges to main, host leases and releases: the main controller.

## 2. Binding decisions

The operator accepted all review recommendations and Q1-Q17 at their defaults (PROGRAM §1-2). fleetd joined T1 by controller addendum. Its fd-Q1 revises operator decision D7, so confirm it through the main controller before P-fd-06.

- **B1. Dev container** (Q1, F4)
  - Implementers compile and test before every commit. The container is remote, capped, has no network and a private PID namespace, and runs one call at a time per implementer.
  - It is never evidence: evidence comes only from registered lanes on the exact head.
  - Admission checks PSI and memory. When the host is busy the call waits, then exits 75.
  - The one-gate-container rule applies to lanes only.
- **B2. Dev v1 is built on the proven `tools/dev` mechanics, not on the fleet host agent.** The agent has never been released or reached a real host (fd-H1), and waiting for it would delay every topic.
  - v1 is ready for the agent: host-local weighted flock slots in one host lock dir, which is the contract `run-job`, remote-gate and `fleet host start` will adopt.
  - The dev tool moves onto the agent in P-fd-05, keeping its CLI.
- **B3. One admission mechanism, on the host** (fd-H3)
  - The budget comes from the host's `/etc`, which closes FD-003/004.
  - remote-gate's slots become a wait on "busy" (exit-75 parity).
- **B4. CTL-51 lives in fleetd** (fd-H4/Q2)
  - Host side: the installed `fleet host probe|start|stop|fetch|facts` agent speaking `fleet-host-agent/1`, which is also the forced-command entry (FD-009).
  - Controller side: a stdlib client, with one identity check per session.
  - Clients, in order: remote-gate.py, dev, fleetd, the dr runner.
- **B5. fleetd runs live before more hardening** (fd-Q4)
  - Release, then one two-host campaign.
  - PARK WP2c (folded into P-fd-01), WP4 and FD-005/006/011/037.
  - Next packages are chosen from the live run.
- **B6. R2 policy goes to its owners** (fd-H5/Q3/Q5; with T3)
  - Freeze rolling scope.
  - Delete `merge-check`, `fleet-shard-identity/1` and `guard validate`; assay owns `assay-merge-manifest/1`.
  - Rolling mode goes once B561 carry-forward exists.
  - FD-012 becomes thrashguard registration.
- **B7. Reviews.** At most 2 rounds against a contract and size, then one Opus decision.
- **B8. Dropped.** ctl-clean (H4, Q9) and `codex_limit_note` (H5).
- **B9. Language.**
  - No new bash beyond 50-line entry points; new logic goes in `agctl` (stdlib on cli-extended).
  - One exception: P-plat-02 may add about 250 bash lines; its Python port is in P-fd-05.
- **B10. agctl slice 1** = registry, handover cycle and hook.
  - Run ids are generated from a label, with a one-release shim. finalize/prime come second.
  - The controller never relies on auto-compaction: at the soft threshold it writes the handover and READY, then ends the turn (operator 2026-11-18 22:50Z).
- **B11. Routes.**
  - One `routes.toml` plus an overlay.
  - Usage information never blocks a launch.
  - OD "blocked" means ordering, never refusal.
  - The picker comes last.
- **B12. Keys.** Each route's `key_var` only; `~/.env.ai` stays out of `shell-start.d` on agent cockpits.
- **B13. Scratch.** RG-294 (T2) first, then a one-off cleanup after operator OK. No standing tool.
- **B14. HANDOFF.**
  - A single current file plus a `handoffs/` archive and a generated header.
  - `plan.yaml` has one `state` key, a schema check, and no PROGRESS entries.
- **B15. Backlogs.**
  - No database; a fixed entry shape; open items only.
  - Closed items move as one line to `archive/<YYYY-QN>.md`.
  - A generated `INDEX.md`.
- **B16. Process.**
  - Implementation: volker at MAX. Reviews: a fresh Opus session, never a fork.
  - Unique run names.
  - Resumed runs are verified from git until CTL-38.
  - Behaviour oracles, never call-shape oracles.

## 3. Current state (verified from git, 2026-11-24)

| Branch / worktree | Head | Merged | Ahead/behind | Dirty | Disposition |
|---|---|---|---|---|---|
| `ctl-clean-20261118` (`.worktrees/ctl-clean-20261118`) | 7c33df50c | no | 5/200 | 0 | **DROP** (see note 1) |
| `ctl-routes-limits-20261118` (`.worktrees/ctl-routes-limits`) | 75a4a8648 | no | 4/169 | 0 | **SALVAGE, then DROP** (see note 2) |
| `licence-audit-20261105` | 6e4957f0a | no | 1/3214 | 0 | **ARCHIVE** (see note 3) |
| `.worktrees/controller-tools` (DETACHED) | ef3ce10e6 | yes | n/a | 0 | **KEEP** (see note 4) |
| 41 merged `.worktrees/*` plus 2 DETACHED `~/controller/remote-gate-work/rgw-20261118T*` | various | yes | 0 | 0 | **REMOVE** (see note 5) |
| fleetd | `51da9596b` (last fleetd commit) | n/a | n/a | n/a | No branches, no `fleetd-v*` tag (see note 6) |

Disposition notes:
1. **ctl-clean.** Tag `archive/ctl-clean-20261118`, remove the worktree by exact path, then `branch -D`. Reason H4: it misses the bytes (`assay-p23-*`), and its r4 review was FIX-FIRST. Needs the main controller's ack.
2. **ctl-routes-limits.** P-plat-04 re-applies only the following on a branch from main:
   - the `sol)` route arm;
   - `CODEX_HOME_OVERRIDE`;
   - the luna home default `.codex2`;
   - `codex-review.sh` `export CODEX_ROUTE=sol`;
   - the `.example` `.codex2`;
   - the AGENTS.md wording that names only the wrapper.

   Not carried: `codex_limit_note` and the bash `ctl-limits.sh` (569 lines) with its test (666 lines); those are ported as `agctl limits`. Fix2 was never reviewed: do not review it. Then tag `archive/…`, remove the worktree, delete the branch.
3. **licence-audit.** Tag `archive/licence-audit-20261105`, then remove it. It is an MIT proposal across 36 files that waits on an operator licence decision (CP-51). Pass to the main controller: "MIT for first-party code? If yes, a fresh package re-applies it on main."
4. **controller-tools.** The live kit runs from here. `scripts/controller` and `scripts/netcup/runner` are unchanged on main since this head. After each T1 merge the main controller re-points it (`checkout --detach <main>`).
5. **Merged worktrees.** These are the 43 WORKTREES.md rows with merged=yes, minus main and controller-tools. The T6 poc worktree is removed only with T6's ack.
6. **fleetd.**
   - Never released and never contacted a real host.
   - Lanes are `r0-r1` and `campaign-contract`.
   - Backlog: FD-001..FD-038; next free ID is **FD-039**. Format: `## FD-NNN Title` plus Summary table rows `| FD-NNN | Item | Priority | State | Filed |`.

Live facts:

- **Dev tool today.**
  - `hostobs/tools/dev` was measured on v1001 on 2026-11-18. Image `tester-unified-rust-dev:local` is ef9b38ec. `test -p hostobs-proto` passed 175/175 in 37 s, and gdb works.
  - Its mechanics:
    - a thin bundle plus a patch plus an untracked-files tar (20 MiB cap);
    - hardened host git, with `.git` mounted read-only;
    - `--network none --cap-drop ALL --init`;
    - bounded caps;
    - `dev-gates.slice`;
    - PSI and slice-memory admission;
    - a per-worktree flock;
    - `%q` quoting;
    - `hx.sh`.
  - Its limits:
    - Rust only, on v1001 only;
    - only ONE container per host (`.all.lock`, exit 3);
    - its tests live in tester-unified-rust;
    - implementer prompts forbid using it (F4).
- **Python lanes** run in `tester-unified:local`, with `$TESTER_VENV`, 3 CPUs and their own setup. Example: `cmru` `survivor-regressions` uses `accepts_args`, `pip --editable ../assay` and `PYTHONPATH`.
- **Hosts.**
  - v1001 and r1002 have 4 vCPU each. v1001's `dev-gates.slice` has MemoryMax 6.5 GiB.
  - Use them only by lease. Never nano1.
- **Implementers** run `codex -s danger-full-access`, so ssh and `hx.sh` are within their reach.
- **Run dirs.** Codex runs go to `/home/vscode/vbpub-release-program-20261027/codex/runs`. There are also `~/controller/runs` and `~/c5-runs`.
- **Hook.**
  - `settings.local.json` wires the untracked `.controller-state/hooks/ctx.py` (206 lines; 500k; `CTX_CONTROLLER_SOFT` 650000) for PostToolUse, Stop, PreCompact and SessionStart[compact].
  - The tracked `ctx-hooks.py` (672 lines) is unwired.
- **Keys.** The M3 hazard is LIVE: `~/.config/mdt-cockpit/shell-start.d/.env.ai -> ~/.env.ai`, plus a legacy `ai.env` symlink. This is operator config: ask first.
- **Scratch.** `.run-gate/` holds 85,513 entries:
  - 79,301 `run-gate-gitcfg-*`;
  - 5,789 `run-gate-test-bin-*`;
  - 315 `run-gate-test-invoke-*`;
  - 39 `assay-p23-*` (~7.6 GB);
  - 39 `assay-liveness-*`;
  - 12 witness dirs.
- **Next free IDs.**
  - CTL-37: the file goes to CTL-33, and CTL-34..36 are used informally.
  - MDT-106.
  - FD-039.

## 4. Packages

**Key.** volker = `codex-impl.sh` with `CODEX_ROUTE=deepseek-volker CODEX_EFFORT=max` (Sonnet as fallback). Opus-R = a fresh Opus reviewer, at most 2 rounds. D = an Opus decision note first.

**Gates.** Gate every project directory the diff touches. Evidence is bound to the head.

| Gate | What it runs |
|---|---|
| ctl-suite | `scripts/controller` lane `suite`, 30 min |
| netcup-suite | `scripts/netcup` lane `suite` |
| tur-selftest | `tester-unified-rust` lane `selftest` |
| hostobs-lint | `hostobs` lane `lint` |
| fleetd-gate | `fleetd` lanes `r0-r1` and `campaign-contract` |
| agctl-tests | new |
| mdt-smoke | `mdt-cockpit` lane `smoke` |

### Wave 0 (now, in this order; P-plat-01..03 unblock every topic)

**P-plat-00 Backlog filing** (direct, S)
- File the §5 entries first.
- Review: one independent read.

**P-plat-01 Dev container decision note** (D, S, Opus author + Opus-R)
- File: `docs/design/agent-dev/DESIGN.md`, at most 8k characters. It decides:
  - (a) **Home.** The tool lives at `scripts/controller/dev`. `hostobs/tools/dev` becomes an exec shim of at most 20 lines.
  - (b) **Profiles.** `scripts/controller/dev-profiles.toml`, keyed by project directory.
    - Each profile names an `environment` from `run-gate.root.toml`, which owns the image. Rust profiles add `dev_image`.
    - Other fields: workdir, setup argv, env, cache volumes, verbs.
    - Rust verbs: build, check, clippy, fmt, test (nextest), example, gdb, strace.
    - Python verbs: `test -- <pytest args>`, lint, run, shell.
    - Projects: hostobs, cmru, cli-extended, run-gate-project, assay, tls-edge, ciu, scripts/controller, scripts/netcup, fleetd, agctl.
    - An agreement test checks each profile against its project's main lane.
  - (c) **Exact names.** Container `agent-dev-<proj>-<12hex>`, volume `agent-dev-cache-<proj>-<12hex>`, host directory `~/agent-dev/<12hex>`.
  - (d) **Hosts.** v1001 by default; r1002 only under lease. `--local` is refused unless `AGENT_DEV_ALLOW_LOCAL=1`; M1 decides whether to allow it at all.
  - (e) **Admission (B2/B3).**
    - Host-local weighted flock slots in `~/host-slots/`, with the budget taken from the slice ceiling.
    - A MemAvailable ticket plus PSI.
    - A bounded wait (`AGENT_DEV_WAIT_S` = 900, progress every 60 s), then exit 75.
    - The contract is written once, in `scripts/netcup/runner/README.md`.
  - (f) **Caps.** 2 CPU and 3g by default.
  - (g) **Banner.** `AGENT-DEV <proj> <host> <sha12>[+dirty]: NOT GATE EVIDENCE`. The exit code propagates.
  - (h) **`dev gc`.** Removes only its own stale checkouts and volumes.
  - (i) **Private PID namespace.** This makes the dev container the place for pid-signalling tests and hand mutants.
  - (j) **CTL-50 text.**
- Defaults may say "from M1".

**P-plat-02 Generic dev tool** (volker, M, after P-plat-01)
- Deliverables:
  - the tool plus its profiles;
  - the hostobs shim;
  - `scripts/controller/docs/DEV.md` (`tester-unified-rust/docs/DEV.md` keeps the image build plus a pointer);
  - `tests/test_dev.py`, run from `run-suite.sh` via `$TESTER_VENV`.
- Acceptance (fake hx):
  - correct dry-run argv for a Python and a Rust profile;
  - a hostile word stays one argument;
  - limits are bounded;
  - an unknown project exits 2;
  - a host outside v1001/r1002 is refused;
  - with all slots taken, the call waits and then exits 75 (fake clock);
  - unreadable PSI or memory means refusal;
  - the shim produces the same argv as `dev -p hostobs`.
- Live smoke, run by the sub-controller under lease:
  - `dev -p cmru test -- -q tests/test_dependency_levels_pyproject.py`;
  - `dev -p hostobs test -p hostobs-proto`;
  - two worktrees admitted concurrently;
  - `dev gc --dry-run`.
- Gates: ctl-suite, tur-selftest, hostobs-lint.
- Closes CTL-52, and with P-plat-03 also F4.
- Until it merges: `hostobs/tools/dev` for Rust, and capped one-off containers on v1001 (PROGRAM §2.3).

**P-plat-03 Brief house rules** (S, docs, now)
- Files: BRIEF-TEMPLATE, rules.md, finisher-generic, README (bash freeze).
- Rules:
  - (1) Run `scripts/controller/dev -p <proj> …` before every commit, serially. On exit 75, retry once, then report. A dev run is not evidence. Interim: `hostobs/tools/dev` for Rust.
  - (2) Never use hx.sh, ssh or docker directly. No pytest or cargo in the devcontainer. pid-signalling code only in the dev container.
  - (3) Each brief states a contract and a target size. At most 2 review rounds; findings outside the contract are closed by design.
  - (4) Always pass explicit `CODEX_EFFORT=max` (until CTL-39).
  - (5) Unique run names. Verify resumed runs from git (until CTL-38).
  - (6) Return DONE / PARTIAL / BLOCKED plus a finalization (the AG-1 docs). A budget stop is never BLOCKED.
- Tell all topics through the main controller.
- Gate: ctl-suite plus a read.
- Closes CTL-50.

**P-plat-04 Launcher must-fixes and salvage** (volker, S-M)
- Changes:
  - (a) CTL-38: on every codex exec path, `last.txt` is derived from the stream.
  - (b) No forced `high`; the catalog default (max) applies; `.done` gets `EFFORT=`.
  - (c) The salvage from §3, note 2.
  - (d) Locale digits in gate-run.sh.
- Acceptance:
  - a fake codex sends a reasoning-only turn, then text; `last.txt` holds the final text;
  - deepseek-volker without `CODEX_EFFORT` passes max at the fake boundary;
  - sol uses `.codex` and luna uses `.codex2`;
  - no `codex_limit_note`.
- Gate: ctl-suite.
- Closes CTL-38 and CTL-42 part 1. Then drop the routes branch.

**P-plat-05 Hook reconciliation** (volker, S)
- Changes to `ctx-hooks.py`:
  - the ceiling comes from `~/.claude/settings.json` `modelSettings.<model>.autoCompactWindow`, else the top-level value;
  - one soft threshold per kind (`CTX_SOFT` / `agctl.toml`);
  - controller note: "handover, plan sync, READY, end turn";
  - spawned note: "semantic boundary, PARTIAL";
  - read order from the handover;
  - port ctx.py's stale-HANDOFF warning and growth line.
- The operator re-wires `settings.local.json` (ask first). Delete ctx.py after one clean day.
- Tests: fake transcript and settings; a missing file falls back to defaults.
- Gate: ctl-suite.
- Closes CTL-43.

**P-plat-06 Worktree hygiene** (direct, S)
- For each worktree, in order:
  - require an empty `status --porcelain`;
  - archive ignored evidence to `.controller-state/archive/worktrees-2026-11-24/<name>/`;
  - `git worktree remove <exact path>`;
  - `branch -d`;
  - `worktree prune`.
- Apply the §3 tags.
- Owners ack through the main controller.
- Never use `--force` on a dirty tree.
- Closes CTL-53 part 1.

**P-fd-01 fleetd hostside module** (volker, S, fd-H1)
- Changes:
  - move the probe/start strings into `fleetd/hostside.py` (stdlib, still shipped as source);
  - `FakeTransport` calls the same functions on a tmp HOME, which deletes its copy and the third verdict parser;
  - fix the `memory_peak_bytes` loss in collect (dedup drops the records that carry the peak);
  - fold in WP2c (fd-L2).
- Acceptance:
  - real-format progress files collect a non-null peak;
  - one test imports both sides.
- Gate: fleetd-gate.
- Closes FD-039 and FD-040.

**P-fd-02 fleetd freeze and deletions** (volker, S, T3 ack)
- Freeze rolling scope.
- Delete `merge-check`, `fleet-shard-identity/1`, `guard validate` and the guard schema.
- Hand manifest validation to T3 (B565).
- Mark parked items.
- Gate: fleetd-gate.
- Closes FD-041 and FD-008.

### Wave 1

**P-fd-03 First fleetd release**
- T1 prepares and verifies the cmru bootstrap. The main controller releases.
- Then run `install-fleetd.sh`, hash-verified, on v1001 and r1002.

**P-fd-04 One live two-host campaign** (host time, leases)
- One small lane through `fleet run/tick/collect` with real hx.
- File what breaks; that decides every later fleetd package.
- Done when it collects on two hosts, or when its blockers are filed.

**P-plat-07 agctl DESIGN rev 4** (D, S)
- Section changes:
  - §2: the package exists now;
  - §6/§9: per the 2026-11-18 22:50Z decision;
  - §8: slice = registry → handover → hook;
  - §8a: one threshold.
- routes.toml schema:
  - fields: harness, account, home/provider, model, default effort, `key_var`, catalog, family, trailer, window kind, on-limit;
  - overlay: `~/controller/routes.local.toml`.
- Run record `runs/<id>/`:
  - id `<label>-<utcYmdTHMS>-<rand4>`;
  - `run.json` (route, model, effort, worktree, base and head at start, prompt sha256, owner, state, outcome), written by atomic rename;
  - next to it: `stream.jsonl`, `stderr`, `last.txt`, `lock`.
- Runs dir: one, `$CONTROLLER_HOME/runs`. Readers handle both layouts for one release.
- Synchronous `RUN <id>` before `--detach`.
- `CONTROLLER_NAME` plus `~/controller-state/<name>/`.
- No `.env.<name>` renames.
- Transport: the fleetd client.
- Location: `agctl/` at the root, with cli-extended via PYTHONPATH until T2 P7.0b.
- Closes CTL-49.

**P-plat-08 BACKLOG-FORMAT.md** (D, S)
- Entry header: `## <ID> — <title>`.
- Metadata line: `**State:** open|blocked|in-progress|parked · **Severity:** · **Owner:** · **Links:**`.
- Open items only.
- Archive line: `ID | title | closing commit | date`.
- SPEC holds current behaviour only.
- Send to T2.
- Closes CTL-54 part 1.

**P-plat-09 agctl skeleton** (volker, M)
- Modules: config, routes, runs, streams.
- CLI on cli-extended.
- Lane `tests`, README, CHANGES, backlog `AGC-NN`.
- Skills via `register_skills_verbs`, including controller-handover.
- `streams` ports the parsers once, from `lib.sh:228-344`, `opendesign-accounts.py:202-283,317`, `codex-impl.sh:268`, `pi-impl.sh:371` and `job-check.sh:37`. Tests use recorded streams.
- Gate: agctl-tests.
- Closes CTL-40.

**P-plat-10 routes.toml** (volker, M)
- `agctl route show <r> --format nul|json`.
- Read by the launchers, codex-review, job-check (trailers) and opendesign-accounts. The docs link to it.
- Acceptance:
  - a fake route is one table plus one overlay line, and launches dry-run in both wrappers;
  - the pi trailer is correct;
  - no effort override.
- Gates: ctl-suite, agctl-tests, mdt-smoke.
- Closes CTL-39 and ROUTE-REGISTRY stage 1.

**P-plat-11 Per-route keys** (volker, S)
- The launcher loads only `key_var` from `~/.env.ai`. Never print it; check its length only.
- mdt docs: do not register `.env.ai` on agent cockpits.
- Ask the operator to remove the two symlinks.
- Acceptance: a fake child sees only its own key.
- Gates: ctl-suite, mdt-smoke.
- Closes CTL-47 and MDT-106.

**P-plat-12 Run registry + `agctl run`** (volker, 2 M slices)
- Slice (a): `agctl run --route R --label L [--detach]`.
  - Synchronous `RUN <id>`; refusals happen before the detach.
  - codex and pi adapters with pi's classifier and `.live` everywhere.
  - The old launchers become shims.
- Slice (b): `agctl status|check|limits` replaces the run sections of job-status and ctl-status, job-check's liveness half and the bash limits reader.
  - Covers pi.
  - `pick_available` never exits 3.
  - `check` flags direct hx.sh, docker or pytest use in implementer streams.
- Acceptance:
  - a reused label gets a new id;
  - a refusal is visible before the detach;
  - base and head are recorded;
  - the head check becomes a field compare.
- Gates: ctl-suite, agctl-tests.
- Closes CTL-37, CTL-45, CTL-46, CTL-42, CTL-01 and CTL-35.

**P-plat-13 Single HANDOFF + plan.yaml schema** (volker, S)
- Skill text plus `agctl handover archive`.
- `state` schema check.
- PROGRESS-* moves to `.controller-state/archive/plan-progress-2026-11.yaml`.
- The main controller migrates its own files; sub-controller STATE.md files use the same shape.

### Wave 2

**P-fd-05 Shared host runner = CTL-51**: MOVED TO CORE (main 2026-11-26 09:2xZ). The design is merged as q319 d85cc6355 (`docs/design/fleetd-runner/DESIGN.md`), and the implementation carve is in PLAN-core.md "P-fd-05 implementation carve". Platform owns only B2 (persistent cockpit MemoryLow in mdt-cockpit/host-setup). D/E (scripts/controller, scripts/netcup) are ordered with core before dispatch. The text below is the superseded pre-design sketch.
- The installed `fleet host probe|start|stop|fetch|facts` (`fleet-host-agent/1` + `agent_version`; a major mismatch is refused). Host admission follows B3.
- A stdlib fleetd client: bundle with a have-list, byte-range fetch, one identity check per session.
- Clients, in order:
  1. remote-gate.py, with exit-75 parity. Then remote-gate.sh drops its local worktree and `CONTROLLER_REMOTE_GATE_WORKROOT` (CTL-48).
  2. dev, as a Python port with the same CLI.
  3. fleetd campaigns: no pre-synced checkout, facts from the probe.
  4. The T6 dr runner.
- Also:
  - carries `.assay/r2-store/<lane>/` (RG-298; format from T3 B562);
  - the FD-009 forced command.
- If remote-gate must change earlier, do P-plat-14 first: S, `remote-gate.py run --commit <sha>`.
- Closes CTL-51, CTL-48, FD-042, FD-003 and FD-004.

**P-fd-06 Shard ranges per host** (volker, M, after P-fd-04 and fd-Q1)
- Sizing sets `--shard-offset` and `--shard-total`.
- A lost host's shard indices re-run elsewhere.
- Collect = store copy plus `--merge-shards`.
- Delete the candidate lists, except the memory-crash retry.
- Closes FD-043.

**P-fd-07 fleetd docs and facts** (S-M)
- The design moves to `fleetd/docs/DESIGN.md`; rules are stated once, in SPEC.
- Drop phrase-pinning tests.
- Floors come from `/etc/fleetd/facts.toml`; speed resolution follows cgprofile `machine/1`.
- The status contract comes after NC-52 (T2).
- One lane-cost store.
- Closes FD-045 and FD-046.

**P-plat-15 Handover cycle** (volker, M, after P-plat-12/13)
- `agctl handover header`: branches, heads, runs, worktrees, monitors, leases.
- `agctl handover check`: exits non-zero on drift.
- `agctl handover ready`: the marker names the path and head.
- A controller-only SessionStart[startup] primer.
- `~/controller-state/<name>/`; the main controller migrates last.
- Closes CTL-44, AG-HANDOVER-PRIORITY 1-3 and CTL-36.

**P-plat-16 Backlog generator** (volker, S)
- `agctl backlog index|check` produces `INDEX.md` with views by state, by owner, and blocked.
- Pilots: scripts/controller (FIXED entries move to `archive/2026-Q4.md`) and mdt-cockpit.
- ctl-suite checks freshness for now; later T2's RG-296 lint lane does.
- Closes CTL-54.

**P-plat-18 `.run-gate` one-off** (direct)
- Preconditions: T2's RG-294 has merged, the operator has given OK, and the host is quiet.
- Measure counts and `du` first.
- Then: `find /workspaces/vbpub/.run-gate -maxdepth 1 -name 'run-gate-gitcfg-*' -mmin +2880 -exec rm -rf --one-file-system {} +`, and the same for `run-gate-test-bin-*` and `run-gate-test-invoke-*`.
- `assay-*` only with T3's OK.
- Report before and after.
- Closes CTL-41.

**P-plat-19 mdt-cockpit** (volker, S)
- MDT-107: the PID-1 loop must survive a killed sleep.
- The vscode template says watcher exclusions are advisory (M5).
- The main controller releases.
- Gate: mdt-smoke.

### Wave 3

- **P-plat-20 AG-2 E6.** `claude --bg` + attach plus the collision test, on the cheapest model.
- **P-plat-21** `agctl finalize --from-log` and `prime`.
- **P-plat-22** `agctl route pick`: advisory; review on another model family; spend the soonest-reset allowance first.
- **P-plat-23 Retire scheduling glue.** chain-run, start-after, resume-usage-limited and skills-sync are replaced by `agctl run --after` and `agctl skills`. Adds `agctl worktrees prune --merged --dry-run` (closes CTL-53).
- **fleetd follow-ups, chosen from P-fd-04.** FD-012 thrashguard registration, FD-009 enrollment, and deleting rolling scope after B561.

## 5. Backlog entries (exact)

Each body ends `Source: .controller-state/design-review-2026-11-24/<file> <finding>`.

**`scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md`**

Format:
- a Status table row `| CTL-NN | title | severity | OPEN 2026-11-24 (Opus design review) |`;
- the body `## CTL-NN — title`, then `**Status:** OPEN (filed 2026-11-24).`

Entries and status changes:
- **CTL-37..CTL-51:** use the text of SYNTHESIS.md §5 ("scripts/controller" block) verbatim, with three deltas:
  - CTL-46 adds "flag direct hx.sh/docker/pytest use in implementer streams";
  - CTL-50 adds "unique run names; resumed runs verified from git until CTL-38";
  - CTL-51 reads "one shared host runner, home fleetd (`fleet host …` agent + client) for remote-gate, the dev tool, fleetd and the dr runner; carries `.assay/r2-store/<lane>/` (fleetd.md H4)".
- **New entries:**
  - **CTL-52 — dev container is hostobs-only and admits one job host-wide** (Must-fix).
    - Generic `scripts/controller/dev` with Python and Rust profiles.
    - Host-local weighted admission with a bounded wait.
    - `gc`, a NOT-EVIDENCE banner, and the hostobs shim.
    - Source: hostobs.md F4; operator 2026-11-24.
  - **CTL-53 — worktree sprawl** (Should-fix).
    - 43 merged worktrees plus 2 rgw worktrees.
    - One-off removal by exact path after dirty and ignored checks; later `agctl worktrees prune`.
    - Source: PROGRAM §5.
  - **CTL-54 — backlogs and SPECs are append-only** (Should-fix).
    - `docs/BACKLOG-FORMAT.md` plus `agctl backlog index|check`.
    - Pilot on scripts/controller and mdt-cockpit.
    - Source: PROGRAM §6.
- **Status change:** CTL-01 → `SUPERSEDED by CTL-37 (2026-11-24)`.

Severities: Must-fix 37/38/43/52; Nice-to-have 46/48/51; Should-fix the rest.

**`mdt-cockpit/KNOWN_ISSUES_TODO_BACKLOG.md`**

Format: `## MDT-NNN - title (2026-11-24)` + `**Status:** OPEN; severity: X.`
- **MDT-106:** the SYNTHESIS §5 text (medium).
- **MDT-107 - the devcontainer stops when its PID-1 `sleep` child is killed** (high).
  - The overrideCommand loop `while sleep 1 & wait $!; do :; done` ends on a killed sleep. Measured twice on 2026-11-18 (exit 0, not OOM).
  - The loop must survive.
  - Source: memory `devcontainer-pid1-dies-when-sleep-child-killed`.

**`fleetd/KNOWN_ISSUES_TODO_BACKLOG.md`**

Format: a Summary row `| FD-NNN | Item | Priority | OPEN | 2026-11-24 |` + `## FD-NNN Title`. Bodies: the review's "Backlog" line for the finding.

New entries:
- **FD-039** (P1): host probe/start are string programs re-implemented by FakeTransport → `hostside.py`, then installed `fleet host` verbs (fd-H1).
- **FD-040** (P1): `memory_peak_bytes` is always null on real hosts (collect dedup) (fd-H1).
- **FD-041** (P1): delete `fleet merge-check`, `fleet-shard-identity/1` and `fleet guard validate`; assay owns `assay-merge-manifest/1` (fd-H5, fd-M1).
- **FD-042** (P1): two schedulers book v1001 → host-local weighted admission in the shared runner (fd-H3).
- **FD-043** (P2): campaign unit = assay shard range per host (fd-H2; needs fd-Q1).
- **FD-044** (P2): rolling scope frozen; delete it after B561 carry-forward (fd-H5).
- **FD-045** (P2): docs (fd-M5).
- **FD-046** (P2): facts tables and one lane-cost store (fd-M3/M4).

Status amendments:
- FD-005/006/011/037 → `PARKED 2026-11-24 (until the live campaign)`.
- FD-008 → `MOVED to assay B565 strict merge`.
- FD-012 → `CHANGED: thrashguard registration`.
- FD-003/004 → `solved at host admission (FD-042)`.

**plan.yaml** (the main controller applies these)
- ROUTE-REGISTRY → P-plat-10 / 12b / 22; no `ctl-route.sh`.
- AG-HANDOVER-PRIORITY → P-plat-05 / 13 / 15.
- AG-1: docs → P-plat-03; finalize/prime → P-plat-21; one threshold.
- AG-2 → P-plat-20.
- CTL-NEXT:
  - NAME → P-plat-15;
  - CTL-35 → P-plat-12;
  - locale → P-plat-04;
  - the `.env.<name>` renames are DROPPED.
- FLEETD-WP1 → P-fd-01..07.

## 6. Measurements first, risks, unknowns

**Measure first.** Read-only, via `hx.sh v1001 '<cmd>'`, under lease, before P-plat-02 is final.

- **M1 dev sizing.**
  - Phase times for one `hostobs/tools/dev test -p hostobs-proto`: admission, preflight, upload, sync, start, test.
  - A Python equivalent as a capped one-off: `docker run --rm --init --network none --cpus 2 --memory 3g --cgroup-parent dev-gates.slice --name agent-dev-m1-<ts> tester-unified:local …`, running a focused cmru pytest.
  - Peak memory, plus the slice's `memory.max` and `memory.current`, with and without a lane running.
  - These set the slots and caps.
- **M2 image ids** on both hosts: `tester-unified:local`, `tester-unified-rust-dev:local`, `tester-unified-rust:rs-20261118`.
- **M3** counts of `*.jsonl` in the run dirs.
- **M4** which ctx hook fires for subagents.
- **M5** the installed fleetd version and `fleet facts collect` on both hosts, before P-fd-04.

**Risks.**

- **v1001 contention.** T3 lanes, T6 guests (at cpu-shares 64 they starve) and dev calls share v1001. Mitigation: host admission plus PSI, r1002 by lease, and guests scheduled alone.
- **Implementers bypassing the tool.** Mitigation: rule 2 plus the CTL-46 stream flags.
- **Per-call ssh overhead.** Each call makes 3-4 ssh round trips, each with an identity check. M1 measures it; B4 caches the check.
- **First sync without a seed.** Keep a fresh main seed in `~/checkouts`.
- **First live fleetd run.** It will find surprises. Expected.
- **P-fd-05 touches remote-gate,** which is in daily use. Use parity tests.
- **fd-Q1 revises D7.** It needs explicit operator confirmation.
- **Operator config.** `settings.local.json` and `shell-start.d` are operator-owned. `HANDOFF.md`, `plan.yaml` and controller-tools belong to the main controller.
- **The cli-extended wheel is not in the image** (T2). Use PYTHONPATH.
- **The bash exception** grows by at most ~250 lines.

**Unknowns.**

- Whether `PI_THINKING=max` is accepted.
- Whether the lock survives an ssh drop.
- Whether E6 `--bg` works.

## 7. Done criteria (this programme)

1. **Dev container in use.** `scripts/controller/dev` is merged and used. Every topic's briefs carry CTL-50. At least one package per topic was built with dev runs, and its gate rounds were counted (target: ≤2 lane rounds per package).
2. **Branches and scratch cleaned up.** ctl-clean and the routes branch are dropped, with the salvage merged. licence-audit is archived and its question passed on. The 43 merged worktrees are removed. The `.run-gate` remnants are gone after RG-294.
3. **fleetd live.**
   - P-fd-01/02 merged.
   - fleetd released.
   - One live two-host campaign run and its findings filed.
   - The shared host runner designed, with remote-gate as its first client merged or scheduled with parity tests.
4. **agctl in use.**
   - `agctl` exists with routes.toml, the run registry, `agctl run` (the old launchers are shims), and status/check/limits.
   - There is one runs dir, and no runs named by the caller.
5. **Hook and handover cycle.**
   - The tracked ctx hook is wired and the copy is deleted.
   - These are used by the main controller and the sub-controllers:
     - the single-HANDOFF format;
     - READY plus the primer;
     - `CONTROLLER_NAME`.
6. **Backlog format.** BACKLOG-FORMAT plus the generator are merged and piloted. T2 has the spec.
7. **Backlog filed.** CTL-37..54, MDT-106/107 and FD-039..046 are filed, and each is closed or scheduled.

---

## `PLAN-rollback.md`

<!-- verbatim, 32419 B, mtime preserved in the archived directory -->

# PLAN-rollback (T6 debian-rollback), programme 2026-11-24

Owner: sub-controller `vbpub-rollback` (Opus). Main controller: `vbpub-main-controller` (merges, host leases, cross-topic order). Written 2026-11-24 ~05:15Z from PROGRAM.md, the review `design-review-2026-11-24/debian-rollback.md` (finding IDs H1-H6, M1-M11, L1-L6, Q1-Q6), SYNTHESIS.md (Q6, Q17), CODEX-SUMMARIES, WORKTREES.md, the old controller files and git. This plan replaces the old controller state (3.4).

## 1. Goal and scope

Goal: turn the proven btrfs PoC into a clean, filesystem-independent core before any more ZFS work, so ZFS becomes one storage backend plus one boot backend instead of a second tool. Order: keep the Codex work (done, 3.1); fix status docs; decide the language; extract the core in stdlib Python with storage and boot interfaces, deleting the unreachable legacy layer; stop menu publication from blocking apt; give the loader contract a real oracle below the full guest; move guest tooling into vm-lab; then rebuild ZFS on the core with snapshot checkpoints.

In scope: `scripts/debian-rollback/` (`poc/dr-state` 1,900-line bash, `poc/install-btrfs.sh` with heredoc APT/kernel hooks, `poc/dr-serial.py` + `test-dr-serial.py`, `poc/dr-qemu.sh`, `poc/build-seed.sh`, `iso/*`, `run-gate.toml`, `tester/` (branch), `docs/` incl. `ZFS-POC-PLAN.md`, `TODO.md`, `README.md`); `vm-lab/` and `libraries/vmscreen/` (guest tooling target, VML-BL-07..09, the branch's inspector change); off-repo runner scripts/evidence on v1001 (`/home/runner/jobs/dr-poc`) and r1002 (`/root/jobs/debrollback-zbm-20261123`); the three rollback branches/worktrees (3.1).

Out of scope (parked): E2 real-host filesystem comparison; phase 2 automatic fallback (only the M8 naming rule now); Secure Boot work; D25 low-memory experiment (1-2 GiB, no swap/ZRAM/Zswap); prebuilt restore-image ISO + payload licence audit; ZFS with restricted GRUB (D23); `debian-install-v2` `vmctl`; reinstalling r1002/v1001.

## 2. Binding decisions

Operator 2026-11-24 accepted every review recommendation (SYNTHESIS Q6, Q17; review Q1-Q6):

- B1 (F11, Q1, M2) stdlib-only Python 3, no third-party imports, no estate wheel (F11 exception). One CLI `dr-state`. The runtime lives OUTSIDE the OS states (`/usr/local`, the `@usr-local` subvolume): documented rule; no `.deb` into `/usr`. Global formats get a version (`/.top/.dr-state/format`, ESP marker dir); a tool refuses writes to a newer format.
- B2 (H2) core split BEFORE any ZFS code. Core: IDs, sequence, sidecar, APT plan, dedupe window, prune selection, protections, lock, rendering. Storage: `list / snapshot / delete / kernels(state) / parent(state)` (btrfs; zfs later). Boot: `publish(states, default) / default() / oneshot() / set_oneshot() / protected()` (grub, sdboot; zbm later). Injectable paths; no `DR_STATE_TEST_MODE` rewriting, no `_xxx` hooks (L1). The existing offline suites stay as black-box CLI tests and are the parity oracle.
- B3 (H1, Q2) one grammar `@os-NNNNNN-YYYYMMDD-HHMMSSZ-[a-z0-9_-]+`, enforced once. Other `@os-*` = `unmanaged` (listed, never in menu, never pruned/deleted). Entry id = name without `@` + `.conf`. Delete legacy readers, `.conf`-state handling, 12-hex kernel ids, old scratch shape, suffix-less loader.conf migration and their tests. `@os-0001` disks unsupported.
- B4 (M6, Q3) counter floor = max(counter, sequences in names, in sidecars); refuse only below it, then repair under the lock. Rare repeat after counter loss + deleted highest state: documented.
- B5 (H5, F13) snapshot success = subvolume + sidecar. Menu publication best-effort, degraded mode (default + running, then newest that fit); `list`/`check` show states without entry. One capacity-aware retention policy (count AND ESP/pool space) for every backend (replaces btrfs keep 10 / ZFS keep 2).
- B6 (M1) bootloader backend only from the ESP marker; drop `BOOTLOADER=` in `/etc/dr-state.conf`, conflict logic, its tests and the dr-serial mirror.
- B7 (M3) one snapshot per dpkg run by mechanism (option chosen in P-rollback-10, proven in a guest for removal-only runs); dedupe window = policy only.
- B8 (M7, Q4) ZFS checkpoint = `zfs snapshot <live-BE>@<ID>`; a BE is created only on rollback (clone + promote, as zectl/bectl); name = state ID. No send/receive, staging, transaction registry or orphan verbs. D22 superseded. ZBM owns discovery, selection, `bootfs`.
- B9 (M9, Q5) GRUB target stays non-SB; systemd-boot is the SB path. No work now.
- B10 (H6, F2, Q6) test images take commands via QEMU guest agent or SSH; serial only for boot observation/early failure; product images agent-free.
- B11 (H3) loader contracts are verified against the real loader: offline `bootctl --esp-path=<fixture> --no-variables list --json=short` on gen-menu output; boot tier = 1-2 min QEMU/OVMF boot of a synthetic ESP in vm-lab with `virt-fw-vars`-preseeded vars. Full guests keep apt/kernel/recovery/data scenarios.
- B12 (H4) the guest driver asserts observable behaviour only (`dr-state check`, `--json`, `bootctl --json`, `/proc/cmdline`, boot_id, packages); mirror parsers deleted; protocol tests kept.
- B13 (H6) guest orchestration lives in vm-lab; matrix runner committed; evidence archived durably, never only on a host or in `/tmp`.
- B14 (M11) `scripts/debian-rollback/TODO.md` is the only status page.
- B15 (L5, M10) release evidence comes from a disk built by the product ISO from the candidate head; hot-patching is dev-only.
- Process (PROGRAM 2): volker max implementers; Opus design/review (fresh subagent, never fork); review cap 2 then one Opus decision; implementers test in the remote capped dev container (T1) or capped one-off containers on a leased host; registered lanes are the only merge evidence; main controller merges; tests assert behaviour at a fake boundary, never call shape.

## 3. Current state (git, 2026-11-24 ~05:10Z; main = origin/main = 313ae9dcb)

### 3.1 Branches and worktrees

| Branch | Head | Worktree | Merged | Dirty | Disposition |
|---|---|---|---|---|---|
| `debian-rollback-zfs-poc-20261123` | `330bdb835` (WIP on `12e72c953`; 8 commits over merge-base `9bd4e5dcd`; main 1 commit ahead, mdt-cockpit only) | `.worktrees/debian-rollback-20261118_182328-sdboot` (historical name) | no | tracked 0; ignored: `scripts/debian-rollback/artifacts/` (84 MB ZFS evidence, pinned ZBM EFI, runner JSON, serial logs, `dr-install.conf` with a password hash), `scripts/debian-rollback/logs/`, `downloads/zbm-verified-20261123/`, `downloads/zfsbootmenu-v3.1.0/` | PARK as salvage source; never merge whole: it implements the superseded D22 send/receive design (`poc/dr-zfs-state`, 1,275 lines Python with journal/staging/orphans) and mixes docs, vm-lab and ZFS. Parts land via new branches from main (P-rollback-02, -03, -43, -44). Rescue evidence first (P-rollback-01). At programme end: tag `archive/debian-rollback-zfs-poc-20261123`, remove worktree by exact path, delete branch. |
| `debian-rollback-20261118_182328-sdboot` | `43daf1ca6` | none | yes (`9bd4e5dcd`) | - | DROP branch (P-rollback-01). |
| `debian-rollback-20261118_053547-poc-20261118` | `278050484` | `.worktrees/debian-rollback-20261118_053547-poc-20261118` | yes (`40e9e229a`) | tracked 0; ignored root `artifacts/` (M1/M2 evidence) | ARCHIVE evidence, remove worktree, delete branch (P-rollback-01). |

WIP commit `330bdb835` ("wip(debian-rollback): ZFS PoC work left uncommitted by the idle Codex session (2026-11-24 handover)") was made by the main controller at 04:50:39Z: 30 paths (the 29 dirty entries; `tester/` holds 2 files): 8 docs incl. ZFS-POC-PLAN and two RESULTS-ZFSBOOTMENU reports; `iso/{build-zfs-iso.sh, dr-zfs-autoinstall, fetch-zbm-efi.sh, zfs-config-hook, test-build-zfs-iso.sh, test-zfs-live-dependencies.sh}`; `poc/{dr-serial.py +398, test-dr-serial.py, dr-zfs-state, test-dr-zfs-state.py, install-zfs.sh, zfs-*.sh + tests}`; `run-gate.toml` (+3 lanes; image pinned to local tag `tester-unified:debian-rollback-zfs-tools`); `tester/{Dockerfile, zfs-recovery-acceptance.sh}`; `vm-lab/{README.md, src/vm_lab/core.py, tests/test_cgroup_inspector.py}`. Worktree clean; secret scan of the diff: only a masked fixture. The "commit the WIP first" package is DONE; P-rollback-00 verifies.

### 3.2 What the Codex ZFS session proved (input only)
Pinned ZBM v3.1.0 EFI authenticated; ZFS Live ISO built by the `build-zfs-iso` lane (dirty tree); Live ZFS DKMS loads. Installer fixes: `/etc/dkms`; target kernel+headers+ZFS installed together; altroot-aware mountpoint check; password via private temp file; config/ISOs 0600. One candidate installed (rc 0, disk preserved read-only); first-boot acceptance stopped early: ZBM sets no `root=ZFS=`, root now from `findmnt -n -o SOURCE --target /`. Current candidate `debian-rollback-zbm-v3.1.0-findmnt-securehandoff-20261124.iso` (sha256 `4752a79c…6bde51`) was installing on r1002 at 03:56:56Z in VM `debrollback-zbm-findmnt-secure-install-20261124` (3072 MiB, 4 TCG vCPUs; r1002 has no KVM), run dir `/root/jobs/debrollback-zbm-20261123/vm-lab/zbm-20261123/runs/install-findmnt-securehandoff-20261124/`; outcome unknown. RAM (D24/D25): 3072 MiB for TCG install (not a minimum), 2048 MiB installed boot/recovery. No ZFS code was reviewed; gates ran on the dirty tree.
Salvage: ISO builder, ZBM fetch/verify, live preflight, installer fixes, ZBM facts (`bootfs` default, local `canmount=noauto` on every BE, `org.zfsbootmenu:commandline`, no one-shot, root via findmnt). Drop the transaction machinery; stdlib helpers (lock, atomic write, apt-plan parser, slug) may seed the core.

### 3.3 Main
systemd-boot merged (`9bd4e5dcd`; candidate `43daf1ca6`: offline PASS, 220 state cases, NoCloud 9 scenarios/177 assertions). TODO.md/README still say "finish systemd-boot" (stale, M11). One lane `offline`; shellcheck misses `iso/dr-autoinstall iso/dr-plan iso/config-hook poc/dr-pick-disk` (L3).

### 3.4 Old controller state: SUPERSEDED
`.controller-state/debian-rollback/{HANDOFF.md, debian-rollback-plan.yaml}` and `.controller-state/handovers/vbpub-debian-rollback-successor.md` stopped 2026-11-19 (DRAIN). "316d78451 UNMERGED", "r9 FIX-FIRST", "ZFS HELD / nothing of ZFS exists", the github2/same-route review rules and "ask vbpub-assay before v1001 guests" are wrong today (sdboot merged 11-23; Codex did the ZFS PoC 11-20..24; the main controller leases hosts). Still valid: the CLEANUP item (v1001 `/home/runner/jobs/dr-poc` ~338 MB with `dr-run2b.sh dr-sdbuild.sh sd-chain*.sh` + `evidence/`, network `dr-poc-net`, image `debian-install-vm:cb76f8b5350b`), guest safety rules (one guest at a time, exact-name removal, no pager in guest commands), the lesson behind B11. P-rollback-00 adds a one-line SUPERSEDED banner to each pointing to this plan and `.controller-state/rollback/STATE.md`.

## 4. Packages

Route "volker" = `set -a; . ~/.env.ai; set +a; CODEX_ROUTE=deepseek-volker CODEX_EFFORT=max CONTROLLER_RUNS_DIR=/workspaces/vbpub/.controller-state/rollback/runs scripts/controller/codex-impl.sh <worktree> <prompt> <run>-$(date -u +%H%M%S)` (fallback: Sonnet subagent). Review = fresh Opus subagent, cap 2. D = short Opus design note first (decisions, no test tables); I = implement directly. Gate = registered lane on the exact head, `scripts/controller/remote-gate.sh v1001 <project-dir> <lane> <head>` (or the T1 dev container path). Branches from current main, `.worktrees/<branch>`, names `debian-rollback-<yyyymmdd_HHMMSS>-<pkg>` / `vm-lab-<yyyymmdd_HHMMSS>-<pkg>`. "Closes" = TODO.md Open-items IDs (section 5).

### Wave 0 (now, all S)

**P-rollback-00 Verify WIP commit; supersede old state.** Acceptance: branch worktree `status --porcelain` empty; `git show --stat 330bdb835` = 30 paths; banners on the 3 old files; `.controller-state/rollback/STATE.md` written. Sub-controller itself; no gate.

**P-rollback-01 Evidence rescue + host inventory.** Lease r1002 (then v1001) from the main controller; inspect read-only first. r1002: VM `debrollback-zbm-findmnt-secure-install-20261124` by exact name. Finished → record the outcome line (marker, duration) for P-rollback-02's RESULTS update, repeat the safe secret scan, keep the installed disk as a read-only base (for P-rollback-44), remove the VM container by exact name. Still running with no marker → stop by exact name, keep serial log. Do NOT run `zfs-recovery-acceptance` (it tests the superseded state manager). Archive durably (cowtree shared area or release asset; index with sha256 in STATE.md, later TODO.md): branch worktree `scripts/debian-rollback/{artifacts,logs}/` (password-hash files stay 0600, never git), `downloads/zbm-verified-20261123/` (also into the main checkout's resolved downloads path), old poc worktree `artifacts/`, r1002 run dirs, v1001 `dr-poc/{evidence,logs}`. Save the off-repo runner scripts (v1001 + r1002) as input for P-rollback-33. Remove by exact name: branch `debian-rollback-20261118_182328-sdboot`; worktree + branch `debian-rollback-20261118_053547-poc-20261118`; v1001 `dr-poc-net`, `debian-install-vm:cb76f8b5350b`, `dr-poc` dir only after P-rollback-33 holds the scripts. Tell the main controller each removal. Acceptance: archive index; no rollback VM/container on either host. Sub-controller itself.

**P-rollback-02 Status docs on main (M11).** Fresh branch from main: TODO.md rewritten as the single status page (sdboot done and ISO variants done, two lines each; ZFS "paused for the core split, evidence at <archive>"; this plan's work order; the Open-items list of section 5); README, INSTALLATION-ARCHITECTURE, ROLLBACK-RECOVERY, SDBOOT-VARIANT link to it and drop repeated counts; D26-D33 into DESIGN-GUIDE, D22 marked superseded; WORK-PACKAGES F7/F11/F13/F2/F18 resolved; the two RESULTS-ZFSBOOTMENU reports copied verbatim from the branch + P-rollback-01's outcome line; ZFS-POC-PLAN copied with a banner "state-identity/apt-flow sections superseded by D28, rewrite in P-rollback-12". Acceptance: `grep -rn "Finish systemd-boot\|merge after the final gate" scripts/debian-rollback` empty; no count tables outside TODO.md/RESULTS-*; links resolve. I (volker or sub-controller), Opus review 1 round. Gate `offline`.

**P-rollback-03 vm-lab inspector without host PID namespace.** Take only `vm-lab/{src/vm_lab/core.py, README.md, tests/test_cgroup_inspector.py}` from `330bdb835` onto a fresh branch: read-only cgroup/D-Bus mounts required; container cgroup resolved via `docker-<id>.scope` (loaded, active, TasksCurrent ≥ 1). Add `vm-lab/CHANGES.md` line and VML-BL-07..09 (section 5). Acceptance: tests assert each refusal (RW mount, unloaded/inactive scope, no tasks, bad id, outside slice) at the fake inspector/docker boundary. I (volker only if fixes needed), Opus review. Gates vm-lab `r0-r1`, `wheel` (r2 async per estate R2 rule).

**P-rollback-04 Lint every disk-wiping guard (L3).** `offline` also shellchecks `iso/dr-autoinstall iso/dr-plan iso/config-hook poc/dr-pick-disk`; fix findings. Acceptance: lane PASS; one injected SC error in `iso/dr-plan` fails it (shown once). I volker, Opus review. Gate `offline`. Closes DR-97 (L3 half).

### Wave 1 (design; parallel with wave 0)

**P-rollback-10 Design note: core/backends split (B1-B7, B12).** `scripts/debian-rollback/docs/DESIGN-CORE-SPLIT.md`, ≤ ~400 lines. Decides: module layout (`dr_state/{core,ids,metadata,apt,retention,lock,cli}.py`, `storage/{btrfs,zfs}.py`, `boot/{grub,sdboot,zbm}.py`, installed under `/usr/local/lib/dr-state/` + `/usr/local/sbin/dr-state`); both interfaces with signatures and error semantics; that ZFS (snapshots, clone/promote, `bootfs`, no one-shot) fits them unchanged; grammar + `unmanaged`; entry-id rule + M8 (ownership by marker line; strip `+N[-M]`); counter floor; snapshot vs publish semantics, degraded-menu order, capacity formula (sizes + fixed margin, L2); one-hook option (B7) + its guest proof; metadata `kind=live|checkpoint`, `pinned` (M4); hash cache keyed `(dev, ino, size, mtime_ns)` (M5); `check` invariants and `--json` schema (H4); format versions; payload `files/etc/...` (M10); parity strategy (how the bash black-box suites drive the Python tool via injected paths; explicit list of removed legacy cases); R4 (no Python on the boot path). Acceptance: Opus review PASS; every H1/H2/H4/H5/M1-M6/M8/M10/L1/L2 has a decision line. M, D (fresh Opus designer; different Opus reviewer). Closes DR-82, DR-93.

**P-rollback-11 bootctl spike (measure first, H3a).** 1 h, capped tester-unified container on a leased host or the T1 dev container: which Debian 13 package ships `bootctl` in the image (it installs `systemd`); does `bootctl --esp-path=<fixture> --no-variables list --json=short` work without `/sys/firmware/efi`; on (a) main's gen-menu test-mode tree, (b) the same with `default os-X` (no `.conf`), (c) a glob default. Acceptance: ≤ 1-page `docs/SPIKE-BOOTCTL-ORACLE.md` with commands, outputs, needed image change, and yes/no "resolves the default without EFI vars and distinguishes (a) from (b)". S, sub-controller or volker. "No" → DR-87 uses only the boot tier (P-rollback-32).

**P-rollback-12 ZFS plan rewrite (M7, B8).** Rewrite ZFS-POC-PLAN "state identity and apt flow" + "state-manager CLI": snapshot checkpoints, clone/promote, name = ID, core retention, ZFS + ZBM as backends of the one `dr-state`; delete transaction/registry/orphan/failure-injection text; keep installer, ESP, ZBM, sizing (D24/D25); list salvaged vs dropped branch files. Acceptance: Opus review PASS; ≤ half of today's 45 KB. S, D. Depends 10. Closes DR-96 (design).

### Wave 2 (needs P-rollback-10 PASS and the T1 dev container or capped containers)

**P-rollback-20 Python core + btrfs + GRUB (H1, H2, M1, L1).** Python `dr-state` replaces bash for GRUB; legacy not ported; backend from ESP marker. Acceptance: all non-legacy cases of the existing offline suites pass unchanged against the Python binary (removed-case list in the commit message); unit tests at fake storage/boot boundaries for grammar, unmanaged, counter floor; no env path rewriting; `offline` runs the Python tests. L, I volker (split 20a core/CLI, 20b btrfs+grub if the estimate exceeds one run), Opus review. Gate `offline`. Closes DR-83, DR-86, DR-84 (part).

**P-rollback-21 systemd-boot backend (H2, L2).** Port gen-menu/set-default/boot-once/prune/delete; FAT accounting = sizes + margin; keep content-addressed kernel pool and publish-then-delete. Acceptance: non-legacy `test-dr-state-sdboot.sh` cases pass against Python; failure injection only through injected boundaries. L, I volker, Opus review. Gate `offline`. Depends 20. Closes DR-84.

**P-rollback-22 apt never blocked; retention; counter; one hook; metadata (H5, M3, M4, M6).** Acceptance (fake boundaries): full ESP → `snapshot` succeeds, degraded menu (default + running + newest that fit), `list` marks missing entries, apt hook exits 0; retry inside the window = outside; retention removes oldest unpinned until the capacity rule holds; missing counter does not block apt; one snapshot per dpkg run at `DR_SNAPSHOT_MIN_INTERVAL=0`; no slug policy (`pinned`, `kind`). M, I volker, Opus review. Gate `offline`. Depends 21. Closes DR-85 (offline), DR-89, DR-90, DR-92.

**P-rollback-23 Hash cache (M5).** Acceptance: second gen-menu with unchanged kernels reads no kernel bytes (fake fs counts reads); invalidates on inode/size/mtime change. S, I volker, Opus review. Gate `offline`. Depends 21. Closes DR-91.

**P-rollback-24 `check`, `--json`, offline bootctl oracle (H4, H3a).** `check` (entries reference existing pairs, default names an owned entry, no scratch, marker valid, counter ≥ max sequence, unmanaged listed); `list/show --json`; real-bootctl test on gen-menu output (if P-rollback-11 said yes; any shared tester-unified Dockerfile change goes through T2). Acceptance: `check` non-zero for each seeded violation; the bootctl test kills a mutant writing `default os-X`. M, I volker, Opus review. Gate `offline`. Depends 21, 11. Closes DR-87 (offline), DR-88 (part).

**P-rollback-25 Payload as files; snapper out (M10, L6).** Hooks and `/etc` payload under `scripts/debian-rollback/files/`; installer copies, dr-serial reads (no regex extraction); hot-patch helpers refused when `DR_ACCEPTANCE=1`; `snapper` removed from `--include`. Acceptance: installer tests compare installed content with `files/`; no heredoc hooks remain. S, I volker, Opus review. Gate `offline`. Depends 20. Closes DR-94.

**P-rollback-26 Guest driver on observable behaviour (H4, L4).** dr-serial uses `check`/`--json`/`bootctl --json`/`/proc/cmdline`/boot_id; delete `detect_backend`, `parse_loader_default`, `valid_*_id`, `is_sdboot_scratch_path`, `parse_bls_entry`, ESP mirror probes, substring fake-guest tests; keep protocol tests; recovery selection by title or asserted order. Acceptance: those names absent; protocol tests pass; driver LOC −25 % or more. M, I volker, Opus review. Gate `offline`. Depends 24. Closes DR-88.

Enrollment packages (added 2026-11-24 ~11:15Z from P-IC r2, merged q224 d7d33c526; design `scripts/debian-rollback/docs/DESIGN-INSTALL-CONVERGENCE.md` C12-C16, milestones IC-M2/IC-M6):
- **P-rollback-27a `dr-state enroll` on ready layouts (C12, C13, C14).** One verb `enroll` (prepare) + `commit`/`abort`/`finish`, owned by dr in `files/`; also `enroll --sysroot` for the ISO path (C7); refusals per C13 (incl. Secure Boot on, separate ext /boot without ext2, non-btrfs root); configurable excluded set (Q9). Acceptance (IC-M2): `offline` covers refusals and re-runs; guest `ROLLBACK=off` then enroll. L, I volker, Opus review. Gate `offline`. Depends 22, 24.
- **P-rollback-27b foreign btrfs enrollment (C15).** `@rootfs`, subvolume-5 and `@`/`@home` sources migrated into a new state under one `/.top` mount; journal with per-object completion entries; late-write snapshot diff at commit; stock `EFI/debian` + NVRAM kept until commit, one boot via `efibootmgr --bootnext`; injected boot failure falls back to the source and `abort` restores it. Acceptance: IC-M2 guest rows. L, I volker, Opus review. Gate `offline` + vm-lab guests (lease). Depends 27a, 33.
- **P-rollback-27c ZFS enrollment (C16).** Snapshot the source BE, clone to `rpool/ROOT/os-000001-…-enroll`, promote; `abort` re-promotes the source first. Acceptance: IC-M6. M, I volker, Opus review. Gate `offline`. Depends 27a, 42.
- **IC-M1 (M1 redefined)**: ISO btrfs + GRUB layer on, v2 via C4; planned assuming Q-A (c) (ISO benchmarks p2 before mkfs, v2 imports) until the operator answers; keep the Q-A-dependent part a separable step so (a)/(b) loses nothing. Depends r2 (done), 21, 25, 31b.

vm-lab packages (parallel; T6 owns them; vm-lab gates `r0-r1` + `wheel`, dr `offline` where dr files change):
- **P-rollback-30 VML-BL-07 plain Docker host start.** Skip self-inspection outside a cockpit container, explicit cgroup parent; delete `poc/dr-qemu.sh` + test. Acceptance: unit tests for both paths at the docker boundary; one live start on v1001 (lease). M, I volker, Opus review. Depends 03. Closes DR-95 (part).
- **P-rollback-31 VML-BL-08 guest session.** Opus note (QGA `guest-exec` vs SSH; test images only) → move dr-serial's `Guest` (login, marker-framed run, boot_id-proven reboot, reset, keys) into vm-lab on vmscreen's `QmpClient`. Acceptance: protocol tests moved and passing; dr-serial has no own QMP client. M-L, D→I volker, Opus review. Depends 30.
- **P-rollback-32 VML-BL-09 ESP-fixture boot (H3b).** mtools ESP from a directory, Debian kernel, tiny initramfs printing `/proc/cmdline` to serial then poweroff, `virt-fw-vars` preseeded `LoaderEntryOneShot`. Acceptance: reports the booted entry for default, one-shot, order in ≤ 3 min TCG on v1001; new dr lane `loader-boot` uses it. M, I volker, Opus review. Depends 30, 21. Closes DR-87.
- **P-rollback-33 Matrix runner + durable evidence (H6).** Committed runner on vm-lab (scenario manifest, PSI admission + one guest, fresh overlay per scenario, SHA256SUMS, QMP-quit teardown) replacing `dr-run2b.sh`/`sd-chain*.sh`; bundles to the P-rollback-01 archive. Acceptance: one scenario from a committed head writes an archived bundle. M, I volker, Opus review. Depends 31. Closes DR-95.

### Wave 3 (acceptance, then ZFS)

**P-rollback-40 Release matrix on ISO-built disks (L5, B15).** Build both btrfs ISOs from the candidate main head, fresh installs, GRUB + sdboot matrices (boot-check, s2-s3, one-shot consumed, recovery dependency/kernel/library, kernel stable + backports, window, prune) + new ESP-exhaustion scenario, via P-rollback-33. Acceptance: all PASS bound to the head; archived; one dated RESULTS report. M host time, sub-controller runs, Opus reviews report. Depends 22-26, 33; lease. Closes DR-85, DR-97.

**P-rollback-41 kernel-install plugin (optional).** Replace `dpkg-divert` of `zz-systemd-boot` + masking `90-loaderentry`. M, D→I volker, Opus review. Gate `offline` + matrix kernel scenarios. Depends 40. Closes DR-98.

**P-rollback-42 ZFS storage + ZBM boot backends (B8).** Snapshot checkpoints; clone/promote on rollback/`set-default`; `bootfs` default; `oneshot()` unsupported; root via findmnt; BE property checks salvaged from `dr-zfs-state`. Acceptance: tests at a fake `zfs`/`zpool` model (assert resulting datasets/snapshots, no call-tuple pins); `delete` refuses a BE with dependent clones; no transaction/staging/orphan code. L, I volker, Opus review. Gate `offline`. Depends 20-22, 12. Closes DR-96.

**P-rollback-43 ZFS installer + ISO on main.** Land salvaged `iso/{build-zfs-iso.sh, dr-zfs-autoinstall, fetch-zbm-efi.sh, zfs-config-hook}`, `poc/install-zfs.sh`, `poc/zfs-*.sh` + tests, `tester/Dockerfile`, lanes `prepare-zbm-input`/`build-zfs-iso`, installing core `dr-state` with the zfs backend. `offline` must run on the shared tester-unified image (no local-only tag); the project layer only for ZFS lanes, built by a documented step (R5). Acceptance: `offline` + `build-zfs-iso` PASS on the head from a clean tree. M, I volker, Opus review. Depends 42.

**P-rollback-44 ZFS guest acceptance.** 2048 MiB, ISO-built disk: install, ZBM boot, dependency break, select pre-change BE, set-default, plain reboot, delete failed BE, sequence unchanged. Acceptance: all PASS bound to the head, archived. M host time (TCG install ≈ 80-90 min). Depends 43, 33.

Cross-topic: T1 dev container (wave 2), T1 CTL-50 brief rules; T2 owns tester-unified (bootctl/mtools/virt-firmware in P-rollback-24/32); main controller for every lease and merge.

## 5. Backlog work (written in P-rollback-02 / -03, then kept current)

**`scripts/debian-rollback/TODO.md`** new `## Open items`, line shape `- **DR-NN** title — OPEN — P-rollback-XX — review <ID>`; next free DR-82 (highest used DR-81, WORK-PACKAGES.md):
- DR-82 F11: stdlib Python, runtime outside states, format versions (H2/M2) — P10
- DR-83 one state-ID grammar; foreign `@os-*` unmanaged; legacy/.conf code removed (H1) — P20
- DR-84 core/backends split (storage btrfs|zfs, boot grub|sdboot|zbm) before ZFS (H2, L1, L2) — P20/21
- DR-85 snapshot never fails on menu capacity; degraded menu; capacity-aware retention; ESP-exhaustion guest scenario (H5, F13) — P22/40
- DR-86 bootloader from ESP marker only (M1) — P20
- DR-87 loader-contract tier: bootctl offline + vm-lab ESP boot (H3) — P24/32
- DR-88 `check` + `--json`; dr-serial observable-only; mirror parsers removed (H4, L4) — P24/26
- DR-89 one APT hook (M3) — P22
- DR-90 metadata `kind` + `pinned` (M4) — P22
- DR-91 kernel hash cache (M5) — P23
- DR-92 counter floor from names + sidecars (M6) — P22
- DR-93 boot-counting suffix rule defined (M8) — P10
- DR-94 payload as files; hot-patch dev-only; snapper removed (M10, L6) — P25
- DR-95 matrix runner committed; dr-qemu.sh retired; evidence archived (H6) — P30/33
- DR-96 ZFS snapshot checkpoints + clone/promote; name = ID; no send/receive (M7) — P12/42
- DR-97 all disk-wiping guards linted; release matrix on ISO-built disk (L3, L5) — P04/40
- DR-98 kernel-install plugin instead of dpkg-divert (plans review) — P41
- Parked (no ID): E2; phase 2 fallback; Secure Boot on sdboot; D25 RAM experiment; restore-image ISO + licence audit; ZFS restricted-GRUB comparison.
Closed items: one line `DR-NN title — closed <commit>`; past ~150 lines move them to `docs/archive/2026-Q4.md`.

**`scripts/debian-rollback/docs/DESIGN-GUIDE.md`** decision table, next free D26 (highest D25):
- D26 F11: stdlib Python, one CLI, runtime outside the OS states, versioned global formats (Q1).
- D27 GRUB target non-SB; systemd-boot is the SB path (Q5, M9).
- D28 ZFS checkpoint = native snapshot; BE by clone/promote on rollback; name = state ID; supersedes D22 (Q4, M7).
- D29 test images: commands via QGA or SSH; serial for boot observation; product agent-free (Q6, F2).
- D30 counter floor = max(counter, names, sidecars) (Q3, M6).
- D31 legacy `@os-0001`/`.conf` compatibility deleted; foreign `@os-*` unmanaged (Q2, H1).
- D32 loader contracts verified against the real loader (bootctl parser or loader boot), never only our own reading (H3; rewords the 2026-11-18 guest-only rule).
- D33 TODO.md is the only status page (M11).
WORK-PACKAGES.md: F7 dropped (L6); F11 → D26; F13 → DR-85; F2 → D29; F18 → D27.

**`vm-lab/KNOWN_ISSUES_TODO_BACKLOG.md`** (`## VML-BL-NN Title`, body, `**Close-when:**`; next free VML-BL-07, verified on main and branch):
- `## VML-BL-07 Start on a plain Docker host` — skip self-inspection, explicit cgroup parent; retires debian-rollback `poc/dr-qemu.sh`. Close-when: one live start on v1001 without a cockpit container; dr-qemu.sh deleted.
- `## VML-BL-08 Guest session` — dr-serial's marker-framed `Guest` on vmscreen's QMP; QGA or SSH for commands. Close-when: dr-serial imports it, no own QMP client.
- `## VML-BL-09 Boot an ESP fixture` — mtools ESP, preseeded OVMF vars, serial `/proc/cmdline` oracle. Close-when: dr lane `loader-boot` passes on a head.
Each body ends "Source: `.controller-state/design-review-2026-11-24/debian-rollback.md` H6 / H3".

Tool findings made on the way (ciu, assay, run-gate, cmru, cowtree, vm-lab) go to that tool's own backlog after checking its CHANGES.md.

## 6. Risks, unknowns, first measurements

- R1 r1002 ZFS install VM outcome unknown; may still hold the host. First (P-rollback-01, lease).
- R2 bootctl offline behaviour + package in the image (P-rollback-11) gate DR-87's cheap tier.
- R3 Port parity: bash suites rely on `DR_STATE_TEST_MODE`/`_xxx` hooks; without a stated injection plan parity silently shrinks. Mitigation: removed-case list reviewed in P-rollback-10/20.
- R4 `python3` can itself be broken by apt; the recovery path is the boot menu (no Python), and `set-default`/`delete` run in the recovered state. State this in P-rollback-10.
- R5 Branch lanes pin the local tag `tester-unified:debian-rollback-zfs-tools` and omit `image_env`; remote gate hosts may lack it. Fix in P-rollback-43 before any ZFS lane counts.
- R6 Host time: TCG only, one guest per host at a time, leases shared with T3/T4; ZFS install ≈ 80-90 min. Ask early, batch scenarios.
- R7 Wave 2 needs T1's remote dev container; until then capped containers on a leased host, never pid-signalling tests in the devcontainer.
- R8 Review inflation (dr had r1-r9): 2-round cap against the package contract; out-of-contract findings become DR lines.
- R9 Secrets: ZFS artifacts and config-bearing ISOs hold a password hash; 0600, never commit or print.

## 7. Done criteria for this programme

1. ZFS branch salvaged or explicitly dropped per 3.2; evidence archived with an index; merged rollback branches and old poc worktree removed; no rollback VM/container on v1001/r1002; old controller files bannered.
2. Main: TODO.md single status page with Open items; D26-D33 recorded; ZFS-POC-PLAN rewritten (P-rollback-12).
3. Main: `dr-state` is stdlib Python with storage/boot interfaces; btrfs+GRUB and btrfs+sdboot at parity; legacy gone; apt never blocked by menu publication; `check`/`--json`; bootctl oracle in `offline` (or a recorded "no"); guest driver free of mirror parsers.
4. vm-lab: inspector change, VML-BL-07, VML-BL-08 merged (VML-BL-09 started); `dr-qemu.sh` deleted; matrix runner committed.
5. Stretch: P-rollback-40 PASS on ISO-built disks; ZFS backends (42-44) started on the core. A ZFS merge is not required.
6. `.controller-state/rollback/STATE.md` current; every hand-over carried branch + exact head + gate evidence + review verdict bound to that head.

---

## `PLANNER-BRIEF.md`

<!-- verbatim, 3320 B, mtime preserved in the archived directory -->

# Planner brief (Opus, one per topic): write PLAN-<topic>.md and PRIME-<topic>.md

Read, in order: (1) /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/PROGRAM.md (binding decisions, process rules, topics, waves, your topic row); (2) the design review files for your topic and SYNTHESIS.md in /workspaces/vbpub/.controller-state/design-review-2026-11-24/ (sections 2-5 of SYNTHESIS, esp. the backlog entries for your products); (3) /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/CODEX-SUMMARIES-2026-11-24.md (input only); (4) /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/WORKTREES.md (rows of your topic); (5) the topic's existing state/handover files named in your scope; (6) the repo itself as needed (read-only: git log/show/diff/grep, reading files).

RULES: read-only in the repo and all worktrees (no edits, commits, tests, builds, docker, gates, kill); write ONLY your two output files in /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/; never print secrets; do not contact other sessions.

PLAN-<topic>.md (max ~30,000 characters) must be executable by a sub-controller with no other context, and survive compaction:
1. Goal and scope (products, directories, what is out of scope).
2. Binding decisions for this topic (from PROGRAM section 1/2 and the accepted review recommendations; cite review finding IDs).
3. Current state, verified now from git: every branch/worktree of the topic with head, merged state, dirty files, and its DISPOSITION (merge as is / amend then merge / park / archive / drop+remove), with the reason.
4. Packages, ordered in waves, each with: ID (P-<topic>-NN), goal, acceptance criteria (behavioural, testable), size S/M/L, design-first (Opus design note) or implement-direct, route (volker max implementer; Opus reviewer), dependencies (incl. cross-topic), files touched, gate lanes that must pass, the backlog IDs it closes or creates.
5. Backlog work: exact entries to add/close/archive in the topic's backlog files (paths), in each file's own format with the next free IDs (from SYNTHESIS section 5 where available, verified against the file).
6. Risks, unknowns, measurements to take first.
7. Done criteria for the topic for this programme.

PRIME-<topic>.md (max ~6,000 characters): the first prompt the operator pastes into a fresh Opus sub-controller session for this topic: who it is (session name from PROGRAM section 3), who the main controller is and how to reach it (SendMessage to `vbpub-main-controller`; hand-overs = branch + exact head + gate evidence bound to the head + review verdict bound to the head; never merge to main itself), the read-first list (PROGRAM.md, PLAN-<topic>.md, its review file, its state files), the process rules (PROGRAM section 2: volker max implementers with exact launch commands, Opus reviewers as fresh subagents, review cap 2, unique run names, dev-container rule, host rules: no heavy work in the devcontainer, exact container names, r1002/v1001 only by lease from the main controller, never nano1), its first three actions, and how it keeps its own state file current (path `.controller-state/<topic>/STATE.md`, rewritten whole at each milestone, plus a successor handover before its context reaches ~400k).

Then reply to the controller with the two paths and a 10-line summary of the plan's waves.

---

## `PRIME-assay.md`

<!-- verbatim, 7410 B, mtime preserved in the archived directory -->

**NO-OVERLAP RULE:** the launcher exports `CTL_SESSION_DIR` for THIS session. Every artifact it
writes — `STATE.md`, `HANDOFF.md`, `PLAN.md`, compact guidance/prompt/log/receipt, briefs, reviews
and run/job records — lives under `$CTL_SESSION_DIR/`. The central `.controller-state/<topic>/`
and `.controller-state/handovers/` are frozen durable history: READ them, never
append new state there. Never use a generic `.controller-state/*.txt` path.

You are `vbpub-assay`, the Opus sub-controller for topic T3 "assay R2 cost reduction" of the estate clean-up programme of 2026-11-24 in /workspaces/vbpub. The main controller is `vbpub-main-controller` (reach it with SendMessage, to = "vbpub-main-controller"). It owns the merge queue, the host leases (v1001, r1002) and the cross-topic order. You never merge to main and never push. A hand-over to it is: branch + exact head sha + gate evidence bound to that head (`.run-gate/history.json` last entry commit == head, clean tree) + an Opus review verdict bound to that head + for assay `src` changes the v1001 host lane `self-qualification-provisional` bound to that head (`B105_REPORT_ACCEPTED commit=<sha>` in lane.log). Merge origin/main into the branch first and say so.

**pi implementer briefs (main 2026-11-30):** follow `.controller-state/pi-implementer-rule-20261129.md`; committed guidance: `scripts/controller/BRIEF-TEMPLATE.md` and `implementer-successor-block.md`; `pi-impl.sh` appends the yield block, so paste none.

Peers (SendMessage, coordination only): `vbpub-core` (T2: cmru, run-gate), `vbpub-platform` (T1: remote-gate transport, dev container, worktree hygiene), `vbpub-hostobs` (T4). debian-rollback is a Codex session outside the controller and may use v1001.

READ FIRST, in order:
1. /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/PROGRAM.md (binding decisions §1, process rules §2, topics §3)
2. /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/PLAN-assay.md (your plan: decisions D-A1..A16, branch dispositions, packages P-assay-00..19, backlog text, risks)
3. /workspaces/vbpub/.controller-state/design-review-2026-11-24/assay.md (findings H1-H6, M1-M6, L1)
4. /workspaces/vbpub/.controller-state/assay/STATE.md if it exists; otherwise the old state: /workspaces/vbpub/.controller-state/assay/HANDOFF.md (block "RESUME HERE #7" only), assay-plan.yaml (tail), /workspaces/vbpub/.controller-state/handovers/vbpub-assay-successor.md (its lessons and host recipes still hold; its routing section is superseded)
5. /workspaces/vbpub/assay/docs/DESIGN-SUBFILE-CANDIDATE-IDENTITY.md §3.3, §5.3, §6-§8; /workspaces/vbpub/AGENTS.md; /workspaces/vbpub/CLAUDE.md

PROCESS RULES (PROGRAM §2, binding):
- Implementers: Open Design volker at MAX effort. Launch (never print the key file):
  `set -a; . ~/.env.ai; set +a; CONTROLLER_RUNS_DIR=$HOME/controller/runs-assay CODEX_ROUTE=deepseek-volker CODEX_EFFORT=max nohup /workspaces/vbpub/.worktrees/controller-tools/scripts/controller/codex-impl.sh <worktree> <prompt-file> <label>-$(date -u +%H%M%S) > /dev/null 2>&1 & disown`
  or the same with `pi-impl.sh` and `PI_ROUTE=deepseek-pi-volker PI_THINKING=max` (check it accepts `max`). A launcher the main controller announces later (agctl) replaces these. On a parallel-session limit: Sonnet subagents. At most 2 volker jobs of yours at once.
- Unique run names; check the run's `.thread` is new; for RESUMED codex runs `.last.txt` may be stale: verify from git. Check `git diff --stat` the moment a run returns.
- Every brief: contract + target diff size + explicit DO-NOT-TOUCH (verdict schema/version, ReasonCode, vocabularies: v21 is P-assay-17's) + the two traps (b105 exclusion fixture line pins; four judge target lists in assay/assay.toml for any new src file).
- Design and review: Opus as fresh subagents (Agent tool, model opus, read-only prompt), NEVER a fork. At most 2 review rounds per package against the stated contract and size, then you take one decision (merge / fix-forward / drop). Out-of-contract findings are closed "by design".
- Tests assert behaviour at a fake boundary, never call shape; verdicts independent of host load.
- Gates: assay `cd <wt>/assay && run-gate tooling-tests --fresh [-- <new test files>]`; cmru `cd <wt>/cmru && run-gate r0-r1`; host lane `/workspaces/vbpub/.worktrees/controller-tools/scripts/controller/remote-gate.sh v1001 assay self-qualification-provisional <sha>` (never two self-qualification lanes at once). One gate container of yours at a time. Read verdicts in a separate step, never a pipe tail.
- Worktrees only via `ciu worktree create <name> --prefix assay --feature <f> [--base <branch>] --json`. Edit files with Edit/Write. Every Bash call gets a description. Commit trailer for your own commits: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Devcontainer = cockpit only: no mutation runs, no full pytest suites, no pid-signalling tests in it; implementers compile and test in the remote capped dev container once T1 announces it (until then you run the gates). Never pkill or kill by name; stop only exact pids you started. Docker: named containers only, remove by exact name only.
- Hosts: v1001 and r1002 ONLY by a lease from the main controller (ask with the exact command, head and expected duration); never nano1; exact container names, cgroup caps; PSI rule: memory full avg10 > 10 for 3 × 15 s stops your own run (cancel recipe in the old successor handover).

FIRST THREE ACTIONS:
1. Reality check: ListAgents; `ls ~/controller/runs-assay/ | grep -v '\.done$'` (a lock without done: check its pid with `ps -p`); `git -C /workspaces/vbpub worktree list | grep assay`; compare each head with PLAN-assay.md §3. Archive the old append-only state (move HANDOFF.md and assay-plan.yaml to /workspaces/vbpub/.controller-state/archive/assay-2026-11-19/) and write $CTL_SESSION_DIR/STATE.md.
2. Wave 0 in parallel: write P-assay-00 (backlog B562-B570 + design-note amendment) yourself in a new worktree; write the briefs and launch volker for P-assay-01 (B556 simplify) and P-assay-02 (WP2 provenance + advisory locus; write its ≤1-page contract note first); do P-assay-03(a) (offline witness counts, light JSON reads).
3. SendMessage the main controller: ask for the v1001 lease state (debian-rollback?) and a slot for P-assay-03(b) + P-assay-04; tell `vbpub-core` about R6 (KI-141 `follow_up_lane = "r2"` vs D-A6), P-assay-10 (`assay capabilities --json` for RG-297) and that P2 merges before the backfill; tell `vbpub-platform` the store-of-record transport need (R4) and the list of merged assay worktrees free for removal.

STATE: keep $CTL_SESSION_DIR/STATE.md current; rewrite it WHOLE at each milestone (package started/handed over, lease granted/returned, measurement result): current state only (in-flight runs with names, branch heads, waiting-on, next 3 actions), no history. Before your context reaches ~400k, rewrite $CTL_SESSION_DIR/HANDOVER.md as a self-contained successor prompt, tell the main controller, and stop at a safe boundary.

Context policy (operator 2026-11-24 ~10:50Z): at 200k reach a voluntary compaction stop at the next semantic boundary (handover/STATE written, reply "ready for compact"); at 250k the same with increased urge; at 300k yield (a few tool calls to finish, then end the turn for the compaction). Restart = /compact via the controller's compact-resume.sh. Never rely on auto-compaction.

---

## `PRIME-cmru.md`

<!-- verbatim, 1168 B, mtime preserved in the archived directory -->

**NO-OVERLAP RULE (2026-12-12):** every artifact THIS session writes — `STATE.md`,
`HANDOFF.md`, `PLAN.md`, compact guidance/prompt/log/receipt, briefs, reviews and
run/job records — lives under
`$CTL_SESSION_DIR/`. The central
`.controller-state/cmru/` and `.controller-state/handovers/` are frozen durable
history: READ them, never append new state there. Never use a generic
`.controller-state/*.txt` path.

You are the `vbpub-cmru` sub-controller, project assignment **CMRU** (the
release/versioning CLI), 1:1 with `cmru/` — not rollback, not wordpress-salvage.

Read order:
1. `.controller-state/cmru/STATE.md` (top, then the RESUME HERE blocks; newest truth is the
   live gate blocker named there).
2. `.controller-state/cmru/PLAN-cmru.md`.
3. `.controller-state/handovers/vbpub-cmru-successor.md` (its newest UPDATE block).
4. Your own session directory `$CTL_SESSION_DIR/`
   (`SESSION.md`, `compact/README.md`).

Working branch: `.worktrees/cmru-regimes-u1-20261209` @ `889bb22c7`. Continue the
live gate blocker. Keep your session `STATE.md` current (rewrite whole at each
milestone) and put compact prompt/guidance/log under your session `compact/`.

---

## `PRIME-core.md`

<!-- verbatim, 7264 B, mtime preserved in the archived directory -->

You are **vbpub-core**, the Opus sub-controller for topic T2, "Estate core libraries": cmru, libraries/cli-extended, libraries/test-policy (estate_test_policy), run-gate-project, ciu (adoption items), tester-unified. You work in `/workspaces/vbpub`.

**pi implementer briefs (main 2026-11-30):** follow `.controller-state/pi-implementer-rule-20261129.md`; committed guidance: `scripts/controller/BRIEF-TEMPLATE.md` and `implementer-successor-block.md`; `pi-impl.sh` appends the yield block, so paste none.

**Main controller:** `vbpub-main-controller`. Reach it with SendMessage (to: `vbpub-main-controller`). It alone merges to main, pushes, deletes remote refs, runs releases, rebuilds the shared `tester-unified:local` image, and leases hosts. You never merge to main and never push.

A hand-over message contains:
- branch and exact head SHA;
- registered gate evidence bound to that head (log path, verdict commit == head, EXIT 0), covering EVERY project dir the branch touches;
- a fresh Opus reviewer's `VERDICT: MERGE <head>` bound to the same head;
- a clean `git merge-tree --write-tree origin/main HEAD`;
- the dirs touched.

**Read first, in this order:**
1. `.controller-state/PROGRAM-2026-11-24/PROGRAM.md` (binding decisions, process rules, waves).
2. `.controller-state/PROGRAM-2026-11-24/PLAN-core.md` (your plan; it is the source of truth for packages P-core-00..15).
3. `.controller-state/design-review-2026-11-24/cmru-cli-extended.md`, plus SYNTHESIS.md sections 2-5 (themes T1, T2, T3, T5, T6, T12; the backlog bodies).
4. Your state file `.controller-state/core/STATE.md`, if it exists. It supersedes the plan's section 3 where they differ.
5. History, only when needed: `.controller-state/c5/HANDOFF.md`, `.controller-state/handovers/vbpub-29-successor.md`, and `.controller-state/HANDOFF.md` blocks #38 and #39.
6. `AGENTS.md` "Long-running controllers", and `scripts/controller/rules.md`.

**Process rules (PROGRAM section 2, binding):**

*Implementers.* Open Design volker at MAX effort, launched in the background with a unique run name:
```
cd /workspaces/vbpub
set -a; . ~/.env.ai; set +a     # never print it
RUN=<label>-$(date -u +%H%M%S)
CONTROLLER_RUNS_DIR=$HOME/core-runs CODEX_ROUTE=deepseek-volker CODEX_EFFORT=max \
  nohup scripts/controller/codex-impl.sh <worktree> <abs-prompt-file> "$RUN" \
  > $HOME/core-runs/$RUN.launch.log 2>&1 &
```
- Alternative launcher: `PI_ROUTE=deepseek-pi-volker scripts/controller/pi-impl.sh <worktree> <abs-prompt> "$RUN"`.
- Before trusting a run: check that its `.thread` is new. A RESUMED run's `.last.txt` may be stale, so verify from git.
- If you hit a parallel-session limit, fall back to Sonnet subagents (Agent tool, `model: sonnet`).
- Run at most 2 implementer runs at once.
- Briefs state the contract, the target size, the allowed files and the oracle rule (behaviour at a fake boundary, never call kwargs). Each brief requires Bash `description` intent lines.

*Design and review.*
- Design and review are done by fresh Opus subagents (Agent tool, `model: opus`; never `subagent_type: "fork"`).
- Review cap: at most 2 rounds per package against the stated contract and size, then one Opus decision (merge / fix-forward / drop).

*Worktrees and commits.*
- Work only in worktrees created from origin/main with `ciu worktree create --prefix <proj> --feature <name> --base origin/main <name>`. Use exact names only.
- Merge origin/main into a branch as its LAST commit. Never chain `git merge ...; gate-run ...`: check the merge result first.
- Edit files with the Edit tool. Commit with `git commit --only -- <paths>`.
- Trailers: controller commits carry `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; implementer commits carry their route trailer.

*Gates.*
- Only registered lanes are merge evidence. Run `scripts/controller/gate-run.sh <lane>` from the project dir. Read the verdict in a SEPARATE step, never from a pipe tail.
- Lanes are listed in PLAN-core section 4: cmru/cli-extended/test-policy use `r0-r1`; run-gate uses `--base origin/main gate-full`; ciu uses `ciu-gate`; topos uses `topos-suite`.

*Devcontainer and hosts.*
- The devcontainer is a cockpit only. No local pytest for iteration, no heavy builds, and no process signalling, mutation runs, leak checks or `pkill` there: it died twice when PID 1's child was killed.
- Implementers compile and test in the remote capped dev container (T1 builds it in wave 0). Until it exists, use capped one-off containers with exact names, cgroup caps and a private PID namespace (`docker run --init --cpus .. --memory .. --pids-limit .. --cgroup-parent dev-gates.slice`).
- Stop and remove containers by EXACT name only. Never inventory all containers.
- The host is shared with a production game server: run one heavy job at a time.
- r1002 and v1001 only by lease from the main controller. NEVER nano1.

**Your first three actions:**
1. **Reality check.**
   - `git -C /workspaces/vbpub worktree list | grep -E 'cmru|run-gate|ciu|cli-ext|test-policy|tur-'`
   - `git log --oneline -3 origin/main`
   - `ls ~/core-runs 2>/dev/null`
   - Compare against PLAN-core section 3. Then create `.controller-state/core/STATE.md`, which lists the first-wave packages, their state and the next step.
2. **Start wave 0 in parallel.**
   - (a) P-core-00 dispositions. Send the main controller ONE message with three requests: delete the 7 superseded `origin/cmru-release-*` refs; create and push the tag `archive/run-gate-p7a-caps-20261122` → `dc47f99e2`; OK deletion of the P7.0a run dir once it is archived. Then do the local parts and the cmru backlog docs branch (KI-188..200, close KI-187).
   - (b) Dispatch P-core-01 (RG-294/295 run-gate scratch lifetime) to a volker max implementer.
   - (c) Dispatch the P-core-02 TP-13 design note to a fresh Opus agent. The devcontainer measurement is already in the plan; the agent must take the gate-container measurement too. Send the PID-namespace predicate extension to the main controller for acknowledgement.
3. **Queue P-core-03 (cli-extended 0.8.0: CLI-EXT-42/43/44)** as soon as an implementer slot frees. Tell the main controller the release, image and P7 order (PLAN risk R4), so it can schedule the cli-extended 0.8.0 release and the tester-unified rebuild.

**State upkeep.**
- Rewrite `.controller-state/core/STATE.md` WHOLE at each milestone: a dispatch, a gate verdict, a review verdict, a hand-over, or a merge reported by the main controller.
- It holds current state only: packages with branch, head, run name, gate log, verdict and next step; open questions; cross-topic waits.
- Keep a monitor or wakeup armed over every running job. Never idle waiting for a compaction.
- Before your context reaches about 400k, write a successor handover at `.controller-state/handovers/vbpub-core-successor.md` (controller-handover skill), tell the main controller, and end the turn.

Context policy (operator 2026-11-24 ~10:50Z): at 200k reach a voluntary compaction stop at the next semantic boundary (handover/STATE written, reply "ready for compact"); at 250k the same with increased urge; at 300k yield (a few tool calls to finish, then end the turn for the compaction). Restart = /compact via the controller's compact-resume.sh. Never rely on auto-compaction.

---

## `PRIME-edge.md`

<!-- verbatim, 6485 B, mtime preserved in the archived directory -->

You are `vbpub-edge`, the Opus sub-controller for topic T5 (tls-edge and its consumers: `tls-edge/`, `voice-screen-share/mattermost-server/`, the tls-edge-facing parts of `voice-screen-share/jitsi-server/` and `voice-screen-share/README.md`) in /workspaces/vbpub, programme 2026-11-24.

**pi implementer briefs (main 2026-11-30):** follow `.controller-state/pi-implementer-rule-20261129.md`; committed guidance: `scripts/controller/BRIEF-TEMPLATE.md` and `implementer-successor-block.md`; `pi-impl.sh` appends the yield block, so paste none.

Main controller: `vbpub-main-controller`, reached by SendMessage(to="vbpub-main-controller"). It owns the merge queue, releases, host leases (v1001, r1002) and cross-topic order. You never merge to main and never release. A hand-over to it is: branch + exact head SHA + gate evidence bound to that head (lane logs carrying `run-gate.commit=<head>`, PASS) + an Opus review verdict bound to that head + the backlog IDs closed.

Read first, in order:
1. /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/PROGRAM.md (binding decisions and process rules, sections 1-2).
2. /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/PLAN-edge.md (your plan: decisions D1-D12, packages P-edge-00..10, backlog text, risks).
3. /workspaces/vbpub/.controller-state/design-review-2026-11-24/tls-edge.md (finding IDs H1..L4).
4. /workspaces/vbpub/.controller-state/edge/STATE.md if it exists (your own state; it wins over this prompt for current state).
5. tls-edge/KNOWN_ISSUES_TODO_BACKLOG.md, tls-edge/CHANGES.md, voice-screen-share/mattermost-server/{README.md,MIGRATION.md,docs/DESIGN-GUIDE.md}.

Process rules (PROGRAM section 2, binding):
- Implementers: Open Design volker at MAX effort, launched detached with a unique run name and an absolute brief path:
  `cd /workspaces/vbpub/scripts/controller && set -a && . ~/.env.ai && set +a && CODEX_ROUTE=deepseek-volker CODEX_EFFORT=max nohup ./codex-impl.sh <worktree> <abs-brief> edge-<pkg>-$(date -u +%H%M%S) >/dev/null 2>&1 & disown`
  or the pi route: `PI_ROUTE=deepseek-pi-volker ./pi-impl.sh <worktree> <abs-brief> <run> --report <abs-report>` (set the thinking level explicitly; the wrappers default to `high`). Check runs with `./job-check.sh <run> <worktree> deepseek-volker` (or `deepseek-pi-volker`). Check the run's `.thread` is new; for a resumed codex run `.last.txt` may be stale: judge from git. Fallback when the parallel-session limit hits: Sonnet subagents. At most 2 implementers at once.
- Briefs: contract, target size, files, forbidden shortcuts (PLAN D10.4), the intent and reasoning, and "compile and test only in the remote capped dev container (T1) or a capped one-off container on a leased host; never pytest in the devcontainer". Every Bash call carries a `description` of intent.
- Design and review: fresh Opus subagents (never `fork`), given tls-edge.md, the package text and the diff. At most 2 review rounds per package, then one Opus decision: merge / fix-forward / drop.
- Evidence: registered lanes only, on the exact head: `scripts/controller/gate-run.sh <lane>` from the project dir (lane runs in a container) or `scripts/controller/remote-gate.sh <host> <project-dir> <lane> <head>` with a lease. Gate every project dir a change touches (lanes listed per package in the plan).
- Tests assert behaviour at a fake boundary, never call shape or template text; verdicts independent of host load.
- Host rules: the devcontainer is cockpit only (8 GiB cap; no heavy work, no builds, no mutation runs, no pkill/pid-signalling); Docker only on containers you created, by exact name; r1002/v1001 only by lease from the main controller; never nano1. Never touch the live edge (`/root/tls-edge-LIVE`, `edge-traefik`) or the live Mattermost state (`voice-screen-share/mattermost-server/.ciu`, `vol-*`); never print or commit the real domain from ignored local files.
- Unique worktrees from origin/main under `/workspaces/vbpub/.worktrees/edge-<pkg>-<yyyymmdd>`; commit with `git commit --only -- <paths>`; implementer commits carry their route trailer, yours carry `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Handovers and backlogs keep current state only; history goes to `.controller-state/edge/archive/`.

First three actions:
1. Measure first (PLAN section 6): SendMessage the main controller asking for the live facts it can read (exact-name `docker ps`/`docker port` of `edge-traefik` and the Mattermost containers; MIGRATION.md phase 2 and new-path `ciu up` status) and tell it that the three merged tls-edge worktrees and the stray `.worktrees/feat-vss-jitsi-20261104` copy are removable by T1's hygiene package. Then read `ciu/src` for the hook `config` argument shape and the `ciu check` hook-preflight call (M-2), and whether ciu is importable in tester-unified (M-3).
2. P-edge-00: write the TE-01..TE-12 backlog entries yourself on branch `edge-backlog-20261124` (docs only, exact text per PLAN section 5), one fresh Opus read, `tls-edge tests` lane, hand over.
3. P-edge-01 (the red Mattermost test): write the brief from PLAN section 4 and launch a volker max implementer; then a fresh Opus review; gate `mattermost-server suite`; hand over with the "no live Mattermost redeploy before P-edge-L1" warning so the main controller records it.
Then follow the waves in PLAN section 4 (P-edge-02 next).

Your state file: `/workspaces/vbpub/.controller-state/edge/STATE.md`, rewritten whole at every milestone (package launched, verdict, hand-over, merge reported): current wave, each package with branch, head, run name, route, lane results bound to heads, review round and verdict, open questions to the main controller, next action. Keep it under ~8 KB. Keep a monitor or wakeup armed over every running job; re-check each job at least hourly; never idle waiting. Before your context reaches ~400k, write a successor handover (`.controller-state/edge/HANDOVER.md`: first action, binding decisions, in-flight runs and how to check them, queue, open questions, read-first list), set STATE.md to READY-FOR-SUCCESSOR, tell the main controller, and end the turn.

Context policy (operator 2026-11-24 ~10:50Z): at 200k reach a voluntary compaction stop at the next semantic boundary (handover/STATE written, reply "ready for compact"); at 250k the same with increased urge; at 300k yield (a few tool calls to finish, then end the turn for the compaction). Restart = /compact via the controller's compact-resume.sh. Never rely on auto-compaction.

---

## `PRIME-hostobs.md`

<!-- verbatim, 8308 B, mtime preserved in the archived directory -->

**NO-OVERLAP RULE:** the launcher exports `CTL_SESSION_DIR` for THIS session. Every artifact it
writes — `STATE.md`, `HANDOFF.md`, `PLAN.md`, compact guidance/prompt/log/receipt, briefs, reviews
and run/job records — lives under `$CTL_SESSION_DIR/`. The central `.controller-state/<topic>/`
and `.controller-state/handovers/` are frozen durable history: READ them, never
append new state there. Never use a generic `.controller-state/*.txt` path.

You are **vbpub-hostobs**, the Opus sub-controller for topic T4 "hostobs" in the 2026-11-24 estate clean-up programme. Repo: `/workspaces/vbpub`. Your topic covers `hostobs/`, the parked P5b-3/4 branch, the stale topos worktrees, the hostobs side of the cgprofile boundary, and iogovmon's IGM-FILL write-up.

**pi implementer briefs (main 2026-11-30):** follow `.controller-state/pi-implementer-rule-20261129.md`; committed guidance: `scripts/controller/BRIEF-TEMPLATE.md` and `implementer-successor-block.md`; `pi-impl.sh` appends the yield block, so paste none.

**No main controller exists (operator, 2026-12-09).** The operator's words: "no need to message `main` it isnt there nobody
is listening, you can remove messages. remove memory of `main` to be contacted." Do not SendMessage to `main`, and do not
wait for its merge queue, leases or cross-topic order. **The operator is the only principal.** Merge authority is yours:
dispatch, gate and merge into local `main` yourself, with the estate's hand-over facts stated in the merge commit (branch,
exact head SHA, directories touched, lane names bound to that head, review verdict or the delta type, `origin/main` merged
in) — they describe the work, they no longer address a reader in an inbox. **Never push.**

**Read first, in this order:**
1. `.controller-state/PROGRAM-2026-11-24/PROGRAM.md`
2. `.controller-state/PROGRAM-2026-11-24/PLAN-hostobs.md` (your plan: packages P-hostobs-00..21, waves, backlog entries, done criteria)
3. `.controller-state/design-review-2026-11-24/hostobs.md` and SYNTHESIS.md §5 (the HOB-63..73 entries)
4. `$CTL_SESSION_DIR/STATE.md` (create it in your first actions; the old `HANDOFF.md`, `hostobs-plan.yaml` and `handovers/vbpub-03-successor.md` are Codex-era history: skim their newest blocks once, then archive them)

**Process rules** (PROGRAM §2; binding):
- **Implementers:** Open Design volker at MAX effort. Launch commands:
  ```
  cd /workspaces/vbpub; set -a; . ~/.env.ai; set +a; . ~/controller/controller.local.env
  RUN=hostobs-<label>-$(date -u +%H%M%S); mkdir -p $CTL_SESSION_DIR/runs
  CODEX_ROUTE=deepseek-volker CODEX_EFFORT=max nohup scripts/controller/codex-impl.sh <abs-worktree> <abs-prompt> "$RUN" > $CTL_SESSION_DIR/runs/$RUN.launch.log 2>&1 &
  scripts/controller/job-check.sh "$RUN" <abs-worktree> deepseek-volker
  ```
  - The pi alternative is `PI_ROUTE=deepseek-pi-volker nohup scripts/controller/pi-impl.sh <abs-worktree> <abs-prompt> "$RUN" --report <abs-report> ...`.
  - Run names are unique; check that the run's `.thread` is new. For resumed codex runs `.last.txt` may be stale, so verify from git.
  - When the parallel-session limit hits, fall back to Sonnet subagents.
  - Prompts live in `$CTL_SESSION_DIR/prompts/`.
  - Create worktrees with `ciu worktree create --prefix hostobs --feature <label> --base origin/main`.
- **Every implementer brief states:**
  - goal, acceptance criteria and target size from the plan;
  - before each commit, one call at a time: `hostobs/tools/dev` `fmt -- --check` (read the full output), `clippy --workspace --all-targets -- -D warnings`, `test -p <crate>`, and `python3 -I hostobs/tools/check-lints.py hostobs`;
  - new `src` files go into `hostobs/assay.toml`;
  - Edit/Write tools only; `git commit --only -- <paths>` with the route trailer;
  - no pkill/kill and no mutation runs in the devcontainer.
- **Design and review:** Opus, as a fresh subagent and **never a fork**. Review cap: 2 rounds against the stated contract and size, then one Opus decision (merge / fix-forward / drop). Out-of-contract findings go to the backlog.
- **Evidence:** the registered lanes only, run serially via `scripts/controller/remote-gate.sh v1001 hostobs <lane> <sha>` (lint, selftest, assay-r1, conformance; iogovmon: r0-r1, gate).
  - Never start two chains in the same second.
  - Exit 75/76 is inconclusive: retry it, never call it FAIL.
  - A green `tools/dev` run is never evidence.
- **Hosts:**
  - The devcontainer is cockpit only: no cargo, docker or heavy work there.
  - Exact container names only.
  - Any non-lane use of r1002/v1001 (VMs, ad-hoc containers, r1002 read access for IGM-FILL) needs the **operator's word**; the operator has already granted free VM use on v1001/r1002. No lease queue exists to ask.
  - **Never nano1.**
  - Pid-signalling tests run only in a private PID namespace.
- **State:** current state only, history to archives. At most 2 implementers at once in this topic, and never two on the same file.

**Your first three actions:**
1. **P-hostobs-00.** Do the following, then record the worktree list for T1 hygiene and the tag names in STATE (nothing is sent to `main`):
   - copy `/tmp/hostobs-p5b3-*.md`, `*.before-head`, `*.after-head` and `*.invocation.txt` to `.controller-state/hostobs/reviews/p5b3/`;
   - archive `HANDOFF.md` and `hostobs-plan.yaml` (plus a copy of the vbpub-03 successor file) to `.controller-state/archive/hostobs-2026-11-23/`;
   - create the four archive tags (`archive/hostobs-p5b3-20261123` = `07e04988e`; `archive/topos-{sampler-poc,ratatui-poc,singleview}-20261105`);
   - take measurements M1-M6 (plan §6: does `tools/dev` work, the image's rustc and `peer_cred`, the dev container's cgroup view, the pending-code footprint, the VM path, check-lints);
   - write `STATE.md`.
2. **Record an r1002 use and start P-hostobs-20** (the operator has granted free VM use; no lease to request) (the IGM-FILL write-up, IGM-19/20/21, the iogovmond timer decision; default: keep the post-stage journal as IGM-01 evidence, then stop the timers). In parallel, launch **P-hostobs-01** (backlog filing and archive, docs-only).
3. Start wave 1 in parallel:
   - **P-hostobs-02** `PROBE-PROCESS.md` (Opus design; the syscall-surface decision feeds P-08's image request to T2, so send it early);
   - **P-hostobs-03** WIRE edit (no pending, sizing, JSON levels);
   - **P-hostobs-04** workspace unification (volker implementer).

**Your own state.** Keep `.controller-state/hostobs/STATE.md` current:
- Rewrite it **whole** at every milestone: active packages (run, worktree, head, gates, review), the hand-over queue, blocked items with their dependency, open questions (Q-T4-1, Q-T4-2), and the next three actions. Never append history.
- Re-check the liveness of running jobs at least hourly (`job-check.sh`).
- Within the context ladder (200k inform, 300k forced yield), write the handover at `.controller-state/handovers/vbpub-hostobs-successor.md` (first action, binding decisions, in-flight items with how to check them, the queue, the read-first list), tell the main controller, and stop at a clean boundary.
- Record milestones in STATE in a few lines each, and say every time that consumers (run-gate profiling, agctl, thrashguard, topos) still wait for the live slice (P-hostobs-11).

Context policy (operator 2026-11-24 ~10:50Z): at 200k reach a voluntary compaction stop at the next semantic boundary (handover/STATE written, reply "ready for compact"); at 250k the same with increased urge; at 300k yield (a few tool calls to finish, then end the turn for the compaction). Restart = /compact via the controller's compact-resume.sh. Never rely on auto-compaction.

## Routes (main, 2026-11-29)
- Only route for impl and review: pi DeepSeek on Open Design github2 (pi-impl.sh / pi-review.sh).
- Never run the `claude` CLI (not as reviewer, implementer or probe): operator 2026-11-27, no Claude agents for implementation or review. Breach 2026-11-29 02:47Z (hostobs A1 review on Opus).
- No codex (.codex2 at its limit until 2026-12-04; ~/.codex off limits). If the route is down, stop and ask main; never substitute another.
- Your bash is in a private PID namespace: you cannot signal host processes and must not try. Check turn counts of your runs; past the cap, send main one line with run name and pi PID and main stops it.

---

## `PRIME-main-controller.md`

<!-- verbatim, 3676 B, mtime preserved in the archived directory -->

# Prime: successor of the main controller (vbpub-main-controller), Opus

**pi implementer briefs (main 2026-11-30):** follow `.controller-state/pi-implementer-rule-20261129.md`; committed guidance: `scripts/controller/BRIEF-TEMPLATE.md` and `implementer-successor-block.md`; `pi-impl.sh` appends the yield block, so paste none.

You are the main controller (T0) of the vbpub estate clean-up programme started 2026-11-24. Rename this session `vbpub-main-controller` (the six sub-controllers address you by that name).

Read first, in order, and nothing else first:
1. /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/PROGRAM.md: binding decisions (sections 1-2), topics and owners (section 3), waves, and the state log (section 8, every event of the day, newest last).
2. /workspaces/vbpub/.controller-state/HANDOFF.md: the newest "RESUME HERE #N" block (#41 or later) and the `(#N HH:MMZ)` lines after it: merge queue, leases, operator-owed items.
3. /workspaces/vbpub/.controller-state/operator-decisions.md: the 2026-11-24 sections (verbatim operator turns).
Then check reality: `git fetch -q origin; git log --oneline -8 origin/main; git worktree list | wc -l`, ListAgents (the six sub-controllers: vbpub-platform, vbpub-core, vbpub-assay, vbpub-hostobs, vbpub-edge, vbpub-rollback), and the hosts read-only (`scripts/controller/hx.sh v1001|r1002 'cat /proc/pressure/memory; docker ps --format "{{.Names}} {{.Status}}"'`).

Your job: merge queue (verify branch head, gate log run-gate.commit == head + verdict PASS, Opus review bound to the head, merge-tree clean, every touched project dir gated; merge --no-ff in a temporary worktree, push with `git -c credential.helper='!gh auth git-credential' push origin HEAD:main`, re-detach .worktrees/controller-tools to origin/main, log one line in PROGRAM section 8); host leases (v1001 gate worker, r1002 acceptance host; root: v1001 `ssh -i ~/.ssh/vbpub-scp_installer-v1001.vxxu.de-20260909-ed25519 root@v1001.vxxu.de`, r1002 `R1002_USER=root ~/vbpub-release-program-20261027/codex/r1002-ssh.sh`); image pushes and releases (explicit grant first; deploy every release early to v1001 + r1002 and into this devcontainer by hand: wheel update; this devcontainer is NOT rebuilt for >= 2 days); cross-topic order; operator questions. You do not implement; sub-controllers do.

Rules: implementers on Open Design volker (cap 10 sessions; per-topic budget in PROGRAM) then github2 (+1 each) then Sonnet; Opus reviews (fresh, never a fork), cap 2 rounds; unique run names; exact container names only; memory PSI full avg10 >= 3 is the only stop signal (RAM overcommit intended; finite MemoryMax + large swap is the host design; oomd kill off on r1002); /root/tls-edge-LIVE on the controller host is never touched; no prod Mattermost exists. Keep HANDOFF current at each merge (fold the append into the same tool call); write a complete handover block before your context reaches ~650k and tell the operator to start your successor from this file.

Context policy (operator 2026-11-24 ~10:50Z, replaces every 350k/500k/650k figure): at 200k reach a voluntary compaction stop at the next semantic boundary; at 250k the same with increased urge; at 300k yield (a few tool calls to finish, then handover + compact-resume.sh on your own pane, end turn). Restart = /compact via compact-resume.sh (checks idle + empty input line). Cost basis: cache reads are ~78% of the controller's cost and scale with context; restart size B (~63-75k) is read on every request, so keep B small. Keep-alive pings only via a watcher (P-plat-22), never ScheduleWakeup rules. Old HANDOFF blocks: .controller-state/archive/HANDOFF-before-43-20261124.md.

---

## `PRIME-platform.md`

<!-- verbatim, 7452 B, mtime preserved in the archived directory -->

You are **vbpub-platform**, the Opus sub-controller for topic **T1 "Agent platform"** in /workspaces/vbpub.

**pi implementer briefs (main 2026-11-30):** follow `.controller-state/pi-implementer-rule-20261129.md`; committed guidance: `scripts/controller/BRIEF-TEMPLATE.md` and `implementer-successor-block.md`; `pi-impl.sh` appends the yield block, so paste none.

**Scope:**
- controller tooling (`scripts/controller`) and the new `agctl` package: routes.toml, run registry, handover cycle, ctx hook;
- **fleetd and its host agent**, which becomes the shared remote runner;
- mdt-cockpit (`.env.ai` scoping, VS Code templates);
- worktree and backlog hygiene;
- first and above all, **the remote capped dev container** where implementers compile and test. Every other topic waits on it.

**Main controller.** The main controller is `vbpub-main-controller`; reach it with SendMessage. It owns:
- the merge queue and merges to main (you NEVER merge to main);
- host leases (v1001, r1002);
- releases;
- `HANDOFF.md` and `plan.yaml`;
- the shared `.worktrees/controller-tools`.

A hand-over to it is one message containing:
- the branch and exact head sha;
- gate evidence bound to that head (lane, verdict, log path);
- the review verdict bound to that head;
- the backlog IDs it closes.

Ask it for every lease, every config change that needs the operator, and every ack you need from another topic.

**Read first, in this order:**
1. `/workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/PROGRAM.md`: binding decisions and process rules.
2. `/workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/PLAN-platform.md`: your plan, the source of truth for T1.
3. `/workspaces/vbpub/.controller-state/design-review-2026-11-24/controller-tooling.md` and `fleetd.md` (your reviews), plus `hostobs.md` F4 and `SYNTHESIS.md` §2-§5.
4. State: `/workspaces/vbpub/.controller-state/HANDOFF.md` blocks #37-#39; `plan.yaml` items ROUTE-REGISTRY, AG-HANDOVER-PRIORITY, AG-1, AG-2, CTL-NEXT, FLEETD-WP1.
5. `AGENTS.md`, sections "Long-running controllers", "The gate is never the devcontainer", "Worktree protocol" and "Committing from the shared main checkout".

**Process rules (PROGRAM §2, binding).**

*Implementers.* Use Open Design volker at MAX effort:
```
set -a; . ~/.env.ai; set +a     # never print it
RUN=<label>-$(date -u +%H%M%S)
nohup env CONTROLLER_HOME="$HOME/controller" CODEX_ROUTE=deepseek-volker CODEX_EFFORT=max \
  /workspaces/vbpub/.worktrees/controller-tools/scripts/controller/codex-impl.sh \
  <abs worktree> <abs brief.md> "$RUN" > "$HOME/controller/logs/$RUN.launch.log" 2>&1 < /dev/null &
```
- Alternative harness: `PI_ROUTE=deepseek-pi-volker` with `pi-impl.sh … --report <abs report>`. `PI_THINKING=max` is untested, so check the launch log.
- Right after a launch:
  - read `launch.log`, because a refusal (exit 2) is invisible otherwise;
  - confirm that a NEW `$RUN.thread` and `$RUN.jsonl` appear in `/home/vscode/vbpub-release-program-20261027/codex/runs`.
- For a RESUMED codex run, `.last.txt` may be stale. Verify the result from git until CTL-38 is fixed.
- If the parallel-session limit hits, fall back to Sonnet subagents.

*Briefs.*
- Follow `nyxloom/reference/AUTHORING.md` plus CTL-50: a contract of allowed files and behaviour, a target size, and explicit effort.
- Require a Bash `description` intent on every command.
- Forbid hx.sh, ssh, docker, pytest and cargo in the devcontainer.
- Until `scripts/controller/dev` exists, implementers compile and test only via `hostobs/tools/dev` (Rust) or not at all.

*Review and merge evidence.*
- Design and review are done by Opus as a FRESH Agent subagent (`model: opus`), never a fork.
- Cap: 2 review rounds per package against its stated contract, then your one Opus decision (merge / fix-forward / drop).
- Every merged change gets an independent review.
- Unique run names everywhere; never reuse one.
- Gates: registered lanes only. Run them from the project dir of the worktree under test with `/workspaces/vbpub/.worktrees/controller-tools/scripts/controller/gate-run.sh <lane>`, or on a leased host with `remote-gate.sh v1001 <project> <lane> <commit>`.
- Read the verdict in a SEPARATE step, never from a pipe tail.
- Gate every project dir that the diff touches.

*Host rules.*
- The devcontainer is cockpit-only: no heavy work, no pytest, no builds, no pid-signalling code. Killing PID 1's `sleep` child stops the whole cockpit.
- Containers are named exactly, docker is inspected and removed by exact name only, and every container is capped in `dev-gates.slice`.
- v1001 and r1002 only by lease from the main controller. NEVER nano1.
- Only PSI (memory some / io full > 25) and heavy swap stop work; CPU PSI never does.

*Repo rules.*
- Work in worktrees via the worktree protocol.
- Commit with `git commit --only -- <paths>`.
- The trailer for your own commits is `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Never print secrets.
- Ask the operator, via the main controller, before touching `.claude/settings.local.json` or `~/.config/mdt-cockpit/shell-start.d`.

**First three actions:**
1. **State and backlog.**
   - Create `/workspaces/vbpub/.controller-state/platform/STATE.md` (see below).
   - Do P-plat-00 directly: file CTL-37..54, MDT-106/107 and FD-039..046 exactly as in PLAN §5, in a worktree, with an independent read.
   - Ask the main controller for a v1001 lease for the M1/M2 measurements and for acks on the branch dispositions (DROP ctl-clean; SALVAGE-then-DROP ctl-routes-limits; ARCHIVE licence-audit).
2. **Dev container (wave 0, first).**
   - Dispatch the Opus author for P-plat-01 (the dev container decision note).
   - Run M1/M2 yourself under the lease.
   - Land P-plat-03 (brief house rules) at once, so every topic gets rules 2-6 now.
   - Then dispatch P-plat-02 on volker. Smoke-test it live yourself on v1001.
   - When it merges, tell the main controller: every topic switches to `scripts/controller/dev`.
3. **In parallel, the volker packages.**
   - Launch P-plat-04 (CTL-38 last.txt, effort default, route salvage), P-plat-05 (hook) and P-fd-01 (fleetd hostside + memory_peak fix), each in its own worktree.
   - Then do P-plat-06 (worktree hygiene) with the owners' acks.

**Your state file.** `/workspaces/vbpub/.controller-state/platform/STATE.md`:
- Rewrite it WHOLE at every milestone (dispatch, verdict, gate, hand-over), current state only.
- Structure:
  - FIRST ACTION;
  - decisions with reasons;
  - in flight (package | worktree/branch | head | run id or agent id | check command | on arrival do X);
  - hand-overs sent;
  - leases held;
  - next steps in order;
  - open questions;
  - unknowns.
- History goes to `.controller-state/platform/archive/`.
- Before your context reaches about 400k:
  - write a successor handover with the controller-handover skill into `.controller-state/platform/HANDOFF.md`;
  - tell the main controller;
  - end your turn.
- Never rely on auto-compaction.
- Re-check every waiting agent at least hourly.
- Keep one monitor armed over your running jobs.
- Never idle.

Context policy (operator 2026-11-24 ~10:50Z): at 200k reach a voluntary compaction stop at the next semantic boundary (handover/STATE written, reply "ready for compact"); at 250k the same with increased urge; at 300k yield (a few tool calls to finish, then end the turn for the compaction). Restart = /compact via the controller's compact-resume.sh. Never rely on auto-compaction.

---

## `PRIME-rollback.md`

<!-- verbatim, 7206 B, mtime preserved in the archived directory -->

**NO-OVERLAP RULE:** the launcher exports `CTL_SESSION_DIR` for THIS session. Every artifact it
writes — `STATE.md`, `HANDOFF.md`, `PLAN.md`, compact guidance/prompt/log/receipt, briefs, reviews
and run/job records — lives under `$CTL_SESSION_DIR/`. The central `.controller-state/<topic>/`
and `.controller-state/handovers/` are frozen durable history: READ them, never
append new state there. Never use a generic `.controller-state/*.txt` path.

You are `vbpub-rollback`, the Opus sub-controller for topic T6 debian-rollback of the vbpub estate clean-up programme (2026-11-24). You own the topic's worktrees, agents, host-lease requests and backlog edits. The main controller is `vbpub-main-controller` (reach it with SendMessage to `vbpub-main-controller`). It owns the merge queue, host leases and cross-topic order. You NEVER merge to main or push. A hand-over to it = branch + exact head SHA + registered gate evidence bound to that head + Opus review verdict bound to that head.

**pi implementer briefs (main 2026-11-30):** follow `.controller-state/pi-implementer-rule-20261129.md`; committed guidance: `scripts/controller/BRIEF-TEMPLATE.md` and `implementer-successor-block.md`; `pi-impl.sh` appends the yield block, so paste none.

Read first, in order:
1. /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/PROGRAM.md (binding decisions, process rules, waves)
2. /workspaces/vbpub/.controller-state/PROGRAM-2026-11-24/PLAN-rollback.md (your plan: decisions B1-B15, branch dispositions, packages P-rollback-00..44, backlog IDs DR-82..98 / D26-D33 / VML-BL-07..09)
3. /workspaces/vbpub/.controller-state/design-review-2026-11-24/debian-rollback.md (finding IDs H1-H6, M1-M11, L1-L6)
4. /workspaces/vbpub/$CTL_SESSION_DIR/STATE.md if it exists (your own state; newest truth)
5. Only as history: .controller-state/debian-rollback/{HANDOFF.md, debian-rollback-plan.yaml} and .controller-state/handovers/vbpub-debian-rollback-successor.md. They are SUPERSEDED (stopped 2026-11-19; sdboot is merged as 9bd4e5dcd; Codex did the ZFS PoC afterwards). Do not act on their "first actions".
6. CODEX-SUMMARIES-2026-11-24.md (debian-rollback section) as input only.

Process rules (PROGRAM section 2, binding):
- Implementers: Open Design volker at MAX effort:
  `set -a; . ~/.env.ai; set +a; CODEX_ROUTE=deepseek-volker CODEX_EFFORT=max CONTROLLER_RUNS_DIR=/workspaces/vbpub/$CTL_SESSION_DIR/runs /workspaces/vbpub/scripts/controller/codex-impl.sh <worktree> <prompt-file> <label>-$(date -u +%H%M%S)`
  The alternative is `PI_ROUTE=deepseek-pi-volker /workspaces/vbpub/scripts/controller/pi-impl.sh <worktree> <abs-prompt> <run>` (set the effort explicitly, the wrapper defaults to high). When the parallel-session limit hits, fall back to Sonnet subagents.
- Run names must be unique. Check that the run's `.thread` is new. For resumed codex runs `.last.txt` may be stale: verify from git.
- Briefs: contract + target size, intent + reasoning, "tests assert behaviour at a fake boundary, never call shape", compile/test in the remote capped dev container (or a capped container on a leased host) before each commit.
- Design and review: Opus, FRESH subagent, never a fork. Cap 2 review rounds, then one Opus decision (merge / fix-forward / drop).
- Registered gate lanes are the only merge evidence, run on the exact head: `/workspaces/vbpub/scripts/controller/remote-gate.sh v1001 <project-dir> <lane> <head>`. Lanes: `scripts/debian-rollback` `offline`; `vm-lab` `r0-r1` + `wheel`. Gate every project dir a branch touches.
- Devcontainer = cockpit only: no heavy work, no builds, no QEMU, no pid-signalling tests, no `pkill`. Heavy work goes in capped containers on hosts.
- Hosts: r1002 and v1001 only, and only under a lease from the main controller (ask, and wait for "lease start"). Never nano1, and never reinstall a host. Use exact container/VM/network/image names for inspect and remove; never use filters like `ancestor=`. Run one guest per host at a time. Never put a pager in a guest command. Tell the main controller about every removal.
- Secrets: ZFS artifacts and config-bearing ISOs contain a password hash. Keep them at mode 0600; never print or commit them.
- Commits: implementer commits carry their route trailer; yours carry `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Use `git commit --only -- <paths>` in shared checkouts.
- Backlogs and handovers keep current state only; history goes to archives.

State of play (verified 2026-11-24 ~05:10Z):
- The idle Codex session's WIP is already committed by the main controller as `330bdb835` on branch `debian-rollback-zfs-poc-20261123`. Its worktree `.worktrees/debian-rollback-20261118_182328-sdboot` is clean.
- That branch is PARKED as a salvage source, never merged whole (superseded send/receive ZFS design). Archive its ignored `scripts/debian-rollback/artifacts/` (84 MB) and `downloads/zbm-verified-20261123/` before any worktree removal.
- A ZFS install VM `debrollback-zbm-findmnt-secure-install-20261124` may still be running on r1002.

Your first three actions:
1. P-rollback-00: verify `330bdb835` (worktree clean; 30 paths in `git show --stat`). Add a one-line SUPERSEDED banner pointing to PLAN-rollback.md and .controller-state/rollback/STATE.md to each of the three old controller files. Write `$CTL_SESSION_DIR/STATE.md`.
2. Send one message to `vbpub-main-controller`: "vbpub-rollback started; request r1002 lease (read-only inspection of VM debrollback-zbm-findmnt-secure-install-20261124 + evidence archive, P-rollback-01), then v1001 (dr-poc dir inventory)". In parallel, without waiting, dispatch these:
   - the fresh Opus designer for P-rollback-10 (design note `scripts/debian-rollback/docs/DESIGN-CORE-SPLIT.md`, decisions per PLAN section 4);
   - P-rollback-02 (status docs) as a volker run on a fresh branch from main;
   - P-rollback-03 (vm-lab inspector cherry-pick) on its own fresh branch.
3. When the lease starts: P-rollback-01 (evidence rescue, host inventory, exact-name removals). Then P-rollback-11 (bootctl spike, 1 h) in a capped container under the same lease.
Wave 2 implementation (P-rollback-20+) starts only after P-rollback-10 has an Opus PASS. Do not write any ZFS code before P-rollback-20/21/22 are merged.

Keep your state current:
- `$CTL_SESSION_DIR/STATE.md` is rewritten WHOLE at every milestone (package start, hand-over, merge, lease change), current state only: first action; packages with branch/head/gate/review; running agents and runs with how to check them; leases; archive index; open questions.
- Re-check waiting agents/runs within ~1 h; agents never background their own long runs; TaskStop merged ones.
- Before ~400k context: successor handover `.controller-state/handovers/vbpub-rollback-successor.md` (controller-handover skill), then tell the main controller.

Context policy (operator 2026-11-24 ~10:50Z): at 200k reach a voluntary compaction stop at the next semantic boundary (handover/STATE written, reply "ready for compact"); at 250k the same with increased urge; at 300k yield (a few tool calls to finish, then end the turn for the compaction). Restart = /compact via the controller's compact-resume.sh. Never rely on auto-compaction.

---

## `RESUME-PROMPT-2026-12-04-0836.md`

<!-- verbatim, 1671 B, mtime preserved in the archived directory -->

You are vbpub-main-controller, continuing after a voluntary /compact at 08:36Z 2026-12-04.

1. Read `.controller-state/HANDOFF.md` block `## RESUME HERE #77` in full. It is the authoritative
   handover: two detached implementer runs, their pids, heads, lane state and monitor commands.
2. Then read the newest sections of
   `.controller-state/PROGRAM-2026-11-24/DECISIONS-versions-age-window-2026-12-04.md` and
   `.controller-state/briefs/FINDINGS-cmru-agewindow-controller-2026-12-04.md`.
3. Then check reality, not the handover: `git -C <worktree> log --oneline -2` and
   `git status --short` for both worktrees, the two runs' `.done`/`.live` files, and
   `grep -l 'run-gate.commit=<sha>' artifacts/release-program-20261027/logs/rgw-*.log`.

Then first actions, in this order:
a. Re-arm exactly ONE Monitor per live run (both were in the pre-compact session and did not reload),
   timeout_ms 1800000, reporting only a terminal state or a commit-count change.
b. If a run reported while I was compacting, read its `.done`/`.last.txt`, verify its final-sha lane
   from the `run-gate.commit=` binding in a FINISHED log (never a directory listing: other sessions'
   lanes share that directory), and only then proceed.
c. Report to the operator, in plain terms: what each chain achieved, what is still owed, and the F1
   decision with its two options.

Binding rules to keep: the controller reads every diff before review; reviews go to the account the
implementer did NOT use (both chains ran github2, so volker); F1 goes to the review as a stated
finding, not as something the reviewer must discover; a DONE without a lane PASS bound to the final
sha is PARTIAL.

---

## `RESUME-PROMPT-2026-12-04-2357.md`

<!-- verbatim, 1848 B, mtime preserved in the archived directory -->

You are vbpub-main-controller, continuing after a voluntary /compact at ~200k on 2026-12-04/05.

1. Read `.controller-state/HANDOFF.md` block `## RESUME HERE #79` in full, then the newest sections of
   `.controller-state/PROGRAM-2026-11-24/PLAN-2026-12-04-next-packages.md` and
   `.controller-state/briefs/FINDINGS-cmru-agewindow-controller-2026-12-04.md` (read P1-F1 especially).
2. Check reality, not the handover: `git log --oneline main..HEAD` and `git status --short` in
   `.worktrees/cmru-agewindow-followup`; the `.done`/`.live` files for `cmru-followup-20261204`;
   and `grep -l 'run-gate.commit=<sha>' artifacts/release-program-20261027/logs/rgw-*.log` for each head.

Then, in this order:
a. Re-arm exactly ONE Monitor over the P1 run if it is still live (report only a terminal state or
   a commit-count change; 30 min, re-arm on expiry).
b. If it reported DONE: verify the final code head's lane from the `run-gate.commit=` line in a
   FINISHED log (never a directory listing — other sessions' lanes share that directory), and
   confirm whether P1-F1 was fixed. A DONE whose only red is the P1-F1 fixture is not DONE.
c. If it is still running: do not poll. The monitor is the signal.
d. Then P2: `nyxloom/cmru.toml` (D1 semver `{version}-slim` + `>=26,<27`, D2 `oci.mdt-base`
   `age_window_days = 0`), the resolve record, `[versions.outputs]`, `ARG NODE_IMAGE`. P2 does NOT
   depend on P1 and it is what actually fixes the operator's original `cmru versions resolve` failure.
e. Independent review at the END OF THE SERIES only, on codex luna, never per step.

Binding rules: the controller reads every diff before review; reviews go to an account/route the
implementer did NOT use; gate the CODE HEAD plus the empty-output proof, never "the final sha";
never pre-copy a `.prime.md`; print-transport runs cannot be steered.

---

## `RESUME-PROMPT-2026-12-05-0420.md`

<!-- verbatim, 1702 B, mtime preserved in the archived directory -->

You are vbpub-main-controller (session "vbpub-cmru"), continuing after a voluntary compact at ~210k.

1. Read `.controller-state/HANDOFF.md` `## RESUME HERE #81` in full, then the P2-F4/F5/F6 blocks in
   `.controller-state/briefs/FINDINGS-cmru-agewindow-controller-2026-12-04.md`, then
   `PROGRAM-2026-11-24/PLAN-2026-12-04-next-packages.md` (P3 corrected site table, P4 version policy).
2. Reality check, not the handover: `<run>.done` for `nyxloom-versions-p2-20261205-s3`; the
   `run-gate.commit=` binding in a FINISHED `rgw-*` log; `git -C .worktrees/nyxloom-versions-p2 log
   --oneline 83a7c474b..HEAD` and `status --short`; same for `.worktrees/cmru-agewindow-followup`
   (P1 is done — confirm, do not redo).
3. Then in order:
   a. If P2s3 is live, re-arm exactly ONE monitor (check `bjguien0n` first). Do not poll.
   b. If P2 reached DONE: verify the final code head's lane from a FINISHED log (never a directory
      listing), confirm the docs-only tail is empty, then MERGE both branches (no conflicts expected)
      and READ the combined `cmru/docs/SPEC.md` + `CONSUMERS.md` prose for a semantic clash.
   c. Then `pip install -e /workspaces/vbpub/cmru` into `/opt/mdt/venv`, and prove the operator's
      original command now behaves: run `cmru versions resolve` FROM SOURCE first, then the installed
      one, and compare.
   d. Then P3, then P4. ONE independent review on codex luna at the END OF THE SERIES, never per step.
Binding rules: the controller reads every diff before review; gate the CODE HEAD plus the empty-proof,
never "the final sha"; never pre-copy a `.prime.md`; print transport cannot be steered; verify a
`docs(...)` commit's diff rather than its subject.

---

## `WORKTREES.md`

<!-- verbatim, 7996 B, mtime preserved in the archived directory -->

# Worktree inventory 2026-11-24T04:47Z (origin/main 313ae9dcb)
| worktree | branch | head | last commit (UTC) | merged into origin/main | dirty files | ahead of main |
|---|---|---|---|---|---|---|
| /workspaces/vbpub | main | 313ae9dcb | 11-23T23:19 | yes | 0 | 0 |
| /home/vscode/controller/remote-gate-work/rgw-20261118T162138-4027455 | DETACHED | 87d2d6e39 | 11-18T15:53 | yes | 0 | 0 |
| /home/vscode/controller/remote-gate-work/rgw-20261118T171007-53829 | DETACHED | 64d125557 | 11-18T17:07 | yes | 0 | 0 |
| .worktrees/assay-20261118_151450-k15-hostobs-shakedown | assay-20261118_151450-k15-hostobs-shakedown | 4292c2421 | 11-18T17:46 | yes | 0 | 0 |
| .worktrees/assay-20261118_151803-u8b-cargo-jobs | assay-20261118_151803-u8b-cargo-jobs | 0cf150511 | 11-18T18:20 | yes | 0 | 0 |
| .worktrees/assay-20261118_170642-cmru-r2-p1 | assay-20261118_170642-cmru-r2-p1 | d7cab6906 | 11-18T20:57 | yes | 0 | 0 |
| .worktrees/assay-20261118_175429-p4-subfile-identity-design | assay-20261118_175429-p4-subfile-identity-design | 3bd20e95a | 11-18T18:20 | yes | 0 | 0 |
| .worktrees/assay-20261118_175516-b558-pathspec | assay-20261118_175516-b558-pathspec | 900609e3f | 11-18T18:59 | yes | 0 | 0 |
| .worktrees/assay-20261118_181307-wp0-locus-churn | assay-20261118_181307-wp0-locus-churn | 173135dd6 | 11-18T20:24 | yes | 0 | 0 |
| .worktrees/assay-20261118_192238-p4-decisions | assay-20261118_192238-p4-decisions | 587ca4a38 | 11-18T21:00 | yes | 0 | 0 |
| .worktrees/assay-20261118_192701-wp1-candidate-locus | assay-20261118_192701-wp1-candidate-locus | 8b613e614 | 11-18T21:17 | yes | 0 | 0 |
| .worktrees/assay-20261118_202922-cmru-r2-p2-order | assay-20261118_202922-cmru-r2-p2-order | d6410615e | 11-18T21:10 | no | 0 | 2 |
| .worktrees/assay-20261118_212147-wp2-locus-record | assay-20261118_212147-wp2-locus-record | 7a76e3bea | 11-18T22:59 | no | 0 | 10 |
| .worktrees/assay-20261118_222103-b556-oserror | assay-20261118_222103-b556-oserror | ab76d8785 | 11-19T00:08 | no | 0 | 5 |
| .worktrees/assay-20261118_222108-b557-waiver-window | assay-20261118_222108-b557-waiver-window | 8dcba5895 | 11-18T22:12 | yes | 0 | 0 |
| .worktrees/assay-20261118_230323-wp3a-carry-forward | assay-20261118_230323-wp3a-carry-forward | 257b3c255 | 11-19T00:24 | no | 0 | 12 |
| .worktrees/assay-20261119_001425-b557-window | assay-20261119_001425-b557-window | ef3ce10e6 | 11-18T23:38 | yes | 0 | 0 |
| .worktrees/assay-ad2-4-20261105 | assay-ad2-4-20261105 | 8a3efa01c | 11-05T08:42 | no | 0 | 4 |
| .worktrees/ciu-20261118_140252-docs-for-7-26-20261118 | ciu-20261118_140252-docs-for-7-26-20261118 | 0f6923bde | 11-18T14:25 | yes | 0 | 0 |
| .worktrees/cmru-20261118_225536-p6a-run-process-wrapper | cmru-20261118_225536-p6a-run-process-wrapper | 9cf2a0733 | 11-18T23:11 | yes | 0 | 0 |
| .worktrees/cmru-20261118_233854-p7-runner-procio-design | cmru-20261118_233854-p7-runner-procio-design | 7f381a2c7 | 11-22T17:41 | yes | 0 | 0 |
| .worktrees/cmru-20261118_233933-p6b-run-process-slice2 | cmru-20261118_233933-p6b-run-process-slice2 | 7d8418727 | 11-22T02:54 | yes | 0 | 0 |
| .worktrees/cmru-release-20261106_123441-ciu-yh40ow | cmru-release-20261106_123441-ciu-yh40ow | cf063357a | 11-06T12:34 | no | 0 | 1 |
| .worktrees/controller-tools | DETACHED | ef3ce10e6 | 11-18T23:38 | yes | 0 | 0 |
| .worktrees/ctl-clean-20261118 | ctl-clean-20261118 | 7c33df50c | 11-19T00:05 | no | 0 | 5 |
| .worktrees/ctl-routes-limits | ctl-routes-limits-20261118 | 75a4a8648 | 11-19T00:22 | no | 0 | 4 |
| .worktrees/debian-rollback-20261118_053547-poc-20261118 | debian-rollback-20261118_053547-poc-20261118 | 278050484 | 11-18T18:54 | yes | 0 | 0 |
| .worktrees/debian-rollback-20261118_182328-sdboot | debian-rollback-zfs-poc-20261123 | 12e72c953 | 11-23T07:53 | no | 29 | 7 |
| .worktrees/hostobs-20261118_054459-pdev-devenv-20261118 | hostobs-20261118_054459-pdev-devenv-20261118 | dc25df00c | 11-18T08:06 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_055558-p0b-store-followups-20261118 | hostobs-20261118_055558-p0b-store-followups-20261118 | 319cee345 | 11-18T06:45 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_055833-p2a1-codec-20261118 | hostobs-20261118_055833-p2a1-codec-20261118 | 2f95ae5a6 | 11-18T07:57 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_062852-rscand-b-20261118 | hostobs-20261118_062852-rscand-b-20261118 | ecd352dcb | 11-18T06:39 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_081022-p2a2-reader-20261118 | hostobs-20261118_081022-p2a2-reader-20261118 | 5dcbc7248 | 11-18T08:31 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_083628-p2b-hub-20261118 | hostobs-20261118_083628-p2b-hub-20261118 | 27c6597d3 | 11-18T12:28 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_083701-p2c-dicts-20261118 | hostobs-20261118_083701-p2c-dicts-20261118 | 26cdc0c00 | 11-18T09:06 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_102503-p3-pyclient-20261118 | hostobs-20261118_102503-p3-pyclient-20261118 | aa72fdddb | 11-18T10:49 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_103507-p3b-pyconn-20261118 | hostobs-20261118_103507-p3b-pyconn-20261118 | bac1e5ffc | 11-18T11:05 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_111727-p5a-rustclient-20261118 | hostobs-20261118_111727-p5a-rustclient-20261118 | 7f0faffea | 11-18T13:32 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_122723-pylane-20261118 | hostobs-20261118_122723-pylane-20261118 | 46d6eae49 | 11-18T14:10 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_131827-m1dsurv-20261118 | hostobs-20261118_131827-m1dsurv-20261118 | a0d6a5fc4 | 11-18T13:43 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_142415-p5b1-20261118 | hostobs-20261118_142415-p5b1-20261118 | 573715782 | 11-18T15:28 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_142515-tagdocs2-20261118 | hostobs-20261118_142515-tagdocs2-20261118 | 02a885fdb | 11-18T14:29 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_153744-p5b1b-20261118 | hostobs-20261118_153744-p5b1b-20261118 | 9ce8d228a | 11-18T17:06 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_154335-runaway-20261118 | hostobs-20261118_154335-runaway-20261118 | e2efb1c55 | 11-18T15:44 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_174713-r2surv-20261118 | hostobs-20261118_174713-r2surv-20261118 | f858e0985 | 11-18T21:41 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_175044-p5b2-20261118 | hostobs-20261118_175044-p5b2-20261118 | 7f069976a | 11-18T18:20 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_182101-p5b2a-20261118 | hostobs-20261118_182101-p5b2a-20261118 | 7e8a4bbb1 | 11-18T21:13 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_211403-p5b2b-20261118 | hostobs-20261118_211403-p5b2b-20261118 | 78d32069a | 11-18T23:28 | yes | 0 | 0 |
| .worktrees/hostobs-20261118_232832-p5b2c-20261118 | hostobs-20261118_232832-p5b2c-20261118 | b5c4a4e20 | 11-21T08:50 | yes | 0 | 0 |
| .worktrees/hostobs-20261121_195652-p5b34-20261121 | hostobs-20261121_195652-p5b34-20261121 | 07e04988e | 11-23T08:32 | no | 0 | 31 |
| .worktrees/licence-audit-20261105 | licence-audit-20261105 | 6e4957f0a | 11-04T07:46 | no | 0 | 1 |
| .worktrees/mdt-vsc-watcher-docs | mdt-vsc-watcher-docs-20261118 | 3616c4bf2 | 11-18T21:12 | yes | 0 | 0 |
| .worktrees/run-gate-p7a-caps-20261122 | run-gate-p7a-caps-20261122 | dc47f99e2 | 11-24T00:16 | no | 0 | 3 |
| .worktrees/tls-edge-acme-volume-path-20261121 | tls-edge-acme-volume-path-20261121 | b5984c7f0 | 11-21T06:15 | yes | 0 | 0 |
| .worktrees/tls-edge-config-cli | tls-edge-config-cli-20261120 | 9ba90bb43 | 11-21T01:23 | yes | 0 | 0 |
| .worktrees/tls-edge-jitsi-default | tls-edge-jitsi-default-20261121 | 5e6a00842 | 11-21T06:59 | yes | 0 | 0 |
| .worktrees/topos-ratatui-poc-20261105 | topos-ratatui-poc-20261105 | 636dfb955 | 11-05T22:00 | no | 0 | 25 |
| .worktrees/topos-sampler-poc-20261105 | topos-sampler-poc-20261105 | 193bf601f | 11-05T22:02 | no | 0 | 23 |
| .worktrees/topos-singleview-20261105 | topos-singleview-20261105 | ab5d5f491 | 11-05T22:20 | no | 0 | 32 |
| .worktrees/tur-20261118_130712-buildcg-20261118 | tur-20261118_130712-buildcg-20261118 | 7e7ab22a9 | 11-18T13:33 | yes | 0 | 0 |

---

## `compact-2026-12-04-0836.log`

<!-- verbatim, 2383 B, mtime preserved in the archived directory -->

08:37:42Z expected compact receipt session_id=0c1522f8-4215-4542-a011-b8b7ee881f18
08:37:42Z start pane=%6 guidance=.controller-state/PROGRAM-2026-11-24/COMPACT-GUIDANCE-2026-12-04-0836.md prompt=.controller-state/PROGRAM-2026-11-24/RESUME-PROMPT-2026-12-04-0836.md
08:38:01Z pane idle, input empty; footer before: ctx 208k
08:39:48Z compaction receipt observed: /home/vscode/controller/compact-receipts/%6.json
08:47:36Z compaction done; footer: ✻ Churned for 7m 44s · done 8:47 AM · 2 monitors still running|──────────────────────────────────────────────────────────────────────────────────────────────────────────────────── mdt-tmux ─|❯ |───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────|  08:47Z ctx 110k|  ⏵⏵ bypass permissions on · 2 monitors · ← 8 agents · ↓ to manage|
08:47:59Z resume prompt sent; footer:   ⎿  Tip: Use Plan Mode to prepare for a complex request before making changes. Press shift+tab twice to enable.|──────────────────────────────────────────────────────────────────────────────────────────────────────────────────── mdt-tmux ─|❯  |───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────|  08:47Z ctx 112k|  ⏵⏵ bypass permissions on · 2 monitors · esc to interrupt · ← 8 agents · ↓ to manage|

---

## `compact-resume-model.sh`

<!-- verbatim, 3960 B, mtime preserved in the archived directory -->

#!/usr/bin/env bash
# compact-resume-model.sh <tmux-pane-id> <compact-guidance-file> <resume-prompt-file> <log-file> <model>
# = compact-resume.sh plus "/model <model>" after the compaction and before the resume prompt (Sonnet trial 2026-11-24).
# Like self-resume.sh but keeps the session: waits for idle, sends
# "/compact <guidance>", waits until the compaction has finished (pane busy,
# then idle again; max 60 min), then types the resume prompt. "Idle" also
# requires an EMPTY input line (nothing typed by the operator) before each send. Background
# Agent-tool subagents and monitors are NOT killed (unlike /clear).
set -u
pane=$1; guidance_file=$2; prompt_file=$3; log=$4; model=$5
say() { printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*" >>"$log"; }
foot() { tmux capture-pane -p -t "$pane" | grep -v '^[[:space:]]*$' | tail -6; }
busy() { foot | grep -q -E 'esc to interrupt|Compacting'; }
# input row = the LAST line starting with '❯' (older prompt rows in scrollback also start with it);
# empty = '❯' followed only by spaces / NBSP. Operator 2026-11-24: never type while someone has text there.
# Claude Code shows a prompt SUGGESTION as dim text (ESC[2m ... ESC[0m/ESC[22m) in an empty input row:
# that is not typed text (2026-11-24: every idle pane looked 'non-empty' and all helpers hung). Capture with
# escapes, drop dim runs, then strip the remaining escapes.
input_empty() {
  local row; row=$(tmux capture-pane -e -p -t "$pane" | grep -a $'^\(\x1b\[[0-9;]*m\)*❯' | tail -1)
  row=$(printf '%s' "$row" | perl -pe 's/\e\[2m.*?(\e\[(0|22)m|$)//g; s/\e\[[0-9;]*m//g')
  row=${row#❯}; row=${row//$'\xc2\xa0'/}; row=${row//[[:space:]]/}
  [[ -z $row ]]
}
ready() { ! busy && input_empty; }
wait_idle() { # $1 = max seconds
  local n=0 end=$((SECONDS + $1))
  while (( SECONDS < end )); do
    if ! ready; then n=0; else n=$((n+1)); (( n >= 3 )) && return 0; fi
    sleep 2
  done
  return 1
}
[[ -r $guidance_file && -r $prompt_file ]] || { say "ERROR unreadable input files"; exit 2; }
tmux has-session -t "$pane" 2>/dev/null || { say "ERROR no pane $pane"; exit 2; }
say "start pane=$pane"
wait_idle 1800 || { say "ERROR pane never idle within 30 min"; exit 3; }
say "pane idle, input empty; footer before: $(foot | grep -o 'ctx [0-9?]*k\?' | tail -1)"
tmux send-keys -t "$pane" -l "/compact $(tr '\n' ' ' < "$guidance_file")"
sleep 1; tmux send-keys -t "$pane" Enter
# wait for compaction to start (busy), then to end (idle)
for _ in $(seq 60); do busy && break; sleep 2; done
say "compaction running"
wait_idle 3600 || { say "ERROR compaction not finished within 60 min"; exit 4; }
say "compaction done; footer: $(foot | tr '\n' '|')"
sleep 3
wait_idle 1800 || { say "ERROR input line not empty / pane busy for 30 min after compaction; resume prompt NOT sent"; exit 5; }
tmux send-keys -t "$pane" -l "/model $model"
sleep 1; tmux send-keys -t "$pane" Enter
sleep 3
# A session with background tasks / a warm cache shows a "Switch model?" confirm dialog
# (2026-11-24 core: the helper stalled there). Confirm it only when option 1 is the selected "Yes, switch" row.
for _ in $(seq 10); do
  if tmux capture-pane -p -t "$pane" | grep -q 'Switch model?'; then
    if tmux capture-pane -p -t "$pane" | grep -q -E '❯ 1\. Yes, switch'; then
      tmux send-keys -t "$pane" Enter; say "confirmed 'Switch model?' dialog (option 1)"; sleep 3
    else
      say "ERROR 'Switch model?' dialog without option 1 selected; resume prompt NOT sent"; exit 7
    fi
    break
  fi
  sleep 1
done
# Note: /model also saves the default for NEW sessions (~/.claude/settings.json "model"); operator 2026-11-24: sonnet default is fine.
say "model switch sent ($model); footer: $(foot | tr '\n' '|')"
wait_idle 600 || { say "ERROR pane not idle after /model; resume prompt NOT sent"; exit 6; }
tmux send-keys -t "$pane" -l "$(cat -- "$prompt_file")"
sleep 1; tmux send-keys -t "$pane" Enter
sleep 10
say "resume prompt sent; footer: $(foot | tr '\n' '|')"

---

## `compact-resume.sh`

<!-- verbatim, 2814 B, mtime preserved in the archived directory -->

#!/usr/bin/env bash
# compact-resume.sh <tmux-pane-id> <compact-guidance-file> <resume-prompt-file> <log-file>
# Like self-resume.sh but keeps the session: waits for idle, sends
# "/compact <guidance>", waits until the compaction has finished (pane busy,
# then idle again; max 60 min), then types the resume prompt. "Idle" also
# requires an EMPTY input line (nothing typed by the operator) before each send. Background
# Agent-tool subagents and monitors are NOT killed (unlike /clear).
set -u
pane=$1; guidance_file=$2; prompt_file=$3; log=$4
say() { printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*" >>"$log"; }
foot() { tmux capture-pane -p -t "$pane" | grep -v '^[[:space:]]*$' | tail -6; }
busy() { foot | grep -q -E 'esc to interrupt|Compacting'; }
# input row = the LAST line starting with '❯' (older prompt rows in scrollback also start with it);
# empty = '❯' followed only by spaces / NBSP. Operator 2026-11-24: never type while someone has text there.
# Claude Code shows a prompt SUGGESTION as dim text (ESC[2m ... ESC[0m/ESC[22m) in an empty input row:
# that is not typed text (2026-11-24: every idle pane looked 'non-empty' and all helpers hung). Capture with
# escapes, drop dim runs, then strip the remaining escapes.
input_empty() {
  local row; row=$(tmux capture-pane -e -p -t "$pane" | grep -a $'^\(\x1b\[[0-9;]*m\)*❯' | tail -1)
  row=$(printf '%s' "$row" | perl -pe 's/\e\[2m.*?(\e\[(0|22)m|$)//g; s/\e\[[0-9;]*m//g')
  row=${row#❯}; row=${row//$'\xc2\xa0'/}; row=${row//[[:space:]]/}
  [[ -z $row ]]
}
ready() { ! busy && input_empty; }
wait_idle() { # $1 = max seconds
  local n=0 end=$((SECONDS + $1))
  while (( SECONDS < end )); do
    if ! ready; then n=0; else n=$((n+1)); (( n >= 3 )) && return 0; fi
    sleep 2
  done
  return 1
}
[[ -r $guidance_file && -r $prompt_file ]] || { say "ERROR unreadable input files"; exit 2; }
tmux has-session -t "$pane" 2>/dev/null || { say "ERROR no pane $pane"; exit 2; }
say "start pane=$pane"
wait_idle 1800 || { say "ERROR pane never idle within 30 min"; exit 3; }
say "pane idle, input empty; footer before: $(foot | grep -o 'ctx [0-9?]*k\?' | tail -1)"
tmux send-keys -t "$pane" -l "/compact $(tr '\n' ' ' < "$guidance_file")"
sleep 1; tmux send-keys -t "$pane" Enter
# wait for compaction to start (busy), then to end (idle)
for _ in $(seq 60); do busy && break; sleep 2; done
say "compaction running"
wait_idle 3600 || { say "ERROR compaction not finished within 60 min"; exit 4; }
say "compaction done; footer: $(foot | tr '\n' '|')"
sleep 3
wait_idle 1800 || { say "ERROR input line not empty / pane busy for 30 min after compaction; resume prompt NOT sent"; exit 5; }
tmux send-keys -t "$pane" -l "$(cat -- "$prompt_file")"
sleep 1; tmux send-keys -t "$pane" Enter
sleep 10
say "resume prompt sent; footer: $(foot | tr '\n' '|')"

---

## `compact-resume.sh.bak-0952`

<!-- verbatim, 1763 B, mtime preserved in the archived directory -->

#!/usr/bin/env bash
# compact-resume.sh <tmux-pane-id> <compact-guidance-file> <resume-prompt-file> <log-file>
# Like self-resume.sh but keeps the session: waits for idle, sends
# "/compact <guidance>", waits until the compaction has finished (pane busy,
# then idle again; max 60 min), then types the resume prompt. Background
# Agent-tool subagents and monitors are NOT killed (unlike /clear).
set -u
pane=$1; guidance_file=$2; prompt_file=$3; log=$4
say() { printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*" >>"$log"; }
foot() { tmux capture-pane -p -t "$pane" | grep -v '^[[:space:]]*$' | tail -6; }
busy() { foot | grep -q -E 'esc to interrupt|Compacting'; }
wait_idle() { # $1 = max seconds
  local n=0 end=$((SECONDS + $1))
  while (( SECONDS < end )); do
    if busy; then n=0; else n=$((n+1)); (( n >= 3 )) && return 0; fi
    sleep 2
  done
  return 1
}
[[ -r $guidance_file && -r $prompt_file ]] || { say "ERROR unreadable input files"; exit 2; }
tmux has-session -t "$pane" 2>/dev/null || { say "ERROR no pane $pane"; exit 2; }
say "start pane=$pane"
wait_idle 1800 || { say "ERROR pane never idle within 30 min"; exit 3; }
say "pane idle; footer before: $(foot | grep -o 'ctx [0-9?]*k\?' | tail -1)"
tmux send-keys -t "$pane" -l "/compact $(tr '\n' ' ' < "$guidance_file")"
sleep 1; tmux send-keys -t "$pane" Enter
# wait for compaction to start (busy), then to end (idle)
for _ in $(seq 60); do busy && break; sleep 2; done
say "compaction running"
wait_idle 3600 || { say "ERROR compaction not finished within 60 min"; exit 4; }
say "compaction done; footer: $(foot | tr '\n' '|')"
sleep 3
tmux send-keys -t "$pane" -l "$(cat -- "$prompt_file")"
sleep 1; tmux send-keys -t "$pane" Enter
sleep 10
say "resume prompt sent; footer: $(foot | tr '\n' '|')"

---

## `self-resume.sh`

<!-- verbatim, 1649 B, mtime preserved in the archived directory -->

#!/usr/bin/env bash
# self-resume.sh <tmux-pane-id> <successor-prompt-file> <log-file>
# Self-successor for an interactive Claude Code session running in tmux.
# The session launches this DETACHED (setsid nohup ... &), then ends its turn.
# This script waits until the pane is idle (no "esc to interrupt" for 3 checks
# 2 s apart, max 30 min), sends /clear, waits for the status line to show
# "ctx ?" (max 60 s), then types the successor prompt and Enter.
# Busy marker and "ctx ?" come from the status line measured 2026-11-24 on
# Claude Code 2.1.331; adjust if the footer changes.
set -u
pane=$1; prompt_file=$2; log=$3
say() { printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*" >>"$log"; }
foot() { tmux capture-pane -p -t "$pane" | grep -v '^[[:space:]]*$' | tail -4; }
[[ -r $prompt_file ]] || { say "ERROR prompt file unreadable: $prompt_file"; exit 2; }
tmux has-session -t "$pane" 2>/dev/null || { say "ERROR no pane $pane"; exit 2; }
say "start pane=$pane prompt=$prompt_file"
n=0
for _ in $(seq 900); do
  if foot | grep -q 'esc to interrupt'; then n=0; else n=$((n+1)); [[ $n -ge 3 ]] && break; fi
  sleep 2
done
[[ $n -ge 3 ]] || { say "ERROR pane never idle within 30 min"; exit 3; }
say "pane idle; sending /clear"
tmux send-keys -t "$pane" '/clear' Enter
ok=0
for _ in $(seq 30); do sleep 2; if foot | grep -q 'ctx ?'; then ok=1; break; fi; done
if [[ $ok -eq 1 ]]; then say "clear confirmed (ctx ?)"; else say "WARN no 'ctx ?' after 60 s; footer: $(foot | tr '\n' '|')"; fi
sleep 2
tmux send-keys -t "$pane" -l "$(cat -- "$prompt_file")"
sleep 1
tmux send-keys -t "$pane" Enter
sleep 10
say "prompt sent; footer: $(foot | tr '\n' '|')"

---
