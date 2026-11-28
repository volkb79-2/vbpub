# Design: one isolated mutation run (P-assay-13 / B564)

## 2. Current behaviour and replacement seams

This section describes the checked-out code, not the intended WP4 design.

- Native R2 runs a candidate by creating a replacement snapshot and executing
  the candidate plan there (`src/assay/mutation.py:4007-4030`). The shared
  snapshot unit is also used for the lane baseline and canary halves, but the
  mutation worker owns its replacement and post-run checks
  (`src/assay/runner.py:3942-3977`).
- Existing selective witness reuse is candidate-id keyed and only active when
  witness capture is active (`src/assay/mutation.py:3928-3929,4420-4433`).
  It injects a target node into the command environment
  (`src/assay/mutation_witness.py:1206-1233`); collection is recorded before
  execution and the worker stops at the target, so this is a suite prefix,
  not one-file collection (`src/assay/mutation_witness.py:2500-2512,2648-2656`).
- A prefix result is accepted only with a valid receipt for the same unique
  node, no earlier failure, and a clean collection; otherwise the caller
  falls back to a full attempt. A valid prefix kill is recorded as
  `witness-prefix` (`src/assay/mutation.py:4353-4385,4423-4458`; receipt
  checks: `src/assay/mutation_witness.py:1429-1455`).
- Mutant candidate identity and judge identity answer different questions.
  `judge_sha256` includes the whole tree digest, effective argv and declared
  environment, among other judge inputs (`src/assay/mutation.py:1508-1518,
  1540-1560`). A test-tree or selection change therefore changes judge
  identity; the isolated-run mode must not be added to this digest.
- Carry-forward currently turns prior killed records with witnesses into
  `Hint` values, while it carries eligible survivors into the current store;
  kills are queued for a complete current run. The current match-rank order
  is exact id, locus, then window after kill priority
  (`src/assay/mutation_store.py:3422-3432,3750-3787,3814-3862`).
- Stored provenance already has `kind`, `match`, and optional replay node
  fields; accepted kinds include imported, carried and replayed
  (`src/assay/mutation_store.py:642-648,841-882`). That store contract is
  distinct from the checked-out verdict contract: `MutationExecution` accepts
  `full`, `witness-prefix`, `witness-cold`, and `ledger`, and the code reports
  schema version 20 (`src/assay/verdict.py:443,2188-2207`).
- No reusable per-run node-baseline cache was located in the inspected
  mutation execution path; exact cache behaviour is **not verified**. The
  requested `assay/src/assay/liveness_data/` directory is absent in this
  checkout; liveness observation is implemented in `src/assay/liveness.py`
  (for example, event parsing at `src/assay/liveness.py:1564-1607` and the
  runner at `src/assay/liveness.py:2037-2050`).

The primitive replaces the duplicated attempt orchestration around the
candidate worker, while leaving store combination and the ordinary full judge
as callers. Its key new seam is a one-file, single-node run against either
the pristine or mutant snapshot, with a reusable baseline result for that
node during one campaign.

## 3. Proposed primitive contract

### Signature and result

Propose `run_isolated(tests, tree) -> outcome`, where `tests` is one selected
pytest node and `tree` is either the pristine prepared tree or the candidate's
mutant tree. The primitive owns one fresh snapshot materialization and one
process execution; callers own retry and budget policy. The current mutation
attempt already bounds snapshot materialization and command execution by the
remaining lane deadline (`src/assay/mutation.py:4020-4030,4109-4130`), and the
shared liveness runner takes an execution timeout and reports candidate test
events (`src/assay/liveness.py:2217-2252,1564-1607`). Preserve those controls.

Return one of four internal results, with a stable reason for all but a
confirmed kill:

| Result | Condition | Caller action |
|---|---|---|
| `killed` | Two fresh P/M pairs in alternating order (first P then M, second M then P): both pristine runs pass and both mutant runs fail at the same unique call-phase witness, with clean test-failure receipts. | Record a current-judge kill as `replayed`; use `witness-isolated`. |
| `not-killed` | A fresh mutant run for the hint passes cleanly; a cached pristine pass may spare a fresh P run only for this outcome. | Try the next hint or use the caller's specified full-judge/carried fallback. |
| `inconclusive` | No valid proof: missing/renamed/duplicate node, collection error, baseline failure, receipt mismatch, unsupported pytest shape, or test-level outcome not attributable to the mutant. | Never infer a kill; use full judge when the caller allows it. |
| `error` | Snapshot, command, resource, or deadline failure prevents a trustworthy attempt. | Preserve the existing error/budget classification; do not write a kill. |

One P/M pair is inconclusive. A `killed` result (and so any `replayed` record)
requires two fresh P/M pairs in alternating order (first P then M, second M
then P): both pristine runs pass and both mutant runs fail at the same unique
call-phase witness. Any differing result falls back as the caller allows,
never a kill. Finite confirmation retains a nondeterminism residual: a flaky
node can produce the same two observed pairs without being deterministic.
Before recording an isolated kill, apply the
same equivalence, kill-signal, resource and process-tree checks that classify
a full mutant run (`src/assay/mutation_store.py:4929-4981`). If a required
artifact is missing or contradicts a kill, use the existing non-kill/error
classification and caller fallback; the P/M receipt alone is insufficient.
M must report a single call-phase test failure
with the requested node as its witness; a nonzero process exit alone is not
enough. The existing prefix receipt already checks unique target, no
collection error, no earlier failure, and the requested target
(`src/assay/mutation_witness.py:1429-1455`); isolated mode must make the
one-node collection facts equally explicit. A mutant pass, collection error,
setup/teardown failure, timeout, signal, resource-limit event, absent receipt,
or deadline expiry is never a confirmed kill.

### Tree preparation and collection

Resolve the node to its file from the witness receipt, then collect only that
file and node (`pytest <file>::<node>`). Use the same resolved cwd, effective
argv/environment, pytest hooks, and declared isolation links for P and M.
Materialize P from the prepared seed and M with the one-file replacement
inside assay's owned snapshot; do not edit the invoking worktree. The current
replacement API checks the expected source bytes and receives a timeout
(`src/assay/mutation.py:4015-4030`). An unresolvable path or node is
`inconclusive`, not a reason to widen collection silently.

Cache a passing P result, scoped to one campaign and keyed by
`(judge_sha256, node_id)`, only for lanes whose isolated-run inputs are bound
by judge identity. Lanes declaring `link_paths` or infrastructure names run
a fresh P for every mutant. A cached pristine pass never counts toward either
of the two fresh confirmation pairs; its only use is to spare a fresh P run
when the first mutant run of a hint passes (`not-killed`). A mutant failure
after a cached pass is only a proposed kill and requires both fresh pairs.
`judge_sha256` does not bind linked-directory contents or B013 infrastructure values
(`src/assay/mutation.py:1580-1593`; see B617); the content-change and
infrastructure-value controls must therefore prove those lanes never reuse a
cached P pass. Do not cache failures or inconclusive results. The eligible
cache expires at campaign end. Keep the canonical passing-receipt digest with
each replayed state record, as the v21 delta requires for later projection and
verification (`docs/VERDICT-V21-DELTA.md:45-58,87-88`).

### Provenance and identity

The isolated mode is execution provenance, never a judge input. A confirmed
replay writes a fresh record with `provenance.kind = replayed`, the source
candidate/judge and `replay_node_id`; it carries no `carry_over` block. Store
provenance already admits `replayed` and `replay_node_id`
(`src/assay/mutation_store.py:642-648,841-882`). The v21 delta pairs
`kind = replayed` with `execution.mode = witness-isolated`, requires the
execution witness to name that node, and persists `judgment.r2.node_baselines`
(`docs/VERDICT-V21-DELTA.md:45-58`).

No extra verdict field or closed value is proposed beyond v21. This checkout
still implements verdict v20 and lacks `witness-isolated`
(`src/assay/verdict.py:443,2188-2207`); it cannot emit this result until the
v21 cut lands. The future code must project the v21 node-baseline receipt and
`replay_fallbacks` count exactly, without changing `judge_sha256`.

## 4. Callers, budgets, hints, and full-judge fallbacks

### Carried kill

Eligible records are prior kills with a concrete failed-test node, matched to
the current candidate by exact id or the advisory locus/window lookup. The
match locates evidence; it does not establish that the candidate is still
killed. The current carry-forward path already queues kills for a fresh
current run and extracts their witness as a hint
(`src/assay/mutation_store.py:3750-3787`). For P13, run two fresh P/M pairs on
the pristine tree and current mutant for `T = {X}`, alternating order (first
P then M, second M then P). Both P runs must pass and both M runs must cleanly
fail at X with the same unique call-phase witness before writing the
current-judge kill as `kind: replayed`, `match` from the lookup,
`replay_node_id: X`, and `execution.mode: witness-isolated`. A differing
result is never a kill and falls back as the caller allows. If execution
itself errors or exhausts the campaign deadline, keep the existing
error/budget result; never preserve the old kill as current evidence.

### Pending candidate with prior witnesses

Offer hints only for pending candidates whose locus has the same qualname, or
whose file matches when no qualname match is available. Try a small top-k in
stable order: same qualname first, then same file; window key B ranks within
those groups only. For conflicting records, the requested L1 order is flat
record first, then newest generation. `LocusIndex` currently deduplicates
candidate ids by sorting the payload type and `repr(payload)`
(`src/assay/candidate_locus.py:440-477`), and current carry-forward match rank
uses exact id, locus, window and source/relative path
(`src/assay/mutation_store.py:3422-3432`). Replace those tie decisions for
this hint selection with L1; do not let a tie-break select an outcome.

For each hint, a fresh mutant pass is `not-killed` and advances to the next
hint; a cached pristine pass may spare a fresh P run only for that outcome.
A mutant failure after any cached pass is only a proposed kill and must be
confirmed by two fresh alternating P/M pairs. A confirmed kill requires both
P runs to pass and both M runs to fail at the same unique call-phase witness.
When top-k is exhausted, a result differs, or no eligible hint exists, use
the full judge. The full judge remains the sole path for candidates without a
usable witness.

### Carried survivor probe

Probe only a carried survivor whose judge predates changed tests, within the
remaining per-candidate and lane budgets. Persist a per-judge test-file
manifest and derive changed files by comparing it with the current tree;
collect candidate nodes from those files under the supported pytest shape,
then rank them by the same qualname/file/window rules. If the manifest or
collection is unavailable, record a skipped/refused reason and leave the
survivor carried, as R-a/F12 requires
(`docs/DESIGN-SUBFILE-CANDIDATE-IDENTITY.md:252-255`). A confirmed isolated
kill becomes a `witness-isolated` kill. If the tests pass on M, or the probe
budget ends without a kill, keep the record carried; do not manufacture a
kill or promote a timeout to survival. This is a budget-capped probe, not a
new unbounded full-suite run. Existing mutation execution derives a
per-candidate command deadline from the lane remainder and configured
candidate budget (`src/assay/mutation.py:4058-4083`).

### Mandatory fallback/refusal matrix

| Case | Required route |
|---|---|
| F8: X is deleted, renamed, absent or no longer unique | Full judge for carried kill or pending candidate; survivor stays carried if its probe budget is spent. |
| F9: X fails on pristine P | Full judge; no replay kill. |
| F16: xdist, cold-witness, nonempty `PYTEST_ADDOPTS`, wrapper/unsupported command, or unsupported hooks | Full judge for ordinary candidates; no isolated probe for survivor. The current sequential-pytest check refuses xdist options, config overrides, `PYTEST_PLUGINS`, nonempty addopts, and non-direct command shapes (`src/assay/mutation_witness.py:694-735`). |
| Missing/ambiguous locus, no prior witness, no candidate hints, or all top-k hints pass | Full judge for carried kills and pending candidates; carried survivor remains carried. |
| Collection error, receipt mismatch, non-test failure, setup/teardown failure, or an M outcome that is not a clean failure at X | Full judge if there is remaining budget and execution was otherwise healthy; otherwise keep the existing budget/error result. |
| P or M timeout, signal, resource limit, snapshot/materialization failure, or lane deadline expiry | Do not retry as a full judge merely to erase the failure. Preserve the existing liveness, resource, error, or budget classification. |

F1-F7 continue to require a full judge whenever P passes but M does not
produce the required clean failure. F12 is the carried-survivor probe above.
F14 is advisory: a bad stored locus/window is dropped and counted as
`locus_unavailable`, then exact-id lookup proceeds; it does not become a
state error (`src/assay/mutation_store.py:2246-2272`). F16 is a full-judge
fallback, not a veto of the ordinary R2 verdict. Hint rank, match quality,
baseline-cache hits, and probe order must never themselves change a verdict.
Only the complete P/M proof may create a replayed kill; otherwise use the
caller-specific full-judge or carried fallback above.

## 5. Implementation slices, compatibility, and measurement

Keep the implementation in three ordered slices. The estimates are planning
estimates, not measurements.

| Slice | Files and work | Size | Oracles and gate |
|---|---|---|---|
| 1. Primitive | `src/assay/mutation.py`, `src/assay/mutation_witness.py`, new `tests/core/test_mutation_isolated_run.py`: one-file P/M execution, receipt validation, eligible successful-baseline cache, deadline/error results. | M | Passing P/M kill control; flaky-node control that confirms a proposed kill with two fresh alternating P/M pairs; link-content-change control proving a lane with `link_paths` reruns P for every mutant; infrastructure-value-change control proving a lane with infrastructure names reruns P for every mutant; equivalence, kill-signal, resource and process-tree artifact controls; mutant-pass, baseline-fail, missing-node, duplicate-node, receipt-error, timeout/resource controls. Run through `run-gate tooling-tests -- tests/core/test_mutation_isolated_run.py`. |
| 2. Callers and ranking | `src/assay/mutation.py`, `src/assay/mutation_store.py`, `src/assay/candidate_locus.py`, new `tests/core/test_mutation_isolated_callers.py`: carried-kill replay, top-k hint attempts, budgeted survivor probe, and L1 record/generation tie-break. | M-L | F1-F9, F12, F14 and F16; also shard/store-resume behavior. Test persisted per-judge manifest comparison, changed-file node collection, and skipped/refused reason with survivor left carried when the manifest or collection is unavailable. Run `run-gate tooling-tests -- tests/core/test_mutation_isolated_run.py tests/core/test_mutation_isolated_callers.py`; then `run-gate self-qualification-provisional` on the exact source head. |
| 3. Projection and acceptance | `src/assay/mutation_store.py`, `src/assay/verdict.py`, `src/assay/verify.py`, `src/assay/schemas/verdict.schema.json`, relevant `tests/core/test_mutation_*.py` and verify tests: persist and re-project replay provenance and node-baseline receipts using the already-cut v21 contract. | S-M | F15 and verify of fresh, resumed and merged replay records; v21 schema and closed-vocabulary checks. Run `run-gate tooling-tests -- tests/core/test_mutation_isolated_run.py tests/core/test_mutation_isolated_callers.py` and exact-head self-qualification. This slice adds no v21 field or enum value. |

### Store and verdict compatibility

P13 must not change `candidate_id`, `judge_sha256`, shard assignment, or the
closed verdict vocabulary. The v21 delta already lists the only new execution
mode (`witness-isolated`), provenance kind (`replayed`), baseline receipt
array (`judgment.r2.node_baselines`) and fallback counters
(`judgment.r2.provenance.replay_fallbacks`); it says P13 produces those values
but adds no v21 fields (`docs/VERDICT-V21-DELTA.md:9-10,45-58,175`). This
checkout remains v20 (`src/assay/verdict.py:443`). Amendment A2 §8.1(c) drops
P17's dependency on P13; P13's producer requires the v21 schema/verifier cut
(`docs/VERDICT-V21-DELTA.md:175`).

The per-run cache alone cannot support resume or shard merge. Persist the
canonical passing-node receipt with each replayed mutation state record, then
project and de-duplicate it into v21 `node_baselines`, as the v21 contract
requires (`docs/VERDICT-V21-DELTA.md:55-58`). Store provenance already allows
`replayed` and `replay_node_id` (`src/assay/mutation_store.py:642-648`), but
the baseline receipt is new state-record data. Keep old records readable and
make the receipt optional outside replayed kills; validate the node, digest
and outcome whenever it is present. Whether this additive state-record field
needs a state schema-version change is an open choice below: the current state
schema is 1 and that constant also versions shard summaries
(`src/assay/mutation_store.py:97-111,3002-3018`).

### Measurement

On one real cmru whole-source carry-forward release, record wall time from
campaign start to completion, serial candidate time, counts of full judges,
baseline cache hits/misses, isolated kills, passes, fallbacks by reason, and
carried survivors. Compare like-for-like candidate inventory against the
existing C-model row: 210 full judges plus about 4,190 isolated replays, with
the prior estimate of 35-56 serial hours (`docs/DESIGN-SUBFILE-CANDIDATE-IDENTITY.md:32-40`).
Report the actual elapsed wall time and the model inputs separately; do not
present the estimate as measured performance. The required acceptance is one
measured release, not a synthetic microbenchmark.

## Open choices for the main controller

- **Further cache exclusions:** decide whether externally supplied isolated-run inputs beyond `link_paths` and infrastructure names also require fresh P for every mutant; recommend excluding any such input unless judge identity binds its effective value. The cost is additional pristine runs for affected lanes.
- **Top-k hints:** try 1, 3, or every eligible witness; recommend 3 to limit weak-hint overhead while allowing a few independent witnesses; cost: some candidates that a later hint would kill pay for the full judge.
- **Probe cap:** use the remaining candidate budget or a fixed per-node cap; recommend `min(remaining candidate budget, 2 × measured node baseline)`; cost: long tests can fall back without being tried if that cap is too small.
- **State-record version:** keep schema 1 with an optional validated node-baseline receipt or bump it; recommend additive optional data under schema 1, with old records remaining readable and missing receipts forcing full judge; cost: the shared shard-summary version cannot distinguish record generations by itself.
