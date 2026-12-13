# P-5 — honest answers: the report

Base `5bbf06cc3eafec69b4f9b0819a358b20bb5f4c8b`; branch `hostobs-honest-answers`; code head
`2f783647e` (the commit before this report). Five commits, one per item plus one self-review fix
round:

| commit | item | what it does |
|---|---|---|
| `9ad45a270` | HOB-94 | `current` before the first tick answers `unavailable`; the code enters the one registry and every copy of the closed list; `watch` retries that code instead of polling `status` |
| `e44c4ebcb` | HOB-78 | `Sampler::new` refuses a `cgroup_root` that is absent, not a directory, unreadable, or a readable directory without `cgroup.controllers` (D-P5-1) |
| `2ee5b30c2` | HOB-79 | each metric's value type is part of its declaration; the sampler reads `metric_spec` instead of guessing from the name |
| `cbf88746e` | HOB-77 | WIRE §4.4/§4.5 state `epoch` is an exact `u64` a client must not float; a committed hello result with epoch 2^53 + 1 is read by both clients |
| `2f783647e` | HOB-78 fix | the refusal message and the two documents now cover the 4 KiB bound the same variant is also returned for |

Nothing else changed: no `CHANGES.md`, no backlog file, no `Cargo.lock`, no unrelated path.

## 1. Item → witness → the mutation it kills

A witness fails when the named mutation is applied. `PROSE` means no test can fail for the
behaviour; the evidence is the quoted document site.

### HOB-94 — `unavailable` is the seq-0 answer

| requirement | witness | mutation it kills |
|---|---|---|
| `BackendError::Unavailable` maps to `unavailable`, with no block after it | `crates/serve/src/conn.rs:3674 conn_current_before_the_first_tick_is_unavailable_without_a_block` | mapping it back to `(Code::Internal, Detail::Empty)` (the pre-item arm): `is_error(..., Code::Unavailable)` fails |
| one registry, every copy in the same order | `crates/serve/tests/error_codes.rs:14 the_enum_list_is_the_registry_in_order`, `:21 the_wire_spellings_are_the_registry_in_order`, `:27 the_fixed_messages_are_the_registrys`; `crates/client/tests/error_codes.rs:15 the_clients_closed_list_is_the_registry_in_order`; `python/tests/test_closed_vocabularies.py:305 test_the_python_fixture_is_the_registrys_list`, `:398 test_the_wire_list_is_the_registry_in_order`, `:401 test_the_detail_keys_are_the_registrys` | dropping the registry entry, renumbering, renaming a variant or its message, or reordering `Code::ALL`/`ERROR_CODES`/the WIRE list/fake_probe's tuple: one of the order or position assertions fails |
| the code is non-fatal and belongs to minor 0 | `crates/serve/src/codes.rs:225-239` (`fatal()` lists the ten, not `unavailable`); `crates/serve/tests/serving_hostile.rs:394 the_fatal_set_is_exactly_the_ten_codes`; WIRE `:1433` and `:1416` | adding it to `fatal()`: every `current` retry in `watch` would reconnect instead of retrying; the fatal-set test fails |
| `watch` retries the typed code, never polls `status` for a seq | **none beyond compilation**: `cargo check --all-targets` builds `crates/client/examples/watch.rs`; the example's tests cover `parse_args`/`shown_value` only | reintroducing the deleted `wait_for_tick`/`status_tick_seq` poll: no test fails. The old helper's own test was deleted with the helper (`git show 9ad45a270 -- crates/client/examples/watch.rs`) |

### HOB-78 — a root that cannot be sampled is refused

| requirement | witness | mutation it kills |
|---|---|---|
| absent, not-a-directory, not-cgroup2 and a readable marker-carrying tree | `bins/probe/src/sampler.rs:2113 a_cgroup_root_that_is_not_a_cgroup2_tree_is_a_startup_refusal` | removing `check_cgroup_root` from `Sampler::new` (`sampler.rs:442`): the plain directory with `cpu.stat` starts a sampler instead of `Err(CgroupRoot { NotCgroup2 })`; an exists-only check accepts it too |
| the one-line exit-2 message names the path and the reason | the exact-string assertion in the same test (`sampler.rs:2162-2171`) | any rewording of `SamplerError::CgroupRoot`'s `Display` (`sampler.rs:70-74`) or `CgroupRootError`'s (`:102-115`), or a reason folded into another one |
| the production `Fs`, not only `MemFs` | `sampler.rs:2176 the_committed_cgroup_fixture_tree_passes_the_check_through_real_fs` | a check that only reads a hardcoded fixture path, or that swallows the `fs.read` error to `Ok`: the committed `crates/kernel/tests/fixtures/cgroupfs` must pass and `fixtures/proc` must be refused through `RealFs` |
| the check is first, before any other fact is read | code order in `Sampler::new` (`sampler.rs:438-446`, the call at `:442`); the exact-string test constructs a marker-less root directly | moving the check after `sampler_baseline()`: no test fails (the refusal still happens); `PROSE`-ish, structural only |
| documents name the same conditions | `docs/DESIGN-GUIDE.md:475`, `docs/PROBE-PROCESS.md:402` (`PROSE`) | a document-only mutation is not testable; `git show e44c4ebcb 2f783647e -- docs/` is the evidence |

### HOB-79 — the table carries the type

| requirement | witness | mutation it kills |
|---|---|---|
| the type comes from the declaration, not the name | `bins/probe/src/sampler.rs:1685 a_value_type_comes_from_the_declaration_not_from_the_metric_name` | reinstating the removed `value_type(name)` (F64 only for `_pct`/`avg10`/load names): the crafted `test.rate` declared F64 would publish U64, failing the `MetricValueType::F64` assertion |
| every published column carries its registry type; every registered non-derived metric publishes | `sampler.rs:1710 every_published_column_carries_the_registrys_value_type` | `metric_spec` reading a name table or a column built from another source: the per-metric equality fails; a registered metric with no mapping panics; a derived metric gaining a column fails `is_none`; `checked == registry.len() - 1` pins the count |
| kind/type coherence, and the baseline uses more than `u64` | `crates/model/src/metric.rs:1717 every_registered_metric_declares_a_value_type_its_kind_can_carry` | declaring every metric `U64`: `floats > 0` fails; declaring a counter/state `F64`: the kind assertion fails |
| the type is part of a metric's identity | `crates/model/src/metric.rs:1255 a_redeclaration_must_be_identical_and_unknown_names_are_refused` (the `ValueType::F64` arm at `:1341`, "the value type is part of the identity of a metric") | dropping `value_type` from the conflicting-redeclaration comparison (`metric.rs:623`): that arm returns `Ok(first)` |
| a new model variant cannot silently become `u64` | `proto_value_type`'s total match (`sampler.rs:878-884`) | adding a `ValueType` variant without a wire mapping: compile error (the match has no wildcard) |

### HOB-77 — `hello.epoch` is exact

| requirement | witness | mutation it kills |
|---|---|---|
| the Rust JSON reader keeps 2^53 + 1 exact | `crates/client/src/hello.rs:247 an_epoch_above_two_to_the_fifty_three_parses_exactly` reads the committed fixture (`:243` points at `fixtures/hello/hello-epoch-above-2-53.json`) through `parse_hello` | parsing the digits through an f64 (`parse::<f64>() as u64`): the answer is 2^53, the assertion 2^53 + 1 fails |
| the Python handshake decoder keeps it exact | `python/tests/test_client_conn.py:68 test_an_epoch_above_2_53_is_compared_exactly` sends the fixture's own bytes as the REP's `result` (wrapped in `{"ok":true,"result":…}` without re-encoding) and asserts `conn.epoch` | `envelope.parse_int` switched to `float`, or `_check_hello` accepting a float epoch: the client either raises `hello-mismatch` (the `type(epoch) is int` check, `python/hostobs_client/conn.py:438-440`) or yields 2^53 |
| the fixture's value really is above the double grid | the guard in each test: `9_007_199_254_740_993u64 as f64 == 9_007_199_254_740_992.0` (`hello.rs:252`) and `float(fixture["epoch"]) != 9007199254740993` (`test_client_conn.py:74`) | replacing the fixture's digits with a double-representable value (e.g. 2^53 + 2): the guard passes but the exactness witness no longer discriminates — the guard is what stops that reading |
| the field tables say so where a consumer reads the field | `docs/WIRE.md:493` (§4.4) and `:502` (§4.5) (`PROSE`) | a document-only mutation is not testable; `docs-contract` checks links/vocabulary, not this claim |

The fixture is not a tautology: expected values are literals in each test; the actual values
come from a committed file neither test writes. The Rust path is file → `parse_hello` (the
crate's own reader); the Python path is file bytes → REP envelope → the client's strict
decoder → `conn.epoch`. The one asymmetry: Python's first assertion uses the test's
`json.loads` as a *file-content* check; the client assertion is the raw-bytes path.

## 2. Decisions

**D-P5-1 (HOB-78): refuse at start-up, not a per-tick status bit.** `Sampler::new` checks the
configured root first; `main` exits 2 with one stderr line naming it. The tree cannot carry the
fact about itself — the `probe.*` metrics live on the root row, which is the row that is
missing — so a status bit needs a new `status` field or a metric with a producer independent of
the walk, a wire statement, and a check in every consumer, and it is still confusable with a
legitimately empty selection. Accepted costs: a root unmounted *after* start-up is not covered;
a plain directory carrying a readable ≤4 KiB `cgroup.controllers` passes (contents are not
interpreted; only the read bound applies); the store is opened at `bins/probe/src/main.rs:100`,
before `sampler::spawn` at `:125`, so a wrong root refuses after the store directory exists.

**HOB-94 (no D id): a new code, not a detail on `internal`.** `unavailable` enters §10 at
position 24, before `internal`, so the closed list keeps one code per state; a detail on
`internal` would leave one code answering two different conditions. §9.1 makes it minor 0
(`current`'s minor), so `PROTO_MINOR` stays 2. `watch` retries the typed code instead of the
deleted `status` poll: the backlog said delete the poll, and a bounded retry keeps the example
usable on a cold start while exercising the new code.

**HOB-79 (no D id): `ValueType` is required at `declare`.** A required argument makes the
invariant compile-time; an `Option` filled later by the sampler would recreate the silent default
the item removes. `derived.cpu_pct` is declared `F64` although WIRE §4.7 says derived metrics
publish no column; that declaration has no wire effect, and the column test shows it publishes
nothing.

**HOB-77: no D-P5-2.** The string form was not adopted. Its compatibility cost is a type change
in both clients and every consumer (`epoch` would stop being an integer in `hello`/`status`),
plus a §4.4/§4.5 rewrite, a new fixture shape, and a §9.1 note, for a hazard that a sentence at
the field removes. No operator decision is therefore needed for this package.

## 3. Compile receipt

The devcontainer has no Rust toolchain; no test, `clippy`, `fmt` or lane ran here. The only
compile probe is the documented tar-to-`r1002` `cargo check` in `tester-unified-rust:rs-20261124b`,
`--cgroup-parent=dev-gates.slice`, `bash -c` (never `bash -lc`). Bound to the code head
`2f783647e`:

```bash
cd /workspaces/vbpub && tar -C .worktrees/hostobs-honest-answers -cf - --exclude 'hostobs/target' hostobs \
 | scripts/controller/hx.sh r1002 'rm -rf /tmp/hobs-p5-final && mkdir -p /tmp/hobs-p5-final && tar -xpf - -C /tmp/hobs-p5-final'
scripts/controller/hx.sh r1002 'docker run --rm --cgroup-parent=dev-gates.slice \
 -v /tmp/hobs-p5-final/hostobs:/w -w /w tester-unified-rust:rs-20261124b \
 bash -c "cargo check --offline --locked --all-targets 2>&1; echo CHECK_EXIT=\$?"'
```

Result: `Finished dev profile [unoptimized + debuginfo] target(s) in 7.67s`, `CHECK_EXIT=0`. An earlier probe at this package's first item-1 commit failed with `error[E0277]:
the trait bound f64: From<u64> is not satisfied`; `f64::from(u64)` does not exist in Rust, the
discriminator now casts (`as f64`), and that fix is inside item 1's draft commit. The probe after
that fix was green on the item-1 commit as it stood then (`f8d871c9d`); the Python witness fix
later amended it to `cbf88746e`, so no probe binds to that intermediate sha. The record above
is the final head.
The probe compiles tests but runs none.

## 4. What is not covered, and why

- **HOB-94's `watch` retry has no witness.** `read_current` (`crates/client/examples/watch.rs:241-281`)
  retries `ClientError::Server { code: "unavailable" }` for ≤30 s, but an example binary has no
  fake-client harness; `cargo check --all-targets` builds it, nothing exercises the retry. A
  reviewer can read the loop: deadline checked before each 10 ms sleep, every other error
  returned. The old `status_tick_seq` helper and its test were removed with the poll, so the old
  behaviour has no witness left either.
- **HOB-94's minor-0 claim is prose.** §9.1 says a code added to an existing verb keeps that
  verb's minor; the docs tests pin the list/order, not the sentence.
- **HOB-78: a root unmounted after start-up is not covered** (start-up check by decision), and
  **a plain directory with a readable ≤4 KiB `cgroup.controllers` passes** by design; the check
  reads metadata and one file's bytes, never the contents. Both are stated in DESIGN-GUIDE `:492-500`.
- **HOB-78: the check's `Missing` case folds a non-directory parent into "does not exist"**
  (`sampler.rs:129-130`); the message describes an unresolvable path, not a separate state.
- **HOB-79: the declaration's *truth* is not witnessed for every metric.** The column test
  compares `column.value_type` with `proto_value_type(metric.value_type())`, and the column type
  itself is set from that same declaration (`sampler.rs:1243`), so it proves the sampler reads
  the registry, not that each declaration matches the value the writer emits. `encode`
  (`sampler.rs:1269-1282`) turns a variant mismatch into `Quality::Unreadable`; a metric
  mis-declared the other way publishes `unreadable` values. Only metrics whose measured values
  are asserted (`cpu.busy_pct` bits, `psi.*.total`) would fail; `psi.*.avg10`, `host.load1/5/15`
  and `io.cost.vrate` have no measured-value assertion.
- **HOB-79: `ValueType::I64` is never declared in the baseline.** The mapping is total, but no
  production metric exercises the `i64` wire column.
- **HOB-79: `derived.cpu_pct` is declared `F64` and unproduced** (`metric.rs:1057-1065`); the column
  test asserts it publishes nothing, which is WIRE §4.7's rule.
- **HOB-77: only the `hello` result is fixtured.** `status.epoch` is the same field and parser,
  but no fixture carries a big epoch there; the binary frame header's `epoch` is a u64 header
  field (`fixtures/wire/u64-boundaries.json` has header epoch 7 and column values above 2^53,
  so the header field itself is not the fixture's subject).
- **HOB-77: the WIRE sentence is prose.** The docs-contract tests check links, headings and the
  closed vocabulary; no test can fail for a missing exactness sentence.
- **No lane ran, and no live probe.** The controller's registered `lint`, `selftest` and
  `conformance` lanes are the first evidence that these tests pass in `tester-unified-rust`;
  the compile probe only proves the tree compiles.

## 5. Hostile self-review over `5bbf06cc3..HEAD`

I read `git diff 5bbf06cc3..HEAD` as a whole (16 files). Findings fixed:

1. **The Python witness did not send a REP envelope.** The fixture is a hello *result*; sending
   its bytes as the whole payload makes the client refuse the reply as malformed (`ok`/`result`
   missing). Fixed in item 1's commit: the file bytes are wrapped as
   `{"ok":true,"result":<bytes>}` without re-encoding the epoch, so the client's decoder still
   reads the committed digits (`python/tests/test_client_conn.py:68-83`). Found by reading the
   test against `hostobs_client.envelope.check_rep`.
2. **The HOB-78 refusal message claimed less than its comparison.** `NotCgroup2` is returned for
   a missing marker *and* for a marker `Fs::read` refuses at the 4 KiB bound, but the message said
   "no cgroup.controllers file" — false for the bound case. The message now says
   "is not a cgroup2 tree (cgroup.controllers is missing or not a controller list)"
   (`sampler.rs:109-111`), the exact-string test pins it (`:2162-2172`), and DESIGN-GUIDE
   `:492-500` / PROBE-PROCESS `:402-405` name the same bound (fix commit `2f783647e`).
3. **`f64::from(u64)` does not compile.** The first probe returned E0277; the guard now casts
   (`hello.rs:252`). Fixed inside item 1's own commit; the final probe is green.

Consciously left (and why):

- The `watch` retry is untested (no fake-client harness for an example binary; the loop is
  bounded and the alternative is a test-only abstraction the example does not need).
- The metric-declaration-vs-writer check described in §4 (a cross-check per writer site would
  reach every `Value::` construction in the sampler; `encode` already turns a mismatch into a
  quality state, not a wrong number).
- The 4 KiB marker bound is a code const, not a configuration key: it bounds a read, not a host
  choice (`CGROUP_CONTROLLERS_MAX_BYTES`).
- The fixture's `verbs` list is plausible, not the level's full served set: the object is a parse
  fixture, and both clients require only that `verbs` be a string array.

### 5.1 What a reviewer should attack

- **`unavailable` in every copy of the closed list.** Verified at this head by a script: the
  registry has 35 entries at positions 1..35; `Code::ALL` has 35 variants in that order; the
  client's `ERROR_CODES` and `fake_probe.py:30` both have 35 names in that order; every name is
  present in WIRE §10. The WIRE list's order and the detail-key paragraph are the docs test's
  comparisons (`test_the_wire_list_is_the_registry_in_order`,
  `test_the_detail_keys_are_the_registrys`), not run here. `Code::fatal()` (`crates/serve/src/codes.rs:225-239`)
  does not contain it, so a retrying client keeps its connection; §9.1 assigns it minor 0
  (`docs/WIRE.md:1433`), and `PROTO_MINOR` is unchanged at 2. Attack: any copy's position or
  spelling; the tests at §1 cover each copy. One residual: `docs/CONSUMERS.md:819` and
  `docs/PROBE-PROCESS.md:561` are prose copies, unwitnessed as text.
- **The cgroup2 check against a plain directory with a marker.** It passes, by design: the check
  asks "is there a readable `cgroup.controllers`", not "is this the mount the kernel made". A
  plain directory that contains a ≤4 KiB file of that name is accepted and will be walked to
  zero rows; a real namespace root can have an empty list, and a subtree legitimately has the
  marker. The design trade is in DESIGN-GUIDE `:475-500`; the alternative (mount-table type
  matching) was rejected because it makes fixture trees and bind-mounted subtrees depend on
  spelling. The size bound now appears in the message and both documents.
- **The metric table drifting from the sampler's use.** The table→column wiring cannot drift
  silently (the total match plus the per-column test), but a *wrong declaration* can: change
  `psi.cpu.some.avg10` to `U64` and every test at this head still passes, while a tick publishes
  `unreadable` values for it. The metrics with measured-value assertions (`cpu.busy_pct`,
  `psi.*.total`) would fail. This is the one gap I would press a reviewer to judge: the fix is a
  witness per F64 metric (assert its published quality is `ok` on a fixture that supplies it),
  and it would make the declaration's truth, not just its wiring, load-bearing.
- **Whether the epoch fixture is a tautology.** It is not: the expected literals live in the
  tests, the actual values come from a committed file, and both clients read that file's bytes
  through their own decoders. Both guards show 2^53 + 1's nearest double is 2^53, so an
  f64-based reader changes the answer. The weak point is Python's first assertion, which uses
  the test's `json.loads` to check the file; the handshake assertion is the raw-bytes path. A
  reviewer should confirm the fixture is not regenerated by any tool (nothing writes
  `fixtures/hello/`), and that `cargo check --all-targets` is the only compiler evidence.

## 6. Reviewer's shortest path

1. `git log --oneline 5bbf06cc3..HEAD` (five commits) and `git show 9ad45a270 -- hostobs/fixtures/registry/error-codes.json`.
2. `git diff 5bbf06cc3..HEAD -- hostobs/bins/probe/src/sampler.rs` (HOB-78 check, HOB-79 metric
   spec, the tests) and `hostobs/crates/model/src/metric.rs` (declarations).
3. `git diff 5bbf06cc3..HEAD -- hostobs/docs` (WIRE §4.4/§4.5/§4.6/§10/§9.1, DESIGN-GUIDE,
   PROBE-PROCESS, CONSUMERS).
4. `git show cbf88746e` (HOB-77 in full: fixture, both tests, the two WIRE paragraphs).
5. The one test to read slowly: `hostobs/python/tests/test_client_conn.py:68` (the REP wrapping)
   and its Rust twin `hostobs/crates/client/src/hello.rs:247`.
6. Re-run the compile probe at `2f783647e` with the command in §3; then the controller's lanes.
