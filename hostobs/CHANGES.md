# Changelog

## [Unreleased]

- **Documentation (HOB-136, HOB-137, HOB-138):** three documents stated a number or a contract
  the shipped code does not hold; each now states the measurement it can point at, or the
  limitation, and nothing is a feature.
  - **HOB-137 (`1e8c681b1`, `hostobs/assay.toml`):** the `assay-r1` header quoted
    `15100 / 15723` executable lines (96.0377 %) and "629 lines of headroom on 15723". The
    lane's newest green receipt at head `37257baae` measures `50600 / 52138` = 97.0501 %
    over the 71 declared whole-target targets
    (`artifacts/release-program-20261027/logs/rgw-20261213T103609-p2448506-assay-r1-v1001.log`,
    verdict `claims[1]`), so the comment now names that receipt and states 1069 lines of
    headroom (95.0 % of 52138 is 49531.1). The stale per-crate breakdown is deleted rather
    than refreshed: it needs the lane's `cov-summary.json`, which is removed with the
    throwaway work tree, so the lane verdict is the source of record; `judge.fail_under`,
    `judge.targets` and `source_roots` are unchanged. `docs/CONSUMERS.md`'s historical
    sentence carried the same 629 figure, which was the wrong arithmetic (15100 − 95.0 % of
    15723 = 163 lines), not the wrong history, and now reads 163.
  - **HOB-138 (`3dcf351eb`, `hostobs/docs/WIRE.md`):** host-fact freshness is
    `CLOCK_MONOTONIC` (`bins/probe/src/hostfacts.rs:323-324`, stamped at `:517`,
    `bins/probe/src/main.rs:139-140`; `crates/kernel/src/clock.rs:10-11`, `:211-214`), which
    stops while the host is suspended, so a suspend does not age a record and
    `facts_max_age_ms` bounds monotonic time, not wall time. WIRE §4.13 states the contract
    beside `facts-cold`/`facts-stale` — and that the answer carries no acquisition timestamp
    or `boot_id` of its own to age it by — and `docs/DESIGN-GUIDE.md` states why the clock is
    not changed (a wall-clock step must neither age nor refresh a record; `CLOCK_BOOTTIME`
    would fold suspend time into every interval). No code change.
  - **HOB-136 (`fc7fe4438`, `hostobs/docs/DESIGN-GUIDE.md`):** the coverage floors' denominator
    contains inline `#[cfg(test)]` test code — measured 46.4 % of the eight judged source
    roots' 80,259 source lines (37,241; `crates/serve` 55.6 %) — so a crate at its line floor
    is a bound on product-plus-test lines, not a product-coverage claim. This is now stated
    as a limitation in the DESIGN-GUIDE floors section, in `coverage-floors.toml`'s header
    beside the line percentages it quotes, and in `assay.toml`'s "what R1 does not cover"
    list (whose stale "roughly a third (about 10.5k of 28.7k)" becomes the measured share).
    No floor moved; a product-only measure is a separate decision, not taken here.

- **Fixed (P-3 review item 2, HOB-134):** a *running*, synthesised slice is no longer reported
  as `unit-unresolvable`. `systemd::resolve`'s first rule now splits on the `ControlGroup`
  systemd reported, because that field is systemd's own statement that the unit runs: an
  explicitly empty `FragmentPath` with an explicitly empty `ControlGroup` stays
  `unit-unresolvable` (the measured inactive ghost slice, unchanged), and with a non-empty
  `ControlGroup` it answers `unit-not-loaded` — "there is such a unit, but not from an authored
  root" — which is the sentence that is true for `system.slice`, `init.scope` and
  `user-1003.slice`. `unit-unresolvable`'s frozen message ("systemd does not resolve the named
  unit") was false for the running shape, which is why the split exists; the message and the
  registry are unchanged (a message edit is wire-visible). A `ControlGroup` the answer did not
  carry established nothing and is `internal`, the rule every omitted property follows.
  Witnesses: `an_empty_fragment_is_decided_by_the_reported_control_group` and
  `a_running_synthesised_slice_is_not_loaded_not_unresolvable`
  (`bins/probe/tests/resource_limits.rs`). Measured before and after on v1001 and r1002:
  `evidence/p3fix-native-20261213/` (the `before` probe is byte-identical at
  `bdd5f5b6281d22b06a00371ea05462988d5629da8b29a26af692d569e02b4a3b`, the same binary as the
  earlier HOB-134 receipt).

- **Changed (P-5 item 4, HOB-77):** `hello.epoch` is an exact `u64` a client must not float. WIRE
  §4.4 and §4.5 now say so where the field is described, because a JSON reader that takes the
  digits through an `f64` silently answers `2^53` for `2^53 + 1` — an epoch that then compares
  equal to the wrong process. Both clients keep the digits exact and are witnessed by one committed
  fixture, `fixtures/hello/hello-epoch-above-2-53.json`: `an_epoch_above_two_to_the_fifty_three_parses_exactly`
  (`crates/client/src/hello.rs:249`) reads it through `parse_hello`, and
  `test_an_epoch_above_2_53_is_compared_exactly` (`python/tests/test_client_conn.py:68`) sends the
  file's own bytes as the REP's `result` through the strict decoder. Each test also guards that
  `2^53 + 1`'s nearest double is `2^53`, so a reader that floats the field changes the answer. The
  string wire form was considered and refused on compatibility cost (no `D` id; `docs/reports/P5-REPORT-20261213.md` §2).

- **Added (P-5 item 1, HOB-94):** `unavailable` — `current` before the first tick has a code of its
  own instead of the shared `internal` (whose arm was `(Code::Internal, Detail::Empty)`: no detail
  at all, so "not sampled yet" could not be told from a real server fault). It enters §10 at
  position 24, before `internal`, so the
  closed list keeps one code per state; §9.1 keeps it minor 0, so `PROTO_MINOR` is unchanged at 2,
  and it is not in `Code::fatal()`, so a retrying client keeps its connection
  (`the_fatal_set_is_exactly_the_ten_codes`, `crates/serve/tests/serving_hostile.rs:394`). The
  adopter instruction was "retry, or use `subscribe`" (`docs/CONSUMERS.md`); the example instead
  polled `status`, and that poll is gone from `crates/client/examples/watch.rs`: `read_current`
  retries the typed code for ≤30 s. Witnesses:
  `conn_current_before_the_first_tick_is_unavailable_without_a_block` (`crates/serve/src/conn.rs:3695`)
  and the one-registry-in-every-copy tests (`crates/serve/tests/error_codes.rs`,
  `crates/client/tests/error_codes.rs`, `python/tests/test_closed_vocabularies.py`). The example's
  retry loop itself has no witness (no fake-client harness for an example binary) — stated in
  `docs/reports/P5-REPORT-20261213.md` §4.

- **Fixed (P-5 item 2, HOB-78):** a `cgroup_root` that cannot be sampled is now refused at start-up
  instead of producing an empty-looking probe. `Sampler::new` checks the configured root first and
  returns `CgroupRootError::{Missing, NotADirectory, Unreadable, NotCgroup2}`; `main` exits 2 with
  one stderr line naming the path and the reason. A readable `cgroup.controllers` (≤4 KiB,
  `CGROUP_CONTROLLERS_MAX_BYTES`) whose body is a space-separated list of lower-case controller
  names (`[a-z0-9_]`, the empty list legal for a cgroup-namespace root) is what distinguishes a
  cgroup2 tree from a plain directory — metadata and one bounded read, the marker judged by its
  shape and never by its meaning, so a plain directory carrying such a file still passes by design
  while a stray file of the right name does not, and a root unmounted *after* start-up is not
  covered (`D-P5-1`; both costs in DESIGN-GUIDE `:525-566`). A `cgroup_root` that is a
  symbolic link is judged by the tree it names, not by the spelling: the marker read follows the link, so a link to a cgroup2 tree is
  accepted, a link to a plain directory is refused `NotCgroup2`, and a trailing slash changes
  nothing. Witnesses:
  `a_cgroup_root_that_is_not_a_cgroup2_tree_is_a_startup_refusal` (`bins/probe/src/sampler.rs:2159`)
  for `Missing`, `NotADirectory` and `NotCgroup2`, a marker exactly at and one byte past
  `CGROUP_CONTROLLERS_MAX_BYTES`, the marker's shape (upper-case, comma-joined, hyphenated,
  non-ASCII and non-UTF-8 bodies refused, the empty list accepted), and the exact message; `an_unreadable_cgroup_root_is_refused`
  (`:2330`) for `Unreadable` through the production filesystem (a mode-000 marker and a mode-000
  root); `the_committed_cgroup_fixture_tree_passes_the_check_through_real_fs` (`:2313`) so the
  committed fixture tree passes through the production filesystem and `fixtures/proc` is
  refused; and `a_symlink_cgroup_root_is_judged_by_the_tree_it_names` (`:2367`) for a link to a
  tree (both spellings), a link to a plain directory and a link to a file.

- **Changed (P-5 item 3, HOB-79):** each metric's value type is part of its declaration. `ValueType`
  is a required argument of `declare` — a required argument rather than an `Option` filled later,
  so the invariant is compile-time and no silent `u64` default can reappear — and the sampler reads
  `metric_spec` instead of guessing a type from a metric's name. `derived.cpu_pct` is declared `F64`
  and publishes no column, as WIRE §4.7 requires. Witnesses:
  `a_value_type_comes_from_the_declaration_not_from_the_metric_name` (`bins/probe/src/sampler.rs:1731`),
  `every_published_column_carries_the_registrys_value_type` (`:1756`),
  `every_registered_metric_declares_a_value_type_its_kind_can_carry`
  (`crates/model/src/metric.rs:1737`), and the redeclaration identity arm (`value_type` is part of a
  metric's identity, `metric.rs:1352-1365`), and the declaration's truth by the rendered-tick
  golden (`RENDERED_TICK_GOLDEN`, `bins/probe/src/sampler.rs:2837-2949`, asserted byte for byte by
  `:2963-2968`): every mapped column's `type=` and its measured cells are pinned, so a mis-declared
  metric changes the rendering and fails that test.
  The extra fact puts `declare_with` one argument over clippy's limit, so it carries an
  `#[expect(clippy::too_many_arguments)]` whose reason names the spec-value alternative (64 call
  sites, and an `Option` `None` that would be a silent "no requirement") and why the positional
  form is safe here (all seven parameters are distinct nominal types). `declare` itself counts
  exactly seven of the seven clippy allows, so the next declaration fact is where that spec value
  becomes mandatory (`crates/model/src/metric.rs:604` for `declare`, `:649` for the `#[expect]` on
  `declare_with`). The `#[expect]` needs no `cfg_attr(clippy,…)` guard: in the lane image a
  rustc-only `cargo check --workspace --all-targets` with `RUSTFLAGS="-D warnings"` and no clippy
  does not report the expectation as unfulfilled (measured; the crate is re-checked, not cached),
  because the tool lint only fires under clippy, whose `-D warnings` lane is what earns it.

- **Changed (P-3, HOB-135):** availability is a property of the backend, not of the static
  verb table. `Backend::caps()` declares the optional sources a backend answers from
  (`Caps::{NONE,HISTORY,PROCS}`); each `verbs::VERBS` row names the source its answer reads
  (`needs`), and one function `serves(verb, level, caps)` builds both `hello.verbs` and
  `classify` step 9, so an advertised verb and a dispatched verb cannot disagree. The probe
  derives `Caps::NONE` at start-up (`Config::caps`) because it holds no history tier and no
  process reader, so observe/operator `hello` now lists `hello`, `status`, `current`,
  `subscribe`, `unsubscribe`, `events`, `spans`; a lawful request for `snapshot_at`,
  `series_batch` or `procs` answers `unknown-verb` (permanent) instead of `budget`
  (retryable), and a wrong level still answers `forbidden`. WIRE §4.3/§4.4/§4.8/§4.9/§4.11
  and §10 state the rule; DESIGN-GUIDE "Availability" gives the reasoning and the rejected
  alternatives. Witnesses: `a_capability_set_is_the_union_of_its_sources`,
  `the_capability_set_is_derived_beside_the_tier_plan_and_a_tier_is_not_a_source`,
  `every_row_needs_exactly_the_capability_its_answer_reads`,
  `a_source_less_backend_advertises_neither_history_nor_process_verbs`,
  `serves_is_the_one_decision_both_lists_and_dispatch_read`,
  `step_9_a_query_verb_on_a_source_less_backend_is_unknown_verb`,
  `step_9_keeps_a_wrong_level_forbidden_when_the_source_is_absent`,
  `the_live_backend_advertises_and_answers_no_query_verb_it_has_no_source_for`.

- **Fixed (P-3, HOB-134):** `resource-limits` classified an explicitly empty `FragmentPath`
  as `unit-not-loaded`, so a `.slice` name that exists nowhere — systemd synthesises it as
  `loaded` with an empty fragment — answered "there is such a unit, but not mine", and
  `unit-unresolvable` was unreachable for the whole `.slice` family. An empty `FragmentPath`
  now answers `unit-unresolvable` whatever `LoadState` says; a non-empty fragment outside
  the authored roots stays `unit-not-loaded`; an explicitly empty `ControlGroup` stays
  `unit-not-running` and is checked after the fragment rules. WIRE §4.13 states the order the
  code applies. Witnesses: `an_empty_fragment_is_decided_by_the_reported_control_group` (the
  rule-1 witness after the P-3 review split it on the `ControlGroup`),
  `a_synthesised_inactive_slice_is_unresolvable_not_not_loaded` and
  `a_transient_unit_with_a_fragment_outside_the_root_is_not_loaded` (the old contrived
  transient-empty fixture is gone). *Superseded for the running shape by the P-3 review fix
  above: a synthesised unit with a `ControlGroup` now answers `unit-not-loaded`.*

- **Changed (P-2, supersedes HOB-133):** `resource-limits/1` is answered from a published
  acquisition map, not acquired on the serve turn. One named worker thread resolves the unit
  and reads every enclosing slice; a request reads the map and admits at most one refresh per
  name with a non-blocking `try_send`, and a request with no complete record is answered
  `facts-cold`, `facts-stale`, `facts-overloaded`, `facts-source-lost` or `facts-too-large`.
  The map is bounded by entries and by projected wire bytes (oldest entry evicted first), each
  entry is fresh for the configured `facts_max_age_ms` measured from its acquisition's
  completion, and the three map bounds join the two resolver keys as required
  `[resource_limits]` configuration. Witnesses, the bounds as arithmetic and the rejected
  designs: `docs/reports/P2-REPORT-20261213.md`.

- **Changed (P-6a item 4, HOB-82, D-P6A-2):** a cgroup directory whose name is not valid
  UTF-8 has no path label — the wire carries one as a UTF-8 string — so it is now decidedly
  unpublishable instead of accidentally so. `kernel::fs::Entry` keeps the listed name as the
  bytes the filesystem reports (`OsString`) and answers `Entry::label()` with the UTF-8 label
  or `None`; `RealFs`/`MemFs` no longer render an invalid name lossily into a string. The
  sampler counts such a directory once at the frontier in `probe.cgroups_skipped` and never
  lists it or its subtree, and no lossy, escaped or other invented spelling is published.
  Witnesses: `a_cgroup_name_that_is_not_utf8_is_counted_once_and_never_invented` (a valid
  sibling plus a `bad\xffname` directory: labels `/` and `/good`, skipped 1, and the listing
  log is `/cg`, `/cg/good`, so no invented path is ever addressed) and
  `a_name_that_is_not_utf8_keeps_its_bytes_and_has_no_label` (`fs.rs`: the listing keeps the
  bytes and offers no label). WIRE §4.7 states the rule; the rejected alternatives are in
  `docs/reports/P6A-REPORT-20261213.md` (D-P6A-2).

- **Fixed (P-6a item 3, HOB-76):** `read_cgroup` opened 14 files per cgroup and `read_host`
  opened `/proc/meminfo`, `/proc/vmstat`, the host-wide `/proc/pressure/*` files and the boot id,
  although `cpu.weight`, `memory.max`, `pids.max` and every host-wide PSI/meminfo/vmstat fact fed
  no registered metric — about a third of the per-tick reads. `kernel::cgroup::read_cgroup_files`
  now reads only the files a caller names, and it is the one reader: the whole `CGROUP_FILES`
  list is no longer a read set but the declared name→absence table the sampler resolves each
  derived name against, and `sampler.rs` derives its list from `METRIC_MAPPINGS` (eleven cgroup
  files; a mapped file with no declared absence is a typed start-up refusal). `procfs::HostSnapshot`
  is narrowed to the two files the tick publishes, `/proc/stat` and `/proc/loadavg`.
  Witnesses: `a_full_tick_renders_byte_for_byte_the_tick_the_read_cut_back_left` compares a
  full tick's complete projection (header, entities, rows, every column's value bits and
  quality) against a golden captured from the tree **before** the cut; and
  `a_tick_reads_only_the_files_a_published_column_needs` derives, through a recording `Fs`
  and the same `METRIC_MAPPINGS` the sampler reads from, the exact 64 paths one tick reads
  (14 per row over 4 rows, the six root-row `/sys` facts and `/proc/stat` + `/proc/loadavg`),
  so a read no published column needs **and** a published column whose source is not read both
  fail; it also names the nine paths that must stay unread. The mapping's host sources have one
  table (`host_source`; a row naming an unknown reader is `SamplerError::UnmappedHostSource`
  at start-up, `the_host_source_table_covers_every_mapped_host_row_and_refuses_an_unknown_reader`),
  and `sysfs::Fact::path` is the path both the readers and the witness use for the six `/sys`
  files (`every_fact_reads_the_one_file_its_path_names`).

- **Fixed (P-6a item 2, HOB-74):** the sampler walk listed and pushed every cgroup past the row
  cap, so a tick cost O(all cgroups) and the DFS stack could hold `depth × max_entries` pairs.
  `sampler.rs`'s `walk` is now bounded by the same `max_rows + 1` the query layer uses: at most
  that many visits, at most that many candidates on the stack (`rows + stack <= cap`), and no
  descent past the cap or past a label the model refuses (`identity::label_is_usable`: longer
  than `MAX_LABEL_LEN` or carrying a control byte; a descendant's label inherits either defect,
  so its subtree could not be published either). Directories the walk saw but did not push
  are counted once in `probe.cgroups_skipped`; a subtree below an unvisited cgroup is not
  listed, so the counter stays the documented lower bound (WIRE §4.7). The visit bound needs
  no such case of its own: with `rows + stack <= cap`, and a row added only by a candidate
  that passed the visit test, `visits <= cap` for every tree, so the `visits >= cap` branch
  is defence (kept against a future change to the push accounting), not a live counting case.
  Witnesses `the_walk_visits_at_most_the_row_cap_of_a_tree_far_larger_than_it` (156 cgroups,
  cap 4: 4 rows, 4 visits, stack high water 3) and
  `a_tree_deeper_than_the_walk_bound_is_truncated_and_counted_not_overflowed` (60-deep chain,
  cap 4: 4 rows, 4 visits, one counted cgroup, no overflow).

- **Fixed (P-6a item 1):** `cpu.busy_pct` divided the `busy`/`total` sums and guarded only
  `current_busy < previous_busy || current_total < previous_total`, so a tick field that
  decreased (`iowait` is not monotonic; `nice` moves when a task is reniced) was masked by growth
  elsewhere and an interval whose `idle + iowait` shrank published a ratio above 100 %. The guard
  is now per component (`sampler.rs` `CpuTicks::is_monotonic_to` over the eight fields,
  `guest`/`guest_nice` still excluded) and any decrease publishes `reset`; WIRE §3.9 and §4.7 state
  the per-counter meaning, and the clean-interval arithmetic (and its exact value) is unchanged.
  A sum that saturated at `u64::MAX` publishes `reset` rather than a ratio above 100 % (the
  arithmetic cannot support one; no host produces the value, but the wire contract is
  unconditional) — the fix round that corrected the clean-interval witness's fixture and added
  this case to `cpu_busy_pct_never_publishes_a_percentage_above_one_hundred`.
  Witnesses `cpu_busy_pct_is_reset_when_one_component_falls_even_though_the_sums_grow`
  (busy 300→320, total 500→550; 40 % before) and
  `cpu_busy_pct_never_publishes_a_percentage_above_one_hundred` (busy 100→200, total 300→320;
  500 % before).

- **Fixed (P-4):** `[lanes.assay-r2.judge].source_roots` declared seven roots where
  `[lanes.assay-r1.judge]` declares eight, so a changed-lines mutation campaign could not
  reach `bins/probe/src`; the root is now declared in both lanes, and
  `tools/check-assay-roots.py` in the `lint` lane refuses a root missing from either lane in
  either direction and any whole-target `judge.targets` entry outside a root, with
  `--self-test` re-proving each refusal.

- **Fixed (HOB-128, D-HOB128-1):** the closed wire error-code list has one source,
  `fixtures/registry/error-codes.json` — the Rust identifier, the wire spelling, the fixed
  `message`, the `detail` keys and the 1-based `position` per code, in WIRE §10's published
  order — and every copy is compared to it by one test that names the copy and the code (the
  counts, the first position whose order or spelling disagrees with both sides' text, and every
  name one side has and the other lacks): `the_enum_list_is_the_registry_in_order`,
  `the_wire_spellings_are_the_registry_in_order` and
  `the_fixed_messages_are_the_registrys` (`crates/serve/tests/error_codes.rs`);
  `the_clients_closed_list_is_the_registry_in_order` (`crates/client/tests/error_codes.rs`);
  `test_the_python_fixture_is_the_registrys_list`, `test_the_wire_list_is_the_registry_in_order`
  (membership **and** order) and `test_the_detail_keys_are_the_registrys`
  (`python/tests/test_closed_vocabularies.py`). §10 was pinned only to the enum, pairwise — a
  WIRE-side edit and an enum-side edit could agree while the published contract changed with no
  third, independent copy to disagree — and the fixture was pinned to `Code::name`'s arms,
  never to §10.
  The pairwise pins are gone:
  `Code::ALL` compared to a 28-name literal, `ERROR_CODES` compared to `Code::ALL` and to
  `Code::from_name`, and this suite's reading of `Code::name`'s arms out of the Rust source.
  `Code::ALL` and `ERROR_CODES` are
  now slices (`&[Code]`, `&[&str]`; a `const`'s reference is `'static` implicitly, and the
  spelled form trips `redundant_static_lifetimes`, which the lint lane denies), so no `28`
  literal remains and a reorder of the same length is no longer silent; `Code`'s variants are
  unchanged, so an exhaustive `match` is unaffected. The registry sits under
  `fixtures/registry/`, not `fixtures/wire/`, so the five hand-maintained non-case allowlists
  there do not grow a third name, and §5.4's fatality stays out of it (§10 defers it to
  `Code::fatal()`). Each entry states its 1-based `position`, and both loaders assert the numbers
  are exactly `1..N` in the file's order, so a reorder that leaves them behind fails before a
  copy is compared. The file's `version`/`presented_in` header is read too (version 1, and the
  named section's number and title a heading the document has), and an empty `detail` key fails
  both loaders.
  The red pair `517881840`/`7f16c5025` put one code in the registry only and
  showed all four comparisons failing, then restored the list. Recipe:
  `docs/ADDING-AN-ERROR-CODE.md`; the rationale and the rejected alternatives are `D-HOB128-1`
  in `docs/DESIGN-GUIDE.md`.

- **Fixed (HOB-126, D-HOB126-1):** `resource-limits` now resolves a unit at most once per
  published sampler tick while the tick's cache keeps the name, and answers every request
  naming that unit inside the tick from that resolution; refusals are kept the same way, so a
  retry loop cannot multiply the bounded `systemctl show` children either. The slice facts
  (`memory.current/max/high`, `cpu.max` and the PSI windows) are still read on every request.
  The per-tick map is capped at `MAX_CACHED_UNITS` (128 distinct names, the observer level's
  connection count; each name is at most 256 B): past the cap a name is still resolved but
  not kept, and no entry the tick already served is evicted, so a cached answer stays that
  tick's answer. A consumer walking
  many distinct units still pays one bounded resolution per distinct name per tick, with no
  meter, and a resolution — a refusal included — answers for the rest of the tick while it is
  kept (up to 60 s);
  the per-uid credit that would meter that churn is filed as HOB-133. Witnesses:
  `one_tick_resolves_a_unit_once_however_many_requests_name_it`,
  `a_refusal_is_kept_for_the_same_tick_so_a_retry_loop_cannot_multiply_the_resolver`,
  `the_second_request_does_not_reach_the_resolver_and_reads_fresh_slice_facts` and
  `the_tick_cache_is_capped_and_never_evicts_an_answer_it_served`. *Superseded by P-2 above: the
  per-tick cache and its tests are deleted, and `resource-limits` now reads the published
  acquisition map; that map's bounds are witnessed in `docs/reports/P2-REPORT-20261213.md`.*

- **Fixed (HOB-127):** both clients now carry a scripted witness for WIRE §9.1/§10's client
  MUST: a reply carrying a code outside the closed list (`no-such-code-xyz`) surfaces as
  `ClientError::Server` / `ServerError` with the raw text, does not close the connection as a
  protocol error, and the same connection answers the next request. The behaviour was already
  correct; the witness is what was missing.

- **Added (HOB-129, D-HOB129-1):** the sampler now serves the eight declared names it had no
  column for: `cpu.busy_pct` from its own two `/proc/stat` readings; four `zswap.*` facts
  from `/sys/module/zswap/parameters` and `/sys/kernel/debug/zswap` (an unmounted debugfs is
  `unsupported` by reason, never a zero); `ksm.run`/`ksm.pages_sharing` from
  `/sys/kernel/mm/ksm` (the on/off fact is a closed `Switch` code, never the file's `Y`/`N`);
  `zswap.stored_bytes` as `stored_pages × AT_PAGESZ` with the page size read from
  `/proc/self/auxv`; and `memevl.oom_kill` from the cgroup's own `memory.events.local`.
  `cpu.busy_pct`'s interval is the tick period widened by a skipped deadline; its first tick
  is `absent`, an interval with no advanced tick is `not-sampled`, and a backwards tick counter
  is `reset`. One test,
  `the_registry_and_the_sampler_publish_one_set_of_names_in_both_directions`, compares the model
  table's names with `METRIC_MAPPINGS` in both directions, so the drift that hid these names is
  a test failure from now on. The table declares 54 names and the sampler serves 53, with
  `derived.cpu_pct` the one designed exception (WIRE §4.7). **A guest host has now answered
  them** (HOB-131, 2026-12-12, Debian 13 `6.12.121+deb13-cloud-amd64`), in the states
  `D-HOB129-1` predicts, **on the root row** — WIRE §4.7 makes the host feature facts root-only,
  so on a cgroup row those cells are `absent` by design: `cpu.busy_pct` `ok` from the first
  published tick at 4.1–26.8 %, `ksm.run`/`ksm.pages_sharing` `ok = 0` on a kernel with KSM
  present and switched off, four `zswap.*` `unsupported` because the module parameters and the
  debugfs directory are both absent on that kernel, and `memevl.oom_kill` `absent` where
  `/sys/fs/cgroup/memory.events.local` does not exist (it answers `0` on a memory-enabled
  cgroup). The page-size read is still exercised only at 4096, so a hardcoded literal would
  pass an oracle on that guest; that limit is stated, not closed (HOB-132 shows the same for the
  `zswap` value path and `cpu.max`'s readable branch).

- **Removed (HOB-129, D-HOB129-1):** `probe.resets` is un-declared from the model table. The
  daemon has no reset event to count: the sampler's own skip counters are
  `probe.cgroups_skipped` and `probe.ticks_skipped`, and the events ring's `displaced`
  (`crates/store/src/events.rs`) is event loss, not a reset, with no path into the sampler.
  A counter with no producer would publish a zero that means nothing, which the decision
  forbids; `crates/model/src/metric.rs` states the reason beside the remaining `probe.*`
  declarations, and `docs/LIVE-DEMO.md`'s full-table selection no longer names it.
- **Fixed (HOB-130):** `assay-r1` loads again. M5b's `23c7ffd19` declared
  `crates/act/src/command.rs` a judged target without adding `crates/act/src` to the lane's
  `source_roots`, so assay 12.4.1 refused the whole lane with `ERROR/BAD_LANE_CONFIG` before
  it judged anything — at every head from that commit on, while M5's and HOB-100's packets
  claimed a four-lane gate that could not have run this lane. `crates/act/src` is declared
  now, in both lanes: R1's target set is unchanged by HOB-130 (69 at its own head, all inside a
  root), and `assay-r2`'s changed-lines diff reaches `crates/act/src`, where it previously
  yielded no mutants. The restacked head judges 70, because HOB-129 added and declared
  `crates/kernel/src/sysfs.rs`. README, `docs/CONSUMERS.md` and `docs/DESIGN-GUIDE.md` state
  the eight roots and the 70 targets.

- **Added (HOB-100):** `tools/live-demo.py --assess-transcript PATH --ticks N` judges a
  **recorded** transcript with the same `assess()` the live demo uses, printing one line,
  `ASSESS PASS` or `ASSESS FAIL <reason>`, and exiting 0/1/2. It starts no process, opens no
  socket and creates no temporary directory, so it needs no dev/lane container marker; it
  refuses to be combined with any run option rather than silently preferring a mode. This is
  what makes a recorded run re-judgeable: a guest writes its transcript, a host judges it, and
  a checker that matched substrings cannot pass a duplicated tick, a short tick block or a
  replayed sequence — the three cases r1's `grep`-based checker let through.

- **Added (HOB-99):** `tools/hob99-overhead.py` measures the probe's own CPU cost over a
  `--ticks`-interval window (`tick_ms = 1000`) and prints one machine-readable block: the
  probe-reported `cpu.usage_usec` delta of the sampled entity (`ENTITY_CPU_USEC`; in a
  container that is the container cgroup, which includes the clients and the harness), the probe
  process's own `/proc/<pid>/stat` `(utime+stime)` delta (`PROBE_PROC_CPU_USEC`, the HOB-99
  figure), the derived per-tick cost, the probe path with its SHA-256, `status.tick.scan_ms`
  with the reply's own `STATUS_SEQ` (the request is sent in the measured window and refused
  outside it), the `probe.ticks_skipped` values and a scope line whose every fact is one
  `key=value` token naming only what was read. It refuses before spawning when
  `/proc/self/cgroup` is not the container's own root (`0::/`), and it prints no number it did
  not read: a missing `scan_ms` or `STATUS_SEQ`, a missing pid or `/proc` sample, a non-zero
  `ticks_skipped`, a status reply that never arrived, a probe with no readable path/SHA-256, or
  a probe that did not exit 0 on `SIGTERM` is one `HOB99_VERDICT FAIL <reason>` line with no
  value lines; "nothing measured" (including any exception before a block is printed) is exit 2.
  The identity line distinguishes the resolver's three first-read outcomes — the read argv,
  `<empty>` (the kernel's own in-exec window) and `<unread>` (the file could not be read) — so a
  successful read of nothing is never reported as a failed read. The
  recipe and the recorded final-head figure are in
  [`docs/OBSERVED-OVERHEAD.md`](docs/OBSERVED-OVERHEAD.md); README links it and
  `docs/LIVE-DEMO.md` cross-references it. `python/tests/test_hob99_overhead.py` witnesses the
  parser/verdict refusals, the resolver's shapes and `main()`'s quiet-tree gate without starting
  a process.

- **Declared (HOB-124):** `resource-limits/1` gained its observer-level consumer contract in WIRE
  before it was served; the M5 entries below serve it.
- **Added (M5 / HOB-124):** `resource-limits/1` is served at `observer`. One request names a
  systemd unit and answers its absolute `ControlGroup` plus the facts of the slice that contains
  it and of each slice ancestor, nearest first: memory `current`/`max`/`high`, `cpu.max` kept as
  separate quota and period (a quota of `max` is no quota, never a large number), and both PSI
  domains with their kernel-provided `avg10`/`avg60`/`avg300` windows. Each fact is `value` or
  one of `unsupported` (the kernel does not provide it), `not-implemented` (this build does not
  read it) or `unknown` (it could not be determined); `budget` never stands for any of them.
  The refusals are `unit-unresolvable`, `unit-not-loaded`, `unit-not-running` and
  `cgroup-path-not-absolute`, and a
  request at `observe`, `operator` or `control` is `forbidden` (WIRE §4.13).
- **Added (M5 / HOB-124):** the kernel reader (`crates/kernel/src/resource_limits.rs`) reads the
  six slice files with the four fact states and the one quality→state mapping, and
  `slice_ancestors` returns each enclosing `.slice` with its own `ControlGroup` (root `-.slice`
  at `/` last, the requested unit itself when it is a slice).
- **Added (M5 / HOB-124):** the systemd adapter resolves a unit through the only child the
  workspace lint allows: one bounded `systemctl show` (three properties, a two-second deadline,
  a 16 KiB output bound) started in `crates/act`, mapped fail-closed — `not-found` is
  `unit-unresolvable`; any other state than `loaded`, a relative `FragmentPath` or one under no
  configured root is `unit-not-loaded`; a relative `ControlGroup` is
  `cgroup-path-not-absolute`; a child that never answered, or exited non-zero without printing
  `not-found`, established nothing about the unit and is `internal`. `systemctl show` running
  here is the configured
  `[resource_limits].systemctl_path`, never a name looked up in `PATH`.
- **Added (M5 / HOB-124):** the `[resource_limits]` table is required with both keys: a nonempty
  `authored_fragment_roots` list and an absolute `systemctl_path`. A configuration without the
  table, an empty or `..`-bearing root list, or a bare program name is a start-up refusal. The
  probe never checks that the program exists: a host without a systemd client starts and refuses
  each request `internal`.
- **Changed (M5 / HOB-124):** `deploy/hostobsd.toml` ships the table (`/usr/lib/systemd/system`,
  `/etc/systemd/system`, `/usr/bin/systemctl`); `deploy/systemd/hostobs-probe.service` needed no
  change, because `ProtectSystem=strict` and `ProtectControlGroups=yes` leave every path the
  adapter reads readable and `RestrictAddressFamilies=AF_UNIX` already covers the pathname socket
  (a network namespace does not unshare it) — `python/tests/test_deploy_units.py` pins that
  argument rather than leaving it prose. README, `docs/CONSUMERS.md`, `docs/DESIGN-GUIDE.md`,
  `docs/WIRE.md` and `docs/PROBE-PROCESS.md` now say the verb is served and name the key.
- **Fixed (M5 fix round / HOB-124):** the slice facts are read at `/sys/fs/cgroup<ControlGroup>`
  — the cgroup mount, where systemd's absolute `ControlGroup` is found — not below
  `probe.cgroup_root`; and a slice *directory* that is not there now makes that slice's facts
  `unknown` ("could not be determined"), while a missing file inside a directory that exists keeps
  its `unsupported`/`absent` meaning. `probe.cgroup_root` is the sampler's subtree root
  (PROBE-PROCESS.md §(g) licenses it as a subtree or a fixture tree), so re-rooting systemd's
  absolute paths under it turned every leaf of a healthy slice `unsupported` — a complete,
  plausible reply that said the kernel lacked six files it has. `[resource_limits]` gains no key:
  the read root is the cgroup mount, a host fact the adapter states.
- **Changed (M5 fix round / HOB-124):** WIRE §10's closed list gains `unit-not-running`. A `loaded`
  unit whose `ControlGroup` is empty — an inactive unit, or a failed one with no processes left —
  has no cgroup to read, so it is now answered `unit-not-running` instead of
  `cgroup-path-not-absolute`; the latter keeps its literal meaning, a non-empty `ControlGroup` that
  is not absolute. The §10 list is wire vocabulary, so the change is recorded here and in WIRE
  §4.13/§10, `serve::Code::ALL`, `client::ERROR_CODES` (compared by
  `crates/client/tests/error_codes.rs`), the Python fixture (compared by
  `python/tests/test_closed_vocabularies.py`) and the adopter trio. `PROTO_MINOR` stays 2, because an
  error code added to a capability that already exists is not a minor of its own — its minor is the
  one that introduced the verb — and WIRE §9.1/§10 now state that rule together with the client
  rule that makes a closed server list safe.
- **Note (M5 / HOB-124):** no gate runs a real systemd or reads a real cgroup tree. What the lanes
  prove is the seams, the refusal mapping and the configuration contract; a host or VM acceptance
  run is still the only proof of a real answer, and none was made.
- **Changed (HOB-92):** `hostobs-probe` blocks `SIGTERM` before starting the sampler, watches it
  through a signalfd in the existing poll loop, and runs the same graceful close path as an
  internal stop. Every connection is finished and every open span gets its inferred `abandoned`
  end; the `closing` EVT is one best-effort write, dropped or truncated if the socket is full.
  Both stop paths then seal the store (`Backend::stopped` → `Store::seal_all`), so those ends
  are in a sealed segment and not in the segment the process was still writing. The probe exits
  0 after the turn that observed the signal completes.
- **Removed (HOB-109):** the unused issuer-keyed `SpanTable`, its empty `EventsStore` compatibility
  storage and counters, and its API tests. Connection-owned annotation spans and their tests are
  unchanged.

- **Fixed (S2/S3 review):** the `resource-limits/1` consumer example in `docs/CONSUMERS.md` and the
  request line in `docs/WIRE.md` §4.13 now carry the non-zero `corr` the classifier requires; a JSON
  REQ without one is `bad-request`. `docs/PROBE-PROCESS.md` §(f) no longer promises that every client
  receives `closing shutting-down` (WIRE §5.4 makes that final write best-effort and says a client
  must not depend on it) and no longer states a wall-clock exit bound. The socket test asserts the
  shutdown behaviour with a hang guard instead of a `2 × tick_ms` wall-clock assertion, which a
  loaded host could fail without a signal-path defect.

- **Changed (review round 2):** the adopter trio (README, `docs/CONSUMERS.md`,
  `docs/DESIGN-GUIDE.md`) now state what `SIGTERM` does — finish every connection, write inferred
  `abandoned` span ends, exit 0, with the `closing shutting-down` EVT as one best-effort write
  (WIRE §5.4) — and `docs/LIVE-DEMO.md` says the probe exits 0 rather than "by `SIGTERM`". The probe
  records *why* the loop stopped (`StopCause`, set where the flag is set, so a queued signal cannot
  turn an internal stop into a clean exit), the signalfd is created immediately before
  `sampler::spawn`, `unsafe_code` is `deny` crate-wide with one audited module `allow`,
  `docs/PROBE-PROCESS.md` §(f) records the measured seccomp fact (`@system-service` includes
  `@signal`), the declared `resource-limits/1` vocabulary and `[resource_limits]` key are pinned in
  `test_docs_contract.py`, `unavailable` becomes `not-implemented` with a quality-code mapping table,
  `load_state` is dropped from the result, and a conformance case asserts the inferred span end the
  signal path exists for.

### Added (P5b-3 bounded history and process query serving; `HOB-54` stays open)

- **`crates/serve/src/query.rs`**: the independent `QueryBackend` source seam and the normative
  typed views (`TierCatalog`, snapshot subjects/columns/data, series groups/plans/blocks, process
  projections/rows, the closed source-outcome set and `QueryViewId`). The module owns checked
  Euclidean bucket floors, metadata-only frame sizing, canonical history dictionaries,
  deterministic largest-prefix packing, provenance and process REP rendering, canonical cursor
  bindings and the bounded 256-entry view/cursor reference table. Planning and final encoding use
  the same checked history frame-length helper.
- **`crates/serve/src/server.rs`**: `snapshot_at`, `series_batch` and `procs` serve through one
  REP, zero or more BLOCKs and the exact END. The server validates configured tiers and source
  metadata, derives `omitted` from aggregation masks, derives provenance cardinality from checked
  subject×column counts, preflights exact Query room before any value read, reserves only a proven
  continuation, and releases active views and unexposed reservations on success, failure, close and
  finish. A history continuation repeats the dictionary form and replans its own cap.
- **`crates/serve/src/{classify,conn}.rs` and the request path**: the three verbs are parsed,
  announced at observe/operator and answered in the turn that accepted them (D-W49/D-W50: no
  request waits and no retry pass). `snapshot_at` and a first series block are refused after
  resolution and before any value read; a series page pre-plans what fits and ends early with
  `next`. Minor-0 history, observer `cmdline`, malformed schemas, unknown tier steps and
  wrong-level or JSON block requests keep their WIRE precedence ahead of backend work.
- **Production sources (P5c, `HOB-62`).** The live and test backends declare
  `unavailable_query_backend!`: no production store, `/proc`, cgroup-membership or provenance
  reader exists yet, so these three verbs answer `budget` (rows/procs) until P5c lands.
- **Ported package.** The sans-IO core lives in the `hostobs-serve` crate
  (`crates/serve/src/{query,server,conn,classify,args}.rs`) and `bins/probe` is the driver over it
  (`main.rs`/`driver.rs`/`live.rs`). `docs/WIRE.md` §4.3/§5.1 now state the served verb table (in
  `crates/serve/src/verbs.rs` order) and the Query/`procs` refusal rules;
  `docs/P5B-SERVER-DESIGN.md` names the crate paths and records that socket transport ships while
  `HOB-54` stays open; `docs/CONSUMERS.md` and `docs/LIVE-DEMO.md` say `procs` is served at
  operator while its production source is not.

- **Changed (assay B560):** the hand-run `assay-r2` lane's cargo-mutants timeout floor is 25 s (multiplier 10 unchanged), so a hung mutant costs seconds; assay's consumer template landed the same floor (q399 `3eec6a78b`).
- Added the CMRU release contract and a source tarball builder that computes its Cargo.lock pin; `steps.build` builds the release wheel with CMRU's `wheel-build` handler from `python/`.
- **Added (M3 B7):** `spans` derives closed and open intervals from the event ring by stored span id, with begin-context filtering and displacement-aware paging.
- **Added (M3 B6):** `events` is served at observe and operator as a paged RAM-ring window with a displacement-aware cursor, `oldest_real_ns` and `started_real_ns`.
- **Fixed (M3 B2/B8/B9 review nits and follow-up round 2):** the Debian setup order and group grants are explicit; `cgevents.populated` is documented as subtree-wide; the Python selection reference now matches Rust refusal order, with mirrored refusal cases and a minor-1 client handshake case; CONSUMERS documents the `cgroup_id` minor gate and states that a launcher must pass the host key, though none does yet. README, CONSUMERS and LIVE-DEMO now match the current HOB-54/HOB-63/HOB-45 status, 61-file R1 declaration, three-socket plan, operator verbs, absent-cell scope and per-row checker rules; HOB-103 through HOB-106 are filed open.
- **Added (M3 B5):** `annotate` is served on the observer socket and records typed event/1 frames through the probe's server-thread store append; point idempotency, per-uid token buckets, connection-owned spans, inferred close ends, idle suppression while a span is open, and seal-stall logging are covered by the Rust and probe conformance contracts. **Breaking for installed configs:** add required `[limits]` keys `annotate_rate_per_s` and `annotate_burst`.
- **Fixed (docs):** README and CONSUMERS state that `deploy/` installs the observer socket (it ships since M3 B2). The earlier status that the probe did not serve `annotate` has been superseded; the packaging test continues to pin the socket and refuses earlier false packaging claims.
- **Docs (P-hostobs-11(b) follow-ups, `HOB-54`/`HOB-63`/`HOB-98`/`HOB-99`/`HOB-100`/`HOB-101`):** `docs/CONSUMERS.md` gains a "Status: the live slice" section (available sockets and verbs, what is not available yet, the four limits, expected `absent` cells, and the live-demo `closed` count rule: an exact integer at least the requested ticks because blocks can arrive while `unsubscribe` waits for its reply). `docs/LIVE-DEMO.md` Part (b) lists the expected `absent` cells, the 17 expected `systemd-analyze security` ✗ entries and the `1.8 OK` score from the recorded VM run, and the tightened PASS rules. WIRE §4.7 gains one non-normative paragraph: the root's `cpu.usage_usec` is tick-accounted and is not comparable with its children, so a child's share of `/` can exceed 100 %. `tools/live-demo.py` `assess()` requires consecutive observe sequences, exactly one operator sequence with a full row, one occurrence of each `(entity, metric)` pair per tick block in both streams, equal observe row counts on a quiet target (a cgroup created or removed during the run changes the count and fails; repeat the run), exact `closed<TAB>blocks=<n><TAB>reason=<reason>` lines with integer `blocks` at least the requested count, live close reasons, quality rules and an increased CPU value. `HOB-54` and the live half of `HOB-63` state that the VM probe remained active after the stream and was never stopped by a signal there; the only recorded SIGTERM exit is the container run. Their scope remains explicit (only `cpu.usage_usec`, `mem.current` and `pids.current` were exercised; the rest is carried by `HOB-99`/`HOB-100`); `HOB-98(e)` closes; `HOB-99`, `HOB-100` and `HOB-101` are filed.
- **Added (M3 B3):** the stored event/1 payload codec, canonical section body ordering and
  padding, four typed decoder kinds, cross-language event fixtures, and an events segment
  fixture carrying event-minimal. The Rust and Python readers now agree on stored-frame
  refusals, and Rust exposes `decode_event_frame` for stored events. The final format review
  pins the closed code names, control-character edges, refusal fields and frame refusal order.
- **Added (M3 B4):** the store event model now converts to event/1 with bounded context,
  attributes and peer labels; point-event dedupe is bounded by FIFO capacity and monotonic TTL.
  The probe opens the configured durable and tmpfs store tiers at startup. Segment placement and
  eviction use real time, and a new epoch or dictionary generation
  starts a fresh segment header. **Breaking for existing installs:** add all four `[store]`
  keys (`dir`, `tmpfs_dir`, `events_cap_bytes`, `events_ring_bytes`) and install
  `deploy/systemd/hostobs-probe.service` and `deploy/tmpfiles.d/hostobs.conf`, or the probe exits 2.
- **Fixed (M3 B1, `HOB-90`):** peer credentials use a raw 12-byte `SO_PEERCRED` read with length and pid guards; pid 0 remains accepted as invisible, while accept captures the uid plus unverified UTF-8 comm and cgroup `(st_dev, inode)` labels bounded to 4 KiB and 64 path components.
- **Added (M3 A2):** package the standard-library `hostobs_client` distribution with the `hostobs-mark` entry point; conformance builds and checks its zipapp.
- **Fixed (M3 A2 review):** packaging checks now reject namespace-only source directories, match package-data patterns by path segment, pin the complete setuptools table and legacy config absence, exercise `hostobs-mark` exit codes against an unavailable socket, and require fault probes to observe their expected rejection.
- **Added (M3 B2):** the observer level is installable through its systemd socket, tmpfiles directory and shipped probe configuration; deploy regression checks pin all three levels, and the Debian setup notes cover its access group. Part (b) now enables `hostobs-probe.service` at boot; upgrades stop the sockets and probe before restarting them, then check `status`.
- **Added (HOB-102):** the kernel collector reads `cgroup.freeze` and `cgroup.events`, and the sampler publishes `cgroup.freeze`, `cgevents.frozen` and `cgevents.populated` as last-only cgroup state metrics.
- **Added (B9):** `current` and `subscribe` accept the minor-2 `cgroup_id` selector, resolved from the published tick's `(st_dev, inode)` index; the sampler publishes `limit.cpu.max.quota` and `limit.cpu.max.period` as cgroup gauges.
- **Changed (P-hostobs-12, `HOB-67`):** the sans-IO serving core and send hub now live in `crates/serve`; `proto` keeps the codec and stream layers, while `probe` keeps process wiring, config, the driver, sampler and live backend.
- **Added (P-hostobs-11a):** a live `watch` client example, the contained two-level `tools/live-demo.py` harness with a fail-closed verdict, and the Debian systemd/config contract for the hostobs probe, with unit and transcript-verdict tests plus `docs/LIVE-DEMO.md`.
- **Fixed (P-hostobs-11a r1):** tmpfiles.d now owns the level socket directories, the verdict rejects any non-`ok` numeric value, and deployment tests pin the exact activation, namespace and user/group contract.
- **Docs (backlog):** file HOB-84..HOB-93 from the P-hostobs-09 reviews and report (`tools/dev` admission starvation, unsafe-equivalent attributes in `check-lints`, kernel coverage margin, conformance metadata traceback, contract-test flag coverage, cold-build budget, rustix pid-0 `SO_PEERCRED` UB, `max_rows` vs `max_block_bytes`, `SIGTERM` stop path, residual nits).
- **Changed (P-plat-02):** `tools/dev` is now a thin shim over the generic remote dev tool `scripts/controller/dev -p hostobs` (guide `scripts/controller/docs/DEV.md`): `HOSTOBS_DEV_{HOST,MEMORY,CPUS,PIDS,MAX_S}` map to `AGENT_DEV_*`, any other `HOSTOBS_DEV_*` exits 2, `clean [--checkout]` is `gc --this`; admission is the host-memory-PSI wait (`host-admission/1`), exit 75 when the host stays busy; the host state is `~/agent-dev/<hex>` and `agent-dev-cache-hostobs-<hex>` (the old `hostobs-dev-*` state is removed by `dev gc`).
- **Fixed (P-hostobs-06b):** the serving core has no production panic in `accept`; frame-level tests cover the D-W53 shared-uid Query regression and D-W52's clamped `current` size refusal, an accept-level test covers observe's level cap, `classify` asserts in debug builds that JSON never reaches a block level, and retired JSON block-level cells are gone.
- **Added (P-hostobs-09):** `kernel::activation` adopts systemd's named `LISTEN_FDS` sockets exactly once, validates each as an open listening `AF_UNIX` stream, makes each non-blocking, and replaces the kernel's lint forbid with one audited `adopt_raw` allowance.
- **Added (probe process):** `hostobs-probe --config <path>` reads and strictly validates the required TOML configuration, maps the adopted socket names to levels, and serves the sans-IO `Server` from one bounded non-blocking poll loop; `--version` reports the package identity and start-up refusals exit 2.
- **Changed (probe checks):** `tools/check-lints.py` and its mutation suite require exactly one audited unsafe override and one unsafe expression outside `crates/act`, reject list/expect/warn and whitespace variants, and refuse a bare unsafe expression in kernel integration tests.
- **Build (P-hostobs-09):** `toml` 1.2.1 and `serde` 1.0.229 return as probe-only workspace dependencies for the strict configuration parser; the Rust lanes and `tools/dev` move to `tester-unified-rust(-dev):rs-20261124b` carrying the updated offline crate cache.
- **Added (probe conformance):** the `conformance` lane builds the probe offline, resolves `target_directory` through locked offline `cargo metadata`, exports `HOSTOBS_PROBE_BIN`, and runs a real activated-socket Python test covering hello/current/subscribe, the default `SIGTERM` action, a refused `control` name and a missing `--config`; an unset binary path fails rather than skips.
- **Changed (P-hostobs-07, `HOB-7`):** `IncarnationRegistry` now stores only live incarnations (O(live + retired · log live) `end_round`, plus one O(`max_active`) reverse-index rebuild after a round that retires, about 3 MiB at the 65,536 default; model-owned default `dict_active_max` 65,536, configurable hard bound with typed `RegistryFull`, and no live eviction); store's dictionary re-uses that default.
- **Added (probe sampler):** `hostobs-sampler` walks the configured cgroup tree under the kernel/policy bounds, publishes immutable quality-bearing `Tick`s, coalesces wakeups through eventfd, and reports walk cuts through `probe.cgroups_skipped`.
- **Added (probe live backend):** `ProbeBackend` answers `current`, `status` and `identity` from one published tick per turn, with selector de-duplication, row budgets, zero-row success and no I/O or publication lock in the backends.
- **Changed (kernel clocks):** `SystemClock` reads absolute `CLOCK_MONOTONIC` and `CLOCK_BOOTTIME` through rustix, and `ManualClock::suspend` advances boot time without moving monotonic time.
- **Changed (probe epoch):** the process epoch is the `CLOCK_BOOTTIME` nanosecond value at start rather than a value persisted beside the store, so nothing is persisted and a restart in one boot still gets a greater epoch.
- **Added (probe metrics):** `probe.cgroups_skipped` (gauge) and `probe.ticks_skipped` (counter) are daemon-scope metrics on the root row.
- **Build (P-hostobs-08):** rustix 1.1.6 (`std`, `event`, `net`, `time`, no default features) is a workspace dependency of `kernel` and `probe`. The probe's unused `ruzstd`, `serde`, `serde_json` and `toml` are gone. The Rust lanes and `tools/dev` run on `tester-unified-rust(-dev):rs-20261124`, which carries the new lock's registry set; `rs-20261118` stays tagged for rollback.
- **Docs (P-hostobs-19, closes `HOB-74`):** `docs/CONSUMERS.md` gets a "Boundaries" section with the four consumer rules (cgprofile frozen, span emission is one JSON line on the observer socket, act never writes `io.cost`/`io.weight`/sysctl, iogovmon reads hostobs only after M3); cgprofile's freeze is filed as `CP-66`.
- The hostobs backlog now lists only open items; fixed and closed entries are archived one per line in `archive/2026-Q4.md`, with HOB-62..74 filed and HOB-49's WIRE citation corrected.
- **Changed (WIRE.md, P-hostobs-03, `HOB-65`/`HOB-71`/`HOB-72` spec):** no request waits (D-W49, D-W50; D-W30 retired), JSON mode only at observer/control (D-W51), probe-wide keys with `max_rows` 1,024, Query 1/4 MiB, `max_block_bytes` 1 MiB and history 2/8 (D-W52), no per-uid pools and per-uid caps equal to the level caps at observe (D-W20, D-W53).
- **Changed (probe serving, P-hostobs-05, `HOB-65`):** `current` is answered in its read turn or refused before REP with `too-many-requests` while its connection's Query blocks are unwritten, or `budget {"pool":"query"}` when the Query pools lack room; pending requests, retry, re-resolution and `SendHub::query_ready` are removed.
- **Changed (probe serving, P-hostobs-06, `HOB-71`):** `tick_ms`, `max_rows` 1,024, `max_block_bytes` 1 MiB, Live 4/32 MiB, Query 1/4 MiB and history concurrency 2/8 are probe-wide; `max_block_bytes` is clamped to both connection pools.
- **Changed (send hub, P-hostobs-06, `HOB-71`):** per-uid Live and Query pools are removed; the same-uid multiple-connection and query-backpressure cases now exercise only connection and global pools, and observe's connection and selection uid caps equal its level caps.
- **Changed (JSON mode, P-hostobs-06, `HOB-72`):** observe and operator refuse a first `{` with exactly one fatal `binary-required` line at `corr` 0 and close; observer and control keep JSON mode, and both clients now treat ten codes as fatal.
- **Docs (P-hostobs-02, `HOB-66`)**: `docs/PROBE-PROCESS.md` decides the probe's process and thread model (sampler, server loop and placed writer threads; non-blocking backend rule; eventfd wakeup; rustix with one audited `unsafe` line in `kernel`; named `LISTEN_FDS`; shutdown; minimal config; in-process test harness); the hub doc no longer claims a mutex.

### Changed (P-hostobs-04 workspace unification)

- **Crates**: `model` now owns the one quality/value vocabulary and metric fact table;
  `kernel` and `store` depend on `model`, `proto` depends on `model`, and `store` depends on
  both, with deleted local copies replaced by re-exports or model types.
- **SP-2**: the kernel evidence now derives rates through `model::derive_rate` instead of a
  test-local arithmetic implementation.
- **Store payloads**: fixed frame-header fields are parsed by `proto`; the store applies its
  configured payload bound, declared length, corpus frame type, flags and reserved checks in
  their original order, with the existing typed refusals unchanged.
- **Probe**: the unused `hostobs-kernel` workspace dependency is removed; the four
  unused registry dependencies (`ruzstd`, `serde`, `serde_json`, `toml`) remain
  until P-hostobs-08 removes them with its image rebuild.
- **Docs**: the sampler source is cited by archive tag, commit and path; the README records
  the measured working dev image and remote `tools/dev` run.

### Added (P5b-2d server: tick delivery, retries, served verbs and reachable §11.4 cases; `HOB-54` stays open)

- **`bins/probe/src/server.rs`**: `Server::on_tick(now_ns)` pulls one shared delivery set from the
  registry and sends every push or stream-ending delivery through `Server::drive`. `wrote` and
  `poll` now finish with the pending-`current` retry pass over connections and correlations in
  ascending id order.
- **`bins/probe/src/verbs.rs`**: `current`, `subscribe` and `unsubscribe` are served at observe and
  operator, so `hello.verbs` lists `hello,status,current,subscribe,unsubscribe` there. JSON mode
  keeps `current` and `subscribe` at `binary-required`; `unsubscribe` is served and answers
  `not-found` for an unknown subscription.
- **Tests**: server-level shared-tick, joiner-generation, interval, failed-stream and retry-order
  cases; REQ/BLOCK/END sequences for all three verbs; the reachable §11.4 connection cases for
  subscription idle, dribbling readers, half-close, corr reuse and `too-many-requests`; and a
  2,000-turn hostile run over four slots and two uids whose modelled client decodes every BLOCK,
  applies `StreamDicts`, and checks every END count.
- **Docs and backlog**: WIRE §4.3/§5.4/§11.4, the live-stream and server design notes, and
  `HOB-54`; the backlog row remains OPEN because P5b-3 and P5b-4 remain.

### Added (P5b-2c connection: subscribe lifecycle, current, outstanding requests and Draining; `HOB-54` stays open)

- **`bins/probe/src/conn.rs`**: `current` now resolves, bounds, encodes and queues a dictionary-bearing
  Query block in REP/BLOCK/END order; Query backpressure records only the selection and needed length,
  and `retry_pending` re-resolves the latest tick when room appears. `subscribe` applies the
  per-connection, uid and probe budgets, returns its REP without resolving a tick and waits for the
  first due stream block. `unsubscribe` removes the registry entry and ends the stream with exact
  pinned-block/unpinned-drop counts. Clean client EOF enters Draining, ends every subscription in
  `corr` order with `client-eof`, then finishes outstanding requests before closing silently.
- **State guards**: `subs` and `pending` participate in `corr`-in-use, `max_outstanding`,
  `subscriptions()`, idle suppression and every push path. All new pushes stop immediately after the
  connection closes; `end_subscription` on a closed connection only removes the connection-side key,
  leaving registry release to `Server::finish`.
- **`bins/probe/src/server.rs`**: the server owns `SelectionStreams` built from unified stream bounds;
  observe/operator now share `tick_ms`, `max_rows` and one `max_block_bytes`, clamped to the smallest
  Query and Live pool cap of both levels. `drive` passes the registry, `on_eof` uses `drive`, `finish`
  releases the connection's registry entries before removing its hub state, and `Server::streams()`
  exposes the counters. `status` takes `dropped_blocks` from the hub and ignores the backend's field.
- **Tests**: the P5b-2c section 5.3 cases cover `current`, subscribe, unsubscribe, outstanding,
  corr-in-use, Draining, idle, server-ended stream and status behavior. The close-path matrix includes
  real connection-side subscriptions for slow-client, shutdown, fatal request, frame-too-large, request
  deadline, Draining completion and driver finish, then checks registry, hub and connection counters.
  `Conn` sequences are parsed by the Rust client's REP/END checks and block dictionary state. The
  2,000-step stream-operation hostile run checks registry and hub exactness after termination.
- **`WIRE.md`**: the `current` pre-REP resolution/size rule and pending retry, subscription ownership
  and next-tick delivery, unsubscribe counts, Draining completion, outstanding accounting, unified
  block bounds, idle/Draining rows and decisions D-W29/D-W30.

### Added (P5b-2b data side: backend seam, tick encoding, registry and hub additions; `HOB-54` stays open)

- **`Backend`**: `TickData` (server-owned header fields separated from backend facts), a deterministic
  `TickData::example`, `BackendError::{Unavailable, TooManyRows}` and
  `Backend::current(&Selection, max_rows)`; `FixedBackend` answers from a canonical-selection map and
  models the stop-at-`max_rows + 1` contract. `StatusView` forwards `current`.
- **`tick.rs`**: full S16 validation, position-preserving dictionary bodies with every `intern` error
  mapped to `internal`, a checked arithmetic frame-length preflight, canonical bare encoding, the
  infallible dictionary splice, the generation-1 `current` block and a `LiveTick` whose dictionary form
  is built once. Oversize is judged before `encode_bare`.
- **`registry.rs`**: shared canonical selection streams, per-connection/subscription and per-uid
  accounting, requesting-level uid/probe caps, `SelId` monotonicity, interval scheduling,
  generation/form lifecycle, backend-unavailable skip, row/internal termination and deterministic
  delivery order.
- **`hostobs-proto` hub**: `SendHub::dropped_blocks`, `SendHub::query_room` and the Query-pin fix that
  stamps 0 without consuming a reused Live stream's pending drops.
- **Tests and fixtures**: every P5b-2b section 5.2 case, including S16 intern refusals, 4,096-row
  encode equality, all registry caps/schedules/failures, a 2,000-step registry hostile run, hub
  drop/room tests and the twentieth fixture `hub-query-pin-after-corr-reuse`. `assay.toml` judges the
  two new source files.
- **`WIRE.md`**: M2 END failures, hub drop accounting and Query room, Query pin behavior, join-cap
  precedence and the generation lifecycle.

### Added (P5b-2a request side: canonical selections and the three request schemas; `HOB-54` stays open)

- **`bins/probe/src/selection.rs`**: the checked canonical `Selection` stream key, with the 16-entity,
  64-metric, 512-byte path/prefix and 64-byte metric-name bounds; the derived order sorts inc before
  path before prefix before all, then by value. `Selection::new` re-checks every decoded content rule,
  sorts both vectors and refuses duplicates.
- **`args`**: `Obj::elements` returns each array element's JSON `Kind` before any decoder sees its bytes;
  `selection`, `current`, `subscribe` and `unsubscribe` implement the strict section 4.2, 4.6 and 4.7
  schemas, including decoded-duplicate detection and non-string element refusal.
- **`limits` and `classify`**: `IntervalRule` accepts discrete unrounded intervals; `max_uid_selections`
  and `max_selections` are 4 and 8 at block levels and 0 elsewhere without joining `hello.limits`;
  `ConnFacts` and `classify_with` implement `corr` in use and the BLK-only outstanding cap; `Current`,
  `Subscribe` and `Unsubscribe` join `Call`, with compile-only `internal` arms in `Conn`.
- **`codes` and `encode`**: budget `Pool`/`Detail::Pool`, `EndReason`, `end_ok`, `end_error`,
  `current_result`, `subscribe_result` and `UNSUBSCRIBE_RESULT`.
- **Tests and hostile runs**: every P5b-2a selection, argument, interval, classify, code, limit and
  encoder case in design section 5.1, plus 2,000 random and 2,000 mutated-valid request-argument runs.
- **`WIRE.md`**: the selection decode and canonical rules, request precedence steps 2 and 10, BLK-only
  outstanding refusal and the no-rounding interval rule. `assay.toml` judges the new file.

### Added (P5b-1b part 2: the `Server` layer; `HOB-54` stays open)

- **`bins/probe/src/server.rs`**: `Server<B: Backend>` owns ONE `SendHub`, the conns (iterated in
  `ConnId` order), the per-level and per-(level, uid) counters, the per-level `Limits`
  (`ServerLimits`) and the backend. `accept(level, peer, now)` answers `Accept::Accepted(id)` or
  `Accept::Refused` (Control, a missing peer, a full level or a full uid: nothing counted, no hub
  entry, no byte; accept when `count < cap`); `on_bytes`, `on_eof`, `poll` (R20: every conn's timers
  in id order, then the hub's `slow-client` closes, then a sweep), `output`, `wrote` (delegates to
  `Conn::on_written`), `take_final`, `is_closed` (true for a gone id), `shutdown` and `finish`, the
  single idempotent release path (R22): level and uid counters, a zero uid entry, the hub entry, the
  conn. `poll` and `shutdown` finish the closed conns that hold no final bytes. The backend handed to
  the conns fills `status.clients` per level (`observe`, `operator`, `observer`, zeros included). The
  hub's caps are the widest of the levels (`ServerLimits::queue_limits`); the observer's 320 KiB
  control queue is enforced by the server after every `on_bytes` (`slow-client`), because the hub has
  one `control_queue_bytes` for all levels.
- **`Limits::queue_limits`** (the hub caps of one level: per-uid pools a quarter of the global ones)
  and **`Conn::has_final`**.
- Tests: one per §5.1 accept row, R22 counters, `uid_pools`, `global_pools` and hub back to zero after
  each of ten close paths at every level, `finish` idempotence, R20 ties (hello deadline against the
  stall on the unread prefix) and id order, shutdown with several conns, byte-by-byte interleaving of a
  binary and a JSON conn against a one-shot feed, `status` clients per level, the observer control cap
  and 2,000 deterministic hostile steps over three slots.

### Added (P5b-1b part 1: the sans-IO connection state machine; `HOB-54` stays open)

- **`bins/probe/src/backend.rs`**: the `Backend` trait (`identity()`, `status()`), `Identity`,
  `StatusInfo` (+ `TickInfo`, `TierInfo`) and `FixedBackend` for tests and the P5b-4 bring-up.
- **`bins/probe/src/conn.rs`**: `Conn` (`Undecided`, `AwaitHello`, `JsonNoHello`, `Ready`,
  `Draining`, `Closed`): mode detection (R24), the negotiated prefix as the first queued frame, binary
  and JSON request reading, `classify` dispatch, `hello` and `status` replies, the final frame held
  outside the hub (R1) with the prefix guarantee (R2), the EOF rules (R10), the timer order (R20) and
  the idle condition; `max_outstanding` and corr-in-use stay P5b-2. Row tests `conn_row_*`, R1/R2
  tests, byte-by-byte delivery and 2,000 deterministic hostile runs.

### Added (P5b-1a: the probe's pure serving functions; `HOB-54` stays open)

- **`bins/probe/src`** gains seven modules, none of which does I/O, reads a clock or keeps connection
  state (design `docs/P5B-SERVER-DESIGN.md`): `limits` (levels and the WIRE.md §5.1 bounds per level; the
  observer `control_queue_bytes` is derived from `max_reply_bytes` 16 KiB as 4 * 16 KiB + 256 KiB =
  320 KiB, design R28), `verbs` (the §4.3 table as const data), `codes` (the §10 codes with fixed messages
  and the bounded `detail`, R14), `args` (the strict request-argument reader on `proto::envelope`, R4 and
  R14 to R17, with the `hello` and `status` schemas), `classify` (the request precedence function: frame
  type, `corr` 0, `check_req`, the hello gate, table, level, a second `hello`, JSON `binary-required`,
  served, then the argument schema and the `hello.proto` rules; R6 to R12), `encode` (the prefix, control
  frames, error envelope and JSON error line, reply cap, `closing` EVT; R14, R25) and `lines` (the JSON
  `LineReader`: line bound, deadline stamp per line, linear scan, bounded capacity; R13).
  `hostobs-probe` now depends on `hostobs-proto`.
- **Tests**: unit tests per module (one per precedence step and per tie between two steps in `classify`,
  the JSON `corr` recovery of R12, every `detail` mapping, the §5.2-style `LineReader` table) and
  `bins/probe/tests/serving_hostile.rs`: 2,000 random + 2,000 mutated-valid deterministic runs through
  `classify`, `args` and the encoders (closed set of refusal codes, exactly the nine fatal codes fatal,
  every encoder output re-parses with the `proto` checkers) and random line streams through the
  `LineReader` (bounded capacity, linear scan, poisoning). `assay.toml` judges the nine `bins/probe/src`
  files (53 judged files together with the 44 before); this package was written without a compiler and
  is verified by the remote lane.
- **`WIRE.md`**: §4.2 request precedence and the digits-only integer rule, §4.4 `hello.proto` equals the
  client's own prefix, JSON-mode negotiation and the block keys reported as 0, §8.1 line rules and JSON
  `corr` recovery.

### Added (the hand-run `assay-r2` lane; assay B245 U8b)

- **`assay.toml` `[lanes.assay-r2]` and `run-gate.toml` `[lanes.assay-r2]`**: Rust R2 (mutation) of the changed
  lines of the five judged crates by ingesting cargo-mutants' report (`cargo-mutants-outcomes`, `--in-diff`
  from `{assay.changed_diff}`, `--jobs 1`, nextest, output `assay-mutants-out`, git-ignored). Hand-run only
  (`run-gate assay-r2 --base <ref>`), `budget = "4h"` is an estimate, never part of a default gate; assay K15
  was open until the first real hostobs run (2026-11-18, 345 mutants in 17 minutes: 271 caught, 21 missed, 47
  unviable, 6 timeouts; closed by that evidence).
- **`assay-r2` memory cap**: the first real run (2026-11-18) reached 6.4 GiB in the container within 90 s
  on the shared 8 GiB host and was cancelled, and a second attempt (cargo and test threads capped at 1) reached
  4 GiB (both figures are from the controller's monitoring, not recorded in files); a sampled diagnostic run
  named the cause: ONE test process of a cargo-mutants MUTANT run of the client crate (`client.rs` differs from
  git; a hang mutant), `client_scripted ... transport_failures_are_classified`
  (`crates/client/tests/client_scripted.rs`), grew 200-400 MB/s (the unmutated test passes in
  `selftest`/`assay-r1`). The client crate's test double now panics after one million scripted calls
  (`e2efb1c55`), which bounds such a runaway (in the real run the two client-crate hang mutants,
  `client.rs:623` `read_prefix` and `client.rs:706` `read_some`, still ended as 120 s timeouts, but without
  growing memory beyond the cap). The lane now sets `CARGO_BUILD_JOBS=1`, `RUST_TEST_THREADS=1` and `NEXTEST_TEST_THREADS=1`, and
  `run-gate.toml [lanes.assay-r2.resources] memory = "2500m"` with `memory_swap = "2500m"` (docker
  `--memory`/`--memory-swap`, memory plus swap equal): a runaway is OOM-killed inside its own container and the
  lane ends non-green (ERROR or FAIL, not yet observed) instead of spilling into the host's swap and taking
  neighbours down. The next run measured it: the full lane (baseline plus 345 mutants, 17 minutes) completed
  inside the cap with no OOM kill (`crashed 0`, normal exit); no memory peak was recorded.

### Added (the `conformance` lane; `HOB-4` fixed)

- **`run-gate.toml` `[lanes.conformance]`**: the Python reference decoders, fixture regeneration checks
  and `hostobs_client` tests (`python3 -B -I -W error::ResourceWarning -m unittest discover -s
  python/tests`) on `tester-unified-rust`, `network = "none"`, budget 10 minutes, not judged by Assay.
  The image's `python3` is Debian's apt package (CPython 3.13.5 on Debian 13), so the WIRE.md §7.8
  absolute memory bound (measured on CPython 3.14.10) is skipped there and the growth and line-count
  gates run. `tester-unified-rust/tests/test_image_contract.py` expects the fourth lane.

### Added (P5a: `crates/client`, the Rust client; the Rust client part of `HOB-54` closed)

- **`hostobs-client`**: `Client::connect(path, Level, ClientInfo)` and `Client::from_transport` over an injected
  `Transport` (a `UnixStream` by default) and `Clock`; the handshake of §1.4 (prefix alone, server prefix, `hello`
  with `corr` 1) with the Python client's `hello` validation (`HelloResult`, `Limits`); `request(verb, args_json)`
  with local §4.2 checks; `blocks()` (`BlockStream`, END counts checked); `subscribe()` (`Subscription`, an iterator
  with `dropped()`); `reconnect()` per §6.4 (`Session` first/same/changed); `close()` (idempotent, also on drop).
  `ClientError` is a closed enum with `kind()` and `Display`; no panic on any server byte.
- **`proto`**: `envelope::members_up_to(bytes, max)` is `members` with the key bound chosen by the caller (`members`
  is `members_up_to(bytes, MAX_MEMBERS)`; every envelope check is unchanged): the client reads the 9-key `hello` result
  and its 19-key `limits` object with a bound of 64.
- **Review round**: a stream's frames are re-checked against the announced `max_frame_bytes` after the hello; an
  `END ok:false` counts its `dropped`; socket timeouts, the frame-age stamp, reconnect state and transport error
  classes are asserted in tests; the hostile-bytes test asserts a closed set of error kinds.
- **Tests**: scripted-server tests over a fake clock (`crates/client/tests/client_scripted.rs`: handshake refusals,
  every §10 code, corr and END violations, fixtures of `fixtures/stream/client-*.json` through a live client,
  exact-deadline and completion-age boundaries, byte-by-byte delivery, reconnect, a real `UnixStream` pair and
  2,000 + 2,000 deterministic hostile-byte runs) and unit tests in every module. `assay.toml` judges the seven
  `crates/client/src` files (44 judged files together with the 37 of P2b); `crates/client` joins the judge's
  `source_roots`.

### Added (P2b: the send hub; `HOB-54` stays open)

- **`proto::hub::SendHub`** (WIRE.md §5.3, §12): `QueueLimits`, `ConnId`, `add`/`remove`/
  `drain_unpinned`, `push_control`/`push_live`/`push_query`, `query_ready`, `end_stream`, `head`
  (pins and stamps `corr` and `dropped` into a private prefix)/`head_partial`/`wrote`, `poll`,
  `queued`/`uid_pools`/`global_pools`, `TickForms`, `Close`, `LiveOutcome`, `QueryOutcome`,
  `StreamCounts`, `Pools`. Std-only; one unit test per §5.3 operation row and consequence and a
  pool-exactness checker over a pseudo-random run. The decisions the tables leave open are the
  `Implemented` paragraph of §5.3.
- **Hub fixtures** (WIRE.md §11.4): 19 `fixtures/stream/hub-*.json` with hand-derived
  expectations, written by `python/reference/make_hub_fixtures.py`, pinned byte for byte by
  `python/tests/test_hub_fixtures.py` and replayed by `crates/proto/tests/hub_fixtures.rs`.
- **Stall clock.** A push restarts `last_progress_ns` only when the queue was empty before the
  push; a coalesce or a shed that empties the queue does not restart it, so a socket that
  accepts nothing is closed after `stall_ms` however often a tick replaces the queued one.
- **Drain, ids, first push.** `drain_unpinned` of a dictionary-bearing Live tick sets
  `needs_dict` for its stream (the tick is still not counted); a `ConnId` is never 0; the first
  push of a stream is the dictionary form whatever generation it carries.
- **Gates.** `crates/proto/src/hub.rs` is a declared `assay-r1` target (37 judged files together
  with `envelope.rs` and `stream_dicts.rs`).
- **Hand mutants.** `M1d-14`'s Python patch follows the directory guards `hostobs_wire_ref.py`
  has since the P2a1 codec (two patches, one per guard): 54 stored patches, `--dry-run` 0 stale.
- **Hand-mutant survivors closed** (`M1d-22`, `M1d-15`; the first 2026-11-18 run, on
  `0dd7230b1`, killed 50 of 54; the re-run on `6fa50236f` killed 54 of 54): two store tests
  rescan a tier and read the eviction report from the store's ring after a write-path eviction
  and after `Store::evict` (also kills the `Store::notes` ring patch), and the quarantine
  look-alike test asserts the reason of a `.corrupt` directory. None of the four was an
  equivalent mutant at the unit level (through the public API the ring is redundant, `HOB-60`).

### Added (P3b: `python/hostobs_client` connection, `require_profiling`, `hostobs-mark`; the P3 part of `HOB-54` closed)

- **Review round**: the envelope text checks are linear on hostile input (parse first, count depth only on parsed
  text); `Connection.open` validates before it connects (no socket leak, `timeout_s` finite and bounded); `hello`
  integers are exact and `epoch` is a `u64`; hostile `hello` limits are `hello-mismatch`; the query queue is also
  bounded in bytes (64 MiB); `hostobs-mark --timeout` rejects `inf`/`nan`; exact-boundary, corr, queue and table
  tests (`test_client_hardening.py`).
- **`hostobs_client.conn`**: `Connection.open(path, level, *, client, timeout_s, clock)` (binary handshake at
  minor 1), `.request()`, `.blocks()` (REP at call time, END counts checked), `.subscribe()` (dropped counters,
  newest-8 queue), `.reconnect()` (`session` first/same/changed per §6.4), `.close()`; the §7.3 receive loop on one
  socket and one `FrameReader`, no threads, every deadline from the injected clock; `OperationTimeout`,
  `ProtocolError`. **`hostobs_client.envelope`**: REP/END/EVT shape checks (the byte rules of `envelope.rs`, plus
  duplicate keys at any depth) as `EnvelopeError`.
- **`hostobs_client.profiling`**: `require_profiling(level, required)` and the five plan D.2 states
  (`absent`, `unconfigured`, `unreachable`, `refused`, `lost`) plus `available`. **`hostobs_client.mark`**:
  `hostobs-mark` (`python3 -m hostobs_client.mark`), JSON mode on `HOSTOBS_OBSERVER_SOCKET`.
- **Tests**: `python/tests/test_client_{conn,path,zipimport}.py` on a scripted fake probe (`fake_probe.py`,
  socketpair stepped by hand, no sleeps; the one server thread is in `test_client_path.py`), a zipimport smoke
  test, and the stdlib-only test now also forbids threads and any clock use outside a default argument.

### Added (P3a: `python/hostobs_client` codec, reader, stream dictionaries and rates; `HOB-54` stays open)

- **`hostobs_client.wire`** (WIRE.md §7.4): `decode_block(buf, held) -> Block`, `Dictionary`, `Column`,
  `WireError(kind, detail)` (the 46 decoder kinds), `ServerError`, `ConnectionLost`. Explicit `<` struct
  formats, one cached directory `Struct` per `n_sec`, memoryview casts on little-endian hosts (one swapped
  `array.array` copy per accessed array on big-endian), quality validity by `bytes.translate`, row
  references by `max` and a per-generation kind map, and a retained previous rows view that skips both
  row checks on byte-identical entity references. Reproduces the 70 `fixtures/wire` cases (kinds and
  fields) and agrees with the Python reference on a seeded byte-flip fuzz.
- **`hostobs_client.stream`**: `FrameReader` (the §5.2 machine; §7.3 buffering through `fill()` and
  `advance()`, `feed()` on top) replaying the 12 `reader-*` cases, `StreamDicts` (§6.2) replaying the 6
  `client-*` cases. **`hostobs_client.rates`**: `rate(prev, cur, nominal_interval_ns)` on
  `fixtures/rates/rates.json`, integer delta first, divide last.
- **Tests and measurements**: `python/tests/test_client_{wire,stream,rates,stdlib_only,budgets}.py` (the
  §7.8 gated settrace-line-count and tracemalloc bounds) and `python/bench_decode.py` (CPU, not gated; numbers
  in `docs/SP-4-WIRE-SIZES.md`).

### Added (P2c: client dictionary state and envelope checks; `HOB-54` stays open)

- **`proto::stream_dicts::StreamDicts`** (WIRE.md §6.1, §6.2, §6.4, §6.5): one dictionary per stream
  `corr`; `held`, `accept`, `close`, `reset`, `stream_count` and `on_hello(boot_id, epoch) ->
  Session::{First, Same, Changed}`. A dictionary-bearing block must exceed the held generation (nothing
  held is generation 0, so a first block at generation 0 is refused too) and a bare block must carry
  exactly the held one; `accept` forgets the stream's dictionary on any error.
  `ProtoError::GenerationRegressed { held, got }` (`generation-regressed`) is the new variant (46).
- **`proto::envelope`** (§2.2, §4.1, §4.2, §8.2): byte-level `check_req`, `check_rep`, `check_end` and
  `check_evt` without a JSON dependency, returning byte ranges; text rules (UTF-8, no BOM or trailing
  byte, escapes, number grammar, depth 8), envelope-level duplicate keys, key sets and types, JSON-mode
  `corr`. Both modules are `assay-r1` targets (36 judged files).
- **Fixtures.** `fixtures/stream/client-*.json` (6 cases, written by
  `python/reference/make_client_stream_fixtures.py`, replayed by `crates/proto/tests/client_stream_fixtures.rs`
  and checked by `python/tests/test_client_stream_fixtures.py` with an independent replay); the §11.4 format
  gains the `hello` step and the `ok` and `session` outputs.

### Added (P2a2: the stream reader, mode detection and connection timers; `HOB-54` stays open)

- **`proto::stream::FrameReader`** (WIRE.md §5.2): `feed(bytes, now_ns) -> Feed { frames, error }`,
  `poll(now_ns)`, `eof()`. A frame completed before an error in the same call is returned with it; the
  age runs from a frame's first byte and fires strictly after `completion`; a body buffer grows with
  the received bytes (capacity at most `min(len, received + 64 KiB)`, never from `len` alone, and an
  oversized or malformed header is refused with a 12-byte buffer); an error poisons the reader; a feed
  after a clean `eof` is `trailing-bytes`. `ProtoError::Deadline` (`deadline`) is the new variant (45).
- **`ModeDetect`** (§5.3, `Detect { Need, Json { at }, Binary { prefix, at }, Unknown }`) and
  **`ConnTimers`** (§5.4, `Timer { Hello, Idle }`; `ConnTimers::new(hello_ns, idle_ns)` takes the
  level's two durations). `SendHub`, `StreamDicts` and `envelope.rs` are not part of this change.
- **Fixtures.** `fixtures/stream/reader-*.json` (12 cases, written by
  `python/reference/make_stream_fixtures.py`, replayed by `crates/proto/tests/stream_fixtures.rs` and
  checked by `python/tests/test_stream_fixtures.py` with an independent replay). The valid frames of
  `fixtures/wire` are also fed through every split point and a fixed pseudo-random splitter.
- **Gates.** `crates/proto/src/stream.rs` is a declared `assay-r1` target (34 judged files). A `len`
  above the codec's 16 MiB limit is reported against the reader's own `max_frame`; `ModeDetect::feed`
  after a decision returns `Unknown` in every build.

### Added and fixed (P2a1: wire codec and Python reference)

- **`HOB-48`: the `subject` section (kind 6) and `PROTO_MINOR = 1`.** A history block names the one
  incarnation it describes (`u32 ent | u32 0`, canonical rank between the dictionary and the
  rows/time sections); `Block::subject`, `encode_subject_body` and the Python reference carry it.
  It needs the time section (`subject-without-time`, decoder and encoder), must name an entity
  (`row-reference-not-entity`) and has a zero reserved word (`unknown-section-flags`).
- **`HOB-46`: `decode_block_with(bytes, held)`.** A block without an in-frame dictionary is judged
  against the held one (`stale-dictionary-generation`, reference, kind and mask checks); `decode_block` is
  `held = None` and behaves as before. Fixtures carry the held dictionary as a top-level `"held"` key.
- **`HOB-47`: `aggregation-not-permitted`.** Every history bucket's aggregation must be in every
  column metric's mask, in both decoders. `history-buckets` and `history-five-buckets` carry `last`
  buckets (their counter and gauge columns permit no other); the 15-byte length pin is unchanged.
- **`HOB-50`/`HOB-51`: received frames.** `SECTIONED` on a non-BLOCK frame is `unknown-frame-flags`
  (`block-as-req` has the flag clear), every section length is a multiple of 8
  (`section-length`), an unknown kind at directory entry 0 is `section-order` at index 0 (after the
  rank check), and the directory bytes are proven present before the vector is reserved.
- **Both decoders give the same error for the same bytes.** Only the first header body is decoded (a
  second header is `duplicate-section`); a non-zero pad byte in a column, time or dictionary body is
  `non-zero-reserved`, and the time body's `agg` bytes are judged before its pad; the Python
  `decode_dictionary` refuses exactly what Rust `Dictionary::decode` refuses, with the same kinds, and
  raises nothing but `WireError`; the fixed header fields are read and judged in wire order (a short
  buffer with an unknown type byte is `unknown-frame-type`); the header and the subject must carry the
  directory required flag, judged after the section version; the aggregation mask needs no dictionary
  (`held = None` included) and `encode_block` refuses `aggregation-not-permitted`; the column scan uses
  a set.
- **`HOB-52`/`HOB-53`: one outcome per defect.** A metric name repeated with other facts is
  `duplicate-dictionary-entry` in Rust, judged before the text's control bytes; the Python reference
  judges `not-a-block` before the buffer length. There are two new `ProtoError` variants (44 in all).
- **Fixtures.** `fixtures/wire` holds 70 cases (11 valid, 59 refusals): 29 existing cases and 41 new ones.
  Not part of this change: the stream layer (`HOB-54`), the `generation-regressed` rule, and `HOB-49`.

### Fixed (P0b store follow-ups)

- **`HOB-55`: a look-alike name with a huge sequence cannot poison the tier.** The store never
  mints a segment sequence above `SEQ_NAME_MAX = u32::MAX`, so a name above it
  (`hot-0-18446744073709551615.seg`, also `.seg.open`, `.seg.corrupt`, `.seg.open.corrupt`) is not a
  segment name: the Rust and Python parsers refuse it, and the scan notes it and never counts,
  adopts or deletes it or lets it raise the water mark. An unproven name never raises the mark
  above the bound minus one; a proven one (an adopted segment whose header agrees with its name)
  is adopted at the bound itself, and the sequence after the bound is the typed `LengthOverflow`.
- **`HOB-56`: `StoreStats::bytes` is the tiers' own total.** It is recomputed from the history
  tiers and the events store after every write, seal and eviction pass (error paths too), with no
  incremental add/subtract arithmetic, so a vanished file, a new segment's header and a seal's
  footer are always in it.
- **`HOB-58`: eviction reports reach the caller.** `Evicted::notes` carries the reports of an
  entry dropped because its file was already gone or could not be removed (a quarantined file that
  cannot be removed stays on disk, uncounted, and the next restart adopts it again). A tier keeps
  at most `MAX_EVICTION_NOTES` (256) of them in `scan.notes` after its rescan notes, and the store
  at most 256 in its ring, the oldest dropped first; `Store::notes()` shows them once and hides
  only one tier's "names another tier" note about another tier's file in a shared directory, so a
  note about a tier's own garbage name stays visible.
- **`HOB-57`: the M1d hand-mutation script has a per-run timeout.** `--timeout-s` (default 1800 s
  for a Rust suite, 300 s for Python); a timeout is `KILLED-TIMEOUT`, counted apart (and
  inconclusive under host load), and the container is removed by its exact name
  `hostobs-mut-<pid>-<n>` on a timeout or any exception. 53 stored patches (`M1d-20` to `M1d-22`
  added, `M1d-18` rewritten); when this entry was written the campaign had not been run (it ran
  on 2026-11-18, see the survivors entry above).

### Fixed (P0 bug fold-in)

- **`HOB-8`: `FrameHeader::parse` bounds the declared length.** It refuses a length above
  `MAX_FRAME_BYTES` (`oversized-frame`) or below `FRAME_HEADER_LEN` (`truncated`), after the
  fixed-field checks, in Rust and in the Python reference, so a streaming reader may allocate
  `len` straight after `parse`. `decode_block` keeps its own check; through `parse` it can no
  longer fire, which leaves its multi-line `return Err(ProtoError::OversizedFrame { .. })`
  uncovered (documented in `docs/HAND-MUTANTS-M1D.md`). No
  wire change. The Python reference also stops leaking a `struct.error` for a 12 to 15 byte
  block frame.
- **`HOB-43`: quarantined files are inside the cap.** A `<segment>.corrupt` file whose name
  parses to the tier and whose header is the tier's corpus is adopted: it counts in the byte
  total, `keep_s` applies to it by its name's `(start_s, seq)`, and under `cap_bytes` it is
  evicted before any live segment, oldest first. Evictions are reported
  (`Evicted::quarantined`) and counted (`StoreStats::evicted_quarantined`); no new config key.
  Look-alikes are reported and never counted, evicted or removed.
- **`HOB-42`: a sealed name must be sealed, and a name must match its header.** A non-`.seg.open`
  file without a verified footer, or whose header `seq`/`start_real_ns` disagrees with its
  name, is quarantined and reported (`SealedWithoutFooter`, `SegmentIdentity`), never served.
  The seal keeps the open name's start second. The Python segment reference refuses the same
  files; `docs/SEGMENT-FORMAT.md` states both rules.
- **`HOB-48` (length half only): the time section is 15 bytes per bucket, not 14.** A bucket is
  `i64 real_ns` + `u32 covered_ms` + `u16 samples` + `u8 agg`. The encoder wrote that, but
  `time_body_len` (Rust `frame.rs`, Python `hostobs_wire_ref.py`) computed `align8(14 * n)`,
  which agrees only up to three buckets: for `n = 4` the encoder wrote 64 bytes and the decoder
  demanded 56. Both sides now share one `TIME_BUCKET_BYTES = 15`. Tests pin the exact body length
  and the frame round trip for 0 to 9 buckets in both languages, and a new golden fixture
  `history-five-buckets` is decoded by both (with the two HOB-8 refusal fixtures
  `frame-length-below-header` and `block-without-directory`, `fixtures/wire` grows from 26 to
  29 cases: 8 valid, 21 refusals; the other 26 regenerate byte-identically). **No wire version
  bump is needed**: no
  hostobs release or tag exists, no store segment fixture carries a history block, and the only
  history fixture before this had three buckets, so no byte stream with `n >= 4` has ever been
  written by a shipped build. The `subject` section (kind 6) and the rest of `HOB-48` are not
  part of this change.

### Added

- **`tools/dev`: a developer container wrapper** (build, check, test, clippy, fmt, example, gdb,
  strace, shell, status, stop, clean) that runs in `tester-unified-rust-dev` on the gate host `v1001`
  through the controller's `hx.sh` (HEAD as a git bundle plus uncommitted changes up to 20 MiB),
  capped, network-less and unprivileged, with a pressure gate (exit 75) and a one-at-a-time rule
  (exit 3). Source and stub-tested argv only: the image has not been built. See
  `tester-unified-rust/docs/DEV.md`.
- **`docs/WIRE.md`: the normative `hostobs/1` specification** — connection and handshake,
  frame types and `corr`, the implemented block layout with offsets and the received-frame
  alignment rules, every M2-M3 verb with strict keys and worst-case request sizes, closed error
  codes, fake-clock state machines for the reader, the send hub (pin-time `dropped` stamping,
  per-stream coalescing, query backpressure, a global budget owner) and the connection timers
  (hello and idle; the request deadline is the reader's completion age), per-selection dictionary generations, deterministic `series_batch`
  packing, the efficient Python access path with deterministic gates set from measurements on
  CPython 3.14, versioning, conformance cases and the P2/P3/P5 work breakdown. Files
  `HOB-46`..`HOB-50` (bare-block validation, aggregation mask, the history subject section, a
  stale spec pointer, header and directory checks); `HOB-48` keeps only the subject half, the
  time-length half is the P0 bug fold-in's. `HOB-5` is decided (separate per-aggregation history
  blocks) and `HOB-6` closed by design (`DICT` reserved). Rev 3 (second review): the send hub
  pushes the dictionary form whenever a tick's generation differs from the stream's last pushed
  one, closes a connection whose pinned frame is not written within 5 s, caps every uid at a
  quarter of the Live and of a new separate Query pool, sheds only connections that hold an
  unpinned tick, admits any frame into an empty control queue and bounds every JSON reply to
  448 KiB with paging; `section-order` checks rank before the header-first rule; the Python path
  retains at most one previous frame of ≤ 1 MiB per stream and pins CPython 3.14.10. Files
  `HOB-51`..`HOB-54` (received-frame alignment rules, one outcome for a repeated dictionary
  identity, the reference's check precedence, the stream layer machines).
- **Hand-mutation record for the P0 fold-in** (`docs/HAND-MUTANTS-M1D.md`,
  `docs/hand-mutants/m1d-mutants.py`): thirty-five stored patches in the method of
  `HAND-MUTANTS-M1C.md`. When this entry was written the campaign had not been run (it ran on
  2026-11-18; the doc states the result).
- **Gate invocations in `docs/CONSUMERS.md` and `README.md`** now state the estate wrappers
  (`scripts/controller/gate-run.sh <lane>` from a linked worktree's project directory;
  `scripts/controller/remote-gate.sh v1001 hostobs <lane> <commit-or-branch>` with
  `CONTROLLER_REMOTE_GATE_HOSTS=v1001`) instead of a bare `run-gate`, and that the Rust lanes
  need the `tester-unified-rust` image on the executing host.

- **`assay-r1`: the coverage verdict is assay's.** A new `assay-r1` lane in
  `run-gate.toml` binds to `assay.toml [lanes.assay-r1]`, which declares a Rust
  `whole_target` R1 judge over the 33 `src/*.rs` files of `model`, `proto`, `kernel` and
  `store` at a 95.0% line floor (measured 96.0377%, 15100/15723 executable lines, floored one
  point down; derivation in the lane file). The lane keeps the exact workspace command
  `selftest` runs — offline, locked, nextest, doctests and the per-crate line/region floors
  from `coverage-floors.toml` — so what was executed cannot drift; assay now renders the
  coverage claim, prints the measured totals in the verdict, lists every uncovered
  executable line as a finding, and reports branch capability as `unavailable` (stable
  `cargo-llvm-cov` emits no `BRDA` arcs; assay B523) rather than as zero-of-zero. R2 (mutation)
  and R3 (canary) stay unregistered for Rust (`HOB-45`). Proven a real judge, not a
  relabelled floor: deleting one kernel test file leaves nextest green but drops the R1
  claim to 93.9833% and FAILs it. The lane is a **command lane**: assay is stdlib-only, so it
  runs from the mounted worktree's own source (`PYTHONPATH={worktree}/assay/src`) with no
  install, which is why it needs no `pip` in the Rust gate image (`HOB-44` was the
  `kind = "assay"` declaration's install step, and is closed by this re-declaration; the
  image is unchanged). Proven through Run-Gate in this branch: the lane log carries
  `verdict PASS` and the measured totals, and a lane-run negative (one kernel test file
  deleted and committed in a temporary worktree) logs `FAIL/UNCOVERED_LINES`. `selftest`
  stays as the enforced baseline.
- **`store` crate (M1 part 3):** the on-disk history and events store. A segment is a
  sequence of `proto` payloads inside a checksummed record envelope (64-byte header, records
  carrying their own total length, sequence number, body CRC and incarnation list, a 64-byte
  footer on a sealed file), named `<tier>-<start_s>-<seq>.seg` (`*.seg.open` while being
  written). Tier directories are bounded by `keep_s` **and** `cap_bytes` (whichever bites
  first) and evict whole segments oldest first by `(start_s, seq)`; the active dictionary is
  RAM-bounded by `dict_active_max`, ids are monotone and never reused, and retirement frees an
  incarnation only when no stored segment still names it; the writer queue is byte-bounded
  with an oversize job refused (`job-too-large`) and every drop **counted**; a crash's torn
  tail is detected at open (`complete | incomplete | corrupt`) and either truncated back to
  its last good record or quarantined as `<name>.corrupt`; a seal is atomic in one order
  (temp name, footer, `fsync`, rename, `fsync` directory, unlink the open name); range reads
  are bounded in records and bytes and return payloads byte-identical to what was written
  (typed decoder errors, never a panic); and the events store has the same machinery plus the
  plan's RAM ring, open-span table with `(issuer, key)` LIFO closes and inferred `abandoned`
  ends, under its own cap. The byte layout is specified in
  [`docs/SEGMENT-FORMAT.md`](docs/SEGMENT-FORMAT.md).
- **The write boundary is a lint, and the lint has a mutation check.** Every filesystem
  mutation in the `store` crate lives in `crates/store/src/fsio.rs` (tests included, which is
  why the test temp-directory helper is `fsio::testdir::TempDir`);
  `tools/check-lints.py` refuses the write tokens anywhere else, and the new
  `tools/check-lints-mutation.py` (a `lint` lane step) plants five violations — including a
  whole new source file containing a write and a `#[mutants::skip]` inside the allowed file —
  and asserts each is reported, then asserts the baseline and `fsio.rs` are not. Plan v4 §A.3.
- **Segment fixtures and an independent reference decoder:** `fixtures/segment/` holds five
  whole segment files (open and sealed history, a sealed segment with no records, the events
  corpus, and a later epoch/dictionary generation) generated by
  `python/reference/make_segment_fixtures.py` from the format document.
  `python/reference/hostobs_segment_ref.py` decodes and re-encodes them with nothing but the
  standard library, and `crates/store/tests/golden_segment.rs` decodes them and reproduces
  them record for record with the Rust writer. Twenty Python tests pass under `python3 -I`.
- **Hand-mutation record for M1 part 3** (`docs/HAND-MUTANTS-M1C.md`,
  `docs/hand-mutants/m1c-mutants.py`): fifteen stored patches over the brief's nine failure
  modes (cap off-by-one, `keep_s` ignored, eviction order from both sides, torn tail accepted
  in the reader and in the tier's rescan, seal without a rename, retirement ignoring
  reachability, an uncounted drop, a foreign file deleted, a foreign-corpus segment adopted,
  a symlink followed, and three in the Python reference). All fifteen killed; the ring-order
  patch survived the first pass and was killed by a test that pins `oldest()`/`newest()` by
  name rather than the outcome of one eviction.
- **Backlog** grows from `HOB-26` to `HOB-40`: the `store`'s dependency limit on
  `proto`/`model` (and with it a range answer that is stored payload rather than decoded
  `model` rows, and a `plan_v4` with no focus tier), the O(records) range scan, the
  mount-table tmpfs check, the absent session spools, the non-atomic symlink refusal, the
  absent fault injection, the single writer as a property rather than an observable,
  retirement's blindness to externally-held incarnations, the in-process events displacement
  count, string-keyed event issuers, caller-driven span abandonment and the drop-oldest
  queue policy.
- **`kernel` crate (M1 part 2):** the read-only collectors — cgroupfs (`cpu.stat`,
  `cpu.max`/`weight`, `memory.current`/`.stat`/`.events`/`.max` and the other limits,
  `io.stat` with iocost, `pids.current`/`.max`, `memory.swap.current`, the three PSI files)
  and `/proc` (`stat`, `meminfo`, `vmstat`, `loadavg`, one process's
  `stat`/`statm`/`status`/`cmdline`, the boot id, the host `/proc/pressure/*` files), plus
  the identity inputs (`CgroupIdentity` from `(device, inode)`, `ProcessIdentity` from
  `(boot id, pid, starttime ticks)`) and an injectable clock (`Clock`, `ManualClock`,
  `SystemClock`, `Timeline`, `interval_between`). Every file access goes through one
  root-anchored, read-only `Fs` trait (`RealFs`, and `MemFs` for fixtures) with a byte
  bound, a line bound and an entry bound; every parse failure is a typed error carrying a
  quality code, never a zero. `#![forbid(unsafe_code)]`, no I/O beyond `File::open`/`read_dir`/
  `symlink_metadata`, no threads, no writes (`HOB-22`).
- **Committed kernel fixtures:** `crates/kernel/tests/fixtures/cgroupfs/` (the sampler's own
  cgroupfs tree, `gstammtisch`'s contents and `transient-footgun`) and
  `crates/kernel/tests/fixtures/proc/` (a hand-built `/proc` tree whose `stat` fields follow
  the kernel's own numbering). The readers are driven by those trees only, never by a live
  host, so the suite cannot depend on host load or version.
- **SP-2 evidence as tests** (`crates/kernel/tests/sp2_evidence.rs`): incarnation reuse (a
  cgroup recreated at one path, a recycled pid after exit, a reboot repeating pid and start
  tick), wall-clock jumps versus a monotonic interval (with the wall-based rate computed and
  shown negative), a pair from two boots/epochs refused rather than subtracted, a
  zero-length interval refusing a rate, and late discovery (an age since discovery and none
  since boot). Every expectation is hand-computed.
- **Hand-mutation record for M1 part 2** (`docs/HAND-MUTANTS-M1B.md`,
  `docs/hand-mutants/m1b-mutants.py`): thirty-one stored patches over the proto/Python
  refusals, the kernel collectors, the parse/value/identity guards, the clocks and the fix
  round's stat mapping. All killed, each restore SHA-256-verified; a patch that does not
  compile is reported as `NOT-BUILT` instead of counted as a kill, and a patch whose stored
  fragment no longer matches the source is `NOT APPLIED` rather than a survivor.
- **Backlog** grows from `HOB-13` to `HOB-26`: the three luna findings as fixed entries, the
  kernel's own value/quality types and their consequences, `st_dev` versus a `statx` mount
  id, the missing `/sys` topology source, the fixture-only reader evidence, and (from the
  fix round) the `stat` field mapping, the reported-length read, the iocost overflow rule and
  the SP-2 rate-helper limit.

### Fixed

- **A block shape is refused under any other frame type** (`not-a-block`, `HOB-14`).
  `decode_block` read the directory and bodies of whatever frame it was handed, so a `REQ`,
  `DICT` or `END` frame carrying block sections decoded as a block; `encode_block` had the
  same hole on the write side. Both now refuse, the Python decoder refuses with the same
  kind, and the `block-as-req` fixture pins it.
- **The canonical section order is enforced on decode** (`section-order`, `HOB-15`). The
  encoder checked it and the decoder did not, so a reordered directory decoded and then
  re-encoded to different bytes. `check_canonical_order` now runs before any body is read, a
  `direction`-free `canonical_rank` table is shared with the encoder, and the
  `section-order` fixture moves entries and bodies together.
- **A truncated section directory is a `WireError`, not a `struct.error`** (`HOB-16`). The
  Python decoder unpacked each entry after checking only the count, so a frame declaring
  more sections than it carried raised `struct.error`. The read is now bounded with context
  `block directory` and `need`/`have`; the `truncated-directory` fixture pins it and a
  Python test asserts the refusal for declared counts 1..4.
- **A `/proc/<pid>/stat` field is named by its proc(5) number, not by a hand-written index**
  (`HOB-23`). `parse_stat` read `minflt` from field 12 (which is `majflt`) and `majflt` from
  field 13 (`cmajflt`), and the unit-test helper, the committed fixture and the SP-2
  assertions carried the same wrong table, so the tests pinned the defect. The reader now
  declares field numbers 10/12/14/15/20/22/24/42 and derives every index through one
  `STAT_FIELD_OFFSET`, children's faults (11/13) are deliberately unread, the fixture and
  helper are generated from field numbers, and a new test gives field `n` the value `n` so
  every assertion proves its own field.
- **A read is bounded by the bytes it actually reads** (`HOB-24`). `RealFs::read` refused a
  file by its *reported* length (a sysfs attribute reports one page whatever its size) and
  computed `max_bytes + 1` unsaturating, so `usize::MAX` (“no bound”) wrapped the limit to 0
  and returned an empty file. It now applies the bound to the bytes read and saturates the
  `+ 1`.
- **An overflowing iocost sum is unreadable, not clamped** (`HOB-25`). `io.stat`'s counter
  sums used `checked_add` while its iocost sums used `saturating_add`, publishing
  `u64::MAX` as a measured cost. Both refuse now.
- **An unknown device topology is a state, not a bottom device** (`HOB-20`). The sampler
  treated an unclassified device as bottom
  (`collect.rs::is_bottom`, `last.get(dev).copied().unwrap_or(true)`), so a failed `/sys`
  read summed a stacked device's counters into the cgroup aggregate. `cgroup::TopologySource`
  makes the answer explicit and an `Unknown` device makes every `io.*` aggregate
  `unknown-topology` with no values at all.
- **An unparsable field no longer becomes a zero or a vanished metric.** A `cpu.stat`,
  `memory.stat`, `memory.events`, PSI, `statm` or `status` field that does not parse is
  published under its own name with the `unreadable` code; one bad `io.stat` counter makes
  the whole sum unavailable (a partial total would be a wrong number that looks right); a
  `max` limit is a `unsupported` state with the kernel's own text kept, not `-1`.

### Changed

- **`tools/verify-crate-cache.py`: the image lock identity is the registry-set digest.** One
  canonicalisation function (the lock `version`, then one sorted line per package that has a
  `source`: `name version checksum`, plus the source text when it is not crates.io) replaces
  the whole-file sha256, so a path dependency between workspace crates (which only rewrites
  workspace members' `dependencies` arrays) no longer needs an image rebuild; a changed,
  added or removed registry/git package, checksum, source or lock version still does, and
  non-crates.io sources are still refused. New mode `--print-registry-digest --lock PATH`;
  the wrapper flag `--baked-lock-sha256` became `--baked-registry-sha256`. The Rust lanes
  run on the image built from this source (`tester-unified-rust:rs-20261118`, named by
  `run-gate.root.toml`); HOB-3/17/27/39 stay OPEN until their refactors land.
- `docs/HAND-MUTANTS-M1B.md` and `docs/hand-mutants/m1b-mutants.py`: twenty-six patches
  became thirty-one (the fix round adds the `stat` mapping's three patches, the iocost
  overflow and the unbounded read).
- `coverage-floors.toml`: `crates/kernel` raised from the M0 bootstrap 90%/85% to 92% line /
  93% region after its own tests reached 92.19% line / 93.50% region. No floor was lowered
  and no code is excluded from coverage. The fix round adds tests without changing the
  floor: a raised floor is re-measured, never lowered to fit.
- `coverage-floors.toml`: `crates/store` raised from the M0 bootstrap 90%/85% to 94% line /
  93% region after its own tests reached 94.87% line / 93.90% region (108 unit tests plus the
  segment-fixture and quality-table integration tests). Five packages carry the bootstrap
  floor now, because the remaining crates are still the compilable scaffold.
- `docs/CONSUMERS.md` gains a worked `Store` adoption section (configure, open, submit,
  `write_pending`, `evict`, `seal_all`, `range`) with the refusal names a caller meets, and
  `docs/DESIGN-GUIDE.md` gains the five decisions behind the `store`'s shape (one write
  module, four bounds with a typed answer each, corpus-bound payload kinds, whole-segment
  eviction oldest-first with a sequence water mark, and a torn tail as a state). `README.md`
  describes the crate and points at the format document.
- `docs/SEGMENT-FORMAT.md` is the new normative document for the byte layout; both
  implementations are written from it rather than from each other.
- The `proto` refusal vocabulary grows from 40 to 42 names (`not-a-block`, `section-order`);
  the count test, the display test, the fixture comparison in both languages and the crate
  docs were updated together. `fixtures/wire` grows from 23 to 26 cases (7 valid, 19 refusals).

## [M1]

### Added

- **`model` crate (M1):** incarnation identity (`BootId`, `Epoch`, `CgroupKey` keyed by
  `(mount id, inode)`, `ProcessKey`, `IncarnationRegistry` with two-absent-scan retirement
  and rename-preserving relabel), the closed eight-code quality vocabulary, good/bad-quality
  values (`Sample::missing` refuses `Quality::Ok`), the metric registry with
  unit/kind/scope/source/aggregation (aggregation derived from kind), and counter
  classification plus rate derivation over the actual monotonic interval (`dt = 0`,
  `dt < 0`, reset, missing and wrong-type outcomes as typed refusals).
- **`proto` crate (M1):** the wire codec — frame header, section directory, fixed-width
  typed little-endian columns (raw `u64` counters and a mandatory `u8` quality per value),
  live rows, history buckets, and bounded per-segment dictionaries with generation
  retirement. Every decode failure is one typed `ProtoError`; nothing panics, nothing
  returns a partial block, and unknown or future section versions are refused.
- **Shared golden fixtures:** `fixtures/wire/` (26 cases: u64 boundaries, `-0.0`/NaN
  placeholder, Unicode dictionary, every quality code, empty selection, unknown optional
  section, and nineteen refusal cases) and `fixtures/rates/rates.json` (18 hand-computed
  classifier and rate cases). Bind the Rust tests and an independent stdlib-only Python
  reference codec (`python/reference/`, `python/tests/`) to one contract.
- **SP-4 measurement** (`crates/proto/examples/sp4_wire_size.rs`, deterministic,
  criterion-free) with published numbers in `docs/SP-4-WIRE-SIZES.md`: at 100/1,000
  cgroups, 82.7/80.2 B per row for the column codec against the sampler TLV's 50.1/50.9 B
  (per-tick deltas) and 62.1/62.9 B (raw counters). Confirms decision D4.
- **`KNOWN_ISSUES_TODO_BACKLOG.md`** with the first six `HOB-` entries (counter wrap
  policy, unmeasured CPU/allocations, the duplicated-vocabulary consequence of the locked
  image, the missing registered `conformance` lane, history min/max/mean, and the unused
  `DICT` frame type).
- **Hand-mutation record** `docs/HAND-MUTANTS-M1.md`: twenty-one mutations across the
  classifier boundaries and codec bounds, all killed in the lane image, each restored and
  SHA-256-verified; the two first-pass survivors became tests.
- **Docs:** `README.md`, `docs/DESIGN-GUIDE.md` and `docs/CONSUMERS.md` rewritten for the
  functional crates (contracts, rejected alternatives, paste-ready examples).

### Fixed

- **Dictionary decode no longer de-duplicates the wire list** (`duplicate-dictionary-entry`).
  `intern` merges a repeated identity (correct for a live table, wrong on the wire), so a
  body repeating an incarnation, metric name, label or free text came back with fewer
  entries and every later index shifted. The decoder now refuses when the entry it interned
  is not at the position the sender wrote; the Python reference decoder refuses the same
  input with the same kind name, and `duplicate-dictionary-entry` is a committed fixture.
- **A metric aggregation mask must equal the mask its kind derives**
  (`dictionary-entry-mask`). Previously only extra bits were refused, so a strict subset
  decoded and was silently widened on re-encode. Both languages now refuse a subset or an
  extra bit, pinned by the `bad-metric-mask` fixture.
- **Dictionary references are checked for kind, not only for range.** A row must name an
  incarnation (`row-reference-not-entity`), a column a metric
  (`column-reference-not-metric`), and a column's declared kind must agree with the
  dictionary's metric facts (`column-kind-mismatch`); fixtures pin all three in both
  languages.
- **Values without an address are refused** (`no-rows-or-time`): a non-zero row count
  requires a rows or a time section, on the encoder and the decoder side. Rows and buckets
  are now exclusive **by presence**, so a block carrying both sections is refused even
  when both are empty (`n_rows == 0`), which the count-based check missed.
- `Column::sample` computes its reported need with `checked_add` (a caller-supplied
  `usize::MAX` row was a debug-build overflow), and `decode_block` takes the directory slice
  with `.get(..)` instead of an index.
- The refusal vocabulary grows from 34 to 40 names; the count test, the display test, the
  fixture comparison in both languages and the crate docs were updated together.
- `Dictionary::encode_with` writes an exact entry list (tests and fixtures need to express
  wire lists a live table would never build); `Dictionary::encode` is unchanged.
- Fix-round hand-mutation campaign stored as a replayable script
  (`docs/hand-mutants/fix-round-mutants.py`, 16 patches, all killed) and the backlog grew
  to `HOB-13`.

### Changed

- `coverage-floors.toml`: `crates/model` raised to 97% line / 96% region and
  `crates/proto` to 98% line / 96% region (measured 98.06%/97.90% and 99.43%/97.69%).
  No floor was lowered and no code is excluded from coverage.

## [M0]

### Added

- Added the minimal hostobs Cargo workspace skeleton for the planned sampler crate split.
- Added offline Cargo settings and a lock-bound launcher that checks the baked crate cache before invoking Cargo with `--locked`.
- Added zero-retry nextest configuration, cargo-deny policy, source lint tooling, and per-crate coverage-floor checks at 90% line and 85% region.
- Added the `lint` and `selftest` Run-Gate lanes using the `tester-unified-rust` image; both run without network access.
