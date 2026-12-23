# hostobs: 6 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-11-15 ~05:50Z (turn 4, verbatim) + interview answers
keeping the original goal prompt is probably needed just for the non-interactive/targeted agents runnning and not the controller. the controller has its plan file and the goal usually shifts.
`(ssh, docker, containerd, journald, 544 MiB in total)` seems quite much. we would just need to protec the *hot* working set of those which might be less? the only goal is to keep the host respoansive even when our load causes thrashing.
also resume work on hostobs (new daemon side also for cgprofile?) interview me
if i would like use `/login` with pi to link the openai subscription, can you still use pi for both opendesign/deepseek routes? or do we also need separate profiles/configs or so?
`What Codex keeps: it keeps user messages verbatim and drops assistant messages` - so that makes readback redundant? we just need to use the readback if we would otherwise lose too much. you need to handle this smart, setup things correctly. `steer with compact_prompt`  - where should the steering command come from, how is it found?
proceed with work on assay when R-1 passes other tests and review, the R2 run is async.

Interview answers: hostobs order = "M1 collector import first, spikes in parallel (Recommended)"; cgprofile = "Keep plan v4: cgprofile 3.x until 1.0, hostobs takes over at M5 (Recommended)"; HP-D1..D10 = "Interview me on them now, in the next round (Recommended)"; routing = "read (pwmcp maybe) `https://www.vals.ai/comparison?m=claude-sonnet-5-5,claude-opus-5-5,deepseek-v4.1-flash-1017,openai_gpt-6-luna,gpt-6-sol` so you can make good model choices luna vs deepseek. so maybe the harder problems should even go to deepseek? review with the other model. final package series review with opus."

### interview round 2 answers (2026-11-15 ~06:30Z)
Hosts: update both in place to newest tools; clean reinstall only r1002 at hostobs 0.1.0 (recommended). iogovmon: install on r1002 now for 48 h acceptance. io.cost: operator asked "explain 1 vs 3, what insights did we get from the study measurements?" (answer given in chat; decision still open, default = option 1 known issue + iobench track). hostobs impl route: pi/DeepSeek implements, Sonnet reviews, luna spot-reviews judge-critical crates, Opus final series review.

### 2026-11-16 ~00:30Z interview answers (verbatim, AskUserQuestion)
Tracks (parallel, besides hostobs): "assay backlog + Rust, gate family, pwmcp".
Luna: "spend for easy-average impl and wait for weekly budget depletion. then use `/usage` to spend a reset. then resume the aborted sessions."
Concurrency: "4-5 after v1001" (set up v1001 as remote gate worker first, then run 4-5 tracks: 2 gates cockpit + 2 on v1001).
Releases: "do backlog and fold in bugs, use r1002/v1001 for live acceptance/deploy tets, then release at your discretion."

### 2026-11-16 ~04:30Z (operator turn + interview answers, verbatim gist)
Turn: "`following your rule to fix tests and lane declarations rather than the toolchain` explain when i said that or how to interpret. we want to solve root causes and improve our tools as needed to make elegant, efficient and at right boundry choices. interview me" / "`budget is the slice's 5 GiB high mark` why do we have a 5GB high mark when we only have to reserve about 500MB for host services? do we need a high mark at all on a system which is running pure-dev/pure-tests anyway through fleetd?" / "`stopReason: length at 323,748 ...` maybe this was a good time to test start a fresh session from prose readback with the original goal included / what is left to do?"
Answers: Lane boundary (judge in image vs run-gate provides judge vs command lane): "compare 1 and 2, flexibility, speed, ..." (comparison owed). Slice limits: "1 but rememeber to plan and allow memory overcommit from the running test, so paging needs to happen by design. explan how in scenario 3 `one runaway lane can push the global OOM killer into a host service`?" (= no MemoryHigh, MemoryMax = RAM - floors; overcommit/paging by design; explanation owed). pi readback: "Both, state file feeds it".
Correction recorded: 'fix tests not toolchain' (2026-11-12) was about the R2 guard design bug only; it is NOT a general rule; boundary choices are decided on root cause and tool quality.

### 2026-11-16 ~06:20Z (operator turn, verbatim)
"`I recommend run-gate providing the judge.` agreed." / "prepare for my `/compact`"
=> DECISION: run-gate provides the judge (mounts the assay source/wheel into any language lane container, sets PYTHONPATH; lane declaration `judge = "assay"`-style one-liner; verdict records the assay commit). hostobs keeps the interim command lane until that run-gate feature lands, then migrates. Package: run-gate backlog item + design review first (RG-n, ids unique across origin+worktrees), then pi/Sonnet implementation; also fixes the self-qualification receipt/remote-checkout problem family.

## 2026-11-18 ~00:10Z (turn, verbatim)
fleetd host side agent: we talked about a monitoring of the remote host running jobs to abort things on thrashing, monitor PSI,... report stats/progress. search history.
can fleetd only run R2? how about other lanes as well? offload anything seems like a good idea?
`verify the mechanics in about 10 to 12 hours` do so. why 2-hour windows and not 1-hour? isnt the point to see iogovmon reactions to change in host io performance? how about we fill major part of disk with a few big files (80%) , then simulate docker/repo work, small files, overwrites, fill to 95% or so. this would test our theory.
`hostobs. I recorded your two consumers as topos and cgprofile, its successor. hostobs's own docs do not name them, only that the topos sampler is its basis.` - search for other claude session and in this ones history discussing hostobs. also if there open worktrees for it. might be related to topos discussion.

## 2026-11-18 ~01:25Z (turn, verbatim)
what means `freezes the job with the least progress per RAM`? why is that the best option to select?
`invalidates any candidate frozen mid-run` why? only if it turns out error? freeze should be harmless.
explain how `cgprofile guard` would work - the monitor needs to run protected, not as a CLI. very small footprint. why i thought of agent/daemon. reusing hostobs might be smart as we usually have profiling for running jobs anyway. on the other hand, a very small rust monitor for PSI (and what else) seems a valid alternative? the question is should have fleetd/ctlstat a companion agent it talks to, e.g. gathering progress on jobs? we need to clear up boundries between our tools.
`Consumers named in plan v3:` explain how/why each would use hostobs.
`two-slot gate-run.sh` why only two, should be configurable. e.g. on r1002/v1001 we probably can run 3-4.
iogovmon: theory is also that even delete **without discard on filesystem** causes blocks to stay counted as used for the VM hoster thus performance also degrade. shoud also be tested. `run takes about 26 hours:` consider far more frequent probes to speed up testing.

## 2026-11-24 ~06:45Z (operator, verbatim)
> `Which commit trailer should pi runs carry` maybe we should have a more generic trailer , the model used is only relevant i think. otherwise make it simple.
> as the you and the subcontrollers are running as interactive sessions, our self-guided external compaction / successor-prompt canot not , correct? what is the best way to handle things for now when i am not here to do manual `/compact` with a given guidance prompt? do we have everything in place right now? what is our plan? btw, the sub-controllers are running each in a separate tmux session. would this help you to control them "interactively"?
> if i start a new session named `vbpub-main-controller`, what happens in between when the old `vbpub-main-controller` is gone, the new one not yet up and a sub controller wants to reach you? you said i should do this anytime, but you didnt update state and successor prompt after every message you got from sub controllers, right? so that would have lost information/state, correct?
> on `vbpub-hostobs` claude instance i just did `/clear` and enter the successor prompt ...
-> TRAILER: model only, harness irrelevant: `Co-Authored-By: <model display name> <noreply@<model provider domain>>` (e.g. DeepSeek V4.1 Flash <noreply@deepseek.com>); routes.toml carries it per model. HOOK: post-compaction read order made role-aware (main controller vs each sub-controller vs other sessions).

## 2026-11-29T07:21Z (operator, to main, verbatim)
"as accounts  openai github2 and opendesign volker are exhausted , you should use opendesign github2 now for impl and review, special hard case for opus very seldom."
-> impl + review: pi DeepSeek on Open Design github2. Opus: allowed again for a special hard case, very seldom (replaces the 11-27 no-Claude rule only to that extent). Main reading: a sub-controller asks main first, per case; hostobs still never runs the claude CLI itself.

## 2026-11-29T17:00Z main ruling hostobs-v0.1.0
Deferred: waits for the same operator host-load answer as run-gate 25.11.0; hostobs has no R3 canary lane, no waiver given.

