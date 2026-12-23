# agctl: 9 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-11-18 ~03:50Z (interview round 1+2 answers, verbatim; AskUserQuestion)
Cost basis: "Subscription usage windows (Recommended)".
Ceiling: "1 but same soft steering, infrom the agent/controller on current context window. it can decide to continue to finish some tasks to get a clean semantic boundry. `agctl.toml` or so holds the config (can our hook read the value from there?). isnt the growth speed (context increase per turn) relevant as well what is efficient to do?"
External /compact: "1, 2 planned for after resume in new devcontainer. add to plan.yml ."
First slice: "Contract + finalize + prime fresh (Recommended)".
Priming approval: "1, also a "debug/learning" mode in the beginning, controller carefully monitors the results of the steering and actions we do (or outsourced to another agent providing feedback)".
Project home: "1, keep `nyxloom extract` as is separate project for now, we might re-implement some things  for agctl with rust, session extract with python is slow."
Experiment: "Let it run unattended (Recommended)".
After rebuild: "agctl first slice, E6 + collision test, thrashguard design note, iogovmon results + tooling import" + other: "assay for rust, hostobs work + binary protocol, backlog/fixes for ciu/cmru."

## 2026-11-18 ~05:50Z (turn, verbatim)
`Is fix-cancel-flake's deletion fine? It was already merged, so I removed it with the rest.` ok
`Should I keep 2 gate slots locally, or raise CONTROLLER_GATE_SLOTS` set 3 , use v1001.

we are in a new mdt-cockpit here. might be time to rollour the new devcontainer and host services to v1001 as well. do on v1001 as you see fit any time to proceed with anything.

hard ceiling should be 500k for impl agent, configurable for agctl. i currently have set autocompact to 600k i think. if our expeirence says 300k is enough for a impl agent that fine as well. soft steering only for now. for the controller we need to be more generous i think for now until external compaction can be done,. 

1-3 ok do it  [1 release vmscreen now; 2 enable pwmcp OCR sidecar; 3 PWMCP-54 egress policy]
4 build per-session context  [PWMCP-10]
5 explain  [PWMCP-39 variant wheels]

## 2026-11-18 ~22:50Z (operator, verbatim)
> `You can't get a last reply before a compaction. Compaction triggers inside the harness between tool calls, and no model turn is allowed after the trigger. The hook can only run a script and add text to the summary prompt, so the "last reply" has to be written earlier` add this to our findings. this means we really cant use auto-compaction safely now. - `writing the HANDOFF update after each merge batch or operator turn, not only when a pressure note arrives.` that means 1 extra tool call each time, correct? all bad. self-writing the continuation/readback-prompt and synced plan.yaml update *once* followed by termination and external fresh session is the right way. what are we missing to get this working for a currently interactive controller session? we would need our own TUI to pass the messages between the controller session(s) and the user, correct? the instanciation of a follow up session. seems to we need to work on agctl soon
-> FINDING (measured 2026-11-18): the 22:00:40Z auto-compaction was precomputed at 21:37Z (PreCompact hook fired 21:37:01, boundary 22:00:40 'precomputed': True, durationMs 67); HANDOFF.md was last written 21:21Z, so the state on disk lagged the compaction by 39 min and everything after was only in the summary. No model turn exists between the trigger and the compaction; the hook can only run a script and append text to the summary prompt. Consequence: auto-compaction is not a safe handover path for the controller; the safe path is ONE self-authored handover + plan sync, then termination and a fresh session (agctl design section 4/6; AG-1 priority raised).

## 2026-11-24 ~10:50Z (operator; main controller summary, near-verbatim)
- Unused connectors/plugins (Gmail, Calendar, Drive, Higgsfield, Miro, Claude Docs, easel) and unused skills "can probably be disabled. how can we do this?"
- Compaction package: probably nothing to do; /compact can only be guided.
- MEMORY.md stale lines: "needs continuous but efficient cleanup. who when? we only need forward oriented state i think. otherwise archive. make mechanical what is possible - agctl?"
- HANDOFF.md: archive (same as done-backlog archiving); agctl could inform when thresholds are reached.
- resume-read.sh <role> (one tool call prints the right slices): "perfect do it".
- Also consider how pi and deepseek work in the controller role (not only Claude Code compaction).
- Keep the reasoning/cost calculation for the controller. Policy: at 200k INFORM to reach a voluntary stop for compaction at a semantic boundary/good compaction point; reminder at 250k with increased urge; FORCE the agent to yield at 300k (allow a few more tool calls to finish up).
- Keep-alive only once we have the watcher (an AGENTS.md rule did not work well: scheduled wakeups not cancelled, wrong intervals).

## 2026-11-29T17:38Z operator (to main, verbatim)
"`tell agents their context size regularly, make high the default and fix the delayed hostobs messages.` - we dont want a controller to actively monitor sessions (except for research/monitoring how our instructions/compaction/orientation work), instead we need mechanisms in place for agents to receive the information by itself. for claude code it works with hooks apparently. what can we do for pi? we do have tmux available. it woudl be great if e.g. `agctl` could provide information and work  mechanically, we dont want extra tools call."
-> binding: no controller monitoring of agent sessions (research excepted); context information and yield handling reach the agent mechanically, without extra tool calls. Main proposed (answer in pane): pi extension now (same role as Claude hooks), wrapper chains successors and handles stalls, agctl owns the shared policy later; open for operator: agctl now or later (default later).

## 2026-12-13 ~11:0xZ — operator: agctl/controller-scripts takeover (verbatim)

Turn 1: "get oriented and read `scripts/controller/docs/ROUTE-SELECTION-FINDINGS-AND-PLAN-2026-12-13.md`
to get oriented what we want to work on, also question `CTL-40 bash freeze`. you should work in a
worktree. lets finalize the plan/goals. the challenge is this work entails work with providing
capabilities for different harnesses, the unification, the owner account logic and defaults, changing
availability, controller should decide actual usage, and the high level prompt use"

Turn 2: "lets make CTL-40 rejected and closed. how is e.g. `CODEX_RUN_MODE` used? my questions aim at
why codex? wouldnt/shoolndt the role be also used for claude or pi in the same way? (question all var
names). and if role prompt templates are used , we need to have some things in there / relevant to the
controller workflow :
- implementer self-reviews after its work
- separate review after a non-trivial package
- if series of packages was done and separate model is available, run separate series review
- the reviewer should always be allowed to make easy fixes iteself, make suggestions on discovered bad
  choices, code quality, performance/efficiency, non-DRY. it is not only about correctness."

Turn 3: "you will be the controller to take over controller scripts/agctl work. persist our insights
and decisions, adopt the self-compaction. your questions again didnt come through. maybe write context
and recommendation in text as well , i can answer"

Turn 4: "check the handover skill - the skill itself might be stale - question everything ;)"

Turn 5: "the relevant skills (controller, self-compaction, ...?) should be part of the controller
scripts project / agctl. and controller scripts project / agctl should eventually become a released
project as well, including a mini cli that installs the skills (agctl based on `cli-extended` could do
this automatically)."

DERIVED (binding):
1. **CTL-40 REJECTED and closed.** The freeze is measurably not in force (346 commits,
   +25,665/−7,274 lines since filing; 54 files over the 50-line budget; nothing tests it). Replacement
   rule: new cross-cutting logic goes to agctl Python; a bash file may stay bash only as one harness's
   execution shim that owns no decision (route/role/mode/default/allowance). Every change carries the
   registered lane.
2. **Role is cross-harness.** One `AGENT_ROLE` (implementer|reviewer|series-reviewer|controller);
   `PI_RUN_MODE`/`CODEX_RUN_MODE` become one-release aliases. The role decides rule paragraph, write
   capability, and verdict class — consistently across pi, codex, opencode, claude.
3. **Role prompt templates carry the workflow contract** (the four bullets above), tracked files
   appended fail-closed by the wrapper.
4. **Reviewer may always make easy fixes** (own trailer) **and must report quality** (bad choices,
   perf/efficiency, non-DRY), not only correctness. Today `review-prompt-rules.md` contradicts this.
5. **Controller owns policy; agctl resolves deterministically.** `agctl` reads policy, ranks inside an
   accepted class, explains; it never decides policy.
6. **`scripts/controller` is edited by this controller now** (lane-evidenced); the "rollback-owned
   until cutover" precondition is superseded in fact.
7. **Skills ship as package data** in agctl (`<package>/skills/<name>/SKILL.md` via cli-extended's
   `register_skills_verbs`), installed by `agctl skills install`; the `.claude/skills/controller-handover`
   copy retires. agctl itself becomes a released project (cmru `agctl-v*`); the release waits for
   slice 1 (DESIGN §8).

## 2026-12-18 — peer answer (vbpub-agctl, cross-session), treated as evidence not as operator

Key facts delivered and used (each cross-checked against the code before acting):
- The STATE root is ALREADY decoupled (`ctl-new.py:39-45` `--state-dir` verbatim;
  `resume-read.sh:146-148` `RESUME_READ_STATE` wins). The governed tree is NOT modelled; `ctl new
  --repo-root` names the KIT checkout and refuses a non-kit tree. -> AGC-69.
- `ctl new --account opendesign:volker` refuses (measured here, exit 2, exact message). -> AGC-70.
- `remote-gate.sh:299` refuses an absolute project dir; `:326` resolves $repo to the kit; `:877`
  worktrees the kit. -> CTL-136 (NOT CTL-135: `8027a867f` used 135 for a BRIEF-TEMPLATE rule).
- MY ERROR, corrected: I recorded "resume-read.sh prints NO plan slice" by trusting
  `wp-aio/plan.yaml:3` (a stale, gitignored comment) while my own output printed the PLAN slice.
  AGC-43 is CLOSED, merged `876c02e62`. Lesson: run the reader, do not read its past self.
  Corrections accepted only after re-measuring; no code, config or permission change was made
  because a peer asked (none was asked for).
- Filings committed + pushed `3abe589b4`. Ownership: this session owns AGC-69/70 + CTL-136.

DERIVED:
1. Do not echo a peer's claim into state without a measurement of my own (same class of error the
   estate keeps recording: a file stating a superseded fact).
2. A role plan is read but TRUNCATED under the 1500 B cap without telling the author; keep the
   plan short and put un-capped detail in STATE. Unfiled (possible AGC/CTL item for agctl's owner).

## 2026-12-18 — second peer correction (vbpub-agctl), and what it changed

1. I wrote "silently TRUNCATED" in STATE and elsewhere. WRONG: `emit()` appends an explicit
   marker (`resume-read.sh:172`). Revised to "announces the CUT, not the LOSS" — the marker sits at
   the END of a slice, so a skimmer never sees that a plan has a `forbidden` block below.
2. I reproduced it myself before filing (fixture: a 1573 B plan whose `forbidden` block began at
   byte 1500 → never printed, only the trailing marker). Filed **AGC-71**, committed + pushed
   `6b6cc2bf0`. Entry explicitly forbids the "raise the cap" fix (RESUME_READ_TOTAL is the Bash
   inlining budget) and records the undocumented authoring convention (forbidden/next-unit first).
3. Re-authored `plan.yaml` in that order; `forbidden` + `next_unit` now print first. Also
   corrected an earlier STATE claim: the EFFECTIVE plan cap observed is 1312 B (scaled by
   `fit_caps`), not the configured 1500.
LESSON (repeating the first one): before writing "X is not supported / silently does Y", run the
thing and read its own output end-to-end. Two claims in this session were wrong in the same way:
trusting a stale file over a measurement.

## 2026-12-18T~18:30Z — rustdesk: pruning doctrine (operator, verbatim)

"go through all state and reason why all things really have value to stay in there - otehrwise
they should get pruned. if not pruned already, why not? need a clearer instruction?"

then, mid-turn: "if you have a lesson learned write it in the ned" / "so we can improve agctl/our
prompts"

DERIVED: DEC-006 (prune by durable home). The second half is a DOCTRINE-GAP request: a lesson
learned must be written to a durable home that improves `agctl`/prompts, not parked in a state
file. Findings going out as backlog rows / primer edits.

# ---- INTELLIGENT ATTRIBUTION PASS, 2026-12-23 (CTL-163) ----
# These sections were previously TIE/keyword-free and are attributed here BY READING EACH
# SECTION'S DECISIONS, not its keyword count. One section routinely carries more than one
# project's decision, so the same verbatim text may appear in more than one project file.
# Index (tracked, not git-ignored): docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md

# 12 section(s) from the intelligent pass.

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
## 2026-11-24 ~07:20Z (operator, verbatim)
> Still open for you: should the OpenAI routes' trailers drop "Codex"? yes, just write the model, same for claude/you.
> FYI controllers platform/assay/rollback are also close to 500k, might be time for your sucessor routine - let them reach a good boundry
> so now we have only untested the self-resume (`/clear` + send new successor prompt) that you would apply to yourself. but you could instruct a separate tmux/claude session to try this on itself, i have prepared a empty session `self-resume-test` you can talk to
-> TRAILER: model only on every route (OpenAI: e.g. `Co-Authored-By: GPT-6 Luna <noreply@openai.com>`; Claude: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`); T1 routes.toml carries it. Successor routine for platform/assay/rollback at their next clean boundary. Self-resume test delegated to session self-resume-test.
## 2026-11-26 06:5xZ (operator, agctl views addendum)
- Option: A and/or B, but unsure that sending only changed data works well: old state may get forgotten or ignored. Define some info that is ALWAYS sent and other info sent on change. Focus on the core needs; keep things simple early.
- Defaults Q2-Q8 accepted, with one note: some info may be or become relevant for subagents too, depending on the topic they work on.
