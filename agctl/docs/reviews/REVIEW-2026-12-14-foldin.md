# Consolidated disposition

**Review target:** `b90692d5a`. All ten prior BLOCKING findings still reproduce at this `HEAD`; no intervening commit fixes them. The uncommitted changes to `ctx-hooks.py` and its test contain a draft token-unit fix, but are outside this review target. I made no changes and ran no tests or gates.

> **B2 IS FULLY CLOSED — no extractor mismatch exists (verified 2026-12-14 against the INSTALLED package).**
> The installed `nyxloom 0.13.0` ships `session_extract/render.py` and its line 315 is
> `return f"<!-- nyxloom-extract: format={fmt} marker={marker}{attrs} -->"` — it emits the FOOTER shape, the
> same one the live readbacks carry and the same one `MARKER_RE` now matches. So the reviewer's "consistent
> with the documented installed 0.13.0 extractor while repository `layout.py` emits one" is the reverse of
> the truth: the installed extractor emits a marker, the hook was reading the other shape. B2 was never an
> extractor-compatibility problem.

> **CONTROLLER CORRECTION 2 (2026-12-14, applied during unit 1).** Two claims above are stale as written.
> (a) The **uncommitted** work is committed: `863cd396c` carries B1's token-unit fix and B2's `MARKER_RE` both-shapes
> fix, mutation-checked. **B2 is closed; B1 is closed as a defect** (the size figure is now 1000× smaller and printed
> per slice by `resume-read.sh`). Neither is a draft. (b) This report is now **committed**, so "no report file was
> written" no longer applies — it is delivered at `agctl/docs/reviews/REVIEW-2026-12-14-foldin.md` and the path is
> fixed in `KNOWN_ISSUES_TODO_BACKLOG.md` so a later run cannot repeat the miss.
>
> **CONTROLLER CORRECTION 3 (same round).** Finding 4 stands, but not as written. Measured against the DELIVERED
> brief, the probe shells are **licensed**: `## Where you work` (line 109) says "binding; replaces older … 'no tool
> probes' wording", and line 144 says "**Tool probes are allowed.** … a small experiment on scratch files that you
> create under `<worktree>/.probe/`". So the run did not break the licence it was operating under. What it did break is
> one clause of that very section: line 129 forbids "a script or module from a checkout", and log line 35 does
> `spec_from_file_location("ctx_hooks", "hooks/ctx-hooks.py")` + `exec_module` (the same call at line 36), and lines
> 84/102/104 read `tests/test-ctx-hooks.sh` — 84 lifts its fake extract into `.probe/` to run it. **The finding is
> therefore the brief's self-contradiction, not a run
> being told one thing and doing another:** `## HARD RULE` (line 182) says "overrides anything above" while
> `## Where you work` (line 109) says it replaces older wording — two headings, one dated and one not, each claiming
> precedence, and the review and the run read the same file and reached opposite conclusions. Filed as **CTL-125** in
> `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` with the corrected scope.

**Report delivery is unresolved:** the brief supplied no `--report` path and expressly prohibited file changes. This message is the report; no report file was written.

## A. Prior BLOCKING findings

1. **INTEGRATE** — CTL-118 and AGC-4: [job-check.sh](/workspaces/vbpub/scripts/controller/job-check.sh:483) still accepts a SHA and final PASS without matching the required project or full lane.
2. **INTEGRATE** — CTL-118 and AGC-4: [sources.py](/workspaces/vbpub/agctl/src/agctl/sources.py:312) still prefers `lane.log` over `result.json`, including when the [runner](/workspaces/vbpub/scripts/netcup/runner/remote-gate.py:1452) has refused an unbound PASS.
3. **INTEGRATE** — CTL-37: [h-claude-job.sh](/workspaces/vbpub/scripts/controller/h-claude-job.sh:171) still truncates records keyed only by a reusable name, and [h-opencode-job.sh](/workspaces/vbpub/scripts/controller/h-opencode-job.sh:27) still writes them without a name claim.
4. **INTEGRATE** — AGC-10 and CTL-37: [h-pi-job.sh](/workspaces/vbpub/scripts/controller/h-pi-job.sh:1873) publishes `.done` before [h-pi-review.sh](/workspaces/vbpub/scripts/controller/h-pi-review.sh:716) adjudicates the tree and report, while [Claude](/workspaces/vbpub/scripts/controller/h-claude-review.sh:16) and [Codex](/workspaces/vbpub/scripts/controller/h-codex-review.sh:13) still delegate completion to generic jobs.
5. **INTEGRATE** — AGC-21: [ctl-compact.py](/workspaces/vbpub/scripts/controller/ctl-compact.py:506) still writes recovery files before its cap refusals at lines 519–526, and its rotation calculation at lines 314–345 remains unsound.
6. **INTEGRATE** — AGC-21: [ctl-compact.py](/workspaces/vbpub/scripts/controller/ctl-compact.py:68) still selects a tmux socket only for preflight, while [h-claude-compact.sh](/workspaces/vbpub/scripts/controller/h-claude-compact.sh:51) resolves the pane again without that binding.
7. **INTEGRATE** — AGC-21: [ctl-compact.py](/workspaces/vbpub/scripts/controller/ctl-compact.py:539) still returns a launch-time `completed_at`, while [h-claude-new.sh](/workspaces/vbpub/scripts/controller/h-claude-new.sh:43) and [pi-compact-resume.sh](/workspaces/vbpub/scripts/controller/pi-compact-resume.sh:56) permit successor prompts without a confirmed restart.
8. **INTEGRATE** — AGC-21 and CTL-114: [ctl-session-dir.sh](/workspaces/vbpub/scripts/controller/ctl-session-dir.sh:33) still uses textual containment, and [ctl-compact.py](/workspaces/vbpub/scripts/controller/ctl-compact.py:463) still joins caller paths without containment or collision checks.
9. **INTEGRATE** — a **new CTL config-evaluation item (M)** alongside CTL-119: [lib.sh](/workspaces/vbpub/scripts/controller/lib.sh:99) still strips quoting and evaluates configuration values before caller precedence can make them irrelevant.
10. **INTEGRATE** — CTL-62 plus a **new CTL OOM-attribution item (M)**: [remote-gate.sh](/workspaces/vbpub/scripts/controller/remote-gate.sh:168) still admits against controller-local locks and reclassifies a run from a shared-slice OOM delta at line 421.

The intervening `ctl compact` commits `6643bd457` and `95ec7385b` fix relative input-path handling; they do not close findings 5–8.

## B. New evidence

1. **INTEGRATE** — a **new CTL token-unit item (S)**: [ctx-hooks.py](/workspaces/vbpub/scripts/controller/hooks/ctx-hooks.py:1020) records a *raw token count* from `len(text)//4`, then line 1047 appends `k`, so the reported figure is about 1,000 times too large.
2. **INTEGRATE** — a **new CTL extractor-compatibility item (M)**: [ctx-hooks.py](/workspaces/vbpub/scripts/controller/hooks/ctx-hooks.py:263) parses the marker format correctly, but the saved [readback](/workspaces/vbpub/.controller-state/readback-b0e61dd5-277f-4dab-98bf-6ed674342244-1.md:1022) has no marker line and its state says `marker: null`, consistent with the documented installed 0.13.0 extractor while repository [layout.py](/workspaces/vbpub/nyxloom/src/nyxloom/session_extract/layout.py:452) emits one.

> **CONTROLLER CORRECTION (2026-12-14, measured after this review).** The first sentence above is
> **wrong**: `ctx-hooks.py:263` did NOT parse the marker correctly. It matched exactly one shape,
> `^\[readback marker: <m>\]$` (the `layout.py` preset footer). The live `--preset readback`
> document carries the OTHER shape, `<!-- nyxloom-extract: format=… marker=<m> … -->`
> (`session_extract/render.py:315`), at both its head and its tail — verified on this session's
> own readback (`.controller-state/readback-f3ed8304-…-10.md` carries the footer and zero bracket
> lines). So the hook recorded `marker: None` for every readback, SessionStart printed "marker
> unknown", and no build was ever given `--since`. This is a HOOK defect, not an
> extractor-version mismatch; `MARKER_RE` now accepts both shapes. Mutation-checked both ways:
> footer-only and bracket-only mutations are each killed by exactly one witness. The observation
> about the installed extractor stands, but it does not explain the null marker.
3. **ADVANCE** — a **new AGC readback-selection item (L)** after the token-unit fix and a marker-capable extractor are verified together: the first-live [footer](/workspaces/vbpub/.controller-state/readback-b0e61dd5-277f-4dab-98bf-6ed674342244-1.md:1022) confirms 151 protected operator turns consuming 29,463 of 29,487 estimated content tokens and only 2 of 2,019 assistant prose records retained, while [layout.py](/workspaces/vbpub/nyxloom/src/nyxloom/session_extract/layout.py:40) gives operator turns priority over the prose tail.
4. **INTEGRATE** — a **new CTL process-disclosure item (S), linked to CTL-96**: the [bash log](/workspaces/vbpub/.controller-state/platform/logs/plat-readbackfix1.bash.txt:35) records hook imports and probe shells despite the [brief’s cockpit ban](/workspaces/vbpub/.controller-state/platform/briefs/plat-readbackfix1.prompt.md:182), and the [run report](/workspaces/vbpub/.controller-state/platform/reports/plat-readback-fix1.md:81) does not disclose them. *See CORRECTION 3: the ban does not reach the probe shells; the checkout import is the part that stands.*

**Measurement order:** fix item B1 first, then use its correctly labelled size in decisions about full-read cost; the extractor footer independently supports the content-allocation counts above, but B2 must also be resolved before measuring whether repeated readbacks improve.

## C. Open AGC work-item spine

- **AGC-4 — INTEGRATE:** [estate.py](/workspaces/vbpub/agctl/src/agctl/estate.py:426) still reports prose in place of machine `plan.yaml` state, and [sources.py](/workspaces/vbpub/agctl/src/agctl/sources.py:323) still has only project and SHA for its gate join; include both in the authoritative-evidence unit.
- **AGC-5 — INTEGRATE:** [agctl/run-gate.toml](/workspaces/vbpub/agctl/run-gate.toml:16) still declares only `tests`, so the R3 canary and R2 judge remain release work for platform.
- **AGC-6 — ADVANCE:** [agctl CLI registration](/workspaces/vbpub/agctl/src/agctl/cli.py:311) still exposes registry views without Pi launch or provider-status verbs; begin its launch cutover after AGC-10 defines the shared role and CTL-37 defines run identity.
- **AGC-8 — ADVANCE:** [h-pi-job.sh](/workspaces/vbpub/scripts/controller/h-pi-job.sh:363) still chooses mode in the launcher and [agctl’s verbs](/workspaces/vbpub/agctl/src/agctl/cli.py:311) lack `pi check` and review launch; implement after AGC-6’s Pi port and AGC-10’s role contract.
- **AGC-10 — INTEGRATE:** [h-pi-job.sh](/workspaces/vbpub/scripts/controller/h-pi-job.sh:363), [h-codex-job.sh](/workspaces/vbpub/scripts/controller/h-codex-job.sh:91), and [h-claude-job.sh](/workspaces/vbpub/scripts/controller/h-claude-job.sh:101) still use different role variables, and [pi-review-argv](/workspaces/vbpub/scripts/controller/pi-review-argv:1) still narrows review tools.
- **AGC-11 — INTEGRATE:** [ctl-limits.sh](/workspaces/vbpub/scripts/controller/ctl-limits.sh:135) still enumerates only four Codex routes and its snapshot reader remains; build the live account and allowance reader as a route-foundation unit.
- **AGC-12 — ADVANCE:** [ctl](/workspaces/vbpub/scripts/controller/ctl:45) still defaults a harness directly and [agctl’s CLI](/workspaces/vbpub/agctl/src/agctl/cli.py:311) has no suitability selector; wait for AGC-10’s roles and AGC-11’s labelled live/unknown availability inputs.
- **AGC-14 — INTEGRATE:** [h-opencode-job.sh](/workspaces/vbpub/scripts/controller/h-opencode-job.sh:27) still appends no role template and [ctl](/workspaces/vbpub/scripts/controller/ctl:109) still lacks OpenCode review, while Claude’s basic prompt half was already shipped in `e5318ea29`.
- **AGC-16, nyxloom half — INTEGRATE:** [jsonl-metrics.py](/workspaces/vbpub/nyxloom/tools/jsonl-metrics.py:2952) still registers no live `pressure` verb, so deliver NL-97’s transcript signal in nyxloom before replacing controller thresholds.
- **AGC-18 — ADVANCE:** [agctl’s job registration](/workspaces/vbpub/agctl/src/agctl/cli.py:382) has no monitor registration or subscription verb; wait for CTL-37’s stable invocation identity and the job-registry consistency work identified in the prior IMPORTANT section.
- **AGC-19 — ADVANCE:** [ctl](/workspaces/vbpub/scripts/controller/ctl:116) still routes `send` only to Pi and offers a separate Codex steer; wait for findings 6–7 to establish pane identity and delivery receipts.
- **AGC-20 — ADVANCE:** [ctl restart](/workspaces/vbpub/scripts/controller/ctl:87) still takes only compact/new and no route; wait for AGC-11 live limits, AGC-21’s safe restart, and stable pane identity.
- **AGC-21 — INTEGRATE:** [ctl-compact.py](/workspaces/vbpub/scripts/controller/ctl-compact.py:506) supplies part of the one-call path but still fails its atomicity and receipt contract in findings 5–8.
- **AGC-23 — ADVANCE:** [h-pi-job.sh](/workspaces/vbpub/scripts/controller/h-pi-job.sh:1301) still defaults to the flat session store; settle the session-directory boundary in finding 8 before adding lookup or changing the store policy.
- **AGC-25, console half — ADVANCE:** [estate.py](/workspaces/vbpub/agctl/src/agctl/estate.py:722) now prints the caller’s phase after `a2428e4ea`, but [ctlstat](/workspaces/vbpub/docs/design/ctlstat/REQUIREMENTS.md:226) is still a requirements document without an executable console or registered lane.
- **AGC-26 — ADVANCE:** [claude-window.sh](/workspaces/vbpub/scripts/controller/claude-window.sh:136) still always creates a new window; wait for AGC-21’s confirmed restart path and findings 6–7 before implementing same-pane relaunch.

## Ordered work plan

| Order | Unit and dependency | Verification |
|---|---|---|
| 1 | **DONE 2026-12-14** — B4 filed as CTL-125 with its true scope (the checkout import, not the probe shells); AGC-14's Claude half corrected (the dispatcher works; `ctl harness`'s help INVENTS the refusal); AGC-25 verified (`emit`/`show` registered in `cli.py:395-402`, one consumer at `estate.py:704`); the duplicated `**Links:**` line removed. | Docs-only commit; no lane unless a lane manifest changes. |
| 2 | Fix B1’s token unit, then B2’s extractor/version mismatch; this can run alongside units 3–5. | `scripts/controller/suite`; `nyxloom/session-extract` if extractor code changes. |
| 3 | Make gate evidence authoritative across runner, `job-check`, and estate (A1–2, A10, AGC-4, CTL-118/62); establish one bound project, full lane, SHA, terminal verdict, and run-local OOM attribution before trusting gate displays. | `scripts/controller/suite` and `agctl/tests`; `estate-lint/suite` for lane-file changes. |
| 4 | Give launches one invocation identity, then publish review completion only after adjudication (A3–4, CTL-37, AGC-10/14); this is independent of unit 3. | `scripts/controller/suite` and `agctl/tests` for reader changes. |
| 5 | Make compaction prevalidate and serialize writes, bind socket/pane/session, and report launch, restart, and prompt delivery separately (A5–8, AGC-21); this is independent of unit 3. | `scripts/controller/suite`, followed by an isolated live pane acceptance probe under the owning workflow. |
| 6 | Remove configuration evaluation from read-only inspection (A9, CTL-119); this is independent of units 3–5. | `scripts/controller/suite`. |
| 7 | After units 2 and 5, change readback selection (B3) and reassess the cost of the full-read instruction with correctly scaled, marker-based evidence; AGC-16’s nyxloom pressure verb can develop concurrently. | `nyxloom/session-extract` and `scripts/controller/suite` for their respective code. |
| 8 | Complete AGC-5’s R3 canary and R2 judge before an agctl release claim, alongside the post-safety route foundation AGC-11; then take AGC-6/8, AGC-12, and finally AGC-19/20/23/26 and AGC-18/25 in their stated dependency order. | Owning project lanes (`agctl/tests`, `scripts/controller/suite`, or `nyxloom/session-extract`); `estate-lint/suite` when only lane manifests change. |

The prior IMPORTANT findings on configuration paths, registry consistency, liveness, missing suite witnesses, and recovery instructions remain open supporting work for units 3–8; none supplies evidence that a BLOCKING item has closed.