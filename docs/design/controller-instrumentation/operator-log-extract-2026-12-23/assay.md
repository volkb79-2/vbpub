# assay: 9 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-11-15 ~02:20Z (turn 2, verbatim; account address replaced by [account])
if you notice a hit session limit **for the weekly limit** (not the 5h limit) in the openai subscription, you may apply a existing session reset via the `/usage` command. can you do that? currently you should use `~/.codex2` with
Account: [account] (Plus); 5h limit: 100% left (resets 6:07 AM); Weekly limit: 13% left (resets 10:25 AM on 19 Nov)

`Context rule: when the 200k note fired, I treated "stop at a semantic boundary" as "wait for the operator's /compact". The rule only says to persist state and stop at a boundary. With the hosts idle and work available, I should have kept going.` - i think we need to clarify rules maybe in agents for a interactive (controller) session vs. subagent/non-interactive session. afaik the interactive session cannot terminate today because nobody externally will compact and restart it. you will have to rely on the auto-compaction - is the setup in place that you do readback on resume? a non-interactive/spawned session should self-terminate with a forward-oriented continuation brief, external compaction should happen and the session resumed with a readback (does this hold for all harnesses we aim to support?). the readback should probably always include the original goal prompt plus the most recent prose of maybe 10k tokens (controller decides. `original goal prompt plus the most recent prose` is probably a new idea, so losing some prose between those might make sense.).

consider if we should have skills for ciu/run-gate, e.g. the worktree usage. and the fleetd usage. if so, do it.
consider if our skills need updating with latest new features they gained.
install to `~/.agents/skills` any time.
re-install or modify r1002/v1001 freely any time to use them effectively for our development.
what is the state of assay's rust support?
`Blockers for assay-v12.2.0` - isnt it possible to shard even self-qualification across both hosts and several workers/instances? sounds like we should remove the blockers so this becomes possible or not?
list the remaining/next planned work per our tool.

## 2026-11-18 ~02:20Z (turn, verbatim)
`"least progress per RAM"` what are alternativ rules? freeze the last added? the one with just the least amount of expected RAM use to get out of thrashing? have to guarantee our jobs finish and nothing get starved.
the freeze/unfreeze event can be seen by assay and used to correct wall time of interrupted candidate/test.
not `hostguard` but `thrashguard`, how about it gets told the PIDs/slice(s) to reap from, config via `/etc`, and socket like our common design writer/reader. it can be even used standalone.
boundries accepted
reading `per-job progress and RAM` rather belongs in `run-gate` or assay then, this is high level, wrong boundry for thrashguard.
`iogovmon's own limits can't be sped up:` why? nothign should be hardcoded, all explained config knobs. for the future, change backlog. keep current dense probe workaround running.
`A btrfs /srv/cow trims deleted files on its own` we can change the mount. easy.
the fast-run test/dense probe for iogomon validation should be kept with notes for re-runs.
`controller.local.env ` we decided for `.env.xxx` schema so `.env.controller.schema`
`Where should state backups go?` state of what? contents? do we need them at all? how about `/tmp`? ` needs a directory outside the repo` explain why not gitignored inthe repo possible
`Which two consumers did you mean` you listed all of them (Why each consumer would use hostobs (plan v3))

## 2026-11-18 ~22:15Z (operator, relayed by vbpub-assay, verbatim)
> if you have new agents to start run them through codex luna based on CODEX_SQLITE_HOME=$HOME/.codex/sqlite-shared CODEX_HOME=$HOME/.codex2 to use up remaining session limit

## 2026-11-19 ~00:25Z (operator, verbatim)
> drain work across all agents, do not start new work. have agents write their state/plan.yaml/and a write a successor handover prompt now. - codex luna will run into session limit - do not apply `/usage` renewal. also you/claude will run into session limit . thats why we want to stop at a safe boundry.
-> actions: DRAIN order sent to vbpub-29, vbpub-03, vbpub-assay, vbpub-debian-rollback (no new work, no /usage renewal, safe boundary, state + plan + successor handover prompt at /workspaces/vbpub/.controller-state/handovers/<name>-successor.md); v1001 queue of assay SUSPENDED (WP2 and B556 stay branches, merge only after the host lane); my own runs ctl-clean-r4-0010 and ctl-routes-limits-fix2-0010 may finish but get NO follow-up dispatch; controller handover written with the controller-handover skill; monitor stopped. The /usage weekly reset is NOT to be applied (operator 2026-11-19; supersedes the 2026-11-15 permission).

## 2026-11-24 ~06:35Z (operator, verbatim)
> Option: C. B now, RAM-ordered later
> graphify: Trial with one measurement first
> i restarted you to get claude code new version running. did i terminate running background sessions?
> i will start sub-controllers now...
-> fleetd D7 revised: option C (assay shard ranges per host now; RAM-ordered placement returns as an option only with measured per-candidate RAM). graphify: trial package in T1 after the dev container.

## 2026-11-24 ~07:29Z (operator answers via question dialog, assay v21 P-assay-09)
-> B559 queue order: SURVIVORS FIRST (timed-out/hung candidates re-judged alone once at the end; not-started still first) (recommended a).
-> B556 snapshot-IO failure: KEEP A-193/A-194 (highest higher-rigor claim replaced), ERROR/SNAPSHOT_IO_FAILED, text-only detail (recommended b).
-> D-A3: FAIL with reason KILLS_UNVERIFIED, no PARTIAL outcome (recommended a).

## 2026-11-26 01:0xZ (operator)
- Rule "wall time may stop a run, never decide a candidate or rung": CONFIRMED (assay plan Q1). Asked: record e.g. an endless loop as a separate information value for that candidate?
- Effective CPU time: the plan is to migrate to hostobs server-side once it is ready and to retire cgprofiled. Asked: should assay use the cgprofile client tool, or implement a client lib against hostobs directly?
- The ntb §8 answers (23:xxZ) also close assay plan Q7.

## 2026-11-26 07:36Z (operator)
- Q-A2-1: yes, assay drops the `enforcement` setting (verdict top-level, lane key, inventory) in 13.0.0 (P-17 deletes the 43 declarations in 26 assay.toml files).
- PSI: frequent monitor events are noise; the operator asked for memory PSI to be shown like the context size after each tool call (informational, no action or report each time).

## 2026-11-29T16:09Z main ruling B560
Close B560 on the measured hostobs rerun (rgw-assay-r2-20261129T153419-v1001, head 749780997 detached: 466.5 s vs 1031 s, 345 mutants, counts identical). The 5-6 minute close condition is amended: unreachable with the wanted 20-30 s floor. assay records it (batch M); further reduction is HOB-120.

# ---- INTELLIGENT ATTRIBUTION PASS, 2026-12-23 (CTL-163) ----
# These sections were previously TIE/keyword-free and are attributed here BY READING EACH
# SECTION'S DECISIONS, not its keyword count. One section routinely carries more than one
# project's decision, so the same verbatim text may appear in more than one project file.
# Index (tracked, not git-ignored): docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md

# 6 section(s) from the intelligent pass.

## 2026-11-18 (real clock ~12:15Z) KI-79 / release rule answer (verbatim, answer to the AskUserQuestion "KI-79 widen")
Operator: "change/remove  rule. like we agreed for any release: need R1,R3 (full branch coverage and canary) and review for no hollow tests and no issues, then release. R2 runs asyncs."
Meaning applied by the controller: the per-minor KI-79 allowlist (POSTPONEMENT_RELEASE_VERSIONS) is removed/replaced by a standing rule: every release requires R0/R1 (full branch coverage), R3 (canary) and an independent review for hollow tests/issues; R2 (mutation) runs asynchronously after the release on the latest release. No operator decision per minor any more. (KI-159 = this change.)
## 2026-11-18 ~19:30Z (operator)
- Edited .devcontainer/devcontainer.json (git.autoRepositoryDetection=subFolders, openRepositoryInParentFolders=never, detectWorktrees=false, repositoryScanMaxDepth=1) and reloaded the window. Opens the multi-root workspace /workspaces/vbpub/multi-root-volkb79-2.code-workspace (folders dstdns, netcup-api-filter, vbpub, vbpro, DST, ~ ) BY DESIGN: do not suggest narrower folders.
- gdu and dust are installed: use them instead of du.
- artifacts/: anything valuable (scripts etc.) moves into the repo / scripts / respective projects / tools; afterwards artifacts can be removed any time.
- run-gate gitcfg dirs: no code fix now, leave remnants for the cleanup script (script to be run on demand or automated).
- R2 reuse of earlier results: OK (whole-source claim assembled from carried + re-verified results; KI-141 resolved).
- P4 decisions D1-D6: all as recommended in assay/docs/DESIGN-SUBFILE-CANDIDATE-IDENTITY.md section 7.
## 2026-11-24 ~06:20Z (operator, verbatim)
> MIT is fine.
> `fleetd work split ...` give me the options we have and recommendation why
> what came out of the iogovmon experiment/benchmark run?
-> licence: MIT for first-party code ACCEPTED (licence-audit branch goes ahead in T1).
## 2026-11-25 23:xxZ (operator, answers to the no-time-budgets design §8, q300)
- Q2 fleet driver: NOT scripts/netcup. Placing test-lane shards on hosts is the run-gate/fleetd boundary when hosts are managed by fleetd. scripts/netcup only provides the netcup API, and does not hold the host keys. ciu/run-gate may also run parts of their deployment on other hosts; several ciu roots may request test runs (fleetd serves several clients).
- Q1 (stalled shard = INCONCLUSIVE with the missing-shard list), Q3 (budget_per_candidate deprecated now, removed one release after P4/P5 proven), Q4 (300 s default stall window for an unmeasured lane), Q5 (canary cap as a disclosed exception until P5): as recommended.
- Asked: can an endless-loop mutant be detected (on-demand inspection)? What is assay's fix?
- 23:xxZ (operator) assay: per-language feature table must cover loops/progress/resume and the design; per-test bounds (2) DO; on-demand stack inspection (3) LIST; docs canonical (one source, kept in sync); asked whether assay needs a SPEC.
## 2026-11-26 00:0xZ (operator)
- Confirmed: verdicts never depend on wall time. Already planned: thrashguard SENDS freeze events, and hostobs picks them up. assay gets the profiling information (cgprofile) plus those events and recalculates effective CPU time. The assay summary records time normalized to Geekbench single-thread 1500 points (cgprofile scores table, cgprofile/docs/SCORES-TABLE.md). The operator comments later on the other items.
## 2026-11-26 01:1xZ (operator, assay plan interview)
- Q2: a lane's summary/profile is a HINT (e.g. for scheduling). Raw CPU time only makes sense with the processor recorded. A host's Geekbench should be run at OS install time via debian-install-v2, and the results persisted (asked: do we persist them anywhere?). Smart scheduling needs the normalized CPU time AND the SHAPE: how many cores are used on average, and why not more (IO, limited parallelism of the task).
- Q3: bounds use normalized time WHEN AVAILABLE, otherwise baseline-relative CPU time on the same host.
- Q4: a load-independent timeout counts as DETECTED (killed), plus its own information value per candidate (e.g. timeout_kind endless-loop / cpu-without-progress / per-test-bound, with stack evidence when available).
- Q5: KEEP R4 reserved in the v21 schema.
- Q6: Rust branch coverage: not now (backlog); the operator wants the details explained.
- assay gets resource data via a THIN hostobs client lib (behind an assay resource-source interface, hostobs|none), not via cgprofile. cgprofiled is retired once hostobs serves it.
