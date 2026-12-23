# UNATTRIBUTED: **0 of 51 remain.** Re-attributed 2026-12-23 by reading each section's DECISIONS.
# The sections below are kept for audit only; each one is spliced into at least one project file in
# this directory. The tracked index is
# docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md.
# Original preserved: .controller-state/archive/operator-decisions-2026-12-23/ and
# <state>/main/DECISIONS-FROZEN-ARCHIVE.md (both md5 ee2d75fe9cf48fb5793080f53e6a2cda).
# The state ROOT's operator-decisions.md was REMOVED 2026-12-23 on operator instruction.

## 2026-11-12 (operator, late) — verbatim
> `Image rollback: tester-unified:local is back to the old image (pytest 9.1.1) ...` - if this isnt a bug in new pytest, the solution is rather to change the tests than to revert pytest!
> `t3-pwmcp-v1.64.1-r7-r2.b-run-gate-pwmcp-r2-0a2dd64f-... 104.49% ...` - pwmcp often still only uses a single cpu. cant we run multiple instances for remaining candidates? `It stays at three workers, because the memory guard refuses a second instance.` sounds like a real design bug to fix: a) if i start 3 instances with 1 worker should yield (about) the same RAM usage as 1 instance with 3 workers. b) we plan for RAM overcommittment. c) KSM should be in place working.
> `The old program-dir plan.yaml carries a "moved" header and is a stale copy.` - just remove old things, dont keep around clutter.
> deepseek router might be out for the next days, rely on luna and sonnet.
> `I need your OK before purging the program-dir scratch` ok if we have everything valueable in the repo
> i remember you noticed some installation/rollout wasnt possible as you missed a socket or service for cgprofile ( cockpit CGPROFILE gap?) . maybe you need to write down all requirements/dependencies for all tools/ host setup how they interact (mdt docs should mostly have it? maybe it needs a more machine-consumable version?). so you know what you have to change on a host so things work. as you have control over r1002/v1001 think big and change things to achieve the needed setup. rebuild/redeploy new version should fix things easily?

Earlier same day: operator answered the routes question: "both luna and deepseek via opendesign (through codex/opencode) has been restored. resume sessions" (luna was; deepseek still 402 when probed 10:00Z).
## 2026-11-12 (operator interview, verbatim answers)
Q where should R2 campaign supervision live: "`supervision around them is netcup-specific shell` how is that netcup specific? only host installation should be, once the host is up we use ssh or `ciu` to talk to the remote host, correct? also our solution needs to work with any compute host we provide as possible target to run jobs. i tend towwards 1, run-gate would need to understand the gather lanes/candidates performance/ressource needs to distribute to known hosts (with their known capabilities) correctly. a central instance needs to know available host and their ressources and state so allocation can work. run this through opus considering all our existing tool landscape and plans for `ciu` v8."
Q config shape: "possible runner hosts have their own config/capabilities, does not belong in our repo but with the one service/tool providing those hosts/ressources (also like host-wide policy), it is state information. `workers per instance` is not useful for a lane thats a operator/controller decision, only a statement about a efficient upper bound makes sense, how well it can scale? a lane defines its resssource requirement and wall time based on host performance."
Q order: "Finish it, then migrate (Recommended)" (r2-guard job lands first).
Q host backups: "Delete them (Recommended)" -> deleted 2026-11-12: r1002/preserve-20261112, r1002/pre-reinstall-20261112, v1001/export-20261105, v1001/images-20261108, v1001/pre-reinstall-20261108, 7 git bundles (7.5 GB freed); kept ssh_known_hosts, scripts, runbooks, r2-closeouts, r2-handover-*.
## 2026-11-12 (operator turns not yet recorded above, verbatim; readback-6.md also holds every operator turn)
> `design bug in run-r2-campaign.sh` where is the file located? seems like general functionality should be part of our tools and with config this woudl then run? interview me
> `host backups need an operator-approved location.` what do we need host backups for?
> ` host agent sets advisor_max_cpu=10 (the kernel cap, as a percentage of one core) and a longer target scan time. ` that should be configured during `debian-install-v2` as well.   -> di2-ksm-cpu MERGED f3a76d371
> time for a compaction - persists state, update plan.yaml , check again if all our decisions what we discussed are persisted/get acted upon. create a prose extract you can read after compact.   -> readback-6.md (since marker 2715ed98-..., last marker 3e3cc65e-2f9e-4082-a8f7-63b6dc0152ac), plan.yaml RESUME-1/DEC-MATRIX, HANDOFF.md RESUME HERE #6, memory updated.
## 2026-11-13 (operator turns, verbatim)
> ` lease starts about 14:00Z` what lease are you talking about? v1001 seems free now, vant you start the study now there? 
>
> `each package takes a luna job plus two or three review rounds.`- impl via luna route, on prompt declare intent and reasoning additional to the what, sonnet review, use persistent session/resume for same work package. opus final review over whole work on final merge/package series. fold fixes and new backlog in. reviewer may fix things himself.
>
> might be time again to reflect on `ctlstat` again, new experiences what it should bring, how to do it. if there is any, add to its docs.
>
> (earlier same day) I think the fleetd would be most valueable to get early to get efficient tests run across r1002/v1001? a small MVP might suffice and refine more complex features later?
>
> -> actions: study moved to r1002 (only approved 32 GiB iobench-raw partition; v1001 has 8 GiB) started via Sonnet host agent a91db8bb63d701c33 after pwmcp R2 is stopped on r1002 and restarted on v1001 (agent a6c60ae6b594ab4fe); new WORK PROCESS adopted (see feedback memory 'work-process-2026-11-13' and plan DEC-MATRIX); ctlstat requirements updated from the experience; fleetd MVP-A/B plan stated to the operator.
## 2026-11-13/14 (further operator turns, verbatim)
> v1001 has 4 swap paritions you can kill and free 32gb this way
> (mid-turn, 2026-11-13; led to the study routing decision: the driver itself refused the system disk, so the study went to r1002 after a driver fix chain)
>
> when was your our last compaction?
> you used  lots of sonnet/opus sessions in the last days. our `nyxloom-harness` tools should be able to answer the question: list of sessions, token (input/output/cache read) per session, (growth of) context window over time, compaction points. if not, file a backlog.
>
> `design's control-plane reserve, clamp(256 MiB + 6% of RAM, 768 MiB, 2 GiB), isn't implemented` how is `clamp()` defined? why add a 6% there, the control plane does not increase in size wiht available RAM? it only depends on the running services before we start things, and our host install `debian-install-v2` or a profile for a `fleetd` agent should apply cgroups to set `mememory.min` for relevant host services like dockerd, sshd? what is the needed hot RSS of our services before running jobs scheduled by fleetd?
>
> `Until it's fixed I'm moving the reviews to the Codex route. That uses the codex-review.sh wrapper (gpt-6-sol at xhigh effort). Reviewers on that route are read-only, because the trailer policy only accepts Luna, DeepSeek and Claude.` what kind of stupid reason is that? sol xhigh is more capable than luna/sonnet and should get the same allowances.
>
> report progress, current work and planned next work.
>
> do we already have everything in place (e.g. agents.md rule) that we coudl just compact and you would perform a auto-readback of our session prose via `nyxloom-harness extract`?  give me compaction prompt.
>
> -> actions: NL-70 filed+merged (usage table); sol trailer kit change merged (6edd6f39c); control-plane reserve redesign queued (measured hot RSS ~450-500 MB, per-service MemoryMin via debian-install-v2, fleetd reserve = sum of reported MemoryMin or fixed profile constant, no RAM-proportional term, design rev 6); readback-7 built (marker dee59228-eb3c-4786-a962-562354a09290, span to 2026-11-14T01:35Z).
## 2026-11-14 (after compaction #7, verbatim)
> explain in detail how things would work [SessionStart hook with matcher compact]. can the user just `/compact` or would a compact prompt with guidance still be useful? or even just start a fresh session based on the readback?
> `It cannot list per-subagent sessions` - this is relevant as we want later to steer compaction pressure and agents to auto-terminate with a compaction prompt (for steered compaction) so our controller can compact from the outside.
> `The manifest write fails on app-defaults.env and on the vendored certifi/cacert.pem.` we want the schema `.env.xxx` for env files so they group and sort nicely. and what is `certifi/cacert.pem`?
> give me also planned next work for other tools, e.g. assay, ciu.
> i edited `~/.env.ai` and added a new api key `OPENDESIGN_API_KEY_GITHUB2`. for clarity we should now use `OPENDESIGN_API_KEY_VOLKER` instead of `OPENDESIGN_API_KEY` - currently both are set to the same api key. so we have 2 accounts for deepseek flash eco at opendesign. i updated `~/.config/opencode/opencode.jsonc` hopefully correctly, please check. how can you define on the command line starting opencode which provider/model you want to use? your routing should use both accounts equally if session limit is available (currently OPENDESIGN_API_KEY_VOLKER is still blocked). i did not update codex `~/.codex-opendesign` yet. do we want another `~/.codex-opendesign-github2` ...? if so, do so and then `~/.codex-opendesign` should migrate to `~/.codex-opendesign-volker` as well i think. interview me.
Interview answers: (1) two homes, rename; "note the design we have with symlinks e.g. to central session log storage, keep that design"; (2) alternate + fail over; "'cheap probe' means what? ... a simple curl call would do as well. but dont do that before each call, only to debug/test, dont produce cost for nothing. near the end of a 7-day window we should try to use up remaining credits ... can you find out via some api call?"; (3) remove the old OPENDESIGN_API_KEY name.
-> actions: homes ~/.codex-opendesign-volker (renamed) and ~/.codex-opendesign-github2 created (central symlinks kept, env_key per account); program-dir codex-impl.sh routes deepseek|deepseek-volker|deepseek-github2, opencode-impl.sh default provider opendesign_github2; luna package od-accounts (kit: alternation, 402 reset_at block, no probe); gateway has no usage API (402 body carries reset_at).
## 2026-11-15 ~02:00Z (turn 1, verbatim; account address replaced by [account])
i see you stopped quite a while ago - why? what is the state / goals in the plan file?
do our tools skill need updating, new install? do our tools skills work with pi?
give me a status update and plan for further development across all our tools and how you want to use r1002/v1001 to incorporate their compute towards this effort.
## 2026-11-15 ~03:10Z (turn 3, verbatim)
`Auto-compaction: no. Nobody builds the readback first. ` it would also work if the session itself would do it on resume after external compaction. either way, cover/test the possible situations. maybe we need a checklist in our canoncial docs of those per harness and the best way toi handle things. maybe `ctlstat` is also neeeded soon? but dont build it yet. you as controller session need to be able to do automtic readback-creation-ingestion on auto-compaction when your context window is reached!
does fleetd also have a cli to talk to it? if so it should use `cli-extended` as well. how about the smaller running agent on manged hosts?
`so that lane explicitly supports both hosts, several instances per host` - this should work for all our tools and be the default how R2 is set up!
interview me on needed decisions

Interview answers (verbatim):
- Readback on auto-compaction: "1, for controller sessions it should be 30k tokens" (option 1: PreCompact hook builds the readback, SessionStart[compact] points to it, the session ingests it).
- fleet CLI: "Adopt cli-extended everywhere incl. hosts".
- R2 default: "1, plan so (3) can be configured and switched on (per tool/project) any time" (option 1: changed-line diff vs previous release, all idle hosts, instances from lane memory; option 3 = rolling whole-target baseline in idle time, configurable per tool/project).
- Codex policy: "`Codex jobs stop at a semantic boundary with a continuation brief and I resume the same thread or start a successor with the brief` - you missed the compaction *you* do from outisde in between or is this not possible? if you just resume wihtout compaction (session/context unchanged) there would be no point to supply any brief/readback. is it also possible to run the openai subscription through pi?"
## 2026-11-18 ~02:45Z (turn, verbatim)
`never in /tmp: it is cleared by reboots and container rebuilds` - wrong. it is persisted in `mdt-cockpit` mount. `~/controller-state/` is fine. but this allows only a single controller session per devcontainer? we might even run more than one per  repo on disjoint topics. no extra backup needed.
victim rules: make configurable , build a few
- Highest refault rate
- Freeze the newest, default
- smallest enough (if current frozen does noy help enough, freeze the next biggest one, unfreeze the smaller one)
dont build any (complex) logic for non-starve guarantees, doc only, wait for issues in real life.
## 2026-11-18 ~03:00Z (turn, verbatim)
`~/controller-state/<name>/` - why not couple the  controller to  the session uuid? is the controller-work claude-specific? what components does it entail? how would it (later) integrate with fleetd/ctlstat or a service for compaction control of agents?
## 2026-11-18 ~03:10Z (turn, verbatim)
what do you think: i think for a controller the prose readback is more important, decisions, progress, summaries,... while impl/review  agents need more file contents, tool call results, ... this might affect how/what/when we compact?
if we want to give the controller control over its own compaction, we cannot run the session interactive, instead we need to connect via on TUI to some claude sdk server? our ctlstat server component would monitor the controller self-exit so compaction/readback can be run on it?
dont we have enough overlap between the controller-work, ctlstat (output estate state for informed decisions), ctlstat (TUI, session compactor/restarter/primer) so this should a get project?
## 2026-11-18 ~03:50Z (turn, verbatim)
`Compact early, at a semantic boundary, after the state is written.` why? we lose all prose context, cache is 90% free, we just need to prevent long tails? restarting from a 30k readback at 100k context makes probably no sense. depends also on how fast the context grows i think? how about a controller would write its own prose he wants to get read back? decide what to drop on the fly? or rather at compaction time when he knows a) the full past context b) the future plan.yml?  so he needs to generate prose the summarizes (a) and include forward oriented hints and reasoning for (b)? could  be a skill?
`Today's Sonnet implementers ran out of context after about two big units.` bug on brief and  return value!  they *could* and *should* continue as they neeed to do their work, at least to a semantic boundry - which might not be complete goal fulfillment. and  report *not BLOCKED*. `Bounded packages plus a living state file plus a fresh successor worked better than summarising.` agreed. e.g. also allow replying something like "done up to xxx, deferred for later yyy. my tips for sucessor are ... ", controller can prime a new session with list of files to read. or (previous nyxloom lifecycle work) we could fork a previous oriented state and just fill the new goal and successor brief. ideally single tool call from controller *if he has all information needed* - as this may entail "smart parsing/content selection" from the old agent session, maybe we have a skill for a agent to provide such a session excerpt/priming brief (needed full read files, important files as pointers, successor brief, already done, open things, ... - might even call like `ctlstat agent-finilization` to provide all data) that can *then* be used mechanically for a new session.
make it `agctl` for `agent control`.
incorporate in our controller/compactoon notes, run through opus for feedback
`runner.env.example` wrong naming schema, use `.env.xxx` so `.env.runner.example`. we want good sort and grouping.
i want to rebuild the devcontainer afterwards so just do the opus run then interview me and then stop
## 2026-11-18 ~04:05Z (turn, verbatim)
how do we do this with skills from ciu/cmru/nyxloom? afaik `cli-extended` might even provide a `install` for skills. i think original skill lives with each tool , our `agctl` CLI should install it.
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
## 2026-11-18 ~21:50Z (operator, verbatim)
> `Preflight: the wrapper refuses a luna launch at 98% or more and warns at 90%.` no, always run as long as it works, running into limit is ok, we can reset on demand. we have different harnesses, different subscriptions, different models to use. the controller should get info which providers can/should be used (e.g. use up remaining allowance near end of week to not let anything go to waste), thus which models are available. then choose a model and harness and do the task. i think this discussion/decisions got lost/not persisted? i think this was around the time you started to use pi for both deepseek routes/providers.
> (earlier same thread) in agents.md we dont want to reference specific `.codex2`, instead the script that handles everything.
-> actions: no refusing/warning preflight (limits information only); plan item ROUTE-REGISTRY (registry + allowance-aware picker); memory feedback-routes-run-until-limit-registry-2026-11-18; delta brief to the routes/limits implementer (scratchpad routes-limits-delta-brief.md, NOT yet applied: run ctl-routes-limits-2 still running).
## 2026-11-22 (interview answers, verbatim)

> "DeepSeek for reviews; Codex Sol xhigh for design decisions, harder impl to deepseek as well. then review via our sol session."
>
> "Yes, after review and gates pass"
>
> "there is no other controller, only you and me. detailed summaries at milestones."

-> Interpretation: Codex is the sole controller. Use DeepSeek for routine reviews; use one resumable Codex Sol xhigh session for design decisions and reviews of harder DeepSeek implementations. Merge after an independent review and all declared gates pass. Send detailed updates at milestones. Programmatic Codex invocations use CODEX_SQLITE_HOME=\"$HOME/.codex/sqlite-shared\" and CODEX_HOME=\"$HOME/.codex2\".
## 2026-11-24 ~06:20Z (operator, verbatim)
> MIT is fine.
> `fleetd work split ...` give me the options we have and recommendation why
> what came out of the iogovmon experiment/benchmark run?
-> licence: MIT for first-party code ACCEPTED (licence-audit branch goes ahead in T1).
## 2026-11-24 ~07:20Z (operator, verbatim)
> Still open for you: should the OpenAI routes' trailers drop "Codex"? yes, just write the model, same for claude/you.
> FYI controllers platform/assay/rollback are also close to 500k, might be time for your sucessor routine - let them reach a good boundry
> so now we have only untested the self-resume (`/clear` + send new successor prompt) that you would apply to yourself. but you could instruct a separate tmux/claude session to try this on itself, i have prepared a empty session `self-resume-test` you can talk to
-> TRAILER: model only on every route (OpenAI: e.g. `Co-Authored-By: GPT-6 Luna <noreply@openai.com>`; Claude: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`); T1 routes.toml carries it. Successor routine for platform/assay/rollback at their next clean boundary. Self-resume test delegated to session self-resume-test.
## 2026-11-24 ~07:59Z (operator answer via question dialog, cmru KI-141)
-> Equivalent survivors: a survivor justified in the triage ledger counts as dispositioned, operator-confirmed PER SURVIVOR (recommended a). KI-141 can close with the 3 KI-170 equivalents once each is confirmed.
## 2026-11-24 ~08:05Z (operator, verbatim)
> `It's an image build on this host, so it waits until pressure has stayed below 1 for two minutes;` - we should have `io.cost` in place and ioweight correctly configured so load should not affect other work. i think we only need to care about too heavy swapping.
> btw, v1001 seems quite loaded while r1002 is idle, maybe shift/add some work there as well?
-> stop line = memory PSI full avg10 >= 3 only (heavy swapping); no stricter waits. r1002 opened as a second remote gate worker.
## 2026-11-24 ~08:19Z (operator answers via question dialog)
-> host-setup dev-interactive + dev-buildkitd on dedicated dev hosts: KEEP AS IS (bounded only by dev.slice MemoryHigh; intended); P-plat-19d documents it (not the recommended option).
-> cmru declared preflight (P-core-13 D9): python3 -I -B (recommended).
## 2026-11-24 ~09:16Z (operator answers via question dialog, P-plat-19e memory model)
> Q1: "the containers inside the slices need to be limited so no runaway can disturb the rest. devcontainer needs to be protected from getting killed. oom kill should hit the load we run (gates/background)"
> Q2: Accept + backlog (fleetd freeze later).
> Q3 (defaults): "1 but do we really need to reserve 1280M for the host? question is how much could be sqeezed out during contenttion to swap, how much would we need to protect for responsiveness. we want to allow max possible RAM for our test load, just guarateee host core service responsiveness incl our future profiling hostobs"
-> per-container caps on every load container (spawner caps); devcontainer/cockpit protected from OOM kill; OOM must land on gates/background; no freeze yet (backlog P-fd-05); host reserve = MEASURED minimum for core-service responsiveness (incl. future hostobs probe), not a fixed 1280M; the rest may go to swap. Defaults (2) user.slice 64M floor and (3) OOMPolicy=kill on docker-.scope (dedicated-dev) treated as accepted (operator only commented on (1)).
## 2026-11-24 ~09:45Z (operator answers via question dialog, P-plat-19e r2)
> cockpit tier MemoryLow: "Keep 2.5G"
> default cap for uncapped containers: "i think `mdt-cockpit` / host part configures a default max memory for each container when nothing is set? 8GB is fine, we have enough swap. dont be restrictive, just protect the running rest."
-> DEV_INTERACTIVE_MEMORY_LOW stays 2.5G. No 2G watcher default: the existing host-setup docker-.scope default drop-in (today MemoryMax=12G, MemorySwapMax=16G for every container) becomes the per-container default at 8G MemoryMax (swap stays large); spawners may declare tighter caps; no MemoryHigh.
## 2026-11-24 18:2xZ (operator, on return): implementation routes
- From now on implementation runs ONLY on the Open Design bot accounts (codex-impl / opendesign-accounts.py on volker, github2) or the DeepSeek eco route (pi, deepseek-v4.1-flash-eco). No Sonnet (or other Claude) implementer fallback. Claude stays for controllers and Opus reviews only.
- Reason: save Claude tokens. When both Open Design accounts are at their cap and pi is busy, the package queues; it does not fall back to Sonnet.
## 2026-11-24 18:5xZ (operator)
- Implementers ALWAYS run as pi + DeepSeek eco (deepseek-v4.1-flash-eco) on the Open Design accounts volker/github2 (pi-impl.sh / opendesign-accounts.py start-pi). The codex-impl route is no longer used for implementation (running threads finish).
- Sub-controller models: assay stays Opus; rollback runs Sonnet (switched 18:56Z).
- tls-edge 4.0: no legacy compat; 3.x instances do not update to 4.0 via the installer (fresh install). KI-208 stays open for the clean cmru contract.
## 2026-11-25 03:4xZ (operator)
- Weekly Claude limit at 86%: go slower. Drain: schedule no new work that uses Claude tokens; running pi/DeepSeek runs continue; use the time for outstanding R2 on the hosts and for finishing items that need very few Claude tokens. COMPLETE PAUSE at 90%.
- How main reads the limit: the statusline JSON is teed to ~/controller/logs/statusline-last.json (rate_limits.seven_day.used_percentage; the backup is hooks/settings.local.json.bak-pre-statusline-tee). Reset: Thu 11-26 07:00Z.
- 03:5xZ addendum: the controller host gates slice takes 2-3 more jobs (R2/gates there too, the third host). DeepSeek is free: move 1-2 items from Sonnet to pi DeepSeek (e.g. easy final reviews). A sub-controller that compacts may switch itself to Sonnet. Cache TTL 1h: before it goes cold, compact, or keep alive if a reaction is expected within 3-4 keepalives.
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
## 2026-11-26 03:1xZ (operator)
- Open Design volker wallet TOPPED UP, usable again now: pi DeepSeek runs resume on volker (option 1; no rule change). github2 stays blocked until 2026-11-28 00:59Z.
## 2026-11-26 05:5xZ (operator)
- Still 98% of the weekly Claude limit, reset in ~65 min: nothing should go to waste. At 06:10Z (operator corrected "7:10" to "6:10 utc") start the held-back Sonnet and Opus tasks, reasonably serialized; running into the limit is allowed. If the limit is hit: after the reset, resume and finish those tasks, then proceed in the normal Claude token-saving mode (offload to Open Design DeepSeek pi and Codex luna).
## 2026-11-26 06:4xZ (operator)
- fleetd N2 approved as main recommended: on the controller host the same fleetd agent runs as a HOST service (not in the devcontainer), listening on a local unix socket mounted into the devcontainer; the client sends the same fleet-host-agent/1 JSON requests over that socket instead of ssh. No ssh key to the controller host. Remote hosts keep ssh + forced command.
## 2026-11-26 06:5xZ (operator, agctl views addendum)
- Option: A and/or B, but unsure that sending only changed data works well: old state may get forgotten or ignored. Define some info that is ALWAYS sent and other info sent on change. Focus on the core needs; keep things simple early.
- Defaults Q2-Q8 accepted, with one note: some info may be or become relevant for subagents too, depending on the topic they work on.
## 2026-11-26 ~10:00Z (operator, answered ~17:00Z)
- dev-interactive.slice memory: raise MemoryHigh 7G -> 8G and MemoryMax 8G -> 9G (Low stays 6G). Applied 17:05Z by main: /etc/mdt/host-setup.env (backup .bak-20261126-interactive-mem2) + systemctl set-property --runtime.
## 2026-11-27 ~00:38Z (operator, answer to the PSI threshold question)
- Adopts main's proposal: block new starts at host memory PSI full avg60 >= 10 (ignore avg10 spikes). Replaces the old full avg10 >= 3 stop line.
- thrashguard should figure into this: when to freeze, e.g. > 20.
- fleetd must honor PSI too, and possibly anticipate how PSI would change from a new job's RAM need (predictive admission).
- Codex will hit its limit soon; then wait for it to come back up (jobs queue, no substitute route).
## 2026-11-27 ~04:00Z (operator, on thrashguard/fleetd freeze design and token use)
- Freezing: freezing "the jobs causing pressure, not all dev work" is probably a bad idea; all was fine before the last job was added. If we know how much actual RAM is missing, freeze the "right" job (the one whose release covers the shortfall).
- Unfreeze when the cause has changed, not on a pressure number: agreed.
- A frozen job is NOT automatically stopped and rescheduled: it depends on how far it got, whether partial results can be used (else valuable work is lost), and whether other compute hosts are idle. If they are busy too, waiting "frozen queued" on the host is fine.
- Tokens: use codex only when really needed; we burn Claude tokens too fast. Do some reviews via Sonnet. Focus on the most important sessions instead of advancing all at the same time.
- Codex luna plan: use up the WEEKLY limit (the 5 h limit will be hit 1-2 more times until then), then use the available reset.
- Claude weekly at 04:00Z: 18% used ~21 h after the 11-26 07:00Z reset.
## 2026-11-27 ~05:23Z main decision: 19m topology (design note round 4)
Option A chosen (read-only sample, reconfigure only at boundaries; a changed unit is unproved for that step; user.slice floor may stay untested, documented as KI) over B (in-place patch + dirty marker). Reason: each topology High since round 2 came from the previous fix holding 3 copies of a churning leaf set; operator keep-simple rule. Harness fix first; review only a green head.
## 2026-11-27 ~08:3xZ main decision: fleetd C3a final-review rulings
- F1: required host policy key max_upload_store_bytes (no default); put refuses at stored+in-flight+new > bound or disk floor; counted from disk under the reservation lock; retention/GC = new FD for C3b.
- F6: error replies carry an `error` object, success never does; non-zero exit_code on success is data (/1 unreleased).
- F7: done-count scan bounded by a documented constant; above it done=null with reason; incremental count = FD.
- No Opus pass (narrow rulings); fix delta closure-checked by the resumed sol xhigh thread; Opus only if sol disputes a ruling or finds a new H.
## 2026-11-27 ~10:0xZ main action: Codex .codex2 weekly reset redeemed
- Weekly limit hit ~09:55Z ("try again at Nov 30th 9:25 AM"). Per the operator 04:00Z order (use up weekly, then the available reset) main redeemed the one full reset (Weekly + 5 hr) via the codex TUI /usage. After: 5h 100%, weekly 100%, 0 resets left. The next weekly hit waits for the scheduled reset.
## 2026-11-27 ~16:1xZ OPERATOR: Open Design volker usable again, flat for 7 days
Verbatim: "opendesign volker is usable again, should be usable flat wihtout limits for 7 days. use it for impl and review, max paralleism on it. our subcontroller are still running on claude sonnet, can we switch them to pi with opendesign deepseek as well? do we have support for pi for the controller self-compaction we now use with claude and hooks? things i should test? or can you test yourself starting a tmux and pi in it?"
- Main: until ~2026-12-04 impl AND review default = pi + DeepSeek v4.1 flash eco max on Open Design volker (`PI_ROUTE=deepseek-pi-volker scripts/controller/pi-impl.sh`, pi-review.sh likewise). Codex luna/sol on .codex2 becomes second route (in-flight threads finish there). Sonnet held slots only where pi cannot do the job.
- Parallelism: as many pi jobs as the devcontainer holds (cap 12 GiB) under the PSI stop line (full avg60 >= 10 blocks new starts); start at 6 concurrent, raise while PSI stays 0.
- pi as sub-controller harness: being evaluated by main (tmux test), see HANDOFF.
## 2026-11-27 ~16:0xZ main: volker 402 coding_plan_exhausted (reset_at 2026-12-03T03:07:47Z) right after the operator flat note; fallback Codex .codex2 cap 4; operator asked about wallet top-up.
## 2026-11-27 ~19:08Z (operator)
- Operator started a 2nd game server on this host, raised wings.slice memory.min and lowered the devcontainer memory.low. NO further load on this host: resume only the stopped in-flight jobs, no growth beyond them; heavy work (gates, builds, campaigns) stays on v1001/r1002.
- Routes to save Claude tokens: Codex luna (.codex2, after its reset) and Open Design accounts ONLY. No Claude subagents (Sonnet/Opus) for impl or review; reviews go to sol xhigh on Codex or pi DeepSeek on Open Design.
- Open Design github2 usable again in ~6 h (API reset_at 2026-11-28T00:59:09Z).
- volker was supposed to have reset already but has not (API still 402, reset_at 2026-12-03T03:07:47Z): wait. If it becomes available, MAXIMIZE it: 7 days flat free (max parallel impl + review on pi volker).
- main runs a detached probe of both accounts every 10 min: /home/vscode/controller/od-probe/status.log; <acct>.ok appears once usable.
## 2026-11-29T07:22Z (operator, to main, verbatim)
"try sonnet first after deepseek before you resort to opus."
-> ladder: pi DeepSeek github2 -> Sonnet -> Opus (Opus very seldom). Main reading: a step above DeepSeek is per case, sub-controller asks main first.
## 2026-11-29T15:20Z main ruling FD-068 (core batch 1)
FD-068 accepted narrowed: no stop protocol; fleetd refuses exec- and host-mode lanes; FD-068/069/070 then block only those modes. Executor key stays false until FD-067 closes and run-gate 25.11.0 is deployed. Reported to the operator; revert on objection.
## 2026-11-30T07:18Z operator (main pane, verbatim)
"i have reset opendesign github2 and it should be usable again."
-> verified by probe (http=200, 07:18Z). pi DeepSeek github2 is the implementation route again (ladder unchanged); pauses of platform and rollback lifted; Claude implementers end at their next clean boundary.
## 2026-11-30T23:40Z operator (rollback pane, verbatim; verified by main in ~/.claude/history.jsonl, session 172665b9)
"`two python3 calls in the devcontainer` calling python itself isnt bad, we have python for a reason. the problem is running tests and application parts in the devcontainer which belong in containers. using python to help you get thigns done, analyzed, prepared, ... is not wrong. it depends on the use case.

`vm-lab sets the swap limit equal to the memory limit, so the container can't swap` - cant a VM be swapped out by the native OS just like any other process? explain how a VM differs. consider we want to run several VMs overcommitting on the existing RAM."
-> Python in the devcontainer is not a breach by itself. The ban is on tests and application/project code that belong in containers; helper, analysis and preparation Python is fine. Supersedes "No python3 in the devcontainer" in briefs. Block v2 wording and the platform command guard -> platform. VM overcommit question: rollback answers; no new main grant.
## 2026-12-04T04:2xZ operator (rollback pane, verbatim; main controller unavailable, rollback TAKES OVER independently)
"main controller is not available. you take over independant of main, responsible to advance debian rollback.

next goal is creat the image for physical installation , with secure boot support and support to have `debian-install-v2` run - where do we need to add support to create our desired swap partiions at the end of the disk?

get oriented and interview me."
-> Interview answers (recorded whole in rollback/PLAN-2026-12-04-layout.md §0, questions verbatim in the pane log):
  1. minimal root: "how about our installer creates a minimal root partition e.g. 10GB (just like the debian cloud image we install on our netcup VMs), then there is lots of remaining space on the disk. the later running `debian-install-v2` could then follow the existing path ext4 partition (create new partitions in the end, grow the root partiion), but all depending on the configuration given to `debian-install-v2`"
  2. root size from dr-install.conf ROOT_GIB, default 10.
  3. swap partitions created by debian-install-v2 "if config say so just like in previous ext4 scenario".
  4. first-boot v2 failure: leave the minimal root and report; a later rerun resumes.
  5. Secure Boot: signed chain (shim + signed grub) in the INSTALLED system; OVMF SB vars in vm-lab.
  6. one CIDATA stick carries dr-install.conf and cloud-init's seed.
  7. the image is agnostic of v2: "dr-install images should be agnostic of `debian-install-v2`, instead just allow running a cloud init custom script, just like we do on netcup installations where we afterwards start `debian-install-v2`" - the first-boot script comes from the stick's cloud-init seed.
  8. layout track FS-agnostic, ZFS root joins on the same track via a separate installer image; interactive btrfs-vs-zfs image is a future flavour.
  9. benchmark (WP-10 P3 on btrfs) deferred to a later package.
-> Also: first-boot password behaviour ("a new root password is generated and shown on each boot until the first root login") = ok; the API-key build option does not apply to debian rollback.
## 2026-12-09 05:1xZ — operator, verbatim (mid-turn, during the boot investigation)

"maybe you can do the VM work on our hosts v1001/r1002? there are more ressources. otherwise do not be afraid to
run into swapping, paging is intended"

Derived decisions:
- **Guest work may move to v1001/r1002**, or stay local; host choice is the controller's, not a blocking question.
- **Paging is ACCEPTED.** The local start guard's `MemAvailable >= 3.5 GiB` floor is not a refusal against this
  instruction: `bin/start-guest.sh` now honours `DR_ALLOW_PAGING=1` (keeps only the PSI stop line). Used on both
  2026-12-09 boots.
- **Measured, for the record:** v1001 and r1002 each have 4 cores and ~6 GB available and **no KVM** (`/dev/kvm`
  absent, 0 `vmx`/`svm` flags) and no `vm-lab-qemu` image, so a guest there is TCG with more RAM, not faster.
  The 05:20Z local boot ran at near realtime, so local RAM was NOT the constraint this time.
## 2026-12-09 19:5xZ — CORRECTION: reviewer routes (operator pushed back, he was right)

Operator turn, verbatim:
> "first impl does self-review. `all automated reviewer routes are dead again` no, openai github2 has credits.
> use it via pi should work. otherwise use pi opendesign volker."

DECISION DERIVED — **my "all automated reviewer routes are dead" claim was WRONG for github2.**
Root cause of my error: I probed readiness with `HOME=~/.pi-codex-<acct> pi auth check`, but pi selects the
profile with **`PI_CODING_AGENT_DIR`**, not `HOME`. A `HOME=` probe reports `credentials_not_configured` and
looks exactly like a dead route. Measured correctly at 19:5xZ:
  `PI_CODING_AGENT_DIR=~/.pi-codex-github2 pi auth check --provider openai-codex --json` -> **ready, oauth**
  `PI_CODING_AGENT_DIR=~/.pi-codex-volker  …`                                            -> invalid, invalid_state
  `CODEX_ROUTE=sol`                                                                     -> 401 token_expired
**Therefore: use `PI_ROUTE=openai-codex-github2` for reviews.** volker needs an interactive re-login; `sol` needs
`codex login`. Memory `reviewer-routes-all-expired-2026-12-09.md` CORRECTED in place.

SECOND ERROR, mine, fixed: I first launched this review with **`pi-impl.sh`** (it printed
"run mode implementer (default)"), which has a WRITABLE toolset and could have moved the head under review.
Stopped it (my own launch, wrapper pid 453782) after confirming the worktree was still clean at `0f5287e7c`;
relaunched with **`pi-review.sh --account github2`**, which says "run mode review (caller)" and enforces the
read-only tool set (`--tools read,grep,find,ls`, no shell, no writer). **Reviews must always go through
`pi-review.sh`, never `pi-impl.sh`.**
## 2026-12-18T10:30Z — operator: full vbpro repo sweep, history clean, and the MSI route

Verbatim excerpt: "`the repo has no releases, you can do that` [rewrite history] ... what is more
concerning is that there maybe other files/data commit from other proejcts in vbpro which need:
- removal from git history/commit - refactor into a safe demo `.sample.` file, e.g.
`config.sample.toml` - create/update `.gitignore` for live config e.g.
`/workspaces/vbpro/awscheck/config.toml`. also generated content like `awscheck/instances.txt`
should not be comitted. run a thorough check for the whole vbpro repo and refactor things,
clean git side. lets work on the wrapper/transform that configures at install — my
recommendation or custom clients afterwards, whatever solves my msi issue (install as service
with my settings and connect to my host). FYI there is no main controller. it is just us and
some sibling sessions for other projects"

Follow-up verbatim: "make it `fapi_email_service.sample.ini` to keep the extension in place correctly."
(-> sample files keep the REAL extension: `<name>.sample.<ext>`)
Follow-up verbatim: "`Two secrets survived...` which are those? consider refactoring to externalize
to config file" (-> done: both now read git-ignored config files; done, not env-only.)

DERIVED / BINDING for this role:
1. Rewrite history freely in vbpro (no releases, no consumers). Done + verified on a fresh clone.
2. **The four leaked credentials MUST BE ROTATED** — the operator still has to do this (AWS key,
   fapi api_key, webLog API key). Removing them from history does not undo exposure.
3. Live config pattern everywhere: `<name>.<ext>` git-ignored + `<name>.sample.<ext>` committed.
4. Generated output (e.g. `instances.txt`, `swap_benchmark_results/`) is never committed.
5. NO main controller exists — this session reports to the operator directly; no MAIN line.
6. NEXT PRODUCT UNIT: MSI — install as a service, with our settings, connecting to our host;
   wrapper/transform OR custom clients, whichever actually solves it. (U1, was blocked, now unblocked
   in direction; the mechanism still needs the U0 investigation before implementation.)
