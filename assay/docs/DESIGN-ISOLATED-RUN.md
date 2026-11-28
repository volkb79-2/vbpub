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
| `killed` | The pristine node run passes and the same unique node fails on the mutant with a clean test-failure receipt. | Record a current-judge kill as `replayed`; use `witness-isolated`. |
| `not-killed` | Both runs complete cleanly and the mutant node passes. | Try the next hint or use the caller's specified full-judge/carried fallback. |
| `inconclusive` | No valid proof: missing/renamed/duplicate node, collection error, baseline failure, receipt mismatch, unsupported pytest shape, or test-level outcome not attributable to the mutant. | Never infer a kill; use full judge when the caller allows it. |
| `error` | Snapshot, command, resource, or deadline failure prevents a trustworthy attempt. | Preserve the existing error/budget classification; do not write a kill. |

An isolated kill requires P to pass before M can confirm it. M must report a
single call-phase test failure with the requested node as its witness; a
nonzero process exit alone is not enough. The existing prefix receipt already
checks unique target, no collection error, no earlier failure, and the
requested target (`src/assay/mutation_witness.py:1429-1455`); isolated mode
must make the one-node collection facts equally explicit. A mutant pass,
collection failure, setup/teardown failure, timeout, signal, resource-limit
event, absent receipt, or deadline expiry is never a confirmed kill.

### Tree preparation and collection

Resolve the node to its file from the witness receipt, then collect only that
file and node (`pytest <file>::<node>`). Use the same resolved cwd, effective
argv/environment, pytest hooks, and declared isolation links for P and M.
Materialize P from the prepared seed and M with the one-file replacement
inside assay's owned snapshot; do not edit the invoking worktree. The current
replacement API checks the expected source bytes and receives a timeout
(`src/assay/mutation.py:4015-4030`). An unresolvable path or node is
`inconclusive`, not a reason to widen collection silently.

Cache only a passing P result, scoped to one campaign. Key it by
`(judge_sha256, node_id)`: the judge digest already binds tree, command,
selection and environment (`src/assay/mutation.py:1508-1518,1540-1560`), and
the node id names the collected test. Do not cache failures or inconclusive
results. The cache expires at campaign end; a changed judge or node therefore
cannot reuse it. Keep the canonical passing-receipt digest with each replayed
state record, as the v21 delta requires for later projection and verification
(`docs/VERDICT-V21-DELTA.md:45-58,87-88`).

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
