# P-3 REPORT — the verbs a probe advertises are the verbs it can answer (hostobs)

Package base `5bbf06cc3`, branch `hostobs-availability`, worktree
`/workspaces/vbpub/.worktrees/hostobs-availability`, run `hobs-p3-availability-2-20261213T0645Z`.

## 0. Status and receipts

This successor preserved the predecessor's uncommitted spill (15 files, 702+ / 111−) in four
coherent commits, then finished the docs and the witnesses the series review made normative
(F2-2 / HOB-134).

| commit | subject |
|---|---|
| `d92205659` | `hostobs/crates/serve/src/backend.rs`: a backend declares the sources it answers from (P-3 item 1) |
| `0e1296862` | `hostobs/crates/serve/src/verbs.rs`: hello.verbs is derived from what the backend can answer (P-3 item 2) |
| `8c14dfb91` | `hostobs/crates/serve/src/classify.rs`: step 9 reads the one availability decision (P-3 item 3) |
| `05aa4d5e9` | `hostobs/bins/probe/src/systemd.rs`: an empty FragmentPath is unit-unresolvable (HOB-134, item 4) |
| `bd11572e6` | `hostobs/docs/WIRE.md`: hello.verbs names the answers, and the unit rules in code order (item 6) |
| `1f696fc85` | `hostobs/docs/DESIGN-GUIDE.md`: why availability is derived from the backend (item 6) |
| `3784418b5` | `hostobs/docs/CONSUMERS.md`: check hello.verbs, and retry after budget but not unknown-verb (item 6) |
| `03b4937bb` | `hostobs/python/tests/test_probe_socket.py`: the live probe's hello.verbs is the sourced-only list (item 5/6) |
| `f6c1f2cfa` | `hostobs/CHANGES.md`: the derived availability and the HOB-134 classification (item 7) |
| `7731fed32` | `hostobs/crates/serve/tests/serving_hostile.rs`: the precedence grid judges a capable backend (self-review) |
| `d2a43a718` | `hostobs/docs/LIVE-DEMO.md`: the probe no longer answers budget for an unsourced verb (self-review) |
| report commit | `P3-REPORT.md` (this file; docs-only, touches no judged path) |

Compile receipt bound to the last code/test head, **`d2a43a7189d3007cb6d0ed36424b9c8a9ab880dd`**
(the report commit changes only this file):

- host `r1002`; image `tester-unified-rust:rs-20261124b`, image id
  `sha256:244ec57b2c6894939efe53d0bde9d771aec3c95734a3dcb9d90a8ee02cccf9f9`;
  `rustc 1.99.1 (58cf8f9c3 2026-10-13)`, `cargo 1.99.1 (5f94df478 2026-08-27)`.
- `cargo fmt --all --check` → `FMTCHECK=0`; `cargo check --offline --locked --all-targets` →
  `CHECK=0`, no warnings. The probe was also run at the uncommitted spill head before the first
  commit: `FMTCHECK=0 CHECK=0` (after the spill's five rustfmt drifts were corrected; see §5).
- Command (archive the worktree, never `git archive`; `bash -c`, never `-lc`):

```bash
tar -C . -cf - --exclude 'hostobs/target' hostobs |
  scripts/controller/hx.sh r1002 'rm -rf /tmp/hostobs-p3-check/hostobs &&
    mkdir -p /tmp/hostobs-p3-check && tar -x -C /tmp/hostobs-p3-check &&
    mkdir -p /tmp/hostobs-p3-check/target-cache && chmod -R ugo+rwX /tmp/hostobs-p3-check'
scripts/controller/hx.sh r1002 'docker run --rm --cgroup-parent=dev-gates.slice \
  -v /tmp/hostobs-p3-check:/src:ro -v /tmp/hostobs-p3-check/target-cache:/home/gate/.cache \
  tester-unified-rust:rs-20261124b bash -c "cd /src/hostobs &&
  cargo fmt --all --check; echo FMTCHECK=\$?;
  cargo check --offline --locked --all-targets; echo CHECK=\$?"'
```

This is a compile probe, **not gate evidence**. No registered lane (`lint`, `selftest`,
`conformance`, `assay-r1`) was run by this implementer; no test or pytest ran in the
devcontainer.

## 1. What each item actually did

### Item 1 — one capability set, derived by the backend (`d92205659`)

- `Caps` beside `Backend` (`crates/serve/src/backend.rs`): a `u8` bitset with `NONE`,
  `HISTORY`, `PROCS`, `ALL`, `with`, `has`, `is_empty`. `Backend::caps()` is **required**, not
  defaulted; every implementation (production backend, `StatusView`, `FixedBackend`, and seven
  test fixtures) declares its set. `FixedBackend` defaults to `Caps::ALL` because its own
  query maps are the answers.
- The probe derives its set in one place, `Config::caps` (`bins/probe/src/config.rs`), beside
  `store_config`: the plan's hot/warm/cold tiers are bytes, not answers, so the derived set is
  `Caps::NONE` and a build that installs a reader declares `HISTORY`/`PROCS` beside it.
  `main.rs` passes it into `ProbeBackend`; no tier or probe key is named in the serve crate.

### Item 2 — `hello.verbs` derived (`0e1296862`)

- Each `VERBS` row gained `needs: Caps` (`verbs.rs`); `serves(verb, level, caps)` combines the
  level mask (`served_at`, `at`, not reserved) with capability containment, and
  `served_at(level, caps)` is built from it. `hello_result` takes the set the connection's
  backend declared (`conn.rs`).
- Level semantics unchanged: a verb the level does not know is still step 6 `forbidden`; the
  capability can only remove a verb from a level that knows it.

### Item 3 — step 9 unified (`8c14dfb91`)

- `classify_with`'s step 9 calls `serves(verb, level, facts.caps)`; `ConnFacts` carries `caps`
  (default `Caps::NONE`, so a test that asks an optional verb names the set it means);
  `classify_input` passes `backend.caps()` from the real connection.
- A known-at-the-level, unsourced verb answers `unknown-verb`; `budget` is untouched for verbs
  a backend does serve (a real pool refusal keeps its retryable meaning).

### Item 4 — HOB-134 (`05aa4d5e9`)

- `systemd::resolve` reads `FragmentPath` first: an explicitly empty path is
  `unit-unresolvable` whatever `LoadState` says; `not-found` and non-loaded states, then a
  non-empty fragment outside the normalised authored roots, are `unit-not-loaded`; an
  explicitly empty `ControlGroup` is `unit-not-running`, checked after the fragment rule.
  WIRE §4.13 states exactly that order.
- The old test `a_transient_unit_without_a_fragment_path_is_not_loaded` was contrived (a
  transient unit has a non-empty `/run/systemd/transient/...` fragment); it is replaced,
  and the reason is in the commit message. The synthesised inactive slice (both fields empty,
  `LoadState=loaded`) is its own witness.

## 2. Witness table

A witness is the test that fails when the named mutation is applied. `MISSING` means no test
fails for that mutation; the reason is stated.

| # | Requirement | Witness | Mutation it kills |
|---|---|---|---|
| 1 | The set is a real union/containment algebra | `backend.rs:907 a_capability_set_is_the_union_of_its_sources` | `with` losing a bit, `has` testing inequality/any-bit, `is_empty` always false |
| 1 | A declared history tier is not a source | `config.rs:1052 the_capability_set_is_derived_beside_the_tier_plan_and_a_tier_is_not_a_source` | deriving `Caps::HISTORY` because `store.tiers` is non-empty; a tier treated as an answer |
| 1 | Every backend declares its own set | compile requirement + `backend.rs:925 fixed_backend_answers_what_it_holds` (assigns `Caps::NONE` and reads it back) | a defaulted `caps()` that silently advertises sources; `FixedBackend` losing its `caps` field |
| 2 | `hello.verbs` ignores a source-less backend | `verbs.rs:435 a_source_less_backend_advertises_neither_history_nor_process_verbs`; `verbs.rs:383 served_at_lists_the_p5b_verbs_events_and_spans_where_known` (ALL) | `served_at` dropping the capability argument (static table) |
| 2 | Each capability adds only its own verbs | `verbs.rs:457 a_history_capability_adds_only_the_two_history_verbs`; `verbs.rs:475 a_process_capability_adds_only_procs` | a row needing the wrong bit, or a capability adding all optional verbs |
| 2 | A row names exactly the source it reads | `verbs.rs:406 every_row_needs_exactly_the_capability_its_answer_reads` | a row naming a source it does not read (disappears on a capable backend) or reading one it does not name (advertised then refused) |
| 2 | The level rule beats the capability rule | `verbs.rs:492 the_level_rule_beats_the_capability_rule_at_a_wrong_level` | a capability adding `events`/`spans`/`procs` at control or observer |
| 2 | The live probe advertises the seven words | `bins/probe/tests/live_backend.rs:479 the_live_backend_advertises_and_answers_no_query_verb_it_has_no_source_for`; `python/tests/test_probe_socket.py:256` (updated expectation) | a static `hello.verbs`; a derivation that treats the probe's plan as a source |
| 3 | Step 9 refuses an unsourced query verb before schema | `classify.rs:1081 step_9_a_query_verb_on_a_source_less_backend_is_unknown_verb` | step 9 reading only the served mask (lawful args reach schema / `budget`); a source-less backend answering `budget` |
| 3 | A wrong level stays `forbidden` | `classify.rs:1121 step_9_keeps_a_wrong_level_forbidden_when_the_source_is_absent` | folding "source absent" into "level does not know it" |
| 3 | Advertisement and dispatch are one decision | `verbs.rs:512 serves_is_the_one_decision_both_lists_and_dispatch_read`; `bins/probe/tests/live_backend.rs:478` | two lists drifting (an advertised verb answers `unknown-verb`, or an unadvertised one dispatches) |
| 3 | A capable backend reaches its answer | `classify.rs:1056 p5b3_served_verbs_reach_their_shape_gates` (Caps::ALL); existing server turns over `FixedBackend` (snapshot/series/procs dispatch, e.g. `server.rs:3965`, `:4311`) | capabilities never consulted (a capable backend would answer `unknown-verb`); the opposite (a source-less one reaching execution) |
| 4 | Empty fragment beats `LoadState` | `bins/probe/tests/resource_limits.rs:68 an_empty_fragment_is_unresolvable_whatever_load_state_says` (loaded, not-found, masked; two live cgroups) | reading `LoadState` first; mapping empty fragment to `unit-not-loaded`; letting a live `ControlGroup` rescue the empty fragment |
| 4 | The synthesised inactive slice is the real both-empty shape | `bins/probe/tests/resource_limits.rs:94 a_synthesised_inactive_slice_is_unresolvable_not_not_loaded` (both empty, loaded) | both-empty → `unit-not-running` (the old WIRE order) or → `unit-not-loaded` |
| 4 | A foreign non-empty fragment is still "not mine" | `bins/probe/tests/resource_limits.rs:110 a_transient_unit_with_a_fragment_outside_the_root_is_not_loaded`; `:121` unauthored root; `:130` non-absolute | collapsing "foreign fragment" into `unit-unresolvable` |
| 6 | Docs state the derived list and the ordered unit rules | `python/tests/test_reference.py:55` (the reworded step-9 sentence), `test_probe_socket.py:256` (the list), `test_docs_contract.py`'s vocabulary/link checks | a doc that goes back to "advertised then budget", or states the control-group rule before the fragment rule |

## 3. Decisions (`D-`)

- **D-P3-1 — availability is one derived capability set, and the unsourced answer is
  `unknown-verb`.** *Why:* `unknown-verb` already means "known but not served here by this
  build" (WIRE §4.2 step 9); an adopter can plan on it, and the advertised array and the
  dispatch read one function. *Rejected:* a new `unavailable` code (a wire minor, three closed
  lists, client changes, for no new information); `not-implemented` (a fact state, wrong
  layer); `budget` (retryable, so an adopter retries forever — HOB-135's measured defect).
- **D-P3-2 — `Backend::caps()` is required, with no default.** *Why:* a defaulted method
  either advertises sources a backend does not hold (`Caps::ALL`) or makes a capable backend
  silent (`Caps::NONE`); both are the defect this package removes. *Rejected:* a defaulted
  trait method; a global static set in `serve` (the crate would decide which tiers a probe
  has).
- **D-P3-3 — the set is derived once at start-up in `Config::caps`, currently `Caps::NONE`.**
  *Why:* the same configuration constructs the store, and no reader exists over it yet (P5c,
  HOB-62); a tier is bytes, not an answer. *Rejected:* probing the tier per request (serve-turn
  work, a different answer next turn, `hello.verbs` becomes a snapshot).
- **D-P3-4 — the fragment is checked before `LoadState`; empty ⇒ `unit-unresolvable`.**
  *Why:* systemd synthesises `.slice` names as `loaded` with an empty fragment (HOB-134, F2-2),
  so the old order made "no such unit" indistinguishable from "there is such a unit outside
  my roots"; `ControlGroup` is checked last so the two WIRE sentences cannot contradict.
  *Rejected:* keying on `LoadState` first (the measured defect); mapping both-empty to
  `unit-not-running` (the old document order, but it answers the wrong question for a
  synthesised inactive slice).
- **D-P3-5 — the socket-activation first-connection trap is documented, not coded around.**
  *Why:* `Accept=no` means systemd, not the probe, owns the first connection until activation
  completes; measured on both test hosts, a client that sends immediately gets `BrokenPipe` or
  stalls and the next connection answers. The adopter opens once more; `require_profiling`
  still reports the one connection it opened and does not silently retry. *Rejected:* a
  server-side accept-retry (the probe is not listening yet) and hiding the failure (the
  consumer cannot distinguish it from a real unreachable probe).

## 4. What is not covered

- **No registered lane was run by this implementer.** The controller runs `lint`, `selftest`,
  `conformance` and `assay-r1`; the only command run here is the compile probe in §0.
  The Python tests were updated but not executed here.
- **No live probe and no host measurement in this package.** HOB-134's "loaded with an empty
  fragment" and the socket-activation first-connection trap are cited measurements from the
  brief/backlog (v1001 and r1002), not re-measured by this run.
- **No R2 mutation campaign.** The witnesses in §2 are reasoned, not mutant-run; a later R2
  campaign will settle survivors.
- **The query verbs still have no data source** (P5c / HOB-62). This package stops a probe
  claiming it can answer them; it does not make `snapshot_at`, `series_batch` or `procs`
  work.
- **No wire change.** No code was added to §10, `PROTO_MINOR` is unchanged, and the client
  carried nothing new.
- **The `LoadState=not-found` branch after the empty-fragment rule has no distinct witness.**
  Real systemd reports not-found with an empty fragment, so rule 1 already answers; the branch
  is defense for a canned `Resolution`. A mutant deleting it is equivalent on real inputs.
- **`budget` still answers for a backend that declares a source and installs
  `unavailable_query_backend!`** (a real pool/data absence). That is a different condition from
  "this build has no source", and the package deliberately does not change it.

## 5. Hostile self-review (and what the independent reviewer should know)

Read as a reviewer: the whole `git diff 5bbf06cc3..HEAD`, hunk by hunk, then the final tree.

**Fixed during self-review (commits `7731fed32`, `d2a43a718`, and the pre-first-commit format
pass):**

1. **A compile-green tree with two run-red tests.** `the_grid_of_valid_requests...` and
   `p5b3_query_refusals_keep_the_wire_precedence` both use `classify()` (default
   `Caps::NONE`) but expect query verbs to reach their schema and minor-0 refusal; after step
   9 they would answer `unknown-verb` first. Both now classify with `Caps::ALL`, and the
   source-less answer has its own dedicated witnesses. This is exactly the class of defect a
   compile probe cannot see.
2. **A vacuous negative assertion** in the new live-backend test: it searched for the
   JSON-mode spelling `"ok":false,"corr"`, which a binary reply never carries, so it could
   never fail. Replaced with the refusal-envelope assertion it meant.
3. **Two stale adopter claims** beyond the brief's document list: `LIVE-DEMO.md` and
   `PROBE-PROCESS.md` still said `procs` answers `budget` "today" / history verbs stay unserved
   until P-16. Both now state the P-3 rule. The `P5B-*` design records are left as historical
   records of those packages (see the left list).
4. **Rustfmt drift in the spill** (verbs.rs, classify.rs, conn.rs): fixed before the first
   commit, receipt `FMTCHECK=0`. The spill's own WIRE/§4.3 table edit was also re-read: one
   parenthetical had been left unbalanced in draft and the ordered §4.13 list needed a blank
   line before it; both corrected before `bd11572e6` was committed.

**Consciously left:**

1. `docs/P5B-SERVER-DESIGN.md` and `docs/P5B2-LIVE-STREAMS-DESIGN.md` describe the P5b packages
   at the time they landed; their `budget` rows are still correct for a backend that declares
   the source but has no data (`unavailable_query_backend!`). Rewriting a design record would
   not change what an adopter reads (README/DESIGN-GUIDE/CONSUMERS do).
2. The `LoadState=not-found` branch after rule 1, and the `ControlGroup` checks for an
   unsourced unit, are unreachable on real systemd inputs; kept as fail-closed defense for a
   canned `Resolution`, with the equivalent-mutant note in §4.
3. `Caps` has two bits. A future third source (e.g. cgroup membership) needs a new bit, a new
   row `needs`, and its own witness; it is not pre-built.
4. The `unit-unresolvable` test `a_unit_systemd_does_not_know_is_unresolvable` now exercises
   rule 1 (empty fragment) rather than the post-rule-1 `not-found` branch; the branch's
   equivalence is stated above rather than witnessed by a contradictory fixture (a not-found
   unit with a non-empty fragment).
5. No intent to touch `KNOWN_ISSUES_TODO_BACKLOG.md`; HOB-134/HOB-135 closures belong to the
   controller.

**Residual risk:** the docs now claim the seven-word list for the *shipped* probe; if a build
installs a source without declaring it in `Config::caps`, the advertisement regresses silently.
The config test kills the current derivation mutant, but no test can prove a future reader was
declared beside it; the design comment at `config.rs:124` is the contract.
