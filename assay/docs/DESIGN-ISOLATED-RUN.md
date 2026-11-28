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
