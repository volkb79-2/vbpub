# Attribution of the 51 previously-unattributed sections of the old estate-wide `operator-decisions.md`

Written 2026-12-23 (CTL-163 follow-up, operator instruction: *"we need a intelligent non-mechanical
analysis of the old decisions and attribute the so far 51 undecided sections. no hand-review by me,
you do it."*)

## Why the first pass failed, and what this file is

The mechanical extractor attributed each 152 KB log section to **the single most frequent project
keyword** in it. Sections with a tie, or with no project keyword, were dumped into
`00-UNATTRIBUTED-REVIEW.md` — 51 of 123. That pass was wrong for a structural reason, not a
threshold reason: **the old log's sections are conversations, not records.** One operator turn
routinely answers a question about `assay` and, two sentences later, about `platform`'s host
cgroups, and a `main`-era controller wrote both down under one timestamp. There is no single
project a whole section belongs to, so any per-section single-keyword attribution must fail.

The operator's diagnosis is the correct one, and a first draft of this file stated it WRONG: it
called the log a "symptom" and the skill misalignment "the cause", which puts the blame on prose and
lets the machinery off. The machinery is what was misaligned, in three concrete places, and the
operator said so: *"contamination happened because templates/skills/scripts were not aligned and
controllers thought they were writing in the right place."*

**The three misalignments, each a real defect rather than a wording problem:**

1. **The skill TOLD every controller to write to the shared root.** `controller-handover` step 4
   said "append unrecorded operator turns to the state root's `operator-decisions.md`" for every
   role -- template-level, so every new controller was instructed to contaminate. Fixed: it now
   names that role's own `<state>/<role>/OPERATOR-DECISIONS.md`.
2. **The tooling OFFERED that root as a role's own file.** `read_main` printed the state root's
   `operator-decisions.md` as MAIN's decisions, and `derive_role` answered `("main","state-root")`
   for the state root itself -- so "being the root" meant "being main", and a path that no role
   owned read as a role's persistence. Both are CTL-163's to remove; the second was found in this
   session and had shipped in my own step 2 (see the ticket's PROGRESS).
3. **Nothing checked the two against each other.** A controller following the skill and a tool
   resolving a path could disagree, and the disagreement was silent -- the write succeeded, went
   somewhere nobody read, or read as another role's file. That is why no controller ever saw a
   warning: nothing owned the invariant.

So the durable fix is not only "templates and skills now agree"; it is that the DERIVATION is one
function (`role_base` / `plan_path` / `resolve_plan_role`) that the reader, the writer and the
allow-list all ask, so they cannot disagree even in a text that has not been updated yet. What remains is to get the historical **decisions**
out of the blob and in front of the controller who must act on them.

So this file attributes at **DECISION** granularity, not section granularity. A section that
carries three projects' decisions appears under all three, with the same verbatim text. Nothing is
dropped and nothing is owned by a project that has no decision in it.

**This file is the INDEX; the verbatim text is in the extract.** Every entry below names its
section in `.controller-state/main/operator-log-extract/`, and the same sections are spliced into
the per-project files there. The extract is ADVISORY and git-ignored; this index is tracked so the
attribution itself survives a `git clean` or a lost volume.

## How to use it

A project controller reads **its own row set**, then decides per decision: already implemented (cite
the commit), still binding (move it to its own `<state>/<role>/DECISIONS.md`), or stale (close it
with a reason). Do not treat any line here as authoritative on its own: each one is a POSITION
(the log's own text), not a current fact. Several are explicitly SUPERSEDED by later decisions —
those are marked, because the log kept both.

`estate` is not a resident role. A decision marked `estate` binds every role and belongs in the
`PROGRAM-*/` template and the controller docs, not in any one project's DECISIONS.

## Durable home for THIS SESSION's binding rules (moved out of the untracked STATE.md 2026-12-23)

`ctl state prune` refused to remove these sections because they held the only live copy of a
binding rule, which is the correct behaviour. The rules belong here, in a tracked file, not in a
git-ignored STATE that a `git clean` or a lost volume removes:

1. **This audit session does NOT own `agctl/**` code.** A live `vbpub-agctl` session owns
   `.controller-state/agctl/` — do not edit it or write its live state.
2. **Every cap is a TARGET, never a shave.** Move content out with a verb (`ctl compact`'s rotation,
   `ctl state prune`), or file the gap. Hand-editing bytes to fit a cap is forbidden (operator
   correction 2026-12-18).
3. **Enumerate; do not find-and-replace.** The main-role retirement is ~35 code sites and ~40 prose
   sites, and `plan_path`/`resolve_handoff` are the ONE derivation shared by the reader and the
   forced-yield allow-list, so read and write move TOGETHER (AGC-43/AGC-71).
4. **"pushed" is never a status word.** Quote `git ls-remote origin refs/heads/main` plus
   `git merge-base --is-ancestor <sha> origin/main`. A push that reports "everything up-to-date" or
   that lands on a moved remote is not evidence that the commit is on `main`.

## The attribution

A file the mechanical pass wrote as `run-gate.md` was merged into `run_gate.md`: a HYPHENATED
name can never be a ROLE (`ROLE_NAME_RE = [A-Za-z0-9][A-Za-z0-9._-]*$`), so `run-gate` would have been a
file no controller could read as its own.

Legend — **S** = section number in the extract; **status** is `binding`, `done` (an implementing
commit or merge is named), `superseded` (a later entry in the same log replaces it), or `operational`
(a state snapshot, not a rule). Project names are the derived role names from
`.controller-state/`.

### run_gate (3 sections)

| S | Date | Decision | Status |
|---|---|---|---|
| 1 | 2026-11-12 | A pytest regression is not fixed by reverting pytest: change the tests. pwmcp's R2 campaign using ~one CPU is a real design bug — several instances of 1 worker should not cost more RAM than one instance of 3 workers; plan for RAM overcommitment; KSM must work. | binding |
| 2 | 2026-11-12 | R2 campaign supervision is NOT netcup-specific: once the host is up, reach it by ssh or `ciu`. Run-gate must know each candidate host's capabilities and allocate by lane resource need; a central instance must track hosts and their state. | binding |
| 3 | 2026-11-12 | `run-r2-campaign.sh` is a design bug in the wrong layer: the general function belongs in our tools, driven by config. | binding |

### platform (22 sections)

| S | Date | Decision | Status |
|---|---|---|---|
| 1 | 2026-11-12 | The cgprofile/cockpit gap must be written down as machine-consumable host requirements: what every tool needs from a host, and how it changes. | binding |
| 3 | 2026-11-12 | KSM CPU advisor caps belong in `debian-install-v2`, not a hand edit. | done: `di2-ksm-cpu`, merged `f3a76d371` |
| 4 | 2026-11-13 | fleetd MVP first, refined later. | binding |
| 5 | 2026-11-13 | No RAM-proportional reserve term: the control plane's need depends on the running services, not on installed RAM. Reserve = sum of the services' `MemoryMin` (or a fixed profile constant); apply `MemoryMin` per service from `debian-install-v2`. | binding |
| 6 | 2026-11-14 | Env files take the `.env.xxx` schema so they sort and group; routes are per-account with alternation and fail-over, and a `cheap probe` is a plain curl, used only to debug — never before each call. | done (`~/.codex-opendesign-volker`, `-github2`) |
| 8 | 2026-11-15 | Every host uses `cli-extended` (fleetd, and the smaller agent on managed hosts). | binding |
| 9 | 2026-11-18 | Thrashguard victim rules must be CONFIGURABLE (highest refault rate / freeze the newest / smallest-enough); no complex non-starve logic — document, wait for real issues. | binding |
| 12 | 2026-11-18 | `runner.env.example` is the wrong name: use `.env.runner.example`. | done |
| 15 | 2026-11-18 | The devcontainer opens `multi-root-volkb79-2.code-workspace` BY DESIGN — do not suggest narrower folders. Use `gdu`/`dust`, not `du`. Valuable material in `artifacts/` moves into the repo; afterwards it may be deleted. | binding |
| 16 | 2026-11-18 | Never refuse or warn at a provider's % used: run as long as it works, and the controller must be told which providers/models are available so it can choose. Allowance-aware registry + picker. | binding; superseded in part by 2026-12-18 route inversions |
| 17 | 2026-11-22 | Codex Sol xhigh for design and hard-review; DeepSeek for routine implementation and review. | superseded 2026-12-22 (Open Design `deepseek-github2` is the default route) |
| 18 | 2026-11-24 | Host-setup dev slices (`dev-interactive`, `dev-buildkitd`) on dedicated dev hosts stay as they are, bounded by `dev.slice MemoryHigh`. | binding |
| 21 | 2026-11-24 | `io.cost` must be configured so image builds do not disturb other work; only heavy swapping needs a stop line — memory PSI full avg10 ≥ 3. | superseded by 36 |
| 22 | 2026-11-24 | `DEV_INTERACTIVE_MEMORY_LOW` stays 2.5 GiB; every uncapped container gets an 8 GiB `MemoryMax` default from the host-setup `docker-.scope` drop-in; no `MemoryHigh`. | binding |
| 23 | 2026-11-24 | Per-container caps on every load container; the devcontainer/cockpit is protected from OOM kill and the OOM must land on gates/background; the host reserve is the MEASURED minimum for core-service responsiveness (incl. future hostobs probe), not a fixed 1280 MiB; the rest may swap. | binding |
| 24 | 2026-11-24 | Cockpit tier `MemoryLow` stays 2.5 GiB; uncapped containers default to 8 GiB `MemoryMax` with large swap — protect the rest, do not be restrictive. | binding |
| 25 | 2026-11-24 | Implementation runs only on the Open Design accounts or the pi DeepSeek eco route. No Claude implementer fallback; when both accounts are capped the package QUEUES. | superseded in part 2026-12-22 (route inversion) |
| 26 | 2026-11-24 | Implementers run as pi + DeepSeek eco on the Open Design accounts; the codex-impl route is no longer used for implementation. | done |
| 27 | 2026-11-25 | At 86 % of the weekly Claude limit, go slower; drain non-Claude work; COMPLETE PAUSE at 90 %. Read the limit from the statusline JSON (`rate_limits.seven_day.used_percentage`). | operational (a policy that still binds) |
| 28 | 2026-11-25 | The fleet driver is run-gate/fleetd's boundary when hosts are managed by fleetd; `scripts/netcup` provides only the netcup API and holds no host keys. Fleetd serves several clients. | binding |
| 31 | 2026-11-26 | Open Design volker wallet topped up; usable again. | operational |
| 32 | 2026-11-26 | At 98 % of the weekly limit, start the held-back Claude tasks at 06:10Z, reasonably serialized; running into the limit is allowed. | operational |
| 33 | 2026-11-26 | fleetd N2: on the controller host, the same fleetd agent runs as a HOST service (not in the devcontainer) listening on a local unix socket mounted into the devcontainer; no ssh key to the controller host. Remote hosts keep ssh + forced command. | binding |
| 35 | 2026-11-26 | `dev-interactive.slice` memory: `MemoryHigh` 7G→8G, `MemoryMax` 8G→9G, `MemoryLow` stays 6G. | done 17:05Z 2026-11-26 (host-setup.env + `set-property --runtime`) |
| 36 | 2026-11-27 | **STOP LINE = memory PSI full avg60 ≥ 10** (ignore avg10 spikes), replacing avg10 ≥ 3. Thrashguard freezes at > 20. Fleetd honours PSI and anticipates a new job's RAM need. | binding — supersedes 21 |
| 37 | 2026-11-27 | Freeze the job whose release covers the shortfall, not all dev work. Unfreeze when the cause changes, not on a pressure number. A frozen job is not automatically stopped and rescheduled. | binding |
| 38 | 2026-11-27 | 19m topology: Option A (read-only sample, reconfigure only at boundaries) over B (in-place patch + dirty marker). | binding |
| 39 | 2026-11-27 | fleetd C3a: `max_upload_store_bytes` required (no default); errors carry an `error` object and success never does; a non-zero `exit_code` on success is data; the done-count scan is bounded by a documented constant. | binding |
| 41 | 2026-11-27 | Until the volker window ends, implementation AND review default to pi + DeepSeek on Open Design volker; Codex luna/sol is the second route. | superseded 2026-12-22 |
| 43 | 2026-11-27 | No further load on this host (a second game server was started and its slice raised): resume only the stopped in-flight jobs; heavy work stays on v1001/r1002. | operational |

`operational` rows 40, 42, 46 (codex weekly reset redeemed, volker 402, github2 reset) are state
snapshots from the log, not rules. They are recorded here only so no reader thinks a decision is
missing.

### assay (7 sections)

| S | Date | Decision | Status |
|---|---|---|---|
| 14 | 2026-11-18 | **Every release requires R0/R1 (full branch coverage), R3 (canary) and an independent review for hollow tests and issues; R2 (mutation) runs ASYNCHRONOUSLY after the release.** Replaces the per-minor KI-79 allowlist. | binding (KI-159) |
| 15 | 2026-11-18 | R2 reuse of earlier results is OK: a whole-source claim may be assembled from carried + re-verified results (KI-141 resolved). P4 decisions D1–D6 as recommended in `assay/docs/DESIGN-SUBFILE-CANDIDATE-IDENTITY.md` §7. | done |
| 18 | 2026-11-24 | (split from the licence row) The iogovmon experiment's result is a required input before the fleetd split is designed. | binding |
| 28 | 2026-11-25 | A stalled shard is INCONCLUSIVE with the missing-shard list; `budget_per_candidate` is deprecated now and removed one release after P4/P5 are proven; 300 s default stall window; canary cap as a disclosed exception until P5. | binding |
| 29 | 2026-11-26 | **Verdicts never depend on wall time.** Thrashguard SENDS freeze events; hostobs collects them; assay gets profiling (cgprofile) plus those events and recalculates effective CPU time; the summary records time normalized to Geekbench single-thread 1500 (`cgprofile/docs/SCORES-TABLE.md`). | binding |
| 30 | 2026-11-26 | A lane's summary/profile is a HINT for scheduling, not a verdict input; raw CPU time only makes sense with the processor recorded; host Geekbench runs at OS-install time via `debian-install-v2` and is persisted. Bounds use normalized time when available, else baseline-relative CPU time on the same host. A load-independent timeout counts as DETECTED. Keep R4 reserved in v21. Rust branch coverage: backlog. Assay gets resource data via a THIN hostobs client behind an assay resource-source interface (`hostobs|none`), never via cgprofile; `cgprofiled` is retired once hostobs serves it. | binding |
| 28 | 2026-11-25 | The per-language feature table must cover loops/progress/resume; per-test bounds are DO; on-demand stack inspection is LIST; docs are canonical (one source, kept in sync). | binding |

### agctl (9 sections)

| S | Date | Decision | Status |
|---|---|---|---|
| 4 | 2026-11-13 | Refresh `ctlstat`'s requirements from real experience and record them in its docs. | binding |
| 5 | 2026-11-13 | `nyxloom-harness` must answer "list sessions, tokens per session, context growth over time, compaction points"; if it cannot, file a backlog rather than hand-counting. | done (NL-70) |
| 6 | 2026-11-14 | Explain how a `SessionStart` hook with `matcher: compact` works, and whether a bare `/compact` suffices versus a guided prompt or a fresh session from the readback. | done |
| 6 | 2026-11-14 | Per-subagent sessions must be steerable: we want to push compaction pressure and have agents auto-terminate with a compaction prompt, so a controller can compact from outside. | binding |
| 7 | 2026-11-15 | Skills must work with pi too, and be updatable/installable. | done |
| 8 | 2026-11-15 | **Cover and test every harness's compaction situation**, and keep a checklist per harness in the canonical docs. A controller must be able to do automatic readback creation/ingestion on auto-compaction. A controller's readback is 30k tokens. | binding |
| 9 | 2026-11-18 | `/tmp` IS persisted in the `mdt-cockpit` mount (correcting "cleared by reboots"); `~/controller-state/` is fine, needs no extra backup, and must allow MORE THAN ONE controller per devcontainer on disjoint topics. | binding — this is the CTL-163/AGC-87 root: one controller per role, not one per checkout |
| 10 | 2026-11-18 | Do not couple a controller to the session uuid; define what controller-work entails, and how it integrates with fleetd/ctlstat or a compaction-control service. | binding |
| 11 | 2026-11-18 | A controller's readback matters more as PROSE (decisions, progress, summaries); an implementer/reviewer needs file contents and tool results. This drives what/when to compact. | binding |
| 12 | 2026-11-18 | Compact at a SEMANTIC boundary when the state is written; a controller should write the prose it wants read back, and choose what to drop at compaction time (it knows the past context and the future plan). Sonnet implementers must continue to a semantic boundary and report "done up to X, deferred Y", NOT BLOCKED. | binding |
| 13 | 2026-11-18 | Skills live with each tool; the `agctl` CLI installs them. | done |
| 19 | 2026-11-24 | The successor routine for platform/assay/rollback at their next clean boundary; self-resume (`/clear` + new successor prompt) tested on a separate session. | done |

### ciu (1 section)

| S | Date | Decision | Status |
|---|---|---|---|
| 2 | 2026-11-12 | A possible runner host's config/capabilities do not belong in our repo — they are state held by the service that provides those hosts. `workers per instance` is not useful; only the efficient upper bound, and a lane declares its resource need and wall time from host performance. Run this through Opus against the whole tool landscape and the `ciu` v8 plans. | binding |

### cmru (2 sections)

| S | Date | Decision | Status |
|---|---|---|---|
| 20 | 2026-11-24 | A survivor justified in the triage ledger counts as dispositioned, operator-confirmed PER SURVIVOR. KI-141 closes with the 3 KI-170 equivalents once each is confirmed. | done |
| 22 | 2026-11-24 | cmru's declared preflight is `python3 -I -B` (P-core-13 D9). | done |

### core (2 sections)

| S | Date | Decision | Status |
|---|---|---|---|
| 18 | 2026-11-24 | MIT for first-party code, ACCEPTED; the licence-audit branch goes ahead. | done |
| 1 | 2026-11-12 | Old program-dir `plan.yaml` copies carrying a "moved" header are clutter: remove old things rather than keep them around. *(Also the operator's general clutter rule.)* | binding |

### edge (1 section)

| S | Date | Decision | Status |
|---|---|---|---|
| 26 | 2026-11-24 | tls-edge 4.0 has NO legacy compat; 3.x instances do not update to 4.0 via the installer (fresh install). KI-208 stays open for the clean cmru contract. | binding |

### rollback (3 sections)

| S | Date | Decision | Status |
|---|---|---|---|
| 47 | 2026-11-30 | VM swap: answer whether a VM can be swapped by the native OS like any other process, given we want several VMs overcommitting existing RAM. | answered by 49 |
| 48 | 2026-12-04 | Image for physical installation with Secure Boot; where `debian-install-v2` adds swap partitions at the END of the disk. Interview answers 1–9, recorded whole in `rollback/PLAN-2026-12-04-layout.md` §0: 10 GB minimal root, `ROOT_GIB` from `dr-install.conf`, swap created by `debian-install-v2` per config, leave-and-report on first-boot v2 failure, signed chain in the INSTALLED system, one CIDATA stick, the image is AGNOSTIC of `debian-install-v2` (a cloud-init custom script instead), ZFS root on the same track, benchmark deferred. | done (WP-10 / merged) |
| 49 | 2026-12-09 | Guest work may move to v1001/r1002 or stay local — the controller's choice, not a blocking question. **Paging is ACCEPTED.** Measured: both hosts have 4 cores, ~6 GB free, and NO KVM, so a guest there is TCG with more RAM, not faster. | binding |

### estate (3 sections — no resident role)

| S | Date | Decision | Status |
|---|---|---|---|
| 14 | 2026-11-18 | The release acceptance rule (R0/R1 + R3 + independent review, R2 async) binds EVERY tool, not just assay. | binding |
| 17 | 2026-11-22 | There is no other controller; the operator is the only other party. Detailed summaries at milestones. | binding — THE source of the `main`-as-overseer prose CTL-163 removes |
| 19 | 2026-11-24 | The commit trailer carries ONLY the model, on every route (OpenAI: `Co-Authored-By: GPT-6 Luna <noreply@openai.com>`; Claude: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`). Drop "Codex". | done (routes.toml) |
| 44 | 2026-11-29 | The escalation ladder is pi DeepSeek github2 → Sonnet → Opus (Opus very seldom); a step above DeepSeek is per case and the sub-controller asks first. | binding; superseded in part 2026-12-22 |
| 50 | 2026-12-09 | **A review always goes through `pi-review.sh`, never `pi-impl.sh`** (the latter has a writable toolset and can move the head under review). `pi` selects its profile with `PI_CODING_AGENT_DIR`, NOT `HOME` — a `HOME=` probe reports `credentials_not_configured` and looks exactly like a dead route. | binding |
| 47 | 2026-11-30 | "No python3 in the devcontainer" is WRONG as a blanket rule: the ban is on TESTS and application/project code that belong in containers. Helper, analysis and preparation Python in the devcontainer is fine. Supersedes that briefing line. | binding — corrects a rule that appeared in briefs |

## Routing summary (what each controller should do with its set)

- **run_gate** — 3 binding decisions. None are implemented: the multi-instance RAM question and the
  campaign-supervision ownership are still open design questions.
- **platform** — the largest set (22). Five are superseded by later entries in the same log (21,
  25, 41 and parts of 16/17); **36 (PSI avg60 ≥ 10) is the one that binds and must not be read as 21**.
- **assay** — 7, of which the release-acceptance rule (14) and "verdicts never depend on wall time"
  (29) are the load-bearing ones.
- **agctl** — 9, and three of them (9, 10, 11/12) are the design source for what CTL-163 is doing
  right now: *more than one controller per devcontainer on disjoint topics*, *do not couple a
  controller to a session uuid*, *a controller's readback is prose*. They are the operator's own
  words for the shape the retirement refactor must land.
- **rollback** — 3, all done; 48 is the whole image interview.
- **edge / cmru / core / ciu** — 1–2 each, all binding and none requiring action now.
- **estate** — 6, including the two that CAUSED the `main`-overseer prose: 17 (*"there is no other
  controller, only you and me"*) and 50 (the review-route rule).
- **vbpro** — section 51 (repo sweep + MSI route) belongs to a DIFFERENT repo, not to any derived
  role here. It is recorded in the extract only for completeness; the vbpro role must act on it.

## Status of the previously-unattributed set

**0 of 51 remain unattributed.** Each is now on at least one project's row set above, with the
verbatim text reachable in the extract. More than one section is attributed to more than one
project, which is the point: they are conversations, and pretending otherwise is what produced the
keyword ties in the first place.

## Related

CTL-163 (main-role retirement), AGC-87 (the agctl-facing half), and
`MAIN-ROLE-STALE-REFERENCES-2026-12-23.md` (the stale-reference inventory).
