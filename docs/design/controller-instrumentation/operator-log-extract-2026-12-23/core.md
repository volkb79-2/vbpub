# core: 7 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-11-12 (operator interview 3 on design rev 2/3, verbatim)
> `It is re-checked when another instance finishes or a RAM need changes` the local service should check PSI continuously and react accordingly - while useful CPU usage stays high no reason to act.
> `performance fits are per lane and hardware flavor and never pooled` ? a lane has nothing to do with a hardware flavor. a lane only defines basically the RAM needs and wall time for a normalized compute performance. `fleetd` knows the host performance (we ran geekbench and know the single multi scores), it can extrapolate wall runtimes. fleetd knows all running jobs and free ressources on managed hosts and can distribute runs with selected candidate lists per host. goal is to saturate CPU, so e.g. place higher RAM jobs on a host with more RAM so a host with less RAM can still run jobs requiring less RAM. we do know the RAM need per candidatate afaik, so far we planned to mix low and high RAM candidate in parallel execution to get a average RAM need.
> `4. Leases:` need to revisit, sounds bad.
> "the daemon decides nothing" - except if given rules to act on.
Q wall-time model: "start with finding out what geekbench scores mean (*2 means half time?) . otherwise (1). wall time estimation is not so relevant, handling RAM is key ."
Q candidate placement: "Mix + route big ones (Recommended)".
Q dispatch/failure model: "i need explanation why when how to decide. what do we try to solve".
Q guard: "(1) but what would protected lane cgroups be on a runner host? if we want to prohibit thrashing, what would we want to observe? `memory.pressure`? `io.pressure`? try to keep it simple and effective".

## 2026-11-24 19:4xZ (operator, answers to main's analysis)
- Host memory: re-measure with a SQUEEZE TEST: inflate a dummy container step by step, keep it in anon (raise its memory.min), observe what the OS pages out and how long core services stay responsive and do their job. Use scripts/damon-analysis (DAMON) to measure the hot set of core services while they are in use; warm pages may be paged. Main's proposal adopted: pressure + ssh latency are the hard criteria, refaults informational; floors from DAMON; re-check the margin; third run at a lower reserve. Operator expects more can be squeezed into paging.
- FYI injection: YES. Sub-controllers mark FYI lines in a file; main's hook attaches new ones to main's next tool call (labelled peer data), no wake-up. Platform builds it after 22a.
- Reviews: r1 (first-round) reviews run on pi + DeepSeek eco (the other Open Design account than the implementer). Final review per package: Sonnet for easier packages, Opus reserved for hard/risky ones.
- Yield block v3: state the overall goal and why, split the package into subtasks, yield at subtask boundaries once ctx >= ~120k, hard cap 250k, priming brief with file:line pointers. Plus run the planned graphify trial (https://github.com/Graphify-Labs/graphify) and measure how implementation (orientation tools/ctx to first edit) changes.
- settings.local.json hook swap: OK; main applies the 05+22a list after 22a merges.
- CONFIGURABLE, no magic values: context thresholds (inform/urge/force/grace, yield thresholds), the review-routing policy (which route/model for r1 and final, easy vs hard/risky criteria) and similar knobs live in one config file, not hardcoded.

## 2026-11-26 01:5xZ (operator)
- Sub-controllers SELF-COMPACT (compact-resume.sh on their own pane, as main does); main does not compact them.
- hostobs: GREENLIGHT NOW for the Opus final review (P-11(b)) and the development it unblocks; direct fixes allowed.
- Rust branch coverage: if cargo-mutants covers what we need, no need to revisit.
- /compact quirk: pasted text that includes the command is ignored as a command; the command must be TYPED (it turns blue), then the payload may be pasted.
- CPU normalization: we may choose another default score; asked how Geekbench 7 is calibrated (which base CPU). Record the Geekbench version used for each score. Hosts without a record: record raw CPU time + processor, so a score can be derived later.
- assay plan residual Qs (GB major, idle/finish hangs, endless-loop label, timeout carry-over): as recommended.

## 2026-11-26 02:2xZ (operator)
- CPU normalization unit: CONFIRMED assay proposal. The recorded Geekbench major own reference machine = 1.0 (GB7 2500 single-core = AMD Ryzen 7 7700); 1500 retired. ref_cpu_s = effective_cpu_s x single_core / baseline_score. Store raw CPU s + CPU model + GB major + score + baseline. No cross-major comparison; unit major = 7. No record -> raw CPU + processor model only.
- /compact bug report: add the paste note (a pasted block whose first word is the command is not recognized as a command).

## 2026-11-26 03:59Z (operator)
- FYI (docker stats pasted): r1002 runs 7 gate containers (assay backfill shards 25/29/31, controller suite, cmru R2, gate-full, ciu shard 3) and v1001 6 (assay shards 27/28/30, ciu shards 0-2). RAM may be fine if nothing pages, but it is inefficient because there is not enough CPU. Meanwhile no R2 shards run on our (controller) host. "This is what fleetd should solve."
- Main measured at 03:59Z: r1002 and v1001 have 4 cores each, load ~14, CPU PSI some ~90%, memory full ~0.2-0.5. The controller host has 8 cores, load 3, CPU some 4%, MemAvailable 3.3 GiB, memory full 0.7.
- Main acted: no new placements on v1001/r1002 while load > 2x cores; the controller host takes up to 3 R2 jobs now (2 assay backfill shards + core's cmru R2 rerun), with memory full avg10 >= 3 as the stop; nothing live is killed. fleetd requirement (core P-fd-05): CPU-aware placement across every worker, including the controller host.

## 2026-11-26 05:02Z (operator)
- Placement: the optimum is planning ONE more job / potential core use than the cores available. IO phases of one job are used by another, and no RAM is allocated for nothing. RAM is usually the scarce resource. If shards take little RAM, 5 jobs on a 4-core host is perfectly fine. (Supersedes main's 04:00Z "load > 2x cores" hold.)
- Lane inventory schema: if newer versions exist, advance run-gate to accept them; no legacy/compat. (Main: only version 1 exists today, assay cli.py:5095. When assay bumps it, run-gate moves to the new version only, no dual support.)
- agctl idea: agctl offers consumers what information it can provide (sources, hosts, sessions, harnesses, ...); a consumer creates a profile and gets condensed information for it. Not sure yet how to integrate several Claude instances getting different views via hooks with no extra tool call.
- Budget at 98%, ~2 h to the reset: free to use all of it and run into the limit; resume after the refresh. Still go slow on Claude: Opus only when really needed, otherwise Sonnet; mostly pi DeepSeek on Open Design volker. Codex github2 luna max is allowed for shorter, well-specified tasks (export CODEX_SQLITE_HOME="$HOME/.codex/sqlite-shared" CODEX_HOME="$HOME/.codex2"). Main stopped the 99% FINAL STOP watcher; a one-shot cron at 07:04Z resumes main, which restarts keepalive and sends RESUME to the six.
- Asked: does sub-controller self-compaction work now that main no longer does it?

## 2026-11-26 05:39Z (operator, interview)
- tls-edge: hopes not much more is to be done. Answer: maintenance after 4.0.1; STOP the Jitsi/Fluxer demos on r1002 after 4.0.1 acceptance (keep the ACME volume and checkouts).
- Use 2-3 luna (Codex github2) sessions in parallel; the tasks just need to be well specified. Keep working autonomously for the next hours and advance all discussed projects.
- First when slots are short: fleetd placement (core P-fd-05).
- Controller host: things run in dev-gates.slice, cpu.max 600000 100000 (6 cores). Planning for usage of 6 is fine; CPU is weighted and yields fine. RAM is the REAL issue on this host: preferably only small footprints; watch thrashing; ensure that on OOM the devcontainer (dev-interactive.slice) is protected and test containers get killed first. Check with host-escape.

# ---- INTELLIGENT ATTRIBUTION PASS, 2026-12-23 (CTL-163) ----
# These sections were previously TIE/keyword-free and are attributed here BY READING EACH
# SECTION'S DECISIONS, not its keyword count. One section routinely carries more than one
# project's decision, so the same verbatim text may appear in more than one project file.
# Index (tracked, not git-ignored): docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md

# 3 section(s) from the intelligent pass.

## 2026-11-12 (operator, late) — verbatim
> `Image rollback: tester-unified:local is back to the old image (pytest 9.1.1) ...` - if this isnt a bug in new pytest, the solution is rather to change the tests than to revert pytest!
> `t3-pwmcp-v1.64.1-r7-r2.b-run-gate-pwmcp-r2-0a2dd64f-... 104.49% ...` - pwmcp often still only uses a single cpu. cant we run multiple instances for remaining candidates? `It stays at three workers, because the memory guard refuses a second instance.` sounds like a real design bug to fix: a) if i start 3 instances with 1 worker should yield (about) the same RAM usage as 1 instance with 3 workers. b) we plan for RAM overcommittment. c) KSM should be in place working.
> `The old program-dir plan.yaml carries a "moved" header and is a stale copy.` - just remove old things, dont keep around clutter.
> deepseek router might be out for the next days, rely on luna and sonnet.
> `I need your OK before purging the program-dir scratch` ok if we have everything valueable in the repo
> i remember you noticed some installation/rollout wasnt possible as you missed a socket or service for cgprofile ( cockpit CGPROFILE gap?) . maybe you need to write down all requirements/dependencies for all tools/ host setup how they interact (mdt docs should mostly have it? maybe it needs a more machine-consumable version?). so you know what you have to change on a host so things work. as you have control over r1002/v1001 think big and change things to achieve the needed setup. rebuild/redeploy new version should fix things easily?

Earlier same day: operator answered the routes question: "both luna and deepseek via opendesign (through codex/opencode) has been restored. resume sessions" (luna was; deepseek still 402 when probed 10:00Z).
## 2026-11-24 ~06:20Z (operator, verbatim)
> MIT is fine.
> `fleetd work split ...` give me the options we have and recommendation why
> what came out of the iogovmon experiment/benchmark run?
-> licence: MIT for first-party code ACCEPTED (licence-audit branch goes ahead in T1).
## 2026-11-29T15:20Z main ruling FD-068 (core batch 1)
FD-068 accepted narrowed: no stop protocol; fleetd refuses exec- and host-mode lanes; FD-068/069/070 then block only those modes. Executor key stays false until FD-067 closes and run-gate 25.11.0 is deployed. Reported to the operator; revert on objection.
