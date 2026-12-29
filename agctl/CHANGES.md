# Changelog

All notable changes to `agctl` are recorded here.

## [Unreleased]

<!-- cmru: release history -->

## [0.1.0] - 2026-12-29
<!-- cmru: generated -->
<!-- cmru: source-end=248a2c9c70e9b4a6eaf080eaec8195507ac893de -->

### Added
- feat(controller): ctl decisions fold <ID> --rule-file PATH (CTL-241) (236a1b66f)
- feat(agctl): compaction detached launch seam, fold carry and report facts (Step 7B slice 1) (c990c9fa8)
- feat(agctl): read side slices 3-5 — state_base, ctl-read-geometry helper, sessions --accounts, docs (Step 4 R3) (7b10a8420)
- feat(controller): Node mirror of the shared context policy and wire the pi adapters to it (Step 6 slice 3b) (ba66846d2)
- feat(controller): wire ctl-pick into claude-window and pi-ctl-launch (CTL-238 slice 4a) (2e88f8035)
- feat(agctl): document join ctl-limits.sh --json -> agctl-limits/1 (CTL-238 slice 2) (c7fa0a75f)
- feat(ctl): CTL-236 decouple harness from role — codex controller start (codex-window.sh) (5ca19563b)
- feat(agctl): transcripts.py resolver across default and account-registry stores; ctl-resume-prose delegates (AGC-84 R2 slice 1-2) (423051b1e)
- feat(agctl): selection policy defaults (selection.defaults.toml) resolve with no agctl.toml (CTL-238 slice 1) (57d0de69c)
- feat(agctl): controller.compaction execution module, adapter compact operations, tests (Step 5 slices 3-4) (4ff65ea4b)
- feat(agctl): one builder for next action, growth note and bounded orientation (Step 6 slice 2) (f362741fd)
- feat(agctl): shared context policy — canonical events, derived inputs, legacy ladder, one dual-adapter engine (Step 6 slice 1) (38226e1c5)
- feat(agctl): controller.templates composition by role/workflow with provenance (Step 5 slice 2) (b009324bd)
- feat(agctl): package prompt blocks under templates/blocks with provenance headers (Step 5 slice 1) (00df811c1)
- feat(agctl): controller.persistence shared module — geometry, index writer, topic marker, binding.json, handoff numbering, front-matter (AGC-84 slice 1) (b93b381c5)
- feat(controller): Node readers on the typed JSON projection (agctl-controller-config/1) + build-deploy-tree generated bin/controller-config.json (Step 3 slice 4) (b8dc6a602)
- feat(agctl): agctl handle list/start/steer/state/stop CLI delegate (AGC-84 slice 2) (6ae92901f)
- feat(agctl): estate stall/hung settings read the typed controller snapshot (Step 3 slice 1) (23745c005)
- feat(agctl): agctl.controller.lifecycle LaunchSpec + first agctl.harnesses.pi placement adapter and handle store (AGC-84 slice 1) (4f0c9d574)
- feat(agctl): ctl config reports the effective snapshot; differential lib.sh tests, docs, 100% coverage (ea5d42aff)
- feat(agctl): shadow controller config reader — controller.defaults.toml, controller.toml overlay, key map, import preview, typed projections (70467d49e)
- feat(controller): ctl start/resume topic contract, remove ctl new, prose seed unsent (7492909e4)
- feat(ctl state verbs): DEC-018 front-matter re-emitted by rotate/edit/prune/persistence; edit gains --declare-order/--remove-front-matter and declared-order newest guard; ctl-new template declared (a6f18af0f)
- feat(agctl): per-model pricing table with factor and provider override (DEC-016) (874ede153)
- feat(controller)!: model id deepseek-v4.1-flash-eco -> -1214, and the id moves to CONFIG (917dfc90d)
- feat(controller): `ctl compact --self` -- the gated self-compaction (CTL-175 item 4, CTL-181) (bca12a007)
- feat(controller): onboarding derives a role instead of demanding the kit (CTL-168) (fdae57942)
- feat(controller): `ctl prime` renders a role's generic prime -- and a role's OWN prime now WINS (CTL-167) (035ba3944)
- feat(controller): the resume-read caps become TARGETS, and the handover block gains its forward-oriented standard (cf35aa2b1)
- feat: enable Claude dialect capabilities (b077a7d26)
- feat(agctl): AGC-44 residue -- `is_sidechain` on every event, and a `context lifetime` verb (125ad2b93)
- feat(agctl): estate --digest, the header unchanged plus the four triggers (AGC-52 step 2) (18e734aef)
- feat(agctl): a session's watches are one registry record (AGC-52 step 1) (e8f44aaee)
- feat(controller): AGC-43 -- the plan is READ on the resume path, and a role may write only its own (81ff5acd2)
- feat(controller): the role set is DERIVED from disk, and `ctl new` starts a controller (633cb6d45)
- feat(agctl): `ctl compact --spec` takes the whole handover in ONE call, so auto-compaction cannot land mid-payload (AGC-37) (d07fc1b03)
- feat(agctl): `state list` enumerates claims, so a console can see a session it was not told about (AGC-25) (dd994cbf5)
- feat(agctl): decide WHEN a limit-driven self-restart is due, and never on a guess (AGC-20) (f737109c7)
- feat(agctl): a preflight reports effort LEGALITY and never availability (AGC-6) (434ed019b)
- feat(agctl): strict cached-resume as a DECISION, and a cold start that cannot happen silently (AGC-6) (941bdc78c)
- feat(agctl): the Pi RPC adapter, so `status providers` reports a LIVE effort set (AGC-6) (360746c35)
- feat(agctl): `agctl sessions` finds a session in either store (AGC-23 read half) (5015821d6)
- feat(agctl): the deterministic selector, policy in and every exclusion explained (AGC-12) (a766ad35f)
- feat(agctl): `auth reseed` ports the credential copy, plans before it writes (AGC-8c) (d04b8a7d8)
- feat(agctl): run mode is a VERB's decision, and a recorded review can never be downgraded (AGC-8b) (a75407c30)
- feat(agctl): one closed Pi readiness status, probed the way pi actually reads it (AGC-8a) (c18313c23)
- feat(agctl): one account registry and an allowance reader that cannot invent a figure (AGC-11) (053bc2559)
- feat(agctl): wire the release gate — assay owns R0/R1/R3 (AGC-5) (6f45aa4b6)
- feat(agctl): declare the estate's R0/R1/R3 lane (AGC-5) (2d39fc55d)
- feat(agctl): AGC-25's consumer — the estate header carries the caller's own phase (e6c671ed2)
- feat(agctl): AGC-25's emitter — a session's state word is a verb call, never a hook guess (647618cfd)
- feat(agctl): the controller-handover skill ships as package data with skills verbs (026e1727c)
- feat(agctl): one closed session-state vocabulary (AGC-25) (39fee8c9f)

### Fixed
- fix(agctl): estate reads lock occupancy by non-blocking flock probe, not /proc/locks (AGC-85) (315712451)
- fix(controller): canonical-decimal env ints (reject leading zeros like 08) + gate-slots test accepts either refusal wording (b176cffc5)
- fix(ctl): CTL-239 harness exit returns the tmux pane to a live shell (pane-died hook) (c92abc81a)
- fix(controller): validate --spec before the --self fold; add --no-resume and optional === DECISIONS === (2098ef277)
- fix(agctl): point the subscription account homes at the ones that CARRY auth; retire `.codex2` (73e3292cb)
- fix(controller): harness parity -- pi and claude start a controller from the SAME rules (e3b866733)
- fix(agctl): the prime template and onboarding skill promised a slice CTL-190 retired (e11088fd8)
- fix(controller): CTL-186 -- a `main` can read its own PRIME, and the skill carries the bounded extract (97f5021c5)
- fix(skill): stop telling successors to run a BARE `--preset readback` (measured 196 KB) (7611fd8a3)
- fix(controller): a state plan id no longer moves with the wall clock (CTL-178) (94fd94a87)
- fix(controller): the prime's persistence table names the base the READER serves (CTL-176) (3fec20420)
- fix(controller): the review FALSIFIED four claims; CTL-171 corrected properly (c9a7d0072)
- fix(controller): `ctl state prune` archives what it removes (CTL-133); a disagreement is a DEFECT (41d3f82be)
- fix(controller): `ctl prime` no longer ships a guessed path (CTL-171); onboarding reads the extract (0393420d0)
- fix(agctl): the handover skill told every role to write where no tool looks (three misalignments) (ba3224a13)
- fix(controller): main's decisions get their own home, the estate-wide log is frozen, and the split is advisory (CTL-163 step 3) (3cb433e05)
- fix(controller): the staleness notes NAME the handover they read -- a CTX_ROLE-less pane was quoting main's frozen file (CTL-161) (96ced19ee)
- fix(controller): the documented BARE guidance no longer crashes; the handoff-first ordering rule is now stated (CTL-159) (9780fc29c)
- fix(agctl): AGC-72 -- three prose sites named a subcommand their verb does not have, and a witness for the surface AGC-68's cannot walk (41a01bbaf)
- fix(agctl): seven help examples name flags or subcommands that do not exist (a122fda76)
- fix(agctl): the coverage floor found dead code and an unwitnessed branch in my BLOCKING 2 fix (c837f3347)
- fix(agctl): REVIEW BLOCKING 2 -- the recorder's record wins, and an unbound log PASS is not a verdict (c7257020a)
- fix(controller): AGC-53 -- the trailer audit is keyed on the RUN's recorded model, not the caller's route claim (ebe357500)
- fix(agctl): the stall rows carry the RUN- prefix and the unreadable-sidecar path is witnessed (f6b3592e3)
- fix(controller): AGC-46 -- the pressure note, the skill and the forced-yield allow-list all send the agent to the atomic `ctl compact --spec` (4ba630148)
- fix(netcup,controller): the pass-through is the LANE's argv, and two stale tests said otherwise (b6cc78aa3)
- fix(controller,netcup): one `--` delivers a lane-level flag, and the dry run shows the argv (AGC-54) (3f8556e24)
- fix(controller): receipt ownership proves the parent IS the review wrapper, agctl classifies the same, and the material symlink is refused before writing (AGC-38 r3) (c00c2bfb3)
- fix(controller): a pi review's own artifacts are its WRITER's, proven by pid, not by a flag (AGC-38) (212b6bb04)
- fix(controller): a review's completion is its OWNER's receipt, not the child's .done (AGC-30 #4) (dac3f48aa)
- fix(agctl): a monitor carries its owner, and an absent one is a loud error (AGC-18) (7cea51692)
- fix(controller): the successor block names the launcher that renders the yield block, not one wrapper (AGC-14 gap 2) (b5df1eb7e)
- fix(agctl): declare all three unsafe links, not the first one the lane named (6dd9ffefc)
- fix(agctl): the lane's snapshot is the REPOSITORY, and the repository holds an unsafe link (e1cc37cfc)
- fix(agctl): prefer a sha-verified gate record over a lane.log verdict line (A2/CTL-118) (aac334fc6)
- fix(agctl): AGC-13 residue and AGC-7 — the instructions now match what enforces them (4be2ba187)
- fix(run-gate): bound silent command lanes across estate (495b53fa9)

### Changed
- Step 6: flip controller config source default legacy -> toml, hermetic tests, docs, mutants (25fb021dc)
- align review-sol to gpt-6.2-sol/medium; rewrite effort claim to cost/complexity policy (a410f9f59)
- refactor(controller): Step 7C C1 — retire context-policy.json; typed snapshot only (0f6fdd866)
- hotfix(controller): DEC-015 compaction policy — force grace 5->15, Stop-hook decision:block backstop, auto-compact off in claude-od template (6a20610be)
- chore(rename): last live docs name -1214 (HARNESSES, agctl DESIGN, claude-od comment) (91837cfd4)
- chore(rename): sweep remaining deepseek-v4.1-flash-eco literals to -1214 (3864b86ea)
- test-mutation: restore strict pair validation (baf95f47f)
- test-mutation: make every harness dialect pair pass (6f3fca6a5)
- test-mutation: restore the derived provider dialects (afee3aeb6)
- test-mutation: restore the stale dialect literal (448604e2b)
- test-mutation: restore the Claude capability row (a6b46f7c2)
- test-mutation: remove the Claude capability row (878887838)
- backlogs: record AGC-59 and CTL-127 as fixed in ee8331ad3 (8094fc642)
- agctl: rename shipped defaults to *.defaults.toml and read ~/.config/agctl/ (AGC-45) (53e43c248)
- AGC-56 record: close the agctl backlog entry and tighten the design-guide wording (ce9d5a65b)
- AGC-44 fix: state the single-member group rule in the design guide (62e16fdd5)
- AGC-44 fix: one request per message.id, placeholders skipped, caller start point (aa809e79c)
- Test Claude adapter documentation anchor (9afb58f64)
- Complete Claude adapter test witnesses (a81177edf)
- Add Claude Code context transcript adapter (2f0e25723)
- AGC-38 separate review material from receipt (142ca7502)
- agctl: AGC-22 is gated — the merge product passed its suite lane (7e982148b)
- agctl: AGC-22 lands on the lane — remain-on-exit, and a starter for an existing pane (a5786a8a2)
- agctl: file AGC-22 (the pane dies with its harness) and AGC-23 (one session store) (1165356e7)
- agctl/controller: self-compact as one call; harness tiers claude+pi first, codex second, opencode out (071e0f260)
- agctl/controller: self-restart across accounts, and atomic verbs instead of agent-written scripts (adb112c2e)
- agctl/controller: AGC-9 is gated — the merge product passed its suite lane (9d65ced4f)
- agctl/controller: panes, steering and tracked monitors become design goals; claude gets an entry point (032e2f916)
- agctl/controller: snapshot-derived remaining is removed; analysis belongs on the session file (4af0f8c41)
- agctl/controller: a role is a prompt, not a sandbox; allowance is live or unknown, not scraped (3d0499444)
- agctl/controller: the operator redirects the seat — trust first, framework before rigor (5beae2f04)
- agctl/controller: CTL-40 rejected, the role is cross-harness, and the selection plan is filed (9dc5dc6a5)
- Whole-series review fixes: run the note test, pass accounts through, state the parser truth (13dd51409)
- agctl jobs: per-job writer lock, atomic temp names, byte offsets (a0f44fe91)
- agctl jobs: witness the per-job lock with two concurrent registrations (09531d7b1)
- agctl jobs: a follow reader advances only past complete lines (7185fb164)
- agctl: a job registry that survives the producing session (450786d7e)
- agctl: context hint from an explicit role profile (a5e722617)
- agctl: fix Pi adapter cold-start witnesses (9168e8642)
- agctl: make Pi session example self-contained (8a01d8b18)
- agctl: add Pi session context adapter (31f301abd)
- agctl: make marker handling total (7dafde791)
- agctl: preserve estimates across non-work markers (2a74eda96)
- agctl: cover context validation and policy edges (feca1b443)
- agctl: add first-party context economics (f55d8996f)
- agctl: wrap two over-long lines in the registry files (78b15d12c)
- agctl: self-review fixes — refusals pinned to the shipped wording, dead names removed (14188f775)
- agctl: one shape per registry, message and coverage fixes from the lane (a3d56fa06)
- agctl: convert the provider and route registries to schema 2 (arrays of tables) (1e5a75aea)
- agctl(tests): witness the schema-2 array-of-tables grammar (red) (ea4e42745)
- agctl: P01 subtask 8 - drop a hollow test; the README test proves the named samples exist (bd6fd291b)
- agctl: P01 subtask 8 - the documented sample paths exist (dc7da1290)
- agctl: P01 subtask 6 - the named registry path expands ~ (416692597)
- agctl: P01 subtask 6 red - a quoted ~ registry path must be expanded (2442aa602)
- agctl: P01 subtask 7 - the sample locator works only from a checkout; file AGC-7 (2e242733d)
- agctl: P01 subtask 6 - the selector refusal is witnessed through the real parser (453598586)
- agctl: P01 subtask 7 - the README's design link resolved two directories too high (df22fcf42)
- agctl: P01 subtask 7 - the documents' links are checked, and the check is witnessed (5425d017a)
- agctl: P01 subtask 7 red - the three documents' relative links must resolve (741d56e17)
- agctl: P01 subtask 8 - annotate the account type the credential check reads (4c06be504)
- agctl: P01 subtask 7 - document the two registries (README what, DESIGN-GUIDE why, CONSUMERS how) (b286ae932)
- agctl: P01 subtask 7 red - the consumer guide's blocks and commands must be real (7c7cbbafd)
- agctl: P01 subtask 6 --routes test cleanup (b1cff31f8)
- agctl: P01 subtask 6 - routes_view takes no environment (it resolves no credential) (1d28b6feb)
- agctl: P01 subtask 6 - the two read-only registry verbs, wired into the CLI (367024cd1)
- agctl: P01 subtask 6 red - the two read-only registry verbs (586380057)
- agctl: P01 subtask 5 - the two starter registries, loadable by the shipped loader (c1e718f29)
- agctl: P01 subtask 5 red - the committed samples must load through the shipped loader (06624d7ed)
- agctl: P01 subtask 4 - parametrise the malformed line with its own document (7e1c19f08)
- agctl: P01 subtask 4 - malformed-env-line test names the true line and blanks are legitimate (928b84bfa)
- agctl: P01 subtask 4 - credential resolution (env-first, file fallback, no leak) (2b556bdad)
- agctl: P01 subtask 4 red - credential resolution tests (env-first, file fallback, no leak) (ae38c7939)
- agctl: P01 subtask 3 - one helper owns the missing-key refusal (d55d272bf)
- agctl: P01 subtask 3 - route registry loader (required effort, provider-scoped references) (1aedf4465)
- agctl: P01 subtask 3 red - route registry tests (required effort, strict references) (7d8756314)
- agctl: P01 subtask 2 - dotted-id refusal: only an id CONTAINING a dot splits (53573f17a)
- agctl: P01 subtask 2 - dotted-id refusal names the id TOML produced (4e214d56d)
- agctl: P01 subtask 2 - dotted-id refusal keys on a table with no scalar key (e64421c23)
- agctl: P01 subtask 2 - refuse a bare dotted provider id instead of reading it as nesting (618f2d9f8)
- agctl: P01 subtask 2 - provider registry loader (e1e104eba)
- agctl: P01 subtask 2 red - provider registry load discipline tests (dotted-id and effort cases) (e4e578e69)
- agctl: P01 subtask 2 red - provider registry load discipline tests (7b7070c02)
- agctl: P01 subtask 1 - capability table and effort vocabulary (3aa0ae982)
- agctl: P01 subtask 1 red - capability table and effort vocabulary tests (014b959b3)
- controller: every DeepSeek route defaults to effort high (was max) (c9c5ffc00)
- agctl: P01 states its start state and diff base (aeff146c1)
- agctl: P01 records its launch route and effort in the brief (2efefc3ad)
- agctl: freeze P01's input_revision to the carve commit (f9793db49)
- agctl: carve P01, the strict provider and route registries (9fc0694d2)
- agctl: DESIGN rev-5 round 1 - route effort is required, three clarifications decided (2f2e4f47c)
- agctl: define provider-first rev5 design (6bfb805b6)
- agctl tests: the peers line carries its count (13ff9defd)
- agctl estate: a short merge head and an unreadable lock table (0f0302e12)
- agctl estate: one stamp shape and a name token that is not a field (64e086a6b)
- agctl docs: fix round 1 - README, CHANGES, backlog and template revision (b40ab93dd)
- agctl estate: fix round 1 - rows, joins, header and a never-crashing view (b6fda4787)
- agctl: _truncate scores every line, so its branches are all reachable (02956292a)
- agctl: _truncate is total, so the header's cap has one owner (4aea204e6)
- agctl tests: close the last four uncovered branches (coverage was 99 %) (46d86f5c4)
- agctl tests: second remote-gate round — the none-literal and the uncovered seams (4046c6348)
- agctl tests: fix the first remote-gate round and cover the shell and the seams (9a49e165e)
- agctl docs: the estate sources, the unverified cells and the closed backlog items (b589d0a62)
- agctl: estate reads run records, gate results and leases, and prints the header (177b1f5ed)
- agctl: estate reads git worktrees and states every unread source as unknown (982d1ff7f)

### Documentation
- docs(agctl): mark AGC-85 FIXED at 315712451 (probe-backed LockTable) (13919753c)
- docs(report): row 2 live version 0.1.dev20021+g5ec86388c, row 7 + cross-cutting host flip DONE (B7) (fbf4d5608)
- docs(review): CTL-244 FIXED (ebf622724), Step-6 wording follow-up (80ae2b77c), STATE/plan folds at 04:00Z (d86476e81)
- docs(agctl): Step 6 wording follow-up — controller-config snapshot header, agctl config CLI/help, README and module docstring say the typed snapshot is live since 2026-12-29, not 'shadow mode' (80ae2b77c)
- docs(review): record final live rollout at main 56b35a113 (wheel 0.1.dev20013+g56b35a113, deploy tree verified, doctor OK) (50c4faf64)
- docs(review): CTL-243 + CTL-241 + Step 6 merged (2882361cb, 9308293e3, ea36f481d); N3 rebuilt at 9308293e3; CTL-244 filed (suite-coverage pipefail flake) (56b35a113)
- docs(review): Sol alignment merged (612037945) — review-sol gpt-6.2-sol/medium resolved; N3 rollout items 2-3 live (wheel + deploy tree); CTL-238/239 rows updated (fc64446e8)
- docs(review): Step 7G merged (15c01b286) — finding 7 FIXED, CTL-242 FIXED, CTL-236/237 status rows (bd57b4d54)
- docs(review): status report for REVIEW-2026-12-28b-holistic-architecture at f69c825d0 (0d3780076)
- docs(agctl): Step 7D slice 2 — DESIGN §15 7B executor notes and golden-pair brief wording (71f4a475f)
- docs(controller): Step 7D slice 1 — retire context-policy.json wording in living docs (6aa81ed96)
- docs(ctl): Step 7A slice 4 — templates wiring status in DESIGN 15.5, READMEs, doctrine manifest + test (b41093b05)
- docs(ctl): CTL-238 slice 5 — picker contract, selection defaults, CTL_PICK and backlog FIXED (af8453d24)
- docs(agctl): DESIGN §11a/§12 and README for the shared context policy and orientation modules (Step 6 docs) (4962f2ecf)
- docs(agctl): controller.templates and controller.compaction — README + DESIGN §15, adapter prose (757216a43)
- docs(agctl): DESIGN §14 lifecycle/handle interface and adapter boundary, handle verbs in README, CONSUMERS §11 worked examples, HARNESSES §1 placement-adapter row (AGC-84 slice 4) (f0f61123a)
- docs(controller): prepared publication receipt, deferred ownership, launch receipts (Brief I task 1) (6dce4cabe)
- docs(review): second external holistic review — agctl config SSoT, harness adapters, lifecycle (gpt-6.2-sol xhigh) (d6dcb79cf)
- docs(controller): topic-only contract in README/DESIGN-GUIDE/CONSUMERS/HOWTO, skills, primer, DESIGN §13, DECISION + CHANGES entry (518374181)
- docs(agctl,nginx-mariadb): dynamic compaction point (DESIGN §12, AGC-91) and the security/hardening record (84f8ec711)
- docs(agctl): AGC-90 — resume context economics measured (114k = 65% harness base + 32% two reads, ~5% useful); state read-back stale; no phase markers (c74ef9db4)
- docs(agctl): AGC-89 follow-through — the subagent worktree-pinning fact and the run-environment rule in the agent-infra facts and DESIGN-GUIDE (33bc9b8f2)
- docs(agctl): file AGC-89 — the run-environment choice must be a conscious decision (subagent pinned to parent worktree) (59f9454b6)
- docs(agctl): AGC-88 + research record — subagent context lifecycle (500k measured) and the prose-checkpoint / self-yield / forward-handoff rule (b9ce02dbb)
- docs(controller): align pi force-ladder facts after DEC-015 (a41c1ad8c)
- docs(agctl): the persistence cap is a TARGET -- overshoot allowed, the reader INFORMS not "truncates" (08c627c41)
- docs(agctl): the onboarding skill now instructs the resume-prose extract step (e4c822cc9)
- docs(controller): CTL-189 filed, CTL-187/188 closed, and the extract figure made a RATIO (9bc2ea66f)
- docs(controller): record what is BUILT -- edit, rotate, hop-off -- and what is not (b90755b39)
- docs(controller): the skill stops claiming prune archives nothing, and names what is not built (c34dc23df)
- docs(controller,agctl): the main-role PROSE sweep -- skills/docs teach a dead role's authority (bed6d53ec)
- docs(controller,agctl): file CTL-163 + AGC-87 -- a dead `main` role still gets special persistence and overseer status (448d754b9)
- docs(agctl): file AGC-85 -- `estate` reports a HELD gate slot as `LEASES 0: none` (1c6f3949f)
- docs(agctl): the handover skill names the STANDALONE prepend verb (CTL-157 shipped) (8d5b84615)
- docs(agctl): DECIDE and file -- STATE pruning is controller JUDGEMENT; the tool acts only on PROVEN obsolescence (CTL-156, CTL-157) (ef441f894)
- docs(agctl): DECIDE -- controller state is the CONVERSATION, the project's docs are the PROJECT; put the distinction into the skill and the primer (62c43e262)
- docs(agctl): DECIDE and file AGC-84 -- agctl hands out a HANDLE to a steerable agent, not just a tuple (c241234fd)
- docs(agctl): AGC-82 addendum -- the do_wait RECOVERY path, from what worked, cause unattributed (541a91d76)
- docs(agctl,controller): CTL-153 -- the pointer stub `--move` leaves grows permanently; AGC-82 records the process mechanics with their UNATTRIBUTED part stated (0623ad730)
- docs(agctl): file AGC-82 and AGC-83 -- an unproven harness restart, and self-compaction with no prepare-only mode (5096d90f6)
- docs(agctl): file AGC-81 — ctl compact reads an IDE linked-file artifact as a draft (3c547d8a4)
- docs(agctl,controller): the controller's measured PUSHBACK on the design review, and CTL-147's decisive comparison (6af6c7692)
- docs(agctl,controller): the design review RECOVERED and published, plus CTL-146/147 -- the NO-REPORT false failure and the github2 account collision (5111a0487)
- docs(agctl): AGC-67 OPERATOR DECISION -- enumerate + opt-in reap, and ANSWER whether 2+3 would have prevented this case (4b3489736)
- docs(agctl): AGC-65 -> MERGED cebec8cf9; AGC-28 -> its lane is covered by the suite already in flight (6fa0b932f)
- docs(agctl): file AGC-76..80 -- the review's IMPORTANT tier, measured, with two of its claims already stale (6ab906240)
- docs(agctl): file AGC-75 -- DRYRUN=0 means "dry run", PI_LIVE=true means "off"; presence beats spelling (4f3e42140)
- docs(agctl): file AGC-74 -- two configured effort keys reach no launch; the record claims what the run never used (97d9fbbf2)
- docs(agctl): file AGC-73 -- the review's IMPORTANT #1 is STILL LIVE, and nobody had a ticket for it (a19f6a957)
- docs(agctl): AGC-71 -> FIXED MERGED b480c1947; CTL-137/CTL-138 -> implemented-in 3034182af (15e65ea70)
- docs(agctl): AGC-64 -> BOTH HALVES FIXED, with the two defects the fix found on the way (2bfd93da4)
- docs(agctl): AGC-31/AGC-32 -- "NOT yet lane-verified" was stale for one and misread for the other (f8648b972)
- docs(agctl): AGC-65 -- the required repair HAS landed at 371ec74ea; measure it in the tree, not the heading (838feb559)
- docs(controller): AGC-65 FIXED-gating, providerless keepalive resolution documented (594bf9e7d)
- docs(controller): file CTL-137/138 — the persistence tools measure the wrong file against the wrong cap (d7bf0dcfc)
- docs(backlog): AGC-71 -- note that the fixture's 1500 B cap is the UNSCALED one (a real role prints 1312 B) (2889546fa)
- docs(backlog): AGC-71 -- a capped resume-read slice announces the cut but not what is below it (6214be865)
- docs(backlog): AGC-69/70 + CTL-136 -- the externally-governed controller role's gaps (b722f3eff)
- docs(agctl): AGC-65 in flight -- its first fix disables the watcher in production (c657630c5)
- docs(agctl): AGC-64 re-measured -- half 1 landed and merged, half 2 is the stand (420cf88a9)
- docs(agctl): AGC-68 closed and MERGED -- record the merge commit and the six mutant lanes (d7754b582)
- docs(agctl): AGC-68 FIXED-gating -- the measured SEVEN, not the heading's three (7ce569108)
- docs(agctl): AGC-66 closed and MERGED -- record the merge commit, drop the gating clause (32372056a)
- docs(agctl): AGC-66 -> FIXED-gating, with the three mutants that prove each guard bites (f810046dc)
- docs: align Claude capability guidance (ffbb8f275)
- docs(agctl): AGC-65 measured — the cache TTL is already recorded PER RECORD and already per-model (5ef7a71b5)
- docs(agctl): file AGC-68 — all three `agctl pi` help examples name a subcommand that does not exist (550ba0a05)
- docs(agctl): file AGC-67 — a verb to enumerate and reap orphaned children of dead runs (571db15c0)
- docs(agctl): file AGC-66 — the code supports `pi` only while Claude is the first-grade harness (3d5a01b70)
- docs(agctl): canonical harness comparison + canonical controller-onboarding primer (85386dd52)
- docs(agctl): file AGC-65 — the cache TTL a keepalive counts against is not a persisted fact (a820b0ec7)
- docs(agctl): AGC-44 residue MERGED 1713eacf4, with the merge invariant stated (a08896b6b)
- docs(agctl): report the AGC-44 residue -- evidence, counterfactuals, and what the entry gets wrong (b5d2f50c8)
- docs(agctl): AGC-52 refined by measurement -- step 2 was HALF-done, not unstarted (b27d7cac8)
- docs(agctl): correct my own AGC-19 close note -- the SEND half is fully exposed (c77f7b4ac)
- docs(agctl): AGC-19 CLOSED by measurement -- `ctl-pane.sh` IS the harness-neutral contract (1ca550b3c)
- docs(agctl): AGC-17 CLOSED, AGC-21 -> PARTIAL, both by measurement (4511afa2e)
- docs(agctl): AGC-47 heading -> FIXED-gating, and the duplicate-blocks claim was stale (ecbe7ddf4)
- docs(agctl): AGC-44 state -> PARTIAL by measurement; the adapter landed, two wants did not (df7366eb1)
- docs(agctl): AGC-53 heading -> FIXED-gating, with the durable join it predicted (50398f40d)
- docs(agctl): AGC-60 CLOSED -- ctl decisions show|archive already implements the lifecycle (1bce8f4be)
- docs(agctl): AGC-61 CLOSED -- the verb was already BUILT; the heading was stale (8440c2d8f)
- docs(agctl): AGC-50 heading -> FIXED-gating; parts 2 and 3 land with the transport record (f2906ca50)
- docs(agctl): AGC-33 heading -> FIXED-gating, with the measured correction in its body (ddbfe342f)
- docs(agctl): AGC-48 CLOSED -- two defects, and the decoy was being READ (336076062)
- docs(agctl): close AGC-37 and AGC-39 by measurement, and record AGC-49 as FIXED-gating (8461c16b0)
- docs(agctl): AGC-58 CLOSED -- the adapter's prose corrected to the corpus, and item 8's isdigit bug fixed (586aec49c)
- docs(agctl): AGC-55 CLOSED by measurement -- all three wants are on main; the residue is run-gate/netcup infra (962731724)
- docs(agctl): close three headings this session's own work made stale -- AGC-62, AGC-63, AGC-43 (a3b7484a0)
- docs(agctl): AGC-46 CLOSED -- all four parts AND the correction verified in the code on main, by measurement (7a1a46358)
- docs(agctl): AGC-57 CLOSED -- merged as ac975f1ce, all three wants verified in code (0997ad8ea)
- docs(agctl): AGC-34 CLOSED -- all four wants verified in code, heading was stale for two days (491895577)
- docs(agctl): AGC-41 layer 1 MERGED 500a4fa68 -- 0 of main's 15 commits touched the gated dir (c5116a776)
- docs(agctl): AGC-36 item 1 BUILT -- the launcher now carries the role, with three narrow witnesses (d3fd84ba4)
- docs(agctl): AGC-35 is RECOVERED IN CODE -- the heading said open and the code says otherwise (3d6aa827b)
- docs(agctl): AGC-42 item 3 DECIDED -- and both of its premises measured FALSE (8ee76004c)
- docs(agctl): AGC-42 MERGED 2f6b819a4 -- the verdict transferred, measured on both sides of the merge (6174ed742)
- docs(agctl): AGC-42 gating at the merge-in head, and its verdict transfers -- MEASURED (777496cc9)
- docs(agctl): AGC-41 layer 1 and the prime path are BUILT -- with the measurements that make them true (bbd2beb41)
- docs(agctl): AGC-36's derivation half is FIXED -- and the defect was in the READER, not the launcher (99489cf9a)
- docs(agctl): AGC-38 items 1-3 verified DONE in the code; only the forgery limit remains (48cfd249e)
- docs(agctl): AGC-41 layer 2 CLOSED, AGC-42 items 1-2 BUILT and gating (46aa77035)
- docs(agctl): AGC-62 REFINED -- the fix is move the CHECK, not the launch (36060e5f5)
- docs(agctl): AGC-63 -- correct the placeholder timestamp to the real 08:19Z (9a991b3e1)
- docs(agctl): AGC-63 DECIDED -- option A, and option B's premise measured false (96bb35514)
- docs(agctl): AGC-52's state line records the lane verdicts and the two named residuals (2368be2a7)
- docs(agctl): file AGC-62 and AGC-63 — a re-run of an applied compact payload, and a re-rooted --prompt (34c808151)
- docs(agctl): file AGC-61 — state pruning is hand-rolled heredoc surgery, and the verb should do it atomically (5250b386f)
- docs(agctl): the digest, the watch verbs and the batch config are documented as shipped (3767318fe)
- docs(agctl): AGC-60 amendment -- the operator supplied WHEN: pre-compaction, advisory, verb-edits (6c99a8eeb)
- docs(agctl): file AGC-60 -- persistence has one byte cap and no lifecycle (5ebd63375)
- docs(agctl): file AGC-59 -- ctl new rejects the registry's own legitimate rows (50312faa9)
- docs(agctl): file AGC-58 -- the Claude adapter's prose names shapes the corpus does not have (d43465360)
- docs(agctl): AGC-56 -- a cheap sound read exists; the real defect is not checking two methods (f3f270530)
- docs(agctl): AGC-57 -- a SECOND test file hard-codes TRANSPORT=print (ebde04e96)
- docs(agctl): AGC-57 -- the transport flip broke test-pi-rpc, and I never ran the suite (9c2babeed)
- docs(agctl): AGC-56 -- admission occupancy is readable only by mtime, and mtime lies both ways (fbffb8073)
- docs(agctl): AGC-55 -- liveness is the observability precondition, not a third peer item (c0433c8d6)
- docs(agctl): AGC-55 sharpened by measured demand; AGC-30's "all ten fixed" corrected (eea13f6af)
- docs(agctl): AGC-55 -- admission is memory-only, and a duplicate lane is adopted silently (e59f4186c)
- docs(agctl): file AGC-54 -- the wrapper's pass-through cannot reach the lane (8e582fe9c)
- docs(agctl): AGC-51 CORRECTION — the roster never grew; two suite lanes were co-admitted (c816f5840)
- docs(agctl): AGC-53 addendum — the join is the pi agent dir's settings, not a route table (8e3f388ff)
- docs(agctl): file AGC-53 — job-check cannot audit a subscription route's trailer (22b193d89)
- docs(agctl): AGC-52 + the monitor-subscription decision — the header is built and nothing injects it (901f88b4d)
- docs(agctl): file AGC-51 — the suite lane's 90m budget is too small for a branch that adds tests (8d913b7e2)
- docs(agctl): AGC-50 addendum — the `print` default is a rollout residue, not a trade (feb18caaa)
- docs(agctl): file AGC-50 — PI_TRANSPORT=print is the estate default, so no run is steerable (8347b3c5d)
- docs(agctl): AGC-46 correction — the pressure note teaches a launch command `launch_ok` refuses (7fb589f6a)
- docs(agctl): AGC-49 — remote-gate tells the caller to fetch an object it already has (bbbb87a69)
- docs(agctl): file AGC-48 — `controller_init` creates a runs dir nothing writes, and the peer report corrected twice (dd412c4b6)
- docs(agctl): AGC-46 addendum — `--spec -` writes all four elements then crashes on the stdin placeholder (3a74a0845)
- docs(agctl): AGC-47 — a codex-subscription implementer cannot be resolved by `--implementer-run` (87d260f5e)
- docs(agctl): AGC-46 — the atomic compaction verb exists, and every path the agent takes bypasses it (e81fdc32c)
- docs(agctl): AGC-45 — the .sample names are wrong and ~/.config/agctl/ is read by nothing (03cd12812)
- docs(agctl): AGC-44 — no Claude adapter, and the auto-compaction ceiling measured at 267k (680bea27e)
- docs(agctl): product defaults ship .defaults in the wheel, live overrides in ~/.config/agctl/ (7a6bb89c4)
- docs(agctl): the operator's remaining answers, and AGC-43 (plan.yaml is write-only) (91ac89c61)
- docs(agctl): file AGC-41/AGC-42 — a fresh controller was told to run MAIN's first action (a9d257f67)
- docs(backlog): AGC-40 merged, AGC-38's r3 findings recorded with the limit left open (af83dfc83)
- docs(controller): the handover skill teaches bare `/compact` as the normal path, guidance as the exception (AGC-39 point 4) (ff4486a3c)
- docs(agctl): file AGC-40 — remote-gate exits 0 when run-gate REFUSED the lane (d65fb4fd5)
- docs(agctl): AGC-33 corrected -- the defect is TWO route vocabularies with no join, not one literal (2027bc0ba)
- docs(agctl): file AGC-39 -- compaction guidance is a redundant 12 KB, measured on the live cmru pane (8ecbf8d73)
- docs(agctl): file AGC-37/38 -- the compaction payload is N calls, and the review receipt never lands (ada283f15)
- docs(agctl): file AGC-34/35/36 -- the hard-coded role list, the missing start verb, the PI-prefixed names (6e4482355)
- docs(agctl): file AGC-33 -- a job's prompt hard-codes one trailer, so the route cannot be verified (532817b16)
- docs(agctl): AGC-32 is fixed — the subscription join, and three harness defects it exposed (693202be8)
- docs(agctl): AGC-26 is LANDED — the consumer is `ctl relaunch --arm`, a launch and not a poll (3e8635dc9)
- docs(agctl): AGC-26 want 2's three corrections, and the lane that found them (9fac0ea97)
- docs(agctl): AGC-26 want 2 is landed; want 3's consumer is the remaining half (40b64bb10)
- docs(agctl): AGC-31 is FIXED by the resolver; AGC-32 files the pane launcher's agent-dir gap (e6bb190f3)
- docs(agctl): AGC-26's request half landed; two pre-existing ctl-compact.py defects fixed with it (35de13838)
- docs(agctl): AGC-20's join fails closed on an unmapped route; AGC-31 files the resolver (a38321291)
- docs(agctl): AGC-20's trigger landed; the DECISION half is complete, the unattended WIRING remains (0c0ab3baf)
- docs(agctl): AGC-20's relaunch orchestration landed; want 1 and the scheduling half remain (8f15c0cdf)
- docs(agctl): AGC-20's remaining want needs a three-step orchestration, not flag plumbing (6ad527569)
- docs(agctl): AGC-20's route-naming mechanism landed; wants 1, 3-scheduling and route-aware ctl restart remain (638ddb715)
- docs(agctl): AGC-6's preflight landed; the launch EXECUTION integration is what remains (b267e8c7d)
- docs(agctl): AGC-6's cached-resume half landed; what remains is the launch integration (255a79f13)
- docs(agctl): AGC-30's fixes are lane-verified on dac3f48aa (651/651/651) (f9509a868)
- docs(agctl): AGC-30 is CLOSED -- all ten BLOCKING findings fixed with their measurements (16e13c0b5)
- docs(agctl): AGC-30 #8 and #9 closed with their measurements; #4 is the last BLOCKING item (548f926d8)
- docs(agctl): AGC-30 #8 half fixed, and the orphaned test it exposed (dfcc42709)
- docs(agctl): file AGC-30 -- the holistic review's ten BLOCKING findings, fixed vs open (71e3858db)
- docs(agctl): AGC-6 -- the RPC adapter landed; the "no entry point" premise was stale (195600ef2)
- docs(agctl): AGC-18 is DONE, with the two defects that were silent (2e073bd3c)
- docs(agctl): AGC-23's read half landed; the store-policy decision is the remainder (d2a31331b)
- docs(agctl): AGC-6's remaining Phase-1 split, measured before it is built (9028a4fcb)
- docs(controller): AGC-10's state, and the CHANGES entry for the role work (8b5301c9a)
- docs(agctl): AGC-29 is closed on a strong-form suite PASS (8b5c1e3d8)
- docs(agctl): AGC-29 fixed in 821410549, with the reason the witness was green (a81ce6ede)
- docs(agctl): AGC-14 is closed-as-rejected for its OpenCode half; the ctl dispatcher contradiction filed as AGC-29 (a2a3f4ac7)
- docs(agctl): AGC-21 A6 is closed on a strong-form suite PASS (b09351811)
- docs(agctl): AGC-21 A6 is fixed in both halves, the stale "not fixed" corrected (e5a45ac2a)
- docs(agctl): AGC-12 is closed on a lane PASS (720d02c3f)
- docs(agctl): AGC-8 is closed on three lane PASSes, and the reseed record question answered (7d9181eeb)
- docs(agctl): AGC-8 is closed on two lane PASSes, with its remainder named (474b81c06)
- docs(agctl): AGC-5 is closed on a lane PASS; AGC-11 landed and its premise was wrong (ab34d19b7)
- docs(agctl): correct AGC-4(b) — meta.json DOES name the gate run; only the PACKAGE is absent (9e36b2478)
- docs(agctl): record the measured AGC-8 unit-8 groundwork (e0bb8cbf0)
- docs(agctl): record the unit-3 part-one gate-binding scope in AGC-4 (bb65d8274)
- docs(agctl): file AGC-28 -- BRIEF-TEMPLATE 9i orders a deleted model alias (14f84910e)
- docs(agctl): B2 is fully closed -- the installed extractor DOES emit the shape the hook now reads (1f02885a0)
- docs(agctl): AGC-21 -- A5 fixed, A6 diagnosed and named as needing its own lane (fb9036593)
- docs(agctl): AGC-14 -- record that the ctl harness defect it uncovered is fixed (0e30285a4)
- docs(agctl): commit the fold-in review with its controller corrections (771c8f244)
- docs(controller,agctl): file CTL-125 and correct three stale backlog statuses (283a37c99)
- docs(agctl): AGC-26 was a phantom — file it with its real text (6ce024dbf)
- docs(agctl): AGC-17's role paragraph landed — entry point and contract both closed (2104b0858)
- docs(agctl): close AGC-17 — Claude has a job and a review entry point (fbad902f6)
- docs(agctl): AGC-25 implemented — vocabulary landed, emitters remain (AGC-27 filed) (9135cbe5a)
- docs(agctl,nyxloom): file AGC-24/25 and NL-97 from the 2026-12-14 design round (1f025f872)
- docs(agctl): file AGC-8 — one Python verb for pi route readiness and run mode (0edb3e282)
- docs(agctl): rev 5 is approved, P01/P02 landed; file CTL-109 (9858de6d9)
- docs(agctl): link the context-economics model from the README (be5ea8f44)

### Testing
- test(controller): replay parity across the real context adapters and WEIGH equality (Step 6 slice 4) (8b31cee26)
- test(agctl): behavioural coverage for controller.persistence at 100% line+branch (AGC-84 slice 3) (a0fbde6d2)
- test(agctl): differential Node JSON projection vs controller_config.snapshot (Step 3 slice 5) (9e9064630)
- test(agctl): cover estate _setting error branches (no binding, absent leaf, non-integer value) (d627d9315)
- test(agctl): cover handle lifecycle/adapter/CLI branches to 100% line+branch (AGC-84 slice 3) (c5e158a83)
- test(agctl): say exactly what the three guards compare, and note the import-time stand-in (a5784d40c)
- test(agctl): the walk must account for the WHOLE registry, not just what it visited (3c87c53c2)
- test(agctl): every registry help example must parse (371224742)
- test: pin the complete provider dialect vocabulary (f8c2627f5)
- test: witness provider dialect ownership (1fbb1b326)
- test: witness Claude dialect capability behavior (cd8d9edfd)
- test(agctl): cover the digest's remaining branches (a8e4e3912)
- test(agctl): the digest witnesses follow the header they actually read (2ee2b1567)
- test(agctl): red-first witnesses for the estate digest (AGC-52 step 2) (941762f10)
- test(agctl): the watch verbs print the record under --json (33087cba1)
- test(agctl): the session-id witness asserts the record it actually targets (1a26f8bd6)
- test(agctl): red-first witnesses for the session watch registry (AGC-52 step 1) (2f81566df)
- test(agctl): exercise the between-messages pause, which the gate measured as MISSED (425723e13)
- test(agctl): the live-account tests build their own Codex home, so they run anywhere (8fd20d31a)
- test(agctl): the PHASE-line tests agree with the lane, not with this shell (5e36f0b2c)
- test(agctl): close AGC-27 — the 100 % floor is a guard again, not a warning (f5f178e1c)
- test(agctl): state.py reaches the lane's 100 % floor; drop its dead pattern (04985a6a9)

<!-- cmru: pending release notes begin -->
- AGC-85: `agctl estate` decides gate-slot and run-lock occupancy with a non-blocking kernel
  `flock` probe on each lock file (opened read-only, `LOCK_EX | LOCK_NB`, unlocked and closed at
  once — the read `remote-gate.sh status --occupancy` takes) instead of `/proc/locks`, which
  reports provably held bash `exec {fd}` flocks as free. `sources.LockTable` is now a stateless
  probe (`LockTable()`; `parse_proc_locks`/`read_proc_locks`/`LockEntry` are retired with
  `PROC_LOCKS`); a held lock reports the lock file's own `pid=<n>` record as holder pid when it
  parses, else none; a file that cannot be opened or probed is `unknown`, never `free`. README
  and estate/runs docstrings restated to match.
- Step 6 wording follow-up (2026-12-29): the controller-config snapshot header, `agctl config`
  CLI/help text, `agctl/README.md` and the module docstring no longer say "shadow mode" — the
  typed snapshot is live since 2026-12-29 (launchers read it through `lib.sh`, default `toml`;
  legacy `.env.controller.local` only under `AGCTL_CONTROLLER_CONFIG_LEGACY=1`). No behaviour
  change; `test_controller_config.py:589` asserts the new header.
- Step 6: the controller host-configuration source default is `toml` since 2026-12-29 (was
  legacy; `lib.sh` `controller_config_source()`); the `controller.defaults.toml` header now
  describes the typed host `~/.config/agctl/controller.toml` as the live source rather than
  shadow mode, and `docs/CONSUMERS.md` / `docs/design/agctl/DESIGN.md` state the flip and the
  `AGCTL_CONTROLLER_CONFIG_LEGACY=1` rollback.
- Step 7 (7A/7B/7C): `agctl.controller.templates` is composed by the `h-*-job.sh` wrappers via
  `scripts/controller/ctl-templates.py` (7A, `a7ba43d2e`); `ctl compact` executes through
  `agctl.controller.compaction.compact()` with detached `spawn_helper`/`launched-detached`
  launch and `AGCTL_COMPACT_EXECUTOR` rollback (7B, `df3df63f7`); `scripts/controller/context-policy.json`
  is retired (deleted in `0f6fdd866`), the typed `agctl/src/agctl/controller.defaults.toml` /
  host `controller.toml` snapshot is the one source of the context/worker thresholds and
  texts, and `tests/test-config-centralized.sh` checks schema / live consumers / mutation
  ownership (7C, `a8ffe2be9`).

- CTL-238: `agctl/src/agctl/selection.defaults.toml` ships the `[[selection]]` policies a fresh
  install runs on when `agctl.toml` declares none (`controller` → `od-eco`, `od-eco-github2`;
  `implementer` → `impl-github2-luna`, `impl-volker-luna`; `reviewer`/`series-reviewer` →
  `review-sol`; read through `config.resolve("selection.toml")`, warning held on `Config` until
  `selection_policies(config)`); `routes.defaults.toml` gained `od-eco-github2` and
  `impl-volker-luna`. `agctl limits --from-shell <file> [--json]` (`limits_shell.py`) converts a
  `scripts/controller/ctl-limits.sh --json` document into `agctl-limits/1` observations/hints
  (pure document join, attribution by `auth_home`, never probes). The limit-aware picker
  (`scripts/controller/ctl-pick.py`, `ctl pick`) uses both. Docs: DESIGN §16, README,
  `docs/DESIGN-GUIDE.md`, `docs/CONSUMERS.md` 7b.

- DEC-016: per-model pricing table `agctl/src/agctl/models.defaults.toml` (shipped default, layered through `config.resolve` with `~/.config/agctl/models.toml` overriding): `[model."<id>"]` carries `input`/`output`/`cache_read` (USD per million tokens) and an optional `factor` multiplying all rates; `[provider."<p>".model."<id>"]` overrides factor and/or rates per provider (a `[[role_profile]]` names `provider = "<p>"` to pick it). Shipped deepseek prices: base $0.30/$1.20/$0.006 per M, eco (`deepseek-v4.1-flash-eco-1214`) at `factor = 0.27` (effective 0.081/0.324/0.00162); `deepseek-v4-pro`/`deepseek-v4-flash` prices are marked UNVERIFIED. `config.ModelPrice` gains `effective()` (factor applied). `[[role_profile]]` now references its model and does NOT repeat prices: a repeated price key for a table-priced model refuses, and an unknown model with neither a table entry nor explicit prices refuses naming the file/table/key. `advice_values()` emits the EFFECTIVE pricing in the existing `pricing` dict shape, so `Pricing(**config['pricing'])` consumers are unchanged and `factor` never appears in the strict `Pricing` dict.
- AGC-68 corrects SEVEN help examples that could never run — `pi`'s three named a `check` subcommand the verb does not have, `auth`'s two named `reseed`, and `resume`'s two omitted the REQUIRED `--resume REF` — and adds `agctl/tests/test_help_examples_parse.py`, which parses EVERY example in the built registry (the 27 behind the five delegated verbs included) and floors both the total and the delegated share, so an emptied or shrunken registry cannot pass vacuously.
- AGC-66 enables Claude Code with `anthropic` and `openai-compatible` dialects and derives provider dialect validation from the same capability table; shipped route defaults and effort values are unchanged.
- AGC-61 adds `ctl state prune` for plan-bound, atomic multipart STATE section edits with protected pointers and before/after receipts.

### Monitors are a session subscription and the hook delivers a batched digest (AGC-52)
- `agctl watch add|list|remove` records what a SESSION cares about (`gate|run|lease|launch` plus
  a selector) as ONE record keyed by the session id under the jobs home, so a subscription
  outlives a context window and a successor reads its predecessor's. Identity is
  `kind:selector`; `add` MERGES, `list` on an absent registry is empty rather than an error, and
  `remove` of an unknown id refuses and lists the ids it knows. `list` is read-only; `add`/`remove`
  write only the caller's own record.
- `agctl estate --digest` prints the header text UNCHANGED and then one digest section of the four
  triggers a controller must look at: a gate verdict that is not PASS (`BUDGET_EXCEEDED` marked
  `UNPROVEN` when the lane log shows `0 SURVIVED`/`0 FAIL`, AGC-51), a run that ENDED and nobody
  acted on, a run STALLED or a tool HUNG past its configured threshold, and a launch that is
  unsteerable (`.transport` = `print`) or a tool call a permission check BLOCKED. Every row names
  the evidence file to open. Two calls on an unchanged estate print byte-identical text, which is
  the property the delivery rests on. `--json --digest` is refused (exit 2) like `--json --header`.
- The `MONITORS` line of the header now reads the watch registry, so the estate design's
  `monitors: see prose` (`docs/design/agctl/DESIGN.md` section 3) is gone.
- `scripts/controller/hooks/ctx-hooks.py` (the PostToolUse delivery) collects the digest at most
  once per `estate_batch_seconds` bucket, caches it in
  `<state>/hooks/estate-<session>-<who>.json`, and injects it ONLY when it changed (bounded to the
  hook's 9,000-character cap, alongside the pressure note). The first successful collection is a
  silent baseline; a collector that cannot deliver prints `ESTATE FAILED: <bounded reason>`, so
  silence means "nothing changed" rather than "the watcher is dead". `PreToolUse` records ONE
  content-free `blocked-call` line (tool and a bounded reason, never the call's arguments) at both
  deny sites, which the digest reports; nothing in the hook auto-approves a denied call.
- New configuration: `estate_batch_seconds` in `scripts/controller/context-policy.json`'s
  `controller` block is the ONE owner of the bucket, with `CTX_ESTATE_BATCH_SECONDS` as the caller
  override; `CTX_ESTATE_CMD` points the hook at a different collector (`agctl estate --digest`
  is derived from PATH otherwise). No literal default lives in a script.

### Context: `is_sidechain` on every canonical event, and a `context lifetime` verb (AGC-44 residue)
- **AGC-44 want 1 is landed.** Both readers now put `is_sidechain` on EVERY canonical event they
  emit — `session_start`, every marker (including the `in_place_compaction` one derived from
  `compactMetadata`), and every request. Claude's value is the entry's own `isSidechain` flag,
  read as `false` when the entry states none (measured 2026-12-17, keys only: a main transcript
  carries `false` on its user/assistant/system/attachment entries and no key on its filler
  entries, while a `<sessionId>/subagents/agent-*.jsonl` transcript carries `true` on those same
  four types — 984 such files on this host); a non-boolean value is refused with its line, and
  one response may not mix sidechain and main-chain content-block lines. **Pi records no such
  field at all** (measured 2026-12-17 over 12 real v3 sessions, 3,433 records of the seven entry
  types the format uses; the only parent-like key is `parentId`, the in-session entry tree), so
  the Pi reader states `false` on every event and its docstring carries that measurement instead
  of leaving a bare literal.
- Every request also carries `tool_calls`, counted from Claude's `tool_use` blocks over the
  response's content-block group (1–11 per response measured) and from Pi's `toolCall` blocks on
  the finalized assistant message (19 of 19 `toolUse` messages carried one; 19 `toolResult`
  messages matched them, `pending` streaming messages are skipped before the count).
- **AGC-44 want 4 is landed** as `agctl context lifetime` (a new verb in the existing
  `agctl context` surface, not a new top-level command, because it reads the same three inputs
  `advise` does and needs no configuration). It groups events into resume-to-yield intervals
  following decision §4g: a lifetime ends at `handoff_complete` (a completed self-yield),
  `in_place_compaction` or `session_end`, and `preparing_handoff` stays inside the interval it
  ends. Each interval reports its four token classes, its tool-call count, `closed`/`closed_by`
  and the grouping key `(role, model, effort, blocks, task class)`. Chains are keyed by
  `(session_id, is_sidechain)`, so a subagent's interval is never pooled with its parent's.
  `role`/`model` come from that chain's own `session_start`; `effort`, `blocks` and `task_class`
  are the literal `unknown` with their reason in `derivation` — the event surface carries none of
  them, and a substituted guess is the defect, not the fix. Output schema is
  `context-lifetime/1`; `examples/context/events.jsonl` gained the now-required
  `is_sidechain`, and README, DESIGN-GUIDE, CONSUMERS and CONTEXT-ECONOMICS are updated with the
  new event keys and verb.

### Shipped defaults are named `.defaults.toml`, and `~/.config/agctl/` decides (AGC-45)
- The three registry files are renamed `providers.defaults.toml`, `routes.defaults.toml` and
  `accounts.defaults.toml`. `.sample` read as "copy this", which is the opposite of what they are:
  they ARE the product defaults, ship as package data and are replaced on every release. The
  rename is whole — `pyproject.toml` package-data, the modules' docstrings, `README.md`,
  `docs/{CONSUMERS,DESIGN-GUIDE}.md`, `docs/design/agctl/{DESIGN.md,PLAN-2026-12-13-controller-seat.md}`
  and the loader tests all move together, and `test_cli_entry` now fails when a
  `src/agctl/*.toml` path CONSUMERS.md documents is absent from the package or from package data.
- **`~/.config/agctl/` is read, and it wins.** Before this change nothing under `src/agctl/`
  mentioned `XDG_CONFIG_HOME`: the readers took `$CONTROLLER_HOME/<name>` (`~/controller`) and a
  value placed in the operator's agreed live-config home did nothing — silently. ONE resolver
  (`config.resolve`) now chooses every named file — `providers.toml`, `routes.toml`,
  `accounts.toml`, `agctl.toml` — in this order: an explicit `--registry`/`AGCTL_TOML` value, then
  `~/.config/agctl/<name>` (or `$XDG_CONFIG_HOME/agctl/<name>`), then `$CONTROLLER_HOME/<name>`
  with a `[WARN]` on stderr naming the file, then the shipped `<name>.defaults.toml` with a
  `[WARN]` naming the default. A legacy file that the live-config home shadows warns too, so a
  dead copy cannot masquerade as a live one.
- An explicitly named `--registry /x/routes.toml` still takes its `providers.toml` from that file's
  own directory, and refuses by name when it is absent; the payload builders now receive both
  resolved paths instead of joining `routes_path.parent` (which reads the wrong name once the path
  is the shipped `routes.defaults.toml`).
- A missing file in every layer is still a refusal, and it now lists the three paths it tried.
  Nothing moves the legacy files: the resolver reads them second, and a host migrates its own when
  ready (the operator's "not in scope" for AGC-45).
- Tests: the shipped-default chain has witnesses for a config/legacy DISAGREEMENT (the config file
  wins and the legacy file is named), for a default-only host (the default loads and the warning
  names it), for the no-layer refusal, and for `agctl.toml` resolving through the same order.


### Claude Code transcript input for context advice
- AGC-44. `agctl context advise --claude-session PATH --role ROLE` now maps Claude's four
  usage counts into the same canonical events as Pi. It refuses mixed session ids, model
  changes and misplaced state markers; `compactMetadata` stays additive through
  `read_claude_compactions` while the event stream uses `in_place_compaction`.
- AGC-44 fix. One request is now emitted per `message.id`, not per JSONL line: Claude writes
  one line per content block of one response with the whole usage repeated (2.04x measured on a
  real transcript), so the row sits at the group's first line and uses the first member with
  non-zero input tokens; an all-zero group becomes no request. `<synthetic>`/API-error placeholders
  are skipped before the one-model rule. `--start-point LINE|UUID` observes only the segment from
  that entry, because a real transcript begins warm and a whole one is refused with that remedy.
  The reader streams twice (validate, then emit): 291 MB measured at 42 MiB peak RSS instead of
  materialising the file. The parse refusal wording and the marker vocabulary moved to
  `context/transcript.py` so the Pi and Claude readers share a contract.

### controller-handover: the plan path is the role's own, and resume-read prints it (2026-12-16, AGC-43)
- Step 3 no longer says "Update `plan.yaml`": it names the derived path (`.controller-state/../plan.yaml` for
  the main controller, `.controller-state/<role>/plan.yaml` for a project role), says `resume-read.sh <role>`
  prints it as the PLAN slice, and says a controller never edits another role's plan -- the bare `plan.yaml`
  is what made a project controller write main's.

### Classify review receipts and material in the estate reader (2026-12-16)
- AGC-38 r3. The run scanner now classifies `.review` receipts, legacy `.review/` material,
  `.review-d/` material, and anomalous paths (including dangling symlinks) before its generic
  file/directory scan. Legacy material and anomalies cannot make a successful `.done` appear
  ended; the estate run detail includes each present review-path class.

### One account registry and an allowance reader that cannot invent a figure (2026-12-15)
- AGC-11. Account identity lived three ways (`model-defaults.json`, `account-home.py`, each
  wrapper's own route case). `agctl accounts` now reads ONE `accounts.toml` (nine labels,
  including the missing `pi:openai-codex-*`), reports each label's harness, provider and
  credential location, and says whether that credential resolves — never an allowance figure
  (records §12.2 keep readiness and allowance apart).
- `agctl limits` reports every account with a CLASS. Codex is `live`: measured on
  codex-cli 0.177.4, `account/rateLimits/read` answers over the app-server and costs no
  inference (`account/rateLimits` without `/read` is REFUSED, so the name is pinned to the
  one that answered). Everything else is `unknown` — `used_percent` is None, never 0 — and
  Open Design's local `blocked_until_epoch` is a HINT, ordering only, with the provider's
  402 as authority.
- Three defects were measured while writing it, each fixed: reporting only `primary`
  rendered a nearly-exhausted account as untouched (live response: primary 0 % beside
  secondary 72 %); the readiness check assumed `auth.json` for every harness, so a
  WORKING Anthropic subscription read as not-ready (pi writes `auth.json`, Claude Code
  writes `.credentials.json`); and a key account that also names an `auth_home`
  (`codex:opendesign-*`) was judged on the home and read as ready with no usable key.
- `blocked_until_epoch: 0` is upstream's "nothing recorded" sentinel, so a zero is not a
  hint. The app-server handshake writes its lines one at a time: a single write of all
  three lets the server close the pipe before it answers.

### The estate's R0/R1/R3 gate is declared and wired (2026-12-15)
- AGC-5. agctl declared only an ad-hoc pytest lane, so a release could not claim the estate's
  R levels and nothing proved the gate REJECTS a seeded defect. `assay.toml` now declares the
  `agctl` lane at rigor R0/R1/R3 with the 100% line+branch floor, judged over the PARSER
  surface (`sources.py`, `runs.py`, `estate.py`, `gitstate.py`, `routes.py`, `providers.py`,
  `state.py`, `creds.py`, `jobs.py`, `capability.py`, `bounded.py`, `config.py`, `context/`).
  The three `*cli.py` shims, `__init__.py` and `__main__.py` are deliberately not targets --
  they bind argparse to functions the suite covers, and mutating an argument string proves
  nothing about a reader's decision. R3 canary = import-break in `sources.py`, which every
  CLI path imports, so the suite fails at collection.
- `run-gate.toml` adds the `assay` lane (outer 30m against the inner 20m) and KEEPS the `tests`
  command lane: it is the ~2-minute cockpit feedback path a controller runs interactively and
  carries no rigor claim. `run-gate lanes --check --all --strict`: 50 projects, 170 lanes,
  0 failures, 0 warnings.
- **NOT yet run:** the lane itself needs a linked worktree (`run-gate assay` refuses the main
  checkout because git-ignored secrets would be visible in the container). AGC-5 stays OPEN
  until that lane passes and its canary rejects.


### Operator redirection: trust first, framework before rigor (2026-12-13)
- The ephemeral/atomic Codex-review rewrite was **deleted unmerged** (474 lines; worktree
  invariance by hashing HEAD/index/modes/diff, atomic report publication, NOT-SETTLED). Operator:
  *"too complicated, we need to trust"*. The framework states the rule and the **controller
  decides placement** (temporary → controller-owned territory; persisted → repo/project); it does
  not prove compliance by measurement.
- Target shape restated: a small framework that starts harnesses on our config/auths, provides
  self-compaction, estate information and shared monitors, with templates/prompts carrying the
  guidelines and policies.
- **Harness parity is a precondition**: every capability is specified against claude, codex AND
  pi. A mechanism justified only for Codex does not exist.
- **A role is a PROMPT, never a sandbox** (operator). A reviewer may run validation and make small
  correctness fixes because its brief says so; no harness's tools are narrowed to enforce a role.
  Every harness carries every role; *impossible* is a last resort, not a design position.
- **A series is a review scope at the merge point**, not a role tier: the whole diff of a completed
  group (e.g. 2 backlog items x 3 packages, all 6) reviewed once before that group merges to main.
  The controller declares it; nothing infers it.
- **Self-restart onto another account is a first-class goal (AGC-20)**: when an account's session
  limit nears exhaustion the agent is informed, can request/schedule a restart naming a different
  harness/provider/account/model/effort, and it runs **in the existing persistent tmux pane** via a
  detached helper — so it outlives the dying session, and is almost lossless from the persisted
  STATE/HANDOFF/guidance/resume prompt. This corrected a claim: a harness-internal monitor dies with
  the session, but the **pane does not**.
- **The whole self-compact becomes ONE call** (record §16.1): pane preflight (present, idle, prompt
  field clear), persist every element (handover, guidance, resume prompt, rotation), in-tool
  mechanical checks (caps, totals, a named first action), then `/compact` and the receipt bound to
  the session id — returning the outcome including tmux state. Atomic meaning one call completes
  the path or fails naming the step, not a filesystem transaction.
- **Harness support tiers** (operator, record §16.2): first grade **claude + pi** (a gap is a
  defect), second grade **codex**, **opencode REMOVED for now** — `ctl` must refuse it explicitly
  rather than drop the case.
- **Atomic verbs, not agent-written mini scripts (AGC-21)**: no hand-rolled 3-5-file edits across
  separate calls, no heredoc `python3` that splits/archives/patches/verifies a state file. If a
  routine operation needs an agent-written script to be safe, **the tool is missing a verb**.
- **Snapshot-derived "remaining" is REMOVED** (not downgraded): a number that looks like an
  allowance and is not one is worse than no number. **Live is the only allowance source** — for
  OpenAI the Codex app-server JSON-RPC. Anthropic (no usable subscription API) and Open Design
  (needs reading plus a web-site login) stay **open backlog entries** with allowance unknown.
- **Analysis belongs on the SESSION FILE, not on account usage.** For estimating the optimal
  compaction point — dynamic compaction pressure driving self-compaction — read the running
  transcript (Claude `.jsonl`, pi session, codex rollout). That is `nyxloom-harness` territory
  (`nyxloom/tools/jsonl-metrics.py`); the controller consumes the signal and does not grow a
  second parser. Filed as AGC-16.
- **Rate-limit snapshots are a lower bound, not an allowance**: they cannot attribute consumption
  across a shared account and are stale by construction. Allowance is **live** (the provider's own
  channel — Codex's app-server RPC, no inference cost), **stale snapshot** (tie-break only), or
  **unknown**. Pi/Claude/OpenDesign allowance is per-provider work, not written off.
- **Prompt text is shared data; skills are pointers**, so the scripts and agctl read one tracked
  role-template set instead of restating it (restating is what made `controller-handover` stale).
- **Feature-first, then freeze**: fix the scripts until they are consistent and surprise-free,
  get core features working, and *then* declare CTL-40 in force for new development. A bash script
  may call agctl in the interim where that is cheaper than porting.
- Operator answers: `AGENT_ROLE` **accepted**; reviewer authority **accepted** and
  `review-prompt-rules.md`'s "execute nothing" ban **removed** — reviewers may run things to
  validate and make small correctness fixes themselves, and must report suggestions beyond
  correctness; series review means **reasonably stronger and cost-efficient**, not "strongest
  available", with the controller deciding deviations; controller-owned policy and
  resets-first-within-class **accepted**.
- **A controller launch hint outranks the config default** (impl/review/model for the controller's
  lifetime). Resolution is hint → policy → default; a suggestion never overrides the hint.

### AGC-9 merged: a Codex review selects its own role
- `scripts/controller/h-codex-review.sh` now exports `CODEX_RUN_MODE=review` itself. Precedence
  rule 3 in `lib.sh` (the caller's environment beats the config files) is why the wrapper's own
  export also beats `.env.controller`'s `implementer` default — previously every Codex review was
  briefed as an implementer and carried the E-021 yield block.
- `test-wrappers.sh` now drives the review **wrapper** with `CODEX_RUN_MODE=implementer` set by the
  caller, so the suite fails if the wrapper stops selecting the mode itself.
- Lanes: branch head PASS (`rgw-20261213T114517-p2564978-suite-v1001`), merge product PASS
  (`rgw-20261213T123008-p2658913-suite-v1001`, bound to `run-gate.commit=0d5763a575fa`, exit 0).
  Scope: both are the `suite` lane against fake-`codex` fixtures, so they prove the merge broke
  nothing — not that the wrapper selects its role against a live harness.
- Merge `0d5763a57` resolved three conflicts by keeping both sides' orthogonal additions
  (`${project_doc_args[@]}` from main, `${codex_exec_flags[@]}` from the branch) at all three
  `codex exec` invocations. The separate ephemeral-report rewrite that shared that worktree is
  preserved unmerged on `wip/codex-review-ephemeral-suspend-20261213`, not part of this change.

### Backlog: the role, allowance, selector and skills work is filed (AGC-9..AGC-13)
- **AGC-9** (high, fix exists unmerged): a Codex review through `h-codex-review.sh` appends the
  IMPLEMENTER rule set and the E-021 yield block because the wrapper never sets `CODEX_RUN_MODE`;
  `codex-review-ephemeral-20261212` fixes it, so this is a merge decision. The existing parity test
  cannot see it (it passes the mode by hand).
- **AGC-10** (high): one cross-harness `AGENT_ROLE` instead of `PI_RUN_MODE`/`CODEX_RUN_MODE`/
  nothing, with tracked role templates that carry the workflow contract (implementer self-review;
  separate review after a non-trivial package; a separate SERIES review when a series completed and
  a distinct model exists; the reviewer may always make easy fixes under its own trailer and must
  report quality, not only correctness). `review-prompt-rules.md` contradicts `rules.md` today.
- **AGC-11**: no allowance reader covers any Pi route (`ctl-limits.sh` enumerates four Codex routes
  only), and account identity is split three ways; ports to `agctl accounts` / `agctl limits`.
- **AGC-12**: the deterministic selector — eligibility, controller-owned policy, rank inside an
  accepted class, explanation out. Explicit route pins survive as audit identities.
- **AGC-13**: skills ship as package data (`register_skills_verbs`) and the `controller-handover`
  skill is stale in five load-bearing ways (location, nonexistent verbs, block cap 8000 vs the
  enforced 3000, DESIGN section numbers, `resume-read` usage line). `agctl` becomes a released
  project, gated on the wheel installing its skills.
- The reasoning record for all of the above:
  `.controller-state/agctl/DECISION-route-selection-and-roles-20261213.md`.

### Added
- A read-only adapter for persisted Pi session version 3 files, used by
  `agctl context advise --pi-session PATH --role ROLE`. It normalizes finalized
  assistant usage and exact `AGCTL_STATE v1` marker lines in user messages,
  refuses unknown session versions and later model switches, and treats
  `totalFromProvider: false` cost estimates as absent. The documented consumer
  command uses a synthetic fixture.
- First-party context economics in `src/agctl/context/` and the read-only
  `agctl context analyze|advise|replay` verbs. Inputs are explicit scenario JSON,
  normalized event JSONL and advice/replay JSON; outputs use
  `compaction-batch/1`, `compaction-advice/1` and
  `compaction-boundary-replay/1` (with nested `compaction-simulation/1`). Missing
  assumptions and observations stay unavailable with reasons, infeasible forecasts
  name their reason, and advice never changes harness limits. `[context]` sample
  counts and `[[role_profile]]` pricing/headroom facts load strictly from
  `agctl.toml`; `AGCTL_TOML` selects an alternate file. Committed fixtures under
  `examples/context/`, context tests, README and adoption/design/equation docs
  carry the reference cases and consumer contract.
- The two launch registries of DESIGN §5 and their read-only views:
  - `agctl/src/agctl/providers.py` loads `$CONTROLLER_HOME/providers.toml` strictly: services
    and their accounts (`kind`, `api_dialect`, `base_url`, the documentation-only
    `default_effort`, and per-account `auth_home`/`key_var`/`env_file`, with `~` and relative
    paths resolved once at load). An unknown key, a bad dialect, a duplicate identity, an
    invalid effort or a bad `schema_version` refuses the whole file with exit 2 naming the
    file, table and field; an absent file refuses naming the path instead of reporting "no
    providers". (Since the schema 2 conversion below, the duplicate identity is the loader's
    own check rather than `tomllib`'s repeated-key refusal.)
  - `agctl/src/agctl/routes.py` loads `routes.toml` against that registry: `provider`, `account`,
    `model`, **`effort`** and `harnesses` are all required, the account is resolved inside the
    named provider (never a global account namespace), and every listed harness is checked
    against the provider's dialect. A route's effort is its own stated value; a provider's
    `default_effort` is documentation and is never inherited (DESIGN §5.4).
  - `agctl/src/agctl/capability.py` owns the one enabled `(harness, api_dialect)` pair set for
    this milestone (`pi` with `openai-codex` and `openai-compatible`), the seven-value effort
    vocabulary (`off, minimal, low, medium, high, xhigh, max`) with `check_effort`, and a
    refusal that lists the valid pairs.
  - `agctl/src/agctl/creds.py` resolves one credential value: the inherited environment first,
    the declared `env_file` only when the name is absent there (an empty value counts as
    absent), and absence is a refusal naming the variable and the file, never an empty string.
    The env file is parsed as data (`export KEY=VALUE`, comments, blank lines), never sourced,
    and a malformed line is refused by its line number, never its content.
  - `agctl providers` and `agctl routes` print the loaded registries and exit 0, with
    `--registry PATH` and the built-in `--json` (`agctl-providers/1` / `agctl-routes/1`).
    `agctl providers` labels each account's credential readiness in its own field
    (`ready` / `not_ready:<reason>`) and never merges it into a model-availability claim;
    `agctl routes` marks each effort as the route's own stated choice. An unknown
    `--provider`/`--route` selector exits 2 naming it and the declared ids. Both verbs are
    read-only: no file is written, no lock is taken, no host or network is reached and no
    subprocess runs.
  - `providers.sample.toml` and `routes.sample.toml` beside the modules are the DESIGN §5.5
    starter facts (the two subscription agent directories, the two OpenDesign key variables
    read from `~/.env.ai`, `impl-github2-luna` at `xhigh`, `review-sol` at `medium`, `od-eco`
    at `high`). They are data, never a default: nothing falls back to them and a missing live
    file is a refusal naming its path. `README.md`, `docs/DESIGN-GUIDE.md` and
    `docs/CONSUMERS.md` document them, and a lane test loads every TOML block and every
    `agctl` command the consumer guide prints, so doc rot is a red lane.
- New project `agctl` at the repository root (`src/agctl/`): the agent-control package of
  `docs/design/agctl/DESIGN.md` section 2 (controller state, the run registry, the estate
  view). Registered in `cmru.orchestration.toml` at L1 (its wheel requires `cli-extended`),
  with a `cmru.toml` release contract and one gate lane, `tests`.
- `agctl estate` reads every input of DESIGN section 4a and prints one row per package, each
  cell with its value, source, state and mtime, in text and in the `agctl-estate/1` schema:
  git (`git worktree list --porcelain`, `git branch --merged origin/main`, both
  `--no-optional-locks`), the legacy flat run records (`.done` outcome with the `REVIEW-*`-wins
  rule, `.live` context, `.wt`/`.route`/`.thread`, the `.last.txt` READY/YIELD position and the
  `<run>-y<N>` chain), `runs/<id>/run.json` when present and valid, the remote-gate results
  under `$CONTROLLER_HOME/remote-gates/`, the gate lock files with held/free decided from
  `/proc/locks` by device and inode, the peer `STATE.md` package lines (marked `unverified`,
  with the designator as its own cell), the handover's `MERGE QUEUE` line and the own and
  per-peer handover ages. A source without a reader yet reports a stated `unknown` with its
  reason instead of a plausible-looking value.
- `agctl estate --header`: the compact injected block of DESIGN section 8 item 1d (the
  handover's merge queue, falling back to unmerged worktree branches and their heads; held
  leases; live runs with a bucketed context figure; per-peer and own handover age buckets),
  stable order, bucketed ages and context so an unchanged estate prints byte-identical text,
  each line bounded where it is composed, and a 4096-byte cap with a `[truncated]` marker.
- `agctl.toml` read model (`[runs].legacy_dirs`) plus the documented `$CONTROLLER_HOME` /
  `$CONTROLLER_RUNS_DIR` / `$CONTROLLER_REPO` resolution of DESIGN sections 3 and 4.
- `bounded.py`: every read is bounded by construction — record files by head, `STATE.md` by
  size, and the files whose answer is their *last* matching line by a streaming scan
  (`last.txt` position, `lane.log` verdict, `HANDOFF.md` merge queue), never by a tail window.

### Changed
- **The provider and route registries are `schema_version = 2`: arrays of tables, not root
  tables.** Every entry is now a `[[provider]]`, `[[provider.account]]` or `[[route]]` element
  naming itself with `id = "..."`, so an id is a *value* and TOML's dotted-key splitting has
  nothing to split — the rule that a dotted id had to be quoted (`[provider."gpt-6.2-sol"]`,
  because `[provider.gpt-6.2-sol]` splits into `provider.gpt-6` + `.2-sol`) is gone, with the
  guard that enforced it. A `schema_version = 1` document, or one still written as root
  tables, is **refused** with the file, the version found and the arrays to write instead; it
  is never translated or auto-migrated. Because `tomllib` accepts two `[[provider]]` elements
  with one `id`, the loaders now own the duplicate-id checks they used to borrow from the
  parser: a duplicate provider id, a duplicate account id within one provider and a duplicate
  route id are refused, the same account id under two different providers stays legal, and an
  orphaned `[[provider.account]]` is refused by name. `providers.sample.toml`,
  `routes.sample.toml`, `README.md`, `docs/DESIGN-GUIDE.md` and `docs/CONSUMERS.md` show the
  new shape; the consumer guide's stale "quoting is mandatory for a dotted id" sentence is
  replaced, and a lane test loads every TOML block the guide and the README print.
- `docs/design/agctl/DESIGN.md` is amended from rev 4 to **rev 5** for AGC-6. It records the operator's provider/account/model/effort tuple, split provider and route registries, Pi-first capability matrix, provider/account availability view, effort override, and strict cached-resume / explicit cold-fallback contract. This is a docs-only design gate; no runtime behavior has changed. AGC-6 ownership moves from `platform` to `vbpub-agctl`.
- **Rev-5 round-1 review applied (2026-12-05), docs only.** One contract changed: `effort` is now a **required** field of every `[route.<id>]` and a provider's `default_effort` is documentation that no launch reads (DESIGN §5.1/§5.4), matching the operator's "Every route fully explicit" answer. Three review questions became recorded decisions with measured sources: OpenDesign usage/reset stays a stated `unknown` for milestone 1 with three delivered facts (credential readiness, per-model effort set, provider-stated resets) and one named phase-1b usage reader; the Codex **adapter** order after Claude Code is deliberate while Codex wrapper parity already stands on `main` (CTL-102 `48a33b676`); and the initial-facts table now names the literal agent directories (`~/.pi-codex-volker`, `~/.pi-codex-github2`) and declares the effort-supported source (pi's own RPC `get_available_thinking_levels`, which was measured to disagree with a `thinkingLevelMap` and therefore outranks it). No code, no test change.
- **The row key is the whole slug after the stamp** (`core-ciu-r2fix`, `edge-relgate`,
  `plat-22c-resumebusy`), not the topic: one row is one package, never an aggregate of
  several. `STATE.md` prose joins on the topic (the only stage a branch slug and a `P-<topic>-
  <designator>` line share) and reports the designator separately.
- **Runs with no worktree get a row**, and a run joins its branch's row through its `.wt`
  path when that path is readable — so the runs are reported whether or not the branch still
  exists.
- **A gate result joins a row only on that row's head** (exact or a prefix of ≥7 characters).
  A project-directory collision is named in the `detail`, never printed as the row's verdict.
- **A repository that cannot be resolved costs the git cells only**; the run, gate and state
  rows still render. The root comes from `$CONTROLLER_REPO` then the caller's cwd — the
  controller home is never asked.
- **A run's liveness is derived**: a free `.lock` with no `.done` is `DIED`; no lock file at
  all is `undecided`. Neither is listed as live.
- **An unreadable directory degrades its own source**: runs, gate locks, gate results and peer
  state directories are listed through a guarded walk that carries the reason into the cell,
  the header line and the JSON (`sources.*_detail`).
- **A peer is a directory holding `STATE.md` or `HANDOFF.md`**; `archive`, `hooks`, `runs`,
  `e021`, `scratch-*` are no longer printed as controllers with `unknown` state.
- **Exit codes**: a configuration refusal and the `--header --json` refusal both exit 2, as
  documented; `ConfigError` carries `exit_code = 2` because cli-extended otherwise reads 1.
- The merge listing asks for `%(refname)` and strips `refs/heads/`: `%(refname:short)` prints
  `heads/<name>` when a tag shares the branch name, which would turn a merged branch into a
  merge candidate.
- The project starts at cmru template revision 5, the revision `cmru standards` demands today
  (`cmru/src/cmru/standards.py:29`): a brand-new project has no legacy to migrate, and no lane
  runs `cmru standards`, so starting at 4 would ship already stale.
<!-- cmru: pending release notes end -->
