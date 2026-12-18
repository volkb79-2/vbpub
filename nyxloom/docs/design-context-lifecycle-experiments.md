# Context-lifecycle experiments — measurement log

Sibling of `design-context-lifecycle.md` (the design; V1–V9 + V2b/V2c define the
questions). This file is the **append-only run log**: one `E-NNN` section per
run, pre-registered (protocol written BEFORE the run), measurements filled in
after. Design stays stable; data accumulates here.

Conventions: token numbers come from the harness task accounting where
available, else the agent's self-report (marked `self`). "Delta" = the diff
between the prescribed must-read floor and what the agent actually consumed.

---

## E-001 · 2026-08-20 · tiered orientation, dstdns `ddcli-deploy-wiring` (V2c first data point)

**Question.** Can a cheap model (haiku) author an orientation brief good enough
that (a) the controller carves from it without re-reading the floor itself, and
(b) a premium carve-reviewer/implementer starts from the brief with near-zero
residual self-orientation?

**Setup.** dstdns main `4d3be28e`, wave complete. Upcoming package:
ddcli-deploy-wiring (D-114 B2 disposition; artifacts pre-named by the reviewer —
verification-shaped, favorable first case for a cheap model).

**Protocol (pre-registered).**
1. Controller authors task-aware orientation prompt: must-read floor +
   explicit freedom to read more + upcoming-task statement + delta-report duty.
   Prompt file: dstdns `nyxloom-trove/orientation/ddcli-deploy-wiring/prompt.md`.
2. Run on **haiku**. Deliverables: `brief.md` (target ≤15k tokens for a single
   package; wave-level target stays 20–30k) + `delta.md` (floor vs actually-read,
   per-file verdict used/useless/missing, tool-call count, self-estimated context).
3. Controller lints the brief against the floor checklist (does it carry every
   fact the carve needs?) — record omissions here; each omission is a prompt
   refinement, fed back into the prompt template.
4. Controller carves FROM THE BRIEF, noting every fact it had to fetch itself
   (= brief miss, the primary quality metric).
5. Premium agents (carve reviewer, later implementer) receive the brief path in
   their dispatch; monitor their residual orientation tool calls (count + what
   they re-read anyway = second quality metric, feeds V2c).

**Measurements (fill after run).**
| metric | value |
|---|---|
| haiku orientation: tool calls | 29 (harness) |
| haiku orientation: total tokens (task accounting) | 78,848 |
| brief size (tokens est) | ~3.2k (target was ≤15k) |
| delta: files read beyond floor | 6 (auth model, pyproject package-data, __init__, dir listing, bake.hcl, full decisions.md) |
| delta: floor files judged useless | 0 (12/12 used) |
| controller lint: omissions found | 4 (see outcome) |
| controller carve: facts fetched outside brief | ~6 spot-check reads (lint itself; carve then needed 0 extra) |
| premium carve-reviewer (opus): tokens / calls | 168,169 / 47 |
| premium reviewer reads saved by brief | **0** (role-structural — see below) |
| premium implementer (sonnet, 354k tok / 266 calls) residual orientation | **24 files** before first edit; brief spared "effectively nothing" (cautionary value only) |

**Outcome / prompt refinements.**
Brief was USABLE for the carve after controller lint. Lint findings (each → a template refinement):
1. **Line numbers systematically wrong** (test-runner 88–90 → actual 148–150; render seams 62–102/97 → 78–105/155; meta.py 11–27 → 108–127). Behavior-level claims all verified TRUE. → R1: seams cited as file + symbol + grep-able anchor string; a line number may appear ONLY if pasted from `grep -n` output.
2. **One scope-level error**: brief prescribed adding `Optional` unwrap logic to `_model_item_type`; reality = that logic already merged in P108 (`_optional_model_type`), the remaining defect is a docstring OVERCLAIM. The prompt's "if reality contradicts the task statement, SAY SO" duty was not honored — the agent rationalized the contradiction. → R3: for EVERY task item, require an explicit `already-done?` check against merged code, reported per-item.
3. **Gate commands paraphrased wrong** (generic `pytest tests/unit -m unit -q`; canonical mock argv + flock + schema gate omitted). → R4: gate commands must be copied verbatim from the project guide, never paraphrased.
4. **Self-estimated context off by 10×** (self: ~8k; harness: 78,848). → R5: drop self-estimates from delta.md; harness accounting only.
5. Delta's own top finding was real: the floor's docker-bake.hcl pointer misdirected (pattern is inline per-Dockerfile). → R2: prompt author verifies floor pointers, or phrases them as search instructions with fallback.
**Economics**: haiku 78.8k @ haiku price + ~10k controller lint reads vs. controller self-orienting (~80k @ premium). Brief (3.2k) now seeds carve + all premium dispatches.


**E-001 addendum — premium-side results (carve reviewer, 2026-08-20).**
The fresh adversarial carve reviewer (opus, seeded with the brief) reported the brief saved
ZERO reads: every line number was wrong in every checked case, and independent re-verification
is the role's essence — it must open every cited file regardless. Its value there was "a
to-read list", and that list omitted every artifact behind the review's 5 blocking findings.
- **R6 (role-targeting):** orientation-brief reuse value concentrates in CARVER + IMPLEMENTER;
  do not count reviewer reads as brief failure, and do not expect reviewer savings — seed
  reviewers with the brief only as a cheap map, price their full re-read in.
- **Layered-defense datum:** three layers caught DISJOINT defect sets — haiku brief (seam map,
  found nothing wrong), controller lint (phantom work item, gate-command drift, missed compose
  template), adversarial carve review (dead-code renderer with an arity TypeError, tracked
  legacy artifact whose deletion P108 had deferred to this very package, out-of-scope env
  readers, inert-Dockerfile-edit gate trap). No single layer subsumes another; the brief's
  errors did NOT propagate into the dispatched carve because the downstream layers re-verify.
- **B3 lesson (generalized rule, dstdns D-119 #2):** a package whose oracles need a
  gate-runner dependency gets it PRE-LANDED on main by the controller — a branch-side
  Dockerfile edit is inert when the gate builds/reuses images from main.


**E-001 CONCLUSION (2026-08-20, all three roles measured).**
With a brief of THIS quality (3.2k tokens, ~5× under target density; wrong line numbers
throughout; two wrong prescriptions), premium context savings were **~zero for every role**:
reviewer 0 reads saved (role-structural, R6), implementer 0 of 24 residual reads saved (brief
"too shallow and partly incorrect to write code from"), carver saved only the initial
discovery sweep (the controller still spot-checked ~6 claims and found the misses that
mattered). What the experiment DID validate: (a) the layered pipeline fully contained the
cheap model's errors — nothing wrong shipped; (b) the haiku run itself was cheap (78.8k @
haiku price) and its delta.md correctly identified a real prompt defect; (c) the implementer
self-checkpointed cleanly at ~354k. **The open question moves, not closes**: E-002 must test
whether a brief built under R1–R5 (grep-anchored seams, per-item already-done checks, verbatim
gate commands, density at target, floor pointers verified) changes the savings — or whether
brief value is intrinsically capped because implementation-grade work always re-reads its
seams (in which case the tiered-orientation win reduces to: cheap discovery sweep + a
to-read list + open-questions surfacing, which is still positive ROI at haiku prices but NOT
the "premium never pays orientation" claim in §3 of the design doc — that claim should be
softened pending E-002).

---

## E-001 addendum 3 · 2026-08-20 · session-JSONL anatomy of the P109 roles (feeds the E-002 redesign)

Mechanical analysis of the three real role sessions (extractor: parse tool_use/tool_result
blocks; work-start = first content-writing call, excluding worktree setup):

| metric | implementer | code reviewer | carve reviewer |
|---|---|---|---|
| session JSONL | 2,267,717 B / 749 lines | 769,510 B / 191 lines | — |
| orientation slice (to first write) | 349,972 B (15%), **23 tool calls** | interleaved (diff-driven, no clean boundary) | whole session IS orientation-shaped |
| orientation tool-result content | 131,899 B | — | — |
| distinct files read (whole session) | 50 (20 re-read) | 12 (undercount — reads via `git diff`, not cats) | 26 |
| on-disk union of orientation reads | 135,392 B (~34k tok) | — | — |

**Overlap:** impl∩carve-rev = **24** (near-total — both consume carve-time facts);
impl∩code-rev = 8; three-role union = **55 files**.

**The two real findings:**
1. **Content was already near-lossless** — 131.9 KB of tool results vs a 135.4 KB on-disk
   union: the implementer barely read anything it didn't need. The E-001 brief failed
   precisely because it tried to compress content that does not compress (implementation
   needs the actual bytes). Operator call (2026-08-20): STOP condensing; the orientation
   payload IS the read content.
2. **The waste is roundtrips, not bytes** — 23 orientation calls ≈ one per file. A cleaned
   equivalent (prompt + ONE batched read turn carrying the same 135 KB) is ~140 KB of
   history: ~2.5× smaller than the raw orientation slice in bytes, ~10% smaller in content
   tokens (framing overhead), but **23→1 API turns** — the latency + per-turn prefix
   re-read is the real cost, and a single-turn prefix is maximally cache-stable.

## E-002 (REDEFINED after E-001) · orientation pack — model-free build, single-call load

Supersedes the R1–R5 "better brief" plan: no brief at all.
1. **Read-list derivation (no model):** handoff "Context to read first" + the carve-time
   union (carve reviewer read-set ≈ 24/26 shared with impl) + prior-session extractor
   output for similar tasks. The list is data, produced by scripts.
2. **Pack build (no model):** concatenate the files verbatim with `=== <path> @<rev> ===`
   headers into `orientation-pack.md`. Zero tokens spent. Regenerate per input_revision —
   never stale, never lossy.
3. **Worker dispatch:** "FIRST action: read <pack> in ONE call; then the handoff; then
   work." Measure: residual orientation reads beyond the pack (target ≤5), orientation
   roundtrips (target ≤3 vs baseline 23), total session tokens vs the 354k E-001 baseline.
4. Cheap-model orientation survives ONLY for genuine list-DISCOVERY on unexplored
   components — and its deliverable is then the LIST (verified paths), never prose.

## E-003 · same-model frozen orientation session (the validated B1 fork mechanism + batching)

For CLI-session lanes: orientation session batch-reads the pack/list in ≤3 calls
(`claude -p`, same model+effort+toolset as workers, --exclude-dynamic-system-prompt-sections),
terminates with a bare ack; every role forks it (`--resume <sid> --fork-session`) = pure
cache reuse over a single-turn, maximally-stable prefix. This composes E-002's batching
with the already-validated L24 mechanism. Per-model minting still applies.

## E-004 (conditional) · mechanical JSONL rewrite → synthetic clean orientation history

Rewriting a messy exploratory session's JSONL into a synthetic minimal history
(prompt + batched-read turns, valid uuid/parentUuid chain) is UNVALIDATED and carries a
known precedent: direct forging of compact-boundary/summary lines FAILED (resume
leaf-selection skipped synthetic lines, 2026-08-20). A full-chain rewrite is a different
shape and may work — but E-002/E-003 make it mostly unnecessary by PREVENTING the mess
(sessions born clean). Only worth validating if we need to salvage large exploratory
sessions. Park until a concrete need.

## E-005 · orientation delta-extension (operator-proposed 2026-08-20) — reuse across base movement

A frozen orientation (pack or session) at rev R stays valid as main moves to R′ by APPENDING
a script-built delta instead of re-orienting:
- `git diff --name-only R..R′` ∩ read-list → those files' diffs VERBATIM (changed content
  directly known — no in-model git archaeology);
- changed files OFF the read-list → names only (awareness);
- controller re-orients fresh past mechanical thresholds (>20 changed files since R, or
  >10 commits per orientation — tune from data).
Economics: for session lanes the frozen prefix stays byte-identical → cache-read pricing
(~10%) on every warm fork, delta = only new tokens. COLD forks re-create the prefix cache
once either way — the unconditional wins are prefix stability across N dispatches and zero
model tokens spent deriving what changed. Validation: run a wave where carve→carve-review→
impl→code-review all consume ONE pack@R + growing delta; measure delta sizes, threshold
trips, and any staleness-caused defect (target: zero).

## Sizing rule — breadth ∝ expected forks ÷ expected turns-per-fork (operator, 2026-08-20)

Pack breadth is an economics dial, not a quality one: broad content is paid once per fork
at load, then RE-BILLED (at cache rates) every turn that fork lives.
- Many SHORT, diverging tasks off one base (sweeps, per-file fixes, review fan-out) →
  broader shared pack: amortizes across forks, avoids per-fork custom builds.
- Few LONG-RUNNING spawns (a full implementer) → narrow, task-cut pack: dead weight
  compounds over hundreds of turns.
Record per experiment: pack tokens, forks served, mean turns/fork → cost/fork; refine the
dial from measurements.


**E-002 first live run (2026-08-20, dstdns P110 carve — controller role).**
Read-list: haiku discovery (60.8k tok, 41 calls — IGNORED the ≤12-call batching instruction:
prompt-compliance finding; list itself was good, 21 paths + honest §E2 unresolved). Naive
full-file pack would be 1.06MB ≈ 265k tok → curation applied (full small files + grep/sed
slices of 4 giants) → pack 107.7KB = **42k real tokens** (ⅷ NB: bytes÷4 UNDERcounts code —
measured 2.56 B/tok). Load: **2 Read calls** (harness Read caps at 25k tok/call — "single-call
load" has a ceiling; still 23→2 roundtrips vs baseline). Controller residual after pack: **1
batched call** (4 facts the pack's slices missed: AuthSection fields, R6 field existence, UI
page paths, consul_layer surface) → carve D-122 + lint-clean handoff authored with zero
further reads. ~~Tooling TODO: pack.sh range support (path:start-end) so curated packs are
list-driven, not hand-built.~~ **Delivered** (dstdns@363c7f7a, 2026-08-20): `pack.py` replaces
`pack.sh` whole (§4.1 — no shim, no dual path); `pack.sh` is deleted from the tree. E-005 delta first live use: carve reviewer receives pack@6e76813b
+ script-built delta (threshold logic already validated on the P109 window).


**E-002 addendum (P110 carve review round, 2026-08-20) — the consumer dimension.**
Reviewer (opus, 182.3k tok, 35 calls) seeded with pack+delta: pack saved **9 read-sets**, all
4 spot-verified pack claims accurate — the verbatim-pack thesis holds for reviewers (vs the
E-001 brief's 0). BUT all **10 blocking carve defects came from OUTSIDE the pack's read-list**:
React UI consumers, nav partial + 27 rendered pages, three dying test files, the real [queues]
table's reader-less status, loader-private scope machinery, four L0 files, GUIDE §2's
environment contract. **Structural rule (D-123 #11): a read-list must carry TWO dimensions —
what changes AND what consumes it.** Derivation gains a mandatory reverse-dependency sweep:
for every symbol/route/file being deleted or moved, grep callers/importers/renderers/tests
across the repo (script-able, model-free) and pack the hit sites. A pack without the consumer
dimension reliably produces a carve that deletes half a dual path. Also measured: reviewer
orientation ≈35 calls despite the pack — consumer-sweep content would have converted most of
its 32 Bash calls into pack reads.

### E-002 addendum 4 — implementer telemetry (P110, the pending metric)

Source: `dstdns nyxloom-trove/reports/dstdns-P110-REPORT.md` §"E-002 telemetry" (branch
`p110-config-plane`, opus implementer, 599,953 subagent tokens / 341 tool calls / 74 min).

- **Orientation calls before first edit: 12** (vs 23 for the pre-pack P10x implementer baseline —
  ~half). Pack itself cost 2 Read calls (25k-tok/call cap, again).
- **Pack accuracy: 100%** — "nothing it claimed was wrong"; verbatim content replaced **~9 file
  reads** for the implementer role too (route inventories, deleted route bodies, QueuesSection,
  two full test files incl. the 526-line `test_reconfig.py` whose coverage O7 had to inherit).
- **Gap 1 — consumer dimension, confirmed at scale a second time**: all 13 consumer files beyond
  the enumerated set were found by the implementer's OWN reverse-dependency grep, not the pack.
  (Same failure axis as the 10/10 carve blockers.) The reverse-dep sweep MUST become part of
  read-list derivation, not a per-agent rediscovery.
- **Gap 2 — NEW: slice-vs-edit mismatch.** Route-body slices suffice for files being DELETED or
  reviewed, but every file being EDITED needed a full read anyway — the dead wiring lives in the
  module head (docstring, imports, `set_*_dependencies`). Rule: **pack full files for the edit
  set; slices only for read-only/deletion context.**
- 10 beyond-pack reads itemized in the REPORT; largest cluster = the MOVE source + loader import
  graph (the pack had no loader content — a curation miss, not a model limit).

Verdict: pack value now measured positive for BOTH roles (reviewer ~9 reads, implementer ~9 reads
+ call count halved). The two gaps are curation rules, both mechanical/scriptable.

### E-002 addendum 5 — P111 carve round (pack under adversarial audit)

- **Pack accuracy again 100%** on the carve reviewer's spot-checks (byte-diff of slices, every
  line ref re-derived). Accuracy has now held across four consumers (carve reviewer x2,
  implementer, fix-verification).
- **The consumer-dimension gap survived a deliberate countermeasure**: the P111 carve RAN the
  reverse-dep sweep (26 files classified) and still missed 2 of 6 live test consumers + the
  second-order class (callers of `_auth_enabled()` that never name an env var). Reviewer's
  formulation, now ledger doctrine (dstdns D-128 #10): a sweep counts only when (a)
  all-tracked-file-types, (b) symbol-level not var-level, (c) its RESULT TABLE is written into
  the carve. "A grep executed but not tabulated is an assertion, not a measurement."
- **New pack-curation rule (gate-adjacent artifacts)**: the pack must carry the *gates the
  package can trip* — coverage-lane configs (assay), oracle-coupled test machinery
  (completeness-oracle match logic, intent-doc coverage lists) — not just the edit set +
  consumers. All three were audit findings (D-128 B3/B6/E1).
- **Slice titling matters**: a slice whose title claims content outside its range (D-129 R5)
  costs the implementer a wrong assumption; title = what the byte range actually holds.
- **Process (not pack) lesson worth porting to the design doc**: a handoff repair is unfinished
  until the machine-read frontmatter and the prose body agree — the D-129 blocker was a repair
  that landed 100% in the body while reviewers verify against the YAML (dstdns D-129).

### E-002 addendum 6 — P111 implementer telemetry

Source: branch REPORT §12 (opus, 479,721 subagent tokens / 210 calls / 46 min; P110 was 599,953/341/74min on a bigger package).

- **29 orientation calls before first edit** (vs P110's 12): 10 pack loads (1 cat overflow + 9 Reads — the 236KB pack exceeded single-cat), 8 handoff+decisions (2 "output too large" while heading-hunting), 11 own measurement (consumer sweep, import-graph, read-site map).
- **NEW GAP CLASS — "content right, bytes wrong":** the pack showed the sections.py/mains regions accurately, but `Edit` needs byte-exact CURRENT strings, so the implementer re-read every EDIT-target region anyway ("the pack proves what a file CONTAINS, not what editing it COSTS"). Rule: for edit-set files the pack saves comprehension reads but NOT the pre-edit read; only full-file pack entries at the exact input_revision can substitute, and only if the tool can trust line offsets. Slices of edit targets are comprehension-only value.
- Second confirmed gap: import-graph cost ("what importing sections.py COSTS") is invisible to content packs — 4 calls.
- Sweep-tabulation doctrine worked: the implementer's OWN tabulated sweep caught a 4th missed consumer (comment-only), absorbed by directory-scope rather than enumeration — the D-128 B1 defense-in-depth held.
- GUIDE.md deliberately unpacked (standing doc) — correct call, but O5 unrunnable without it; standing-doc reads are a fixed per-package orientation cost the pack cannot amortize.

### E-002 addendum 7 — P113 telemetry (implementer + two-phase reviewer)

**Tools.** `dstdns nyxloom-trove/orientation/jsonl-metrics.py curve` (per-agent growth) and
`pack.py score <out-dir> --transcript <jsonl>` (pack fileset vs an agent's real read-set,
resolved from the pack's own `=== <path> ===` slice headers rather than a hand-written
read-list — the tool E-006 Task B's correction above says should supersede `overlap`).
Four frozen subagent transcripts, package `gate-argv-and-stale-tests` (P113): implementer
`afb3278ab0ac806c1`, code reviewer (two phases, resumed in place) `acf84a863aaed19c8`, carve
reviewer `a48350cc76449f600`, pack assembler `a7ee445e6570bf3a8`.

**Per-agent curve summary.**

| transcript | role | calls | wall min | final context | cache-hit ratio | normalized cost | growth shape |
|---|---|---:|---:|---:|---:|---:|---|
| `afb3278ab0ac806c1` | P113 implementer (opus) | 277 | 20.3 | 262,152 | 0.9898 | 5,516,030.5 | roughly linear (knee call 6, 2.2%, +11,075) |
| `acf84a863aaed19c8` | P113 code reviewer, two-phase | 131 | 15.7 | 187,638 | 0.9440 | 2,827,420.7 | roughly linear (knee call 3, 2.3%, +12,810) |
| `a48350cc76449f600` | P113 carve reviewer | 146 | 18.8 | 217,237 | 0.9516 | 3,269,858.5 | roughly linear (knee call 3, 2.1%, +12,565) |
| `a7ee445e6570bf3a8` | P113 pack assembler | 135 | 9.2 | 139,546 | 0.9772 | 1,740,553.5 | roughly linear (knee call 120, 88.9%, +7,521) |

**Pack coverage (`pack.py score`).** The pack both roles actually received is the hand-built,
implementer-shaped `nyxloom-trove/orientation/gate-argv-and-stale-tests/` (26-item read-list,
19 resolved pack files, ~51k tok). The reviewer-shaped pack `pack.py build --role reviewer`
would have produced (built dry-run against the same handoff + diff range) is scored
separately for comparison.

| pack | scored against | pack files | read-set | ∩ | ∩/read-set | ∩/pack | dead (unused) | missing (outside pack) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| hand pack (implementer-shaped) | P113 implementer | 19 | 30 | 17 | 56.7% | 89.5% | 2 | 13 |
| hand pack (implementer-shaped) | P113 code reviewer | 19 | 25 | 6 | 24.0% | 31.6% | 13 | 19 |
| reviewer-shaped dry-run pack | P113 code reviewer | 22 | 25 | 6 | 24.0% | 27.3% | 16 | 19 |

The implementer's own 2 unused pack files were `workflow_gateway.py` (slice) and `GUIDE.md`
(slice); its 13 missing (read but never packed) were led by `health_server.py` (×3),
`.worktrees/…/tests/test_startup_readiness_wiring.py` (×2, worktree-path duplicate of a
pack file), `test_api_endpoints_coverage.py` (×2), `test_role_matrix_contract.py` (×2) — the
same "consumer files found by the implementer's own grep, not the pack" pattern as E-002
addendums 4/5/6.

**Path-normalization artifact (measurement caveat, both packs).** Both `pack.py score`
tables above undercount real overlap by a few files: the reviewer read `nyxloom.toml`,
`dstdns-P113-LOG.md`, `dstdns-P113-REPORT.md`, `test_legacy_task_routes_gone.py`, and
`test_selftest_probes.py` **via their `.worktrees/p113-gate-argv-and-stale-tests/…` paths**,
which `pack.py score`'s exact-path match reports as "missing" even though the *same file* by
canonical path sits in that pack's "unused" list — e.g. the reviewer-shaped pack's full
`dstdns-P113-LOG.md`/`REPORT.md` entries (packed precisely because "every reviewer reads it
to check claims against reality", E-006 conclusions) were in fact read, just at a path the
scorer doesn't fold together. Normalizing those 5 duplicates would raise the reviewer-shaped
pack's ∩ from 6/22 (27.3%) toward ~11/22 (~50%) — `pack.py score` needs a worktree-path
normalization pass to report this correctly; recorded here as a tooling gap, not fixed in
this pass.

**Self-reported vs measured (implementer).** Source: `dstdns
nyxloom-trove/reports/dstdns-P113-REPORT.md` §"E-002 §12 telemetry" (self) vs the curve/score
above (harness-measured).

| metric | self-reported (REPORT §12) | measured |
|---|---|---|
| tool calls this session | ~103 (Bash/Read/Edit/Write/Agent-tool combined; several Bash calls chained) | 277 assistant calls carrying a `usage` block — **2.7×** the self-report |
| peak context | "stayed well under the ~300k checkpoint threshold" — no number given | final context 262,152 (cache-hit ratio 0.9898) |
| pack coverage | "essentially all" of the 26-item read-list read from the live tree, + 2 named reads outside it (`test_role_enforcement.py`, `test_role_matrix_contract.py`) + `auth.py`/`api_endpoints.py`/`classification_routes.py` + one empirical fakeredis probe | `pack.py score`: read-set 30 files, ∩=17 (56.7% of read-set), 2 pack files unused, 13 read-but-unpacked |

The self-report's "~103 tool calls" and the harness's 277 assistant calls disagree by
~2.7×; the self-report was very likely counting distinct *actions* (with chained
multi-command Bash heredocs collapsed to one) where the harness counts every assistant
message carrying a `usage` block. Left unreconciled here — flagged as a live instance of
this doc's own convention that self-reports are approximate.

**Conclusion.** The implementer-shaped pack served the implementer role well (89.5% of the
pack used, dead weight only 2/19 files) but reproduced E-006's Task B prediction on the
reviewer role almost exactly: 68.4% dead weight (13/19) here vs 75–76% previously measured —
same order of magnitude, same failure mode, a 4th confirmation. **The reviewer-shaped pack
did NOT do meaningfully better on this instance, raw** — 72.7% dead weight (16/22) vs the
implementer-shaped pack's 68.4% (13/19), i.e. numerically *worse* before normalization. The
path-normalization correction above narrows this — reviewer-shaped drops to ~50% dead weight
(11/22) vs implementer-shaped's own normalized ~63% (12/19), so the reviewer-shaped variant
is the better of the two once the worktree-path artifact is corrected for, but the margin is
modest and neither is close to the ~25–32% overlap E-006 called out as the reviewer-tailored
target. Both packs missed the *same* 19-file real
need: `test_authz_boundary.py`, `test_a36c_route_corpus_run.py`,
`scripts/testing-exec.sh`, `scripts/schema-gate.sh`, `scripts/coverage_gate.py`,
`classification_routes.py`, and several contract tests
(`test_prefix_parity.py`, `test_corpus_api.py`, `test_classification_routes_reflected.py`,
`test_openapi_contract.py`, `test_coverage_gate.py`, `test_corpus_ownership.py`). This is a
**new gap class beyond E-002 addendum 5's "gate-adjacent artifacts" rule**: that rule packs
the gate *declarations* (`[gates.*]`/`[lanes.*]` blocks), but P113 widened a gate's argv and
deleted tests, so the reviewer needed the gate *scripts themselves*
(`testing-exec.sh`/`schema-gate.sh`/`coverage_gate.py`) and the security/contract test suites
that consume the changed surface — neither `pack.py build --role reviewer`'s diff-file rule
nor its gate-declaration rule reaches those. Net: **E-006's ~75% dead-weight prediction held
a 4th time**, but the reviewer-shaped variant `pack.py` already implements did not close the
gap on this package — the missing content was a curation-rule gap (gate scripts + consumer
test suites), not a role-shaping problem `--role reviewer` already solves.

## E-006 — context-growth curves, checkpoint simulation, reviewer read-set overlap (P110/P111, measured 2026-08-20)

**Tool.** `dstdns nyxloom-trove/orientation/jsonl-metrics.py` (subcommands `curve`,
`simulate`, `readset`, `overlap`) — reusable for later E-NNN runs; never reads a
transcript into a model's own context, only prints small aggregate tables.

**Method note.** The six source transcripts (subagent JSONLs under
`~/.claude/projects/-workspaces-dstdns/…/subagents/`) were **still being appended to
live** during measurement (`ae3da96851c90d08c` grew 194→245→250 lines across three
touches — an in-flight fix-verification resume). All numbers below are computed
against a **frozen snapshot taken 2026-08-20T18:57:58Z**, copied before any
measurement ran, so every table is internally consistent to that instant.

Cost model: `normalized_cost = input×1.0 + cache_read×0.1 + cache_creation×1.25 +
output×5.0`, in input-token-equivalent units.

### Task A1/A2 — per-agent summary

| transcript | role | calls | wall min | final context | cache-hit ratio | normalized cost |
|---|---|---:|---:|---:|---:|---:|
| `ade3ee8341f502776` | P110 implementer (opus) | 504 | 74.2 | 595,315 | 0.9952 | 21,110,074.5 |
| `ae091ba50b2174b26` | P110 code reviewer (+resume) | 173 | 27.0 | 242,727 | 0.9677 | 4,137,711.9 |
| `a7a50a660ded0597c` | P111 carve reviewer (+resume) | 162 | 20.9 | 232,667 | 0.9475 | 3,856,345.4 |
| `a5398dae84bd7dbbd` | P111 implementer (opus) | 329 | 46.1 | 477,084 | 0.9928 | 11,812,360.8 |
| `ae3da96851c90d08c` | P111 code reviewer | 155 | 26.6 | 252,662 | 0.9525 | 4,260,349.0 |
| `a6b1163277d943422` | P110 repair successor (sonnet) | 166 | 9.7 | 141,108 | 0.9793 | 2,188,199.7 |

### Task A3 — growth shape

`frac@N%` = context size at that fraction of calls, as a fraction of final context. Knee = the single call with the largest one-step context jump.

| transcript | shape | knee (call, % of run, jump) | frac@25% | frac@50% | frac@75% |
|---|---|---|---:|---:|---:|
| `ade3ee8341f502776` | roughly linear | call 7, 1.4%, +26,919 | 0.415 | 0.661 | 0.850 |
| `ae091ba50b2174b26` | roughly linear | call 3, 1.7%, +9,600 | 0.489 | 0.691 | 0.867 |
| `a7a50a660ded0597c` | roughly linear | call 141, 87.0%, +12,403 | 0.413 | 0.560 | 0.714 |
| `a5398dae84bd7dbbd` | front-loaded | call 322, 97.9%, +17,303 | 0.506 | 0.673 | 0.839 |
| `ae3da96851c90d08c` | roughly linear | call 3, 1.9%, +14,782 | 0.445 | 0.700 | 0.853 |
| `a6b1163277d943422` | front-loaded | call 9, 5.4%, +6,230 | 0.532 | 0.702 | 0.829 |

### Task A4 — checkpoint-restart simulation (brief = 25,000 cache_creation tokens)

Savings % = `(actual_full_cost − restart_cost) / actual_full_cost`, where restart_cost = actual cost through the checkpoint + a one-time 25k brief + the remaining calls re-priced with context rebuilt from 25k using the SAME per-call context deltas as the real run.

| transcript | savings@25% | savings@50% | savings@75% | break-even (first call, context, savings) |
|---|---:|---:|---:|---|
| `ade3ee8341f502776` | 40.50% | 44.25% | 28.82% | call 1, 40,712 tok, 5.35% |
| `ae091ba50b2174b26` | 43.62% | 42.89% | 31.19% | call 1, 42,433 tok, 25.26% |
| `a7a50a660ded0597c` | 44.24% | 42.40% | 33.75% | call 1, 41,711 tok, 33.22% |
| `a5398dae84bd7dbbd` | 46.07% | 41.85% | 26.04% | call 1, 41,336 tok, 6.88% |
| `ae3da96851c90d08c` | 44.80% | 46.41% | 35.59% | call 1, 42,687 tok, 32.43% |
| `a6b1163277d943422` | 30.24% | 28.72% | 17.55% | call 1, 47,615 tok, 25.74% |

### Task B — reviewer read-set vs orientation pack

Pack fileset = `read-list.txt` ∪ files resolved from `grep '^=== ' pack.md` slice headers. Extras (`read_set∖pack`) exclude the reviewer's own reads of `pack.md`/`read-list.txt`.

| reviewer | pack | pack files | read-set | ∩ | read_set∖pack | pack∖read_set (dead) | ∩/read_set | ∩/pack |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| P110 code reviewer (`ae091ba`) | config-plane-api | 17 | 26 | 4 | 22 | 13 | 15.4% | 23.5% |
| P111 carve reviewer (`a7a50a`) | auth-config-cutover | 28 | 34 | 19 | 15 | 9 | 55.9% | 67.9% |
| P111 code reviewer (`ae3da9`) | auth-config-cutover | 28 | 15 | 7 | 8 | 21 | 46.7% | 25.0% |

`read_set∖pack` by category (heuristic label on exact counts — gate/test artifact = filename matches `LOG.md`/`REPORT.md`/test-runner patterns; sweep/probe = everything else, split by the Bash subtool used):

| reviewer | gate/test artifact | sweep/probe (grep) | sweep/probe (cat/head/tail/sed) | sweep/probe (Read) |
|---|---:|---:|---:|---:|
| P110 code reviewer | 2 | 8 | 11 | 1 |
| P111 carve reviewer | 1 | 4 | 10 | 0 |
| P111 code reviewer | 2 | 2 | 3 | 1 |

Recurring `read_set∖pack` files across reviewers: prior-round `LOG.md`/`REPORT.md` (own gate evidence), `nyxloom-trove/GUIDE.md` + `decisions.md` (standing cross-reference), `docs/ARCHITECTURE-OVERVIEW.md` / `docs/product/SCREEN-API-MAP.md` / `docs/PRODUCT-CAPABILITIES-AND-ROADMAP.md` / `docs/DESIGN-AUTHORITY.md` / `docs/CORE-WORKFLOW-STATUS.md` (authority docs), and adjacency/test files never in the edit set (`landscape.py`, `config_endpoints.py`, `test_scope_authority.py`, `test_consul_deploy_control.py`, `scripts/schema-gate.sh`).

> **Correction (2026-08-20, filed during the P113 telemetry pass, dstdns@f7b38def).**
> `jsonl-metrics.py overlap`'s `parse_readlist` kept the **whole row** of a read-list line as
> the "path" before dstdns@f7b38def — inflating `pack_fileset` (and therefore the dead-weight
> counts) for any read-list using the two-space-column `<path>[:a-b]  <kind>  <why>` format
> `pack.py` introduced (dstdns@363c7f7a). `pack.py score` (which parses `pack.md`'s own
> `=== <path> ===` slice headers rather than re-parsing a hand-written read-list) is the
> superseding measure going forward.
>
> Re-run against the fixed tool on the two packs Task B actually used — both still present at
> `dstdns nyxloom-trove/orientation/{config-plane-api,auth-config-cutover}/` against the same
> three frozen transcripts:
>
> | reviewer | pack | pack files | read-set | ∩ | read_set∖pack | pack∖read_set (dead) | ∩/read_set | ∩/pack |
> |---|---|---:|---:|---:|---:|---:|---:|---:|
> | P110 code reviewer (`ae091ba`) | config-plane-api | 17 | 26 | 4 | 22 | 13 | 15.4% | 23.5% |
> | P111 carve reviewer (`a7a50a`) | auth-config-cutover | 28 | 34 | 19 | 15 | 9 | 55.9% | 67.9% |
> | P111 code reviewer (`ae3da9`) | auth-config-cutover | 28 | 15 | 7 | 8 | 21 | 46.7% | 25.0% |
>
> **Identical to the original table above, digit for digit.** Both `config-plane-api/read-list.txt`
> and `auth-config-cutover/read-list.txt` predate `pack.py` and are plain one-column path lists
> (no `:a-b` / kind / why columns), so the bug the fix targets never tripped on these two specific
> read-lists — it only inflates read-lists in the newer two-space-column format (e.g.
> `gate-argv-and-stale-tests`, scored directly via `pack.py score` in the P113 addendum below,
> never through `overlap`). **Task B's dead-weight figures (76%/75%/…) stand as originally
> recorded** — the correction is that the *mechanism* for computing them was fragile, not that
> these particular numbers were wrong. `pack.py score` remains the recommended tool for every
> pack built by `pack.py` itself, since it reads the pack's own slice headers rather than a
> hand/script-maintained read-list.

### Conclusions

- **Growth is continuous, not batch-then-flat, in all 6 transcripts.** 4/6 classify as "roughly linear" by the script's heuristic; the 2 "front-loaded" agents (P111 implementer, P110 repair) still only reach frac@25%≈0.51–0.53 — no agent front-loads more than ~half its final context in the first quarter, so there's no clean "read everything, then work" phase to target for a mid-run intervention; a checkpoint mechanism has to work against continuous growth, not a one-time spike.
- **Cache is doing its job.** Hit ratio ranges 0.9475–0.9952 across all 6 agents regardless of role or final context size (141k–595k) — caching absorbs the repeated-context cost as designed; the growth-curve cost pressure comes from cache_creation (new content) and output, not redundant cache_read pricing.
- **Mid-run checkpointing pays for itself on every measured agent, and early.** All 6 transcripts show restart savings turning positive by roughly call 1 (context ~40–48k) under the stated cost weights, and land at 25–46% savings by the 25% checkpoint. This is real given the weights (cache_read priced 12.5× cheaper than cache_creation, 50× cheaper than output) — but the near-call-1 break-even is a **model artifact**: it reflects that any constant reduction in the ongoing cache_read tail compounds over however many calls remain, not a claim that restarting after one real call is operationally sound (the 25k brief doesn't model catch-up reads, coordination cost, or interrupting mid-reasoning).
- **Savings peak in the 25–50% checkpoint band and fall off by 75%.** Every agent's 75%-checkpoint savings is its lowest of the three (17.6–35.6% vs 26–46% at 25/50%) — later checkpoints leave less "restart runway" to recoup the one-time brief, so **checkpoint earlier rather than later** is the actionable read, not "checkpoint as soon as possible."
- **The two long opus runs (504 and 329 calls) show the biggest absolute payoff**: `ade3ee8341f502776` (P110 implementer, 21.1M normalized cost) and `a5398dae84bd7dbbd` (P111 implementer, 11.8M) both save >40% of total run cost at their best checkpoint — roughly half of a long implementer run's cost is attributable to carrying an ever-growing cache_read tail rather than new work.
- **Reviewer pack overlap is bimodal, not uniform.** The P111 carve reviewer used the auth-config-cutover pack heavily (19/28 pack files touched, 55.9% of its own read-set came from the pack); the P110 code reviewer barely touched the config-plane-api pack (4/17 files, 15.4% of its read-set). The P111 code reviewer's small 15-file read-set was 46.7% pack-derived despite only covering 25% of the pack — NOT a fork artifact — every reviewer in this program is a fresh session by rule; the small read-set is the pack itself absorbing most orientation needs, so few direct reads remained (controller correction 2026-08-20: the original draft mis-attributed this to the B1 fork mechanism).
- **Dead weight is the dominant failure mode, not missing content.** 13/17 (76%) and 21/28 (75%) of pack files went untouched by the P110 and P111 code reviewers respectively — an implementer-scoped pack (full edit-set comprehension + consumer files) is mostly irrelevant to a reviewer who is verifying a diff, not building a mental model of the whole subsystem from scratch.
- **What a reviewer-tailored pack must add, per the recurring `read_set∖pack` files:** (a) the prior round's own gate evidence (`LOG.md`/`REPORT.md`) — every reviewer reads it to check claims against reality; (b) 5–7 standing cross-reference docs (`GUIDE.md`, `decisions.md`, and the architecture/product/design-authority docs) that reviewers consult for context an implementer pack never needed; (c) adjacency/consumer files outside the edit set that reviewers independently rediscover via grep every time (this repeats E-002 addendum 4/5's "consumer dimension" gap, now confirmed from the reviewer side too).
- **Recommendation:** a reviewer-tailored pack variant should be `{files actually changed in the diff}` + `{prior-round LOG/REPORT}` + `{the standing cross-reference set}`, with the implementer's comprehension-only slices dropped and the consumer/adjacency sweep pre-tabulated into the pack rather than left for the reviewer to rediscover ad hoc — this is the same "sweep must be tabulated, not just executed" rule already codified in dstdns D-128 #10, extended to pack curation itself.

## E-007 — multi-checkpoint schedules (uniform vs DP-optimal), refreshed final numbers (P110/P111/P112, measured 2026-08-20)

**Tool.** `jsonl-metrics.py` gained a `simulate-multi` subcommand (dstdns
`5ea52d37`): (a) **uniform schedules** — N checkpoints at equal call-count
spacing, N = 1..12; (b) **per-N optimal placement** via dynamic programming
(`D_k[j] = brief + min_m [S(j,m) + D_{k-1}[m]]` over precomputed
segment-replay cost rows, argmin chains recovered for placements); (c) an
**unrestricted-N optimum**. Cost model unchanged from E-006 (input×1.0,
cache_read×0.1, cache_creation×1.25, output×5.0); each checkpoint costs one
brief-sized cache_creation and resets carried context to the brief size, after
which the real run's per-call context deltas replay. DP output was
cross-checked two ways: recomputing every recovered placement with an
independent schedule-cost function (exact match), and uniform-N=1 against the
old `simulate` at 50% (exact match).

**Method note.** E-006's numbers were computed while several agents were still
running. All measured agents are now **finished**; a fresh frozen snapshot of
all nine JSONLs was copied before any measurement at **2026-08-20T20:20:16Z**.
Three P112 agents join the set, labeled from their `meta.json` descriptions:
`ab163ba31e6f0b2e6` "P112 adversarial carve review", `ad419503d91b5fe18`
"Tabulated queues consumer sweep", `ae5a8000da305395e` "Assemble P112
orientation pack".

### Refreshed final per-agent summary (E-006 table, final numbers)

| transcript | role | calls | wall min | final context | cache-hit ratio | normalized cost | vs E-006 |
|---|---|---:|---:|---:|---:|---:|---|
| `ade3ee8341f502776` | P110 implementer (opus) | 504 | 74.2 | 595,315 | 0.9952 | 21,110,074.5 | unchanged |
| `ae091ba50b2174b26` | P110 code reviewer (+resume) | 173 | 27.0 | 242,727 | 0.9677 | 4,137,711.9 | unchanged |
| `a7a50a660ded0597c` | P111 carve reviewer (+resume) | 162 | 20.9 | 232,667 | 0.9475 | 3,856,345.4 | unchanged |
| `a5398dae84bd7dbbd` | P111 implementer (opus) | 329 | 46.1 | 477,084 | 0.9928 | 11,812,360.8 | unchanged |
| `ae3da96851c90d08c` | P111 code reviewer | 157 | 27.3 | 253,066 | 0.9534 | 4,330,300.0 | **CHANGED** (was 155 calls / 252,662 / 4,260,349.0 — the one in-flight agent; +1.6% cost) |
| `a6b1163277d943422` | P110 repair successor (sonnet) | 166 | 9.7 | 141,108 | 0.9793 | 2,188,199.7 | unchanged |
| `ab163ba31e6f0b2e6` | P112 carve reviewer | 104 | 19.0 | 191,196 | 0.9401 | 2,405,535.1 | new |
| `ad419503d91b5fe18` | P112 consumer-sweep agent | 81 | 5.4 | 90,277 | 0.9292 | 920,278.7 | new |
| `ae5a8000da305395e` | P112 pack assembler | 36 | 5.9 | 105,582 | 0.8792 | 773,973.0 | new |

Only one E-006 row moved (`ae3da96851c90d08c`, the agent that was mid-resume at
the E-006 snapshot); its single-checkpoint savings shift by <1 point (44.49 /
46.37 / 35.08 vs 44.80 / 46.41 / 35.59). Every other E-006 number reproduces
exactly — E-006's conclusions stand on final data.

### Multi-checkpoint headline (brief = 25k)

`1-ckpt best` = optimal single checkpoint (any placement — slightly better than
E-006's fixed 25/50/75% grid). `best uniform` / `optimal (N≤12)` = the best row
of each N-sweep. `unrestricted` = DP optimum with N unconstrained.

| transcript | 1-ckpt best | best uniform (N) | optimal N≤12 (N) | unrestricted (N) | unrestricted placements (% of calls) |
|---|---:|---:|---:|---:|---|
| `ade3ee` P110 impl | 46.29% | 77.34% (12) | 79.06% (12) | **79.75% (19)** | 0,2,4,8,12,17,23,29,36,42,46,53,59,65,70,76,81,88,94 |
| `ae091b` P110 code rev | 44.97% | 61.43% (8) | 65.63% (8) | 65.63% (8) | 1,10,17,27,38,50,66,82 |
| `a7a50a` P111 carve rev | 45.03% | 57.26% (7) | 62.17% (7) | 62.17% (7) | 1,6,24,44,61,78,92 |
| `a5398d` P111 impl | 46.53% | 72.40% (9) | 74.65% (12) | **74.68% (14)** | 0,4,8,10,18,24,33,44,50,58,65,73,79,89 |
| `ae3da9` P111 code rev | 51.26% | 64.13% (7) | 69.07% (7) | 69.07% (7) | 1,10,22,35,42,62,83 |
| `a6b116` P110 repair | 31.89% | 42.24% (6) | 51.38% (5) | 51.38% (5) | 1,10,31,53,79 |
| `ab163b` P112 carve rev | 42.52% | 50.46% (5) | 57.12% (4) | 57.12% (4) | 1,18,43,68 |
| `ad4195` P112 sweep | 21.09% | 23.80% (3) | 31.48% (3) | 31.48% (3) | 1,21,59 |
| `ae5a80` P112 pack | 35.01% | 19.87% (2) | 38.61% (2) | 38.61% (2) | 3,53 |

### Savings as a function of N (optimal-placement savings %, brief = 25k)

Rows are agents, columns are exact checkpoint counts — read across to see the
marginal value of each extra checkpoint.

| transcript | N=1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `ade3ee` (504 calls) | 46.3 | 60.9 | 68.5 | 71.5 | 73.8 | 75.5 | 76.5 | 77.2 | 77.9 | 78.4 | 78.7 | 79.1 |
| `ae091b` (173) | 45.0 | 55.6 | 59.4 | 63.0 | 64.5 | 65.4 | 65.6 | **65.6** | 65.4 | 65.0 | 64.6 | 64.1 |
| `a7a50a` (162) | 45.0 | 52.8 | 57.4 | 59.7 | 61.0 | 61.8 | **62.2** | 62.1 | 61.9 | 61.5 | 61.0 | 60.4 |
| `a5398d` (329) | 46.5 | 62.2 | 67.4 | 69.9 | 71.8 | 73.0 | 73.5 | 74.0 | 74.2 | 74.4 | 74.6 | 74.7 |
| `ae3da9` (157) | 51.3 | 59.4 | 64.2 | 66.9 | 68.4 | 69.0 | **69.1** | 68.8 | 68.6 | 68.2 | 67.8 | 67.3 |
| `a6b116` (166) | 31.9 | 44.4 | 49.5 | 50.6 | **51.4** | 51.2 | 50.6 | 49.7 | 48.7 | 47.6 | 46.5 | 45.4 |
| `ab163b` (104) | 42.5 | 51.6 | 55.6 | **57.1** | 56.9 | 56.6 | 56.1 | 55.4 | 54.5 | 53.5 | 52.5 | 51.4 |
| `ad4195` (81) | 21.1 | 28.7 | **31.5** | 31.0 | 29.7 | 27.2 | 24.5 | 21.7 | 18.7 | 15.6 | 12.6 | 9.4 |
| `ae5a80` (36) | 35.0 | **38.6** | 36.4 | 33.8 | 30.4 | 26.7 | 23.0 | 19.2 | 15.4 | 11.6 | 7.7 | 3.7 |

The corresponding best-uniform savings trail the optimal by 2–6 points for the
long runs (e.g. `ade3ee` uniform-10 = 76.5 vs optimal-10 = 78.4) but by up to
20 points on the shortest run (`ae5a80` uniform-1 = 14.6 vs optimal-1 = 35.0 —
its whole payoff sits in one early checkpoint right after a 47k orientation
spike that uniform spacing misses).

### Sensitivity: brief cost 50k and 100k (unrestricted optimum)

| transcript | 25k: N / savings | 50k: N / savings | 100k: N / savings |
|---|---:|---:|---:|
| `ade3ee` P110 impl | 19 / 79.75% | 13 / 71.48% | 9 / 56.66% |
| `ae091b` P110 code rev | 8 / 65.63% | 6 / 50.44% | 3 / 27.51% |
| `a7a50a` P111 carve rev | 7 / 62.17% | 5 / 46.50% | 2 / 25.28% |
| `a5398d` P111 impl | 14 / 74.68% | 8 / 65.04% | 5 / 49.06% |
| `ae3da9` P111 code rev | 7 / 69.07% | 5 / 55.79% | 2 / 34.78% |
| `a6b116` P110 repair | 5 / 51.38% | 3 / 26.32% | 0 / 0% |
| `ab163b` P112 carve rev | 4 / 57.12% | 4 / 41.22% | 1 / 19.46% |
| `ad4195` P112 sweep | 3 / 31.48% | 1 / 6.36% | 0 / 0% |
| `ae5a80` P112 pack | 2 / 38.61% | 1 / 19.67% | 0 / 0% |

### Caveat — these are upper bounds, and the operator's objection is correct

The 25k-brief model prices a checkpoint as exactly one cache_creation write and
nothing else. A real successor **re-reads the files the brief references**
(E-006's own reviewer data shows 15–34-file read-sets; the P112 pack-consumer
data in E-005 shows even a good pack leaves per-file catch-up reads), pays
**coordination latency** (the controller must notice, spawn, and seed the
successor), and a mid-run checkpoint can land **mid-reasoning**, destroying
in-flight chain-of-thought that the brief cannot carry. All three omissions
scale with N, so large-N savings are systematically overstated: the numbers
above are an **upper bound**, and the true optimum sits at smaller N than the
25k row suggests. The 50k/100k rows are a crude proxy for "brief + catch-up"
total restart cost: moving the effective restart cost from 25k to 100k drops
the 504-call agent's optimal N from 19 to 9 and zeroes out every run under
~170 calls. What the model cannot do at all is say **where** a checkpoint is
*coherent* — the DP places its first checkpoint at 0–4% of the run purely
because early context is cheap to abandon, which no operational schedule should
copy. Placing checkpoints at logical work-item boundaries (end of a file's
edit-cluster, gate-green moments) requires content analysis of the transcript,
not usage arithmetic — **E-008 candidate**.

### Conclusions

- **The E-006 conclusions survive contact with final data.** Only the one
  in-flight agent moved (+2 calls, +1.6% cost, savings shifts <1 point); the
  snapshot-while-running risk was real but immaterial this time.
- **Diminishing returns arrive fast, and run length sets the optimum.** Every
  run under ~110 calls peaks at N ≤ 4; the ~160–175-call runs peak at N = 5–8;
  only the two long opus implementers (329, 504 calls) keep gaining past N = 10.
  Optimal N tracks call count at roughly **one checkpoint per 25–40 calls** at
  25k brief, stretching to one per ~55 calls at 100k.
- **The marginal checkpoint is worth a lot less than the first.** For the
  504-call implementer: checkpoint 1 buys 46 points, checkpoint 2 buys 15,
  checkpoint 3 buys 8, checkpoints 5 through 12 together buy 5.3. The N-table's whole
  right half is flat for every agent.
- **Optimal placement beats uniform spacing by a consistent 3–6 points** on
  long runs (uniform is a fine operational default there) but matters
  enormously on short runs with an early orientation spike — the pack
  assembler's optimal-1 (35.0%) beats its uniform-1 (14.6%) by 20 points
  because the single checkpoint must land right after the spike.
- **Is ~10 checkpoints for the 74-minute, 504-call implementer supported?**
  Within the upper-bound model, yes and comfortably: optimal-10 captures 78.4
  of the 79.8 achievable points (98%), and even uniform-10 gets 76.5% — at 25k
  brief the model is nearly indifferent between 10 and 19. But under the
  100k-brief sensitivity (the more honest proxy once catch-up reads are
  priced), the optimum itself falls to N = 9 at 56.7% — so "about 10" is
  defensible for this one agent *specifically because it is long*; the same
  prescription applied to a 160-call reviewer would already be past its
  optimum. Checkpoint budget should scale with expected run length, roughly
  one per ~30 minutes of opus implementer work, pending the E-008
  coherent-boundary analysis for where to put them.

## E-008 — coherent checkpoint boundaries + the first-checkpoint threshold (11 transcripts, measured 2026-08-20)

E-007 ended on an explicit open question: its DP places the first checkpoint at
0–4% of the run *purely because early context is cheap to abandon*, and the
usage arithmetic "cannot say at all **where** a checkpoint is coherent". E-008
answers that from transcript CONTENT, and settles the operator's separate
objection that dstdns `CLAUDE.md`'s **~300k** checkpoint threshold "is probably
too high".

**Tool.** `jsonl-metrics.py` gained three subcommands (dstdns@cde23ad5,
`nyxloom-trove/orientation/jsonl-metrics.py`):
`boundaries` (content-detected candidate checkpoint points), `simulate-boundary`
(the E-007 DP **constrained to those boundaries**, next to the unconstrained
optimum and the uniform schedule, plus rule probes), and `threshold` (where the
FIRST checkpoint belongs, in context size and in calls, with median/IQR across
the given transcripts). The five existing subcommands are byte-identical in
behaviour: `curve` on `ade3ee8341f502776` was diffed before and after the change
(identical), and `simulate-multi` on `ae5a8000da305395e` still reproduces
E-007's 35.01 / 38.61 / N=2 / placements [3,53].

**Method note.** Frozen snapshot at **2026-08-20T23:06:14Z**, taken before any
measurement: the nine E-007 JSONLs (copied from the E-007 snapshot, so every
E-006/E-007 row still reproduces exactly) plus two newer finished agents. Two
further agents were rejected on the stated ≥100-call / mtime-stability rule:
`afb3278ab0ac806c1` (P113 implementer) was **still being appended to** at
snapshot time (its size grew between two `stat` calls), and two other subagents
in the same session were in-flight.

```bash
SNAP=<scratch>/e008-snapshot; mkdir -p $SNAP
cp <e007-snapshot>/agent-*.jsonl $SNAP/                       # the nine E-007 transcripts
cp ~/.claude/projects/-workspaces-dstdns/<sess>/subagents/agent-a48350cc76449f600.jsonl \
   ~/.claude/projects/-workspaces-dstdns/<sess>/subagents/agent-a7ee445e6570bf3a8.jsonl $SNAP/
date -u +%Y-%m-%dT%H:%M:%SZ > $SNAP/SNAPSHOT-TS
```

The two new transcripts, by `curve`:

| transcript | role | calls | wall min | final context | cache-hit ratio | normalized cost |
|---|---|---:|---:|---:|---:|---:|
| `a48350cc76449f600` | P113 carve reviewer (opus) | 146 | 18.8 | 217,237 | 0.9516 | 3,269,858.5 |
| `a7ee445e6570bf3a8` | P113 pack assembler (sonnet) | 135 | 9.2 | 139,546 | 0.9772 | 1,740,553.5 |

### Detection rules (what "coherent" is operationalized as)

`python3 jsonl-metrics.py boundaries $SNAP/agent-*.jsonl` — six kinds, by call index:

| kind | rule |
|---|---|
| `gate_green` / `gate_red` / `gate_unknown` | a Bash call that RUNS `testing-exec.sh`, `schema-gate.sh` or `pytest`, with the verdict read off its own `tool_result` |
| `commit` | a Bash `git commit` |
| `edit_cluster_end` | the last edit of a maximal run of edit ops on one file, ended by an edit op on a different file |
| `log_report_write` | an edit whose target matches `*LOG.md` / `*REPORT.md` |

Three heuristics had to be repaired before the numbers meant anything, and each
repair is itself a finding:

1. **Edits mostly do not go through the Edit/Write tools.** The P110
   implementer made 333 Bash calls and 5 Write calls; the P113 carve reviewer
   made 89 Bash calls and zero. Detection therefore covers **Bash-mediated
   writes** (heredoc redirect, `sed -i`, `tee`, `cp`/`mv` destination, a python
   heredoc calling `write_text`/`open(...,"w")`). Adding them took the P110
   implementer from 5 detected edit clusters to 91.
2. **Heredoc bodies must be stripped before matching.** A `python3 - <<'PY'`
   writing a comment that *mentions* pytest into a test file is not a gate run;
   2 of the P110 implementer's 18 apparent pytest runs were text, not execution.
3. **Command splitting must be quote-aware.** Splitting the raw string on `|`
   cuts through a quoted grep alternation (`"^def \|^@pytest\|..."`), orphaning
   a fragment whose first token then looks like a program name — which is how a
   plain grep was counted as a gate run. `simulate-boundary`/`boundaries` use a
   shlex-based splitter; `readset`/`overlap` keep the old regex split verbatim
   so E-006's tables stay reproducible.

Gate verdicts also had to fall back to pytest's own failure markers (`^E   `,
`^FAILED `, `_____ test_x _____`, `Traceback`): 4 of the P110 implementer's
pytest results reached the transcript as filtered excerpts with **no summary
line at all**.

### Task A — boundaries per transcript

`gG/gR/gU` = gate green / red / unknown; `edit` = `edit_cluster_end`; `lr` =
`log_report_write`. "first strong" = first `gate_green` or `commit`.

| transcript | role | calls | total | gG | gR | gU | commit | edit | lr | first strong (call, %run, ctx) | first of any kind |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `ade3ee` | P110 impl (opus) | 504 | 143 | 11 | 18 | 8 | 10 | 91 | 5 | c118, 23.4%, 243,426 | c85, 16.9%, 218,253 |
| `a5398d` | P111 impl (opus) | 329 | 76 | 4 | 5 | 7 | 4 | 54 | 2 | c116, 35.3%, 264,857 | c38, 11.6%, 199,892 |
| `ae091b` | P110 code rev | 173 | 30 | 0 | 0 | 14 | 0 | 16 | 0 | — | c5, 2.9%, 52,033 |
| `a6b116` | P110 repair (sonnet) | 166 | 28 | 0 | 0 | 6 | 1 | 18 | 3 | c164, 98.8%, 140,730 | c30, 18.1%, 69,231 |
| `a7a50a` | P111 carve rev | 162 | 2 | 0 | 0 | 0 | 0 | 2 | 0 | — | c88, 54.3%, 137,405 |
| `ae3da9` | P111 code rev | 157 | 29 | 1 | 2 | 11 | 0 | 15 | 0 | c85, 54.1%, 180,163 | c7, 4.5%, 58,330 |
| `a48350` | P113 carve rev | 146 | 10 | 0 | 0 | 8 | 0 | 2 | 0 | — | c5, 3.4%, 53,795 |
| `a7ee44` | P113 pack asm | 135 | 8 | 0 | 0 | 1 | 0 | 7 | 0 | — | c84, 62.2%, 97,896 |
| `ab163b` | P112 carve rev | 104 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | — | c37, 35.6%, 108,236 |
| `ad4195` | P112 sweep | 81 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | — | — |
| `ae5a80` | P112 pack asm | 36 | 2 | 0 | 0 | 1 | 0 | 1 | 0 | — | c17, 47.2%, 66,978 |

Three structural facts fall straight out:

- **Only 4 of 11 runs contain a single `gate_green` or `commit`** — and one of
  those (`a6b116`) has it at 98.8% of the run. Reviewers never commit, and they
  fire the gate with `run_in_background`, so the launch call carries the result
  "Command running in background" and the verdict arrives out of band: 14 of
  `ae091b`'s 14 gate boundaries and 8 of `a48350`'s 8 are `gate_unknown`. **A
  checkpoint rule keyed to "gate-green or commit" would never fire for a
  reviewer.**
- **Boundary density tracks role, not length.** The two opus implementers carry
  76–143 boundaries (one every 3–4 calls); reviewers carry 1–30; the pure
  read-and-tabulate sweep agent (`ad4195`, 81 calls) has **zero** — it never
  writes a file, runs a gate, or commits, so it offers no content-derived
  checkpoint at all.
- **The first coherent boundary is late in context terms.** For the two opus
  implementers it lands at 199,892 (c38) and 218,253 (c85) carried tokens — the
  opening 12–17% of an implementer run is orientation and reading, with nothing
  coherent to cut on. Their first *strong* boundary (gate-green or commit) is
  later still: 243k (c118) and 265k (c116).

### Task B — the DP constrained to detected boundaries

`python3 jsonl-metrics.py simulate-boundary $SNAP/agent-*.jsonl --brief-tokens 25000 --max-n 10`
(all six kinds allowed as placements). "bounded" = DP restricted to boundaries,
"optimal" = E-007's unconstrained DP, "uniform" = E-007's equal-spacing
schedule; gap = optimal − bounded, in savings points.

| transcript | placements avail. | N=1 bounded / opt / unif | N=3 bounded / opt / unif | N=5 bounded / opt / unif | N=10 bounded / opt / unif |
|---|---:|---|---|---|---|
| `ade3ee` | 118 | 46.07 / 46.29 / 44.25 | 67.77 / 68.53 / 64.38 | 71.72 / 73.82 / 71.15 | 74.41 / 78.37 / 76.52 |
| `a5398d` | 63 | 45.78 / 46.53 / 41.85 | 66.73 / 67.41 / 62.18 | 70.72 / 71.82 / 67.54 | 71.80 / 74.43 / 72.26 |
| `ae091b` | 18 | 44.40 / 44.97 / 42.89 | 58.54 / 59.41 / 56.84 | 61.92 / 64.53 / 61.29 | 60.93 / 64.99 / 60.77 |
| `a6b116` | 20 | 31.36 / 31.89 / 28.72 | 41.76 / 49.45 / 39.91 | 42.14 / 51.38 / 42.18 | 36.44 / 47.62 / 39.84 |
| `a7a50a` | 2 | 41.23 / 45.03 / 42.40 | n/a / 57.44 / 53.47 | n/a / 60.99 / 55.82 | n/a / 61.52 / 56.90 |
| `ae3da9` | 17 | 50.18 / 51.26 / 46.37 | 61.13 / 64.19 / 58.37 | 63.91 / 68.40 / 62.73 | 61.74 / 68.23 / 63.39 |
| `a48350` | 8 | 39.66 / 40.90 / 38.63 | 53.01 / 56.91 / 50.86 | 52.81 / 60.21 / 53.65 | n/a / 59.34 / 53.88 |
| `a7ee44` | 8 | 21.77 / 28.47 / 25.10 | 21.67 / 41.78 / 34.88 | 18.79 / 42.65 / 35.90 | n/a / 37.32 / 32.04 |
| `ab163b` | 1 | 41.34 / 42.52 / 39.09 | n/a / 55.64 / 48.67 | n/a / 56.90 / 50.46 | n/a / 53.53 / 48.61 |
| `ad4195` | 0 | n/a / 21.09 / 20.81 | n/a / 31.48 / 23.80 | n/a / 29.65 / 22.49 | n/a / 15.63 / 11.26 |
| `ae5a80` | 2 | 14.60 / 35.01 / 14.60 | n/a / 36.36 / 19.10 | n/a / 30.35 / 14.57 | n/a / 11.59 / −2.21 |

**Coherence is nearly free where boundaries exist.** For the four
boundary-rich runs with well-spread boundaries (`ade3ee`, `a5398d`, `ae091b`,
`ae3da9`) the N=1 gap is **0.22–1.08 points** and the N=3 gap is
**0.68–3.06**; the boundary-constrained schedule also **beats uniform spacing**
at N=1, 3 and 5 on all four (by N=10 uniform overtakes it on three of them —
the boundary set runs out of well-spaced options). The gap becomes material
only where the transcript offers almost nothing to cut on (`ae5a80`: 20.4
points at N=1; `a7ee44`: 20.1 at N=3) or where boundaries exist but bunch
badly (`a6b116`: 20 placements, yet 7.7 points at N=3 and 11.2 at N=10).

**The gap shrinks further at a realistic restart cost.** Same command with
`--brief-tokens 100000` (E-007's honest proxy for brief + catch-up reads): the
N=1 gap is 0.02 (`a5398d`), 0.05 (`ade3ee`), 0.20 (`ae3da9`), 0.27 (`ae091b`),
0.44 (`a7a50a`); at N=3, 0.30 / 0.30 / 1.60 / 1.14 / n/a. A more expensive
checkpoint wants fewer and later ones — exactly the placements boundaries can
supply.

**Restricting to "strong" boundaries only is expensive.** Same command with
`--kinds gate_green,commit,log_report_write`: 7 of 11 transcripts lose every
placement (6 of them had placements under the all-kinds rule), and where
placements survive the cost is real (`a5398d` N=3: 56.36
vs 66.73 all-kinds vs 67.41 unconstrained; `a6b116` N=3: 24.67 vs 41.76).
**Edit-cluster ends are the load-bearing boundary kind**, not gates and commits.

#### The "first gate-green/commit after X% of run" rule

Printed by the same command (rows: chosen call, kind, context, and its
single-checkpoint savings at 25k brief). It resolves on only 3 of 11:

| transcript | X=25% | X=33% | X=50% |
|---|---|---|---|
| `ade3ee` | c137, 27.2%, 261,557 → **41.68%** | c208, 41.3%, 342,920 → 44.86% | c252, 50.0%, 393,978 → 44.16% |
| `a5398d` | c116, 35.3%, 264,857 → **43.73%** | c116, 35.3%, 264,857 → 43.73% | c191, 58.1%, 353,260 → 38.34% |
| `ae3da9` | c85, 54.1%, 180,163 → **44.10%** | c85, 54.1%, 180,163 → 44.10% | c85, 54.1%, 180,163 → 44.10% |
| `a6b116` | c164, 98.8%, 140,730 → **−0.90%** | same | same |
| other 7 | no such boundary | — | — |

Where it resolves on a real work boundary it is good (41.7–44.1%, i.e. 86–94%
of that agent's unconstrained 1-checkpoint optimum). Where the only commit is
the final one it is **worse than not checkpointing** (`a6b116`, −0.90%). And it
is silent on 7 of 11 runs. **A percent-of-run rule is unusable as stated** —
the agent does not know its own run length in advance, and the strong-boundary
kinds it keys on do not exist for reviewers.

### Task C — where does the FIRST checkpoint belong?

`python3 jsonl-metrics.py threshold $SNAP/agent-*.jsonl --briefs 25000,50000,100000 --max-n 10`

Three independent estimators per transcript:

- **marginal** — the first call whose per-call *carrying* cost
  (`cache_read × 0.1`) exceeds what the same call would cost after a restart:
  post-restart carrying (`brief × 0.1`) plus the one-time brief write amortized
  over the remaining calls (`brief × 1.25 / remaining`).
- **DP-first** — the first placement of E-007's unrestricted optimum.
- **bounded-first** — the first placement of the boundary-constrained optimum
  at that agent's best N.

Medians and IQRs across all 11 (context in tokens; `n` excludes runs where the
estimator never fires):

| brief | marginal ctx (calls) | DP-first ctx (calls) | bounded-first ctx (calls) |
|---|---|---|---|
| 25k | n=11, **49,704** (IQR 45.5k–52.5k), call 3 | n=11, 42,433 (IQR 41.3k–42.6k), call 1 | n=10, 83,564 (IQR 60.5k–130.1k), call 34 |
| 50k | n=9, 60,464 (IQR 58.3k–64.0k), call 9 | n=11, 42,687 (IQR 42.5k–54.3k), call 1 | n=10, 101,228 (IQR 67.5k–130.1k), call 34 |
| 100k | n=7, **116,028** (IQR 112.7k–118.4k), call 40 | n=7, 150,458 (IQR 134.4k–156.2k), call 55 | n=10, 130,324 (IQR 114.0k–161.4k), call 68 |

The 25k and 50k rows carry E-007's known model artifact (a checkpoint priced as
one cache_creation write and nothing else makes restarting at call 1 look
optimal). **The 100k row is the honest one**, and all three estimators agree
within a factor of 1.3: the right first checkpoint is at **~115k–150k of
carried context, around call 40–70**.

By role (`threshold` run over each group; 100k brief):

| group | transcripts | marginal ctx (calls) | DP-first ctx (calls) | bounded-first ctx (calls) |
|---|---|---|---|---|
| implementers | `ade3ee`, `a5398d`, `a6b116` | 110,270 (call 20) | 172,848 (call 34) | 199,892 (call 86) |
| reviewers | `ae091b`, `a7a50a`, `ae3da9`, `ab163b`, `a48350` | 116,452 (call 49) | 134,458 (call 61) | 137,405 (call 68) |
| support (sweep/pack) | `ad4195`, `ae5a80`, `a7ee44` | — (never fires) | — | 90,262 (call 64) |

By run length (100k brief): long (≥300 calls) marginal 110,270 / call 20,
bounded-first 209,072 / call 62; mid (135–175) marginal 114,997 / call 51,
bounded-first 130,324 / call 78; short (≤104) — only `ab163b` fires at all
(123,955 / call 49), the other two never justify a checkpoint.

**Implementers cross the marginal threshold at half the call count reviewers
do — call 14–25 vs call 36–65, at the same ~110–116k of context** — because
their context grows about twice as fast per call. But their first *coherent*
boundary at that size is much later (call 38 and 85; 200k and 218k), since an
implementer's opening 12–17% is undivided orientation with nothing to cut on.
That gap between "when it starts paying" and "when it is safe to cut" is the
entire practical content of this experiment.

#### Testing the operator's objection directly

`python3 jsonl-metrics.py simulate-boundary $SNAP/agent-*.jsonl --brief-tokens 25000 --max-n 1 --ctx-rules 120000,200000,300000`
— "first coherent boundary at or above C carried tokens", with the resulting
single-checkpoint savings, next to that transcript's boundary-constrained
1-checkpoint optimum (`bnd N=1`):

| transcript | bnd N=1 | C=120k rule | C=200k rule | C=300k rule |
|---|---:|---|---|---|
| `ade3ee` | 46.07 | c85, 16.9% → 39.09 | c85 → 39.09 | c180, 35.7% → 44.55 |
| `a5398d` | 45.78 | c38, 11.6% → 44.04 | c83, 25.2% → 45.78 | c148, 45.0% → 43.69 |
| `ae3da9` | 50.18 | c60, 38.2% → **50.18** | c125, 79.6% → 14.40 | never reached |
| `ae091b` | 44.40 | c66, 38.2% → 44.34 | c121, 69.9% → 34.12 | never reached |
| `a7a50a` | 41.23 | c88, 54.3% → **41.23** | c156, 96.3% → 1.98 | never reached |
| `a48350` | 39.66 | c66, 45.2% → 39.25 | c137, 93.8% → 3.92 | never reached |
| `a6b116` | 31.36 | c141, 84.9% → 10.69 | never reached | never reached |
| `a7ee44` | 21.77 | c121, 89.6% → 6.63 | never reached | never reached |
| `ab163b` | 41.34 | never reached | never reached | never reached |
| `ad4195` / `ae5a80` | n/a / 14.60 | never reached | never reached | never reached |

**The operator is right, and by a wide margin. 9 of the 11 measured agents
never reach 300k carried context at all** — only the two opus implementers do,
at 36–45% of their runs. The current `CLAUDE.md` threshold therefore fires
**zero times** on 9 of 11 real agents, including every reviewer, while those
reviewers were leaving 39–50 points of restart savings on the table.

A **120k** trigger, by contrast, recovers the boundary-constrained
single-checkpoint optimum essentially exactly on `ae3da9` (50.18 vs 50.18) and
`a7a50a` (41.23 vs 41.23), within 0.5 points on `ae091b` and `a48350`, within
1.7 on `a5398d`, and at 85% on `ade3ee`; it correctly declines to fire on the
three runs too short to benefit. Its two weak results (`a6b116` 10.69,
`a7ee44` 6.63) are both cases where the *only* boundary above 120k is at 85–90%
of the run — late, but still positive, unlike the −0.90% the percent-of-run
rule produces on `a6b116`.

### Recommended threshold rule

> **Arm the checkpoint at ~120k carried context, or after ~60 tool calls,
> whichever comes first; then checkpoint at the NEXT coherent boundary after
> the trigger. Repeat roughly every ~40–55 calls (≈50–70k of context growth),
> always at a coherent boundary, and stop once fewer than ~40 calls of work
> remain.**

- **~120k, not ~300k.** Median honest first-checkpoint context is 116k
  (marginal), 130k (boundary-constrained), 150k (DP), IQRs 113k–161k. 300k is
  above the *final* context of 9 of 11 measured agents.
- **Arm-then-cut, because the two events are not the same call.** Context
  crosses ~120k at call 14–25 for implementers and 36–65 for reviewers, but
  the first coherent boundary at or above that size lands at call 38–85
  (implementers) and 60–88 (reviewers). The trigger says *start looking*; the
  boundary says *cut here*. The ~60-call clause is a safety net for an agent
  whose context grows slowly while it accumulates many cheap calls — in this
  set it changes nothing, because the nearest boundary after call 60 is the
  same one the 120k trigger selects.
- **"Coherent boundary" means, in priority order:** a green gate; a commit; a
  LOG/REPORT write; the end of an edit cluster (last edit on a file before
  moving to a different one). **Never on a red gate** — the failure diagnosis
  in flight is exactly what a brief cannot carry. If none of these is available
  (`ad4195`-shaped read-and-tabulate agents), do not checkpoint: those runs
  have no coherent cut and their savings are the smallest in the set anyway.
- **Cadence.** E-007's per-N tables put the optimum near one checkpoint per
  25–40 calls at 25k brief and one per ~55 at 100k; the boundary-constrained
  optimum for the 504-call implementer places its 10 checkpoints ~40–55 calls
  apart. Under 110 calls, one checkpoint (or none) is the whole optimum.
- **Expect the first checkpoint to be the one that matters.** E-007: checkpoint
  1 buys 46 points on the 504-call implementer, checkpoint 2 buys 15,
  checkpoints 5–12 together buy 5.3.

### Conclusions

- **The ~300k checkpoint threshold is measured wrong, not merely conservative.**
  9 of 11 agents never reach 300k carried context at any point in their run;
  the rule fires zero times on every reviewer in the set while those reviewers
  were leaving 39–50 points of restart savings unclaimed. The honest first
  checkpoint is at **~120k**, where three independent estimators (marginal
  crossover 116k, boundary-constrained DP 130k, unconstrained DP 150k) agree
  within a factor of 1.3.
- **Coherence is close to free — where the transcript offers boundaries.**
  Constraining E-007's DP to content-detected boundaries costs 0.22–1.08
  savings points at N=1 and 0.68–3.06 at N=3 on the four boundary-rich runs,
  and the constrained schedule still beats uniform spacing at N=1/3/5. E-007's
  open worry — that operationally placeable checkpoints would forfeit most of
  the theoretical win — is not borne out.
- **Edit-cluster ends carry the boundary set, not gates and commits.**
  Restricting placements to gate-green/commit/LOG-REPORT strips every placement
  from 7 of 11 runs and costs ~10 points at N=3 where placements survive. Only
  4 of 11 runs contain a single gate-green or commit at all.
- **Reviewers are structurally boundary-poor, and it is a mechanism artifact.**
  They never commit, and they launch gates with `run_in_background`, so the
  launching call carries no verdict — 14/14 and 8/8 of two reviewers' gate
  boundaries are `gate_unknown`. Any rule keyed to "checkpoint at gate-green"
  is a rule reviewers can never satisfy; correlating the background result
  notification back to its launch would recover those boundaries and is the
  obvious next tool increment.
- **"When it starts paying" and "when it is safe to cut" are different calls,
  and the gap is role-dependent.** Implementers cross ~120k at call 14–25 but
  their first coherent boundary at that size is call 38–85; reviewers cross at
  call 36–65 with a boundary at 60–88. The rule therefore has to *arm* on a
  threshold and *cut* on the next boundary, not fire on the threshold itself.
- **Percent-of-run rules do not survive contact with the data.** "First
  gate-green/commit after 25% of the run" resolves on 3 of 11 transcripts,
  produces 86–94% of the achievable single-checkpoint saving where it does, and
  on `a6b116` selects the run's only commit — at 98.8% — for **−0.90%**
  savings. An agent cannot know its run length in advance anyway.
- **Some runs should never be checkpointed.** The 81-call consumer-sweep agent
  has zero boundaries of any kind (it writes nothing, runs nothing, commits
  nothing) and the two pack assemblers turn negative at a 100k restart cost.
  "Do not checkpoint" is a valid output of the rule, not a failure of it.

### Caveats

The three E-007 caveats stand unchanged and still make every savings figure an
**upper bound**: the model prices a checkpoint as one cache_creation write, so
it omits (a) the successor's **catch-up reads** of the files the brief
references, (b) **coordination latency** for noticing, spawning and seeding a
successor, and (c) the risk of landing **mid-reasoning**. E-008 adds four of
its own:

1. **"Coherent" here is weaker than it sounds.** An `edit_cluster_end` proves
   only that the agent is not mid-file — not that it is not mid-diagnosis.
   Since edit-cluster ends are the load-bearing kind (dropping them costs
   10 points at N=3), the boundary set's *quality* is doing less work than its
   *availability*.
2. **Verdict detection is partial.** Reviewers run gates in the background, so
   the launch call has no verdict and lands in `gate_unknown` (14/14 for
   `ae091b`); the real verdict arrives in a later notification this tool does
   not correlate. `gate_green` counts are therefore floors, not totals.
3. **The constrained DP inherits the E-007 replay model.** It re-prices the
   remaining calls with the same per-call context deltas the real run had —
   i.e. it assumes the successor does the same work at the same rate, which is
   exactly what catch-up reads violate.
4. **n=11, one project, one week.** All transcripts come from dstdns P110–P113
   under the same pipeline (carve → pack → implement → review), so role
   behaviour is this pipeline's, not a general property of agents. The
   support-agent group (n=3) is too small to carry its own rule.

### What changes in `CLAUDE.md` (for the controller to apply)

dstdns `CLAUDE.md` § "Long-running agent context discipline" currently states a
single **~300k** subagent checkpoint threshold and the same figure for the
interactive session. Measured, that threshold never fires for 9 of 11 real
agents. The section should be restated around the rule above: **first
checkpoint at the first coherent boundary at or after ~120k carried context (or
~60 tool calls, whichever comes first), then every ~40–55 calls, never on a red
gate, and none with fewer than ~40 calls of work left** — with the note that
implementers hit 120k around call 20–38 and reviewers around call 60–88, and
that a run offering no coherent boundary at all (pure read-and-tabulate sweeps)
should not be checkpointed. The dispatch-prompt checkpoint clause in the
`dispatch` skill carries the same number and must move with it. The
"respawn beats resume past ~300k" guidance is a *separate* decision (resume vs
fresh successor) and is not what this experiment measured — it should be
restated in terms of remaining-work size, not re-anchored to 120k without its
own measurement.

## V5.1 · 2026-08-21 · does a `ScheduleWakeup` prompt slash-expand? — **NO** (controller session, dstdns, live)

**Setup.** The dstdns controller (Fable, interactive, `/loop` dynamic mode) reached a clean boundary — P116 merged at `dstdns@68c2dd03`, gates green from main, no children in flight, memory brief written with the scoring rule — and armed `ScheduleWakeup(delaySeconds=60, prompt="/compact KEEP: (1) state — … DROP: …")` (~2.4k chars of retention text). Context at arm time ~150k.

**Observation.** 63 s later the prompt was delivered as a **plain user-role message whose text begins with the literal `/compact KEEP: …`**. No `compact_boundary` was written, no summary was produced, the session's context was unchanged, and the model was invoked normally on that message. The one slash form that *does* re-enter on a wakeup is `/loop <input>`, because the `loop` skill instructs the model to pass it back and the harness re-loads the skill text for it — i.e. the model interprets it, not the harness. A built-in local command (`/compact`, `/context`) is executed only when typed by the user at the prompt.

**Consequence for `design-controller-checkpoint-reset.md`.** Architecture **A (interactive self-compact, no helper) is dead**: a session cannot compact itself from a scheduled prompt, and `PreCompact` cannot inject the retention text (V5.0). Remaining order: **A2** (an external watcher — tmux `send-keys "/compact <text>"` gated on the session being idle; the retention text is the one the controller already writes to its memory brief) before **B** (headless controller under a helper loop, B46 `run-loop`). The controller keeps its present discipline meanwhile: stop the loop at a clean boundary past ~350k and hand the operator the `/compact` line.

**Cost.** One 60 s wakeup, one ordinary turn, no compaction (~0).

## V3/V4 · 2026-08-20 · pattern (b) snapshot chain, end-to-end — SYNTHETIC scenario, haiku only

Runs the two adoption-gate rows of `design-context-lifecycle.md` §5: **V3** (3-iteration
chain: fork → work → iteration-summary → re-fork) and **V4** (parallel implementer +
reviewer forks off one mid-chain snapshot), plus the one **CONTROL** the chain exists to
beat (resume the working transcript instead of the summary-minted snapshot).

**Why synthetic.** Operator rule: A/B and chain experiments never run on real dstdns work —
a chain experiment must be free to re-run an iteration, and a real package's gate is not a
controlled variable. Scenario, harness and all artifacts live in a throwaway git repo
outside both repos (`…/scratchpad/v3-chain/`, `git init`); nothing here touched dstdns or
vbpub source.

**Model discipline.** Every call is `--model haiku` (`claude-haiku-4-5-20251001`), no
`--effort` flag, identical toolset, `--safe-mode` (no CLAUDE.md / skills / hooks / MCP in
the prefix) and `--exclude-dynamic-system-prompt-sections` — the four L24 prefix invariants,
held flat across all 19 calls. CLI build 2.1.238. No flag was missing and `--fork-session`
behaved correctly headlessly, so there is no BLOCKED row.

### Scenario

A `shop` package: 17 Python files / 1,007 lines + README + `pytest.ini`, no third-party
deps. Three sequential work items of similar size, each 3–4 files, each with a pre-written
test file that FAILS at the baseline commit and must go green:

| item | change | files | dependency on earlier items |
|---|---|---|---|
| WI-1 | migrate builtin exceptions onto the `shop.errors` hierarchy | `validation.py`, `inventory.py`, `orders.py` | — |
| WI-2 | add `utils.round_cents` (Decimal `ROUND_HALF_UP`), route pricing/discounts/tax through it | `utils.py`, `pricing.py`, `discounts.py`, `tax.py` | — |
| WI-3 | `models.OrderSummary` + `Order.totals()` + `shipping.estimate_for_order` + `orders.finalize_order` + `reports.summarize_orders` | `models.py`, `shipping.py`, `orders.py`, `reports.py` | needs WI-1's `OrderError` **and** WI-2's `round_cents` — so the chain must actually carry them |

Gate per item: plain `python3 -m pytest …` inside the scratch repo (no dstdns gate).
Regression floor `tests/test_base.py` must stay green at every commit.

**Orientation payload** is the E-002 model-free pack: verbatim concatenation of every
tracked file, built by script at zero tokens — `notes/orientation-pack.md`, 34,030 B =
**16,819 billed tokens** (2.02 B/tok, consistent with E-002's "bytes÷4 undercounts code").

### Protocol (reproducible)

```bash
# invariants held on EVERY call
COMMON=(--model haiku --output-format json
        --exclude-dynamic-system-prompt-sections --safe-mode --dangerously-skip-permissions)

# S0 — frozen orientation snapshot: read the pack in ONE call, answer "ORIENTED", stop.
claude -p "${COMMON[@]}" --session-id "$S0" "$(cat prompts/orientation.txt)"

# per iteration i:
claude -p "${COMMON[@]}" --resume "$S_{i-1}" --fork-session "$(cat prompts/wi$i.txt)"  # -> W_i, works+commits
claude -p "${COMMON[@]}" --resume "$W_i"                    "$(cat prompts/summary.txt)" # -> notes/summary-i.md
cat prompts/mint.txt notes/summary-$i.md > runs/mint$i.prompt
claude -p "${COMMON[@]}" --resume "$S_{i-1}" --fork-session "$(cat runs/mint$i.prompt)"  # -> S_i, replies ACK
# W_i is then abandoned: never resumed again.
```

`prompts/summary.txt` is the self-compaction contract: ≤45 lines, sections **DONE / SEAMS /
GATE / NEXT**, explicitly *"an INDEX, not an archive — the durable state is the git history
and the files, so an omission costs the next iteration a re-read, never a loss"*, and
*"write nothing the next work item cannot use"*. `prompts/mint.txt` frames the summary as
fact superseding the pack and demands a bare `ACK` with no tool use.

Usage is read only from the JSON result (`jq` on `usage` / per-turn `message.usage`); no
transcript JSONL was ever loaded into a context.

### Chain topology (billed context at freeze)

| snapshot | minted from | summary injected | snapshot size (tok) | Δ vs parent |
|---|---|---|---|---|
| S0 | `--session-id`, pack read | — | 35,818 | — (18,999 system+tools + 16,819 pack) |
| S1 | fork S0 | `summary-1.md`, 1,402 B | 36,684 | **+866** |
| S2 | fork S1 | `summary-2.md`, 1,601 B | 37,509 | **+825** |
| S3 | fork S2 | `summary-3.md`, 1,251 B | 38,234 | **+725** |

Working transcripts at the moment they were abandoned: **W1 53,035 · W2 50,213 · W3 51,988**
tokens. The chain grows ~800 tok/iteration; the thing it refuses to carry is ~50k each time.

### Per-call usage (all `claude-haiku-4-5`)

`first_cc` / `first_cr` = the fork's **first turn** — the only number the V3/V4 oracle is
about. `last_ctx` = billed context on the final turn (= session size at exit).

| call | role | turns | wall s | in | cc | cr | out | first_cc | first_cr | last_ctx |
|---|---|---|---|---|---|---|---|---|---|---|
| `s0-orientation` | mint S0 | 2 | 6 | 18 | 16,811 | 41,045 | 462 | 3,047 | 18,999 | 35,818 |
| `w1-work` | V3 iter 1 (fork S0) | 23 | 86 | 186 | 14,338 | 1,003,708 | 8,525 | **776** | 35,810 | 50,156 |
| `w1-summary` | self-compact W1 | 4 | 18 | 34 | 34,028 | 174,534 | 1,565 | 31,745 | 18,999 | 53,035 |
| `s1-mint` | mint S1 | 1 | 2 | 10 | 17,675 | 18,999 | 168 | 17,675 | 18,999 | 36,684 |
| `w2-work` | V3 iter 2 (fork S1) | 20 | 38 | 66 | 9,946 | 337,366 | 4,903 | **641** | 36,674 | 46,628 |
| `ctl-w2-naive` | **CONTROL** (fork W1) | 15 | 43 | 122 | 42,101 | 828,192 | 3,389 | **34,662** | 18,999 | 61,108 |
| `w2-summary` | self-compact W2 | 5 | 35 | 42 | 31,206 | 213,688 | 2,181 | 28,096 | 18,999 | 50,213 |
| `s2-mint-fix` | mint S2 | 1 | 2 | 10 | 18,500 | 18,999 | 167 | 18,500 | 18,999 | 37,509 |
| `v4-impl-wi3` | V4 implementer (fork S2) | 16 | 57 | 106 | 28,858 | 550,732 | 5,400 | 19,499 | 18,999 | 47,865 |
| `v4-reviewer` | V4 reviewer (fork S2) | 3 | 31 | 26 | 21,118 | 95,369 | 2,691 | 19,049 | 18,999 | 40,125 |
| `probeA-seq-fork-s2` | cache probe | 1 | 1 | 10 | 18,747 | 18,999 | 48 | 18,747 | 18,999 | 37,756 |
| `probeB-seq-fork-s1` | cache probe | 1 | 1 | 10 | 17,948 | 18,999 | 50 | 17,948 | 18,999 | 36,957 |
| `probeC-refork-s2-immediate` | cache probe | 1 | 1 | 10 | **0** | 37,746 | 55 | **0** | 37,746 | 37,756 |
| `v4b-par-fork-1` | V4 re-run, warm | 1 | 1 | 10 | **0** | 37,746 | 46 | **0** | 37,746 | 37,756 |
| `v4b-par-fork-2` | V4 re-run, warm | 1 | 1 | 10 | **0** | 37,746 | 48 | **0** | 37,746 | 37,756 |
| `w3-summary` | self-compact W3 | 5 | 27 | 42 | 32,981 | 219,060 | 2,597 | 29,384 | 18,999 | 51,988 |
| `s3-mint` | mint S3 | 1 | 2 | 10 | 19,225 | 18,999 | 154 | 19,225 | 18,999 | 38,234 |
| `warm-w-fork-s2` | controlled probe | 1 | 3 | 10 | 18,750 | 18,999 | 95 | 18,750 | 18,999 | 37,759 |
| `clean-par-y` | controlled probe, parallel | 1 | 3 | 10 | 18,750 | 18,999 | 72 | 18,750 | 18,999 | 37,759 |
| `clean-par-z` | controlled probe, parallel | 1 | 3 | 10 | 18,750 | 18,999 | 69 | 18,750 | 18,999 | 37,759 |

(`s2-mint` — a discarded first attempt that wrongly re-injected `summary-1` alongside
`summary-2` — and the initial `PROBE-OK` smoke call are in the raw log but not the analysis.
**22 `claude -p` calls total**, budget was 25.)

### V3 — verdict **PASS**

*Oracle a: per-iteration `cache_creation` ≈ summary size (warm) or ≈ snapshot size (cold),
never ≈ transcript size.*

| iteration | fork of | first-turn `cache_creation` | vs snapshot (36–38k) | vs abandoned transcript (~50k) |
|---|---|---|---|---|
| 1 | S0 (warm) | **776** | 2 % | 1.5 % |
| 2 | S1 (warm) | **641** | 1.7 % | 1.3 % |
| 3 | S2 (cold) | **19,499** | 52 % | 39 % |

Cold worst case is bounded by the snapshot body (16,819 tok pack + ~2k of summaries), and
never approaches a transcript. **Refinement to the oracle's wording:** in the *warm* case
creation is not "≈ summary size" but ≈ **the new work prompt only** (641–776 tok) — the
summary's cost is paid once, at mint, and shows up as the permanent +725…+866 tok of
snapshot growth, not per fork. The design's cost model is right; its warm-case constant is
smaller than predicted.

*Oracle b: the final work product is correct.* `python3 -m pytest -q` at the tip
(`2bb6339`): **30 passed, 0 failed** across all four test files. Each iteration also passed
its own gate before committing (18, 23, 30 passed). WI-3 correctly used both `OrderError`
(WI-1) and `round_cents` (WI-2) — i.e. the chain really did carry the two earlier items'
contracts.

*Side oracle, unplanned but decisive:* **zero pack re-reads.** `grep -c orientation-pack` is
0 in all four worker sessions — no fork ever spent a turn re-orienting. The snapshot is
doing the job the raw transcript would otherwise be doing.

### CONTROL — chain vs. naive resume (the cost the chain avoids)

Both ran within ~1 minute of each other, same work item (WI-2), same prompt body, the naive
one operating on a copy of the repo at the post-WI-1 commit so both started from identical
code. Both succeeded (`23 passed`).

| metric | chain (`w2-work`, fork of S1) | naive (`ctl-w2-naive`, fork of W1) | ratio |
|---|---|---|---|
| first-turn `cache_creation` | **641** | **34,662** | **54.1×** |
| first-turn prefix (in+cc+cr) | 37,325 | 53,671 | 1.44× |
| whole call, billed tokens (in+cc+cr) | 347,378 | 870,415 | **2.51×** |
| assistant turns | 35 | 36 | 1.03× |
| mean billed context per turn | 42,681 | 58,017 | 1.36× |
| context at exit | 46,628 | 61,108 | 1.31× |

The turn counts are within 3 % of each other, so the 2.51× is prefix weight, not extra work.
Read the ratios as a family: 1.44× more prefix on turn one compounds into 2.51× over a
20-turn iteration, and the gap widens with every further iteration because the naive branch
carries iteration 1's transcript forever while the chain carries an 825-token summary.

### V4 — verdict **SPLIT: oracle (a) FAIL, oracle (b) PASS**

*Oracle a: both parallel forks show pure reuse (`cache_creation` ≈ 0) within TTL.* **FAIL.**
The real run — implementer and reviewer launched concurrently 16 s after S2 was minted —
each paid `cc ≈ 19,000` with `cr = 18,999`: the system+tools block hit, the snapshot body
did not. A controlled re-test (below) reproduced the miss and could not produce a genuine
hit on S2 at all.

> **Retraction, same run.** An intermediate re-run (`probeC`, `v4b-par-fork-1/2`) *did*
> measure `cache_creation = 0`, `cache_read = 37,746` on two simultaneous forks and briefly
> looked like a PASS. It was an artifact: those three calls reused `runs/probeA.txt`, so
> each was a **byte-identical replay of `probeA`'s entire request**, not a fork with new
> work. The tell is in the number — 37,746 + 10 input = 37,756 = `probeA`'s *full* context
> including its trailing user message, whereas a genuine fork can only read up to the
> *parent's* last message. Recorded here rather than deleted, because it is exactly the
> false-green an A/B on cache numbers invites: **a cache probe must vary the trailing
> message, or it measures request replay.**

Controlled re-test — one warming fork, then two concurrent forks, all three off S2 with
**distinct** trailing prompts, all within ~5 s of each other:

| call | first-turn `cc` | first-turn `cr` |
|---|---|---|
| `warm-w-fork-s2` | 18,750 | 18,999 |
| `clean-par-y` (parallel) | 18,750 | 18,999 |
| `clean-par-z` (parallel) | 18,750 | 18,999 |

Every fork paid the snapshot body once. **Parallel fan-out off a snapshot must be budgeted
as N × snapshot-body creation, not N × 0.** The "warm the cache with a throwaway fork first"
recipe that the artifact suggested does **not** work and is not recommended.

*Oracle b: reviewer independence.* **PASS.** The implementer's prompt carried a token
(`V4IMPL-Q7ZR3X`) it had to echo in its reply and never write to disk. Result: **1**
occurrence in the implementer's session JSON, **0** in the reviewer's, **0** anywhere in the
working tree, **0** in the git history. The reviewer, forked from the same S2, reached its
own verdict (`ACCEPT`, with a correct *unprompted* warning that `shipping.shipping_cost`
still uses banker's `round_money` and will mix with `round_cents` in WI-3) in **2 Bash
calls** (`git log`, `git show`) and 3 turns. Shared grounding, zero cross-contamination —
the reusable-snapshot half of §3's "snapshots are reusable and parallel-friendly" holds even
though the free-cache half did not.

### When the fork cache *did* hit — and the arithmetic that identifies the block

Two of the three chain links reused the snapshot body exactly, and the numbers are
unambiguous about what was reused:

| fork | parent's write | fork's `cr` | check |
|---|---|---|---|
| `w1-work` ← S0 (Δt 8 s) | `s0-orientation` cc 16,811 | 35,810 | 18,999 + 16,811 = **35,810** ✓ |
| `w2-work` ← S1 (Δt 25 s) | `s1-mint` cc 17,675 | 36,674 | 18,999 + 17,675 = **36,674** ✓ |
| `v4-impl` / `v4-reviewer` ← S2 (Δt 16 s) | `s2-mint-fix` cc 18,500 | 18,999 | 18,999 + 18,500 = 37,499 ✗ **missed** |

So the mechanism is real and exact — a fork reads precisely the block its parent's last
request wrote, system+tools plus body — but it was **not reproducible**: S2 and S3 never
served their body to any fork, at Δt from 16 s to 13 min, including immediately after a
fresh write, while S0 and S1 served theirs at Δt 8 s and 25 s. Every `cache_creation` in all
22 calls was reported in the **`ephemeral_1h`** bucket, so the advertised TTL explains
nothing here. The 18,999-token system+tools block hit unconditionally in all 22 calls; only
the conversation body was unreliable.

We could not isolate the cause inside this experiment's budget, and it is not worth
attributing to the CLI: one host, one account, one 10-minute window, shared cache pressure.
The operational conclusion does not depend on the cause:

1. **Budget the chain on bounded context, never on warm cache.** The unconditional,
   always-present win is that a fork's prefix is the snapshot (37k, growing ~800 tok per
   iteration) instead of the transcript (54k after one iteration, and unbounded after
   several). The cache is a bonus you may not get.
2. **Cold worst case is still bounded by the snapshot**, which is the whole point: 18.5–19.5k
   creation, ~37 % of the transcript the chain refused to carry, and it does not grow with
   the work done.
3. **Sequence fan-out immediately after minting anyway** — it costs nothing to try, and when
   it lands (as it did twice here) the fork's marginal creation drops to 641–776 tokens.
4. Any future cache A/B **must vary the trailing message** (see the retraction above).

### Caveats

- Synthetic, small (1,007 lines) and haiku-only. The token *ratios* transfer; the absolute
  sizes do not, and a 16.8k pack is ~8× smaller than a real dstdns orientation pack (E-002:
  42k curated), which makes cold-fork creation proportionally worse there, not better.
- Iterations were 15–23 turns. A real implementer is 300+ turns, where the naive branch's
  1.36× per-turn premium compounds much harder than the 2.51× measured here.
- The control ran once, by budget rule. Its first-turn numbers are exact; its whole-call
  number carries the noise of one agent's turn count (35 vs 36 — small, but n=1).
- `s2-mint` shows the one authoring mistake worth naming: the mint prompt must carry **only
  the current iteration's summary**. Re-injecting an earlier one duplicates content the
  parent snapshot already holds and inflates the chain. The corrected call is `s2-mint-fix`.
- The V4 oracle-(a) FAIL is a **negative result about the prompt cache on this host on this
  afternoon**, not about the snapshot-chain mechanism, which V3 shows working. Re-measure
  before designing anything (B46 `advance-chain`, nyxloomd fan-out) around free forks.
- Summary quality was not adversarially graded here (that is V5's job). The evidence that
  the summaries were sufficient is indirect but strong: zero pack re-reads and WI-3 using
  both predecessors' new APIs without being told them again.

### Totals

22 `claude -p` calls, **all `claude-haiku-4-5-20251001`**, no other model invoked:
input **772** · cache_creation **402,422** · cache_read **3,766,057** · output **32,982** ·
**$1.35**. (Of that, ~$0.09 is the cache-behaviour probing that produced — and then
retracted — the V4 oracle-(a) result.)

Artifacts (throwaway, outside both repos):
`…/scratchpad/v3-chain/` — `prompts/` (the seven prompt files), `runs/*.json` (raw results),
`runs/usage.tsv`, `runs/chain.env` (the snapshot chain S0→S3 + W1→W3), `notes/summary-{1,2,3}.md`,
`notes/orientation-pack.md`, `lib.sh` (the `call` wrapper that enforces the four invariants).

## V1 addendum — first live checkpoint (P113 code reviewer, 2026-08-20)

**Setup.** V1 (design doc §5): "(a) full cycle on a real worker: threshold → checkpoint →
controller compacts with the agent's own prompt → resume → next work item." First live
attempt, run mid-review against the P113 code reviewer — an **Agent-tool subagent**
(`acf84a863aaed19c8`), not a top-level CLI session — at the E-008 ~120k arm point, phase
boundary = the reviewer's own blind-phase/reconcile-phase split.

**Datum** (`scratchpad/v1-live-attempt-p113-reviewer.md`, quoted in full — it is small):
> Checkpoint taken at end of blind phase: ~112 assistant turns, last call cache_read=156,694 /
> cache_creation=2,967 / output=2,820 (>120k arm point; phase boundary = reviewer's coherent
> boundary per E-008). Agent wrote retention prompt (401 words) + standalone scratch findings
> file as instructed. `claude -p --resume acf84a863aaed19c8 --model opus --output-format json
> "/compact <prompt>"` → exit 1 in 1.9s: "--resume requires a valid session ID or session
> title when used with --print ... not a UUID and does not match any session title." ⇒
> Agent-tool subagents are NOT directly CLI-resumable; pattern (a) needs either the probe's
> JSONL→UUID-session transformation or a top-level CLI child (`claude -p --session-id`) as the
> worker. Fallback executed: SendMessage "PHASE 2" (in-place resume, same mechanism as
> P110–P112). Measure phase-2 per-call cache_read (expect ~157k+ per call) from the JSONL
> after completion → the cost the compaction would have removed.

**Measured** (`jsonl-metrics.py simulate`, pinning the checkpoint at the nearest call to the
datum's numbers — 131 calls total in the frozen transcript):

- `simulate --checkpoints 85` lands on **call 111** (85% of 131 calls), `ckpt_context =
  159,663`. The datum's `cache_read 156,694 + cache_creation 2,967 = 159,661`, within 2 tokens
  of the tool's context figure — this pins call 111 as the actual checkpoint call (the tool
  has no fixed-index checkpoint flag, so the nearest-percentage bucket is the closest
  available match; the 2-token gap is the call's small `input` component).
- **Phase 2 = calls 112–131, 20 calls** (not the "9" the dstdns ledger self-reports — see
  discrepancy note below), holding in a **158k–188k context band** the entire way (curve's
  final context = 187,638) — an ~18% climb over 20 calls, far flatter than phase 1's climb
  from 41k→160k over 111 calls. No subcommand exposes a raw per-call `cache_read` column
  without dumping transcript content (forbidden by this task), so per-call context is used as
  the closest measurable proxy: at the transcript's overall 0.944 cache-hit ratio, every
  phase-2 call re-paid roughly **156k–186k tokens of prior context as cache_read**, call after
  call, for 20 consecutive calls.
- Modeled compacted-resume at the pinned checkpoint (`simulate --checkpoints 85`, three brief
  sizes):

  | brief size | actual (real, uncompacted) run cost | modeled restart cost | savings |
  |---|---:|---:|---:|
  | 25k | 2,827,420.7 | 2,037,302.1 | 27.94% |
  | 50k | 2,827,420.7 | 2,118,552.1 | 25.07% |
  | 100k | 2,827,420.7 | 2,281,052.1 | 19.32% |

  Real phase 2 (as actually run, in-place resume, no compaction) cost **~790k more
  normalized-cost units** than a modeled compact-and-resume at the same call would have, under
  the 25k-brief assumption — 27.94% of the whole run's cost, consistent with E-006/E-007's
  finding that checkpointing pays for itself even this late (85% through a run).

**Mechanism finding, stated plainly (per the task instruction).** Agent-tool subagent ids
(`acf84a863aaed19c8`) are **not** CLI session UUIDs, so `claude -p --resume <sid> "/compact
..."` cannot target one directly — the CLI rejected it outright. Pattern (a) as designed
works only against a real CLI session id. Making it work for a subagent needs **either** the
mechanism probe's JSONL→UUID-session transformation **or** running the worker as a top-level
CLI child (`claude -p --session-id ...`) instead of an Agent-tool subagent — **which of the
two is correct is decided by the separate, pending mechanism probe, not here.** The fallback
actually executed was the interim SendMessage-based in-place resume (the same mechanism
P110–P112 used), which is what the measurements above are computed from — this is a
measurement of the *fallback's* cost, not of pattern (a) succeeding.

**Discrepancy worth recording.** dstdns ledger `D-140` self-reports "phase 2 cost 9 calls on a
~157k+ cached prefix" (`dstdns@c8b05a5e`); the measured transcript shows **20** assistant
calls carrying a `usage` block between the checkpoint (call 111) and the final call (131). The
"9" and the measured "20" do not reconcile from the artifacts available here. A plausible
(unverified) read: the self-report's "calls" meant higher-level conversational turns, while
`jsonl-metrics` counts every assistant message carrying a `usage` block, and some turns can
span more than one such message — but this is speculation, not a finding, and should not be
treated as reconciled.

### V1 addendum 2 — mechanism probe result (2026-08-20, controller-run after the probe agent stalled)

Question: can the controller compact+resume an **Agent-tool subagent** headlessly (pattern a)?
Subject: completed subagent `a48350cc76449f600` (P113 carve reviewer), transcript
`~/.claude/projects/<proj>/<session>/subagents/agent-<id>.jsonl` (240 lines, `isSidechain:true`,
`sessionId` = the PARENT session's UUID, plus an `agentId` field).

| attempt | command | result |
|---|---|---|
| 1 | `claude -p --resume a48350cc76449f600 …` | exit 1 — "not a UUID and does not match any session title" |
| 2 | copy → `<projects>/<new-uuid>.jsonl` (symlink), resume `<new-uuid>` | exit 1 — "No conversation found with session ID" |
| 3 | same, with every line's `sessionId` rewritten to `<new-uuid>` via jq | exit 1 — "No conversation found" (re-run by the controller with `timeout -k 5 240 … < /dev/null`; the probe agent's own attempt hung the harness Bash call and never returned — the agent was stopped) |

**Conclusion:** `--resume` resolves sessions through an index the raw JSONL does not populate
(the `isSidechain`/`agentId` shape, a missing first-line session record, or a sessions index
elsewhere — not investigated further tonight). Therefore **pattern (a) is NOT available for
Agent-tool subagents by file transformation**; it IS available for **CLI-child workers** started
with `claude -p --session-id <uuid>` (V3/V4 above ran 22 such sessions with `--resume` and
`--fork-session` behaving correctly headlessly). Operational consequence: a worker that should
checkpoint→compact→resume must be launched as a CLI child (E-001/B1 style), not via the Agent
tool; Agent-tool subagents keep the successor-brief respawn mechanism (E-007). The P113 reviewer
(V1 addendum 1) therefore stands as the baseline datum, not a compaction datum.
Side effect to watch: a symlinked fake session in the projects dir shows up in the operator's
`/resume` list — removed after the probe.

### V1 addendum 3 — FIRST LIVE compact+resume DATUM on a CLI-child implementer (dstdns P116, 2026-08-21)

Subject: dstdns P116 `landscape-plane1` implementer, run as `claude -p --session-id 298cee08-… --model opus
--effort xhigh --dangerously-skip-permissions --output-format json` from the controller session (the
pattern-(a) path V1 addendum 2 said was required). Protocol in the dispatch prompt: ARM ~120k/~60 calls, CUT
at a green boundary, write `reports/dstdns-P116-BRIEF.md` (715 words) + a self-authored
`reports/dstdns-P116-COMPACT.md` (464 words), commit, exit with `CHECKPOINT <hash>`.

Measured (session JSONL `298cee08-…jsonl`, 155 assistant usages):
- Run 1 (fresh → checkpoint): 82 turns, 17 min, $9.79, 142 assistant usages; cache_read climbed
  15.9k → **234.6k** at the cut; the cut landed on a green boundary (feature commit `dstdns@27c87252`,
  1,682 lines, control gate recorded) — the E-008 rule held in practice.
- Compact step: `claude -p --resume <sid> "/compact <COMPACT.md>"` — **exit 0, 0 turns, 133 s**, compact
  boundary written into the session file. (Only stderr: the benign "no stdin data in 3s" warning — pass
  `< /dev/null`.)
- Run 3 (resume with "continue from the brief" + the controller's D-151 decisions, 1.1k words): first
  assistant usage **44.2k cache_creation + 15.9k cache_read (~60k)** vs 236.7k on the last pre-compact
  turn → **~4× context reduction**; the 15.9k cache_read is the fixed prefix (system prompt/tools), the
  44.2k is summary + resume prompt + first reads, all new creation (as V4(a) predicted — a resume with a
  distinct prompt re-pays the body).
- Cost shape: the compact itself is one summarisation call over 235k (not yet priced separately from
  run 3's envelope — TODO read `total_cost_usd` of run2 when the JSON carries it; the run2 envelope
  reported usage zeros).

Comparison points: E-007's successor-brief respawn for P110–P112 cost a fresh ~50–130k orientation per
successor; this compaction resumed at ~60k with ZERO re-orientation tool calls before productive work
(first tool call after resume was an Edit, not a Read — verify in the run-3 transcript at write-up time).
Open: (1) does the compacted agent re-derive facts the summary dropped (watch for re-reads of pack
sections); (2) second checkpoint on the same session — does a chained compact degrade; (3) price the
compact call. Controller-side procedure that worked: Monitor on the child's pid (a nohup'd CLI child does
not notify the harness), verdict from `jq 'last'` on the `--output-format json` array, usage from the
session JSONL, never the transcript.

### V1 addendum 4 — three CHAINED headless compactions on the same CLI-child implementer (dstdns P116, 2026-08-21, `dstdns@ff73f6ea`)

Follow-on to addendum 3, same subject and same session (`298cee08-5dd7-43ed-a060-2bd275f3562a`),
carried to completion. Where addendum 3 covered checkpoint 1 (run 1 → compact → run 3), this
addendum adds checkpoints 2 and 3 and the final DONE, so the datum is now "does a *chain* of
headless compactions on one CLI child hold up" rather than "does one compaction work."

**Per-run table** (`--output-format json`, `jq 'last'`; turns/duration/cost are per-run, not
cumulative — each `claude -p --resume <sid> …` call reports only its own turns):

| run | role | turns | wall | cost | cache_read (cumulative, session-lifetime) | peak context at cut (cache_read+cache_creation of last call) |
|---|---|---:|---:|---:|---:|---:|
| 1 | fresh → checkpoint 1 | 82 | 16.9 min | $9.79 | 11.5M | 234,585 + 2,074 = **236,659** |
| 3 | resume 1 → checkpoint 2 | 134 | 24.2 min | $14.83 | 21.1M | 242,995 + 2,393 = **245,388** |
| 5 | resume 2 → checkpoint 3 | 94 | 26.6 min | $12.65 | 15.7M | 246,167 + 6,356 = **252,523** |
| 7 | resume 3 → DONE | 174 | 46.1 min | $22.10 | 32.2M | 296,693 + 1,032 = **297,725** (final) |

(`cache_read` per run is the CLI's own cumulative-session counter, not new tokens paid in that
run — it grows because the whole prior transcript, chain-compacted or not, is still summed by
the wrapper's own accounting. The context-growth curve below is the metric that isolates each
run's own cost.)

Session-wide, measured directly from the JSONL with `jsonl-metrics.py curve` (not the child's
own §6 telemetry, which was written mid-run-7 at 766 calls — the transcript grew to 795 calls by
the time the DONE result landed a few turns later):

```
calls=795  wall_min=126.7  final_context=297,727  cache_hit_ratio=0.987
totals: cache_read=130,536,022  cache_creation=1,716,957  output=714,226
growth shape: tail-heavy (knee at call 350 = 44.0% of run, +61,622 tok jump)
```

**Peak context before each cut, and first-turn cost after each resume**, from the raw
per-message `usage` blocks around the three `compact_boundary` markers (lines 457, 1189, 1736 of
2691):

| cut | peak before cut (cache_read + cache_creation, last real call of that segment) | first real call after resume (cache_creation + cache_read) | reduction |
|---|---:|---:|---:|
| checkpoint 1 → compact 1 | 234,585 + 2,074 = 236,659 | 44,189 + 15,910 = **60,099** | **3.9×** |
| checkpoint 2 → compact 2 | 242,995 + 2,393 = 245,388 | 42,203 + 19,417 = **61,620** | **4.0×** |
| checkpoint 3 → compact 3 | 246,167 + 6,356 = 252,523 | 43,243 + 15,910 = **59,153** | **4.3×** |

The reduction ratio is stable across all three cuts (3.9×–4.3×) and so is the absolute
post-resume floor (~59–62k every time) — the chain shows no drift or degradation over three
consecutive compactions. The 15.9–19.4k `cache_read` component is the fixed system-prompt/tools
prefix; the 42–44k `cache_creation` component is the resume prompt + brief + first reads, all
paid fresh each time exactly as V4(a) predicted for a distinct-prompt fork/resume.

**The three compact calls** (`claude -p --resume <sid> "/compact <compactN.md>"`, all
`< /dev/null` per addendum 3's fix — the bare form printed a benign "no stdin data" warning on
the first call only):

| compact | exit | turns | wall | cost |
|---|---:|---:|---:|---:|
| 1 (`run2-compact.json`) | 0 | 0 | 133 s | $1.68 |
| 2 (`run4-compact.json`) | 0 | 0 | 177 s | $1.85 |
| 3 (`run6-compact.json`) | 0 | 0 | 148 s | $1.85 |

All three landed in the 130–180 s band the task memo predicted, all `is_error:false`, all
recorded a `compact_boundary` system line in the JSONL. Compact cost is essentially flat
(~$1.7–1.9) regardless of the summarised segment's own size (82–174 turns) — consistent with
compaction cost being dominated by one summarisation call over the pre-cut context rather than
by the segment's turn count.

**Session total**: 4 work runs + 3 compacts = 484 work turns, **$64.75** ($9.79+$14.83+$12.65+
$22.10 work, $1.68+$1.85+$1.85 compact), ~127 wall-minutes, ending DONE at `dstdns@ff73f6ea`.

**Comparison to the successor-brief respawn pattern (P117, same day, qualitative only — no
comparable per-run JSON was captured for P117).** P117's `retired-legacy-move` implementer ran
as an Agent-tool subagent (pattern (a) unavailable per addendum 2) and checkpointed **once**, at
406 calls / ~445k tokens, then was **respawned as a fresh successor** seeded with its brief
(dstdns memory, `dstdns-p106-carve-review-inflight.md` 2026-08-21 ~04:50Z entry) rather than
compacted in place. P116 never let context exceed ~253k before cutting, chained three
compactions, and stayed on one session id throughout. Not head-to-head (different packages,
sizes, and P117 lacks a per-call cost breakdown), but the contrast holds: P117's single late
checkpoint (445k) is 1.8× P116's highest pre-cut peak (253k); P116 is a cheaper way to get the
multi-checkpoint benefit E-007 already favors, without the fresh ~50–130k re-orientation a
successor respawn pays per hop.

**What the summaries lost, and did the retention prompts improve — from the child's own §6
telemetry** (`nyxloom-trove/reports/dstdns-P116-REPORT.md`, quoted):

> **What the summary lost: nothing load-bearing, once.** Each brief named the seams by
> `file:line` without quoting them, which is the deliberate trade — the successor pays a
> handful of targeted re-reads instead of carrying kilobytes of source. Measured cost of resume
> 3: **6 orientation calls**… before the first productive action.
>
> **What it did lose — and this is the honest finding of this section — is skepticism about its
> own earlier claims.** A summary presents prior conclusions as settled fact. Commit 3's LOG
> said the O6 residue sweep was EMPTY; that sentence survived compaction 3 into my working
> belief unchallenged, and it was wrong (§ O6)… **a claim carried across a compaction is a claim
> that has not been re-measured**, and every oracle sentence in the final commit was re-run
> against the final tree rather than copied forward.

The three self-authored prompts (`compact1.md` 464 words, `compact2.md` 598 words, `compact3.md`
567 words) kept the same skeleton every time (identity/worktree/branch/tip, KEEP/DROP, next
action) and grew modestly as the accumulated LOG/oracle surface grew (compact2 added
`config_endpoints.py` routes and the config-plane test harness; compact3 added the O9 clause and
GUIDE §3) — no sign of prompt bloat or degradation across the chain, and the resume-cost table
above (59–62k, flat) confirms it operationally: a third chained compaction cost no more to
resume from than the first.

**Operational recipe, unchanged from addendum 3 and reconfirmed three times:** launch with
`nohup claude -p --session-id <uuid> --model opus --effort xhigh --dangerously-skip-permissions
--output-format json > run.json 2> run.err &`, monitor the pid (a nohup'd child does not notify
the harness); require the agent's first output line at checkpoint to be a bare verdict token
(`CHECKPOINT <hash>` / `DONE <hash>` / `BLOCKED …`), read as a separate step; on `CHECKPOINT`,
run the compact with the agent's own `reports/*-COMPACT.md` as the `/compact` argument and
`< /dev/null` piped in (133–177 s, three for three); resume with a short controller prompt
("continue from the brief" + any new decisions) via the same `--resume <sid>`. Read turn/cost/
usage from the run's own JSON array's last element, never `TaskOutput` or a raw transcript read.

**Open for V5.** Can the CONTROLLER's own top-level session run this same loop on itself — a
self-authored compact prompt written at its own checkpoint, executed by an external helper
process that calls `claude -p --resume <controller-sid> "/compact …"` and then hands control
back — rather than the controller manually invoking `/compact` and re-typing a resume prompt
each time? The mechanism this addendum validates (self-authored prompt, headless `/compact`,
`--resume` back into the same session id) is identical in shape to the controller's own
interactive `/compact`; the open question is only whether an *external* trigger (a wakeup, a
watchdog, or a helper script watching the controller's own context size) can drive it instead of
the operator, which would turn "Checkpoint hand-back" (CLAUDE.md) from an operator-triggered
manual step into the same loop this addendum ran on a worker. Not designed here — B46 territory.

### V1 addendum 5 — the compact call's cost tracks the checkpoint→resume GAP against the 1h cache TTL, not the mechanism (dstdns P118 + P119, 2026-08-21)

A cross-session hand-over produced an unplanned but clean A/B pair: two CLI-child implementers,
both checkpointed under the identical V1 protocol, resumed by the same controller turn but with
very different elapsed time since their `CHECKPOINT` fired.

- **P118 `config-plane-ui`, checkpoint 2 → compact (run4):** the CHECKPOINT was written by the
  *outgoing* Fable controller at hand-over (~15:30Z per the hand-over memory entry); the
  successor Sonnet controller did not act on it until ~20:15Z — a **~4h45m gap**, well past the
  1h cache TTL CLAUDE.md's "Cache-warmth heartbeat" section assumes. Compact call:
  `cacheCreationInputTokens: 273,805`, `cacheReadInputTokens: 15,903` — a **17:1 create:read**
  ratio (almost nothing hit cache), cost **$2.14**.
- **P119 `config-stats-exporter`, checkpoint 1 → compact (run2-compact):** dispatched and
  checkpointed by *this same controller turn*, ~10–20 minutes before the compact call — well
  inside the TTL. Compact call: `cacheCreationInputTokens: 7,820`, `cacheReadInputTokens:
  247,789` — a **32:1 read:create** ratio (the mirror image), cost **$0.54**.

Same protocol, same rough segment size (P118 run5's prior segment was 83 turns/$9.56; P119's was
92 turns/$11.20 — P119's segment was if anything *larger*), same model (`claude-opus-5` in both
— note the CLI's `canonicalModel` field, not the `opus` alias, is what actually ran), **~4×
cost difference driven entirely by cache warmth.** This is a direct, mechanistic confirmation of
the cache-warmth-heartbeat premise (1h TTL from the last request) rather than an inference from
timing alone: the compact call's own `cacheCreationInputTokens` **is** the dollar cost of a cold
cache, isolated from everything else, because a compact call's actual output (a few hundred
words) is nearly constant regardless of segment size (addendum 4's own compacts: $1.68/$1.85/
$1.85 across 82–174-turn segments) — so the delta between $2.14 and $0.54 is legible as almost
pure cache-temperature cost, not work-size cost.

**Correcting a first-pass misread, worth recording as a methodology note.** The first extraction
pass looked at P118 run5's *aggregate* `modelUsage.cacheCreationInputTokens` across its whole
83-turn segment (194,864) and read it as "the resume paid 195k to re-establish context" — which
would have been a bad sign (far above P116's ~59–62k post-resume floor). That number is the
WRONG metric: it is the sum of *all* new-content cache-writes across 83 turns of genuinely new
work (new file reads, new edits), not the entry cost. The right metric, matching addendum 4's own
methodology exactly, is the **first assistant turn's own usage block**: `cache_creation_input_
tokens: 35,711` + `cache_read_input_tokens: 15,903` = **51,614** — comparable to, and slightly
*better* than, P116's three-checkpoint floor of 59–62k. So the compaction mechanism's entry cost
was fine even in the cold-cache case; it was the **compact call itself**, not the subsequent
resume, that paid the cold-cache tax. (P119's equivalent first-turn number is pending — run3 was
still in flight at write time; add it here when it lands, same extraction: `d[1]['message']
['usage']` from the run's own `--output-format json` array, not the aggregate `modelUsage`
block, which is only useful for whole-run cost accounting.)

**Did anything get evicted that shouldn't have been? No clear evidence, and one positive
counter-signal.** P118 run5, resuming from a compacted summary of a 167-turn segment, still
correctly: cited the exact prior decision it needed to not re-litigate (`D-157 DA-1`) when
explaining a subtle bug it caught (`RequireRole`'s `fallback={<></>}` vs `null` — a truthiness
inversion that would have silently broken an access-control invariant); ran a novel 90-line
offline probe against the real router library to settle a question the brief had marked
UNVERIFIED, rather than either trusting the brief's uncertainty or re-deriving from scratch; and
produced a well-evidenced, correctly-scoped BLOCKED call (verified independently by the
controller against the live guard file before acting on it — see D-165) rather than a vague or
wrong one. None of that is possible from a summary that dropped load-bearing facts. The
compact-vs-eviction risk V1 addendum 4 already named ("a claim carried across a compaction is a
claim that has not been re-measured") is real but appears to be handled by *design*, not by
accident: both COMPACT.md files and both resume prompts explicitly instruct re-verification of
UNVERIFIED-tagged claims rather than silent carry-forward, and the elevated aggregate
cache-creation numbers this addendum initially misread are largely the cost of that instructed
re-reading, not wasted re-derivation of things the summary should have kept.

**Actionable framing for the chained-checkpoint strategy.** The dominant lever this addendum
surfaces is *controller latency on a CHECKPOINT notification*, not compaction quality — a
CHECKPOINT that sits unacted-on past the 1h TTL (exactly what happened across the Fable→Sonnet
controller hand-over) forces its compact call to eat a full cold-cache reconstruction, while one
acted on promptly costs a fraction of that for identical work. This argues for treating "act on
a CHECKPOINT notification within the TTL" as a first-class scheduling priority for any autonomous
or semi-autonomous controller loop (dynamic `/loop` wakeups, a future B46 helper), on par with or
above dispatching new work — a CHECKPOINT sitting in the queue is not neutral, it is actively
decaying. The corollary for a planned hand-over (operator swapping controllers, as here): where
schedulable, hand over at a boundary that is NOT mid-checkpoint, or accept and budget for the
one-time cold-resume tax the successor's first action will pay.

## V6 (proposed, not yet run) · fork-from-orientation-checkpoint + delta, as a genuine third lever distinct from V1 compact and V3/V4 snapshot-chain

Surfaced 2026-08-21 in an operator discussion during the dstdns config wave, refining V3/V4's
"snapshot-minted fork always pays cold cache_creation" finding into an operationally useful
distinction the earlier addenda didn't separate cleanly: **cache warmth and context-window size
are two different currencies, and the three known levers spend them differently.**

| lever | cache cost on reuse | context-window footprint after reuse |
|---|---|---|
| grow-in-place, no compaction | cheap (warm, same session) | full (carries everything) |
| V1 compact + resume | **cold** — synthesized summary text has never been sent as input before, so its first use is unconditionally `cache_creation` regardless of elapsed time (this is *why* V1 addendum 5's TTL-gap framing only explains variance in the compact CALL's own cost, not the state that results from it) | small (the whole point) |
| **V6 proposal: fork from a REAL earlier turn** (not a synthesized summary) + append a small iteration-summary/git-diff delta | cheap IF the forked-from turn's specific prefix is still cache-warm (V4's "real fork re-pays the snapshot body" finding was about a *synthesized* snapshot never having been cached in the first place — a genuine prior turn is a different case, because it WAS sent as real input once, by the original session's own next turn) | small IF the fork point is chosen early (e.g. right after orientation, before the bulk of iteration work accumulates) — genuinely smaller than a late-session compact's ~70k floor if the checkpoint itself was taken at ~30-40k |

The hypothesis this predicts: **forking from an early, real, still-warm checkpoint should beat
both alternatives simultaneously** — cache-cheap like grow-in-place, context-window-cheap like
compaction, provided (a) the checkpoint is a genuine turn boundary the ORIGINAL session actually
sent as a request (not a hand-assembled brief — V3/V4 already showed those are always cold), and
(b) it's forked from soon enough that its specific prefix bytes are still an addressable warm
cache entry. Condition (b) is the open question V1-V5 never isolated: Claude Code's harness slides
a bounded number of `cache_control` breakpoints forward as a transcript grows (see the CLAUDE.md
cross-repo layer's cache-warmth section), so an EARLY checkpoint may stop being *explicitly*
re-marked once the live session's own breakpoints move past it — even while the live session
keeps hitting fine on its own newer markers. Whether the underlying block-level cache still
serves a hit on that earlier, no-longer-explicitly-marked prefix is exactly what's unmeasured.

**Proposed design (haiku workers, synthetic scratch repo — same harness as V3/V4, so results are
directly comparable):**
1. Run a real orientation phase (read N files, build a mental model) as an actual multi-turn
   session — NOT a hand-assembled snapshot — and capture its session id at the point orientation
   completes (this is the candidate fork point). Record `total_context_tokens` at that point.
2. Let the SAME session continue for a further M turns of ordinary iteration work (simulating a
   real implementer), reaching some larger context size C.
3. At context size C, branch into three arms:
   - **Arm A (grow+compact):** run `/compact`, then dispatch one more real turn from the
     compacted state. Record cache_creation/cache_read on that first post-compact turn.
   - **Arm B (fork-from-late-point):** `--resume <session> --fork-session` from the CURRENT tip
     (context size C, not the orientation point), append a task turn. This is V3/V4's own
     scenario, replayed as the direct control.
   - **Arm C (fork-from-orientation-checkpoint):** `--resume <session> --fork-session` from the
     EARLY orientation-complete point (not the current tip), append a mechanically-generated
     delta (a short iteration-summary + `git diff` of what changed since orientation) plus the
     same task turn Arms A/B received.
4. For each arm, at varying Δt since the orientation point was reached (16s, 5min, 30min, near
   the 1h TTL boundary — matching V4's Δt sweep design) record: first-turn `cache_creation_input_
   tokens` / `cache_read_input_tokens`, resulting total context size, and whether the task turn's
   OUTPUT QUALITY holds (does Arm C's smaller context still let the agent correctly use facts
   from orientation that the delta didn't explicitly restate — the same kind of check V1 addendum
   5 did informally for compaction, but as a designed oracle here: plant a fact during orientation
   that only matters much later, and see if each arm's resumed session still uses it correctly).

**What a result would change, either way.** If Arm C beats Arm A on cost at comparable context
size and doesn't regress on the fact-retention oracle, this becomes a *fourth* checkpoint-strategy
option worth adding to CLAUDE.md's "Long-running agent context discipline" section — reframed
explicitly as picking a lever by which resource actually binds (`$` vs context-window headroom),
not by a single "resume vs respawn" axis as currently written. If condition (b) turns out false at
realistic Δt (the sliding-breakpoint concern), that's equally valuable: it would mean early
checkpoints need to be *periodically re-touched* (a cheap no-op turn) to stay forkable, which is
itself an actionable scheduling rule for a controller or future nyxloom daemon to implement.

---

## E-009 · 2026-09-10 · `nyxloom extract` (mechanical, no-LLM session_extract package) meets V6 + V9: per-CLI usage-field anatomy, a real dstdns replay, and a zero-cost delta candidate

Surfaced in an operator discussion (vbpub session) about building V9's cost-accounting harness.
The operator independently re-derived V6's "fork from a real earlier turn, append a small delta"
mechanism from first principles, unaware V6 already existed pre-registered above — recorded here
as confirmation the design converges from two directions, and as the connecting data V6/V9 both
still need.

**1. V9's raw material is already sitting in every session file, unbuilt-on, across all three
CLIs this repo's `session_extract` package supports** (see `src/nyxloom/session_extract/`):
- Claude Code: every `assistant` record's `message.usage` is the full Anthropic API response —
  `input_tokens`, `cache_creation_input_tokens` (split `ephemeral_1h_input_tokens` /
  `ephemeral_5m_input_tokens` — directly names which TTL regime a given call used), 
  `cache_read_input_tokens`, `output_tokens` (+ `output_tokens_details.thinking_tokens`), `model`,
  `service_tier`, `effort`. `input + cache_creation + cache_read` = exact context size sent for
  that call.
- Codex: `event_msg.payload.type == "token_count"` (currently dropped as noise by
  `adapters/codex.py`, correctly per that adapter's own scope) carries
  `info.total_token_usage`/`info.last_token_usage` (input/cached/cache_write/output/
  reasoning_output) **and `info.model_context_window` and `rate_limits`** per turn.
- opencode: `message.data.tokens` = `{input, output, reasoning, cache:{read,write}}` **plus a
  precomputed `cost` field** and `time:{created,completed}` (real per-call latency, not just a
  timestamp) — opencode does the price-table math itself already.
- Claude Code's `system/compact_boundary.compactMetadata` (`trigger`, `preTokens`, `postTokens`,
  `cumulativeDroppedTokens`, `durationMs`) is exact ground truth for every REAL compaction a
  session actually underwent — the baseline any simulated strategy gets scored against.

**2. Real replay, dstdns session `8ebff140-ae54-4262-900e-781101700326`** (23MB / 11,670 lines,
a live controller session, read-only): 5 real compactions (mixed `auto`/`manual`),
`cumulativeDroppedTokens` reaching 10.8M by the last one, `durationMs` 106,485–346,623 per
compaction. `nyxloom extract`'s mechanical default (`--checkpoints 5 --max-words 10000
--long-threshold 180`, zero API calls) produced a **2,515-word** coherent checkpoint for the
post-last-compaction epoch, against an **11,420-word** verbatim ground truth for that same span
(`--lossless --since <last compact_boundary uuid>`, also zero API calls) — ≈4.5× compression — and
a **105,043-word** verbatim ceiling for the whole multi-compaction session
(`--lossless`, no bound). Raising `--checkpoints`/`--max-words` past default made **no difference**
here — `select()`'s walk hard-stops at the nearest `LIFECYCLE_MARKER` regardless of remaining
budget, so a short post-compaction epoch just doesn't have more content to spend extra budget on.
Command lines and output files: see this session's own transcript / scratchpad
(`8ebff140-v{0..5}-*.txt`); not committed to the repo (real-session excerpts, not synthetic
fixtures).

**3. The connecting idea — worth flagging even though it changes nothing about V6's protocol
above.** V6 proposes an iteration delta as "a short iteration-summary + `git diff`" — something
the agent (or a script) still has to spend effort producing. `nyxloom extract`'s mechanical
extraction is a candidate ZERO-COST source for that delta text in the specific case where the
segment being forked past already contains a real `LIFECYCLE_MARKER` (a real compaction, or an
operator `/compact`/`/clear`) or a natural checkpoint the classifier already scores highly — no
LLM call, no agent output tokens spent narrating it. This doesn't change V6's cache-warmth
question (condition (b), the sliding-breakpoint unknown, is about the FORK POINT's prefix bytes,
orthogonal to how the delta text was produced) — it only cheapens the delta side, and only when a
real marker already exists at a useful spot. Worth a V6 sub-arm once V6 itself runs: **Arm C′ —
same as Arm C, but the delta is `nyxloom extract`'s mechanical output instead of an
agent-authored summary** — scored on the same fact-retention oracle, to see whether mechanical
extraction is a safe substitute or measurably worse at surfacing what the next iteration needs.

**4. Correction to how the operator and I initially described V6's cost model in conversation**
(worth recording since it's a natural mistake): it is NOT "the base is a flat cheap read every
round while only the newest delta is ever new." If each round's fork point is the PRIOR round's
own real tip (base + delta₁ + ... + deltaₖ₋₁, genuinely sent once as that round's own live
output — matching V6's "a genuine prior turn is a different case" framing, not a synthesized
injected message), then the growing PREFIX is what gets re-forked each round, not just the base —
so the read-cost (if warm) grows with the accumulated tail, and the *risk* of a cold re-creation
of the WHOLE growing prefix (not just the latest delta) grows with elapsed time against the TTL
and V6's still-unmeasured sliding-breakpoint condition. This is exactly why V6 already frames the
payoff as "cheap **IF** the forked-from turn's specific prefix is still cache-warm" — the growing
tail is precisely what erodes that IF over successive rounds, which is the natural trigger for
V6's "eventually fold into a real Pattern-(b) snapshot" fallback (already implicit in §3's
"snapshot chain grows monotonically ... periodic re-orientation resets it").

**5. Open questions raised, not yet decided, parked here rather than acted on unilaterally:**
- Should `select()`'s `LIFECYCLE_MARKER` hard stop (never look past the nearest real compaction)
  become a soft stop — annotate it (e.g. a `---restarted-after-lossy-compaction---` marker in the
  rendered text) and allow pulling a *bounded, explicitly smaller* amount of pre-compaction prose
  past it, rather than an absolute wall? Tension: the current hard stop is what makes marker
  resolution cache-stable across chained `--since` runs (see `48aca4f3`/`9d2f06ae`, this repo);
  relaxing it needs its own stability analysis, not a quick knob flip.
- Named "compression profiles" (grouped `--checkpoints`/`--max-words`/`--long-threshold` presets,
  e.g. tight/balanced/generous) instead of raw knobs, surfaced in V9's timeline output as parallel
  columns ("what would each profile have produced if triggered here") rather than only as a CLI
  convenience.
- CLI-version-aware schema-drift detection: each adapter's docstring already states its verified
  `cli_version`/`version` range (see `adapters/codex.py`'s 0.147.0 finding, this repo); make that
  machine-checked against the session file's own reported version at parse time, so an unverified
  newer version is flagged instead of silently mis-parsed the way the Codex 0.147.0 break was
  until manually caught.
- Prompting extension for agents themselves: steer checkpoint-writing to front-load anything
  "memorable" from tool output into the prose (a CLAUDE.md/dispatch-skill-level instruction, not a
  session_extract code change) — since mechanical extraction structurally cannot recover raw tool
  output that was never restated in words. Directly extends Pattern (b)'s existing "summaries are
  indexes, not archives" mitigation (§3 above) to the no-agent-summary case.

None of #5 acted on yet — captured for the next design pass, per operator instruction to persist
the discussion before any implementation starts.

**Follow-up shipped same day**: `--max-lifecycle-markers` (`25df4807`) turns the first open
question above into a configurable knob rather than a binary decision — 0 (default) keeps the
hard-stop behavior; -1 ignores markers entirely, bounded only by `--max-words`; N walks past N
markers. Validated against the real dstdns session: default stops at the most recent of 5 real
compactions (2,515 words); `--max-lifecycle-markers -1 --max-words 8000` walks past 4 of them
(8,468 words). `nyxloom session-stats` (`3881d9a1`) also shipped same day — the V9 cost/timeline
harness this entry's point 1 described as unbuilt raw material; see its own module docstring
(`session_extract/stats.py`) rather than duplicating here.

---

## E-010 (proposed, not yet run) · mitmproxy trace of Claude Code's real internal auto-compaction API call

Surfaced same session as E-009, a distinct idea from V6: instead of racing Claude Code's own
auto-compaction with an externally-triggered fork (V6), intercept the compaction call itself at
the network layer and answer it with `nyxloom extract`'s mechanical output instead of letting the
real LLM summarization call happen at all.

**Full protocol, install/config/capture/analysis steps, and safety notes**: see
`docs/mitmproxy-compaction-trace-howto.md` — kept as its own operational doc rather than inlined
here since it's mechanically reusable (any future need to trace this CLI's API traffic), not
specific to this one experiment. This entry carries only the WHY and the oracle.

**Hypothesis**: a compaction API call is distinguishable from a normal turn by its request body
(a distinctive system prompt, a parameter, or nothing structurally different at all — genuinely
unknown, that's the point of tracing rather than guessing) — and its response is a standard
Messages API streaming shape, plausibly fabricable later without reverse-engineering an obscure
protocol (Anthropic's SSE format is publicly documented).

**Relationship to prior art, not a replacement for it**: `docs/research-external-compaction.md`
(2026-07-24) already covers the DOCUMENTED external mechanism per CLI (Claude Code's `/compact
<instructions>`, Codex's `thread/compact/start` RPC) — Pattern (a) in `design-context-lifecycle.md`.
This experiment is about the UNDOCUMENTED internal path: what Claude Code's own binary sends when
its internal threshold fires with nobody asking. Different question, same family.

**Explicitly weighed against, not chosen over, V6**: racing the built-in mechanism externally
(`--resume --fork-session`, already validated at the primitive level, `reference/LESSONS.md` L24)
gets a similar practical outcome — mechanical extraction instead of an LLM-driven compaction —
with none of this experiment's reverse-engineering or CLI-version-coupling risk. This is
legitimately worth running as research regardless (understanding the real mechanism has value on
its own), but "worth productionizing" and "worth understanding" are different bars, and only the
second one is what this entry commits to.

**Oracle / what a result would change**: if the request side turns out to carry a simple,
stable, greppable signal (e.g. a fixed system-prompt string), detection is cheap and this becomes
a real candidate for an active-interception follow-up experiment (fabricating a response instead
of forwarding). If the request is structurally indistinguishable from an ordinary huge-transcript
turn, detection would need to fall back to heuristics (request size vs. a running estimate of
context size) that are unreliable enough to likely rule this approach out in favor of V6.

**Status**: not run. See the HOWTO doc's own "Open points / what's left to do" section for the
concrete blockers (auto-triggering a real compaction on demand isn't yet a controllable recipe;
the trace-analysis script is written but untested against real data).

### E-010 addendum — correcting "race V6" for the harness-triggered case; a sharper taxonomy (2026-09-10)

An operator's follow-up question exposed a real gap in how E-010 first framed itself against V6:
"racing" V6's external fork against the harness's own INTERNAL, opaque auto-compact decision was
presented as roughly equivalent to endpoint control (E-010). It is not, for this specific case.

**Why racing doesn't work here.** The harness's decision "the next call is a compact call, not a
normal turn" happens inside the same internal step that formulates and sends that request — there
is no externally-observable pause between "decided" and "sent" for a monitor to catch. An external
process trying to preempt it by killing the running agent earlier risks exactly what L24 already
flags: a dangling `tool_use` with no `tool_result`, an unclean state a later fork/resume can choke
on. V6's fork mechanism only has a clean cut point in two situations: (1) controller-driven,
per-turn headless invocation (the process already returns after each complete turn — nothing to
race), or (2) cooperative self-checkpointing (the agent's own prompt discipline, e.g. the
`dispatch` skill's "ARM at ~120k context / ~60 tool calls, CUT at the next coherent boundary"
clause — the agent voluntarily stops at a clean point). Neither is "externally interrupt a
harness-driven decision mid-flight, uncoordinated with the agent." **For that specific case — the
one E-010 is actually about — endpoint control is the structurally correct tool precisely because
it doesn't need to win any race**: the harness fires whenever its own opaque threshold says to,
and the proxy just answers whatever request that produces. No timing problem, because nothing is
being preempted.

A partial mitigation for the COOPERATIVE case only (not the passive-race case, which doesn't
exist as a clean mechanism): real `compactMetadata.preTokens` values already gathered this session
(dstdns session `c444f5ab`) cluster tightly around **~465,000–470,000** for most real firings
(with some outliers, likely a different context-window mode active at the time) — a usable,
empirically-grounded conservative threshold for a cooperative controller to preempt with real
margin. Doesn't help case (2)'s uncooperative variant; recorded because it's real data already in
hand, not a new measurement.

**A sharper taxonomy than "V6 vs E-010", from the same discussion — four things, not two:**

| type | who decides WHEN | who decides WHAT to keep | availability |
|---|---|---|---|
| Dumb harness auto-compact | harness, opaque threshold | an LLM, no steering ("half semantic") | built into Claude Code / Codex has its own equivalent |
| Steered compaction | operator/controller, on demand | an LLM, following our retention instructions | only where the harness exposes a hook (`/compact`, Codex `thread/compact/start`) — not universal (Pattern (a)) |
| Mechanical extraction (`nyxloom extract`) | operator/controller, on demand | pure structural/lexical heuristics, no semantics | any CLI with an adapter |
| Endpoint control (E-010) | harness's own trigger, unmodified | whatever we choose to answer with | requires MITM or a supported gateway endpoint |

Endpoint control is a DELIVERY MECHANISM, orthogonal to the other three — it's what lets us swap
which of the first three rows actually answers the harness's own auto-compact request, without
needing to solve the timing problem at all.

**New idea surfaced, not yet built**: a cheap/local LLM as a narrow judge for `select.py`'s
currently-mechanical ambiguous-short-line calls — a per-line question like "does this ~80-char
line carry semantic value; would losing it hurt the ability to proceed?", batchable, using a model
far cheaper than the primary agent. A hybrid between "mechanical extraction" and "an LLM decides
retention," distinct from both. Explicitly NOT proposed as the default path — `session_extract`'s
whole north star is zero model calls (deterministic, free, safe on secrets-bearing transcripts);
this would need to ship as an opt-in mode that leaves the default guarantee untouched.

## E-011 · 2026-09-10 · reading v1/v5/v6a for real, the omission-marker idea (first-person LLM
## judgment), and a north-star reframe

Direct follow-up to E-009/E-010. Three things the operator asked for that need a real read/
judgment call, not just more measurement — captured here so they aren't lost.

**1. Qualitative read of the real dstdns `8ebff140` extractions (not just word counts).**
Actually read `v1` (default, 2,515 words), `v6a` (`--max-lifecycle-markers -1 --max-words 7000`,
7,512 words) and the first 300/781 lines of `v5` (`--lossless` since the last real compaction,
11,420 words total). Use case: seed a fresh session to continue the controller work.

- `v1` stops dead at the nearest real `compact_boundary` and only shows the tail of the session —
  the P102/P93/P175 wave's final wrap-up, the pause/handoff exchange, the RG-49/B088 filing, the
  `/goal clear` answer. It's crisp and current, and it does keep the one big piece of genuinely
  load-bearing content from that stretch (the full resumption handoff prompt the assistant wrote,
  verbatim). What it can't have — the hard stop is *before* it — is anything from earlier the same
  day: the P176-P179 close-out saga, the domains.ts/B080 saga, or the standing operational hazards
  that saga produced (subagent backgrounds-a-gate-and-never-self-resumes; ambient-cwd drift inside
  a worktree; a controller's own staged file getting swept into a concurrently-running agent's
  commit).
- `v6a` walks past that one marker and recovers all of it, including the hazards list above and
  the prior compaction's own "Primary Request and Intent" summary block (itself pasted in as raw
  text — a compressed representation of the same stretch `v6a`'s own fuller prose also covers,
  mild but harmless double-encoding, clearly delimited by its own `===[... USER]===` header). It
  also recovers the full B1-B9 / O5-MAJOR-gaps review verdicts verbatim.
- `v5` is the true floor: every prose turn, unabridged, including large amounts of pure
  procedural/waiting filler ("still waiting on the gate", repeated status echoes). Confirms the
  tool's premise from the other direction — hand this to a fresh session as its own seed prompt and
  most of the budget goes to narrative filler, not decision-relevant content.

**My take**: for "continue the controller work," `v6a` is the better artifact of the three, but not
because it's longer — because the extra length past `v1` happens to contain the standing hazards a
resuming controller needs (parking pattern, ambient cwd, staging collision) that `v1`'s hard stop
cuts off entirely. A meaningful fraction of `v6a`'s *own* extra weight past `v1` — the granular,
already-reconciled B1-B9/O5 review-finding prose for review rounds that already concluded and were
fixed — is audit trail, not forward-looking operational content, and isn't obviously worth its word
cost for THIS use case (it would be, for a "write the retrospective" use case). This is a real gap
in `select.py`'s current selection signal: checkpoint-score + long-comment-length treats "a standing
operational hazard worth not repeating" and "a concluded review round's blow-by-blow" identically —
both just score as long, finding-signal-bearing prose. Nothing here demands an immediate code
change; flagging it as the concrete shape a future selection-signal refinement should target, if one
is ever built (e.g. a lightweight "hazard/lesson" vs. "resolved-detail" distinction — plausibly
approximable mechanically by keying off `⚠`/"caused a real"/"never do X again"-style phrasing this
project's own memory-writing convention already uses, rather than needing an LLM judge for it).

**2. First-person judgment: would `---restarted-after-lossy-compaction---`-style annotations and
`...`-style omission markers actually help me (the consuming LLM)?**

Asked directly, answering directly, as the model that will eventually read one of these
extractions cold: **yes, both would help, and cheaply.**

- *Compaction-provenance tag.* Today a `LIFECYCLE_MARKER`'s label (`[compact boundary]`, `[compact
  summary]`) tells me *that* something happened there but conflates two very different trust
  situations under similar-looking text: (a) the harness's own real auto-compaction — an LLM
  already summarized everything before that point, so what I'm reading post-boundary is complete
  but what's pre-boundary is already-lossy, secondhand; vs. (b) `nyxloom extract`'s own mechanical
  trim — nothing was summarized, material was simply omitted verbatim, so pre-cut content isn't
  "already digested," it's just not present at all, and if I need it I should go read the raw log
  rather than trust the label to mean "nothing important was there." I currently can't tell these
  apart from the label alone, which changes how much I should trust "this is probably the whole
  picture" reasoning right after a marker. A one-token-ish distinguishing tag on each kind (the two
  already-distinct `LIFECYCLE_MARKER` subtypes could just carry this, no new event kind needed)
  would remove a real ambiguity, not a cosmetic one.
- *Omission markers between kept spans.* More valuable than I expected while actually reading `v1`:
  right now, two checkpoints sitting adjacent in the rendered text carry no signal about whether
  they were adjacent in real time too. I currently default to a soft assumption that "if it
  survived selection, it mattered, and gaps between survivors were probably quiet" — but that's not
  actually how `select()` works; plenty of ordinary, unremarkable turns get silently dropped
  between checkpoints with zero trace. A terse marker at each such gap — e.g. `[...12 turns
  omitted...]`, aggregated per contiguous run of dropped events rather than per dropped event
  (would be far too noisy otherwise) — costs roughly the same handful of tokens as today's bare
  section divider and lets me calibrate confidence about what I don't know, instead of silently
  assuming I know more of the story than I do.
- *Format guidance, token-efficiency first*: short fixed sigils over prose every time (`[gap: ~12
  turns]` beats a sentence explaining it), computed once per contiguous dropped run at render time
  (not stored per-event), and kept fully compatible with the append-only/cache-stability principle
  — the marker is a property of a *given render's* walk, not retroactively-edited content, so a
  later `--since`-chained run just computes its own gap markers fresh over its own span, nothing
  already emitted changes.

**SHIPPED 2026-09-10** (`vbpub@7c152e13`): both ideas from point 1 are implemented, in the form
proposed here plus two rounds of real-data-driven refinement. `select.py` attaches `gap_after`
(raw adapter-seq-unit count between two kept events with nothing of ours kept in between --
covers both a select()-rejected event and a raw record that never became a NormalizedEvent at
all, e.g. a tool call) and `walk_stopped_because` (why the walk stopped short of the true session
start: `max_words`/`max_checkpoints`; a LIFECYCLE_MARKER's own kept text already explains that
third stop reason, no redundant tag) via `NormalizedEvent.meta` -- purely additive, no signature
change. `render.py` surfaces both as bracketed text-mode notes and typed JSON fields.

Real-data validation against the dstdns `8ebff140` replay immediately surfaced two things this
entry's original design didn't anticipate, both fixed same-day: (a) an unfiltered gap note fired
~40-80 times on a real, tool-call-heavy multi-agent orchestration session, inflating output
~15-17% over the requested `max_words` with mostly low-information 1-2-record gaps -- fixed with
`min_gap_to_annotate` (default 3, text-mode only; JSON always reports the true count); (b) the
per-occurrence gap-note text originally carried a repeated boilerplate explanation ("...short/
procedural content or tool activity not kept") that read as pure bloat once it appeared dozens of
times -- shortened to a bare count by default, with an opt-in `gap_note_show_marker` naming the
adapter's own opaque marker token instead (the SAME token --since/--until already resolve --
generalizes to Codex/opencode for free: a uuid/ordinal grep-able in JSONL, a DB row id queryable
in opencode's SQLite store -- no new per-adapter plumbing needed).

A THIRD round of the same real-data feedback loop, on the SAME day, also killed the pre-existing
`## [timestamp] LABEL` per-block header entirely (measured as its own source of bloat once gap
notes made output long enough to matter) in favor of a bare `USER: ` prefix on OPERATOR_TEXT/
QA_PAIR only -- not originally part of this entry's proposal, but the natural next finding once
real output was actually read at length rather than spot-checked. See render.py's own module
docstring for the full rationale chain.

**3. North-star reframe — "dark factory, cost-optimized" vs. "mechanical, zero model calls".**

The operator's framing (cheapest-model-that-works, tunable spend-for-quality budget, "little LLM
intelligence" for batched short-snippet compression) is a legitimate, larger point worth engaging
directly rather than rubber-stamping. My synthesis: don't replace the mechanical-core guarantee,
wrap it. The reason `session_extract` being deterministic/zero-model-calls matters isn't only cost
— it's also what makes the append-only/cache-stability principle (`config.py`'s own header doc)
hold at all: a reproducible, auditable selection is what lets a chained `--since` run trust that
nothing upstream silently changed. An LLM call sitting in the hot selection path reintroduces
exactly the nondeterminism that principle exists to avoid. So the proposed shape is a strict split,
not a blend: the core walk (`select.py`) stays 100% mechanical, always — full stop, no exceptions,
this is the part that must stay free/deterministic/safe on secrets-bearing transcripts. On top of
it, an explicitly-opt-in, separately-labeled **compression-assist tier** (budget/profile parameter,
e.g. `--llm-assist cheap|off`, default `off`) operates only on content the mechanical walk has
*already decided* is marginal (the short, no-finding-signal lines it currently just drops) — never
on content the mechanical walk already decided to keep verbatim — and only ever *adds* a clearly
tagged synthesized sentence, never *replaces* or edits verbatim kept text. This keeps a hard
architectural line between "verbatim, mechanically selected, reproducible" and "LLM-synthesized,
opt-in, priced" content, gives the operator the literal budget/quality dial they asked for, and
composes directly with idea (2) above — a synthesized block is exactly the kind of thing that wants
its own explicit provenance tag.

**4. "Is deciding to fork/checkpoint necessarily an LLM call?" — no, and this project already has a
working counter-example.** Raw context/token SIZE is mechanically readable today (real per-call
`usage`/`token_count`/`tokens` fields, `session-stats` already proves this for Claude Code). The
part that sounds like it needs judgment — *is this a good moment to cut* — already has a working
mechanical proxy in production use in this very estate: the `dispatch` skill's own ARM/CUT rule
(`vbpub/CLAUDE.md`: "ARM at ~120k context or ~60 tool calls ... CUT at the next coherent boundary:
green gate > commit > LOG/REPORT write > edit-cluster end; never on a red gate"). That's a fully
mechanical structural-signal proxy for "coherent boundary," not a judgment call, and it's already
what makes **cooperative self-checkpointing** (the operator's stated target direction) practical:
the OUTER loop (arm/measure/detect-boundary) is mechanical; only the CHECKPOINT'S OWN CONTENT is
authored by the agent, and only at those mechanically-triggered moments — never a full LLM call
just to decide "should I cut here." This directly matches and confirms the operator's own
"mechanical outer loop, only escalate to the intelligent controller at major summaries/completion/
decision-needed" framing — it's not a new mechanism, it's the one already running today.

**Structuring the many use-cases/controllers (raised, not resolved)**: worth treating as three
independent axes rather than a flat list of named "workflows" — (a) **trigger**: controller-driven
per-turn / cooperative self-checkpoint / one-shot manual extraction; (b) **selection profile**:
`tight`/`default`/`manual_fresh`/future ones (`config.py`'s `PROFILES`); (c) **consumer**: fresh-
session reseed / next-tier snapshot (V6) / audit-and-retrospective. Any given real scenario is a
point in that 3D space rather than its own bespoke thing — consistent with how trigger and profile
are already kept as separate, independently-overridable axes in the shipped code
(`config.py`'s`PROFILES` module comment, `--max-words` overriding a profile). Not designed further
here; flagging the shape rather than committing to it.

**Status**: ideas only, captured per standing "persist everything" instruction. Nothing here is
implemented. Separately dispatched same session: Codex/opencode support for `session-stats` and
`--lossless` (an agent task, unrelated to the design questions above).

## E-012 · 2026-09-10 · is prose enough, or is real information stranded in dropped tool calls?
## A real-data inventory, not a guess

Operator question, verbatim framing: "we need to tackle if prose is enough or some information on
tool calls or their results is important as well. is there related prose we *could* extract? is
there other information we could mechanically extract and use?" Answered by directly sampling the
real dstdns `8ebff140` session's raw tool_use records rather than reasoning abstractly.

**Headline finding: for THIS session, prose narration held up well.** Reading `v6a` end to end
(the qualitative read from `E-011`'s point 1) found the assistant's own prose consistently restated
the decision-relevant outcome of tool activity in its own words -- "P102 implementer finished — 4
commits total (`8da835aa`→`f1b22d1a`)..." names the exact commits without the reader ever seeing the
underlying `Agent`/`SendMessage` tool calls. This validates the tool's core bet (drop tool_use/
tool_result, keep prose) for a well-disciplined narrator, and ties directly to the README's existing
"prompting extension" open question -- the tool's real dependency isn't "can nyxloom see tool
output," it's "does the agent bother to narrate it." A terse agent ("Fixed it.") leaves nothing for
ANY mechanical extractor to recover, tool-call access or not.

**But real, concrete gaps exist, found by sampling this exact session's raw records:**

1. **`AskUserQuestion`'s own question text and its REJECTED options are dropped; only the chosen
   answer survives, in a shape Claude Code's harness controls, not nyxloom.** Direct inspection
   of both real occurrences in this session: `adapters/claude_code.py` captures only the
   `tool_use.id` (to later recognize the matching `tool_result` as a QA answer) — the `tool_use.input`
   itself (the actual `question`/`header`/`options[].label+description` fields, real and
   substantive in both samples) is never read into any event. In practice this is a PARTIAL, not
   total, loss: Claude Code's own tool_result content happened to restate the question verbatim in
   both real samples ("Your questions have been answered: \"<question>\"=\"<answer>\"") — an
   observed harness convention, not a documented contract nyxloom can rely on — so the question
   text usually survives by accident, but the REJECTED alternatives (what the operator chose NOT
   to do, and why that mattered) never do. Real severity in this session: low (only 2
   `AskUserQuestion` calls total, out of 897 Bash + 139 Edit + 123 Read + 48 Agent + ... calls) but
   the fix is small and surgical if ever prioritized: also capture `tool_use.input` for
   `AskUserQuestion` records into the QA_PAIR event, independent of what the harness's own
   tool_result formatting happens to restate.

2. **Cheap, purely mechanical structured signals exist in tool_use/tool_result that prose
   narration currently either restates faithfully (redundant but harmless) or sometimes doesn't
   restate at all (a real, silent loss with no narration-quality dependency):**
   - **File-touch ledger** — every `Edit`/`Write`/`Read`/`NotebookEdit` tool_use carries a clean
     `file_path` field (confirmed: 139 Edit + 9 Write + 123 Read calls in this one session, every
     one sampled had a trivially-extractable path). A deduplicated "files touched this session"
     list is nearly free to build (no parsing beyond reading one known JSON key) and is exactly the
     kind of fact a resuming controller needs that prose sometimes glosses over ("fixed the bug in
     the usual place" without naming it).
   - **Command ledger** — `Bash` tool_use's `command` field (897 calls in this session — by far the
     largest category). Naively extracting all 897 would be pure noise; a cheap, still-fully-
     mechanical filter (regex on the leading verb: `git commit|push|merge`, `pip install`,
     etc. vs. `git status|log|diff|ps|ls|cat|grep`) could separate load-bearing/state-changing
     commands from read-only orientation ones — the same "keep vs. drop" shape `classifier.py`
     already applies to prose, just re-aimed at shell verbs instead of English sentences. Still
     zero LLM calls.
   - **Artifact-mention ledger** — commit hashes, branch/worktree names, PR/URLs. These already
     mostly survive because the assistant narrates them in kept prose (the real `v6a` output is
     full of them: `8b41a5f1`, `ec931d27`, `p102-port-strategy-rewrite`) — but that's contingent on
     narration discipline, same dependency as the headline finding above. A regex sweep
     (`[0-9a-f]{7,40}` near "commit", worktree/branch name patterns) over BOTH kept prose and
     dropped tool_result text would catch the case where a hash is mentioned only in a short
     procedural line `select()` drops and never repeated in a surviving checkpoint -- a redundant
     safety net, not a replacement for narration.
   - **Subagent dispatch index** — 48 `Agent` tool_use calls in this one session (it dispatched
     exactly the P102/P93/P175 implementers/reviewers the real transcript is about). Currently
     fully dropped at parse time, same as any other tool_use; the assistant's own prose narrated
     dispatch/completion reasonably well in this session, but a compact structural index (task
     label, dispatch timestamp, eventual outcome if narrated) would be a cheap complement, not
     dependent on narration quality, and distinct from the full verbatim `<task-notification>`
     body (already correctly stripped as harness noise -- keeping the INDEX, not the raw payload,
     is the right level of compression here).
   - **Test-result ledger** — pass/fail counts (`"3984 passed, 0 failed"`-shaped strings) appear
     in raw `tool_result` text from gate/pytest runs; a narrow regex over that text (still zero
     semantics, zero LLM) would recover them even on a turn whose prose got pruned by the selector,
     independent of whether the assistant happened to restate the exact numbers.

**Proposed shape, not committed**: none of the above requires touching the mechanical-core
guarantee or the north-star reframe from `E-011` point 3 -- every one of these is a structural field
read or a regex, the same category of "mechanical" `select.py`/`classifier.py` already are. The
natural design is a SEPARATE, optional, clearly-labeled "structured ledger" side-channel (files
touched / notable commands / artifact mentions / subagent dispatch index / test-result mentions),
config-gated (ties to the existing budget/profile tunable idea), rendered as its own labeled
section rather than interleaved into the prose walk -- so a reader can tell at a glance "this line
is nyxloom's own mechanical index, not something the agent said." Not yet built; this entry exists
so the real, sampled evidence behind the idea doesn't need re-deriving before it is.

**Status**: research/inventory only, real-data-grounded (this session's own `8ebff140` file), not
implemented. The `AskUserQuestion` input-capture gap (item 1) is small and surgical enough to be a
reasonable standalone fix whenever prioritized; the structured-ledger idea (item 2) is a larger,
separate feature needing its own design pass before building.

## E-013 · 2026-09-10 · `session-stats` condensed view: compaction-type divider, first-response/
## trailing split, timestamp+elapsed columns (real-data-driven, ships same day as E-011/E-012)

Direct follow-up to a live read of `session-stats`'s condensed output against the real dstdns
`8ebff140` session. Operator questions answered in order:

- **"how are `[compact boundary]`/`[compact summary]` LIFECYCLE_MARKER rows helpful? do we need
  them?"** No — they never carry usage (see below) and their content is already fully represented
  by the compaction divider. **Fixed**: `render_condensed` now suppresses any block whose
  `trigger_kind == "lifecycle"` from the numbered row list entirely (`_is_suppressed`); the
  divider itself (drawn once per real compaction, keyed off `contains_real_lifecycle_marker`)
  is the only trace left, and it now carries strictly more information than the two suppressed
  rows did (see next point).
- **"the compaction divider should front-load the TYPE (detect steered vs. auto)."** Verified
  directly against real data: `compactMetadata.trigger` is already exactly `"auto"` or `"manual"`
  in the real dstdns replay (5 real compactions: 2 manual, 3 auto) — no detection heuristic
  needed, just surfacing an already-extracted field. **Fixed**: the divider is now
  `===== Compaction: Auto, LLM-Endpoint (628,386→10,301 tok, 168.1s) =====...` (label map
  `{"auto": "Auto", "manual": "Steered"}`, `LLM-Endpoint` fixed suffix — the only kind of
  compaction this tool can currently see; a future non-LLM/local-summarizer compaction path would
  get its own suffix rather than reusing this one), line-length-adjusted to the table's own width.
- **"execution of `/compact` itself is also not worth a row"** (a raw-typed `/compact KEEP: ...`
  operator message, which renders as an ordinary `operator`-kind row because Claude Code only
  classifies `/compact` as a lifecycle marker when it's wrapped in the harness's structured
  `<command-name>` tag — a raw-typed one isn't). **Fixed**: `_is_suppressed` also drops any block
  whose `trigger_text_preview` starts with `/compact`, as a presentation-layer heuristic in
  `stats.py` — the underlying classification in `claude_code.py` is untouched.
- **"what is `cp` and `minor`?"** `cp` = checkpoint-scored assistant turns (checkpoint_score above
  threshold — the ones `select()` would keep by content-quality signal); `minor` = other
  assistant prose turns below that threshold. Now stated directly in the table's own legend line
  so the question doesn't need re-asking from the output alone.
- **"split `1 operator 43 0 42 84 179824 8158783 60765 ...` into a row for the operator call, then
  an aggregate of all following agent-induced calls — important to see if the operator call was
  in cache TTL."** Implemented, but with a real-data-driven correction along the way: the FIRST
  attempt put the boundary row's own tokens on "row 1," which cannot work because **boundary rows
  never carry usage in any of the three formats this package reads** — confirmed by directly
  checking all 706 real rows of kind operator/qa/lifecycle in the dstdns replay: 0 had any nonzero
  token field (Claude Code and opencode only attach `usage` to an assistant-role record; Codex's
  own `_build_call_rows_codex` hardcodes zero usage on boundary rows for the same structural
  reason). The cache-warmth signal the operator actually wants lives on the block's FIRST REAL
  RESPONSE instead. **Shipped shape**: `Block` now splits into `first_response_*` (that one call's
  own individual tokens — high `cache_read`/low `cache_creation` reads as warm, the reverse as
  cold) and `sum_*`/`n_trailing_calls` (every call strictly AFTER the first response, rendered as
  a second `↳agents` line). Verified against the real replay post-fix: first-response rows now
  show real, nonzero `cache_r` values (e.g. row 2: `cache_r=315677`), confirming the corrected
  design actually delivers the requested cache-TTL visibility (the pre-fix version showed all
  zeros on every "row 1," which would have silently failed the operator's stated use case).
- **"the table misses the actual timestamp and elapsed time row-to-row; remove the cost."**
  Fixed directly: `Block` gained `trigger_timestamp`/`elapsed_since_prev_block_s` (elapsed
  computed from real per-block trigger timestamps, not a synthetic clock); the condensed table
  gained `time`/`+prev` columns and dropped the `cost` column entirely (still present, unaffected,
  in `render_detailed_csv`'s per-call view — a cost/time view the operator didn't ask to change).

**Also folded in same day**: the `USER: ` text-mode prefix (E-011, point 1's third round) was
renamed to `OPERATOR: ` per direct operator correction — matches `EventKind.OPERATOR_TEXT`'s own
name. See `render.py`'s module docstring and `_USER_AUTHORED`.

**Status**: SHIPPED. All of the above implemented in `stats.py`/`render.py`, validated against
real dstdns data, full test suite green except the 4 known pre-existing
`test_mattermost_provision_hook.py` failures (unrelated — a prior mattermost go-public change).
`session_extract` package coverage held at 98% (pre-existing gaps, none introduced by this
entry's changes).

**Addendum, same day, second round of operator feedback against the SHIPPED divider**: reading
the actual rendered output surfaced that the divider design above was itself covering up a real
bug, not just a formatting choice. Four concrete findings from the operator, each verified
directly against the real dstdns raw JSONL before fixing:

1. **A block's `+prev` elapsed column measured the wrong thing.** It showed the gap between this
   block's own trigger timestamp and the PREVIOUS block's trigger timestamp — which mixes in
   however long the operator spent reading/thinking before typing the next prompt, not "how long
   did this row's own work take." Operator's own framing: "a row's elapsed time is from its first
   call's start to its last call's return." **Fixed**: `Block` gained `first_response_timestamp`;
   the condensed table's `dur` column (renamed from `+prev`) now shows, per PRINTED row, that
   row's own span — trigger→first-response for the numbered row (the real call-latency signal),
   first-response→end for the trailing `↳agents` row (how long the follow-on work took).
2. **The compaction divider hid real work, not just boundary noise.** Direct inspection of the
   raw JSONL around the first real compaction (dstdns `8ebff140`, `preTokens=928592`) found THREE
   back-to-back near-content-free boundary records in file order — the raw `/compact <prompt>`
   dispatch (kind=operator, un-tagged so it doesn't classify as lifecycle), the real `[compact
   boundary]` system record, and a `[compact summary]` synthetic one — and only AFTER those three
   did the real post-compaction recovery work begin. The shipped design suppressed every
   lifecycle-triggered block outright, which meant that recovery work — in the real replay, **104
   real calls spanning 2h56m**, recovering context from the compacted ~16.6k tokens back up past
   500k before the next operator prompt — was silently absorbed into a suppressed block's totals
   and NEVER shown as a row. This produced exactly the two operator-reported symptoms: the
   compaction looked "attributed to the following call" (nothing printed at its own chronological
   position), and a later row's suddenly-large `cache_r` (e.g. `555447`, right after a compaction
   that ended at `16599`) looked unexplainable because the 2h56m of real intervening work that
   grew it back up was invisible. **Fixed**: `build_blocks` gained
   `_coalesce_compaction_clusters` — it merges a maximal run of adjacent lifecycle/`/compact`-
   dispatch blocks that contains a real `compactMetadata` member into ONE `kind="compaction"`
   block, keeping the run's EARLIEST timestamp, the real member's own trigger/pre/post/duration
   (rendered inline in the bracketed trigger-text field, e.g. `[Steered, LLM-Endpoint,
   928,592→16,599 tok, 185.2s]`, replacing the old full-width `=====` divider), and the run's LAST
   member's own has_response/first_response/trailing content — the real recovery work, now a
   normal, fully visible row like any other. Re-validated against the real replay: the second real
   compaction (`558,300→16,631`), previously entirely invisible (folded into the first
   compaction's own suppressed trailing), now shows as its own row too.
3. **"What is `cp`/`minor`?"** Answered directly in the legend (unchanged from the first round);
   confirmed again this round the columns mean what the legend already says.
4. **"Isn't `cache_r` just a kind of input token?"** Confirmed directly: yes — Claude Code's usage
   block is additively decomposed (`in` = fresh/uncached input tokens, with cache_read and
   cache_creation SUBTRACTED out; `cache_w` = newly-cached this call; `cache_r` = served from
   cache, a subset of the call's real input size, not a separate thing from "input"). The legend
   now states this explicitly: `in + cache_w + cache_r = this call's real input size`.

A synthetic fixture reproducing the exact 3-record cluster-then-recovery pattern
(`test_coalesce_compaction_cluster_keeps_the_real_post_compaction_work_visible`) is the regression
test for finding 2 — it asserts the recovered calls' real tokens survive into the merged block's
own fields, not just that a row gets printed.

**Status (addendum)**: SHIPPED. Re-validated against the real dstdns replay end to end (all 5 real
compactions now show as their own rows with correct pre/post/duration and visible recovery work);
full test suite green (same 4 known pre-existing `test_mattermost_provision_hook.py` failures,
unrelated); `session_extract` coverage held at 98%.

## E-014 · 2026-09-10 · E-012 ledger SHIPPED (`ledger.py`, aggregated per-block) +
## `extract-debug` colored-diff verb SHIPPED (`debug_diff.py`)

**Ledger format, resolved (extends E-012's "structured ledger" idea with a concrete shape).**
Operator framing: aggregate between major events, not per-tool-call — `[files read: asd, sdf,
fdg] [files edited: cv/dfg]`, `[commits created xxxxxx yyyyyy]`, `[feature branches involved:
nyxloom-extractor-v2]`. This maps directly onto `stats.py`'s existing `Block` concept — a Block
already IS "the span between two prompt boundaries," and `build_blocks` already walks every raw
call row (including tool_use-driven ones) into whichever block is currently open. So the ledger's
natural home is a per-`Block` aggregation pass, reusing that grouping rather than inventing a new
one: for each block, scan its member rows' raw tool_use records for `Edit`/`Write`/`Read` (→
files read/edited, deduplicated, preserving first-touch order) and `Bash` commands matching
`git commit`/`git checkout -b`/`git push -u` (→ commits created / branches involved, extracted
from the command's own arguments or the commit's reported hash in `tool_result`) — then render.py
emits one bracketed line per category, per block boundary, in `[category: item, item]` form,
placed where the ledger for that block's span logically sits (immediately after the block's
OPERATOR_TEXT/QA_PAIR trigger line, before the kept prose that follows it).

**Test-run mentions: pass/fail counts, not argv.** Operator's own framing ("do we want to copy
the whole argv?") reads as its own answer — confirmed: copying a full `pytest tests/ -k "..." -q
--cov=... --cov-report=...` invocation verbatim is exactly the kind of low-signal noise this
whole tool exists to strip. Decision: extend E-012's already-proposed "test-result ledger" bullet
(regex over `tool_result` text for a `"N passed, M failed"`-shaped string) — a `[tests: 3984
passed, 0 failed]` line, sourced from the RESULT text, never the invocation argv. This is the
same "keep the outcome, drop the mechanism" filter the tool already applies to prose.

**Status**: SHIPPED (`ledger.py`, wired into `nyxloom extract --ledger`). Built essentially as
designed above, with the one real implementation choice this entry left open now resolved: the
per-boundary aggregation is its OWN raw-record scan (`build_ledger_claude_code`), not a `stats.py`
`Block` extension — `CallRow`/`Block` are usage-ledger-focused and don't retain `command`/
`file_path`, and threading that through would have coupled two independently-evolving concerns
(usage accounting vs. tool-activity ledgering) for no real benefit, since both scans already walk
the same raw JSONL independently. `boundary_markers` is passed in by the CALLER (`cli.py`'s
`cmd_extract`, from the already-computed kept-event list's own OPERATOR_TEXT/QA_PAIR/
LIFECYCLE_MARKER markers) rather than re-derived here, keeping `ledger.py` decoupled from
`select()`/`classifier.py` entirely. `render.py`'s `render_text` gained an optional `ledger` param
(off by default — config-gated per this entry's own framing) inserting the boundary's rendered
`[files read: ...] [files edited: ...] [commits created: ...] [branches involved: ...] [tests:
...]` line (only non-empty categories shown) right after that boundary's own text. Commit-hash
extraction is a real two-step correlation (a `Bash` tool_use matching `git commit` is tracked by
its own `tool_use.id`; the hash itself only appears in the matching `tool_result`'s own `[branch
hash] message` first line) -- validated against the real dstdns replay (real commit hashes like
`5c63d998`/`04cfaac2` recovered correctly, `git checkout -b` branch names recovered directly from
their own command text with no correlation needed). Claude Code only, text-mode only, per the
original scope note — Codex/opencode tool-call shapes not yet checked. `session_extract` package
coverage: `ledger.py` 100%.

**`extract-debug` verb — design response to the operator's "thoughts?" ask, then SHIPPED same day
with one real correction to the original plan below.**

The original plan proposed diffing the FULL lossless event walk (`adapter.parse()`'s own unfiltered
output, before `select()` trims it) against `select()`'s kept-marker set, on the theory that both
share the SAME marker space so a direct membership check would work for free. **That plan was
wrong, caught before building it**: `lossless.py` is DELIBERATELY an independent, "dumb" raw-
record reader that shares no code with the adapters at all — its own module docstring names this
as the whole point (point 1: "an unbiased ground truth for judging the smart classifier," found
two real classifier bugs exactly because it doesn't inherit the adapter's own blind spots). Diffing
`adapter.parse()`'s own output against `select()`'s kept set would have compared "smart-processed-
but-unbudgeted" against "smart-processed-and-selected" — silently missing anything the ADAPTER
itself already dropped upstream (isMeta content, tool-result-only turns, AskUserQuestion
reformatting), which is exactly the category of loss `--lossless`/this verb exist to surface.

**Shipped shape instead (`debug_diff.py`)**: a TEXT-level diff (`difflib.SequenceMatcher`) between
`lossless.py`'s own dump and `extract()`'s own rendered output for the given profile/params —
sidesteps the marker-space mismatch entirely, and is arguably the more honest comparison anyway:
it shows what's in the final output vs. not, regardless of which stage (adapter-level filtering or
`select()`-level windowing) did the cutting, since both are real information loss from the
reader's point of view. Each side's own blocks are normalized just enough to strip formatting
(`lossless.py`'s `===[i|ts|TAG]===` header; `render.py`'s bare `OPERATOR: ` prefix) before
comparison, so genuinely-identical content on both sides still matches as `equal` despite the
different wrapping. `difflib`'s own opcodes map directly onto the color scheme: `equal` → white
(printed verbatim, no color code), a contiguous `delete`/`replace` run → grey, wrapped in this
module's OWN `>>> [gap: N lossless blocks dropped] <<<` note (a DELIBERATELY separate count from
`render.py`'s own `[gap: N records omitted]` note, which may also appear here as a cyan
`insert` — the two count different units, lossless-block-granularity vs. adapter-seq-granularity,
and conflating them into one number would be a wrong label, not just an imprecise one), and an
`insert`-only block gets colored by its own bracket prefix: `[gap:`/`[older session content` →
cyan, `[files `/`[commits `/`[branches `/`[tests ` (an E-012 ledger line, when `extract()`'s own
render used one) → green. `--profile`/`--max-words`/`--checkpoints`/`--long-threshold`/
`--include-thinking`/`--max-lifecycle-markers`/`--format`/`--session` mirror `extract`'s own
surface exactly, per the operator's "identical how we would call extract" framing; `--color`/
`--no-color` override the `sys.stdout.isatty()` auto-detection. Claude Code, Codex, and opencode
all supported (same set `--lossless` supports, since this reuses `lossless.dump_*` directly).

**A real bug this caught in itself, same day**: the first cut of the lossless-block splitting
regex, `r"\n\n(?===\[)"`, is one `=` short of matching lossless.py's own `===[` header (`(?=` is
itself 3 characters, so the lookahead body was only `==\[`, which never matches "\n\n===["). This
silently collapsed EVERY lossless dump into ONE giant block regardless of session size — and the
bug was invisible by eye against real output, because the `insert`-only fallback path prints
unrecognized extract blocks with no color at all, which looks identical to a correctly-matched
`equal`/white block unless you know to look for it. Caught only by a small synthetic test with a
deliberately distinguishable multi-block fixture (asserting an exact dropped-block COUNT, not just
"some grey text appears") — a real instance of this session's own standing lesson: verify against
constructed, checkable cases, not just a real-data spot-check that happens to look plausible.
Fixed (`r"\n\n(?=={3}\[)"`); re-validated against the real dstdns replay, which now shows the
correct interleaved shape (e.g. `--max-words 3000 --max-lifecycle-markers -1`: one large leading
`796 lossless blocks dropped` run, matching the tool's own documented default-stop-at-nearest-
marker behavior, then 16 small interleaved gaps within the kept recent span, not one giant
merged block for the whole session).

**Status**: SHIPPED (`debug_diff.py`, wired into `nyxloom extract-debug`). `session_extract`
package coverage: `debug_diff.py` 100%.

## E-015 · 2026-09-11 · Agent-tool subagent transcript persistence/resumability, nested-subagent
## file layout, and a generic (adapter-agnostic) sub-conversation targeting design

**Motivating incident, reported by the operator**: after an interactive session was terminated (or
the host rebooted), Claude Code told the operator that a running subagent was "not resumable, no
session/state logs were available," and it would need to be restarted from scratch, losing any
in-flight work/state (beyond artifacts already written to the filesystem). This session found a
real subagent transcript file sitting on disk from an actually-dispatched Agent-tool subagent,
which appeared to contradict that. Two `claude-code-guide` research agents (sourced from Claude
Code's own `sub-agents.md`, `agent-view.md`, `sessions.md`, `worktrees.md` docs) plus this
session's own direct filesystem inspection resolved the discrepancy:

- **Subagent transcripts persist independently of the main session**, at
  `~/.claude/projects/<project>/<sessionId>/subagents/agent-<agentId>.jsonl`, paired with an
  `agent-<agentId>.meta.json` sidecar (agentType, isFork, description, toolUseId, spawnDepth).
  This survives the DISPATCHING session's own compaction — it is a separate file, not a region of
  the parent's own JSONL that compaction could touch.
  **Verified exhaustively against every real transcript on the development machine**: 59/59
  top-level interactive session files carry zero `isSidechain: true` records and zero `agentId`
  values (dispatching a subagent leaves no trace in the parent file beyond the Agent
  tool_use/tool_result pair that requested it); 358/358 dedicated subagent files carry
  `isSidechain: true` on 100% of their records. No file ever mixed the two.
- Per Claude Code's own docs (not independently re-verified against a real reboot in this
  session — sourced from documentation, flagged as such): these transcripts are resumable via
  `claude attach <id>` / `claude respawn <id>`, and survive a host reboot within roughly 48h.
  Worktree-isolated subagents auto-clean only if they finished with **no** changes.
  **So the operator's actual experience ("not resumable, no logs available") reflects Claude Code
  itself not knowing about — or not surfacing — this persistence in that situation, not an actual
  absence of the data.** Why the tool reported it that way (a different code path, a stale check, a
  worktree-cleanup edge case, or a genuine gap in what triggers `attach`/`respawn` eligibility) was
  not determined here — this is a real discrepancy between Claude Code's own documented mechanism
  and at least one lived operator experience, worth escalating/filing upstream rather than treating
  as resolved by "the docs say it should work."
  **CORRECTION 2026-10-06 (history above left as written; see E-020):** the `claude attach <id>` /
  `claude respawn <id>` resume applies to BACKGROUND SESSIONS (`claude --bg`), not to Agent-tool
  subagents. `claude agents --json --all` listed none of the Agent-tool subagents of the
  experiment session, so the docs-sourced claim above conflated the two mechanisms and was never
  verified for subagents. What E-020 did verify: the transcript persists; whether a stopped
  subagent can be RESUMED (by `SendMessage`) depends on WHO stopped it (controller TaskStop:
  resumable; user stop: refused); the host-restart case is still untested.
- **Nested subagents (a subagent that itself dispatches another subagent) get their own separate
  file too** — verified directly on real data, not assumed. A depth-1 subagent's own file using
  the Agent tool was found; the resulting depth-2 child file exists as a **flat sibling** under the
  same top-level session's `subagents/` directory (no `subagents/.../subagents/...` path nesting).
  The parent-child link lives **externally**, in the child's `.meta.json` — `spawnDepth` (1 =
  dispatched directly from the interactive session, 2 = from within another subagent; one real
  session's histogram was `{1: 34, 2: 3}`, confirming multi-level nesting actually occurs) and
  `toolUseId`, cross-referenced against the Agent-tool `tool_use` block ids found inside the
  presumed parent's own file (concretely confirmed: a depth-1 file's 4 Agent `tool_use` blocks, two
  of which matched the `toolUseId` of two sibling depth-2 `.meta.json` files). **`isSidechain` does
  NOT carry this signal** — it is uniformly `true` at every depth, so it identifies "this file is
  someone's subagent" but never which one dispatched it or how deep. Lineage is a `.meta.json`-only
  fact. This directly informed the targeting redesign below: no single file ever mixes content from
  multiple distinct agents, at any depth, which is what makes path-based targeting (next section)
  sufficient without needing an in-band "which agent" selector.

**Generic sub-conversation targeting, operator design critique and redesign.** This session first
shipped a Claude-Code-specific fix for a real bug (a subagent's own transcript file, being 100%
`isSidechain: true`, was silently extracted to zero events by `nyxloom extract`) as a new
`ExtractConfig.include_sidechain` field / `--include-sidechain` CLI flag. The operator's critique,
same day: `nyxloom extract` is meant to be a shared, adapter-agnostic surface — "sidechain" is
Claude-Code-only vocabulary that means nothing for Codex or opencode, and "adapters solve the CLI
specifics," not the shared command. The concrete ask was "how to target it?" generically, given
that the three CLIs' sub-agent mechanics are genuinely different shapes:

- **Claude Code**: a "conversation" is a JSONL file. A subagent's own conversation is a *different
  file* from its dispatcher's. Once `sniff()`'s suffix gate was removed (a subagent's `output_file`
  handle is a `.output` symlink, not `.jsonl` — see E-009/E-011-era work and `sniff()`'s own
  docstring), the ONLY remaining obstacle to `nyxloom extract <that file>` working was the
  unconditional `isSidechain` drop. **Fixed by removing the flag entirely and auto-detecting inside
  `claude_code.py`'s `parse()`**: whether the target file has any non-sidechain "primary" record at
  all is computed from the file's own content. A file with none (a dedicated subagent transcript)
  has nothing to distinguish sidechain content *from*, so it's kept; a file that does have a
  primary thread keeps the original noise-dropping behavior for any interleaved sidechain records.
  This is a strict improvement with no lost capability (the old default behavior for a normal
  interactive file is reproduced exactly, since `has_primary_thread` is always true there) — and it
  means targeting a specific Claude Code agent's own conversation needs **no flag at all**: it's
  `path` alone, exactly like targeting any other adapter's session.
- **opencode**: a "conversation" is a `session` table row; a forked/sub-agent session is *already*
  just another row (`parent_id` column). The existing `--session <id>` mechanism already selects
  any row, forked or not — `list_sessions()` has no `parent_id` filter, so forked sessions were
  already listed and already selectable with **zero code change**. The only real gap is discovery
  (nothing currently surfaces which listed id is a fork of which parent) — a "list children of this
  parent" convenience, not a targeting primitive gap.
- **Codex**: genuinely unresolved, left honest rather than guessed. Unlike the other two, Codex's
  sub-agent activity (`CollabAgentToolCall` / `sub_agent_activity`, both currently dropped as noise)
  was found, across 400+ real local rollout files, **only inline in the same rollout file** as the
  dispatching conversation — no separate per-agent file or session id exists to target the way
  Claude Code or opencode structure it. Building this would require parsing `CollabAgentToolCall`'s
  payload (unverified whether it even carries the sub-agent's own turn content) against a real
  rollout file with actual sub-agent activity, which was not available in this environment. Filed as
  a known gap in `adapters/codex.py`'s own docstring rather than built speculatively.

**The cross-tool orchestration case the operator raised** ("use Codex to tell the interactive
session to spawn a fresh session based on `nyxloom extract` of one of its subagents") needs no
special-casing under this design: whichever harness is doing the noticing-and-relaunching already
has (or can discover) the terminated agent's own file path (Claude Code) or session id (opencode);
the targeting mechanism is uniform — point `nyxloom extract` at that file/session directly. No
adapter-specific flag is needed on the shared surface for any of the three CLIs.

**Status**: SHIPPED (`claude_code.py`'s auto-detect; `--include-sidechain` removed from `cli.py`,
`config.py`). Codex/opencode findings documented in their own adapter docstrings, not yet acted on
(opencode's discovery-convenience gap and Codex's inline-only sub-agent activity are both real but
smaller/separate follow-ups). `session_extract` test suite: all green after the redesign
(`test_session_extract_claude_code.py`, `test_cli_extract.py`).

**Correction, same day, from a live test — the Codex bullet above was WRONG.** "Only inline, no
separate file" was inferred from 400+ *pre-existing* local rollout files that, it turns out, never
actually contained a completed `spawn_agent` dispatch — an absence-of-evidence mistake, not a
verified negative. A live test (`codex exec -m gpt-5.6-luna -s workspace-write`, prompted to
delegate one of two independent file-writing tasks via its collab-agent tool) settled it directly:
Codex creates a genuine **separate rollout file per spawned sub-agent** —
`~/.codex/sessions/YYYY/MM/DD/rollout-<ts>-<thread_id>.jsonl`, `<thread_id>` given directly in the
parent's own `CollabAgentToolCall` event (`item.receiver_thread_ids`, `item.receiver_agents[].
agent_nickname` — sub-agents get human-readable codenames, "Feynman" in the test run). The child
file is a fully normal, self-contained rollout (same top-level type histogram as any top-level
session), and its own `session_meta.payload` carries a clean, direct discriminator —
`thread_source: "subagent"` (vs `"user"` for a real top-level session) — plus `forked_from_id` and
`source.subagent.thread_spawn.{parent_thread_id, depth, agent_nickname}`, `depth` being the exact
analog of Claude Code's `.meta.json` `spawnDepth`. Verified end to end against the real files this
test produced: `adapters/codex.py`'s existing `parse()`, **completely unchanged**, already extracts
a sub-agent's own rollout file correctly — `nyxloom extract <that child rollout file>` worked
immediately, no code change needed (its `UserMessage`/`AgentMessage`/`FileChange` records are
schema-identical to a normal session's). So Codex's targeting story converges with Claude Code's
and opencode's exactly as this entry's design section predicted it structurally could, once real
data existed to check against: point `path` at the specific rollout file, no flag needed. The one
gap that turns out to be real and shared across **all three** adapters, not just opencode, is
discovery — nothing yet lists a session's family of files/rows and their lineage without already
knowing a child id/thread id. `adapters/codex.py`'s docstring is updated in place with this
correction (own conventions there: correct, don't silently delete the wrong claim).

**This directly answers the operator's very next question** ("we need to know which sessions
exist — session-stats? session-analysis? extract-report?"): the discovery gap is real and now
confirmed identical in shape across all three adapters (walk siblings under one root id, surface
parent/depth/nickname-or-description), which argues for ONE adapter-generic verb — not a
per-format bolt-on, and not folded into `session-stats` (which is inherently single-session
cost/timeline, requires already knowing the target) or an `extract-report` (which would report on
one extraction's OUTPUT, a different question from "what exists to target"). Not yet built — this
paragraph is the recommendation made, not a shipped verb.

**SHIPPED same day, operator direction on naming**: `nyxloom extract-sessions <path>` (new verb;
`session_extract/sessions.py`'s `SessionNode`/`list_agents()`/`render_tree()`, each adapter's own
`list_agents(path)` doing the real per-CLI walk). `session-stats` renamed to `nyxloom extract-report`
(behavior unchanged) for a consistent `extract-*` verb family alongside it — the naming asks
("session-analysis? extract-report, should it also read a lossless dump?") resolved simpler than
the open question implied: `extract-report` stays exactly what `session-stats` already was
(cost/timeline on raw session content), and `extract-sessions` is the new, separate discovery
verb; no verb reports on an extraction's OUTPUT (that idea is still just noted above, not built).

Real-data verification while building it surfaced one more correction, this time to E-015's OWN
Codex bullet above: the live `spawn_agent` test's rollout files, re-examined for this verb, show
`session_meta.payload.source` is a **plain string** (`"exec"`) for a real top-level/root session
and only an object (`{"subagent": {"thread_spawn": {...}}}`) for a real sub-agent's own file — not
consistently one shape, caught by a real `AttributeError` when `list_agents()`'s first version
assumed `.source` was always a dict. `adapters/codex.py`'s `list_agents()` guards this explicitly
now (`isinstance(raw_source, dict)`), and its comment there is the load-bearing record of the fact,
not just this doc entry.

All three adapters' `list_agents()` verified end to end against real local data, not synthetic
fixtures alone: Claude Code against the same real 36-subagent, 2-level-nested session used to
validate the toolUseId cross-reference design above (output matched the hand-verified lineage
exactly, both queried from the top-level file and from a leaf sub-agent file); Codex against the
real family this entry's live test produced; opencode against the real local 935MB store (72
sessions, 24 forked, real `title`/`agent` columns richer than this file's earlier opencode notes
assumed — `adapters/opencode.py`'s module docstring is updated in place with the full real schema).
`session_extract` test suite: green (`tests/test_cli_extract.py`'s new `extract-sessions`/renamed
`extract-report` tests, `tests/test_cli_help.py`).

**Same-day follow-up (2026-09-11, operator-reported real repro): `extract-sessions <path>` didn't
support a DIRECTORY of many sessions.** Pointing it at a Claude Code project directory
(`~/.claude/projects/<project>/`, holding one top-level `*.jsonl` per session -- exactly the
natural "what's in this project" invocation the whole verb exists for) failed outright ("could not
detect a session-log format" -- an error about ONE file's content, on a path that isn't one).
Fixed in `sessions.py`'s `list_agents()`: a directory that isn't an opencode store (already
handled) is now treated as a project/sessions root -- every top-level Claude Code `*.jsonl` found
directly in it, or (if none) every Codex `rollout-*.jsonl` found anywhere under it, contributes its
own family to one combined forest. Verified against real local data both ways: `~/.claude/projects/
-workspaces-vbpub` (802 output lines, every top-level session plus its own subagent tree) and the
exact literal path the operator's own repro used, `~/.claude/projects/-workspaces-dstdns` (and its
trailing-slash variant). Also handles the one-level-too-high mistake the same repro made
(`~/.claude/projects` itself, the parent of every project) with a real, cheap hint rather than a
dead end: if nothing is found directly in the given directory but a subdirectory one level down
has sessions, the error names up to three real candidates.

**Same session, broader ask: a full-CLI text audit ("perspective of a 3rd party user"), not just
this package.** Concrete trigger: the operator asked "what is `project`?" after `nyxloom events`
demanded a positional `project` with no explanation -- a real, structural confusion this whole CLI
invites, not a wording nit. nyxloom bundles two unrelated ID/path vocabularies behind one binary:
a registered-project-id registry (`nyxloom project add <id> <root>`, used by the "project &
workflow lifecycle"/"knowledge & backlog" verb groups) and, entirely separately, raw on-disk
session-log files from a coding-agent CLI (the `extract-*` family's own `path`). Both "look like a
thing you point a command at," so the same bare word/no-explanation pattern that broke down for
`extract-sessions` (see E-015's main body above) was present -- worse, in fact -- across ~15 other
verbs. Fixed CLI-wide: every session-log positional now carries an explicit `SESSION_LOG` metavar
plus one shared, detailed help string (`_SESSION_LOG_HELP` in `cli.py`) explicitly saying what it
is NOT ("NOT a nyxloom registered project id"); every project-id positional/flag now carries
`PROJECT_ID` plus a shared cross-reference (`_PROJECT_ID_HELP`, "see `nyxloom project list`");
`TASK_ID`/`DECISION_ID`/`INTAKE_ID`/`ENTRY_ID`/`INBOX_ID`/`PROJECT_ROOT`/`PROJECT_FOLDER`/
`HANDOFF_FILE` similarly, each cross-referencing where that id actually comes from (verified
against real command behavior, not guessed -- e.g. `lint`'s undocumented "omit path entirely to
lint every registered project" default, `backlog`'s `--project` resolving via filesystem walk-up
independent of the registry unlike every other verb, `doctor`/`status`/`tick`'s "--project omitted
means every registered project"). Several previously help-less flags (`finding record`'s `--kind`/
`--severity`/`--task-id`, `backlog new`'s type/severity/component/etc.) got real help text too.
Along the way, caught and fixed a second, unrelated asymmetry while spot-checking real `--help`
output: the per-subcommand version banner (`_sub.description = f"nyxloom {version}"`, 2026-09-10)
only ever walked TOP-level verbs, so `nyxloom project add --help` / `nyxloom backlog new --help`
and every other nested sub-subcommand silently never got it -- now applied recursively via each
subparser's own private `_subparsers` attribute. `nyxloom-trove/reports/CORE-REDESIGN-OWNERSHIP-
INVENTORY-2026-08-02.md`'s `cli.py` row re-measured (2,843 -> 3,225 lines) per that document's own
convention. Full `tests/` suite green after the rewrite (two exact-string test fixes needed:
`test_init_missing_project_folder_exits_2`, `test_subcommand_missing_required_arg_shows_only_its_
own_error`, both now asserting the new uppercase metavars).

## E-016 · 2026-09-11 · dstdns live evidence for §3's "children do not survive a process boundary"
## — a WEDGED (not dead) Agent-tool child, and an extract-after-autocompact null result

**Context, so this isn't read as reinventing `design-controller-checkpoint-reset.md`'s already-thorough
work:** the dstdns operator, mid-session, proposed forcing an external checkpoint/resume cycle for a
long-running agent via a literal `sleep 60; claude --resume <sid> < <prompt> &` — independently arriving
at roughly Architecture B's shape (`design-controller-checkpoint-reset.md` §2). This entry does not
re-derive A/A2/B/C or the V5.x plan; it adds two concrete, freshly-observed dstdns data points that
sharpen two specific open edges of that existing design: the exact shape §3 calls "children do not
survive a process boundary" takes when it's the CHILD's own turn that gets stuck (not the controller's),
and a timing constraint on Architecture C (and any `nyxloom extract`-based checkpoint) that wasn't yet
measured.

**Finding 1 — a WEDGED child is a harder-to-detect failure than a DEAD one, and it's now been observed
7 times.** §3 frames the child-survival problem as children dying with the parent process (F11: "not
even addressable afterwards"). The dstdns pipeline (`docs/ai-dev/core-workflow-controller-2026-08`
lineage, `feedback-subagent-monitor-on-own-gate-can-silently-never-fire.md` in dstdns's own Claude Code
memory) has been hitting a related but distinct failure repeatedly: an Agent-tool CHILD backgrounds a
long-running command **inside its own turn** (its `run-gate` gate invocation, via `Monitor` or `Bash
run_in_background`), then ends its turn saying some variant of "I'll wait for the background
notification." The child does **not** die — it's still a live, listed agent (`ListAgents` shows it,
its transcript file exists and is well-formed) — but its own turn-loop is over, and the completion
notification for the background task it started routes to the DISPATCHING session (the controller),
never back into the child's own context, because nothing re-invokes a subagent's turn just because one
of its background children finished; only an explicit `SendMessage` does. From the controller's side
this reads as "still working" indefinitely — worse than F11's clean death, because there is no external
signal (no exit, no crash) that anything is wrong; the only tell is the absence of new commits/output
against elapsed wall-clock time, which requires the controller to actively suspect and go verify
(`ps aux`, a log tail, the worktree's own `.assay/*.json` verdict timestamps) rather than being told.

Documented incidents, all in dstdns's own controller memory (`feedback-subagent-monitor-on-own-gate-
can-silently-never-fire.md`): 7 occurrences (P164, P169, P102, P93 ×2, P175, P183) across roughly three
weeks, recovered each time only because the controller happened to check rather than trust the child's
silence. The fix that finally held (P184, 2026-09-11, two consecutive dispatches — implementer and a
fresh code reviewer — both clean, zero recurrence): the dispatch prompt must contain the **literal,
standalone** sentence "run this as a single blocking foreground call … never background it and end your
turn expecting a notification; nothing will wake you back up" — and critically, this can't be left to
being *remembered*; the working fix was a **mechanical pre-dispatch check** (grep the drafted prompt
text itself for "never background" before calling the Agent tool, add it if absent) after the same
sentence, already present in memory across two prior incidents, still failed to make it into a dispatch
prompt from memory alone under time pressure. This is the practical, load-bearing version of §3's
Option 1 ("join before cutting") applied one level down — not the controller joining its own children
before a checkpoint, but the CHILD itself never being allowed to create an unjoined background grandchild
in the first place. **Simplest fix, and probably the right general rule for the whole B46 design**: a
subagent has nothing else useful to do while its own gate runs anyway, so backgrounding buys it nothing
and costs the whole remaining dispatch if it then stops — a single blocking foreground call inside the
child's own turn sidesteps the entire "how does a child get woken up" problem for THIS class of
long-running-command wait, without needing any external watchdog, `-p --resume`, or fork mechanism at
all. Worth folding into whatever B46/nyxloomd dispatch-prompt template eventually exists: this is a
checklist item at prompt-construction time, not a runtime mechanism.

**Finding 2 — `nyxloom extract` immediately after a harness auto-compaction is a near-zero-value no-op,
which bounds when an extract-based checkpoint (Architecture C, or any B46 "checkpoint on request"
service) is worth invoking.** Live observation, same dstdns session: `nyxloom extract` run on the
session's own transcript, requested mid-conversation, returned only ~10 lines — because the harness's
own automatic compaction had already fired first and replaced almost the entire prior history with a
single `[compact summary]` marker, leaving very little granular detail for `extract` to further
condense. This is not a malfunction in either mechanism; it's the correct, expected composition: harness
auto-compaction already did the heavy lifting, and `extract` only adds value against an UNCOMPACTED
transcript — contrasted directly in the same session against `extract`'s first real use (P183's carve
dispatch), run on a full pre-compaction narrative, which produced a genuinely useful 457-line
orientation file.

**Consequence for the design:** any external checkpoint trigger built around `nyxloom extract` (C's
snapshot-fork chain, or a B46 "run compaction externally on request" service) only has something worth
extracting if it fires **before** the harness's own auto-compact threshold destroys the fine-grained
detail — i.e., proactively, at the agent's own semantic-boundary ARM point (dstdns `CLAUDE.md`'s
"Long-running agent context discipline": ARM ~250k context/~110 tool calls, CUT at the next coherent
boundary), not reactively once a session has already grown large enough that the harness stepped in on
its own. A trigger that fires later than the harness's own threshold is strictly dominated by just
letting the harness auto-compact for free. This argues for the external trigger being **event/threshold-
driven off the same signals the in-session checkpoint rule already watches** (context size, tool-call
count, or the coherent-boundary events named there: green gate, commit landed, LOG/REPORT written) —
which is the same direction §4's V5.2 (`Stop` hook + `background_tasks`) and the existing "gate on
`claude agents --json status: idle`" (F10, cited against A2/V5.6) already point, not a new primitive.
It also directly answers the operator's specific proposed mechanism (`sleep 60; claude --resume … &`):
a blind fixed-delay sleep is the wrong shape regardless of which architecture (A2/B/C) it's wired into,
for two independent reasons already named elsewhere in this doc — it can't know if it's landing on a
*coherent* boundary (the checkpoint rule's own "never mid-item, never on a red gate" constraint), and an
external `-p --resume` racing a still-live session risks the exact corruption V5.6 already exists to
test for. The mechanism the operator wants (external, discipline-enforcing, not dependent on the agent
remembering) is sound and is already Architecture B/A2's whole premise; what needs to change from the
raw shell one-liner is *only* the trigger condition — idle/boundary-gated, per F10/V5.2, never a bare
`sleep N` guess.

**Status:** both findings are evidence/analysis, not new code. Finding 1's fix (mechanical pre-dispatch
grep for the "never background" sentence) is live practice in dstdns's controller workflow as of
2026-09-11, not yet generalized into a nyxloomd/B46 dispatch-prompt template. Finding 2 changes no
existing recommendation in `design-controller-checkpoint-reset.md` §5 — it adds a concrete "why the
trigger must be proactive, not reactive" argument for the idle/boundary-gating that section (and V5.2/
F10) already calls for.

## E-017 · 2026-09-12 · session-log location, presentation, and live following

**Problem.** The extraction tool had three separate operator-facing gaps:
session IDs are useful after a terminal restart but the corresponding files
are buried under harness-specific paths; a plain delimited brief is useful as
an input artifact but awkward to read; and a user watching several agent panes
has no way to keep one extracted stream visible or be told that it needs
attention. These are one product surface, not three unrelated parsers: each
starts from the same raw session log and must preserve the extraction's
existing correctness boundaries.

**Decision: resolve IDs strictly, with no invented fallback.** Every
`extract-*` session-log positional accepts an existing path or a bare Claude
Code/Codex UUID, Claude Code sub-agent ID, or opencode session ID. The resolver
searches the harness's authoritative locations and returns exactly one match;
zero matches and multiple matches are errors that explain how to disambiguate.
The cwd-matching Claude project directory is checked first as a speed
optimization, but a unique result is the correctness condition. A guessed
"nearest" session would be especially dangerous for a resume brief, where a
valid-looking extraction from the wrong conversation is worse than a refusal.

Codex homes are separate namespaces. Bare lookup follows the active
`CODEX_HOME` (or the default `~/.codex`), includes the default and discoverable
local `~/.codex*` profiles, and treats every matching rollout as a candidate.
Therefore a UUID present in both `~/.codex` and `~/.codex2` is ambiguous and
must be disambiguated with the full rollout path. `CODEX_HOME` identifies the
home to inspect; it does not weaken the exactly-one-match rule.

**Codex identity/storage evidence (source inspection, 2026-09-18).** In the
installed Codex CLI 0.154.0 (`rust-v0.154.0`), a normal thread ID is
`Uuid::now_v7()`: UUIDv7 contains the current millisecond timestamp, OS-random
material, and a process-local monotonic counter. The ordinary rollout recorder
derives its `session_id` from that thread ID, writes the same value as
`session_meta.payload.id` and `payload.session_id`, and puts the thread ID in
`rollout-<local-second>-<id>.jsonl`. This makes independent cross-process
collisions extraordinarily unlikely, but does not create a global uniqueness
lock across homes.

The source also makes the collision consequence load-bearing: new-rollout
opening uses `append(true).create(true)` and has no existence-check/retry loop.
An already existing path is appended to, so two live profiles sharing a
`sessions` directory can produce one mixed JSONL stream. Their per-home writer
locks do not coordinate. A filename rename alone cannot change the embedded
identity or the state/index references, so it is not a supported way to
repair or migrate an ID.

For a live process, inspect the Codex process's command line for
`codex resume <SESSION_ID>` and its `CODEX_HOME`, but treat that argument as
the launch/resume target only: an interactive process can later switch to a
new thread. The currently active identity is corroborated by the rollout path
held by `/proc/<pid>/fd` and that file's first `session_meta` `id`/`session_id`.
Do not infer the ID from “newest file” when subagents or multiple profiles are
active. This is an operational diagnostic, not a new resolver fallback.

**Decision: keep reading and copying as opposite render modes.**
`--render-markdown` uses Rich per prose block, leaving nyxloom's separators,
gap notes, stop notes, and machine-readable marker footer untouched. It is for
human reading and consumes markdown syntax. `--highlight` uses Pygments to
color markdown source while retaining every source character, so a copied
follow stream remains valid markdown. A single whole-output renderer was
rejected because it would reinterpret or erase the scaffolding and footer that
`--since-file` reads back.

**Decision: make following a flag on both existing dump verbs.**
`extract --follow` applies the existing per-event selection predicate to new
records; `extract-lossless --follow` keeps every new prose/thinking block.
The one-shot result is printed first, then files are tailed by byte offset and
opencode is queried by its indexed `(time_created, id)` cursor. Complete JSONL
lines are the commit boundary, partial lines are retained, and rotation or
truncation reopens from zero. Opencode holds back the newest row because its
parts can arrive after the message row. The score rule's pause bonus requires
one pending assistant event when its keep/drop decision genuinely depends on
the next event; stable long/finding/checkpoint decisions are not delayed.

The file tailer reads the appended payload on growth plus only bounded
prefix/tail fingerprints as needed for rewrite detection; unchanged polls read
no content. It never performs a whole-file rescan.

**Decision: active follow failures are not idle polls.** A path missing before
the first successful open remains a legitimate startup state: the tailer can
wait for a producer that has not created the session file yet. Once it owns an
open handle, however, a failed `stat()` cannot distinguish disappearance,
permission loss, and other metadata I/O failure from “there is no new
content”. `JsonlTailer` therefore raises `FollowSourceError`; the CLI reports
the precise `error:` diagnostic and exits 1. This fail-closed boundary keeps a
broken active stream from waiting forever while looking healthy to a consumer.

The fixed-span handoff transform is intentionally not part of the live
surface: `--strip-stale-wakeups` collapses a trailing run only after the
complete selected span is known. Applying it incrementally would require
revising already-emitted output when a later wakeup arrives, so the exact
combination `extract --follow --strip-stale-wakeups` is rejected before phase
one instead of silently approximating or diverging. Redaction has a different
shape: it is an independent per-event transform, so `extract --follow`
applies `--redact-pattern` to live output; `extract-lossless` stays verbatim
and rejects `--redact-pattern`.

A standalone `extract-follow` verb was rejected: it would need a second copy of
selection and rendering rules and would drift from `extract` or
`extract-lossless`. Repeatedly invoking the existing lossless dumper was also
rejected after measuring that it rescans the whole growing file from byte zero
on every poll. The implementation's regression test and live `strace`
verification pin the forward-only read behavior.

**Decision: attention is typed, opt-in, and honest about schema gaps.** The
signals are `interview_pending` (Claude Code's unmatched
`AskUserQuestion`), `checkpoint_detected` (the real extractor score, or the
documented shape-score fallback in lossless mode), and opt-in `long_block`.
Codex and opencode do not get a guessed interview signal because their current
schemas provide no verified equivalent. Delivery is separate from detection:
`--bell` writes to stderr, `--on-attention` receives typed environment
variables, and `--notify-project` is an explicit exception allowing a short
flagged-text excerpt in the configured notification. Follow is incompatible
with finite-output assumptions such as `--json`, `--until`, and trailing task
instructions, so those combinations refuse instead of silently doing less.

**Status:** shipped in the session-extract wave. The implementation and
consumer-facing examples are documented in
[`src/nyxloom/session_extract/README.md`](../src/nyxloom/session_extract/README.md)
and [`docs/CONSUMERS.md`](CONSUMERS.md); the product surface above is the
short description, while this entry records the rationale and rejected
alternatives.

---

## Pointer · 2026-09-18 · follow-on design doc: session self-introspection + a process/resource registry

A live dstdns wave (Wave B2 T1, six real parallel implementers, session
`01HSSw2AWAN69Fg7fLQLJmMn`) hit, in production, in one session: agents
guessing their own context size with no real measurement available to them
(confirmed by direct JSONL inspection — the `usage` block never surfaces as
model-visible text); a subagent's self-armed `Monitor` on its own gate
silently never firing (53 minutes of dead time, found only by file-mtime
forensics — the exact failure mode `subagent-monitor-on-own-gate-can-silently-
never-fire` warns about, recurring live); and an exact, quantified
`nyxloom extract --profile manual_fresh` truncation risk
(`max_words=8_000` is the only live stop condition — checkpoints/lifecycle
markers are both effectively disabled in that profile — so a long enough
session will start dropping its own oldest content, the original dispatch
prompt, first). Full incident writeup, proposed `nyxloom session-context`
verb, and a proposed centralized process/resource-registry service (with
alternatives considered and a phased implementation plan) are in
[`design-session-introspection-and-process-registry.md`](design-session-introspection-and-process-registry.md) —
not started, captured for later revisiting.

## E-018 (proposed, not yet run) · recon-agent-driven orientation packs, replacing hand-authored curation heuristics

Surfaced by the operator (2026-09-22) directly in response to E-006/NL-19's own
findings: `pack.py`'s read-list is derived from a FIXED set of mechanical rules
against handoff structure (scope.touch → full file, "Context to read first" →
slice, `decisions.md` D-refs → D-section slice, gate-adjacent artifacts →
always-include). That rule set has already needed five documented extensions
(E-002 addenda 4–7) and still produces real cost blowups with no ceiling — P194's
protected core alone measured ~660k tokens before any `--extra` additions,
substantially because `decisions.md` grows unboundedly and "scope.touch → full
file" has no size cap. The operator's framing: "our python pack script can only
be so smart making mechanical assumptions. packing large files might be a bad
idea as well."

**Hypothesis**: a cheap, disposable model (Haiku) given the same handoff and
instructed to explore only — read/search/grep whatever it judges necessary to
be "ready to implement," then stop without editing anything — will produce a
MORE ACCURATE curation signal than a fixed heuristic set, because it is doing
real task-relevance judgment (even if a shallower one than the eventual
Sonnet/Opus implementer would make) at a small fraction of the cost. Crucially,
this needs no new capture mechanism: a dispatched Agent-tool subagent's own
transcript already persists independently (E-015) and is directly readable by
`jsonl-metrics.py compute_readset()` — once that function is extended to see
native Grep/Glob tool_use blocks, a gap already named in NL-19 and now doubly
motivated by this experiment.

**Proposed protocol**:
1. Dispatch a Haiku "recon" agent with the handoff (no scope.touch heuristics,
   no pre-built pack) and an explicit contract: explore only, never Edit/Write,
   emit a clear terminal signal ("ready to implement") when done — mirroring
   this project's existing BLOCKED/`escalate_if` convention for a structured
   stop condition rather than an ad-hoc one.
2. New `pack.py` build mode, `pack.py build --from-transcript <recon-jsonl>
   --role implementer`: run the (Grep/Glob-extended) readset extraction against
   the recon transcript instead of the handoff-heuristic derivation, and
   assemble the pack from those files (still verbatim, still zero model tokens
   at assembly time — only the recon PASS spends model tokens, cheaply).
3. Dispatch the real implementer with that pack.
4. Optional lever, not required for step 1–3 to be worth trying: a single
   no-op call with the assembled pack loaded primes a cache snapshot; future
   agents on a SIMILAR task fork from that snapshot instead of re-paying the
   read cost. This is not a new mechanism — it's the already-validated B1
   orientation-snapshot-fork pattern (`design-context-lifecycle.md`, V3/V4
   addenda in this doc) — the only new part is that the snapshot's CONTENT
   would be recon-agent-sourced rather than hand-curated.

**Costs/risks, named rather than hidden**: a cheap model may explore less
thoroughly than the real implementer needs — a recon trace is a plausible
FLOOR on what's needed, not a ceiling, and could systematically miss what a
human-authored heuristic reliably catches (e.g., scope.touch's guarantee that
every edit target is present). It adds one sequential dispatch and wall-clock
hop per package. MCP tool use during recon is plausible in principle (the
operator's own suggestion) but no MCP server currently attached to this
project is relevant to dstdns codebase exploration (pwmcp is browser/UI
testing only) — noted as forward-looking, not load-bearing today.

**Oracle / what a result would change**: on a matched pair of similar-
complexity packages, compare (a) today's handoff-heuristic pack against (b) a
recon-agent-derived pack, using `pack.py score` (non-authoritative alone — see
its own documented limitations, `vbpub@67aa8794`) PLUS an outcome measure: does
the real implementer's own subsequent Read/Grep footprint on already-packed
files shrink, and does its `jsonl-metrics.py curve`/`cmd_boundaries` context-
growth/checkpoint profile improve. High overlap between the recon-derived
read-list and what the real implementer independently needed, plus a
measurably lower follow-up-read count, would make this a real replacement
candidate. A recon trace dominated by cheap-model noise (speculative reads it
didn't need) or misses on files the heuristic reliably catches would be a
genuine negative result worth recording as such, not silently dropped.

**Status**: not run. Blocked on the operator's own current directive
(2026-09-22): pack-orientation is PAUSED for all live dispatches — see the
dstdns `nyxloom-dispatch` skill's pause note — pending exactly this kind of
improved mechanism or a decision not to pursue one. Tracked as nyxloom
backlog feature `NL-21` (`nyxloom-trove/backlog/NL-21-...md`).

## E-019 (proposed, not yet run) · surface a tool_use's own natural-language intent instead of discarding all tool activity as noise

Surfaced the same session as E-018, a related but distinct idea: `nyxloom
extract`'s `session_extract` module discards ALL tool_use/tool_result content
by explicit design — its own `EventKind` docstring states "Adapters never
emit a kind for tool_use/tool_result content that isn't one of the above ...
that's the noise this whole tool exists to discard" (`session_extract/
events.py`), and every dropped run of calls collapses into a bare `"[gap: N
records omitted]"` count (`session_extract/render.py`) with no attempt to
characterize WHAT happened in the gap. The operator's framing: "a mechanical
tool cannot interpret and summarize what a tool call was and its result" —
true in general, and the deliberate reason `session_extract` draws its line
where it does.

**But it is not true for every tool call, and where the signal exists it is
already unused.** Claude Code's own Bash-tool schema carries a `description`
param ("Clear, concise description of what this command does in active
voice") and the Task/Agent tool likewise carries a short `description` — a
schema-level intent field is real. **Correction (operator caught an
overclaim, 2026-09-22): this is NOT universally filled.** First pass sampled
one transcript and found 100%; a full-corpus check (152 files — this
session's own top-level JSONL plus all 151 subagent transcripts, 16,738
total Bash `tool_use` blocks) found only **70.6% (11,816) carry a non-empty
`description`; 29.4% (4,922) have the field missing entirely** — never
present-but-blank, strictly all-or-nothing per call. Root cause not
investigated (no verified explanation for the omitted 29.4% — do not assume
one). Sampled real filled values: "Verify test-runner lane collects
tests/config", "Confirm O2 coverage and size delta", etc. — genuinely
legible, human-authored intent strings, sitting in the raw JSONL right now
for ~7 in 10 calls, that `session_extract` currently throws away along with
everything else in a gap.

**A working precedent for the general shape already exists in this very
project** (and independently in another repo the operator pointed at,
`netcup-api-filter/.vscode/{copilot-plan,copilot-cmd}.sh` — same pattern,
different repo): dstdns's own `.vscode/copilot-cmd.sh` wrapper, built for a
policy-constrained shell-command agent, sources `COPILOT_PLAN` (the intent)
and `COPILOT_EXEC` (the command) from `copilot-plan.sh` and echoes both to the
same stdout stream (`[PLAN] ...` then `[EXEC] ...`) before running the
command. Not currently in Claude Code's own Bash-tool code path (Claude Code
invokes bash directly, not through this wrapper) — but it is direct, already-
working proof that "annotate intent alongside the action, mechanically
legible" is a pattern this project already trusts for at least one other
agent.

**A related empirical check, relevant to E-006/NL-19's `score` critique**:
grepped all 151 top-level subagent transcripts under this session's own
`subagents/` directory for native `Grep`/`Glob` tool_use — zero hits; every
one of the 151 that searched at all did so via Bash-shelled `grep`/`find`
instead. So `jsonl-metrics.py`'s Grep/Glob blind spot (`pack.py score`
limitation #1, `vbpub@67aa8794`) is a real code-level gap but has not, so far,
caused any actual measurement error in THIS project's own corpus — worth
re-checking if agent tool-use habits shift, not urgent to fix on that basis
alone.

**Proposal**: extend `session_extract`'s selection to optionally KEEP a
Bash/Task tool_use's own `description` as a new lightweight `EventKind` (e.g.
`TOOL_INTENT`) instead of folding it into the anonymous gap count — one short
string per call, not the full tool_use/tool_result payload, so it stays
cheap. A rendered gap could then read "[gap: 20 records omitted — intents:
Verify test-runner lane collects tests/config; Confirm O2 coverage and size
delta; ...]" instead of a bare count. Read/Edit/Write/Grep/Glob have no
free-text intent field today, so calls of those kinds would still collapse to
a bare count unless a future Claude Code version adds one, or dstdns's own
agents are asked to state intent in adjacent assistant text as a behavioral
convention rather than a schema change.

**Oracle**: does a rendered gap block with intents attached actually help a
human (or a downstream mechanical tool) answer "what happened here" better
than a bare count, tested against one of this project's own real long
Bash-heavy gap segments, rendered both ways side by side.

**Status**: not run, not built. Smaller and lower-risk than E-018 — touches
`session_extract` only, does not depend on the pack-orientation pause and
could proceed independently of it. Tracked as nyxloom backlog feature `NL-22`
(`nyxloom-trove/backlog/NL-22-...md`).

## E-020 · 2026-10-06 · who stopped a subagent decides whether it can be resumed; successor-from-transcript SHIPPED

**Method and versions.** Claude Code 2.1.290; controller Opus 5.5; probes Sonnet 5.5
general-purpose subagents dispatched with `run_in_background`. Each probe was told a nonce in its
prompt (never to write it down); recall after resume = context survived. Cache numbers are
`cache_creation` (cw) / `cache_read` (cr) from the resumed turn's usage in the agent's own
transcript. Evidence (controller scratchpad, not in the repo): `resume-exp/evidence.md`,
`resume-exp/intent-exp.md`.

**Resume matrix.**

| Probe | Setup | Stop | SendMessage | Recall | Resumed-turn cache |
|---|---|---|---|---|---|
| P1 | no tools, completed | none | resumes, same agentId | correct | cw ~21.6k (miss) |
| P2 | no tools, completed | TaskStop: "is not running (completed)" | resumes | correct | cw ~21.6k (miss) |
| P3b | foreground python sleep | TaskStop mid-run, "stopped by Claude", child gone | resumes | correct | cw 372 / cr 38.4k (hit) |
| P4 | background sleep, turn ended | TaskStop, child gone | resumes | correct | cw 96 / cr 40.5k (hit) |
| P5 | foreground python sleep | stopped by the USER from the task list | REFUSED: "stopped by the user and was not resumed. Treat its work as cancelled; only start a new agent for it if the user explicitly asks." | n/a | n/a |

(P3 was invalid: the harness blocked a bare `sleep 300`; re-run as P3b.)

- **TaskStop = resumable, 2/2 real stops (P3b, P4) plus 2 completed-agent resumes (P1, P2), context
  intact.** (Originally recorded as "4/4"; corrected below: only P3b and P4 were stops.) Not a transcript property: the agent's own
  transcript renders BOTH kinds of stop identically (tool_result "The user doesn't want to proceed
  with this tool use... rejected" + "[Request interrupted by user for tool use]"), so the agent
  believes the user declined. The only distinction is the sidecar `.meta.json`
  `"stoppedByUser": true` (P5) and the harness-side refusal, a policy keyed on WHO stopped it.
- **User stop = not resumable by anyone.** The operator found no UI path to open or message a
  stopped subagent; `/list-agents` shows only RUNNING subagents, anonymously
  ("[running] general-purpose, started Nm ago"). The transcript file survives, so the only
  recovery is a fresh successor primed from it. That is what this package ships.
- **Cache.** P1/P2 (zero tools) missed and re-wrote a ~21.5k agent-specific prefix; P3b/P4 (one
  tool call each) hit. n=2 per shape, unexplained, repeat needed (NL-32).
- **`claude attach/respawn/agents` are for `--bg` sessions, not Agent-tool subagents.**
  `claude --help` (2.1.290): attach takes the short id that `claude --bg` prints. `claude agents
  --json --all` listed 4 background sessions plus interactive sessions and none of P1-P7. A
  `claude-code-guide` docs agent answered that they cover subagents (while saying the docs do not
  state it); that was wrong. E-015's claim and the user-global note that subagents are resumable via
  attach/respawn are therefore corrected (E-015 in place, repo `CLAUDE.md`).
- **Bash `description` (intent) fill rate** (feeds `--tool-calls intent`): trivial short prompts,
  5/5 on both Sonnet and Opus with or without a rule. Realistic rule-heavy dispatch prompts
  (context + rules block + `cd ... &&` compounds): 0/6 without a rule, 6/6 with one line ("Every
  Bash tool call MUST set the tool's `description` parameter ... a successor reads these");
  four real lanes without the line: 0/135 (0/141 with the 6). Descriptions written under the rule
  include the "why". n is one realistic pair; re-measure on the next real wave (NL-32). Adopted as
  a standing line in the nyxloom-dispatch checklists.

**OPEN (not tested, do not infer):** (1) host / Claude Code restart: P6 `a6aa06aa949843fa8`
(completed) and P7 `ad441305d9912cded` (running) were prepared, the operator quit/restart step was
not done; (2) Ctrl-C in the MAIN controller session, which stops all subagents: unknown whether it
counts as a user stop. Both in NL-32. An upstream request is NL-34.

**What the package shipped (nyxloom-successor-2026-10).** `nyxloom extract` gained
`--tool-calls none|intent|intent-or-call|call` (the old `--show-tool-calls` /
`--show-tool-call-intent` remain as deprecated aliases with identical output), `--tool-errors
show|hide` (default show; failed results rendered regardless of the call mode), a whole-session
ledger with an external-effects bucket (configurable `--effect-pattern`; defaults, see
`DEFAULT_EFFECT_PATTERNS` in `shellcmd.py`: git push/merge/rebase/reset --hard/tag, systemctl
state changes, apt/dpkg installs and removals, docker rm/stop/kill/run/restart and volume/network/
image rm, mutating curl, the netcup-style create/delete/attach-iso/power/install-host/boot-order
verbs, plus scp uploads; ssh itself is NOT an effect), `--stop-state`
(cause from `.meta.json`, in-flight call, last intent; interrupt records classified as STOP, no
longer `OPERATOR:`), and `--successor-brief` (header, verbatim original brief, later turns,
timeline, ledger, stop state, `--order`). Per the operator's decision there is NO redaction
feature: the extract is agnostic and summarizes what the transcript already contains. Skill:
`.claude/skills/nyxloom-successor/SKILL.md`. Limits and the real-lane size measurement are in
`nyxloom-trove/reports/nyxloom-SUCCESSOR-2026-10-REPORT.md`. Claude-Code adapter only (NL-31).

**E-020 corrections and follow-up measurements (2026-10-06, Claude Code 2.1.289/2.1.290).**
- Resume counts, restated precisely: TaskStop on a RUNNING agent was exercised twice
  (P3b and P4, 2/2 resumed with context intact); the two completed-agent resumes (P1, P2) are
  a different case (TaskStop reports "not running (completed)", SendMessage resumes). The earlier
  "4/4" pools both cases; only 2 of them are real stops. P5 (user stop) is the only refusal.
- Bash `description` with the standing rule line: 45/45 on a real implementer
  (`acf92723eb6a53199`), against 0/141 without the rule in earlier real lanes.
- Edit/Write intent has no schema field. Free-text `Intent:` line pairing, three probes:
  no rule 0/3; "Intent line before every Edit" 1/3 (the agent batched three edits under one
  line); strict "one Edit/Write per message + Intent line" 5/5. Pairing in the extract is
  best-effort (blocks of one assistant message share `message.id`).
- A PreToolUse hook cannot enforce it: the in-flight message is not yet in the transcript
  (6/6), and in a second run the model wrote its Intent lines only in thinking (0/11 visible,
  thinking is not persisted) while claiming otherwise. Only a schema field is reliable: filed
  as NL-36 (MCP edit/write tool with a required `intent`).
- Consequence for docs: the git-ignored vbpub root `CLAUDE.md` was corrected by the controller by
  hand to the measured E-020 facts (it is not tracked, so no commit carries that fix).

## E-021 (RUN, results in the cohort record below) · voluntary yield + priming brief for pi implementers

**Result, 2026-12-18.** The heading above said "proposed, not yet run". It has run: 101+ `E021`
ledger lines are in `.controller-state/e021/ledger.log`, and the newest cohort is measured in
`.controller-state/ciu/reports/pi-lifecycle-analysis-20261218.md`. The protocol text below is kept
as written (it is the design); the cohort record that supersedes "proposed" is appended at the end
of this section, so a reader does not act on a stale status.

Operator directive, 2026-11-24 (P-plat-22d0, which amends P-plat-22d). The protocol's operational text is the paste
block, `.controller-state/platform/briefs/voluntary-yield-block.md` (block v2), and its helper `e021-pi-measure.py`
beside it. Both are controller state, i.e. git-ignored, so frozen copies of each block version are kept in
`.controller-state/e021/blocks/v<N>.md`, and every ledger line carries `block=` and `block_sha=` (see the iteration
loop).

**Why.** Long deepseek-pi implementer runs today stay in one thread until pi's auto-compaction, which fires at
`contextWindow - reserveTokens` = 328,000 - 16,384, about 311.6k (pi 1.6.0 `docs/compaction.md`,
`~/.pi/agent/models.json`). The tail is the expensive part, and quality drops there.

One real local session (helper `measure`) shows the scale:
- 1,635 requests and 1,682 tool calls, with a 312k peak;
- 4 compactions, which cost 665k input and 34k output of pi's own LLM calls;
- 287M cache-read tokens;
- the first productive edit at request 109 (tool call 166), at 240k context.

**Hypothesis.** Suppose the implementer chooses its own moment to yield at a semantic boundary, with no fixed
threshold, and writes a priming brief with 8 fixed sections:
- the position in the task;
- the worktree;
- key facts with `file:line`;
- the tool results still relied on, each with its re-derive command;
- decisions;
- failing tests;
- the next 3 actions;
- open questions.
Then a fresh successor that starts from the original brief plus that priming brief:
- reaches working state in far fewer tool calls than a cold start (about 20, per the P-plat-22d problem statement);
- makes the chain cheaper per unit of work than one long thread;
- does not raise rework.
The state lives in the priming brief and not in a running NOTES file or in git, because the agent knows what it will
need only at yield time.

**Arms**, on the deepseek-pi route, same model (`deepseek-v4.1-flash-eco`) and thinking (`max`, the pi-impl default,
`pi-impl.sh:192`):
- **Y (voluntary yield).** The brief carries the YIELD block. A successor starts as a NEW pi-impl run in the same
  worktree, with the SUCCESSOR block, the original brief and the priming brief. The original brief is a template that
  is re-rendered for each run's own name, priming-brief path and gauge.
- **C (same-thread continuation).** Today's behaviour: one run, with pi auto-compaction left on.

The helper reads `model=` and `thinking=` from each session's own `model_change` and `thinking_level_change`
entries. A pair counts only when both runs match on both.

Comparability:
- Pair packages from the same series, i.e. siblings of one burn-down list or fix wave, with similar brief size and
  touched-file count.
- Assign the arm before launch by alternation, never by a guess at the package's length.

**Instruments.**
- **Context size.** The agent cannot see it. pi exposes it only to the TUI footer, to extensions
  (`ctx.getContextUsage()`, `docs/extensions.md:1277`) and to RPC (`get_session_stats.contextUsage`,
  `docs/rpc-commands.md:556-567`); none of these reaches the model in `pi -p --mode json`.
- **The gauge.** The wrapper's live sidecar writes `latest_total_tokens` to `<run>.live` every 30 s (`pi-live.py:18,
  652`). The YIELD block lets the agent read it once per boundary, after each test or gate run, and otherwise about
  every 25 tool calls, so that the 250k hard cap can fire.
- **The ready moment.** It is a marker tool call, `echo E021-READY <run>; date -u +%FT%TZ`. The helper maps it to that
  request's context in the session JSONL (`$PI_SESSION_DIR/<ts>_<thread>.jsonl`, thread id in `<run>.thread`).
- **jsonl-metrics.** It cannot read pi sessions: `load_calls` and `iter_tool_uses` accept only `type: assistant` lines
  with Claude usage keys (`jsonl-metrics.py:106,123-126,146-155`). pi writes `type: message`, `message.role:
  assistant`, `usage.{input,cacheRead,cacheWrite,output}` and `toolCall` blocks `{name, arguments}`. The smallest
  addition is a pi branch in those two parsers. Until it lands, `measure --cc-out` writes a 0600, usage-only file
  (tool names, no inputs) for `curve`. `boundaries` and `readset` need tool inputs and results, so they do not apply.

**Metrics.**
- Per run, one `E021` ledger line:
  - `restart_ctx`, the first-request context;
  - `ready_ctx`, `ready_tools` and `ready_req` at the marker, plus the agent's own words (`felt=` in its READY line);
  - `edit_tools`, `edit_s` and `edit_tok` at the first productive edit, i.e. an edit or write inside the session's cwd,
    excluding the report and the `.prime.md`/`.state.md` files;
  - `end_ctx`, the yield size, with the agent's `gauge=` reading;
  - `in`, `cached`, `cwrite` and `out`, which include pi's compaction calls (also shown as `compact_in` and
    `compact_out`);
  - `compactions`.
- Per chain:
  - the chain cost, normalized with the jsonl-metrics weights (input 1.0, cache read 0.1, cache write 1.25, output
    5.0);
  - rework: review findings by severity and fix rounds (`E021-RV`), and churn (`E021-RW`).
- Churn has two terms:
  - `churn_commit`: lines added plus deleted over the chain's commits, minus the net diff, with binaries skipped. It
    holds for linear branches; a branch with merges clamps at 0.
  - `churn_yield`: `+` lines present in an earlier yield snapshot and absent from the final diff. At every yield the
    controller saves `git diff <base>` plus the untracked files (helper `snap`), because yields make no commit and
    rework between yields never reaches `git log`.
  C has no snapshots, so its churn is a lower bound relative to Y's. This bias works against Y and is conservative for
  adoption.
- Missed yields: CONTEXT-FULL, or a compaction in a Y run, without a YIELD line.
- Known blind spot: an edit made through `bash` (sed, a heredoc) is not counted as a productive edit. jsonl-metrics
  `extract_bash_writes` (`:1145`) is the later reuse.

**Method.** The exact commands are in the paste block, section 4:
1. Render the root template and launch it with `pi-impl.sh`.
2. Detect the final `YIELD run=` line in `<run>.last.txt`.
3. At a yield, run `snap`, then `check-prime`. `check-prime` verifies the 8 headings, the 24000-byte budget, and a
   value-based secret test against `~/.env.ai` and the secret-named env vars, plus a count of token shapes. It prints
   names and counts only and quarantines on a hit.
4. Compose the successor (SUCCESSOR block + root template + latest priming brief), re-render it for the successor's
   name, and launch `pi-impl.sh <wt> <prompt> <chain>-y<N>` in new mode.
5. Run `measure` on every run's session and append the line to `.controller-state/e021/ledger.log`.
6. Run `churn` after the review.
A chain has at most 3 yields; a successor that yields with no productive edit ends the chain.

**Analysis.**
- **Per protocol (primary):** pairs in which Y actually yielded at least once, and both runs passed a 150k peak. The
  150k filter is an analysis criterion; agents never see it.
- **Intention to treat:** Y runs that never yielded are reported separately and never pooled into the primary.
- **Pair ratio:** `R_cost = (Y normalized cost / Y final diff lines) / (C normalized cost / C final diff lines)`.
  Diff lines are `git diff --numstat <base>..<head>`, added plus deleted. `R_rework` is the same ratio for the H+M
  findings plus fix rounds.

**Decision rule**, over at least 3 per-protocol pairs:
- **Adopt** (YIELD block by default, agctl support next) when all of these hold:
  - median `R_cost` is 1.0 or less;
  - median `R_rework` is 1.0 or less;
  - the median successor `edit_tools` is 10 or fewer.
- **Drop** when median `R_rework` is above 1.0 over 3 or more pairs, or when MISMATCH readbacks or priming-brief
  rejections persist across two block versions.
- **Otherwise iterate.** A cheaper chain that comes with worse rework is not an adopt. With n=3 the rule detects only
  large effects, and it says so in the result.

**Iteration loop.**
- The YIELD and SUCCESSOR blocks are versioned together (`block v<N>` in both headings).
- Before any edit, the current version is copied to `briefs/voluntary-yield-block.v<N>.md` and to
  `.controller-state/e021/blocks/v<N>.md`. The controllers' `BLOCK` variable points at the frozen copy, from which
  the blocks are extracted and the hash is taken.
- A chain finishes on the version it started with.
- After every 3 Y chains, read the ledger and the successors' `felt=` lines, then change one thing per version: the
  schema, the budget, the trigger wording or the gauge cadence.
Add tool support only when the data names the need:
- 2 or more MISMATCH readbacks on worktree state: generate section 2 (Worktree) mechanically.
- Successors that spend more than 5 tool calls re-deriving results the brief cited: build the cited-tool-results
  helper of P-plat-22d section 4.
- A missed 250k cap: a pi extension that injects `ctx.getContextUsage()` into tool results (CONTEXT-ECONOMY.md
  section 3, untested).
- Repeated `--cc-out` use: the native pi parser in jsonl-metrics.

**Status.** Not run. Block v2 replaces the broadcast v1 (v1 had no per-run re-render, and its secret check printed
matches). Interim tooling lives in controller state; the native pi parser in jsonl-metrics and the agctl yield support
are not built.

### Cohort record — PLAN-2, measured 2026-12-18 (supersedes the "Not run" status above)

Seven runs: PKG-6, PKG-7, PKG-8 and their three successors, plus one steered PKG-9. Block v4
(`scripts/controller/implementer-yield-block.md`, `block_sha=b6fb3ca92d41`), route
`deepseek-pi-volker` route on the `opendesign` provider, model `deepseek-v4.1-flash-eco`. Full
analysis:
`.controller-state/ciu/reports/pi-lifecycle-analysis-20261218.md`.

- **Zero self-compactions in all seven** — verified three ways and independently: `type=compaction`
  appears in **53 of 843** stored sessions, so the idiom is live and the zero is real, not a blind
  grep.
- Three runs yielded voluntarily at **221k / 241k / 230k of a 328k window** (soft 220k, hard 252k).
  Successors peaked at 137–166k. One run was **steered by its controller at 131k** — a controller
  action, and it must never enter a yield-rate statistic.
- The declared `gauge=` is a **conservative bound**: it understates true `usage.totalTokens` in every
  run (by 0.2–5.9k) and never overstates. An instrument that errs in the safe direction cannot hide
  a breach behind its own error, so no threshold could have been crossed even by the safe reading.
- **Orientation:** from-scratch runs took 37–55 calls before the first mutation; successors 7–31.
  The brief does not remove orientation — briefs cite 1–8 `file:line` refs while each run touches
  25–48 distinct files.
- **The dominant measured waste:** all three voluntary yields wrote `§6 Failing tests` as "UNKNOWN
  NAMES" (the gate verdict keeps only a 65536-B stdout tail, which drops failing names), so every
  successor paid calls plus one ~9-minute lane to recover them — except PKG-8b, whose controller had
  already run the local reproduction and named the ten failing tests in its brief. Fix landed in
  `BRIEF-TEMPLATE.md` §9e: one local reproduction is now a precondition of writing the brief.
- **The priming brief's heading 2 is a SNAPSHOT, not a live claim.** PKG-7's prime said `HEAD
  0b494bfaab, git status EMPTY`, true when written and honestly superseded. A successor must re-measure
  `git rev-parse HEAD` and `git status --porcelain` before acting on it.

**Caveat that must travel with the zero:** the yield policy fired first, every time — which is the
outcome the policy exists to produce, but it is not the same claim as "we would survive forcible
compaction". No run in this cohort was ever under compaction pressure.
