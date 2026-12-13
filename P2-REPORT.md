# P-2 REPORT — the trustworthy observer boundary (hostobs)

Package base `02f6e6e4b`, branch `hostobs-hostonfacts`, worktree
`/workspaces/vbpub/.worktrees/hostobs-hostonfacts`.

## 0. Status and receipts

| commit | subject |
|---|---|
| `161802b61` | hostfacts: one bounded, non-blocking acquisition worker (P-2 item 1) |
| `7961faa6c` | hostfacts: bound the publication map and type every acquisition state (P-2 item 2) |
| `c5cd6bcd9` | bins/probe/src/live.rs: serve host facts from the published map only (P-2 item 3) |
| `a101487b8` | hostobs/bins/probe/src/config.rs: make the facts keys a tested startup contract (P-2 item 4) |
| `1b170a76c` | hostobs/crates/serve/src/resource_limits.rs: validate the whole fact boundary (P-2 item 5) |
| `10475c7d3` | hostobs/crates/act/src/command.rs: bound the reply and the child exchange (P-2 item 6) |
| `98c68a63f` | hostobs: cargo fmt --all (10 files; formatting only) |
| `a40d83b84` | hostobs/bins/probe/src/hostfacts.rs: self-review fixes for the admission, map and reply bounds |
| `7f1449401`..`c0698479b` | fix round after the first lane run (five commits; §8.3) |
| report commit | `P2-REPORT.md` (this file; docs-only, no judged path) |

Compile receipt is bound to code head **`a40d83b84f69e8f3fcb0645fdb9e82e2dce805a6`** (the
last code head this implementer compiled; the fix round changed one public doc and one test, see
§8.3):

- host `r1002`; image `tester-unified-rust:rs-20261124b`, image id
  `sha256:244ec57b2c6894939efe53d0bde9d771aec3c95734a3dcb9d90a8ee02cccf9f9`;
  `rustc 1.99.1 (58cf8f9c3 2026-10-13)`, `cargo 1.99.1 (5f94df478 2026-08-27)`.
- `cargo fmt --all --check` → `FMTCHECK=0`.
- `cargo check --offline --locked --all-targets` → `CHECK=0`,
  `Finished dev profile ... in 12.05s`, no warnings.
- Command (archive the clean worktree, never `git archive`; `bash -c`, never `-lc`):

```bash
tar -C . -cf - --exclude 'hostobs/target' hostobs |
  scripts/controller/hx.sh r1002 'rm -rf /tmp/hostobs-p2-final/hostobs &&
    mkdir -p /tmp/hostobs-p2-final && tar -x -C /tmp/hostobs-p2-final &&
    mkdir -p /tmp/hostobs-p2-final/target-cache && chmod -R ugo+rwX /tmp/hostobs-p2-final'
scripts/controller/hx.sh r1002 'docker run --rm --cgroup-parent=dev-gates.slice \
  -v /tmp/hostobs-p2-final:/src:ro -v /tmp/hostobs-p2-final/target-cache:/home/gate/.cache \
  tester-unified-rust:rs-20261124b bash -c "cd /src/hostobs &&
  cargo fmt --all --check; echo FMTCHECK=\$?;
  cargo check --offline --locked --all-targets; echo CHECK=\$?"'
```

This is a compile probe, **not gate evidence**. No registered lane (`lint`, `selftest`,
`conformance`, `assay-r1`) was run by this implementer; no test ran in the devcontainer.
The first compile attempt at `/tmp/hostobs-p2-check` failed on a root-owned Docker-created
cache directory (`Permission denied ... /home/gate/.cache/hostobs-target...`); the fix was to
create the bind source as the remote user first (the anti-pattern in `AGENTS.md`, "a missing
bind source is created empty by Docker"). The failing attempt was not used as evidence.

## 1. What each numbered item actually did

### Item 1 — one bounded, non-blocking acquisition worker (`161802b61`)

- One named OS thread `hostobs-hostfacts`; `HostFactsWorker` and `spawn` at
  `hostobs/bins/probe/src/hostfacts.rs:396`, `:407`; loop `run` at `:461`; wake poll
  `WORKER_POLL` 50 ms at `:58`.
- Bounded queue, capacity `max(1, config.max_entries)`, entered only by `try_send`
  (`admit`, `:307`); a full queue is `Admission::Full`, never a parked sender. The serve
  turn (`HostFactsHandle::answer`, `:205`) returns in the turn that parsed the request.
- Deduplication is the `in_flight` set under the same map mutex as the entries; a duplicate
  request observes it and queues nothing (`:307`, and the in-flight branch of `:205`).
- Item 1 landed the worker, queue and publication seam; item 2 landed the map/record policy.
  Production wiring: `bins/probe/src/main.rs` starts the worker after the sampler and shuts it
  down after the driver returns (`main.rs:142`, `main.rs:157`).

### Item 2 — bounded publication map, typed states, complete-record policy (`7961faa6c`)

- `FactsConfig` at `hostfacts.rs:100` (`max_age_ns`, `max_entries`, `max_bytes`,
  `reply_max_bytes`); `FactsState` at `:113`; `Record` at `:142` (one `Facts`, one `Refused`,
  one `Retry`) and `FactsAnswer` at `:162`.
- Every entry carries `acquired_ns`; `is_stale` is `now.saturating_sub(acquired) > max_age_ns`
  (`:302`), so exactly the maximum age is still fresh.
- The worker does both resolution (`acquire`, `:485`) and the six slice reads
  (`slice_rows`, `:537`); `read_record` (`:503`) verifies **every** enclosing directory with
  `fs.meta` before the first file, so a vanished source is `facts-source-lost`, never rows of
  `unknown`.
- Bounds: `publish` (`:322`) removes the old value, inserts, then calls `evict` (`:351`).
  Entry bound by count, byte bound by `entry_bytes` (`:376`); eviction takes the smallest
  `acquired_ns`, excluding the just-published key unless it is the only entry. A record
  whose charge exceeds `max_bytes` is converted to `Retry(TooLarge)` before insertion.
- Distinguishable states: cold (no entry, admitted), stale (entry older than the window,
  refresh admitted or queue full), fresh, overloaded (cold miss, queue full), refused by the
  unit (stored `Refused`), lost source, too large.

### Item 3 — serve from the published map only (`c5cd6bcd9`)

- `bins/probe/src/live.rs:263` is the whole serve-side answer: it calls
  `HostFactsHandle::answer(&args.unit, self.now_ns)` and maps
  `Facts`/`Refused`/`Retry` to `Ok`/`Err`; it never calls the resolver, never touches `Fs`,
  never spawns, never waits.
- New wire codes joined the closed registry in the same commit: `crates/serve/src/codes.rs`
  (variants at `:64`, `ALL` at `:160`, names at `:200`, messages at `:266`),
  `crates/client/src/error.rs:62`, `fixtures/registry/error-codes.json` positions 29–34,
  `python/tests/fake_probe.py` `ERROR_CODES`.
- The exact documented contract was replaced in the same commit: `docs/WIRE.md` §4.13
  (`:815-860`) and §10 (`:1375`), `docs/PROBE-PROCESS.md` §(b) (`:61`) and §(g) (`:360`),
  `docs/CONSUMERS.md` (`:70-104`), `docs/DESIGN-GUIDE.md` (`:59`). The old per-tick cache and
  its test file `bins/probe/tests/resource_limits_cache.rs` were deleted with their subject;
  `bins/probe/tests/live_backend.rs` now uses `HostFactsHandle::refusing()`.
- Second-socket acceptance: `bins/probe/src/driver.rs:1453`
  `a_blocked_acquisition_leaves_a_second_socket_and_telemetry_served`; the resolver handshake
  is the only synchronisation (no sleep).
- Reply shapes (field names, `budget`, the pre-existing refusal spellings) are unchanged;
  `the_result_carries_exactly_the_wire_field_names`, `a_missing_fact_keeps_a_null_and_its_own_state`
  and `each_refusal_maps_to_its_wire_code` in `crates/serve/src/resource_limits.rs` continue to
  pin them, and the new codes are additive.

### Item 4 — the facts keys are a tested startup contract (`a101487b8`)

- Keys and ranges at `bins/probe/src/config.rs:42-44`, struct fields `:61-65`, mapping to the
  worker `facts_config` `:100-108`, semantic range refusals `:403-430`; the roots now require
  `systemd::normalised_absolute` (`:482-512`).
- Refusals: an absent key is a `serde` missing-field start-up refusal naming the key; `0`,
  `-1`, a quoted `"5000"`, and an above-ceiling value are refused naming the key; a range
  refusal is at the line that carries it (test assertion added in `a40d83b84`). Test
  `every_facts_key_is_required_and_each_refusal_names_its_key` at `:1242`.
- A legal non-default triple is shown to reach `FactsConfig` unchanged:
  `a_legal_facts_triple_reaches_the_acquisition_worker_config` at `:1289` (250 ms, 3 entries,
  32 KiB bytes, 16 KiB reply; `assert_ne!` against the shipped 5 s).
- Deployment: `deploy/hostobsd.toml:30-44` documents the window and both bounds; the shipped
  triple is `5000` / `256` / `524288` and `the_shipped_configuration_is_accepted` parses it.
- Contract details are in §4 below; the one missing witness (main.rs wiring) is in §7.

### Item 5 — validate the whole fact boundary (`1b170a76c`)

- `unit_name` now applies systemd's charset to every byte, including the first, and the 256-byte
  cap: `crates/serve/src/resource_limits.rs:63` (`unit_byte`, `:72`).
- `Resolution` keeps each property as `Option<String>` at `bins/probe/src/systemd.rs:41`;
  `parse_show` (`:83`) keeps `None` for omitted and `Some("")` for explicitly empty, refuses a
  repeated property (`slot.is_some()`), refuses non-UTF-8 instead of lossy decoding, and
  requires a `LoadState`.
- `normalised_absolute` (`:116`) is one leading separator, no duplicate/trailing separator
  (except `/`), no `.`/`..` component, no control byte. `resolve` (`:152`) checks the
  `FragmentPath` before any root comparison, checks strict component membership below a
  normalised authored root (`Path::starts_with` and `!= root`), and refuses an absolute but
  unnormalised `ControlGroup` as `cgroup-path-not-normalised` before any slice file.
- An omitted property is `internal`, not `unit-not-loaded`/`unit-not-running`; an explicitly
  empty `ControlGroup` is `unit-not-running`, explicitly empty `FragmentPath` is
  `unit-not-loaded`. Reasoning in `docs/DESIGN-GUIDE.md:40` ("Verified membership, not a
  prefix") and §4.13 of WIRE.
- **Deviation from the brief's wording:** the brief asked for "verified target membership (a
  canonicalised ancestor path appearing under an authored root) rather than
  `Path::starts_with`". The code is lexical normalisation plus component-wise
  `Path::starts_with`, with symlink-target canonicalisation deliberately rejected in
  DESIGN-GUIDE (a filesystem fact this pure seam does not own). The lexical design has
  witnesses (prefix sibling, root itself, unnormalised path); the canonical-target requirement
  does **not**. See §2 (5f) and §7.

### Item 6 — bound the reply and the child exchange (`10475c7d3`, plus `a40d83b84` docs)

- Reply arithmetic lives in `crates/serve/src/resource_limits.rs`: `WORST_FACT_VALUE_BYTES`
  `:430`, `WORST_LEAF_BYTES` `:435`, `WORST_ROW_BYTES` `:442`, `RESULT_PUNCTUATION_BYTES` `:446`,
  `REP_ENVELOPE_BYTES` `:452`, `f64_wire_bytes` `:461`, `reply_bytes_upper` `:473`.
- The worker projects the widest REP from the resolved strings **before** `fs.meta` or any
  slice read (`hostfacts.rs:503-536`) and returns `Retry(TooLarge)` if projection + 39 bytes
  exceeds `reply_max_bytes`; `main.rs:138` derives that bound from
  `LevelLimits::for_level(Level::Observer).max_reply_bytes` (16 KiB), not from a restated
  literal. A fact `f64` wider than 24 rendered bytes becomes `unknown` at the fact boundary
  (`limits_fact`, `hostfacts.rs:573`), so the leaf budget is a real bound (`Display` prints
  full decimal notation; `1e-300` is over 300 bytes).
- Child deadline: `hostobs_act::command::bounded` (`crates/act/src/command.rs:35`) keeps one
  `Instant`; every stdout read follows a `poll` readiness check inside that Instant; the exit
  wait, the read and the reap (`wait_for_exit` `:121`, `abandon` `:146`) share it. Output is
  bounded by `max_stdout` (a refusal, never a truncation). `crates/act/Cargo.toml` gained
  `rustix.workspace = true`; `Cargo.lock` records the dependency (rustix 1.1.6 was already
  locked).

## 2. Witness table

A witness is the test that fails when the named mutation is applied. `MISSING` means no test
fails for that mutation; the reason is stated.

### Item 1

| Requirement | Witness | Mutation it kills |
|---|---|---|
| One acquisition worker, off the serve turn | `driver.rs:1453 a_blocked_acquisition_leaves_a_second_socket_and_telemetry_served` | The handler calls `acquire`/a blocking child on the serve turn: the held acquisition blocks the second socket's reply and telemetry tick. |
| Bounded non-blocking admission; full queue answers immediately | `hostfacts.rs:839 a_full_queue_answers_overloaded_without_blocking` (fixed in `a40d83b84`) | `try_send` → `send`: the cold answer on a full queue parks the test thread/deadlocks. `Admission::Full` → `Cold`/`Stale`: the `Overloaded` assertion fails. |
| One refresh in flight per name; duplicate queues nothing | `hostfacts.rs:815 a_cold_request_is_answered_immediately_and_queued_once` | Remove the `in_flight` check/insert: the duplicate queues a second acquisition; the worker blocks on the one-shot `entered` handshake and `wait_idle` times out. |
| Queue never blocks the loop | `driver.rs:1453` (above) + `hostfacts.rs:839` | Same as the first two rows; the serve turn's answer is returned before any worker work. |

### Item 2

| Requirement | Witness | Mutation it kills |
|---|---|---|
| Entry bound enforced | `hostfacts.rs:966 the_entry_bound_evicts_the_oldest_record_first` | No eviction, or evicting the newest: the kept list is not `["middle.service","new.service"]` / `len != 2`. |
| Byte bound enforced, including long strings | `hostfacts.rs:993 the_byte_bound_evicts_the_oldest_and_a_single_oversized_record_is_too_large`; `hostfacts.rs:1030 a_record_with_paths_wider_than_a_unit_name_is_charged_what_it_stores` | No byte eviction: `map.bytes <= max` or the kept list fails. The pre-fix 2×256 per-row placeholder: the 1000-byte control group is charged ~1.4 KiB and published as `Facts` instead of `Retry(TooLarge)`. |
| Timestamp per entry; cold/stale/fresh boundary | `hostfacts.rs:914 the_max_age_boundary_is_inclusive_and_staleness_is_reported`; `hostfacts.rs:942 the_max_age_is_the_configured_value_and_two_configs_differ_at_their_own_bounds` | A compiled age literal (1 s/5 s/7 s) or `>=` at the boundary: one of the two 3 ms/9 ms windows, or the exact-age assertion, fails. |
| Complete record or typed failure, never partial | `hostfacts.rs:877 a_complete_record_is_published_with_every_enclosing_slice`; `hostfacts.rs:898 a_missing_slice_directory_is_source_lost_not_a_partial_record`; `hostfacts.rs:1186 a_record_is_read_only_after_every_source_directory_is_verified` | Read a slice without verifying all directories: the missing tree yields `unknown` rows (`Facts`) instead of `SourceLost`. |
| Eviction oldest first | `hostfacts.rs:966`; `hostfacts.rs:993` | Evict newest/random or grow silently: kept list/len/bytes assertions fail. |
| Cold distinguishable | `hostfacts.rs:815`; `hostfacts.rs:1138 a_stored_refusal_is_served_with_its_own_code` | Cold folded into another state: the `Cold` assertion fails. |
| Stale distinguishable | `hostfacts.rs:914`; `hostfacts.rs:1068 a_stale_record_answers_stale_when_its_refresh_cannot_be_queued` | Stale folded into overloaded (the pre-fix arm): the `Stale` assertion fails. |
| Refused distinguishable | `hostfacts.rs:1138 a_stored_refusal_is_served_with_its_own_code` | `Record::Refused(_)` mapped to `Internal` or to `Facts`: the `UnitNotRunning` assertion fails. |
| Overloaded distinguishable | `hostfacts.rs:839` | `Full` → `Cold`/old record: the `Overloaded` assertion fails. |
| Lost source distinguishable | `hostfacts.rs:898`; `hostfacts.rs:1186` | Missing dir → `Facts` with `unknown` leaves: the `SourceLost` assertion fails. |

### Item 3

| Requirement | Witness | Mutation it kills |
|---|---|---|
| Serve turn reads the map only, never blocks | `driver.rs:1453` | Handler blocks/spawns on the serve turn (same mutation as item 1): the second socket starves. |
| Serve turn never reads a slice file | **MISSING** | No test fails if `live.rs` adds an `fs` read while still calling `answer`; the second-socket test only catches a blocking path. `tools/check-lints.py` refuses a new `Command::new` outside `crates/act`, but there is no lint for a cgroup read. Structural evidence: `live.rs:263` has no `Fs` access. |
| Miss answers a typed retryable state | `hostfacts.rs:815`, `:839`, `:914`, `:898`, `:1068`, `:1093` | Collapsing any state to `Internal`/`Cold` fails its test (see item 2 rows). |
| Reply shapes unchanged apart from added states | Existing `crates/serve/src/resource_limits.rs` tests: `the_result_carries_exactly_the_wire_field_names`, `a_missing_fact_keeps_a_null_and_its_own_state`, `each_refusal_maps_to_its_wire_code` | Renaming a field, changing `budget`, or remapping an old refusal fails these unchanged tests. No new witness was needed. |
| Docs replaced in the same commit | Commit `c5cd6bcd9` (`git show`): WIRE §4.13/§10, PROBE-PROCESS §(b)/(g), CONSUMERS, DESIGN-GUIDE | A doc-only mutation is not testable; `git show c5cd6bcd9 -- docs/` is the evidence. The `lint` lane's mutation checks do not cover prose. |

### Item 4

| Requirement | Witness | Mutation it kills |
|---|---|---|
| Max age and both bounds read from configuration | `config.rs:1289 a_legal_facts_triple_reaches_the_acquisition_worker_config` | `facts_config` ignores the parsed keys or uses the shipped literal: the 250 ms/3/32768/16384 assertions (and `!= 5 s`) fail. |
| Absent key refused loudly and named | `config.rs:1242 every_facts_key_is_required_and_each_refusal_names_its_key` | A serde default (`#[serde(default)]`) or a fallback: the absent-key parse succeeds. A refusal without the key text: the `contains(field)` assertion fails. |
| Zero/negative/quoted/above-ceiling refused, key and line named | `config.rs:1242` (same test) | Dropping a range check: `0`/above-ceiling parses. Dropping the span: the `line {line}` assertion added in `a40d83b84` fails. |
| Freshness enforced independently of the sampler tick | `hostfacts.rs:942` (two configured ages at their own boundaries) | A literal age in `is_stale`: one of 3 ms/9 ms fails. A tick-keyed age: both fail. |
| Main wiring passes the configured `FactsConfig` | **MISSING** | Replacing `config.facts_config(reply_max_bytes)` in `main.rs:142` with a hardcoded `FactsConfig` passes every test; the binary wiring is not unit-tested (it needs listeners/store). The seam `facts_config` itself is tested. |
| Deploy documents the consumer decision window | `config.rs` `the_shipped_configuration_is_accepted` parses the file; the reasoning is prose in `deploy/hostobsd.toml:30-41`, no test can witness prose | A wrong value with a wrong comment would still parse; this is a documentation witness only. |

### Item 5

| Requirement | Witness | Mutation it kills |
|---|---|---|
| Whole unit name validated, not only first byte | `crates/serve/src/resource_limits.rs:582 the_unit_name_grammar_is_systemds_charset_without_a_leading_dash` | First-byte-only check: `$x`, `é.service`, `\u{7f}x`, `" x"` are accepted; the `!unit_name` assertions fail. `a\u{85}b` covers a bad byte after a legal opener. |
| Explicit empty distinguishable from omitted | `systemd.rs:372 an_explicitly_empty_property_stays_empty_and_is_distinguishable_from_omitted`; `tests/resource_limits.rs:121 an_omitted_property_is_internal_not_a_unit_verdict` | Folding `Some("")` into `None` (or the reverse): `Some("")` vs `None` / `assert_ne!`, or the unit-not-running vs internal outcomes, fail. |
| Repeated property refused, not last-wins | `systemd.rs:387 a_repeated_property_is_refused_instead_of_last_wins` | Removing the `slot.is_some()` check: the second `LoadState`/`FragmentPath`/`ControlGroup` decides and `parse_show` returns `Ok`, failing the `Err(Internal)` assertion. |
| No lossy decode | `systemd.rs:404 a_value_that_is_not_utf8_is_refused_instead_of_lossy_decoded` | `std::str::from_utf8_lossy`: a `\xff` path becomes U+FFFD and is accepted; the `Err(Internal)` assertion fails. |
| Unnormalised fragment refused before root comparison | `bins/probe/tests/resource_limits.rs:157 an_unnormalised_fragment_path_is_not_loaded_before_any_root_comparison` | Skipping `normalised_absolute` on the fragment: all four `..`/`.`/`//`/trailing-slash paths start with the root and would be accepted; the `UnitNotLoaded` assertions fail. |
| Absolute but unnormalised control group refused before read | `tests/resource_limits.rs:201 an_absolute_but_unnormalised_control_group_is_refused_before_any_read` | Skipping the control-group normalisation: all four spellings are accepted (or become `internal`), not `CgroupPathNotNormalised`; `/` must still be accepted. |
| Component membership, not a string prefix; root itself not a unit | `tests/resource_limits.rs:187 a_prefix_sibling_of_an_authored_root_is_not_below_it`; `:176 an_authored_root_itself_is_not_a_unit_file_below_it` | String `starts_with`: `/usr/lib/systemd/systemfoo` is accepted. Dropping `fragment != root`: the directory itself is accepted. |
| **The brief's canonicalised target membership** | **MISSING** | The implementation is lexical (`Path::starts_with` on a normalised path, `systemd.rs:166-170`); it does not canonicalise symlink targets. No test can fail for a canonicalisation that is not performed. Reason in DESIGN-GUIDE (`:40`); this is a deviation, not an untested branch. |
| Successful but incomplete record not `unit-not-running` | `tests/resource_limits.rs:121` (omitted ControlGroup) and `systemd.rs:372` | Omitted `ControlGroup` → `UnitNotRunning`/`Option::unwrap_or_default`: the `Internal` assertion fails. |
| Authored roots normalised at start-up | `config.rs:1174 the_resource_limits_table_is_required_and_its_roots_are_absolute_and_nonempty` (new `//`/`./`/trailing cases) | Dropping `normalised_absolute` from `parse_authored_roots`: `/usr/lib//systemd/system` etc. are accepted, failing the refusal assertion. |

### Item 6

| Requirement | Witness | Mutation it kills |
|---|---|---|
| Reply bound computed before facts are read | `hostfacts.rs:1093 a_reply_over_the_observer_bound_is_refused_before_any_slice_is_read` | Moving the projection after directory verification: the empty fixture yields `SourceLost` for the narrow bound instead of `TooLarge`; the assertion fails. The wide-bound rerun proves the bound, not the absent tree, made the first answer. |
| The arithmetic is the wire's | `crates/serve/src/resource_limits.rs:785 the_reply_bound_arithmetic_is_the_one_wire_states` | Any wrong constant (leaf, row, punctuation, envelope) or leaf count fails its pinned equality. |
| The upper bound covers the rendered worst case | `resource_limits.rs:800 a_rendered_worst_case_result_is_below_its_upper_bound` | An understated leaf/string charge: `result_json(facts).len() > upper`, failing. |
| The bound is reached by depth, not by an ordinary record | `resource_limits.rs:828 the_observer_bound_is_crossed_by_depth_not_by_an_ordinary_record` | 6 rows must fit and 15 rows must cross 16 KiB; changing the arithmetic/row count flips one side. |
| A wide `f64` cannot break the leaf budget | `hostfacts.rs:1128 a_f64_fact_wider_than_the_leaf_budget_is_unknown`; `resource_limits.rs:844 a_f64_wider_than_the_leaf_budget_is_not_what_the_bound_covers` | Removing the width check: `1e-300` becomes a fact and the serve bound no longer covers it. |
| Child deadline covers the exit wait, the read and the reap | `crates/act/src/command.rs:196 a_grandchild_holding_the_stdout_pipe_does_not_outlive_the_deadline` | A blocking stdout read without a poll: `sh -c 'sleep 30 & exit 0'` returns after 30 s with `Some`, not `None` at 50 ms. |
| A child that keeps running is abandoned at the deadline | `command.rs:214 a_child_that_writes_then_keeps_running_is_abandoned_at_the_deadline` | Read only after the exit, or no deadline on the read: the partial answer is returned after 30 s, failing `None`. |
| Closed stdout without an exit is still bounded | `command.rs:250 a_child_that_closes_stdout_and_keeps_running_is_still_bounded` | Treating EOF as an exit: `sh -c 'exec 1>&-; sleep 30'` returns `Some` immediately, failing `None`. |
| A never-ending child is killed at the deadline | `command.rs:264 a_child_that_never_ends_is_abandoned_at_the_deadline` | No deadline check: the busy loop hangs the test. |
| Bounded stdout | `command.rs:229 a_child_that_writes_a_large_stream_is_bounded`; `command.rs:170 an_answer_longer_than_the_bound_is_refused_rather_than_truncated` | Returning a truncated answer or no bound: the 20,000-byte stream with `max_stdout=64` returns `Some`, failing `None`. |
| The child is *reaped* | **MISSING** | `abandon` (`command.rs:146`) calls `kill` then `wait`; no test observes the wait. The deadline tests prove the return, not the reap. Structural evidence only. |

### Package acceptance

| Requirement | Witness | Mutation it kills |
|---|---|---|
| A fake worker held inside acquisition; a second socket gets telemetry and a normal reply; no sleep, deterministic handshake | `driver.rs:1453` | Same as item 1/3: blocking handler starves the second socket. |
| Bounded admissions under N concurrent requests, counted operations | **MISSING** | There is no N-concurrent test and no operation counter. The two unit tests (`a_cold...` dedupe, `a_full_queue...` full) cover the mechanism sequentially. |
| Cold, stale, completed, refused, overloaded, lost-source distinguishable by test and documented with exact names | `hostfacts.rs:815`, `:914`, `:877`, `:1138`, `:839`, `:898`; WIRE §10 `:1375` and §4.13 `:850` | Collapsing any state fails its row above; WIRE's list is the closed registry fixture. |
| Maximum age enforced independently of the sampler tick; a test fails if read from a literal | `hostfacts.rs:942`; `config.rs:1289` | Same as item 4 rows; `MISSING` only for the main.rs wiring. |
| Every acceptance test is a witness | This table | A missing witness is printed as `MISSING`, not omitted. |
| Compile-check only via the documented exception | §0 receipt | — |

## 3. The bounds as arithmetic

Let `A = facts_max_age_ms`, `E = facts_max_entries`, `B = facts_max_bytes`,
`R = reply_max_bytes` (the observer level's `max_reply_bytes`, 16 384 in this build).

### 3.1 Queue

- Capacity `Q = max(1, E)` (`hostfacts.rs:410`); `E` is validated `1..=4096`.
- `in_flight` holds every name that was admitted and is not yet published: the queued names
  plus the one the worker has taken off the queue. `admit` checks `in_flight` first, so a name
  is present at most once (`:307`).
- **Inequality:** queued names `≤ Q`; `in_flight.len() ≤ Q + 1`, because the worker can hold
  one name while the queue is full (the fixed `a_full_queue_answers_overloaded_without_blocking`
  constructs exactly that state). Total outstanding is `in_flight`, so it can be `Q + 1`.
- **Exactly at the bound:** the next `try_send` returns `Err(Full)`. A cold name then answers
  `facts-cold` only if it is already in flight; otherwise `facts-overloaded` and nothing is
  queued. A stale name answers `facts-stale` and nothing is queued. A duplicate in-flight name
  answers `facts-cold`/`facts-stale` and nothing is queued. `answer` never parks on the queue.
- `WORKER_POLL` (50 ms) is the worker's idle wake; it is not a bound on the queue.

### 3.2 Map entries

- **Inequality:** `entries.len() ≤ E` after every `publish`. `publish` inserts first
  (temporarily `E+1`), then `evict` while `len > E`, removing the smallest `acquired_ns`
  (`hostfacts.rs:351`).
- **Exactly at the bound:** publishing the `E+1`-th entry removes the oldest entry that is not
  the just-published one. With `E = 1`, the old entry is the victim and the new one stays. Ties
  in `acquired_ns` fall to `BTreeMap` order; the policy is oldest-first, tie order unspecified.

### 3.3 Map bytes

- **Charge** (`entry_bytes`, `hostfacts.rs:376`):
  - completed record: `reply_bytes_upper(facts.unit, facts.control_group, rows) + 39`, where
    `39 = REP_ENVELOPE_BYTES`; this is the projected wire size, with **actual escaped string
    lengths**, not a per-row constant. `rows` are the record's `(unit, control_group)` pairs.
  - refused/retry record: `unit.len()` (the map key; ≤ 256 in production).
- **Worker-produced records:** `read_record` refuses `projection + 39 > R` (`:520-530`), so
  every published completed record charges `≤ R = 16 384`. A failure charges `≤ 256`.
- **Validation floor:** `B ≥ 32 768 > R`, so under validated configuration a single record
  always fits; the `publish` over-bound conversion to `TooLarge` (`:325-330`) is therefore
  unreachable with validated keys (a test config below 2 KiB reaches it, and it remains a
  defense in depth if `R` ever grows past `B`).
- **Inequality:** after `evict`, `bytes ≤ B`. `evict` removes the oldest non-keep entry while
  `entries.len() > 1 && bytes > B`. With one entry left, its charge is ≤ `B` under validated
  keys, so the loop terminates with the bound true.
- **Exactly at the bound:** `bytes == B` is accepted (`>` is the test). Publishing one more
  entry makes `bytes > B`; the oldest other entry is removed until `bytes ≤ B`. If the new
  entry itself had exceeded `B`, it was converted to `TooLarge` (charge `unit.len()`) before
  insertion.
- The charge is a **stored/wire projection**, not an allocator measurement; it over-approximates
  the row's rendered bytes but does not account for allocator headers. It is a policy bound,
  which is what `facts_max_bytes` documents.

### 3.4 Reply

- `projection = 38 + escaped(unit) + escaped(control_group) + Σ_rows(1123 + escaped(row.unit)
  + escaped(row.control_group)) + (rows - 1)` (`reply_bytes_upper`, `:473`).
  `escaped(s) = 2 + len_utf8(s)`, plus 1 for each `"`/`\`, plus 4 more for each control byte
  (`encode.rs:74 string_bytes`).
- Row constants: `1123 = 273 + 17 × 50` (`WORST_ROW_BYTES`); a leaf is
  `9 + 24 + 10 + 5 + 2 = 50` (`WORST_LEAF_BYTES`); state names are at most `value` (5) for a
  readable leaf and `null` (4) for a missing one; the unreadable states' longer names are
  carried as `unknown`/`unsupported` with a null value, which `9 + 24 + 10 + 5 + 2` still
  bounds. The result punctuation is 38; the JSON line envelope is 39 (`{"ok":true,"corr":N,
  "result":R}`, `N` at most 10 digits).
- **Inequality:** the worker refuses `projection + 39 > R`; it accepts `==`. With the longest
  legal unit (256 bytes, escaped 258) and `control_group = /system.slice/foo.service`, a row's
  strings cost `14 + 15 = 29`, so `projection(n) = 323 + 1153 n`:
  - `n = 6` → 7 241 + 39 = 7 280 ≤ 16 384 (an ordinary record is served);
  - `n = 13` → 15 312 + 39 = 15 351 ≤ 16 384;
  - `n = 14` → 16 465 + 39 = 16 504 > 16 384 → `facts-too-large`.
  The tests use 6 and 15; the true crossing is between 13 and 14 rows, so the WIRE sentence
  "15 rows cross" is true but not minimal.
- **Exactly at the bound:** `projection + 39 == R` is accepted and rendered at the JSON line's
  maximum; one more byte/row refuses `facts-too-large` **before** `fs.meta` or any slice read
  (`hostfacts.rs:503`). No tree work is paid for the refusal.

### 3.5 Child deadline

- One `Instant` is taken after `spawn`; every loop computes
  `left = deadline.saturating_sub(started.elapsed())` (`command.rs:62`). If `left.is_zero()`,
  `abandon` (`kill` + `wait`) and return `None`.
- The `poll` timeout is `min(poll, left)` (`:75`), so no poll exceeds the deadline. A blocking
  read is issued only after `IN|HUP|ERR` readiness; a read after readiness cannot wait for a
  producer that is not ready. Output is accumulated and refused when `collected > max_stdout`.
- `wait_for_exit` (the EOF-without-exit path) also checks `left.is_zero()` before each sleep,
  and calls `abandon` at the deadline (`:121-136`).
- **Inequality:** the exchange's wall clock is `≤ deadline + one poll slice (≤10 ms) + the
  kill/wait`. `abandon`'s `wait` is for the direct child, which `SIGKILL` cannot ignore.
- **Exactly at the bound:** reaching `left == 0` (including equality) abandons and returns
  `None`; it does not wait for the child's exit and does not read the pipe. A descendant that
  holds the pipe open is left running; the reader is not blocked on it.

## 4. Item-4 config contract

Keys (all required; `bins/probe/src/config.rs:42-44`, struct `:61-65`, parse `:403-430`):

| key | type / range | refusal |
|---|---|---|
| `resource_limits.facts_max_age_ms` | `u32`, 100..=60 000 | absent: serde missing-field naming the key; `0`, `-1`, `"5000"`, `60001`: refusal naming the key; range refusal at its line |
| `resource_limits.facts_max_entries` | `u32`, 1..=4 096 | same five cases; names `facts_max_entries` |
| `resource_limits.facts_max_bytes` | `u64`, 32 768..=16 777 216 | same five cases; names `facts_max_bytes` |

- `facts_config(reply_max_bytes)` (`config.rs:100-108`) converts the ms key to ns with
  `saturating_mul(1_000_000)` and copies the two bounds. `reply_max_bytes` is **not** a fourth
  key: `main.rs:138` derives it from `LevelLimits::for_level(Level::Observer).max_reply_bytes`
  (16 KiB), the serving core's own bound.
- Missing values are refused by `serde` at deserialisation before any service starts; the
  table and all three keys are mandatory. There is no `#[serde(default)]`, no
  `unwrap_or(literal)` for these keys, and no compiled fallback in `facts_config`.
- Range refusals use `ConfigError::semantic`, which formats `line L:C key K: message`; the
  test added in `a40d83b84` pins the line for the above-ceiling case.
- `deploy/hostobsd.toml` ships `5000` / `256` / `524288` (`:42-44`). The shipped configuration
  is parsed by `the_shipped_configuration_is_accepted`.
- **Where the window's value comes from.** The publication window is the probe's
  `probe.tick_ms` (1000 ms in the shipped file, `deploy/hostobsd.toml:4`); the acquisition
  timestamp is on the probe's monotonic clock. The shipped age is **five whole publication
  windows**: `facts_max_age_ms = 5 × probe.tick_ms = 5 × 1000 = 5000` (`deploy:33-42`,
  `docs/PROBE-PROCESS.md:367`, `docs/CONSUMERS.md:73`). The consumer this is derived for reads
  the host once, at guest admission, not per tick: `vm-lab/src/vm_lab/core.py:1008`
  `cgroup_preflight`, `:1014` `find_cgroup_inspector`. vm-lab is still on cgpd for this read
  (`docs/CONSUMERS.md:104`), so **no numeric "vm-lab publication window" exists in this
  repository**; a search of `vm-lab/`, `hostobs/`, `cgprofile/`, `mdt-cockpit/` found none.
  The honest derivation is therefore: the unit is the probe's publication window (not a taste),
  five is the maximum lag one admission decision may act on, and a host that changes
  `probe.tick_ms` must change the key by the same factor. The 5 itself is a consumer-policy
  multiple, not a number read from a vm-lab file; it is documented as such.
- The age is independent of the sampler tick at runtime: `is_stale` compares the wall/mono
  acquisition timestamp with `max_age_ns`, not a tick sequence (`hostfacts.rs:302`).

## 5. The package's decisions (`D-P2-…`; hostobs has no trove in this tree, so these are
recorded here rather than in a decision log)

| id | decision | alternative rejected |
|---|---|---|
| D-P2-1 | Acquisition states are **wire codes**: `facts-cold`, `facts-stale`, `facts-overloaded`, `facts-source-lost`, `facts-too-large`, plus `cgroup-path-not-normalised`. Additive to the closed registry at positions 29–34, minor of the verb; reply shape unchanged. | A separate `state` field/boolean or a new envelope field: breaks the closed code registry and every consumer's error handling; a new reply shape is a verb-minor change with a larger blast radius. |
| D-P2-2 | **Staleness boundary:** `now - acquired > max_age` (exactly the age is fresh). | `>=` (the boundary would answer stale one ns early) and a tick sequence (would expire inside a tick and could not be configured independently of the sampler). |
| D-P2-3 | **Map charge:** the projected wire size of the record (`reply_bytes_upper + 39`), with actual escaped strings; failures charge the name. | A per-row constant with two 256-byte string slots: undercharged an ancestor control group longer than 256 B (fixed in `a40d83b84`). A rendered `result_json` exact length was not used because the projection is available before publication and is already an upper bound. |
| D-P2-4 | **Eviction:** oldest `acquired_ns` first, never the just-published key unless it is alone. | Silent growth; refusing the new record (turns a bound into a stale-map failure); random/LRU eviction (no defined policy, a clock is enough). |
| D-P2-5 | **`Overloaded`/`Stale`:** a cold miss with a full queue is `facts-overloaded`; a stale record with a full queue is `facts-stale` (the record is the answer, nothing is queued). A stored failure is repeated while its entry is fresh; after the window, `facts-stale` + one refresh. | `facts-overloaded` for a stale record (the pre-`a40d83b84` arm; it contradicted the decision and three documents and hid the fact that a record exists). Per-retry re-acquisition of a stored `facts-source-lost`/`facts-too-large`: one child per retry, an amplification for a structural failure. |
| D-P2-6 | **`rustix` in `crates/act`:** use `rustix::event::poll` (and block on readiness) inside the one deadline; `rustix` was already a locked dependency; `crates/act/Cargo.toml` and `Cargo.lock` gained it. | Enabling `rustix::fs`/`O_NONBLOCK`: the workspace's rustix features are `std,event,net,time`; adding `fs` changes a shared dependency for kernel/probe and was not needed. A reader thread per child was rejected (unbounded threads). |
| D-P2-7 | **Reply envelope is the JSON line's 39 bytes** (corr ≤10 digits), not the binary REP's 21. | 21: the observer's limit is on the JSON line measured by WIRE §5.1; a 21-byte check would certify a line that exceeds it. |
| D-P2-8 | **A rendered `f64` wider than 24 bytes becomes `unknown`** at the fact boundary. | Trusting `WORST_LEAF_BYTES` for any `f64`: `Display` prints full decimal notation (`1e-300` >300 bytes), so the leaf budget would not bound the reply. |
| D-P2-9 | **Fragment trust is lexical:** normalise the path, require a strict component-wise descendant of a normalised authored root (`Path::starts_with`, `!= root`). Symlink targets are not resolved. | Canonicalised target membership (the brief's wording): needs a filesystem fact in a pure seam, and the fragment is never opened; the answer would differ by host. **This is a deliberate deviation from the brief; see §7.** |
| D-P2-10 | **`parse_show` keeps per-property `Option`:** `None` omitted, `Some("")` explicitly empty; a repeat or non-UTF-8 is `internal`. | Folding empty and omitted (an incomplete answer became `unit-not-running`); last-wins; lossy decode. |
| D-P2-11 | **The freshness window is 5 publication windows** of `probe.tick_ms`; it is a required key, not a compiled fallback. | A vm-lab number: none exists (see §4); 1 tick (a miss would make `facts-stale` normal); a taste without a unit. |
| (retired) | HOB-126's per-tick resolution cache and `D-HOB126-1` are superseded; the cache and its test file are deleted. | Keeping the cache alongside the worker: two authorities for the same fact and the serve turn still pays per new name. |

## 6. Documentation changes (exact sites and new claims)

| site | new wording / claim |
|---|---|
| `docs/WIRE.md` §4.13 `:800-860` | Fragment and `ControlGroup` are normalised before comparison/read; omitted/repeated/non-UTF-8 are `internal`; explicit empty has its unit verdict; the serve turn reads a published record; cold/stale/overloaded/source-lost/too-large; a stored failure repeats until stale; the reply arithmetic (leaf 50, row 1123, result 38, envelope 39) and the pre-read projection. §10 `:1375`: five new codes in the closed list. |
| `docs/WIRE.md` `:833-842`, `:857-860` | "retryable" is defined for all five states; a stored failure repeats while fresh and becomes `facts-stale` after the window; no request retains a reply. (This also fixed the earlier inconsistency where one sentence listed four retryable states and the next listed five.) |
| `docs/PROBE-PROCESS.md` §(b) `:61-80` | `annotate` is the one blocking backend; `resource-limits` reads the map, admits with `try_send`, answers cold/stale/overloaded, runs one worker with the bounded child and byte-bounded slice reads, projects the reply before reading, and publishes a complete record or a typed failure. §(g) `:360-370` adds the three keys, their ranges and the derivation. |
| `docs/CONSUMERS.md` `:70-104` | The serve turn never waits for `systemctl`/cgroup; cold first request; the five states; retry after the maximum age (or a cold/overloaded retry) admits one refresh; a stored failure's recovery latency is one window; the refusal vocabulary adds `cgroup-path-not-normalised`; the shipped 5 s is five publication windows; the adopter chooses against its decision interval. |
| `docs/DESIGN-GUIDE.md` `:40-75`, `:93-123` | Lexical normalised membership (with the rejected symlink alternative); one worker, bounded queue, one in flight per name, stored-failure window, reply projection, no per-UID credit (HOB-133 superseded); the slice facts are acquired with the record; the process-wide map; the closed vocabulary. |
| `hostobs/README.md` `:58` | The host-facts bullet adds `cgroup-path-not-normalised`, the one worker, and the five retryable states. |
| `deploy/hostobsd.toml` `:30-44` | The three keys and values: 5 s = five publication windows of `probe.tick_ms`; 256 entries; 512 KiB; the start-admission read this verb is being built for (vm-lab is still on cgpd). |
| code docs | `SystemctlResolver` no longer mentions the deleted per-tick cache (`systemd.rs:196-200`); `bounded` no longer claims a non-blocking pipe (`command.rs:36-46`); `FactsStale` says the queue may be full (`serve/resource_limits.rs:380-389`); `entry_bytes` says actual strings (`hostfacts.rs:370-385`); the large-stream test says what it witnesses (`command.rs:229`). |

## 7. What is NOT covered (plainly)

- **No live host proof.** No gate or run here used a real systemd or a real cgroup tree.
  `resource-limits` on a real host is still owed (README's own sentence).
- **No test run.** The devcontainer is a cockpit; no lane was claimed. The only execution is
  `cargo check`/`fmt --check` on `r1002` (§0). A lane can still find a test that does not
  compile only under its profile; the compile probe is `--all-targets`, but it is not a gate.
- **5f is not implemented as worded (canonical target membership).** The code is lexical
  normalisation + component-wise `Path::starts_with` (`systemd.rs:166-170`); symlink targets are
  not canonicalised. DESIGN-GUIDE gives the rejection (a filesystem fact in a pure seam, an
  answer that differs by host); this is a **deviation from the brief**, not a hidden gap. A
  reviewer must decide whether the brief's literal requirement or the documented lexical design
  governs. The lexical side has witnesses (prefix, root, unnormalised); canonical target has
  `MISSING`.
- **Main wiring is not tested.** `main.rs:142` calling `config.facts_config(...)` has no test;
  a hardcoded `FactsConfig` there would pass every unit test. `facts_config` itself is tested.
- **No N-concurrent churn test and no operation counter.** The package acceptance asked for N
  concurrent requests against a full queue, counted by operations. The two sequential tests
  cover deduplication and a full queue; the concurrency claim is `MISSING`.
- **No test that `live.rs` never reads a slice file.** The handler's code shape and the lint
  (`Command::new` only in `crates/act`) constrain a spawn; a new `fs` read in `live.rs` would
  not be caught by the second-socket test. `MISSING`; structural evidence only.
- **The child's reap is not observed.** `abandon` calls `kill` then `wait` (`command.rs:146`);
  the tests prove the deadline return, not the wait. `MISSING` for reap observability.
- **Facts are a projection charge, not allocator bytes.** `facts_max_bytes` bounds the
  projected wire size; allocator headers/`String` capacity are not measured.
- **`Record::Retry` can hold states that are never published** (`Cold`, `Stale`, `Overloaded`).
  Only `SourceLost` and `TooLarge` are published; the enum is reused for answers. A reviewer may
  want a narrower type; it is left to avoid changing the public `Record`/`FactsAnswer` shape.
- **`publish`'s over-bound conversion is unreachable under validated keys** (`B ≥ 32 768 > R`);
  it is defense in depth for a future `R > B`, reached only by a test config.
- **`facts_max_age_ms`'s 5 is a policy multiple**, not a number derived from a vm-lab file;
  no such number exists (§4). The *unit* is the publication window; the multiple is documented.
- **`CGROUP_MOUNT` (`/sys/fs/cgroup`) is a fixed host fact, not a key.** Re-rooting under
  `probe.cgroup_root` was rejected in DESIGN-GUIDE because that key licenses a subtree/fixture
  tree and would make healthy slices answer `unsupported`. A host that mounts cgroups elsewhere
  is not supported by a config key.
- **`WORKER_POLL` 50 ms, `RESOLVE_DEADLINE` 2 s, `MAX_SHOW_BYTES` 16 KiB, `MAX_UNIT_BYTES`
  256, and `WORST_*` are implementation constants**, not deployment configuration. They bound
  work rather than express a host choice; the config keys that are host choices are the three
  in §4.
- **The baseline fmt debt is fixed by `98c68a63f`** (10 files, formatting only); before it the
  baseline failed `cargo fmt --all --check`. The `lint` lane would refuse an unformatted tree.
- **HOB-133 was not edited in `KNOWN_ISSUES_TODO_BACKLOG.md`.** The controller owns that file
  (HOB-133 is already marked superseded; HOB-134/135/136/137 are filed on `main`). The package
  only says "superseded" in its docs.
- **No test of the real `main.rs` Config→worker wiring**; see above.
- **A child that writes a large stream is bounded, but the test does not prove the pipe-drain
  deadlock case** (20 000 bytes can fit a 64 KiB pipe). The drain is witnessed by
  `a_child_that_writes_then_keeps_running_is_abandoned_at_the_deadline`; the test name/comment
  were narrowed in `a40d83b84`.

## 8. Self-review (the hostile reviewer's pass)

I read `git diff 02f6e6e4b..HEAD` as a whole (not the pieces), including the full `hostfacts.rs`,
the serve bounds, the systemd chain, `command.rs`, the docs and the six commits. The findings:

### 8.1 Fixed in `a40d83b84` (cheap and in scope)

1. **A red/flaky test in the delivered package.** `a_full_queue_answers_overloaded_without_blocking`
   queued 4 names with a capacity-4 queue; after the worker took the first name (the test waits
   for the handshake), the queue had 3 free slots, so `cold.service` was *admitted* and answered
   `facts-cold`, not `facts-overloaded`. If the worker had not yet taken unit0, the 4th loop
   answer would instead have found the queue full and failed the `Cold` assertion. The test was
   deterministic in neither timing nor outcome. Fixed: one `unit0` answer, wait for `entered`
   (the worker holds it and the queue is empty), then fill exactly four names, then the cold
   name. That is the correct witness for the full-queue mutation (a `send` would deadlock here).
2. **Stale + full queue answered `facts-overloaded`, contradicting the decision and three
   documents** (WIRE's cold-only sentence, DESIGN-GUIDE, CONSUMERS, and the recorded decision
   "a stale request with a full queue answers facts-stale"). Fixed the arm to `facts-stale`; a
   new test pins it; the docs now say the old record is the answer.
3. **The map byte charge undercharged long paths.** `ROW_BYTES = 17*50 + 2*256` assumed each
   row's two strings were ≤ 256 B, but an ancestor control group can be much longer than a unit
   name. `entry_bytes` now charges `reply_bytes_upper + 39` with the record's actual strings; a
   1000-byte control group test shows the record becomes `TooLarge` at a 2 KiB bound (the old
   charge published it).
4. **`SystemctlResolver`'s doc referenced the deleted per-tick cache.** Fixed to "one call per
   refresh; the serve turn never calls it".
5. **`bounded`'s doc claimed "the stdout pipe cannot be made non-blocking"** — the code never
   makes the pipe non-blocking; it polls before a blocking read. Fixed the failure list.
6. **The large-stream test name/comment claimed it witnessed a pipe-buffer deadlock**; 20 000
   bytes can fit a 64 KiB pipe, so it witnesses the `max_stdout` bound, not the drain. Renamed
   and the comment now points at the test that does witness the drain.
7. **`FactsStale` said "a refresh was admitted"** — with a full queue it is not. Fixed.
8. **The range-refusal doc sentence "names the key at its line" had no witness**; the test
   checked only the key. Added the line assertion for the above-ceiling case.
9. **No witness for a stored refusal being served with its own code** (the only refusal test
   then used a queue-less handle, which answers `internal`). Added
   `a_stored_refusal_is_served_with_its_own_code`.
10. **The stored-failure policy had no witness**; added
    `a_stored_failure_is_repeated_without_reacquiring_while_fresh` so the "retry after the
    window" contract cannot silently become "re-acquire on every retry".
11. **The map charge change needed a witness**; added
    `a_record_with_paths_wider_than_a_unit_name_is_charged_what_it_stores`.

### 8.2 Attack points a reviewer should still press (left, with why)

- **Blocking paths.** The serve turn has no blocking call: `answer` takes the map mutex, does
  `try_send`, and returns (`hostfacts.rs:205`). The worker is one thread; `shutdown`/`Drop`
  joins it, so a stop waits for at most one in-flight child (`RESOLVE_DEADLINE` 2 s) plus the
  50 ms wake. That is a bounded shutdown delay, not zero; the brief asked to remove *unbounded*
  delay, and 2 s is the child's own bound. `wait_idle` is a blocking method on the public
  handle but no production caller uses it (tests only); a reviewer may want it `#[cfg(test)]`.
- **The map lock is held across a clone.** `answer` clones a `LimitsFacts` under the mutex
  (`hostfacts.rs:217`) to return a value after the guard drops. The clone is bounded by the
  reply projection (≤16 KiB) and performs no I/O; the worker's `publish` waits only for that
  memcpy. The alternative — `Arc<LimitsFacts>` in `Record`/`FactsAnswer` — removes the clone but
  changes the public enum shape and the tests; left as a wider change, not a hidden defect.
- **Stored `Retry` recovery.** A stored `facts-source-lost`/`facts-too-large` is repeated while
  the entry is fresh; a retry after `facts_max_age_ms` gets `facts-stale` and one refresh. This
  is the chosen policy (one child per window, not per retry); the docs now state it. A reviewer
  who wants immediate recovery must weigh the structural-failure amplification (every retry of
  `facts-too-large` starts `systemctl`) against the ≤5 s recovery latency.
- **States reachable only through an impossible condition.** `Record::Retry(Cold/Stale/
  Overloaded)` is constructible but never published (only `SourceLost`/`TooLarge`). The enum is
  reused for serve answers; narrowed only if the public type is allowed to change. A worker
  panic is the one real hole: it drops the receiver with `in_flight` entries still marked, so a
  cold name would answer `facts-cold` forever and `wait_idle` would never return. No test forces
  a panic; a `Drop` guard in the worker thread that clears `in_flight` and notifies `idle` is
  the fix if the reviewer wants panic-resilience. Left because a panic in the resolver/`Fs`
  seams is already a bug, and the process has no recovery policy for it.
- **Literals that belong in config.** `WORKER_POLL` (50 ms), `CGROUP_MOUNT`
  (`/sys/fs/cgroup`), `RESOLVE_DEADLINE` (2 s), `MAX_SHOW_BYTES` (16 KiB), `MAX_UNIT_BYTES`
  (256), and the wire `WORST_*` constants are code bounds, not host choices. The three keys in
  §4 are the host choices. `CGROUP_MOUNT` is deliberately not `probe.cgroup_root` (DESIGN-GUIDE
  explains the subtree/fixture trap). If a host mounts cgroups elsewhere, the verb has no key
  for it; that is a stated limitation, not an inline default standing in for a fact.
- **Doc wider than code.** The self-review fixed the stale-cache, non-blocking-pipe,
  retry-window, large-stream and `FactsStale` sentences. Two remain deliberately: (a) the
  DESIGN-GUIDE heading "Verified membership" describes a **lexical** check; the body says so
  and the brief's canonical-target requirement is explicitly reported `MISSING` (§7) — a
  reviewer should decide whether the heading itself must change; (b) `facts_max_bytes` is
  called "stored bytes" but is a projected-wire charge, not allocator bytes; the code doc and
  §3.3 say this, the deploy comment does not spell it out.
- **The `Overloaded`/`Stale` answer for a stale record with a full queue** is now `Stale`; the
  `facts-overloaded` registry message ("the acquisition queue is full") still describes the
  condition, and only a cold name reaches it. If a reviewer wants `overloaded` to carry the
  admission failure even when a record exists, the test `a_stale_record_answers_stale_when...
  its_refresh_cannot_be_queued` is the one to change, and the three docs with it.
- **`facts_max_age_ms = 5 × probe.tick_ms` is not enforced by the parser.** A host can set a
  non-integral/large ratio; the deploy comment and CONSUMERS give the rule. Should the probe
  refuse a ratio that is not a whole number of windows? That would couple two keys at startup
  and was left to the deployment; a reviewer may prefer the refusal.
- **`unit_name` permits `a..b` and a backslash** because those are in systemd's charset; the
  names are never used as path components by the worker (the `ControlGroup` comes from systemd,
  not the client). A reviewer could ask for a `..` refusal in the name; that would be a
  different grammar than systemd's and is not needed for the slice read.
- **No test of the `UnitResolver` seam against real `systemctl` output ordering/duplicates.**
  The canned tests cover the parser's shapes; a real host run is owed.
- **The self-review fixed the red test but did not run a lane.** The controller's `selftest`
  must be the first evidence that the fixed test passes in `tester-unified-rust`.

### 8.3 What was fixed after the first lane run

The controller ran `lint`, `selftest` and `conformance` at `096b7b954`. All three were red; the
five causes below are fixed in five commits at the end of the branch. No lane and no compile
probe was run by this implementer afterwards, so the controller's re-run at the new head is the
first evidence for these fixes.

| cause | lane evidence | fix commit |
|---|---|---|
| lint: `bounded`'s public doc linked the private `abandon` | `rgw-lint-20261213T045249-v1001`, exit 101 | `7f1449401` |
| selftest: the empty-reply assertion claimed the punctuation constant was the rendered result | `rgw-selftest-20261213T051941-v1001`, exit 100 | `a082d517e` |
| conformance A: the Python test configs lacked the three required `facts_*` keys | five `FAIL`s and four handshake `TimeoutError`s | `b981584de` |
| conformance B+C: the closed `[resource_limits]` set still named two keys | two `FAIL`s at the same set assertion | `b613734de` |
| conformance D: the recipe's append example position was stale | `rgw-conformance-20261213T052145-v1001`, `29 != 35` | `c0698479b` |

**The selftest number, derived.** The lane's `left: 42` was the value of
`reply_bytes_upper("", "", &[])`, not the constant; `right: 38` was `RESULT_PUNCTUATION_BYTES`,
which is punctuation alone. `result_json` for an empty unit, empty control group and no rows
renders `{"unit":` 8 + `""` 2 + `,"control_group":` 17 + `""` 2 + `,"slices":[` 11 + `]}` 2
= 42. The one-row empty-string case is `38 + WORST_ROW_BYTES` (1123) `+ 8` = 1169, because the
row's two strings are two more `""` pairs; the old `+ 4` forgot them. The test now pins
`result_json`'s own length for the empty record as well as the arithmetic, and WIRE §4.13 states
the 42 explicitly. The constant and `REP_ENVELOPE_BYTES` (39) are unchanged because both were
right.

**Conformance B and C are one assertion, and C is not a grant defect.** Both tests failed at
`set(self.config["resource_limits"]) == {"authored_fragment_roots", "systemctl_path"}`; the
unit test never reached its unit checks. The new `facts_max_*` keys are map bounds, not paths,
so the unit needs no new grant: the worker reads `/sys/fs/cgroup` (readable under
`ProtectControlGroups=yes`), systemctl reads the fragment roots under `/usr` and `/etc`
(readable under `ProtectSystem=strict`), and no hide/remap key is set. Both tests now compare
against one `RESOURCE_LIMITS_KEYS` constant, and the unit test's docstring states why the new
keys add no path.

**The live demo was a latent instance of cause A.** `tools/live-demo.py` starts the same shipped
probe but its transcript tests never start it, so the lane did not catch its two-key
configuration; it now writes the same three keys (5000 ms is five windows of its 1000 ms tick)
and its exact-config test expects them.

**Self-review of the fix round.** Re-reading the branch diff as a whole found two things, both
fixed in the commits above: the live-demo configuration (a latent runtime refusal the lane could
not see) and the one-row empty-string assertion (`+ 8`, masked because `assert_eq!` stops at the
first failure). One thing is consciously left: `python/tests/test_docs_contract.py`'s "required
resource-limits config" tuple still names only the two resolver keys. The three map bounds
appear as code spans in `docs/DESIGN-GUIDE.md` and as the config reference in
`docs/PROBE-PROCESS.md`, so no value a consumer must type is undocumented; extending that
presence assertion is a docs-contract change outside the five lane causes. The Rust edits (one
public doc line and one test) are not covered by the compile receipt above: the devcontainer has
no `cargo` on `PATH`, and the controller's lanes are the first compile evidence for this head.

## 9. Reviewer's shortest path

1. `git log --oneline 02f6e6e4b..HEAD` and `git show 98c68a63f` (formatting only).
2. `git diff 02f6e6e4b..a40d83b84 -- hostobs/bins/probe/src/hostfacts.rs` (worker/map/tests).
3. `git diff 02f6e6e4b..a40d83b84 -- hostobs/crates/serve/src/resource_limits.rs hostobs/crates/act/src/command.rs`
   (bounds/child).
4. `git diff 02f6e6e4b..a40d83b84 -- hostobs/bins/probe/src/systemd.rs hostobs/bins/probe/src/config.rs`
   (boundary/config).
5. The docs diff; the one deviation to judge is §7 (5f, lexical vs canonical target).
6. Re-run the compile probe at the final code head; then the controller's lanes.
