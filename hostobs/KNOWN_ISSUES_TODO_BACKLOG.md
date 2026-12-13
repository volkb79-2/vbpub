# hostobs — known issues, TODO, and backlog

IDs are `HOB-<n>`, allocated sequentially in this file; no other allocator exists.
Uniqueness was checked against `origin/main` and every worktree in this repository
before the first entry was filed (the only other `HOB-` spellings are the
`HOB-WS`/`HOB-FRONT`/`HOB-LEVELS` work-package names in
`docs/design/telemetry-platform/DESIGN-v2-2026-11-07.md`, which carry no number).

Normative behavior lives in [`docs/design/hostobs/PLAN-v4-2026-11-08.md`](../docs/design/hostobs/PLAN-v4-2026-11-08.md).
An entry is a `## HOB-<n> — <title>` heading followed by `**Where:**`, the evidence, an optional
`**Impact.**` paragraph, `**Exit criteria.**` and `Source:`.
Only OPEN items are kept here. FIXED and CLOSED items live in
[`archive/2026-Q4.md`](archive/2026-Q4.md); the archive keeps one line for each and git history
holds the full bodies.

## Status

| ID | Summary | Severity | Status |
|---|---|---|---|
| HOB-1 | Counter wrap is never inferred: every backwards raw counter is a reset | Minor | OPEN (by design, awaiting a declared-width policy) |
| HOB-2 | SP-4 measured bytes only: encode/decode CPU, allocations and maintenance cost unmeasured | Minor | OPEN |
| HOB-3 | `model` and `proto` duplicate the quality/metric vocabularies because the locked image cannot take the path dependency; a shared fixture, not a shared type, binds them | Major | OPEN (closed by HOB-64) |
| HOB-5 | Section version 1 has no history min/max/mean columns; `TIME` carries one value per bucket plus the aggregation code | Minor | OPEN (decided: WIRE.md §3.6/§4.9 D-W10, no layout change; lands with P5b `series_batch`) |
| HOB-7 | `IncarnationRegistry` grows without bound and `end_round` is O(all ids ever minted) | Major | OPEN (before the live sampler; HOB-63) |
| HOB-9 | `derive_rate` carries no boot/epoch/incarnation context, so "no rate across a boundary" is a caller contract only | Major | OPEN (store package) |
| HOB-10 | The metric code tables (`unit`, `scope`, `source`, `aggregation`, kind mask) are duplicated in `model` and `proto` and only the quality table is fixture-bound | Major | OPEN (closed by HOB-64) |
| HOB-11 | SP-4's sampler arm is a reproduction with synthetic delta magnitudes, and the example never runs in a lane, so its numbers can drift unnoticed | Minor | OPEN |
| HOB-12 | Rust R2 is still `cargo-mutants`-less: hand mutants are the substitute, and only the fix round's patches are replayable | Minor | OPEN (R-3b) |
| HOB-13 | Small code-hygiene items found at review (indexing, `row + 1`, relabel validation, error names, `O(n×m)` retirement scan, `Unit::Ratio` for load average) | Minor | PARTLY FIXED, rest OPEN |
| HOB-17 | `kernel` carries its own `Reading`/`QualityCode` because a path dependency to `model` rewrites the locked `Cargo.lock`; a shared fixture, not a type, binds them | Major | OPEN (closed by HOB-64) |
| HOB-18 | Cgroup identity uses `st_dev` rather than `statx`'s mount id, and `starttime` ticks need a caller-supplied `CLK_TCK` | Minor | OPEN (deliberate; see the entry) |
| HOB-19 | No package converts `kernel::Reading` into `model::Sample`, so that boundary has no test | Minor | OPEN (HOB-63 sampler package) |
| HOB-21 | `kernel`'s `TopologySource` has no `/sys/dev/block/<dev>/slaves` implementation; the caller supplies one | Minor | OPEN (probe package) |
| HOB-22 | The kernel readers are exercised against fixture trees only: no lane runs them against a live host, and the sampler's worker-pool scheduling is not ported | Minor | OPEN (deliberate) |
| HOB-26 | The SP-2 rate arithmetic is a test-local helper, not `model::derive_rate`, because the crates cannot depend on each other | Minor | OPEN (closed by HOB-64) |
| HOB-27 | `store` cannot depend on `proto`/`model`: a path or dev dependency rewrites the locked `Cargo.lock`, so the crate re-implements four frame-header checks and carries its own quality table | Major | OPEN (closed by HOB-64) |
| HOB-28 | A segment's records are found by scanning every record body, not from a footer index; a range query re-reads each candidate file from the start | Minor | OPEN (folded into the HOB-62 history read-view design) |
| HOB-29 | The `require_tmpfs` check reads `/proc/self/mounts` and matches path prefixes; it does not ask `statfs` what filesystem the directory is actually on | Major | OPEN |
| HOB-30 | No session spools: a crashed probe's rate/span continuation (`§C.4`'s spool) has no store at all | Major | OPEN (out of this package's scope) |
| HOB-31 | `StoreDir`'s symlink refusal is a `symlink_metadata` check followed by a separately-named open, so a swap between the two is not prevented (`O_NOFOLLOW`/`openat` need `unsafe` or a dependency) | Minor | OPEN (needs the `HOB-27` refactor or an `unsafe` decision) |
| HOB-32 | No fault injection: a partial `write`, a failed `fsync` or `ENOSPC` mid-seal is exercised only as the typed `no-space` mapping, not as a real short write | Minor | OPEN |
| HOB-33 | The single writer is a design property (one `Store` owns the queue), not something a test can observe: no lane starts two writers on one directory | Minor | OPEN (daemon package) |
| HOB-34 | Retirement only knows the incarnations this store's own segments name, so a consumer holding an incarnation outside the store (a spool, a reply in flight) cannot prevent `retire` from freeing it | Minor | OPEN (documented limit) |
| HOB-35 | The events ring is RAM-only: its displacement is counted but not persisted, so a consumer that restarts knows how many events it lost, not which | Minor | OPEN |
| HOB-36 | Event issuer labels are caller-supplied, not validated incarnations | Minor | OPEN (probe package) |
| HOB-37 | Connection-owned spans remain open after their issuer's cgroup incarnation disappears | Minor | OPEN (probe package) |
| HOB-38 | A full writer queue always drops the oldest job; there is no blocking or sample-shedding policy, which is a product choice to revisit with the probe's own loop | Minor | OPEN (probe package) |
| HOB-39 | A range answer is the stored payload bytes (a whole `proto` BLOCK) plus the record's time and incarnations, not decoded `model` values with quality codes: the join needs `proto`/`model`, which `HOB-27` forbids | Major | OPEN (folded into the HOB-62 history read-view design) |
| HOB-40 | No focus tier is configured by `plan_v4`; the tier machinery accepts one, but the plan does not yet say what a focus tier keeps | Minor | OPEN (plan decision) |
| HOB-41 | No golden fixture has a non-zero record pad, so the padding rule is pinned by unit tests on each side, not by a cross-language file | Minor | OPEN |
| HOB-45 | Rust R2 is registered as a hand-run changed-lines lane but has no hostobs-sized campaign yet; R3 remains unregistered | Major | OPEN (R2 K15; R3 R-4) |
| HOB-54 | The probe's serving loop does not exist yet; `FrameReader`, `ModeDetect`, `ConnTimers`, `StreamDicts`, `SendHub`, the envelope checks, the Rust client (`crates/client`) and the Python client (reader, decoder, `StreamDicts`, `rate()`, `conn.py`, `profiling.py`, `mark.py`) exist | Major | CLOSED (live slice shown on a VM 2026-11-24; see the entry) |
| HOB-59 | `Tier::append` and `Store::evict` drop the partial `Evicted` (counts and notes) when an eviction fails after a partial pass | Minor | OPEN |
| HOB-60 | `Store::notes` visibility is decided by name, not by directory, and the store's eviction-notes ring is redundant with the tiers' `scan.notes` through the public API | Minor | OPEN |
| HOB-61 | `json.rs` `skip_ws` / `string_end` `+=` to `*=` are pure infinite loops: suite-level TIMEOUT under `assay-r2` by nature (accepted known limit; expected 0 MISSED + 2 TIMEOUT) | Minor | OPEN (accepted; moot after HOB-68) |
| HOB-62 | P5b-3 supplies typed injected history/process serving over the existing socket driver, but there is no production store, `/proc`, cgroup-membership or provenance reader; P5c must also pin and bound snapshot label facts and immutable history views; M2 must not claim a live exit demo until those bounded sources exist | Major | OPEN (P5b-3 typed serving exists; P5c production source package required before M2 live-exit claim) |
| HOB-63 | M2 ordered consumer-first: P5-live slice before P5b-3 merges | Major | OPEN (live half closed by P-11; history half awaits P-17) |
| HOB-64 | Workspace unification (crate half of plan P4) | Major | OPEN (2026-11-24 Opus design review) |
| HOB-65 | No server-side pending requests | Major | OPEN (2026-11-24 Opus design review) |
| HOB-66 | Probe process/thread model undocumented | Major | OPEN (2026-11-24 Opus design review) |
| HOB-67 | Serving core in the wrong crates | Minor | OPEN (2026-11-24 Opus design review) |
| HOB-68 | Three hand-written JSON readers | Minor | OPEN (2026-11-24 Opus design review) |
| HOB-69 | FixedBackend call-tuple fakes | Minor | OPEN (2026-11-24 Opus design review) |
| HOB-70 | WIRE.md not protocol-only | Minor | OPEN (2026-11-24 Opus design review) |
| HOB-71 | Budget lattice above workload | Minor | OPEN (2026-11-24 Opus design review) |
| HOB-72 | JSON mode only at observer/control | Minor | OPEN (2026-11-24 Opus design review) |
| HOB-73 | Hub fixtures over-layered | Minor | OPEN (2026-11-24 Opus design review) |
| HOB-74 | The sampler walk still lists every cgroup past the row cap | Minor | OPEN (P-hostobs-10 review) |
| HOB-75 | Incarnation ids churn for rows at the row-cap boundary | Minor | OPEN (P-hostobs-10 review) |
| HOB-76 | The sampler reads cgroup and host files whose facts are never published | Minor | OPEN (P-hostobs-10 review) |
| HOB-77 | `hello.epoch` exceeds 2^53 after about 104 days of uptime | Minor | OPEN (P-hostobs-10 review) |
| HOB-78 | A missing or unreadable `cgroup_root` looks like an empty tree | Major | OPEN (P-hostobs-09 start-up check) |
| HOB-79 | A metric's value type is derived from its name, not carried by the registry | Minor | OPEN (P-hostobs-10 review) |
| HOB-80 | Registered metrics without a producer have no explicit unsupported state | Minor | CLOSED by HOB-129 (2026-12-12): the nine have a producer or are un-declared; `derived.cpu_pct` has no column by WIRE §4.7's own rule |
| HOB-81 | The reverse-index rebuild holds memory at the configured bound, not the live set | Minor | OPEN (P-hostobs-10 review) |
| HOB-82 | Cgroups with non-UTF-8 names can never be published | Minor | OPEN (P-hostobs-10 review) |
| HOB-83 | Sampler hygiene: skip double-count, `Tick::new` duplicate rows, shared test harness | Minor | OPEN (P-hostobs-10 review) |
| HOB-84 | `tools/dev` admission on v1001 refused P-hostobs-09's runs while neighbours loaded the host | Major | OPEN (P-hostobs-09 report; fix is platform-owned) |
| HOB-85 | `check-lints` misses `#[no_mangle]`, `#[export_name]` and `#[link_section]` in kernel sources and tests | Minor | OPEN (P-hostobs-09 review) |
| HOB-86 | Kernel coverage sits 0.36 points above its declared floor | Minor | OPEN (P-hostobs-09 report) |
| HOB-87 | The conformance lane prints a Python traceback when `cargo metadata` yields no JSON line | Minor | OPEN (P-hostobs-09 r2) |
| HOB-88 | The image-contract test checks `--locked`/`--offline` only on build and metadata lines | Minor | OPEN (P-hostobs-09 r2) |
| HOB-89 | The conformance lane's 10-minute budget was never measured on a complete cold run | Minor | OPEN (P-hostobs-09 r1/r2) |
| HOB-90 | rustix 1.1.6 `socket_peercred` has undefined behavior when the peer pid is invisible | Major | RESOLVED (M3 B1 raw `SO_PEERCRED` guard) |
| HOB-91 | `max_rows` up to 4,096 is accepted but the default `max_block_bytes` fits only about 1,200 rows | Minor | OPEN (P-hostobs-09 report) |
| HOB-92 | `SIGTERM` took its default action; a stopped probe wrote no inferred span ends | Major | CLOSED (S3 signalfd path finishes connections, writes inferred `abandoned` ends and exits 0) |
| HOB-93 | P-hostobs-09 residual doc and test nits | Minor | OPEN (P-hostobs-09 r2) |
| HOB-94 | `current` before the first tick answers `internal`, but WIRE §4.7's live-block rule names `unavailable` | Major | OPEN (P-hostobs-11(a) r1 candidate 3) |
| HOB-95 | The `selftest` lane never builds or runs the example tests | Minor | OPEN (P-hostobs-11(a) r1/r2) |
| HOB-96 | The `conformance` lane never exercises the live demo | Minor | OPEN (P-hostobs-11(a) r1/r2) |
| HOB-97 | `watch`'s hello-derived interval default loses its reason and can refuse a legal hello | Minor | OPEN (P-hostobs-11(a) r2) |
| HOB-98 | P-hostobs-11/P-12 residual doc, lane-comment and coverage-header nits | Minor | PARTLY FIXED, rest OPEN ((e) closed by the P-11(b) follow-ups; (a)-(d) open) |
| HOB-99 | The probe's self-overhead was unmeasured on native hardware with a release build | Major | PARTLY MEASURED (native release figure in a container, 2026-12-10, 1 entity); host own-cgroup variant OPEN |
| HOB-100 | The next VM run must check the tightened verdict rules, the full model table, a reboot, a non-root operator member and the cgroup controller files | Minor | CLOSED (2026-12-12, two runs): `assess()` judge, second boot, non-root operator, `/` controllers (second run), then criterion 2 (53 dense columns × 60 ticks) and criterion 5's per-cgroup capture in the third run (HOB-131) |
| HOB-101 | `watch` prints the client's own loop count in its `closed` line, not the server's END `blocks`/`dropped` | Minor | OPEN (P-11(b) final review F6) |
| HOB-102 | Freeze state is not a sampled metric | Major | FIXED in tree (M3 B8); live frozen-scope evidence open |
| HOB-103 | Effective CPU time needs server-side M5 window verbs and event attribution | Major | OPEN (M5 window/1) |
| HOB-104 | CPU model and benchmark records are outside the current hostobs metric model | Major | OPEN (M6 host/1) |
| HOB-105 | Containerized assay has no launcher handoff for the host cgroup key | Major | OPEN (core launcher) |
| HOB-106 | Event issuer cgroup attribution is not verified against a sampled cgroup | Major | OPEN (consumer policy and verified peer binding) |
| HOB-107 | Inferred span ends lose the initiating event's event/1 fields | Minor | RESOLVED (M3 B5) |
| HOB-108 | Build the writer thread when measured seal stalls exceed one tick interval in practice | Major | OPEN (M3 B5 decision) |
| HOB-109 | `SpanTable` has no production caller after M3 B5 | Minor | CLOSED (S3 removal) |
| HOB-126 | The `resource-limits` resolver blocks the single serve turn for up to 2 s with no meter, so one client's retry loop slips every other client's reply and subscription tick | Minor | CLOSED (2026-12-12): one resolution per published tick per unit name while the tick's cache keeps the name (refusals kept too), slice facts still per request — `one_tick_resolves_a_unit_once_however_many_requests_name_it`, `a_refusal_is_kept_for_the_same_tick_so_a_retry_loop_cannot_multiply_the_resolver`, `the_second_request_does_not_reach_the_resolver_and_reads_fresh_slice_facts` and `the_tick_cache_is_capped_and_never_evicts_an_answer_it_served`; the churn residual remains — N distinct names still run N bounded resolutions on the serve turn with no meter, and a resolution (refusal or stale `control_group`) answers for the rest of the tick for names the cap keeps, up to 60 s — the cache bounds the map at `MAX_CACHED_UNITS` (128) rather than the work, and the per-uid credit that would meter the churn is HOB-133 |
| HOB-127 | A reply carrying a code outside `ERROR_CODES` has no witness in either client: WIRE §9.1/§10's client MUST (raw text, never a protocol error) is stated and unexercised | Minor | CLOSED (2026-12-12): `a_code_outside_the_known_list_is_carried_as_raw_text_and_keeps_the_connection` in the Rust scripted-transport tests (`crates/client/tests/client_scripted.rs`) and the Python fake-probe tests (`python/tests/test_client_conn.py`) |
| HOB-129 | Nine registered model metrics are never served: the model table and the sampler's `METRIC_MAPPINGS` disagree | Minor | CLOSED (2026-12-12): the drift test compares both directions, the eight names get columns and `probe.resets` is un-declared; a guest answered all eight (HOB-131), `cpu.busy_pct` `ok`, `ksm.*` `ok = 0`, `zswap.*` `unsupported`, `memevl.oom_kill` `absent` |
| HOB-128 | One generated source of truth for the wire error-code list; `Code::ALL`, `ERROR_CODES`, the Python fixture and WIRE §10 agree only through pairwise text pins | Minor | CLOSED (2026-12-12): one registry `fixtures/registry/error-codes.json` with one comparison per copy (`the_enum_list_is_the_registry_in_order`, `the_wire_spellings_are_the_registry_in_order`, `the_fixed_messages_are_the_registrys`, `the_clients_closed_list_is_the_registry_in_order`, `test_the_python_fixture_is_the_registrys_list`, `test_the_wire_list_is_the_registry_in_order`, `test_the_detail_keys_are_the_registrys`), each naming the copy and the code; the pairwise pins are gone and `Code::ALL`/`ERROR_CODES` are slices (no `28` literal) |
| HOB-130 | `assay-r1` refused with `ERROR/BAD_LANE_CONFIG` at every head from M5b on: `crates/act/src/command.rs` was a judged target outside every `source_roots` entry | Major | CLOSED (2026-12-12): `crates/act/src` is declared in both lanes, and `assay-r1` rendered a real R1 verdict at `08660e7d9` — PASS, 70 considered, 48320/49776 = 97.07 % (`artifacts/release-program-20261027/logs/rgw-assay-r1-20261212T113211-v1001.verdict-1.json`) |
| HOB-131 | No host had answered the eight metric readers HOB-129 added; HOB-100's criterion 2 (45 columns for 54 requested names) and criterion 5's per-cgroup half were open | Major | CLOSED (2026-12-12 third VM run): 60 ticks of 53 dense columns, all eight readers answered on a guest, 7 named + 36 enumerated cgroup captures, `resource-limits` unchanged, `ASSESS PASS` (`.controller-state/sessions/vbpub-hostobs-20261128T213401Z-3581770/evidence/hob131-vm-20261212/REPORT.md`) |
| HOB-132 | Two host answers whose **values** are still only unit-tested: the `zswap` value path (needs a guest with zswap and a swap device) and `cpu.max`'s readable quota/period branch (needs a real `CPUQuota=` unit) | Minor | HALF CLOSED (2026-12-13): the `cpu.max` branch is measured on two hosts — v1001 `300000 100000`, r1002 `400000 100000`, each equal to the kernel's own `cpu.max`; the `zswap` half stays OPEN |
| HOB-138 | Host-fact freshness is `CLOCK_MONOTONIC`, which stops while the host is suspended, so a suspended laptop/VM resumes with records that are arbitrarily old while the map still calls them fresh | Minor | CLOSED (2026-12-13): stated in WIRE beside `facts-cold`/`facts-stale` and reasoned in DESIGN-GUIDE — monotonic is the right default (a wall-clock jump must neither age nor refresh), and a consumer needing wall-clock honesty compares the answer's identifiers, not the window (`3dcf351eb`) |
| HOB-137 | `assay.toml`'s `assay-r1` comment quotes `15100 / 15723` executable lines (96.04 %) as the measured coverage, while the only green receipt says `48320 / 49776` (97.07 %) at `08660e7d9` — the lane's own document does not describe the lane's own measurement | Minor | CLOSED (2026-12-13): the comment quotes the measured 50,600/52,138 = 97.0501 % **and names the receipt it came from** (head `37257baae`, lane log + verdict); the per-crate list is deleted rather than refreshed because it needs `cov-summary.json`, which does not outlive the gate (`1e8c681b1`) |
| HOB-136 | The coverage floors measure a denominator where **46 % of the judged lines are inline `#[cfg(test)]` test code** (serve 55.6 %), so "serve line coverage 98 %" is not a statement about product code | Minor | CLOSED (2026-12-13): stated as a limitation in DESIGN-GUIDE and `coverage-floors.toml`'s header (`fc7fe4438`); floors untouched, a product-only measure recorded as a separate decision instead of invented |
| HOB-135 | `snapshot_at`, `series_batch` and `procs` are advertised in `hello.verbs` at observe and operator but cannot be served without a history tier or a process source; a probe without them answers `budget {"pool":"rows"|"procs"}` — "you asked for too much" for a permanent "this source does not exist" | Minor | CLOSED (2026-12-13): `hello.verbs` is derived from one `serves(verb, level, caps)` decision and the two-host receipt shows `unknown-verb` at the level that serves a history verb, `forbidden` at the level that does not; the running-synthesised-slice residue it also touched is HOB-139 |
| HOB-134 | A slice name that does not exist answers `unit-not-loaded` ("not loaded from an authored fragment root"), because systemd reports `LoadState=loaded` with an empty `FragmentPath` for implicitly synthesised slices; "systemd does not resolve the name" is unreachable for the whole `.slice` family | Minor | CLOSED (2026-12-13): the rule keys on the fragment path and the two-host receipt is re-run — `unit-unresolvable` on v1001 and r1002 for a never-asked ghost slice and for `no-such-unit.slice`; the *running* synthesised slice it also matches is HOB-139 |
| HOB-139 | A **running** synthesised slice (`system.slice`, `init.scope`: `LoadState=loaded`, `ActiveState=active`, empty `FragmentPath`, non-empty `ControlGroup`) answers `unit-unresolvable` — "systemd does not resolve the named unit" — although systemd resolved it and it holds children; the rule that fixed HOB-134's inactive case over-extends to the active one | Major | CLOSED (2026-12-13): rule 1 splits on the cgroup (`7e07d2ea8`), fixture witnesses for both states (`51f3f278d`), and the two-host before/after receipt (`evidence/p3fix-native-20261213/`) shows the four running slices answering `unit-not-loaded` with the ghost slice unchanged |
| HOB-133 | The `resource-limits` per-turn work has no meter: N distinct unit names from one uid still run N `RESOLVE_DEADLINE`-bounded `systemctl show` children on the serve turn, holding every other client's reply for up to 2 s each; the per-tick cache bounds memory, not work | Minor | OPEN, SUPERSEDED IN DIRECTION (2026-12-13 review decision B): the per-uid credit is NOT the fix; one bounded acquisition worker off the serve turn retires the per-turn work itself. Close it when that package merges |

---

## HOB-26 — SP-2's rate arithmetic is a test-local helper

**Where:** `crates/kernel/tests/sp2_evidence.rs` (`rate`), `docs/DESIGN-GUIDE.md`.

The SP-2 tests compute a rate as `delta / (mono_ns / 1e9)` in a local helper. They cannot call
`model::derive_rate`: `kernel` has no dependency on `model` (the `HOB-17` refactor is pending; the registry-set image
now tolerates the lock edit a path dependency causes). So SP-2's
identity and clock claims are evidenced against the kernel's own types and hand-computed
arithmetic, while `model`'s classifier keeps its own `fixtures/rates/rates.json` cases; the two
sides are not joined by a test. The limit is stated in the SP-2 record rather than papered over.

**Exit criteria.** A package that owns both crates (the probe, or a reborn image with a new lock)
derives a rate from a `kernel::Reading` pair through `model::derive_rate` and asserts that the
hand-computed SP-2 values agree with it.

---

## HOB-17 — `kernel` carries its own value and quality types

**Where:** `crates/kernel/src/{value,quality}.rs`; `crates/kernel/Cargo.toml`.

Plan v4 §A.3 says the collectors produce `model` values. A path dependency
`hostobs-model = { path = "../model" }` — even as a *dev*-dependency — makes Cargo rewrite
`Cargo.lock` (the kernel package gains a `dependencies` entry), and the Rust lane image bakes the
whole-lock digest (`/usr/local/share/hostobs-Cargo.lock.sha256`, the identity of an image built
before the registry-set identity), so `cargo --locked` then fails with
"cannot update the lock file". Hand-editing the lock is forbidden, and an image built before the
registry-set identity needs a rebuild. Measured in this package in a throwaway container: adding the dev-dependency rewrote the
lock; removing it restored the digest. The image source now bakes a registry-set digest instead
(`/usr/local/share/hostobs-Cargo.lock.registry-sha256`, which ignores workspace members); the Rust
lanes run on `tester-unified-rust:rs-20261118`, which carries it, so a workspace-only lock edit needs
no rebuild. An image built before the registry-set identity still has the failure described above.

The crate is therefore dependency-free and carries a three-variant `Value` and a `QualityCode`
newtype. They are not parallel vocabularies by accident: `crates/kernel/tests/quality_table.rs`
asserts the table byte-for-byte against `fixtures/wire/quality.json`, the same fixture `model`,
`proto` and the Python decoder assert, so a renumbering fails in four places.

**Exit criteria.** The lanes already run on the registry-set-identity image, which carries a new lock (a workspace-only lock edit needs no rebuild); remaining: make `kernel` depend on
`model`, delete `crates/kernel/src/{value,quality}.rs`, convert `Reading` into `model::Sample` at
that boundary, and delete the local table assertion (the shared fixture stays).

## HOB-18 — `st_dev` where the plan says mount id, and a caller-supplied tick rate

**Where:** `crates/kernel/src/identity.rs` (`CgroupIdentity`, `ClockTicks`).

Plan v4 §C.1 keys a cgroup `(mount id, cgroup inode)`. `stx_mnt_id` is only reachable through
`statx`, i.e. a syscall, which without `unsafe` this crate cannot make (and `#![forbid(unsafe_code)]`
is in force). `Meta` therefore carries `st_dev`, the filesystem instance's id. For cgroupfs that
keeps the rule's purpose: a device id does not change while a cgroup lives, and it separates an inode
number reused on another filesystem. The residual difference is two *separate mounts* of the same
filesystem instance sharing `st_dev`; that matters only when two cgroupfs mounts are visible to one
probe at once, which no consumer does today.

`CLK_TCK` (`sysconf(_SC_CLK_TCK)`, normally 100) is the other host fact this crate does not invent:
`ClockTicks` carries it, the caller supplies it, and `ClockTicks::unknown()` makes every tick-to-ns
conversion a stated absence instead of a guess at 100.

**Exit criteria.** Either a `statx` wrapper confined to one small module under the plan's `unsafe`
allowlist (with the use-case that needs it: two cgroup mounts), or a package that supplies both
inputs from `/proc/self/mountinfo` and a read `CLK_TCK`, with a test that the mismatched-mount case is
distinguished.

## HOB-19 — No package converts a kernel `Reading` into a model `Sample`

**Where:** `crates/kernel/src/value.rs`, `crates/model/src/value.rs`.

The two types are structurally equivalent (a three-variant value plus a closed quality code) and no
code joins them yet: `bins/probe` is still the M0 scaffold. The conversion is therefore untested
rather than wrong, and HOB-17 records why a test cannot simply depend on both crate types today.

**Exit criteria.** The probe (or any package) performs the conversion, with a test asserting every
`Value` variant and every quality code round-trips, including that a `missing` reading never becomes
a measured `Sample`.

## HOB-21 — No `/sys` topology source

**Where:** `crates/kernel/src/cgroup.rs` (`TopologySource`, `UnknownTopology`, `FixedTopology`).

The trait is the seam, not the implementation: `UnknownTopology` and `FixedTopology` exist for tests
and for a caller without `/sys` access, and no reader in this crate reads
`/sys/dev/block/<dev>/slaves`. Until one does, every production `io.*` aggregate is
`unknown-topology` — an honest state, and the reason the fix in HOB-20 (archived) cannot silently
regress.

**Exit criteria.** A `SysTopology` implementation that reads `slaves` (and `/sys/dev/block/<dev>/`
attributes for the device's own kind), with a fixture `/sys` tree and a test that a dm device and its
underlying disk are counted once.

## HOB-22 — The readers are exercised against fixture trees only

**Where:** `crates/kernel/tests/fixtures/` (cgroupfs and proc), `crates/kernel/src/cmdline.rs`.

Every reader runs against committed fixture trees, which is what makes the suite host-independent
(and is the rule this estate requires). What no lane does is run them against a **live** host, so a
kernel that formats a file differently from the fixture would be found only by a consumer. Plan §F.3
and SP-3 want a live acceptance probe with declared bounds; that is the probe package's job.

The sampler's scheduling around `/proc/<pid>/cmdline` (a three-worker pool, a 64-slot queue, one read
in flight per pid, a 2 s deadline) is deliberately **not** ported: `kernel` owns no threads, and a
caller that wants that shape implements it. The privacy contract *is* ported
(`cut_to_word` + `redact`, with the sampler's own test cases), so the part that can leak a password
is the part that came across.

---

## HOB-7 — The incarnation registry grows without bound

**Where:** `crates/model/src/identity.rs` (`IncarnationRegistry`).

`entries` is a `Vec<Option<Entry>>` indexed by id so `snapshot`/`is_active` are O(1), but a
retired slot stays as `None` for the life of the process and `end_round` walks every slot
ever created. Ids are never reused, which is the correctness property; the cost is size and
time. At the plan's 10 cgroup churn per second that is roughly 860k slots per day, and
`end_round` is O(all ids ever minted) once per scan round. Plan §A.4/SP-3 requires a bound
on every structure that grows with churn.

**Fix shape.** Key live entries by id in a `BTreeMap<Incarnation, Entry>` (or a `HashMap`
plus a dense "active id" list for iteration) so retirement actually frees the slot, and keep
a compact reverse index for `incarnation_of`. `end_round` then walks live entries only. The
observable behaviour must not change: ids stay monotonic, a retired key re-minted gets a
fresh id, two absent rounds retire, double `end_round` is a no-op — all covered by existing
tests.

## HOB-9 — `derive_rate` has no boot/epoch/incarnation context

**Where:** `crates/model/src/rate.rs`.

Plan §C says no rate may cross a reset, a boot, an epoch change or an incarnation change.
Inside `derive_rate` the two readings are bare `(Sample, MonoTime)` pairs, so that rule is
the *caller's* contract: the function cannot see a boot id, an epoch or an `inc`. A caller
that pairs readings from two different incarnations gets a plausible, wrong rate.

Related and worth stating together: a sample stored with `Quality::Reset` keeps its raw
bytes, but `Sample::value()` returns `None` for it, so "the current reading is the new
baseline" only works if the caller keeps that reading as an `Ok` sample.

**Fix shape.** A `Baseline { boot, epoch, inc, sample, at }` guard in the store/probe
package (the next package owns the segment), checked before `derive_rate` is called, so a
cross-boundary pair is refused rather than averaged. Document the caller contract in
`docs/DESIGN-GUIDE.md` until the guard exists.

## HOB-10 — The metric code tables are duplicated and only quality is fixture-bound

**Where:** `crates/model/src/metric.rs` (`Unit`, `Scope`, `Source`, `Aggregation`,
`Metric::aggregation_mask`) and `crates/proto/src/dict.rs` (the same closed sets as wire
codes).

The quality vocabulary is bound across the two crates (and the Python decoder) by
`fixtures/wire/quality.json`. The metric tables are not: a unit code added in `proto` and not
in `model` (or a renamed scope) drifts silently, caught only if the corresponding crate's
own tests happen to name the value. This is the same root cause as HOB-3 (no dependency edge
was possible under the old whole-lock image; the refactor is pending) but a different consequence: HOB-3 is about the quality
table, this is about every other code table.

**Fix shape.** A `fixtures/wire/metric-vocabulary.json` listing every `unit`/`scope`/
`source`/`aggregation` name and its wire code plus the per-kind mask, asserted by
`model`, `proto` and the Python decoder — the same three-way binding the quality fixture
already uses. Then a rename in one language is a red test in all three.

## HOB-11 — SP-4's baseline arm is a reproduction, and nothing runs the example

**Where:** `docs/SP-4-WIRE-SIZES.md`, `crates/proto/examples/sp4_wire_size.rs`.

Two caveats the document states, and one it should enforce:

- The sampler byte counts come from a faithful re-implementation of the sampler's varint
  encoding written inside the example, **not** from running the sampler. That is stated in
  the doc; it means the sampler arm is a reproduction, not a measurement of shipped code.
- The sampler's per-tick *delta* magnitudes are synthetic, so its varint size depends on
  invented values. The raw-counter line is the robust like-for-like comparison, and the D4
  verdict rests on that line. This is stated too.
- The example is compiled by `clippy` but **never executed in a lane**, so the published
  numbers can drift silently if either encoding changes.

**Fix shape.** Either a `selftest`-visible assertion on the deterministic column-side byte
counts at 100 and 1,000 cgroups (which is a pure function of the format), or a dedicated
step in a lane that runs the example and compares its output with a committed snapshot. The
CPU/allocation half stays in HOB-2.

## HOB-12 — Hand mutants are recorded as prose, not as replayable patches

**Where:** `docs/HAND-MUTANTS-M1.md`.

The M1 campaign (21 mutations, all killed) is recorded as a table of labels and verdicts
plus SHA-256 restore checks. That is honest evidence of *what* was done, but the exact
mutation text is not stored, so nothing can replay or re-verify it: a later reader has to
trust the prose, and a shifted line number makes a manual replay ambiguous. Rust R2
(`cargo-mutants`, R-3b) remains the real mechanism; this is its substitute until then.

**Progress in the fix round.** The fix round's 15 mutations (Rust and Python, both wiring
directions) are stored as a replayable script rather than prose — see
`docs/hand-mutants/fix-round-mutants.py` and the table in `docs/HAND-MUTANTS-M1.md`. The
M1 campaign's own patches are still prose; converting them is the remaining work.

## HOB-13 — Small code-hygiene items from review

**Status: partly fixed in the fix round.** Items and their state:

| Item | State |
|---|---|
| `&bytes[FRAME_HEADER_LEN..]` in `decode_block` (safe, but an index) | **FIXED** — replaced by `.get(..)` on the same call |
| `Column::sample` does `need: row + 1` (can overflow at `usize::MAX`) | **FIXED** — uses `checked_add` |
| `intern`'s relabel path skips `validate` | OPEN (the encoder still refuses an over-long label, so no bad bytes escape) |
| The relabel/duplicate refusal reused `ConflictingColumn { metric: index }` | **FIXED** — the wire path now has `DuplicateDictionaryEntry { index }`; the live-table relabel conflict keeps `ConflictingColumn` because it is a different condition |
| `retire_unreachable` does `reachable.contains` inside a loop (O(n×m)) | OPEN (bounded by 65,536 entries today) |
| `forbid(unsafe_code)` only via `[lints] workspace = true` | OPEN (belt-and-braces `#![forbid(unsafe_code)]` per crate) |
| `host.load1/5/15` declared with `Unit::Ratio` whose symbol is `%` | OPEN (a load average is not a percentage; needs a unit that says "count per core" without inventing one) |
| `sampler_baseline()` is a subset of the sampler's metrics | OPEN (M1 baseline; disk/procs/per-device lines are later packages) |
| `BootIdLength.len` counts bytes, not characters | OPEN (documented in the variant; the id is ASCII by definition) |
| `SampleRow.value` is a public field, so a placeholder can be read without `measured()` | OPEN (documented hazard; the golden fixture pins the absent case) |

---

## HOB-1 — Counter wrap is never inferred

**Where:** `crates/model/src/rate.rs` (`derive_rate`), crate docs decision 1.

**What.** A raw `u64` counter that decreased is classified `NoRate::CounterReset`
unconditionally. A genuine hardware/kernel wrap (for example a 32-bit device counter
crossing its maximum) is therefore reported as a reset: the current reading becomes the
baseline and no delta is produced.

**Why it is open rather than a bug.** Plan v4 §C.3 forbids invented readings. A wrap
cannot be distinguished from a reset without a *declared* counter width and a
plausibility bound (a decrease of at most `width - 1`, at most once per interval). Any
guess is a silently wrong rate, which is exactly what §C.3 and estate doctrine
("defaults and fallbacks are hazards") forbid. The classifier is the single place such a
policy would be added: one extra parameter per metric in the registry plus one branch
here, and the golden `fixtures/rates/rates.json` cases would grow a declared-width
section.

**Exit criteria.** A metric registry field (`counter_width`), a wrap branch with its own
`Quality`/`NoRate` outcome, fixture cases for "wrapped exactly once", "decreased by more
than the width", and "decreased twice in one interval", and a doc decision that replaces
crate docs decision 1.

## HOB-2 — SP-4 measured bytes only

**Where:** [`docs/SP-4-WIRE-SIZES.md`](docs/SP-4-WIRE-SIZES.md),
`crates/proto/examples/sp4_wire_size.rs`.

SP-4 settled **D4** (fixed-width typed columns) on wire size: 82.7/80.2 B per row
against the sampler TLV's 50.1/50.9 B (per-tick deltas) and 62.1/62.9 B (raw counters,
like for like). CPU time, allocation counts and the maintenance cost of owning a codec
were **not** measured: the Rust methodology defers benches with a regression gate to a
later package, and maintenance cost is a review judgement.

**Exit criteria.** A bench with a regression gate (not a wall-clock assertion; see the
estate rule that a test result may not depend on host load) for encode and decode on the
100- and 1,000-cgroup shapes, plus a written maintenance-cost judgement at review.

## HOB-3 — The two vocabularies are duplicated, not shared

**Where:** `crates/model/src/quality.rs`, `crates/proto/src/quality.rs`, and the
dictionary field codes in `crates/proto/src/dict.rs`.

`hostobs-model` holds the in-memory value vocabulary; `hostobs-proto` holds the same
closed table for wire codes. `hostobs-proto` deliberately does **not** depend on
`hostobs-model`: adding a path dependency changes `Cargo.lock`, and the Rust lane image
built before the registry-set identity caches exactly the committed lock and bakes its
whole-file digest, so `cargo --locked` refuses to build (`cannot update
the lock file`). The two tables are therefore bound by *behavior*, not by a type: both
assert themselves against the committed fixture `fixtures/wire/quality.json`, and the
independent Python decoder asserts the same file. A divergence in either crate is a red
lane.

**Why it is filed.** The binding is real but expensive to keep: a new quality code must be
added in three places (two crates and the fixture), and a rename in one crate is caught
only if that crate's test runs. It is a configuration fact of the current image, not a
design preference.

**Exit criteria.** Decide the shared-type shape (a dependency edge, or a third
`-vocab` crate both depend on); the Rust lanes already run on an image built on the registry-set
identity (a workspace-only `Cargo.lock` edit needs no rebuild). Record it as a decision in
`hostobs/docs/DESIGN-GUIDE.md`.

## HOB-5 — No history min/max/mean columns

**Where:** `crates/proto/src/frame.rs` `TIMESEC`.

Plan v4 §B.2 says history buckets that aggregate gauges carry `min/max/mean` columns
(sample-weighted). Version 1 of this codec carries one value per bucket, the covered
duration, the sample count and the aggregation code — enough to state "this bucket holds
the mean over 5 samples", not enough to carry the other two aggregates. This is a
deliberate M1 scope cut: the live path (which M1 needs) carries raw values and quality,
and history is an M2 query surface.

**Exit criteria.** Either three extra columns per aggregated gauge metric (a per-bucket
value triple) or a second bucket section kind, decided with M2's history query shape, and
a fixture case.

**Decided (WIRE.md §3.6, §4.9, D-W10).** Neither: min, max and mean of a gauge are separate
history blocks of the same subject, one aggregation per block, packed subject-major then by
the request's agg order; the existing bucket `agg` code says which. No layout change. Closes
when P5b's `series_batch` serves it and the P2 fixture `history-agg-not-permitted` plus a
three-agg packing test pass.

## HOB-27 — `store` cannot depend on `proto` or `model`

**Where:** `crates/store/Cargo.toml`, `crates/store/src/{format,quality}.rs`, `docs/SEGMENT-FORMAT.md`.

The documented option was a path or dev dependency on `hostobs-proto` (for the frame header) and
`hostobs-model` (for the quality vocabulary). It was tried and refused: a path dependency makes
`cargo --locked` want to rewrite `Cargo.lock`, and the Rust lane image bakes one lock's crate
closure, so the lane refuses before building (`HOB-17` has the same shape for `kernel`). The
store therefore carries its own four frame-header checks (`format::check_payload` plus the
header checks in `format`) and its own eight-entry quality table (`quality::QualityCode`), and
the two are bound to shared fixtures rather than to shared types: a header fact is asserted
against the real `fixtures/wire/*.bin` payloads in `crates/store/tests/golden_segment.rs`, and
the quality table against `fixtures/wire/quality.json` in `crates/store/tests/quality_table.rs`.

**Exit criteria.** The Rust lanes already run on an image built on the registry-set identity (which
admits a lock whose only change is the workspace's own path dependencies); remaining: `store` calls `proto`'s `FrameHeader::parse` and `model`'s `Quality` and the two
duplicated modules are deleted (their tests move with them). Until then every change to the
frame header or the quality vocabulary has to be made in two places, and the fixture tests are
what force that.

## HOB-28 — A range query scans whole records, not a footer index

**Where:** `crates/store/src/segment.rs` (`scan_bytes`), `crates/store/src/tier.rs` (`range`).

A sealed segment's footer states its record count but carries no per-record index, so
`Tier::range` reads each candidate file from its header to its footer and filters by each
record's recorded `real_ns`. Whole-segment skipping by the ring's `first`/`last` timestamps
keeps an unrelated segment from being opened at all, and both a row bound and a byte bound stop
the walk, so a query's *answer* is bounded — its *work* is proportional to the records in the
window's segments. The footer has room for a small index (`docs/SEGMENT-FORMAT.md` reserves the
body for exactly this), so this is a deliberate M1 cut rather than a missing guard.

**Exit criteria.** A footer record index (or a per-record time summary) once M2's history query
shape is known, with the fixture generator and the Python reference extended together, and a
measurement showing the query cost before and after.

## HOB-29 — The tmpfs requirement is decided from the mount table, not from `statfs`

**Where:** `crates/store/src/tmpfs.rs` (`check_tmpfs`, `MountTable::covers`).

`require_tmpfs` for the hot and warm tiers reads `/proc/self/mounts` and asks whether the
longest component-wise matching mount is `tmpfs`. That is the kernel's own record of what an
administrator mounted, and it is readable without `unsafe`, which `statfs` is not. What it does
*not* catch is a directory reached through a bind mount into a tmpfs (the table shows the
source's mount, not the reachable path's), or a mount whose type a kernel reports under another
name (`ramfs`, an overlay on tmpfs). The reader also refuses to guess: a mount whose arc cannot
be found is `mount-not-found`, not "therefore not tmpfs".

**Exit criteria.** A `statfs`-based check (`f_type == TMPFS_MAGIC`) behind the same decision
point, chosen together with whatever `unsafe`/dependency policy the `HOB-27` refactor settles, and a
test tree with a bind-mounted directory.

## HOB-30 — No session spools

**Where:** the whole crate; plan v4 §C.4.

§C.4 wants a crashed probe's counters and open spans to continue across a restart: a session
spool that remembers the last raw reading per metric and the open spans per issuer, so a restart
neither invents a rate from a fresh baseline nor leaves spans unsealed. This package explicitly
does not build it (the brief puts session spools out of scope alongside the daemon, socket,
probe, act and installer). The store is the machinery the spool will use — a tier is a segment
directory with bounds, and spans are a RAM table with a documented bound — but the spool's own
policy (what to persist, when, and what a restart does with it) has no implementation and no
test.

**Exit criteria.** A spool crate or module with its own file format and bounds, a restart test
(record, kill the writer, reopen, continue) and a statement of the guaranteed window.

## HOB-31 — The symlink refusal is a check, not an atomic open

**Where:** `crates/store/src/fsio.rs` (`StoreDir::symlink_metadata`, every operation).

Every operation refuses a path whose `symlink_metadata` says it is a link, which is what plan
v4 §C.5 requires and what the brief's "never follow a symlink out of the store directory"
mutation pins. Between that `symlink_metadata` and the separately-named `open`/`create_new`, a
concurrent actor that can write the directory could swap a regular file for a link and win the
race. Closing it needs `O_NOFOLLOW` (an `unsafe` `libc` call) or `openat`/`fstatat` relative
opens (also `unsafe`, or a dependency), and both are blocked by the same constraints as
`HOB-27`; `fsio` records the limit in its module docs rather than implying an atomicity it does
not have. The threat model bounds it: the store directory is the probe's own (`/run/hostobs`,
`/var/lib/hostobs`), not a shared or attacker-writable path.

**Exit criteria.** `openat`-relative opens with `O_NOFOLLOW` behind one `fsio` function, chosen
with the same `unsafe`/dependency decision as `HOB-27`, plus a test that a link planted between
the check and the open is still refused.

## HOB-32 — No filesystem fault injection

**Where:** `crates/store/src/fsio.rs`, `crates/store/src/error.rs`.

`ENOSPC` is mapped to a typed `no-space` and counted, and that mapping is tested. What is not
tested is a *short write*, a failed `fsync`, a rename that succeeds on one machine and not on
another, or `ENOSPC` arriving in the middle of the seal's streamed copy. The seal is written so
that any of those leaves the open name intact and the final name absent (temp name, footer,
`fsync`, rename, `fsync` the directory, unlink the open name), but the *order's* correctness
rests on the sequence being what `docs/SEGMENT-FORMAT.md` says rather than on an injected
failure. A fake directory handle would need either a trait in `fsio` (which the write-boundary
lint makes affordable, since the only writer is one module) or a real filesystem that can be
made full.

**Exit criteria.** A `fsio` seam a test can fail at a named step, with tests that assert the
observable state after each failure (which names exist, and what the next open reports).

## HOB-33 — The single writer is a property, not an observable

**Where:** `crates/store/src/queue.rs` (`WriterQueue`), `crates/store/src/store.rs`.

Plan v4 §A.4 asks for a single writer; the implementation gets it structurally — one `Store`
owns the queue and `write_pending`/`write_one` take `&mut self`, so the type system refuses two
concurrent drains of one store. Nothing tests the property *across processes*, and no lane
starts two writers on one directory. Two probes (or a probe and a restarted probe whose
predecessor has not exited) on the same `hot`/`warm` directory would each hold a water mark and
each append to a `*.seg.open` name; the second would refuse at `StoreDir`'s `create_new`, which
is the intended outcome, but that outcome is not asserted anywhere.

**Exit criteria.** A documented directory-lock (a `*.lock` file created with `create_new`, held
for the store's lifetime, refused with a typed error) plus a test that a second `Store::open` on
a live directory is refused, and a statement of what a probe crash leaves behind.

## HOB-34 — Retirement cannot see incarnations held outside the store

**Where:** `crates/store/src/store.rs` (`retire`, `reachable`), `crates/store/src/dictionary.rs`.

`retire` computes reachability as the union of what this store's own history tiers and events
tier still name, then frees every ephemeral dictionary entry nobody names. A consumer that
holds an incarnation *outside* those segments — a session spool (`HOB-30`), a reply in flight
over the socket, a record already handed to a client but not yet written — has no way to keep
it alive. The store's reachability is correct for its own bytes and is not a global claim, which
is what the module docs say; the risk is a caller that assumes otherwise.

**Exit criteria.** `retire` takes a caller-supplied extra reachability set (or a registry
handle), with a test that an externally-held incarnation survives a retirement pass.

## HOB-35 — The events ring's displacement is counted but not persisted

**Where:** `crates/store/src/events.rs` (`EventRing`, `EventStore::stats`).

The RAM ring keeps the most recent events under a byte cap and reports how many it displaced
(`displaced`, `displaced_bytes`), which satisfies "a drop is counted". It does not say *which*
ones, and the counter does not survive a restart: after a reopen a consumer knows the ring is
at its cap, not what it lost before the restart. The persisted events tier is the durable
record, so nothing is lost from the store — but the RAM view's own loss history is only
in-process.

**Exit criteria.** Either a displacement journal (bounded, appended to the events tier) or a
consumer contract that states the count is per-process, plus a test that pins whichever is
decided for a restart.

## HOB-36 — Event issuer labels are not validated incarnations

**Where:** `crates/store/src/events.rs` (`Event::new`).

An event's `issuer` is a caller-supplied string bounded to 128 bytes. §C.4's issuer is a cgroup
incarnation, and the store cannot validate one (it must not depend on `model`'s registry,
`HOB-27`), so an event can carry a label for a different incarnation than its caller intended.
Open spans are owned by connection and effective event key; issuer strings do not merge their
ownership.

**Exit criteria.** Carry a validated incarnation identity into stored event records, or define
the consumer contract for the issuer label, with a test that distinguishes two incarnations
reusing one path.

## HOB-37 — Span abandonment is tied to connection close, not issuer disappearance

**Where:** `crates/store/src/events.rs` (`ConnectionSpanTable`), `crates/store/src/annotate.rs`.

The annotation engine writes inferred `abandoned` end events when a connection closes. It does
not close that connection's spans when the issuer's cgroup incarnation disappears while the
connection remains open, so those spans can remain open until connection close or the per-uid
bound refuses another begin.

**Exit criteria.** Connect sampled incarnation disappearance to connection-owned spans through
an explicit lifecycle boundary, with a test that a vanished issuer's spans are closed as
inferred while a live issuer's spans remain open (`HOB-7`'s one-absent-scan rule).

## HOB-38 — A full writer queue drops the oldest job, always

**Where:** `crates/store/src/queue.rs` (`WriterQueue::submit`).

When the queue is at `writer_queue_bytes`, `submit` drops the oldest job, returns it and counts
it; a job larger than the whole bound is refused. That is one policy, chosen because it keeps
the bound after every operation and because the newest record is the more useful one to keep.
Alternatives the plan leaves open — blocking the producer, dropping the *newest*, or shedding
at a lower rate (decimation with a `NOT_SAMPLED` count) — are not implemented, so a probe whose
writer falls behind always loses the oldest measurements rather than the newest.

**Exit criteria.** A policy code in the store's config (`drop_oldest | drop_newest | block`) with
a bounded block timeout and a decimation counter reported as `NOT_SAMPLED` values, decided with
the probe's own scheduling observation.

## HOB-39 — A range answer is payload bytes, not decoded `model` values

**Where:** `crates/store/src/segment.rs` (`ScannedRecord`), `crates/store/src/store.rs` (`StoreRange`).

The brief asks a range query to return "`model` values with quality codes intact". The store
returns the **payload** it was given — a complete `proto` BLOCK frame, byte-identical to what
the writer wrote — plus the record's own time and incarnation list. The quality bytes are
inside that payload, so nothing is lost, but a caller must decode it: the store has no
`build_dispatch`-shaped join to `model`, because it may not depend on `proto` or `model`
(`HOB-27`). `quality::Reading`/`QualityCode` exist as the store's own vocabulary (used by
nothing yet, asserted against `fixtures/wire/quality.json`), so the types are ready for that
join to land on top of them.

Doing the join inside the store would mean a decoder and a value model in this crate — the
duplication `HOB-27` already forces on four header facts, multiplied by the whole column codec,
which is the wrong trade while the `HOB-27` refactor is pending.

**Exit criteria.** After the `HOB-27` refactor (the lanes already run on the registry-set-identity image), `Store::range` (or a layer above
it) returns `model` rows with their quality codes and the payload form becomes an internal
detail; `quality::Reading` is then replaced by `model`'s type.

## HOB-40 — No focus tier is configured by `plan_v4`

**Where:** `crates/store/src/store.rs` (`StoreConfig::plan_v4`), `crates/store/src/tier.rs`.

Plan v4 §A.4 and the brief name "focus tiers" among the per-tier directories. The machinery is
general — `TierConfig::new(name, kind, segment_s, keep_s, cap_bytes, require_tmpfs)` plus
`StoreDirs` accepts any tier set — but `plan_v4` configures exactly hot, warm, cold and events,
because the plan does not yet say which focus tiers exist, what they keep or where they live;
inventing that here would be a default standing in for a product decision. A caller that wants
one adds it to `StoreConfig::tiers` and points `dirs` at a directory (the `tmpfs` field covers
the shared hot/warm directory, so a focus tier outside it needs a `StoreDirs` extension).

**Exit criteria.** The plan states the focus tier's trigger (a queried cgroup, an operator flag,
a window), its `segment_s`/`keep_s`/`cap_bytes` and its directory; `plan_v4` configures it and a
test asserts a record for that cgroup lands there and is retained past `hot`'s window.

## HOB-41 — No golden fixture has a non-zero record pad

**Where:** `fixtures/segment/`, `python/reference/make_segment_fixtures.py`.

Every committed fixture's record bodies are multiples of 8 bytes, so every `pad` byte in the
corpus is `0`. The padding rule (`pad = (8 - body % 8) % 8`, zero bytes, inside the record's
total length) is therefore pinned only by the Rust unit test that walks body lengths 0–63 and by
the Python encoder's own round trip — the two implementations agree on what they each generate,
but no committed pair of files proves they agree with each other on a padded record. A real
cross-language case needs a body (an id table plus a payload) whose length is not a multiple of
8, which the shared `fixtures/wire/*.bin` payloads are not.

**Exit criteria.** One committed fixture with a non-zero `pad`, generated by the Python encoder
and decoded by `golden_segment.rs`, plus the Python decoder reading the Rust writer's padded
output.

## HOB-45 — Rust R2 has no hostobs-sized run and R3 is unregistered

**Where:** `hostobs/run-gate.toml` (`[lanes.assay-r2]`) and `hostobs/assay.toml`
(`[lanes.assay-r2]`, changed-line `source_roots`); assay `nyxloom-trove/4-backlog.md` B245
(R-3b, cargo-mutants ingestion) and B246 (R-4, Rust canaries).

The hand-run `assay-r2` lane is registered in `run-gate.toml`; `assay.toml` defines its
`cargo-mutants-outcomes` judge over changed lines in six roots (`crates/model`, `proto`, `serve`,
`kernel`, `store` and `client`). It is not a default lane. The first real hostobs-sized campaign
is still tracked as K15; registration alone is not a passing verdict. R3 remains unregistered:
it needs the rustc `UNCOVERED_LINES` injector plus a receipt-writing test-break canary (B246).
The recorded hand-mutation campaigns remain separate historical evidence while these gaps are
open.

**Exit criteria.** A real `assay-r2` campaign judges a non-empty changed-lines set in
`tester-unified-rust` and records its verdict bound to the commit; an `assay-r3` lane (test-break
canary with a receipt) is registered and passes its gate. The hand-mutation records may remain as
historical evidence.

**Source.** Filed 2026-11-15 by the hostobs assay-r1 adoption; assay A-501 (historical note that
Rust R2 was not adopted), `assay/docs/RUST-METHODOLOGY.md`.

## HOB-54 — The Rust client and the probe's serving loop do not exist yet

**Where:** `crates/proto/src/stream.rs` (new), `python/hostobs_client/stream.py` (new), the P5b serving
loop. WIRE.md §5.2-§5.4, §12.

`proto` decodes single frames only. The frame reader (WIRE.md §5.2), mode detection and send hub
(§5.3: pin-time `dropped` stamping, coalescing, the `last_pushed_gen` form rule, Live/Query/control
pools with per-uid caps, frame completion and stall closes) and the connection timers (§5.4) are
specified with fake-clock tables but have no code, so no stream property of `hostobs/1` is tested.

**What exists (P2a2).** `crates/proto/src/stream.rs` holds `FrameReader` (the §5.2 machine, one unit
test per row), `ModeDetect` (the §5.3 mode-detection rows) and `ConnTimers` (one test per §5.4 timer
row); `ProtoError::Deadline` is the reader's completion-age error. The 12 reader cases are
`fixtures/stream/reader-*.json` (generator `python/reference/make_stream_fixtures.py`, replayed by
`crates/proto/tests/stream_fixtures.rs`).

**What exists (P2b).** `crates/serve/src/hub.rs` holds `SendHub` (one unit test per §5.3 row and
consequence) and the 19 `fixtures/stream/hub-*.json` files (generator
`python/reference/make_hub_fixtures.py`, replayed by `crates/serve/tests/hub_fixtures.rs`).

**What exists (P2c).** `crates/proto/src/stream_dicts.rs` holds `StreamDicts` (the §6.2 per-stream rules and
`on_hello`; the 6 client cases are `fixtures/stream/client-*.json`, generator
`python/reference/make_client_stream_fixtures.py`, replayed by `crates/proto/tests/client_stream_fixtures.rs`)
and `crates/proto/src/envelope.rs` the REQ/REP/END/EVT shape checks.

**What exists (P3a).** `python/hostobs_client/stream.py` holds the Python `FrameReader` (the §5.2 machine
with the §7.3 `fill()`/`advance()` buffering, replaying the 12 reader cases) and `StreamDicts` (§6.2,
`on_hello`, replaying the 6 client cases); `wire.py` and `rates.py` carry the efficient decoder and `rate()`.
**What exists (P3b).** `conn.py` (`Connection`, the §7.3 receive loop, block streams, subscriptions, reconnect),
`envelope.py`, `profiling.py` (`require_profiling`, the five plan D.2 states) and `mark.py` (`hostobs-mark`),
tested on a scripted fake probe and by a zipimport smoke test: the P3 part is closed.
**What exists (P5a).** `crates/client` (`Client`, `Level`, `ClientInfo`, `HelloResult`, `BlockStream`,
`Subscription`, `ClientError`; the injected `Transport` and `Clock`), tested against scripted servers over a fake
clock: the P5a part is closed.
**What exists (P5b-2c + P5b-2d).** The probe's `Conn` now executes `current`, `subscribe` and
`unsubscribe`, tracks outstanding requests and Draining, and the `Server` owns shared selection
streams, `on_tick` delivery and the retry pass after `wrote` and `poll`. The three verbs are served
at observe/operator with the matching `hello.verbs`, and the block-verb cases of WIRE.md §11.4 run
against the in-memory `Conn`/`Server`. The P5b-2c and P5b-2d parts are code complete; P5b-3
(`snapshot_at`/history and `conn-reply-page-truncated`) and P5b-4 (the actual socket drivers and
the socketpair runs) remain.

**Exit criteria.** P2: the §12 `FrameReader`, `ModeDetect`, `SendHub` and `ConnTimers` APIs in Rust
with the reader and hub cases of WIRE.md §11.4 and one test per §5.2/§5.3 row; P3: the Python
`FrameReader` passes the same reader cases and the client cases; P5b: the 21 connection cases
now listed in §11.4 against a fake clock, with P5b-3 and P5b-4 still required for the remaining
page and socketpair cases.

**Closure (P-11(b), 2026-11-24).** CLOSED. The live slice ran on a Debian 13 guest with the
shipped systemd units: both sockets active, `hello` at observe and operator, one `current`, 60
consecutive subscription ticks with the same 102 rows on every tick, `closed blocks=60
reason=unsubscribed`, and one operator tick (`.controller-state/hostobs/evidence/p11b-vm-20261124/transcript.txt:190-6315`).
The VM record shows the probe still active after the stream and it was never stopped by a signal
there (`.controller-state/hostobs/evidence/p11b-vm-20261124/transcript.txt:6424,6554`). The SIGTERM
exit was exercised only by the container run
(`.controller-state/hostobs/evidence/live-container-20261124.txt:70`). The serving loop, the frame
reader, the hub, the envelope checks and both clients therefore exist and are exercised end to end.

*Scope of the closure.* The demo's selection was `watch`'s default, so **only `cpu.usage_usec`,
`mem.current` and `pids.current` were exercised** (`crates/client/examples/watch.rs:22-23`). It did
not exercise PSI, `io.stat`, `memory.stat`, the host `/proc` metrics, `probe.*`, a reboot (boot-time
tmpfiles → sockets ordering), the observer socket (which did not exist in that recorded run), or
a non-root operator-group member (P-11(b) final review F2). `procs` was not served, so there were
no operator-only read details to exercise. It is also a functional, not a performance, result: the probe was a
debug build under QEMU emulation at 27.3 CPU-s per 59 s. Those two gaps are carried by
**HOB-99** (a release build's self-overhead on native hardware) and **HOB-100** (the next VM run's
full-table selection, one reboot and a non-root operator member), not by this entry.

## HOB-59 — A failing eviction drops the partial `Evicted`

**Where:** `crates/store/src/tier.rs` (`Tier::append`, `Tier::evict`),
`crates/store/src/store.rs` (`Store::write_one`, `Store::evict`, `evict_each`).

`Tier::evict` returns `Err` from `remove_segment` when a live segment cannot be removed, after
earlier entries of the same pass were already removed or reported. The `Evicted` of that partial
pass (its counts, bytes and notes) is lost, so `StoreStats::evicted_*` and `Store::notes()` miss
what the pass did before the refusal, and `Tier::append` returns the error although its record is
on disk. `stats.bytes` itself stays true (it is recomputed from the tiers), as do the tiers'
own `scan.notes`.

**Exit criteria.** The partial result of a failed pass reaches the caller: `Evicted` is returned
with the error (or the counters and notes are applied before the error is propagated), the store
counts the partial pass, and a test makes a removal fail after a successful one and checks the
counts and the notes.

## HOB-60 — `Store::notes` visibility is by name, and the notes ring is redundant through the API

**Where:** `crates/store/src/store.rs` (`is_visible`, `Store::notes`, `keep_notes`).

`Store::notes` hides a scan note whose name parses to a tier of the store other than the tier whose
scan made it. That decision is by name, not by directory: a foreign `warm-0-3.seg` in a directory
warm does not scan is hidden although no tier owns it. The store's eviction-notes ring is
redundant with the tiers' `scan.notes` through the public API (no store call rescans a tier). It
is pinned at unit level by `a_write_path_report_stays_in_the_store_after_its_tier_rescans` and
`an_evict_report_stays_in_the_store_after_its_tier_rescans`, which rescan a tier from the tests
module and read the report from the ring; the mutants that leave the ring out or do not fill it
(`M1d-22`) are killed by them.

**Exit criteria.** `is_visible` hides a cross-tier note only when the producer's directory is also
the directory of the tier the name belongs to (shared directory), and a test plants a foreign
`warm-0-3.seg` in cold's directory and sees it; either a store call rescans a tier (so the ring
matters through the API) or the ring is removed together with the two rescan tests and
`Store::notes` reads `scan.notes` alone.

## HOB-61 — Two client mutants are suite-level timeouts under `assay-r2` by nature

**Where:** `crates/client/src/json.rs` (`skip_ws` line 140, `string_end` line 152).

The mutants `+=` to `*=` at those two lines turn a pure scanning loop into an infinite loop that
no in-process test can stop: the dedicated tests (`skip_ws_always_makes_progress`,
`string_end_always_makes_progress`) run the helper on a worker thread and fail after two seconds,
but existing callers in the same test process (for example `array_strings_accepts_strings_only`
and the hello parsing tests) spin on the mutated helper, so the whole suite ends only at the
lane's timeout. Killing them would need a killable child-process harness per probe. Decision
(controller, 2026-11-18): keep it simple, a documented known limit. The lane's timeout classifies
both as TIMEOUT, and that classification is unchanged by the floor below: cargo-mutants `Timeout`
normalises to `budget_exceeded` in `assay/src/assay/mutation_parsers/cargo_mutants_outcomes.py`
(`_STATUS_BUCKETS`), so a timeout is never a kill. The floor is now 25 s with the multiplier still
10 (`assay.toml` `[lanes.assay-r2]`, `--timeout-multiplier 10 --minimum-test-timeout 25`), so each
of the two hang mutants costs at most 25 s of test-run timeout (plus its own build), not 120 s. The
expected `assay-r2` result for `hostobs/crates/client` stays 0 MISSED and 2 TIMEOUT. The
timed rerun B560 owed has been run (2026-11-29, v1001, `rgw-assay-r2-20261129T153419-v1001`,
head `749780997`, which is the 2026-11-18 tree with **two** changes: the two floor tokens (120 → 25) in
`assay.toml`, and an added `stall_timeout = "5h"` with its RG-326 rationale comment in `run-gate.toml`
(base `0dd7230b1`, judged scope unchanged at 20 files `+6384`). The second change is not cosmetic: the
first attempt (`rgw-assay-r2-20261129T152401-v1001`, head `2acf879b9`, the same tree with the floor tokens
only) ended **ERROR** at the default **300 s silence bound** — `lane 'assay-r2' STALLED`, last line seen
`(no output yet)` — because the 2026-11-18 lane declaration predates RG-326 and `assay run` writes its
candidate progress to a file this command lane never reads. Only the run below measured anything.
`345 mutants tested in 8m: 21 missed,
271 caught, 47 unviable, 6 timeouts` against the first run's `17m` and the identical counts.
The assay command window fell from 1031 s to 466.5 s, a saving of 564.5 s against the 570 s the
arithmetic predicted (`6 × (120 − 25)`), so the floor lowered exactly the six timed-out mutants
and nothing else (the non-timeout remainder moved 311 s → 316.5 s). The six former 120 s
timeouts now read `in 0s build + 25s test`. B560 closes on this measurement — the 7.8-minute
figure, not the 5-6 minute estimate the item was written against, is the close condition's
renegotiated value. The lane's verdict still reports `BUDGET_EXCEEDED / LANE_TIMEOUT` at exit 4,
which is cargo-mutants' timeout exit and not a lane-level timeout: the run finished in 8 minutes
against a 5 h bound, so the label is unchanging verdict semantics (assay's own B559/B560 work),
not a regression from the floor. The 25 s itself is assay's consumer template floor, q399
`3eec6a78b`, not a hostobs measurement.

**Exit criteria.** Either a child-process probe harness kills both loops with a fast FAIL, or the
two mutants are listed as accepted timeouts in the lane's mutation policy so that the lane
verdict does not count them.

## HOB-62 — The serving core has no production history, process or provenance sources

**Where:** `crates/serve/src/query.rs` (the `QueryBackend` seam), `crates/store/src/store.rs`
(`Store::range`), `crates/kernel/src/procfs.rs`, and the production backend in `bins/probe/`.

The store lacks a committed watermark, an immutable read index and decoded values; there are no
published `/proc` scans. Numeric ceilings are re-derived in `docs/HISTORY-READ-VIEW.md` (P-15),
and no M2 history claim is made until then.

**What P5b-3 delivered.** A typed injected source for `snapshot_at`, `series_batch` and `procs`
(typed views, exact admission and packing, cursor lifecycle, snapshot label pinning) and nothing
more: the live and test backends declare the explicit no-source-yet seam, so these three verbs
answer `budget` `{"pool":"rows"}` / `{"pool":"procs"}` today. A committed watermark alone
would not make a series cursor immutable either: values, quality, coverage, samples, group
ordinals, subjects, columns and dictionary facts must stay byte-stable across later writes to the
same bucket, so P5c must provide an immutable or versioned read index and prove it. Process scans
are deliberately weak during acquisition (the listing plus per-PID identity/membership checks do
not claim every returned process coexisted at one instant) and immutable after publication, with no
scan and an expired scan both refused as `budget {"pool":"procs"}`; potentially blocking
`cmdline` reads need a bounded source-worker policy. Query-view descriptors are reference-only and
at most 512 B each (`CURSOR_STATE_BYTES`); the cursor table holds at most 256 entries
(`MAX_CURSOR_ENTRIES`), a cursor lives at most 60 s (`CURSOR_LIFETIME_NS`), and an unreferenced
descriptor is released at once; descriptors never copy history rows or process scan data.

**Exit criteria.** P-16 implements the bounded history read view and P-17 serves it through the
P5b-3 surface; the parked branch is now reconciled onto current `main`, so P-17 carries only the
producer work and the `D5` source rules.

Source: .controller-state/design-review-2026-11-24/hostobs.md F1 (The plan builds three protocol packages against a fake before any real source or socket exists)

## HOB-63 — M2 ordered consumer-first: P5-live slice before P5b-3 merges

**Where:** the M2 package order (P5b-3 → P5b-4 → P5c), `docs/P5B-SERVER-DESIGN.md` §7, and the
HOB-28/HOB-39/HOB-62 producer constraints.

HOB-7 first. Then a minimal driver (`LISTEN_FDS`, `SO_PEERCRED`, poll loop), a `kernel` sampler
feeding `Backend::current`, and `current`/`subscribe` shown on a VM. Then the store history read
view, producer-first. Only then is the parked P5b-3 reconciled. *Closes the HOB-54 umbrella;
HOB-62's ceilings move to the P5c-history design.*

**Exit criteria.** P-11 completes and demonstrates the live slice; P-17 delivers the producer-first
history view and reconciles P5b-3. The live half closes at P-11 and the history half at P-17.

**Closure (live half, P-11(b), 2026-11-24).** The live half of this entry is CLOSED: P-11 demonstrated
the slice on a VM with the shipped units (`.controller-state/hostobs/evidence/p11b-vm-20261124/`,
`runs/p11b-vm-demo.report.md`), and **HOB-54 closed with it**. The VM record shows the probe still
active after the stream and it was never stopped by a signal there
(`.controller-state/hostobs/evidence/p11b-vm-20261124/transcript.txt:6424,6554`). The SIGTERM exit
was exercised only by the container run
(`.controller-state/hostobs/evidence/live-container-20261124.txt:70`). The history half stays OPEN
and unchanged: P-17 still owes the producer-first history view and the P5b-3 reconciliation.

*Scope of the live half.* Only `cpu.usage_usec`, `mem.current` and `pids.current` were exercised
(`crates/client/examples/watch.rs:22-23`, the demo's selection); PSI, `io.stat`, `memory.stat`, the
host `/proc` metrics, `probe.*`, a reboot, the observer socket (which did not exist in that
recorded run) and a non-root operator-group member were not (P-11(b) final review F2). `procs` was
not served, so there were no operator-only read details to exercise. Performance was not measured either: the
probe was a debug build under QEMU emulation, 27.3 CPU-s in 59 s. **HOB-99** carries the release
build on native hardware and **HOB-100** the next run's full-table selection, reboot and non-root
operator member; nothing in the live-half closure claims those.

Source: .controller-state/design-review-2026-11-24/hostobs.md F1 (The plan builds three protocol packages against a fake before any real source or socket exists)

## HOB-64 — Workspace unification (crate half of plan P4)

**Where:** `crates/{kernel,store}` and their dependency manifests; `bins/probe/Cargo.toml`.

`kernel`/`store` depend on `model`/`proto`. One quality and one metric vocabulary. Delete the
kernel/store copies and the unused probe deps. *Closes HOB-3/10/17/26/27.*

**Exit criteria.** P-04 unifies the dependency edges and vocabularies, moves the deleted copies'
tests to the surviving types, and removes the unused probe dependencies.

Source: .controller-state/design-review-2026-11-24/hostobs.md F2 (Four disconnected crates and duplicated vocabularies; the blocking reason is gone)

## HOB-65 — No server-side pending requests

**Where:** `crates/serve/src/{conn,server}.rs`, WIRE.md §2.3/§5.1/§5.3, D-W30 and D-W47.

History ends early with `END page` + `next`. One-block replies are refused with
`too-many-requests` or `budget`. Delete the retry pass, uid rotation and D-W30, and most of D-W47;
WIRE §2.3/§5.1/§5.3.

**Exit criteria.** P-05 applies the WIRE rule and deletes the request records, retry pass,
uid-rotation machinery and tests that only pin the removed pending path.

Source: .controller-state/design-review-2026-11-24/hostobs.md F3 (Server-side waiting is the complexity centre; drop it from the protocol)

## HOB-66 — Probe process/thread model undocumented

**Where:** `crates/serve/src/server.rs` (`on_tick` and `Backend::current`), the missing
`docs/PROBE-PROCESS.md`, and the P5b-4 driver design.

`docs/PROBE-PROCESS.md`: sampler, writer and server-loop threads; backend calls never block;
eventfd handoff; fix the stale "one mutex". Write it before P5b-4.

**Exit criteria.** P-02 writes the process model and leaves P-08/P-09/P-10 no open thread,
backend, wakeup, activation or shutdown choice.

Source: .controller-state/design-review-2026-11-24/hostobs.md F10 (The probe's process and thread model is not designed, but P5b-4 and P5c depend on it)

## HOB-67 — Serving core in the wrong crates

**Where:** `crates/serve/src/hub.rs`, `crates/serve/src/{conn,server,classify,args,lines,codes,encode,limits,verbs}.rs`,
and the new `crates/serve`.

Hub, conn, server and the `Backend` traits move to `crates/serve`, before act serves control and
after HOB-65.

**Exit criteria.** P-12 moves the serving core and backend traits to `crates/serve`, leaving
`proto` with the codec, envelope, `FrameReader` and `StreamDicts`.

Source: .controller-state/design-review-2026-11-24/hostobs.md F8 (The serving core sits in the wrong crates for M2b)

## HOB-68 — Three hand-written JSON readers

**Where:** `proto::envelope`, `crates/serve/src/args.rs`, and `crates/client/src/json.rs`.

One reader in `proto::envelope` with `Surrogates::{Refuse,Replace}`. *Makes HOB-61 moot.*

**Exit criteria.** P-13 adds the typed reader and surrogate policy and deletes the duplicate helpers
from probe `args.rs` and client `json.rs`.

Source: .controller-state/design-review-2026-11-24/hostobs.md F9 (Three hand-written JSON readers)

## HOB-69 — FixedBackend call-tuple fakes

**Where:** `crates/serve/src/backend.rs` (`FixedBackend`), the inline `server.rs`/`conn.rs` test
modules, and the frame-size literals in those tests.

Model fake `MemHistory`; sizes from the encoder helpers; split the `server.rs` tests.

**Exit criteria.** P-14 replaces the call-tuple tables with a model fake, moves the inline tests to
`tests/` by concern, and derives sizes from encoder helpers; P-17 carries the history-specific
fake into the reconciled serving surface.

Source: .controller-state/design-review-2026-11-24/hostobs.md F5 (Test fakes keyed by exact call tuples make the suite brittle and misleading)

## HOB-70 — WIRE.md not protocol-only

**Where:** `hostobs/docs/WIRE.md` §12/§13, `P5B-SERVER-DESIGN.md`, and
`P5B2-LIVE-STREAMS-DESIGN.md`.

§12 to rustdoc, review logs out, P5B/P5B2 marked historical after folding; include HOB-49
(archived).

**Exit criteria.** P-18 reduces WIRE to §1-§11 plus one decisions table, moves the implementation
APIs to rustdoc/DESIGN-GUIDE, and marks the package design notes historical.

Source: .controller-state/design-review-2026-11-24/hostobs.md F6 (Normative protocol spread over several documents, with implementation API inside the spec)

## HOB-71 — Budget lattice above workload

**Where:** `crates/serve/src/limits.rs`, WIRE.md §5.1, the per-level and per-uid Live/Query pools.

Probe-wide unified keys; workload-derived defaults; evaluate dropping per-uid pools.

**Exit criteria.** P-06 makes the unified keys probe-wide, derives the D8 defaults and their
worst-case query-RAM bound from the workload, and decides whether the per-uid pools remain.

Source: .controller-state/design-review-2026-11-24/hostobs.md F7 (The budget lattice is larger than the workload, and some per-level knobs cannot take effect)

## HOB-72 — JSON mode only at observer/control

**Where:** WIRE.md §8, `crates/serve/src/lines.rs`, and the mode dimension of the classify grid.

Serve JSON mode only at observer and control; observe and operator are binary-only.

**Exit criteria.** P-06 restricts JSON to observer/control, refuses JSON block verbs at
observe/operator exactly as WIRE says, and shrinks the classify grid and Python client tests to
match.

Source: .controller-state/design-review-2026-11-24/hostobs.md F11 (JSON mode on block-serving levels doubles the connection layer for little use)

## HOB-73 — Hub fixtures over-layered

**Where:** `python/reference/make_hub_fixtures.py`, `fixtures/stream/hub-*.json`,
`crates/serve/tests/hub_fixtures.rs`, and `python/tests/test_hub_fixtures.py`.

Rust table tests; the Python reference becomes an encoder only.

**Exit criteria.** P-18 converts the hub cases to Rust table tests, drops the generator and its
byte-for-byte Python check, and leaves the Python reference as the fixture encoder.

Source: .controller-state/design-review-2026-11-24/hostobs.md F12 (Over-layered test oracles for Rust-only components, and a third Python decoder)

## HOB-74 — The sampler walk still lists every cgroup past the row cap

**Where:** `bins/probe/src/sampler.rs`, the cgroup tree walk.

Cgroups beyond `max_rows + 1` are still listed and pushed on the DFS stack. Per-tick walk time is therefore O(all cgroups) rather than O(cap), and the stack can hold depth × 4,096 `(PathBuf, String)` pairs. A delegated, unprivileged subtree (a systemd user delegation) can inflate both.

**Exit criteria.** The walk stops descending once the cap is reached, and `probe.cgroups_skipped` reports a lower bound ("at least N"), documented in WIRE.

Source: `.controller-state/hostobs/reviews/p10-r1-26db62e8c.md` backlog 1.

## HOB-75 — Incarnation ids churn for rows at the row-cap boundary

**Where:** `bins/probe/src/sampler.rs` (rows beyond the cap are never observed) and `crates/model/src/identity.rs`.

A cgroup that falls past the cap for two ticks retires and is re-minted with a new `inc` when a sibling disappears, so `inc` near the cap is unstable.

**Exit criteria.** Keep observing rows that were cut (identity only, no samples), or define the cap so that boundary rows are stable. Add a test for a cgroup crossing the cap and coming back.

Source: `reviews/p10-r1-26db62e8c.md` backlog 2.

## HOB-76 — The sampler reads cgroup and host files whose facts are never published

**Where:** `bins/probe/src/sampler.rs` `read_cgroup` / `read_host`.

`read_cgroup` reads `cpu.max`, `cpu.weight`, `memory.max` and `pids.max` (4 of its 11 files) only to drop them. `read_host` reads `/proc/pressure/*`, `meminfo` and `vmstat` every tick, although the root row no longer publishes host PSI (P-hostobs-10 r1 F1). Together that is about a third of the per-tick reads, wasted.

**Exit criteria.** Read only the files that feed a registered metric, or register the facts. The report's dropped-facts list is empty, or each remaining entry is justified.

Source: `reviews/p10-r1-26db62e8c.md` backlog 3; `reviews/p10-r2-8d6316a8a.md` backlog.

## HOB-77 — `hello.epoch` exceeds 2^53 after about 104 days of uptime

**Where:** `docs/WIRE.md` D-W54 (the epoch is `CLOCK_BOOTTIME` ns at probe start).

The Python client compares the epoch exactly (`conn.py`), but any JSON consumer that parses numbers as doubles (JS, `jq`) loses exactness once the epoch exceeds 2^53 ns.

**Exit criteria.** WIRE states "consumers compare `epoch` as an exact u64", or the JSON form carries it as a string. Add a fixture with an epoch above 2^53.

Source: `reviews/p10-r1-26db62e8c.md` backlog 4.

## HOB-78 — A missing or unreadable `cgroup_root` looks like an empty tree

**Where:** `bins/probe/src/sampler.rs` and the probe's start-up path (`main.rs`, P-hostobs-09).

A wrong `cgroup_root` yields ticks with zero rows forever. That is indistinguishable from an empty selection, because the `probe.*` metrics live on the root row, which is then absent.

**Exit criteria.** P-hostobs-09's start-up check refuses a root that is not a readable cgroup2 directory (exit 2, one stderr line), or each tick carries a status bit that a client can see. A test covers each case.

Source: `reviews/p10-r1-26db62e8c.md` backlog 5.

## HOB-79 — A metric's value type is derived from its name, not carried by the registry

**Where:** `bins/probe/src/sampler.rs` `value_type`, and `crates/model/src/metric.rs`.

`value_type` is a match on metric names, so a newly registered metric can get the wrong type silently.

**Exit criteria.** The model metric table carries the value type, and the sampler reads it from there. A test proves every registered metric has one.

Source: `reviews/p10-r1-26db62e8c.md` backlog 6 (the implementer's candidate too).

## HOB-80 — Registered metrics without a producer have no explicit unsupported state

**Where:** `crates/model/src/metric.rs` and the sampler.

`derived.cpu_pct`, `cpu.busy_pct`, `memevl.oom_kill`, `probe.resets` and the zswap/KSM metrics are registered, but nothing produces them.

**Exit criteria.** Each one either has a producer or is published as an explicit `unsupported` column, documented in WIRE.

**Closed 2026-12-12 (HOB-129).** Every non-derived name it lists now has a producer:
`cpu.busy_pct`, `memevl.oom_kill`, the four zswap facts and the two KSM facts are served, and
`probe.resets` is un-declared with its reason recorded (HOB-129 below). `derived.cpu_pct` is
the one registered name with no
producer, and that is deliberate rather than a gap: it is `Source::Derived`, and WIRE §4.7's
live-block rule says derived metrics are not produced. Publishing it as an `unsupported`
column would be a second rule set opposite to §4.7, so the exit criterion's "every" is read as
"every non-derived registered metric". Nothing here measured a real host: the producers' files
are exercised through `MemFs` fixtures and the drift test compares tables, not a host's
answers.

Source: `reviews/p10-r1-26db62e8c.md` backlog 7; `.controller-state/hostobs/runs/p10-sampler.report.md`.

## HOB-81 — The reverse-index rebuild holds memory at the configured bound, not the live set

**Where:** `crates/model/src/identity.rs` `IncarnationRegistry::end_round`.

After every round that retires anything, the reverse index is rebuilt with `try_reserve(max_active)`. At the 65,536 default that is about 3 MiB per rebuild, held even when only a few cgroups are live. The rebuild exists to satisfy the long-churn capacity assertion; `shrink_to_fit` and `shrink_to` both failed that test.

**Exit criteria.** Size the rebuild from the live set with headroom (or rebuild only when tombstones dominate), and adjust the churn assertion to bound capacity by the live peak. The cost docs and CHANGES are updated to match.

Source: `reviews/p10-r2-8d6316a8a.md` FF1/backlog; the P-hostobs-10 FF2 correction `da253e494`.

## HOB-82 — Cgroups with non-UTF-8 names can never be published

**Where:** `bins/probe/src/sampler.rs` (path labels are `String`).

A cgroup directory whose name is not valid UTF-8 is skipped, so it and its whole subtree can never be published.

**Exit criteria.** Define a lossless escape for path labels in WIRE (for example a percent-encoding of the invalid bytes) and publish such rows, or count them under `probe.cgroups_skipped` with a documented reason.

Source: `reviews/p10-r2-8d6316a8a.md` backlog.

## HOB-83 — Sampler hygiene: skip double-count, `Tick::new` duplicate rows, shared test harness

**Where:** `bins/probe/src/sampler.rs`, `bins/probe/tests/live_backend.rs`.

- `probe.cgroups_skipped` counts a vanished cgroup, or one past the row cap, twice when its listing also fails (r2 N4).
- `Tick::new` is public. For a hand-built tick with duplicate rows, an exact lookup returns the first row while a prefix scan returns both (r2 N5).
- The request, frame, drain and selection-JSON helpers in `live_backend.rs` are generic; a `tests/support` module would let P-hostobs-09 and P-hostobs-11 reuse them (r1 size cut 5).

**Exit criteria.** Each case is counted once; `Tick::new` refuses duplicate keys or is made crate-private; the helpers live in one shared module.

Source: `reviews/p10-r2-8d6316a8a.md` N4/N5; `reviews/p10-r1-26db62e8c.md` size cut 5.

## HOB-84 — `tools/dev` admission on v1001 refused P-hostobs-09's runs while neighbours loaded the host

**Where:** `scripts/controller/dev` (platform-owned; the generic remote dev tool behind `hostobs/tools/dev`). hostobs is the reporter. The fix lives in the platform tool, and this entry tracks it from the hostobs side.

During P-hostobs-09 the admission check on v1001 refused every attempt, and one implementer turn ended with nothing committed (17 files modified, one new). The implementer measured a neighbour-held charge of 3,595 to 4,297 MiB against a 3,584 MiB cap (the resume read 3,983, 4,040, 4,167, 4,098, 4,239 and 4,022 MiB), and the figure stayed over the cap after P-09's own target volume and checkout were removed. Every refusal exited 75 before any command ran, and the package finished only because main moved its gates to r1002.

These refusals came from the tool before the generic-dev merge (`261710f62`). At this commit the tool no longer uses a slice-charge model: `scripts/controller/docs/DEV.md` step 3 and `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` CTL-52 say admission is host-memory-PSI-only (memory `full` avg10 >= 3 waits), prints progress every 60 s and exits 75 after `AGENT_DEV_WAIT_S` (900). Whether the starvation survives that change is unmeasured. CTL-62 there (remote-gate admission, PSI-only, observed on v1001 in a hostobs run) is the nearest open item, but it covers the remote-gate path, not `dev`.

**Exit criteria.** Platform re-measures admission on the current PSI-based tool under the same neighbour load. A refusal line prints the measured PSI and the wait duration, and the exit-75 message names the holder if known. Then platform files the result in its own backlog or closes this entry.

Source: `runs/p09-driver.report.md` Backlog candidates 5; `STATE.md` "P-09 B, 14:25Z". Also: the controller forwarded the missing `scripts/controller/CHANGES.md` line for the hostobs profile's `dev_image` change (`rs-20261124` to `rs-20261124b`, `reviews/p09-r2-3bc01d21f.md`) to vbpub-platform.

## HOB-85 — `check-lints` misses `#[no_mangle]`, `#[export_name]` and `#[link_section]`

**Where:** `tools/check-lints.py` (`_UNSAFE_USE` and the override patterns) and `tools/check-lints-mutation.py`.

Under the kernel package's `unsafe_code = "allow"` these three attributes trigger the `unsafe_code` lint, but neither regex matches them. A kernel source or integration test can therefore carry one without the "exactly one audited unsafe" count noticing.

**Exit criteria.** `check-lints.py` refuses each of the three attributes, in kernel sources and kernel integration tests, outside the one audited site. `check-lints-mutation.py` has one failing case per attribute form, and the refusal count in its summary rises by three.

Source: `reviews/p09-r1-26c204d42.md` Backlog candidates; `runs/p09-driver.report.md` Backlog candidates 6.

## HOB-86 — Kernel coverage sits 0.36 points above its declared floor

**Where:** `hostobs/coverage-floors.toml` (`kernel`), `crates/kernel/src/activation.rs` and its tests.

The diagnostic selftest measured kernel line coverage at 92.36% (2,854 of 3,090 lines) against a 92.00% floor, and region coverage at 93.71% against 93.00%. The next edit to the activation code that is not matched by a proportional test addition fails the selftest.

**Exit criteria.** Tests for the uncovered kernel lines (about 30 lines is one point) bring the selftest's kernel line coverage to at least 93.00% and region coverage to at least 94.00%, with the floors unchanged. These two targets are chosen margins, not figures taken from the sources. The new figures are recorded in CHANGES.

Source: `reviews/p09-r1-26c204d42.md` Backlog candidates; `runs/p09-driver.report.md` Backlog candidates 8.

## HOB-87 — The conformance lane prints a Python traceback when `cargo metadata` yields no JSON line

**Where:** `run-gate.toml` `conformance` lane (the `python3 -I -c` that reads `target_directory`).

The parser is `next(<generator>)` over the lines that start with `{`. If metadata prints no such line, the lane ends in a multi-line `StopIteration` traceback, not one named line. The failure is loud, but the missing-binary path two lines below prints exactly one line (`conformance: no executable at <path>`).

**Exit criteria.** With no JSON line on stdin the parser exits 1 and prints exactly one stderr line, `conformance: no cargo metadata JSON`, and no `Traceback`. A test extracts the snippet from the lane and feeds it input without a `{` line to prove it.

Source: `reviews/p09-r2-3bc01d21f.md` Backlog candidates.

## HOB-88 — The image-contract test checks `--locked`/`--offline` only on build and metadata lines

**Where:** `tester-unified-rust/tests/test_image_contract.py`, the conformance branch (the `if " build " in line or " metadata " in line:` guard, around lines 292-304). The package is core-owned, so hostobs is the reporter.

P-09's resume 3 required every line that mentions cargo in the conformance argv to carry the `tools/cargo-offline.sh` wrapper plus `--locked` and `--offline`. The test enforces the wrapper on every cargo line but the two flags only on build and metadata lines. A future `tools/cargo-offline.sh test …` line without `--locked` would pass. Both current cargo lines carry both flags.

**Exit criteria.** The guard is removed so the flags are required on every cargo line of the conformance lane. A new test case feeds a conformance argv with `tools/cargo-offline.sh test` and no `--locked`, and it fails. The `tester-unified-rust` selftest is rerun on the change.

Source: `reviews/p09-r2-3bc01d21f.md` Nit 1.

## HOB-89 — The conformance lane's 10-minute budget was never measured on a complete cold run

**Where:** `run-gate.toml` `conformance` lane (`budget = "10m"`).

The lane now builds the probe before the Python tests. The only timings are from dirty-tree diagnostics: a cold probe build took 9.22 s, one run took about 21 s to reach a metadata failure, and the green run ran 204 tests in 1.765 s. No complete cold run on a committed head recorded its total duration, so the budget is neither confirmed nor tightened.

**Exit criteria.** Read the total duration of `rgw-conformance-20261124T170039` (r1002, `3bc01d21f`) from run-gate history and record it in this entry or in CHANGES, stating whether it was a cold build. If it exceeded half the budget, raise the budget or split the build.

Source: `reviews/p09-r1-26c204d42.md` and `reviews/p09-r2-3bc01d21f.md` Backlog candidates; `runs/p09-driver.report.md` Backlog candidates 7.

## HOB-90 — rustix 1.1.6 `socket_peercred` has undefined behavior when the peer pid is invisible

**Where:** `bins/probe/src/driver.rs` `peer` and `docs/PROBE-PROCESS.md` §(d)-(e).

Linux reports pid 0 through `SO_PEERCRED` when the peer's pid is invisible from the probe's PID namespace (`pid_vnr`). rustix 1.1.6 decodes the `ucred` into `Pid(NonZeroI32)` after `assume_init`, so passing pid 0 to that decoder is undefined behavior. It is reachable when the probe runs in a private container PID namespace and a host or sibling-namespace client reaches a bind-mounted socket.

**Resolved by M3 B1:** `kernel::activation::peer_credentials_raw` reads the raw 12-byte credential once and returns the kernel's length. The probe checks length 12 and refuses a negative pid before constructing any rustix `Pid` or `NonZeroI32`; pid 0 becomes `pid: None` and the connection is still accepted. No peer socket calls rustix's decoded `socket_peercred`. At accept, `Peer` stores the server-side uid and an advisory pid/comm/cgroup label. `comm` requires valid UTF-8; the cgroup key is `(st_dev, inode)` and is present only for a `0::/…` path without a `..` component on the probe cgroup root's device. The label has no authorization, dedupe, rate-limit, quota or connection-cap weight. The lint pins the two audited unsafe expressions in `activation.rs`; tests cover pid 0, pid 42, truncated and negative credentials, invisible-pid acceptance, a gone peer, invalid UTF-8, a parent path and a different device.

Source: `runs/p09-driver.report.md` Backlog candidates 1; `reviews/p09-r1-26c204d42.md` BC1.

## HOB-91 — `max_rows` up to 4,096 is accepted but the default `max_block_bytes` fits only about 1,200 rows

**Where:** `bins/probe/src/config.rs` (`(1..=4_096).contains(&max_rows)`), `crates/serve/src/limits.rs`, `docs/WIRE.md`.

`limits.rs::worst_case_query_ram_is_derived_from_the_encoder_helpers` pins 1,024 rows at 890,624 bytes. Scaled with the same row shape, the default 1 MiB `max_block_bytes` is reached at about 1,200 rows (the report says 1,170). A configuration with `max_rows = 4096` and the default block size is therefore accepted at start-up and refused later, at block build time.

**Exit criteria.** The relation is enforced at start-up: a configuration whose `max_rows` worst-case block exceeds `max_block_bytes` exits 2 with one line naming both keys, using the same encoder helpers as the limits test, or the allowed `max_rows` range is derived from `max_block_bytes`. WIRE or the config docs state the relation. Tests: `max_rows = 4096` with the default block size is refused at start-up, and `max_rows = 1024` is accepted.

Source: `runs/p09-driver.report.md` Backlog candidates 2.

## HOB-93 — P-hostobs-09 residual doc and test nits

**Where:** `bins/probe/src/config.rs` (`parse_refusal`), `docs/PROBE-PROCESS.md` §(d), `hostobs/README.md`
section "Developing and debugging".

- `parse_refusal` asserts `text.contains(key)` on the whole refusal text. Today the serde messages never contain field names, so the test still fails on the regression, but `contains(&format!("key {key}:"))` pins the key slot exactly.
- §(d) is stricter than the kernel requires. A client in a descendant PID namespace is visible to the probe. The exact rule is that the probe's namespace must be the same as, or an ancestor of, every client's. "One shared namespace" stays as the simple form.
- The README sentence names `rs-20261124b` but keeps the "79 s" figure measured earlier with the pre-shim tool on the old image.
- Two edits left awkward line wraps: `README.md:144` ("…decoders, fixture") and `PROBE-PROCESS.md:276` ("Python suite. The test sends").

**Exit criteria.** `parse_refusal` asserts the exact `key <name>:` slot and every existing refusal case passes. §(d) states the ancestor rule beside the simple one. The README figure is replaced by a measurement taken on `rs-20261124b` (the P-09 round 3 `tools/dev test -p hostobs-probe` took 30.1 s), or the sentence names the image it was measured on. Both wrapped passages are re-flowed so no line breaks mid-phrase.

Source: `reviews/p09-r2-3bc01d21f.md` Nits 2, 3, 4, 5.

## HOB-94 — `current` before the first tick answers `internal`, but WIRE §4.7's live-block rule names `unavailable`

**Where:** `docs/WIRE.md` §4.7's **Live-block contents** paragraph (`:434-444`, the sentence at
`:443-444`) and §10 (`:1006-1011`), `bins/probe/src/live.rs`
(`ProbeBackend::current`, `:67-70`), `crates/serve/src/conn.rs` (`current_block`, `:948-961`),
`crates/serve/src/codes.rs` (`Code::ALL`, `:93`; the §10-set test, `:240-273`),
`crates/client/src/error.rs` (`ERROR_CODES`, `:30-54`), `crates/client/examples/watch.rs`
(`wait_for_tick`, `:176-190`; called at `:352`).

WIRE §4.7 says that only the seq-0 "no tick yet" state is `unavailable` (`:443-444`; §4.6 `current`,
`:406-410`, never mentions it), but §10's closed list has no such code, and PROBE-PROCESS §(b)
rule 3 (`:51`) requires the backend to answer `Unavailable` before the first tick. The two sides
cannot both be obeyed. The probe returns `BackendError::Unavailable` (`live.rs:68-69`) and the
serving core maps it to the only legal code, `internal` (`conn.rs:959`).

That answer is well formed, just wrong: `internal` is one of the 23 §10 names, and that list exists
in **three** copies, only one of them pinned:

- `crates/serve/src/codes.rs:93` (`Code::ALL: [Code; 23]`), pinned in order and length by
  `the_list_is_the_closed_set_of_section_10` (`:240-273`, its literal list at `:243-268`);
- `crates/client/src/error.rs:30-54` (`ERROR_CODES`), where `fatal_codes_are_a_subset_of_the_closed_list`
  (`:227-236`) checks only that the ten fatal names are contained, not the length or the order;
- `python/tests/fake_probe.py:26-31` (`ERROR_CODES`), iterated by
  `test_client_conn.py:171`; no test asserts its length, its order or that it equals §10.

**Impact.** The first client after a socket-activated start usually lands in the window:
`deploy/systemd/hostobs-observe.socket:8` sets `Accept=no`, so where the probe is not already
running that client starts it. LIVE-DEMO part (b) step 3 enables and starts the service, which
leaves such a client only on a host where the service is stopped or not enabled, or during
start-up. It is a race, not a certainty: the sampler publishes its first tick before its first
sleep (`bins/probe/src/sampler.rs:849-858`) and `main.rs:109` spawns it before `driver::run` at `:119`, so a start-on-demand probe closes the
window within one scan; a probe already sampling (the unit is `WantedBy=multi-user.target`,
`deploy/systemd/hostobs-probe.service:50-51`) has closed it for every later client. When the client
does land in it, `internal` is indistinguishable from a real server fault. The shipped `watch`
example works around it with a 30 s status poll (`watch.rs:176-190`, `:352`). `subscribe` is
unaffected: `registry.rs:266` keeps a subscription due across `Unavailable`, and §4.7 sends the
first BLOCK at the next due tick. The item must land before consumers (run-gate profiling, agctl,
thrashguard, topos) call `current`.

**Exit criteria.** In the next serve/WIRE package (P-13 or later), exactly one of:
- a minor-versioned `unavailable` code added to §10 (additive, §9.1) with a typed client error in
  `client::error`, and all **three** 23-name lists updated to 24 names: `crates/serve/src/codes.rs`
  and its §10-set test (`:240-273`, which must be extended), `crates/client/src/error.rs` (`:30`, whose
  test needs the new fatal-subset invariant checked against the longer list), and
  `python/tests/fake_probe.py` (`:26-31`, which has no test to update — add one that asserts its
  length and order against §10); or
- a defined `internal` `detail` for this state, for example `{"reason":"no-tick"}`, stated in §10's
  `detail` keys with a client-side check.
Either way a test drives a sequencer at seq 0 through `Call::Current` and asserts the new answer,
never a bare `internal`, and `watch.rs`'s `wait_for_tick` and `status_tick_seq` (both about 25 lines)
are deleted. The new answer must be produced by the sequencer, not by `FixedBackend`'s existing
`Unavailable` default for an unmapped selection (`crates/serve/src/backend.rs:250`, whose ownership
split is in `docs/PROBE-PROCESS.md:68-71`): that default is a test fake, so a test built on it would
assert itself. Deferring the answer is not an option: PROBE-PROCESS §(b) rule 3 forbids answering
"not yet" from the backend.

Source: `reviews/p11a-r1-6ee0643d4.md` section "Backlog candidate 3" (`:116-134`; the numbered
candidate 3 at `:150` is the different, `selftest` item), carried as candidate 1 in
`reviews/p11a-r2-dda3fe69f.md:68`.

## HOB-95 — The `selftest` lane never builds or runs the example tests

**Where:** `run-gate.toml` `[lanes.selftest]` argv (`:31`), `crates/client/examples/watch.rs`
(`#[cfg(test)] mod tests`, `:374-494`; seven tests at `:387-486`).

The lane runs `tools/cargo-offline.sh llvm-cov nextest --workspace --locked --offline --profile ci
--no-tests=fail --lcov …` with no `--examples` and no `--all-targets`, so cargo never builds the
example as a test target and its seven tests — `arguments_accept_defaults_and_explicit_values`,
`argument_errors_name_the_missing_or_bad_option`, `selection_is_embedded_without_reencoding`,
`interval_is_an_exact_multiple_of_the_tick`, `row_format_is_one_tab_separated_line`,
`a_non_measurement_never_renders_its_value`, `status_readiness_finds_the_tick_sequence` — run in no
lane. The `lint` lane's `--all-targets` (`run-gate.toml:13`) only lints them; a broken assertion in
one of these tests is invisible to every gate.

**Exit criteria.** In the package that next touches the `selftest` lane, the nextest command gains
`--all-targets` (or `--examples`), and the lane log shows the seven `watch` tests running (nextest's
`--list` count or the run summary), so a deliberately failing example test makes `selftest` red. If
the example enters the llvm-cov report, `coverage-floors.toml`'s `crates/client` floor is re-derived
from the new measurement, or the example is excluded with the exclusion stated there.

Source: `reviews/p11a-r1-6ee0643d4.md` Backlog candidates 3 and `reviews/p11a-r2-dda3fe69f.md`
candidate 2. The r1 line says "six" example tests; r2's line and the code say seven, and this entry
files seven.

## HOB-96 — The `conformance` lane never exercises the live demo

**Where:** `run-gate.toml` `[lanes.conformance]` (`:49-69`; the build at `:58` and the export at
`:63`), `python/tests/test_live_demo.py` (`FixtureLiveRun`, `:137-170`), `tools/live-demo.py`.

The lane builds `hostobs-probe` only (`run-gate.toml:58`) and exports only `HOSTOBS_PROBE_BIN`
(`:63`). Nothing builds the `watch` example or exports `HOSTOBS_WATCH_BIN`, so `FixtureLiveRun`
skips on its `skipUnless` guard (`test_live_demo.py:137-141`) in every gate; only the verdict unit
tests (`Verdict`, `:65-134`) run.

What that leaves uncovered is `tools/live-demo.py`'s own path over a real two-level run: its argv
handling, the harness it builds, the transcript it writes and the verdict it reaches. It is **not**
activation or signal handling in general: `python/tests/test_probe_socket.py` already runs a real
socket-activated probe, sends `SIGTERM`, asserts a clean exit 0 and the `closing shutting-down` EVT,
and (since the S2/S3 review) decodes the persisted events segment to assert the inferred `abandoned`
end; it hard-fails rather than skips when the binary is absent — in this same lane.

**Exit criteria.** `tools/live-demo.py` refuses with exit 2 when its container marker
`/usr/local/share/hostobs-Cargo.lock.registry-sha256` (`tools/live-demo.py:20`, check at `:301-302`)
is absent, while `FixtureLiveRun` asserts `returncode == 1` (`test_live_demo.py:168`). That marker is
already baked into the image every hostobs lane uses: `tester-unified-rust/Dockerfile:51` writes it in
the `cargo-tools` stage and `:92` copies it into the final image
(`tester-unified-rust/docs/CONSUMERS.md:87-89` names the same file). The lane change must therefore
keep that invariant checked rather than assume it: a lane that runs the newly enabled test must first
`test -s` the marker and fail with one named line if it is missing, so a future image change surfaces
as a lane error and not as a confusing `expected 1, got 2`. Then the lane builds
`-p hostobs-client --example watch`, exports `HOSTOBS_WATCH_BIN` beside `HOSTOBS_PROBE_BIN`, and
`FixtureLiveRun` is reported as run (not skipped) with its PASS/FAIL assertions holding. The lane's
`budget = "10m"` is re-measured with the extra build (HOB-89 already records that it was never
measured).

Source: `reviews/p11a-r1-6ee0643d4.md` Backlog candidates 4 and `reviews/p11a-r2-dda3fe69f.md`
candidate 3.

## HOB-97 — `watch`'s hello-derived interval default loses its reason and can refuse a legal hello

**Where:** `crates/client/examples/watch.rs` (`validate_interval`, `:152-163`; the comment and the
hello-derived arm, `:336-339`; the default, `:328-329`).

The reachable fault is the hello-derived default, not the `tick_ms == 0` arm:

- The default is the raw `hello.limits.tick_ms` (`:328`). A legal probe config may set `tick_ms` below
  `min_interval_ms`: `bins/probe/src/config.rs:247` accepts 100..=60000 while
  `crates/serve/src/limits.rs:296` fixes `min_interval_ms` at 1,000, so `tick_ms = 500` makes the
  derived default fail `validate_interval` (`:156-157`), and the hello-derived arm turns that into
  `ClientError::Protocol(ProtocolKind::BadReply)` (`:337-339`) with no message, exit 1.
- `tick_ms == 0` cannot arrive through this client at all, so the same arm's message loss is not a
  user-visible bug there: `watch` accepts only `observe` and `operator` (`:88-96`), both
  `serves_blocks()` (`limits.rs:114-115`), and the sampler refuses `tick_ms == 0` outright
  (`bins/probe/src/sampler.rs:831-833`) besides `config.rs:247`'s 100..=60000 range. What remains is a
  spec-comment defect: the comment at `:336` calls a zero `tick_ms` "a malformed server fact", although
  WIRE §4.4 defines 0 for levels that serve no block verb (`docs/WIRE.md:388-390`, which also reports
  `min_interval_ms` 0 for those levels; built at `limits.rs:400-403`).

No shipped config hits the reachable case (`tick_ms` 1,000 = `min_interval_ms`), so it is a client-side
robustness nit rather than a live defect.

**Exit criteria.** In the next example/client package: the hello-derived failure prints
`validate_interval`'s message to stderr before returning the client error, and the default becomes the
smallest multiple of `tick_ms` that is at least `min_interval_ms` (at most 60,000; if no such multiple
exists the refusal names the limit). The formula must branch on `tick_ms == 0` before dividing or
multiplying, so no panic or trap is reachable even though the shipped levels never send it. The
comment at `:336` is reworded to WIRE §4.4's rule for levels that serve no block verb, and the entry's
`tick_ms == 0` arm is then only that comment's concern. Tests: a 500/1,000 hello defaults to 1,000,
prints `interval_ms=1000` and exits 0; a 1,000/1,000 hello still takes `tick_ms` unchanged; an explicit
bad `--interval-ms` stays a usage refusal (exit 2) with the message printed; and a hand-built hello
pair with `tick_ms = 0` reaches the `tick_ms == 0` branch, prints
`this level does not serve subscriptions` and exits 1 without a panic.

Source: `reviews/p11a-r2-dda3fe69f.md` "Extras beyond the brief" (interval-error classification) and
its Backlog candidate 5.

## HOB-98 — P-hostobs-11/P-12 residual doc, lane-comment and coverage-header nits

**Where:** the five items below.

- (a) `python/reference/make_hub_fixtures.py:5` and `python/tests/test_hub_fixtures.py:10` still name
  `crates/proto/tests/hub_fixtures.rs`. P-12 moved that file to `crates/serve/tests/hub_fixtures.rs`,
  so both docstrings name a path that no longer exists.
- (b) five count-bearing lines in `run-gate.toml` are stale, and they mix two lanes. `:73` and `:117`
  say "four functional crates" about `assay-r1`, whose `source_roots` are seven roots — six crates plus
  `bins/probe/src` (`assay.toml:123-131`). `:167` and `:206` say "five judged crates" about `assay-r2`,
  whose `source_roots` are six `crates/*/src` roots (`assay.toml:301-308`, stated as six at `:212`).
  `:86` says "the 56 declared `src/*.rs` files" about `assay-r1`, whose `targets` (`assay.toml:137`)
  declares 61 (55 `crates/*/src` + 6 `bins/probe/src`).
- (c) `crates/serve/tests/hub_fixtures.rs:11` is 103 columns. The comment itself is **correct**: it
  points at `crates/proto/tests/golden_fixtures.rs`, which stayed in `proto` after the move. Only its
  wrap is the fault, and rustfmt does not rewrap comments, so `fmt --check` passes and it survives
  every lane.
- (d) `coverage-floors.toml:2-4` lists `serve` among the floors "measured on their own tests", but
  `:10-12` says `serve` takes `proto`'s 98/96 as its donor floor (`[crates."crates/serve"]`, `:37-39`).
  The header's first list and its closing sentence disagree.
- (e) `docs/LIVE-DEMO.md` never mentions `systemd-analyze security` or says which "OK-with-flags"
  entries a reviewer should expect. The VM evidence records the overall result
  (`runs/p11b-vm-demo.report.md:141`, `Overall exposure level for hostobs-probe.service: 1.8 OK`) and
  asks for the entry list.

**Impact.** Each is cosmetic or a reader hazard; none changes behaviour. (b) and (d) misdescribe what
the gates judge, which is the kind of stale comment a future lane edit trusts.

**Exit criteria.** (a): both Python docstrings name `crates/serve/tests/hub_fixtures.rs` (one line,
in a Python-scoped package, or P-18 if HOB-73 drops the generator first). (b): each line states its own
lane's number — `:73` and `:117` six functional crates, `:167` and `:206` six judged crates, `:86`
61 declared targets — or derives them from `assay.toml` rather than spelling them; the `56`
predates P5b-2b/P-09/P-10 (`assay.toml:24-28`), the `four functional crates` went stale in
P5a/P5b-1a (2026-11-18) when `crates/client/src` and `bins/probe/src` joined `assay-r1`, and only
`five judged crates` is a P-12 artifact. (c): the comment at `hub_fixtures.rs:11` is rewrapped under
100 columns with its path unchanged, proved by `fmt --check` plus a wrap check. (d): the
`coverage-floors.toml` header separates the inherited floors from the own-tests floors. (e):
`docs/LIVE-DEMO.md` §(b) names the expected ✗ entries from a fresh `systemd-analyze security` run
on the shipped units and the overall `1.8 OK`, so a reviewer can tell expected flags from policy
drift; the naming is backed by a recorded run, not by inference — the 17 `✗` entries and the
`1.8 OK` summary are now listed and cited to the run's transcript
(`.controller-state/hostobs/evidence/p11b-vm-20261124/transcript.txt:6336-6416,6418`).
`hostobs/CHANGES.md:199` also says "five judged crates"; it is a P5b-era record of the R2 lane, so
it is left alone unless the same package chooses to fix it.

**Status.** (e) is CLOSED by the P-hostobs-11(b) follow-ups: `docs/LIVE-DEMO.md` §(b) now lists the
17 expected `✗` entries with why each is deliberate, the `64 ✓` count and the `1.8 OK` score, cited
to the recorded run. (a), (b), (c) and (d) remain OPEN, unchanged.

Source: `reviews/p12-r1-3e8ce04b4.md` notes "Stale counts in `run-gate.toml`" and "Stale Python
docstrings"; `reviews/p12-r2-eb9151fd5.md` Nit 5 and new Nit 8; `reviews/p11a-r2-dda3fe69f.md`
candidate 4 (the `systemd-analyze` evidence request, which r1 makes at `:152`);
`runs/p11b-vm-demo.report.md` "Deviations", follow-up candidate 1.

## HOB-99 — The probe's self-overhead is unmeasured on native hardware with a release build

**Where:** `bins/probe/src/sampler.rs` (the per-tick walk and `probe.ticks_skipped`),
`bins/probe/src/live.rs:59` (`status.tick.scan_ms`), `docs/PROBE-PROCESS.md` (the missing budget
line), and the first native run of the shipped unit.

The only probe CPU figure that exists is a *debug* build under QEMU emulation:
`/system.slice/hostobs-probe.service` `cpu.usage_usec` rose 4,041,647 →
31,366,830 over 59 s (`evidence/p11b-vm-20261124/transcript.txt:240` seq=2 and `:6258` seq=61),
27.3 CPU-s in 59 s, a median 434 ms per 1 s tick, 95 % of `system.slice`'s 28.8 s in the same
window. The build was `Finished \`dev\` profile [unoptimized + debuginfo]`
(`evidence/p11b-vm-20261124/artifacts/build.stderr:32,34`), not the `--release` build the brief
asked for, and the guest ran under TCG. Nothing anywhere measures the probe's overhead on real
hardware with an optimised binary, and thrashguard and agctl will run `hostobs-probe` permanently.

**Impact.** A consumer cannot plan for a probe whose steady-state cost is unknown: a 434 ms
median per 1 s tick is 43 % of one core, and a release build on native hardware may be one to two
orders of magnitude cheaper or may be limited by the walk itself. The VM result must be read as
functional, not as a performance result.

**Measured (2026-12-10).** A release `hostobs-probe` ran natively (kernel `7.3.4+deb13-amd64`, no
TCG) in `tester-unified-rust:rs-20261124b` on r1002 as uid 1003, inside the container's own
cgroup-namespace root (`/proc/self/cgroup` = `0::/`), one entity `/`, 60 intervals at
`tick_ms = 1000`. The controller's recorded baseline: `cpu.usage_usec` for entity `/` (the
container cgroup, which holds the probe **and** both clients) rose 51,373,727 (seq 2) →
51,470,160 (seq 62), a delta of **96,433 µs**. For scale the S1 TCG guest measured 4,940,500 µs
over the same window: ~62× the scope-matched process figure below (the cgroup delta and the
process figure are different scopes and not interchangeable). The probe's own process
`(utime+stime)` delta and
`status.tick.scan_ms` — the figures this issue actually asks for — are printed beside it by the
new recipe, [`docs/OBSERVED-OVERHEAD.md`](docs/OBSERVED-OVERHEAD.md), and the controller records
the block its run printed beside this issue. The tool hard-codes none of these numbers.

**The block the recipe prints (2026-12-10, head `08f0de54f`, `HOB99_VERDICT PASS`).**
`HOB99_PROBE_PROC_CPU_USEC = 80000` over 60 intervals, i.e. **`HOB99_PROBE_CPU_PER_TICK_US = 1333`
— about 1.3 ms of probe CPU per one-second tick, ~0.13 % of one core**. The counter's quantum
bounds that: `SC_CLK_TCK = 100`, so the delta is 8 clock ticks and the per-tick figure is
1250–1417 µs. Four runs have printed 7, 8, 8 and 9 clock ticks (70,000 / 80,000 / 80,000 /
90,000 µs, per-tick 1166 / 1333 / 1333 / 1500 µs): they agree on the order of magnitude and
disagree on the digit, which is what a 10 ms counter gives, not a stability result.
`HOB99_SCAN_MS = 0` (one entity), `HOB99_TICKS_SKIPPED_VALUES = [0]`, `HOB99_STATUS_SEQ = 62`
(the last delivered tick, so inside the measured window). The container-cgroup figure beside it
(`HOB99_ENTITY_CPU_USEC`) was 92,135 µs, the extra being the two clients and the harness in the
same cgroup. `HOB99_SCOPE` for the recorded run:
`entity=/ entities=1 sampled-cgroup=/ block-contents=not-enumerated process=probe(pid=363)
pid-shape=exec-in-place spawner=363 attempts=1`. The resolver's first read named the probe here
(no race to catch); another run on the same recipe printed `observed_argv0=sh attempts=2`. The
controller's evidence (block, transcript, conditions) is
`.controller-state/hostobs/evidence/hob99-native-container-20261210/REPORT.md`.

The measured half is the **release build on native hardware in a container with one entity**,
which bounds the probe's per-tick cost over that one entity. The exit criteria's "at least 30 cgroups" half is
**still open and is a separate sub-item**: it needs the probe alone in its own cgroup on a host
(a systemd transient unit) so the per-cgroup walk cost and the probe-alone `cpu.usage_usec`
delta exist. `tools/hob99-overhead.py` is that sub-item's harness but refuses a shared tree
(exit 2), so the host variant must first provide the own-cgroup target; nothing here claims it.

**Exit criteria.** A release `hostobs-probe` (`--release`, recorded as such) runs natively on
r1002 or v1001 with at least 30 cgroups and `tick_ms = 1000` for 60 s:

- the unit's `cpu.usage_usec` delta over that window is recorded, in the same form as
  `transcript.txt:240`/`:6258` (two tick rows with their seqs), not as a summary only;
- the tick's `scan_ms` from `status` (`bins/probe/src/live.rs:57-60`) is recorded for the same
  window, so CPU time per tick and the walk's own duration can be compared;
- `probe.ticks_skipped` (`bins/probe/src/sampler.rs:390-391`) is shown as `0`, which is what a
  well-fed sampler reports (the VM run's own `probe.ticks_skipped` row is the counter, not this);
- a new cost section in `docs/PROBE-PROCESS.md` states the measured budget (µs of CPU per tick
  and per cgroup at `tick_ms = 1000`), so a later regression has a number to fail against.

Status (2026-12-10): the native release run satisfies the recorded-delta, `scan_ms` and
`ticks_skipped` bullets in a **single-entity** container cgroup (`docs/OBSERVED-OVERHEAD.md`);
the "at least 30 cgroups" tree and the per-cgroup budget line need the probe-alone own-cgroup
sub-item and remain open. `docs/PROBE-PROCESS.md` does not yet carry a cost section, because the
per-cgroup figure it should state does not exist until that sub-item runs.

Source: `reviews/p11b-final-opus.md` F1 and P1 (the probe's own cost, 27.3 CPU-s in 59 s, debug
build under TCG); `evidence/p11b-vm-20261124/transcript.txt:240,6258`;
`evidence/p11b-vm-20261124/artifacts/build.stderr:32`.

## HOB-100 — The next VM run must check the tightened verdict rules, the full model table, a reboot, a non-root operator member and the controller files

**Where:** the guest checker (`evidence/p11b-vm-20261124/scripts/guest-check-attempt5.sh`), the demo
selection (`crates/client/examples/watch.rs:22-23`, `--selection` at `:125-129`), the operator test
identity, and the absent explanation in `docs/LIVE-DEMO.md`.

Five gaps of the P-11(b) run, none of them a defect of that run:

1. **The guest checker is narrower than `tools/live-demo.py`.** `scripts/guest-check-attempt5.sh:276`
   accepts any line containing `blocks=60`, so it does not enforce the exact line shape;
   `blocks=600` itself is allowed by the lower-bound rule now, but a malformed line containing
   that substring still passes. It never asserts the close *reason*, counts distinct seq values
   without a rows-per-tick check, and does not require
   consecutive seqs, and the operator stream is checked only by exit status plus
   `grep -Fq $'closed\tblocks=1'` (`:361`), with no quality rules on its rows. A duplicated tick,
   a tick short by ten rows and a replayed seq all replay PASS (r1 N2, N2b, N3).
2. **One selection only.** The demo used `watch`'s default, so PSI, `io.stat`, `memory.stat`, the
   host `/proc` metrics and `probe.*` were never exercised (final review F2).
3. **No reboot.** The boot-time ordering of `systemd-tmpfiles-setup.service` vs
   `hostobs-observe.socket`/`hostobs-operator.socket` was asserted from `systemctl cat` and
   `AT_BOOT_*`, not from a second boot.
4. **Operator access was tested as root.** `:355-365` runs the operator watch as root; the
   contract says group membership is the access boundary, and no non-root member of
   `hostobs-operator` connected.
5. **The `absent` cells rest on the code path, not on the kernel's own witness.** Neither
   `cgroup.controllers` nor `cgroup.subtree_control` appears anywhere in
   `transcript.txt` (0 hits), so the `udev` half of the explanation is inferred from the
   hierarchical `pids.current=1` on its parent.

**Impact.** Each gap is covered in that run by content that was parsed independently, so the run's
verdict stands. What is missing is a *checker* that would catch the same regression next time, and
a run that exercises the rest of the model table. A future reuse of the checker inherits a
verdict that can pass a transcript it should reject.

**Exit criteria.** The next VM run, with the same exact-name and teardown discipline:

- its checker asserts the exact `\t`-anchored `closed\tblocks=N\treason=unsubscribed` form
  with an integer block count at least the requested ticks (60 observe, 1 operator). Every tick
  line in both streams must be a full client row with non-empty entity, metric, value and quality;
  every quality is one of the eight WIRE codes, and every non-`ok` quality has the value
  `<not-measured>`. `assess()` applies those rules to every row of both streams: `row_rules()`
  requires a value and quality for each metric row, rejects unknown quality codes, and rejects a
  value other than `<not-measured>` for a non-`ok` quality; `full_row_form()` rejects a missing
  or empty entity, metric, value or quality on any tick line. It also checks consecutive observe
  sequences, exactly one operator sequence, unique `(entity, metric)` pairs in every tick block,
  equal observe row counts on a quiet target, the allowed live close reasons, and at least one
  entity whose good `cpu.usage_usec` value increases from its first to last observe sequence;
- `hostobs-watch --selection` is given the full model table, so every registered metric appears
  in at least one tick's columns (a tick with a shorter column set fails);
- one reboot happens with the units enabled, and the transcript shows all three sockets active
  before the first connection after that boot; the observer socket completes one `hello`;
- a non-root identity in `hostobs-operator` completes one tick and a non-root identity outside
  the group is refused, both recorded as exit codes;
- `cat /sys/fs/cgroup/cgroup.controllers` and `.../cgroup.subtree_control` are captured for `/`
  and for each cgroup that carries an `absent` cell, so `docs/LIVE-DEMO.md`'s `absent` table is
  shown by the kernel rather than inferred (final review F7).

**Closed 2026-12-12 by two runs.** The first run (below) satisfied the verdict, boot, identity and
root-controller criteria; the third run (HOB-131) witnessed criterion 2 (53 dense columns on 60
consecutive ticks) and criterion 5's per-cgroup controller capture. A VM
run on v1001 (Debian 13 cloud image, kernel 6.12.121, product from `33d9cda78`) installed the
shipped units, rebooted once, and measured the rest: the verdict stream is `assess()`'s
(`tools/live-demo.py --assess-transcript`, `ASSESS PASS`, 60 ticks × 45 columns, transcript
sha256 `49e659a6…` verified against the guest's own declaration); the three sockets entered
`active` at 08:42:27 with this unit's first read reporting `now=08:42:30` (the phase began
08:42:29), before any connection; a non-root
`hostobs-operator` member completed one operator tick (`exit 0`) while a non-root non-member
was refused (`exit 1`); and `cgroup.controllers`/`cgroup.subtree_control` were captured for
`/` (`cpuset cpu io memory hugetlb pids rdma misc` / `memory pids`). The same run answered
`resource-limits/1` on a real systemd body: a running unit with an authored fragment returned
its control group, slice chain and live memory/PSI facts; a loaded-but-inactive unit returned
`unit-not-running`; an unresolvable name returned `unit-unresolvable`.

What the run also produced, and what it could not: **nine of the model table's 55 names yielded
no column** — `cpu.busy_pct`, `zswap.*`, `ksm.*`, `memevl.oom_kill`, `probe.resets` (HOB-129).
Criterion 2's "every registered metric appears in every tick's columns" did **not** hold at
`33d9cda78`. HOB-129 closes that gap in tree: the sampler now serves the 53 non-derived names,
the drift test compares the two tables in both directions, and `derived.cpu_pct` is the one name
without a column by WIRE §4.7's own rule. No run since then has measured a host, so criterion 2
was **satisfied by construction and not yet witnessed** at the time of that run; the third run
(**HOB-131**, 2026-12-12, `.controller-state/sessions/vbpub-hostobs-20261128T213401Z-3581770/evidence/hob131-vm-20261212/REPORT.md`) has since witnessed it: a
53-name request produced **53 dense columns on every one of 60 ticks**, and the per-cgroup
controller capture ran for seven named cgroups plus every cgroup the kernel exposes (36 rows),
with 27 entities in the stream carrying an `absent` cell — arithmetically the root plus the 26
cgroup entities of the separately requested stream, where `absent` is what WIRE §4.7 makes host
facts on every non-root row, so that count is a shape, not a finding; the capture's real witness is
`CGROUP_CAPTURED=7` with the kernel's own 36 `CGROUP_ROW` lines. Criterion 2 and criterion 5's
per-cgroup half are therefore **closed**; what remains open below is only the harness notes.

The run split the table rather than asking for every name on every entity. That is a harness
decision — nothing in the run forced it (no refusal is recorded anywhere), it is not `max_rows`
(which bounds **entity rows**: a 36-entity all-entity selection was served, `current seq=75
rows=36`), and its magnitude is arithmetic: the subtree watcher's 936 `tick` lines per tick
already carried a judged transcript of 1,249,322 bytes, and the unsplit 36-entity × 45-column ×
60-tick stream is ~97,000 tick lines, an order past the ~250 KB serial-console burst the harness
drops (below). A 54-name request on the root row
produced **45 columns** per tick; a 44-name request on `/system.slice` and its descendants — 7 of
those names are host-scope, so it is not a cgroup-scope-only request — produced **36 columns** and
**26 entity rows** per tick, 936 `tick` lines each. The units matter: 45 and 36 are served
columns, 26 is the entity count. `derived.cpu_pct` alone yielded a block of `rows=36 columns=0`
(no column for it, WIRE §4.7 witnessed).

Criterion 5's per-cgroup half was not captured: the guest's absent-cell detector failed with
`awk` syntax errors (five messages in the transcript, on its "line 4" and "line 6"), while the
transcript itself shows an `absent` cell on `/system.slice/systemd-udevd.service/udev` — so that
capture stays open with HOB-129's run; `derived.cpu_pct` was requested alone and yielded a
block of `rows=36 columns=0` (WIRE §4.7's "derived metrics are not produced", witnessed rather
than assumed); and `cpu.max`
quota/period came back `unsupported` on this guest, which is the host's own answer rather than
a defect.

Harness facts measured the hard way, recorded so the next run does not pay for them again:
`systemctl daemon-reload`/`enable` called from inside a cloud-init unit deadlocks (two attempts
stopped there); a backgrounded reboot child is killed with the cloud-init unit's cgroup, so the
reboot needs `systemctl reboot`, and `reboot` is at `/bin/reboot`, never `/usr/bin/reboot`; the
serial console silently drops a ~250 KB tick stream while the guest keeps running, so the
transcript travels gzipped-base64 at 76 columns with a declared byte count and sha256, and the
host refuses a hash mismatch rather than trusting a short transcript; and `vm-lab` guests sit
on QEMU's slirp (`10.0.2.2`), so there is no route back to a host listener.

Source: `reviews/p11b-final-opus.md` F2, F5, F7; `reviews/p11b-r1-evidence.md` N2, N2b, N3 and
"Follow-up candidates"; `evidence/p11b-vm-20261124/scripts/guest-check-attempt5.sh:276,361`.

## HOB-129 — Nine registered model metrics are never served, so the model table and the selection disagree

**Where:** `crates/model/src/metric.rs` (55 `declare` calls at filing — 54 after
`probe.resets` left, see the closing note — one of them `Source::Derived`) and
`bins/probe/src/sampler.rs` (`METRIC_MAPPINGS`, the table `supported_metrics` reads).

**Measured (2026-12-12, HOB-100 VM run):** a selection naming all 54 non-derived registered
metrics returned 45 columns on every tick. Nine registered names never produced a column on
that guest: `cpu.busy_pct`, `zswap.enabled`, `zswap.max_pool_percent`, `zswap.pool_bytes`,
`zswap.stored_bytes`, `ksm.run`, `ksm.pages_sharing`, `memevl.oom_kill` and `probe.resets`.
`derived.cpu_pct` is the tenth and is expected (WIRE §4.7: derived metrics are not produced).

**Why it matters:** a consumer that reads the model table to build a selection — which is what
`docs/LIVE-DEMO.md` now tells it to do — gets a selection whose columns silently shrink. The
same class as the four copies of the error-code list: two tables that must agree, with no
comparison between them. `supported_metrics` fails loudly only when a **mapping** has no
registration (`registry.get(name)`), never when a **registration** has no mapping — which is
exactly the direction the nine fall in.

**Exit criteria.** One test compares `sampler_baseline()`'s (`crates/model/src/metric.rs:665`)
registered names against `METRIC_MAPPINGS` and names both directions (`registry-only` vs `sampler-only`, the derived name excepted by its
`Source`), so a registration without a mapping and a mapping without a registration are both
red; or the nine are declared deliberately unmapped with a reason in the table itself, and the
comparison asserts that set exactly. `docs/LIVE-DEMO.md`'s full-table paragraph then says which
of the table's names a selection actually resolves.

**Closed 2026-12-12.** The drift is a test:
`the_registry_and_the_sampler_publish_one_set_of_names_in_both_directions`
(`bins/probe/src/sampler.rs:1283`) compares the registered names with `METRIC_MAPPINGS` as sets
and fails naming `registry-only` and `sampler-only` separately, `derived.cpu_pct` excepted by
its `Source`. The sampler now serves the eight remaining names: `cpu.busy_pct` from its own two
`/proc/stat` readings, the four `zswap.*` facts from `/sys/module/zswap/parameters` and
`/sys/kernel/debug/zswap`, `ksm.run`/`ksm.pages_sharing` from `/sys/kernel/mm/ksm`, and
`memevl.oom_kill` from the cgroup's own `memory.events.local`. `probe.resets` is un-declared
because the daemon has no reset event to count: the sampler's counters are
`probe.cgroups_skipped`/`probe.ticks_skipped` and the events ring's `displaced` is event loss
with no path into the sampler, so a stub zero would be a fabricated measurement. The table
therefore declares 54 names and the sampler serves 53, one column each, with `derived.cpu_pct`
the expected exception. The drift test compares tables; the new readers are exercised through
`MemFs` fixtures — a few tests also drive `RealFs` over the committed fixture trees. **A guest has
since answered them** (HOB-131, third VM run 2026-12-12; `.controller-state/sessions/vbpub-hostobs-20261128T213401Z-3581770/evidence/hob131-vm-20261212/REPORT.md`), each in the state
`D-HOB129-1` predicts, **on the root row** (WIRE §4.7 makes host facts root-only): `cpu.busy_pct`
`ok` from the first published tick, `ksm.run`/`ksm.pages_sharing` `ok = 0` with KSM present and
switched off, four `zswap.*` `unsupported` (no `/sys/module/zswap/parameters` and no debugfs
directory on that cloud kernel), `memevl.oom_kill` `absent`. The page-size read is still exercised
only at 4096 on a host; the zswap value path (`pool_bytes`, `stored_bytes × AT_PAGESZ`) is only
unit-tested (HOB-132).

**The guard's own red, recorded.** Two demonstration commits showed it on 2026-12-12:
`1999dbcb0` deleted exactly one `METRIC_MAPPINGS` row for a declared name (`cpu.system_usec`;
not `zswap.pool_bytes`, which two sampler tests assert and whose panics the lane's fail-fast
could schedule ahead of the guard), and `d19333c15` restored it verbatim. The controller's
`selftest` lane at `1999dbcb0` (`rgw-selftest-20261212T104637-v1001`) printed the registry-only
assertion alone:

    the registry declares names with no METRIC_MAPPINGS row, so they never become a column: ["cpu.system_usec"]

`291/1280 tests run: 290 passed, 1 failed, 0 skipped`. The earlier red-first commit
`90338f39b` did **not** show this guard: it added a sampler-only name (`ksm.runs`), which makes
`Sampler::new` refuse at startup, and fail-fast stopped after three other sampler fixtures
panicked — the drift test never ran and 996 of 1269 tests were not run. That commit is a
startup-refusal demonstration only; the guard's red is the demonstration above.

## HOB-101 — `watch` prints the client's own loop count in its `closed` line

**Where:** `crates/client/examples/watch.rs:307-317` (`read_subscription`), and
`tools/live-demo.py:147-167` (the `close_line` rule that asserts this form).

`watch` prints `closed\tblocks={}\treason={reason}` with `subscription.received()`
(`watch.rs:315`), which is the client's own count of BLOCK frames it read
(`crates/client/src/streams.rs:177-179`). The server's END carries `blocks` and `dropped`
(`crates/client/src/streams.rs:20-25`), and the client has already checked that its own count
equals `end.blocks` (`crates/client/src/client.rs:880`), so printing the loop count makes the field
tautological and leaves END `dropped` (the blocks the server dropped for a lagging client,
`streams.rs:184-190`) invisible in every demo transcript. During `unsubscribe`, blocks that arrive
while the client waits for its reply are counted too (`crates/client/src/client.rs:550-558`), so
the printed count may exceed the requested ticks; the live-demo verdict requires an integer count
at least as large as requested, not equality to the request. The VM run's
`closed\tblocks=60\t...` therefore records the client's count, which it checked against END
`blocks`, but does not expose END `dropped`.

**Impact.** A consumer or reviewer cannot see a subscription's drops from the example output, and a
demo verdict that keys on `blocks=` is checking the client against itself. The fix is one print
change plus the rule that reads it; no wire change.

**Exit criteria.** `watch`'s `closed` line prints the END's `blocks` and `dropped` from
`StreamEnd` (both `u32`), with the reason as today, and a unit test in the example's tests makes a
scripted END whose `blocks`/`dropped` pair differs from the loop count and asserts the printed line
carries the server's numbers. `tools/live-demo.py`'s `close_line` and its test fixture
(`python/tests/test_live_demo.py`) accept and assert the new field in the same package, so the
verdict and the example cannot disagree about the line's form.

Source: `reviews/p11b-final-opus.md` F6 (print the server END `blocks`/`dropped`);
`evidence/p11b-vm-20261124/transcript.txt:6312`; `crates/client/src/client.rs:880`,
`crates/client/src/streams.rs:177-189`.

## HOB-102 — Freeze state is not a sampled metric

**Where:** `crates/kernel/src/cgroup.rs`, `crates/model/src/metric.rs`, `bins/probe/src/sampler.rs`.

**Problem.** The probe sampled no freeze state, so a reader could not check a freeze or thaw event
(thrashguard reports them best-effort) against the cgroup's own `cgroup.freeze` and `cgroup.events`.

**Status.** Fixed by M3 package B8: the sampler publishes `cgroup.freeze`, `cgevents.frozen` and
`cgevents.populated` as last-only state metrics; an absent or unreadable file never renders as a
measured `0`. Fixture tests cover the parsers and one sampler tick.

**Open.** No run has shown these columns for a frozen scope on a real host.

**Exit criteria.** One recorded VM run in which a frozen scope shows `cgroup.freeze` 1 and
`cgevents.frozen` 1, and 0 for both after the thaw, with the kernel files captured beside the ticks.

## HOB-103 — Server-side effective CPU time needs the M5 window verbs, not an M3 package

**Where:** `crates/serve/src/verbs.rs`, `crates/model/src/metric.rs`, WIRE §4.13, and
`thrashguard/DESIGN.md` §4b.

The current model publishes raw `cpu.usage_usec` and the freeze-state metrics, but it has no
per-window effective CPU result. The verb table marks `resource-limits`, `window-open` and
`window-close` as reserved and unserved; `events` and `spans` are served at observe and operator
levels (`crates/serve/src/verbs.rs:99-100`). A consumer that needs effective CPU time cannot
obtain the M5 `window/1` attribution result: `window-open` and `window-close` are reserved and
unserved, so no server-side window is joined to freeze/thaw events at this head.

**Impact.** Computing `effective_cpu_s = cpu_s` and `effective_wall_s = wall_s - frozen_seconds`
requires the window's cgroup incarnation and freeze/thaw events matched on `boot_id`,
`cgroup_id` and `seq`. Without those events, `frozen_seconds` is unknown, never zero; treating it
as zero would overstate effective wall time.

**Exit criteria.** The M5 `window/1` path returns `effective_cpu_s` and `effective_wall_s` with
`frozen_seconds: u64|null` and quality per value. Matching events subtract the frozen interval;
no matching events return `null` and `unknown`, not `0`. The relation is stated in WIRE and
`docs/DESIGN-GUIDE.md`; tests cover a frozen interval spanning a window and an interval with no
events. cgprofiled retires only after this verb is served on both hosts.

Source: operator decision 2026-11-26; PLAN-M3-carve.md HOB-103; `thrashguard/DESIGN.md` §4b.

## HOB-104 — CPU model is not a metric, and Geekbench records never enter hostobs

**Where:** `crates/model/src/metric.rs` (`Unit` and the registry),
`crates/model/src/value.rs` (`Value`), `crates/serve/src/verbs.rs` (`host`), and WIRE §4.13.

The current metric value types are numeric (`u64`, `i64` and `f64`), and the registry has no CPU
model or Geekbench metric. The `host` verb is reserved and unserved. Raw CPU time already exists
as `cpu.usage_usec`; a CPU model string belongs in a future `host/1` reply, not a metric column.
The score and baseline in a CPU record must come from the host's install-time record rather than
being invented by hostobs.

**Exit criteria.** `host/1` returns `cpu.model` as a string of at most 128 characters and
`logical` as `u32`, with quality codes, in the package that declares the WIRE key. No Geekbench
major, score or baseline appears in a hostobs metric, verb, config key or fixture. Consumer docs
state that a host record supplies the score and baseline, and a host without one contributes raw
CPU seconds plus its model only.

Source: operator decision 2026-11-26; PLAN-M3-carve.md HOB-104; `docs/WIRE.md` §4.13.

## HOB-105 — A containerized assay has no designed path to the host socket

**Where:** `hostobs/run-gate.toml`, `hostobs/assay.toml`, the core run-gate launcher, and
`docs/CONSUMERS.md`'s `cgroup_id` consumer instructions.

A containerized assay needs access to the host observer socket and its group, plus the host
cgroup path and `(dev, inode)` key for the candidate. The registered hostobs lane config does not
declare a host-socket mount or pass that host key into the container; the live-demo launcher
accepts a cgroup root but does not hand a host cgroup key to a container. A container-local
`stat` has no documented relationship to the host key.

**Exit criteria.** A gate lane declares its access method and its verdict names the resource
source and state. The launcher passes the host cgroup path and key into the run. The cgroup
namespace relationship is verified by a VM test before docs make any claim about a
container-local `stat`. The socket remains a plain Unix socket behind the declared mount and
group, and hostobs resolves selectors against published rows.

Source: assay q308; PLAN-M3-carve.md HOB-105; WIRE §5.1; thrashguard D15.

## HOB-106 — Full issuer-cgroup attribution waits for a consumer that needs provenance

**Where:** `bins/probe/src/driver.rs` (`peer`), `crates/serve/src/conn.rs` (`Peer`),
`crates/store/src/events.rs` (`Event::issuer`), and WIRE §4.12.

At accept, the driver reads raw `SO_PEERCRED` into `Peer { uid, pid, comm, cgroup }` (M3 B1).
`comm` and the cgroup `(st_dev, inode)` are an advisory label read from `/proc` after accept: the
label can describe another process and carries no authority. The event store accepts an issuer
string from its caller and does not verify that it names the peer's sampled cgroup. The `events`
verb is served, but `annotate` derives the issuer from server-side `SO_PEERCRED` uid and stores
`pid`, `comm` and cgroup only as an unverified peer label; no served path verifies issuer↔cgroup
provenance.

**Impact.** A client-written subject or an unverified peer label must not be treated as proof that
an event belongs to a sampled cgroup. Consumer authorization and telemetry attribution remain
separate until hostobs can verify their relationship.

**Exit criteria.** Before a consumer authorizes an action by issuer cgroup, it states the policy
and hostobs establishes a verified relationship between the issuer and claimed `cgroup_id`. A
disagreement is a closed refusal, and WIRE replaces its unverified-label rule with the verified
rule. This is a future consumer package, not an M3 package.

Source: operator ruling 2026-11-26; PLAN-M3-carve.md HOB-106; WIRE §4.12 and plan v4 §C.4.

## HOB-107 — Inferred span ends lose the initiating event's event/1 fields

**Where:** `crates/store/src/events.rs` (`SpanTable::abandon_issuer`).

`abandon_issuer` previously created the inferred end through `Event::new`, which dropped the
initiating `OpenSpan`'s `span`, `uid`, `peer`, `ctx` and `attrs`; the generated event also had
`real_ns = 0`. M3 B5 now constructs inferred ends from the `OpenSpan` through one helper, copies
its identity and event fields, and takes `real_ns` from the caller. The probe's connection-close
path uses that helper through the connection span table.

**Impact.** The first B5/B7 production caller cannot persist an inferred `abandoned` end with
event/1 until those fields are carried over.

**Status.** Resolved in M3 B5. A payload test proves the event/1 encoding retains the initiating
identity and the caller's real time.

Source: M3 B4 r1 L5; PLAN-M3-carve.md §C.4.

## HOB-108 — Build the writer thread when measured seal stalls exceed one tick interval in practice

**Where:** `bins/probe/src/live.rs` (server-thread append), `bins/probe/src/driver.rs` and
`docs/PROBE-PROCESS.md` §(a)–(b).

M3 B5 appends events synchronously on the server thread. A segment-seal append can fsync and stall
the turn, delaying every reply and subscription tick. The probe now measures each append with an
injected monotonic clock and logs the sealed segment and stall duration. No writer thread is
justified until real measurements show stalls longer than the configured tick interval in practice.

**Exit criteria.** Build the writer thread when measured seal stalls exceed one tick interval in
practice. The events ring and span table stay on the server thread after that change. HOB-92 lands
first so the internal shutdown path has the required signal behavior before writer ownership is
introduced.

**Evidence status (2026-12-12).** The precondition is met: HOB-92 closed in S3 (`de7919732`, the
signalfd stop path). The criterion itself is still **unmeasured**, and not for want of traffic: the
probe prints one line per sealed append (`bins/probe/src/live.rs:730`, `seal_stall_line`, fed by the
injected clock at `:104`) with **no threshold**, but no recorded run has ever kept the probe's
stderr. `.controller-state/hostobs/evidence/s1-vm-20261209/serial-transcript.txt` (161 KB) and
`evidence/hob99-native-container-20261210/{out4,out5,out6}/transcript.txt` contain **zero**
`hostobs-probe:` lines, so neither the S1 VM run nor the three HOB-99 live runs can answer this.
An append seals only when it reaches the segment's own bound (`record_event` → `AppendOutcome
{ sealed }`); `seal_all` at stop (`:470`) reports failures only, with no elapsed time. The next step
is therefore a run that keeps probe stderr (journal or a redirected file) across at least one
rotation — an ad-hoc container on a test host, which needs the operator's word — not a code change.
Do not build the writer thread from a stall the probe has never printed.

Source: M3 B5 operator decision, 2026-11-26.

## HOB-110 — Accepted point has no idle-arm test

**Where:** `crates/serve/src/conn.rs:939`.

An accepted `point` is required to leave the idle timer armed, but no test observes the idle close
after a point. The broken variant increments `open_spans` for a point and leaves the observer
connection alive without a span.

**Exit criteria.** Add a `Conn` fake-clock test that accepts a `point`, advances to `idle_ms + 1`,
and asserts `Code::Idle`.

Source: M3 B5 r2.

## HOB-111 — Probe driver test cannot distinguish idle from EOF close

**Where:** `bins/probe/src/driver.rs:1162-1250`.

The EOF/idle test cannot tell an idle close from an EOF close, and its eventfd wait is unbounded.
The inferred end timestamp can match either path, so the test does not prove that a server turn
closed the still-connected client at its idle deadline.

**Exit criteria.** Use the t1/t2 two-connection construction and a bounded eventfd wait.

Source: M3 B5 r2.

## HOB-112 — Lasting eviction fault repeats a note in both note rings

**Where:** `crates/store/src/tier.rs` (`report`) and `crates/store/src/store.rs` (`keep_notes`).

A lasting eviction fault can append the same note to both note rings on every append, against
`notes()`'s documented once-each behavior. Repeated copies can crowd out other tier notes while
the same fault episode continues.

**Exit criteria.** Skip an equal note already held and add a two-append assertion that `notes()`
holds the note once.

Source: M3 B5 r2.

## HOB-113 — Failed quarantine removal logs a false recovery

**Where:** `bins/probe/src/live.rs:136-160`.

A failed quarantine removal is treated like a recovered segment eviction episode, so the probe
can print that eviction succeeded again while the quarantined file remains on disk.

**Exit criteria.** Drive the episode only from the segment note and print the quarantine note once.

Source: M3 B5 r2.

## HOB-114 — Real-probe event values lack a complete kind/key/time oracle

**Where:** `bins/probe/tests/live_backend.rs` (production `events` backend acceptance).

The live-backend test pins selected event fields but has no oracle for a real-probe kind/key and
timestamp value set beyond the fields H6 already pins. A mapping regression could preserve the
field names while returning the wrong values or relationship between monotonic and wall time.

**Impact.** A production backend regression in this event value mapping could pass without a test
that checks the complete expected value set.

**Exit criteria.** Add a deterministic production-backend assertion for kind, key, `t_mono_ns` and
`real_ns` values and their relationship.

Source: M3 B6 review round 2.

## HOB-115 — The events backend seam copies a page and sentinel

**Where:** `crates/serve/src/backend.rs` and `crates/serve/src/conn.rs` (`Backend::events`).

The backend returns a cloned `EventWindow` containing up to `limit + 1` items so `conn.rs` can
derive a continuation cursor from the sentinel. A typed page carrying `next_ordinal` would avoid
copying the full page and sentinel across the seam.

**Impact.** Each events request performs an avoidable page allocation and clone at the serving
boundary.

**Exit criteria.** Replace the cloned page/sentinel convention with a typed page and explicit
`next_ordinal`, preserving ordering, cursor and reply-cap behavior.

Source: M3 B6 review round 2.

## HOB-116 — Events reply-length arithmetic is duplicated

**Where:** `crates/serve/src/conn.rs` (`events_reply_len`) and `crates/serve/src/encode.rs`.

The two modules independently account for the REP envelope length. A future envelope change could
make a legal events page appear to exceed the reply cap and produce `internal`.

**Impact.** Duplicated wire-size arithmetic can diverge from the actual encoder and refuse a page
that fits.

**Exit criteria.** Provide one shared reply-length helper used by both the events page trimmer and
the REP encoders, with tests covering binary and JSON envelope sizes.

Source: M3 B6 review round 2.

## HOB-117 — The events cursor digest is not authentication

**Where:** `crates/serve/src/conn.rs` (`events_digest`, `parse_events_cursor`).

The cursor digest binds a continuation to its epoch and query arguments; it is not a secret or a
tamper-resistant authenticator. A tamper-resistant cursor would need a keyed MAC over the version,
epoch, query digest and ordinal, with a key whose lifetime and rotation match the probe process.
No current consumer requires cursor authenticity.

**Impact.** A client can construct or alter a cursor; the digest must not be treated as an access
control or integrity boundary.

**Exit criteria.** Keep the cursor explicitly documented as argument binding unless a consumer
requirement emerges; if authenticity is required, define key ownership, lifetime and rotation and
verify a keyed MAC before serving the continuation.

Source: M3 B6 review round 2.

## HOB-118 — A legal derived span exceeds the 9,800-byte page-item ceiling — Resolved by D-118

**Where:** `crates/serve/src/encode.rs` (`push_span_item`) and WIRE §4.10.

The current event limits allow quotes in names/keys and 128-byte context values, 256-byte attribute
values, 64-byte code values, and 15-byte peer `comm`. JSON must escape each quote, and a span
contains both the begin and end attributes. Event names also obey the lowercase event-name grammar.
The corrected legal explicit-end maximum fixture encodes to 11,418
bytes, including the largest mintable span id (`u64::MAX - 1`). D-118 rules that §5.1's
density claim is per verb: `events` remains ≤ 9,800 B / ≥ 46 per page, while `spans` is measured
at 11,418 B; bare arithmetic gives 40 items, and complete binary/JSON pages hold exactly 40. No wire
limit or representation changed.

**Impact.** The event item ceiling cannot describe a derived span that carries both endpoints'
attrs. Truncating or omitting fields would violate the exact item contract.

**Exit criteria — met.** D-118 records the per-verb density ruling. The legal worst-case oracle
asserts that the encoded item is exactly 11,418 B and > 10,000 B at today's limits, that bare 448 KiB
arithmetic gives 40 items, and that binary and JSON pages carry exactly 40 items and end early with
`next`, without answering `internal`. The fixture is legal under current limits, so a future field
or limit change that changes 11,418 B fails until the number is deliberately raised. The legal inferred-end
variant measures 11,291 B with no end code and `inferred=true`.

Source: M3 B7 counterexample, `worst_legal_span_counterexample_exceeds_the_9800_byte_contract_ceiling`;
ruling D-118; oracle `worst_legal_span_item_density_is_capped_at_its_measured_worst_case`.

## HOB-119 — Production-entry scan/allocation and inferred-end shape oracles are missing

**Where:** `bins/probe/src/live.rs:420-430,458-462,468-531,758-814`;
`crates/serve/src/conn.rs:2134-2224`; `crates/store/src/annotate.rs:287-320,713-778`;
`crates/store/src/events.rs:417-431,898-916`.

At `9eea9dc84`, the scan/allocation test calls `spans_from_events` with a closure over a `Vec`
(`live.rs:758-814`); production enters through `ProbeBackend::spans` → `spans_from_ring` →
`spans_from_events` (`live.rs:420-430,458-462,468-476`). A restored per-begin
`ring.with_ordinals().find(...)` in either outer function, or extra materialization there, can
leave the helper counter green. The M3 B7 r2 review identifies this production-path oracle gap in
Finding M and backlog candidates; the r3 “Nit, not blocking” paragraph says the outer entry point
remains uncounted. This is a static reading of the current code and those review records.

The density guard already asserts the explicit fixture encodes to exactly 11,418 bytes, the
inferred variant to 11,291 bytes, and that each binary and JSON reply carries exactly 40 items
under the 448 KiB cap (`conn.rs:2134-2224`). Production has explicit and inferred end paths: an
explicit end may carry or omit `code` and supplies its own attrs; an inferred end omits `code` and
copies the begin's identity, ctx and attrs (`serve/src/args.rs:828-839`,
`store/src/annotate.rs:241-256`, `store/src/events.rs:417-431,898-916`). The coded explicit end is
already pinned end-to-end elsewhere (`live_backend.rs:1191-1197,1249-1258`). The remaining gap is
that no test asserts on the production inferred-close path (`Annotator::connection_closed` →
`OpenSpan::inferred_end`) that the stored or spanned end has `code` absent and that it is not
copied from the begin. The density guard's inferred variant alone does not assert this production
behavior. The M3 B7 r2 review Finding H and first backlog candidate identify this remaining
regression guard. The existing byte and item-count assertions are not alleged to be wrong.

**Impact.** The current helper-level counter cannot detect a scan or materialization regression
added at the production entry point, and the measured lengths do not alone pin the production
inferred-end code rule. D-118's density values are settled and must not be re-measured.

**Exit criteria.**

(a) The production-entry scan/allocation oracle uses `cursor = None`, a corpus of at least 64
eligible begin/end pairs, and `limit = 1`. Through `ProbeBackend::spans` → `spans_from_ring` →
`spans_from_events`, it asserts exactly two full ring iterations (one selection pass and one
end-map pass), at most `2N` event visits for `N` stored events, at most two retained begin
references, two end-map entries, and two materialised `SpanItem`s (`limit + 1` lookahead). A
`#[cfg(test)]` counting iterator factory threaded from the production entry must observe both
`spans` and `spans_from_ring`; it is compiled out of release builds. A cursor case is a second
criterion because it adds a separate ordinal-lookup pass (`live.rs:599-606`), and is not part of
this bound. As a counterexample, re-introducing a per-begin `ring.with_ordinals().find(...)` in
`spans` or `spans_from_ring` must make the oracle red.

(b) The production inferred-end shape criterion exercises a begin carrying a code (or a begin
request supplying one), then disconnects and reads spans. It asserts the stored/spanned end has
`end.code == null`, `end.inferred == true`, and `end.attrs` equal to the begin's, proving the code
was not copied. It also asserts an explicit end keeps its own code; the coded explicit production
end is already pinned at `live_backend.rs:1191-1197,1249-1258`.

**Not open:** The §5.1 nonempty-page wording was recorded and closed by B7 commit `30ed3bba6`;
WIRE §4.10 states the empty-window case.

Source: M3 B7 reviews `.controller-state/hostobs/reviews/m3b7-sol-r2.md` (Findings H and M;
Backlog candidates) and `.controller-state/hostobs/reviews/m3b7-sol-r3.md` (“Nit, not blocking”);
static reading of `live.rs`, `conn.rs`, and `store/src/events.rs` at `9eea9dc84`.

## HOB-120 — The 25 s floor bounds nothing once the baseline test time passes 2.5 s

**Where:** `hostobs/assay.toml` (`[lanes.assay-r2]`, `--timeout-multiplier 10
--minimum-test-timeout 25`); `hostobs/KNOWN_ISSUES_TODO_BACKLOG.md` (HOB-61).

`--minimum-test-timeout 25` is a **floor** under `--timeout-multiplier 10`, so cargo-mutants' per-mutant limit is
`max(25 s, 10 × the unmutated baseline test time)`. It is 25 s today only because the measured baseline test time
is 2 s (10 × 2 s = 20 s < 25 s). If the judged suite's baseline grows past 2.5 s the limit rises proportionally
and silently, and HOB-61's sentence — "each of the two hang mutants costs at most 25 s of test-run timeout (plus
its own build)" — stops being true with nothing able to notice. The B560 closure review
(`.controller-state/hostobs/reviews/m3b560-pirev-r2.md`, finding L1) raised it. It is the same shape as the defect
that review round 1 found, seen from the other side: a durable prose bound that holds only for one measured
baseline.

**Impact.** A prose ceiling that silently tracks a moving baseline. No behaviour is wrong today (the measured
baseline is 2 s), which is exactly why no test can catch the moment it stops holding.

**Exit criteria.** HOB-61 states the derivation (`max(25 s, 10 × baseline)`) instead of a bare ceiling, so the
sentence stays true at any baseline. What is already derived and what is not, stated exactly: the per-mutant
**limit** already follows the baseline, because `--timeout-multiplier 10` makes cargo-mutants compute `10 × the
measured baseline` itself; the **floor literal** 25 s does not, and is correct today only by coincidence
(10 × 2 s = 20 s < 25 s). The stronger form — assay computing the floor from the baseline into the lane's
`argv` — is what assay deliberately did **not** build, so it is recorded here as the reason the criterion stops
where it does, not as an available exit path.

Source: M3 B560 closure review finding L1 (`.controller-state/hostobs/reviews/m3b560-pirev-r2.md`);
`assay/docs/CONSUMERS.md:3336-3341` for the `10 x baseline, at least 25 s` rule.

## HOB-124: Host facts for containerised consumers: the requirement is hostobs's, `resource-limits` is the delivery, vm-lab is the first consumer

**Where:** `docs/WIRE.md` §4.3 (verb table: `resource-limits` is served at the observer level
since M5); `deploy/systemd/hostobs-observe.socket` (`0660 root:hostobs-observe`); consumers: `vm-lab`
(containerised inspector and its `hostctx-bridge`, deployed from `mdt-cockpit/host-setup`) and, today,
`cgprofile`'s `host` verb (`cgprofilectl host`).

**Status:** the delivery is built — `resource-limits/1` served at `observer`, the six slice-file
readers and the four fact states in `crates/kernel/src/resource_limits.rs`, the bounded
`systemctl show` adapter in `crates/act`, and the required `[resource_limits]` table (authored
fragment roots and the absolute `systemctl_path`). What is NOT delivered is host proof: no gate
runs a real systemd or reads a real cgroup tree, so acceptance on a host or VM is still owed,
and vm-lab's retarget (`hostctx-bridge`'s D-Bus mount and `/hostproc` dropped) is the next
consumer step.

**IDs 121–123** are held for the three parked drafts in `.controller-state/hostobs/prompts/` (see the
topic state); this entry therefore starts at 124.

A containerised consumer cannot read the host's cgroup tree, `/proc/<pid>/cgroup`, or systemd's loaded
state: a private cgroupns renders relative paths, and a bare cgroup directory does not prove an authored
unit — a typo'd slice name produces an unlimited *transient* slice that looks identical from inside. The
facts such a consumer needs are slice memory `current`/`max`/`high`, `cpu.max`, cpu and memory PSI
(`some`/`full` × `avg10`/`avg60`/`avg300`), at the slice and its ancestors; and, for any unit it is told
to use, `unit → ControlGroup` with `LoadState` (fail-closed: not `loaded` from an authored fragment root
means refuse).

Measured 2026-12-09: **two privileged readers of the same facts already exist.** `cgpd` answers the
memory/PSI half — `cgprofilectl host` returns `dev.slice` plus every `.slice` child discovered
dynamically (including `dev-background.slice`) with `memory_current/max/high`, swap and both pressure
domains — while its `cpu.max` field is missing from `_slice_snapshot` even though
`cgprofile/limits.py:128` already parses it; and the systemd resolution is implemented
(`cgprofile/access.py:168 verify_systemd_slice`, `busctl --system GetUnit` + `LoadState`, `FragmentPath`,
`ControlGroup`) but **pinned to cgprofile's own gates slice** (`serve.py:1769`). The second reader is the
vm-lab inspector/bridge: a container holding a system-bus socket and a read-only `/hostproc`, with uid
predicated config and a hand-rolled D-Bus verb list. Two permission models, two release trains, one set of
facts.

hostobs itself serves none of this yet: no slice or systemd verb exists in the shipped table; the live
backends deliberately declare `unavailable_query_backend!` (HOB-62); and `/run/hostobs` exists on no host.

**Impact.** A requirement with no owner is met twice, by paths that cannot see each other's contract: the
bridge is undeclared and unreviewed as an interface, cgpd's `host` verb is a profiler's convenience rather
than a consumer contract, and hostobs — which owns exactly this surface — declares nothing. That duplicates
privilege (root socket + bus socket) for one answer and leaves the exactly-one rule to be enforced by
whoever notices.

**Exit criteria.** (1) hostobs states the requirement as a **consumer contract** in its own docs — which
facts, at which level, with which refusal — so it no longer depends on any implementation;
(2) `resource-limits` ships at **M5** at the observer level, group-gated by `hostobs-observe.sock`, a verb
at the wrong level answered `forbidden`, covering the limits, `cpu.max`, both PSI domains and the
fail-closed `unit → ControlGroup`/`LoadState` resolution;
(3) **the interim is cgpd, extended, not a new collector**: `cpu.max` added to the slice payload and one
generic unit/pid fact verb in `cgprofilectl` — operator preference 2026-12-09 — so vm-lab drops the
bridge's D-Bus mount and `/hostproc` rather than keeping a second privileged path alive;
(4) `vm-lab` retargets at one of them and the other is deleted from the design, never both;
(5) the docs trio (README, `docs/DESIGN-GUIDE.md`, `docs/CONSUMERS.md`) states the closed vocabulary and
cross-links the rationale, per the estate docs rule.

Source: operator directive 2026-12-09 (hostctx-bridge position and measurements,
`.controller-state/hostobs/hostctx-bridge-position-20261209.md` and its Rev 2; WIRE §4.3; HOB-62).

## HOB-125 — Make `live-demo.py`'s `spawn_probe` race-free instead of resolving the pid afterwards

**Where:** `tools/live-demo.py:332-365` (`spawn_probe`, the `sh -c '… LISTEN_PID=$$ exec "$0" …'`
spawner), `tools/hob99-overhead.py` (`resolve_probe_pid`, `PidResolution`, the two pid shapes and
the descendant scan) and `python/tests/test_hob99_overhead.py`'s fake-/proc cases.

`spawn_probe` starts the real probe through
`sh -c 'exec 3<&"$2" && exec 4<&"$3" && LISTEN_PID=$$ exec "$0" --config "$1"'`, so `Popen.pid` names
the shell for a moment. Every consumer that needs to attribute a `/proc` fact to the probe must
resolve the pid afterwards: HOB-99 pays for this with bounded observation, a depth-4 descendant
scan, two shapes, a `--proc-root` resolver seam and a fake-/proc test suite. `live-demo.py`'s own
stop path has the same latent race — `stop_probe(child)` SIGTERMs the spawner pid.

**Proposal.** Make the spawn race-free in the harness, where every caller benefits:
`subprocess.Popen([str(probe), "--config", str(config)], pass_fds=(observe_fd, operator_fd),
preexec_fn=…)`, with the `preexec_fn` duplicating the sockets to fds 3 and 4 and setting
`LISTEN_PID=os.getpid()` (the child pid is known inside the preexec). The tool then deletes
`resolve_probe_pid`, its shapes, the descendant scan and `PidResolution.observed_argv0`/`attempts`,
and samples `/proc/<Popen.pid>/stat` directly.

**Benefit.** One place pays for the race instead of every consumer, and `live-demo.py`'s own
`stop_probe(child)` race goes with it: the spawner pid is the probe pid from the first instant.
**Caveat:** `preexec_fn` is unsafe in a multi-threaded parent (it runs between fork and exec);
live-demo has no threads and the tool spawns before it starts its stderr-drain thread, so it is
safe today — if that changes, a small C shim must set `LISTEN_PID` instead.

**Not in this round.** This touches a shared harness every tool imports, so the round-2 fixes keep
the resolver and only add a re-read after the descendant scan (closing the
exec-between-poll-and-scan window). The resolver stays until this item lands; then it and its
tests are deleted, not kept as a fallback.

Source: the HOB-99 round-2 independent review's design critique
(`artifacts/release-program-20261027/logs/hob99-recipe-review-20261210.md`, "Design critique"),
and `tools/live-demo.py:332-365`.

## HOB-128 — one source of truth for the wire error-code list (closed)

**Where:** `fixtures/registry/error-codes.json` (the registry), `crates/serve/src/codes.rs`
(`Code::ALL`, `Code::name`, `Code::message`), `crates/client/src/error.rs` (`ERROR_CODES`),
`python/tests/fake_probe.py` (the fixture) and `docs/WIRE.md` §10 (the prose list and its `detail`
paragraph).

**What was wrong.** Four copies of one closed list, joined pairwise by text pins: `ERROR_CODES`
was compared with `Code::ALL`, the fixture with `Code::name`'s arms, WIRE §10 with `Code::name`'s
arms, and `Code::ALL` with `name()`. Pairwise pins are how the drift survived: §10 was pinned
only to the enum, pairwise — a WIRE-side edit and an enum-side edit could agree while the
published contract changed with no third, independent copy to disagree — and the fixture was
pinned to `Code::name`'s arms, never to §10. The fixture was missing `data-gap`
and `unit-not-running` while a test asserted it held every code; and `unit-not-running`
reached the server with no counterpart at the client end.

**Closed 2026-12-12 (`D-HOB128-1`).** `fixtures/registry/error-codes.json` holds the list once —
the Rust identifier, the wire spelling, the fixed `message`, the `detail` keys and the 1-based
`position` per code, in §10's published order — and each copy has exactly one comparison to it,
with no copy compared to another: `the_enum_list_is_the_registry_in_order`, `the_wire_spellings_are_the_registry_in_order`
and `the_fixed_messages_are_the_registrys` (`crates/serve/tests/error_codes.rs`);
`the_clients_closed_list_is_the_registry_in_order` (`crates/client/tests/error_codes.rs`);
`test_the_python_fixture_is_the_registrys_list`, `test_the_wire_list_is_the_registry_in_order`
(membership **and** order) and `test_the_detail_keys_are_the_registrys`
(`python/tests/test_closed_vocabularies.py`). A failure names the copy and the code: the counts,
the first position whose order or spelling disagrees with both sides' text, and every name one
side has and the other lacks. The pairwise pins are removed (`the_list_is_the_closed_set_of_section_10`,
the client's comparisons to `Code::ALL` and to `Code::from_name`, and this suite's text reading of
`Code::name`'s arms); `Code::ALL` and `ERROR_CODES` are slices, so no `28` literal remains and a
reorder of the same length is caught; `Code`'s variants are unchanged, so an exhaustive `match` is
unaffected. The registry lives under `fixtures/registry/`, not `fixtures/wire/`, so the five
hand-maintained non-case allowlists there do not grow a third name, and §5.4's fatality stays out
of it (§10 defers it to `Code::fatal()`). Witnesses for the comparison itself: the red pair
`517881840` (one code in the registry only, all four comparisons failing) and `7f16c5025` (the
restore). Recipe: `docs/ADDING-AN-ERROR-CODE.md`. Rationale and the rejected alternatives:
`docs/DESIGN-GUIDE.md` `D-HOB128-1`.

Source: the M5 fix round's delta review, section 5 ("One generated source of truth"),
`runs/hobs-m5-deltareview-20261212.md`.

## HOB-130 — `assay-r1` refused with `ERROR/BAD_LANE_CONFIG` from M5b on: a judged target sat outside every source root

**Where:** `assay.toml` — `[lanes.assay-r1.judge]`'s `source_roots` beside its `targets`, and
`[lanes.assay-r2.judge].source_roots`. The offending target is `crates/act/src/command.rs`, added
by M5b's `23c7ffd19`.

**Measured:** `assay-r1` at any head from `23c7ffd19` on exits 2 before it judges anything. At
this worktree's base (`ea783c5c6`):

```
assay: ERROR/BAD_LANE_CONFIG: judge.targets entry 'crates/act/src/command.rs' resolves to
…/hostobs/crates/act/src/command.rs, which is not contained beneath any declared source root
['crates/model/src', 'crates/proto/src', 'crates/serve/src', 'crates/kernel/src',
 'crates/store/src', 'crates/client/src', 'bins/probe/src']
```

`23c7ffd19` ("M5b: the systemd resolver seam and its one bounded child") added
`bins/probe/src/systemd.rs` and `crates/act/src/command.rs` to `judge.targets` and added no
source root. Assay 12.4.1 resolves each declared target against the roots at judge time and
refuses `ERROR`/`BAD_LANE_CONFIG` before the lane's argv runs
(`assay/src/assay/evaluate.py:1101-1108`), so neither half of this lane's R0+R1 was rendered at
those heads. The gate's R0 still came from the separate `selftest` lane; what was missing is
this lane's own verdict.

**Why nothing caught it.** The target is right and the root is what was missing: `crates/act` is
a judged package in `coverage-floors.toml` (`line = 90.0`, `region = 85.0`) and
`tools/crate-floors.py` reads its coverage from the one `cov-summary.json`, so `judge.targets`
correctly named the file. What never ran is the lane: M5's and HOB-100's packets were merged on
`lint`, `selftest` and `conformance`, and none of those three reads an assay declaration. `assay
lanes` validates the declaration's shape, not target containment, because containment is a fact
about the commit being judged and is therefore resolved per run by design
(`evaluate.py:1035-1040`), so a lane whose root list drifted stays "valid" until something runs
it. The two packets' four-lane claim was false for this lane, and R1 has not run for M5's or
HOB-100's evidence.

**Fix (this package).** `crates/act/src` is an `assay-r1` source root, placed after the other
crate roots and before `bins/probe/src`; no target changed by HOB-130, and all 70 declared
targets at the restacked head are now inside a root (checked as a set comparison over both
tables, and `assay lanes` prints the eight roots). `assay-r2` declares the same crate roots, so
`crates/act/src` is its seventh: that lane is `mode = "changed_lines"` with
`base_source = "request"`, so a diff touching `crates/act/src` now
enters the `cargo-mutants` `--in-diff` set where before it produced no mutants at all; `assay-r1`
is `mode = "whole_target"`, so its judged set is unchanged by HOB-130 — the restacked head judges
70 because HOB-129 added and declared `crates/kernel/src/sysfs.rs`. The judged-surface sentences
in `README.md`, `docs/CONSUMERS.md` and `docs/DESIGN-GUIDE.md` state the eight roots and the 70
targets; their "61" had gone stale for the same reason — nothing ran the lane to contradict it.

**Named and deliberately not changed:** `crates/act/src/lib.rs` carries `package_name`, so the
coverage artifact DOES record it, and it is still undeclared; the package's 90.0/85.0 floor in
`coverage-floors.toml` bounds it from the same summary. A later run decides whether a whole-target
entry belongs there instead of discovering the omission.

**Exit criteria.** At a head, `assay-r1` returns `R1 PASS` or a real judge verdict for its artifact
(`FAIL/UNCOVERED_LINES`, a floor refusal, ...) — never `ERROR/BAD_LANE_CONFIG`. The controller
gates it at the head that lands this fix.

Source: the HOB-130 handoff; `23c7ffd19`; assay `evaluate.py:1101-1108`.

## HOB-132 — Two value paths in the host answers are still only unit-tested

**Where:** `bins/probe/src/sampler.rs` (the `zswap` fact path: `pool_bytes`, and `stored_bytes`
rendered as `stored_pages × AT_PAGESZ`), `crates/kernel/src/resource_limits.rs` (the `cpu.max`
quota/period branch), against `docs/WIRE.md` §4.7 and §4.13.

HOB-131 measured the eight HOB-129 **states** on a guest, and that is what its criteria asked. Two
**values** remain unmeasured, because that guest offered no way to reach them:

- **The zswap value path.** The Debian 13 cloud kernel in the run exposes neither
  `/sys/module/zswap/parameters` nor a `zswap` debugfs directory (transcript `:14880`–`:14881`),
  so all four `zswap.*` cells are `unsupported` and the multiplication
  `stored_bytes = stored_pages × AT_PAGESZ` is exercised by unit tests only. Reaching it needs a
  guest with zswap **enabled and a swap device**, not a parameter toggle — a different image, which
  is why the run could not claim it.
- **`cpu.max`'s readable branch.** On that guest every slice answers `cpu.max` `unsupported`
  (`/`, `/system.slice`, `/user.slice`, `/init.scope`; transcript `:14807`, `:14811`), so the
  `Q P` rendering and the quota/period arithmetic are unit-tested only. This one is cheap to
  witness: a transient unit with `CPUQuota=50%` on any real-systemd host answers it without a new
  boot, and HOB-99's own-cgroup variant would have it for free.

Neither is a HOB-131 criterion and nothing in that package needed to wait for them; the package
states both as "not this run".

**The `cpu.max` half is measured (2026-12-13, no transient unit needed).** the test hosts' own
`dev-gates.slice` already carries a quota: on v1001 `CPUQuotaPerSecUSec=3s` and the answer is
`value` with quota `300000`, period `100000` — equal to the kernel's `/sys/fs/cgroup/dev.slice/dev-gates.slice/cpu.max`
(`300000 100000`); on r1002 it is `4s` and `400000 100000` (`cpu.max` `400000 100000`). The probe
binary is byte-identical on both hosts (sha256 `66875b64…`), so the difference is the host's, not the
build's. Evidence: `evidence/p1-native-20261213/` (`transcript.txt` sha256 `b6323c45…`,
`transcript-r1002.txt` sha256 `6ad10be4…`).

**The `zswap` half stays open** and needs a guest with zswap enabled *and* a swap device; no host
run reaches it.

**Exit criteria.** (1) A guest or host with zswap plus swap answers `zswap.pool_bytes` and
`zswap.stored_bytes` `ok`, and `stored_bytes` equals `stored_pages × AT_PAGESZ` for that guest's
page size. (2) A `CPUQuota=` transient unit answers `cpu.max` with a real `Q P`, and the same unit's
`cpu.usage_usec` window agrees. (3) Each figure lands in the report that cites it, with the
transcript line or the command that produced it.

Source: the HOB-131 external review's design finding 8
(`.controller-state/sessions/vbpub-hostobs-20261128T213401Z-3581770/runs/hob131-review-20261212.md`).

## HOB-133 — `resource-limits` has no per-uid credit for distinct unit names

**Where:** `bins/probe/src/live.rs` (`resolution_for`, `MAX_CACHED_UNITS`), the spending side
`crates/act/src/command.rs`'s `bounded` child (run on the serve turn), and the host policy
table in `/etc/hostobs/hostobsd.toml` beside `[resource_limits]`.

HOB-126 asked for a cache *and* a meter. The cache is in and capped at 128 distinct names per
tick, which bounds the map's memory and the cost of a repeated name; it bounds neither the work
nor the turn. A client naming N distinct valid units in one tick still runs N
`RESOLVE_DEADLINE`-bounded `systemctl show` children on the serve turn, so every other client's
reply and every subscription tick waits up to 2 s per name. Neither the observer level's
`max_connections_per_uid` (64, `crates/serve/src/limits.rs`) nor the name grammar bounds how
many distinct names one uid may ask about; the cache is process-wide, so a cached refusal is
also served to every other observer for the rest of the tick while the cap keeps it.

**Proposal.** One per-uid credit for distinct unit resolutions, spent once per name that is not
already in the tick cache, with a host-owned limit (no default in code: a missing key refuses
start-up, a bad value refuses loudly). The refusal is `too-many-requests`, the shape HOB-126's
review named; `budget {"pool": …}` is the alternative, rejected because WIRE §4.13 says `budget`
is not used by this verb and because a pool name would let this credit borrow a shared budget's
meaning. WIRE §4.13's closed refusal list gains `too-many-requests` in the same change. The
credit refills per published tick rather than per wall-clock second, so its limit cannot go
stale between ticks; a name the cap did not keep spends again inside one tick, which is exactly
the churn the cap leaves unmetered.

**Exit criteria.**

1. A burst of distinct unit names from one uid is refused after its credit, and a second uid's
   request in the same turn is still answered. The seam carries no uid today:
   `Backend::resource_limits(&self, args)` (`crates/serve/src/backend.rs`, implemented in
   `bins/probe/src/live.rs`) receives only the args, which `crates/serve/src/conn.rs` passes,
   while `annotate` is handed the connection and its peer. Thread the peer/uid into the backend call as `annotate` is threaded (or meter in the
   conn/server layer instead), then have a test spend one uid's credit and get a reply for
   another uid on the same backend, so the burst costs at most its credit in children rather
   than one child per name.
2. The credit is configurable and refuses a bad value loudly: absent, zero, negative and
   unparsable all fail start-up naming the key, and a legal value is what the burst test spends.

Source: the HOB-126/127 external review, design finding 3
(`runs/hob126-127-review-20261212.md`).

## HOB-139 — A running synthesised slice answers "systemd does not resolve the named unit"

**Where:** `bins/probe/src/systemd.rs` (rule 1: empty `FragmentPath` ⇒ `UnitUnresolvable`),
`crates/serve/src/resource_limits.rs:323`, `crates/serve/src/codes.rs:265`,
`fixtures/registry/error-codes.json:29` (the frozen sentence).

HOB-134's rule was "empty `FragmentPath` ⇒ `unit-unresolvable`, whatever `LoadState` says", which
is right for the case that produced it (an *inactive* synthesised slice) and wrong for a slice that
is **running** because another unit's `Slice=` chain synthesised it. Measured on both hosts with the
binary built from `main` `d63912244`:

```
systemctl show system.slice -p LoadState,ActiveState,FragmentPath,ControlGroup
  LoadState=loaded  ActiveState=active  FragmentPath=  ControlGroup=/system.slice
/sys/fs/cgroup/system.slice/  → 119 entries (v1001)
answer: unit-unresolvable — systemd does not resolve the named unit     (both hosts)

systemctl show init.scope   → loaded, active, FragmentPath=, ControlGroup=/init.scope
answer: unit-unresolvable — systemd does not resolve the named unit     (both hosts)

systemctl show user.slice   → loaded, active, FragmentPath=/usr/lib/systemd/system/user.slice
answer: facts (state "value")                                          (both hosts)
```

systemd *did* resolve `system.slice` and `init.scope` and reported their cgroups; the refusal says
otherwise. This is the estate's "a check's message states a conclusion wider than its comparison"
pattern one level up: the comparison is "empty fragment", the sentence is "does not resolve", and
the fixture that "deliberately includes `control_group = /foo.slice`"
(`bins/probe/tests/resource_limits.rs`, `an_empty_fragment_is_unresolvable_whatever_load_state_says`)
encodes the wrong answer as the expected one, which is why no lane caught it.

**Fix.** Split inside the closed vocabulary: `FragmentPath` empty **and** not running
(`ActiveState` inactive / empty `ControlGroup`) ⇒ `unit-unresolvable`;
`FragmentPath` empty **and** running ⇒ `unit-not-loaded` ("there is such a unit, but not from an
authored root"), which is the true sentence for that shape. WIRE §4.13 states the split, the
fixture asserts both states, and the receipt script
(`evidence/hob134-native-20261213/tools/hob135.sh`) is the witness on both hosts — `system.slice`
must answer `unit-not-loaded` after the fix.

**Exit criteria.** 1. A fixture witness per state, each naming its mutant. 2. Both hosts answer
`unit-not-loaded` for `system.slice`/`init.scope` and `unit-unresolvable` for a ghost slice name.
3. WIRE §4.13 states the two shapes and no sentence claims non-resolution for a running slice.

**CLOSED 2026-12-13 — all three criteria met, and the middle one measured before the fix was
briefed.** Rule 1 now splits on the reported cgroup (`bins/probe/src/systemd.rs`, commit
`7e07d2ea8`): empty fragment **and** not running ⇒ `unit-unresolvable`; empty fragment **and**
running ⇒ `unit-not-loaded`. Fixture witnesses exist for both states, including the running-slice
witness that kills the mutant "decide on the fragment alone" (`51f3f278d`). WIRE §4.13 states both
shapes in the order the code applies them (`9845174e1`).

Criterion 2 is the strongest part: the split was measured on **v1001 and r1002** with a probe built
from each head and **byte-identical on each host** — before `bdd5f5b6…`, after `0e5669f1…`:

| shape (real `systemctl show`) | before | after |
|---|---|---|
| `system.slice`, `init.scope`, `user-1003.slice`, `system-getty.slice` (loaded, active, empty fragment, cgroup set) | `unit-unresolvable` | **`unit-not-loaded`** |
| ghost slice (both fields empty, inactive) | `unit-unresolvable` | `unit-unresolvable` |
| `nftables.service` (authored, inactive) | `unit-not-running` | `unit-not-running` |
| `chrony.service` (`not-found`) | `unit-unresolvable` | `unit-unresolvable` |
| `user.slice` (authored fragment, active) | facts | facts |

`evidence/p3fix-native-20261213/` holds the report, the four transcripts and their sha256s;
`user.slice`/`machine.slice` are recorded as controls, not evidence for the fragment rule, because
this Debian ships authored fragments for them.

## HOB-134 — A slice that does not exist answers `unit-not-loaded`, not `unit-unresolvable`

**Where:** `crates/kernel/src/resource_limits.rs` (the `LoadState` → refusal mapping), against
`docs/WIRE.md` §4.13's closed refusal list.

Measured on **both** test hosts with the **byte-identical** probe binary (sha256 `66875b64…`):

```
$ hostobs … resource-limits {"unit":"no-such-unit.slice"}
  unit-not-loaded: the unit is not loaded from an authored fragment root
$ systemctl show no-such-unit.slice -p LoadState,FragmentPath
  LoadState=loaded
  FragmentPath=
```

The name exists in no fragment anywhere. systemd synthesises `.slice` units from the name's
`Slice=` chain, so asking about one makes it `loaded` with an **empty** `FragmentPath`; the mapping
looks at `LoadState` alone, concludes "not authored", and answers `unit-not-loaded` — a code whose
sentence asserts that an existing unit is defined outside the authored roots. That is the
absence-for-emptiness pattern (§"A check is only as strong as what it actually compares"): "there
is no such unit" is reported as "there is such a unit, but not mine".

Two consequences, both closed-vocabulary facts a consumer plans on:

1. For the entire `.slice` family, `unit-unresolvable` is **unreachable**, because any slice name
   systemd is asked about becomes `loaded`. A consumer cannot tell a typo'd slice name from a
   slice whose fragment is outside its configured roots — the two cases it most needs to tell apart.
2. A `.service` name behaves correctly (`nosuchfoo.service` → `LoadState=not-found` →
   `unit-unresolvable`), so the defect is exactly the family whose members systemd can synthesise.

**A landed merge claimed this closed and it did not.** `35011d3bc`'s message says
"`resource_limits.rs` now keys the unit classification on the authored fragment path rather than on
`LoadState` (HOB-134: systemd reports a synthesised slice as `loaded` with an empty fragment, so
`unit-unresolvable` was unreachable for the `.slice` family)". The classification *does* now key on the
fragment path — and an **empty** `FragmentPath` still answers `unit-not-loaded`
(`bins/probe/src/systemd.rs:171-176`: `!normalised_absolute("")` ⇒ `UnitNotLoaded`), with a test
(`bins/probe/tests/resource_limits.rs:68`) asserting exactly that
(`a_transient_unit_without_a_fragment_path_is_not_loaded`). The measured behaviour of the pre-P-2
binary is therefore unchanged: `no-such-unit.slice` ⇒ `unit-not-loaded` on both hosts. HOB-134 stays
**OPEN**; the claim in the merge message is a doc claim wider than the code and is corrected in the
package that fixes it.

**Reproduction** (no privileged anything, one running probe): `evidence/p1-native-20261213/tools/ghost.sh` —
a never-before-asked `hob-p1-ghost-$$.slice` answers `unit-not-loaded` on its first call. The
transcripts are `evidence/p1-native-20261213/transcript.txt` (`:331` region) and
`transcript-r1002.txt`.

**Fix (one rule, no host- or call-order dependence).** Classify on whether a fragment defines the
unit, not on `LoadState`:

- `FragmentPath` empty ⇒ there is no authored definition ⇒ `unit-unresolvable` (this covers
  `not-found` and the synthesised-slice case alike);
- `FragmentPath` non-empty but outside every authored root ⇒ `unit-not-loaded`;
- `FragmentPath` non-empty and authored ⇒ continue to the `ActiveState`/`ControlGroup` checks
  (`unit-not-running` and the facts).

WIRE §4.13 states the rule in that order, so the closed list keeps its meanings; the sentence for
`unit-not-loaded` stops claiming a unit exists when it may not.

**Exit criteria.**

1. A witness per shape, each naming the mutant it kills: empty `FragmentPath` with `LoadState`
   `loaded` and with `not-found` (one mutant: the code reads `LoadState` again);
   non-empty-but-foreign path (`unit-not-loaded`); authored+active (facts).
2. The two-host receipt is re-run and both hosts answer `unit-unresolvable` for
   `no-such-unit.slice` (`evidence/p1-native-20261213/` is the before-picture).
3. WIRE §4.13's rule is stated in that order and no sentence claims a unit exists on empty
   evidence.

**CLOSED 2026-12-13 — exit criteria 1 and 2 met, criterion 3 met by the fix round that follows.**
P-3 landed the rule (`bins/probe/src/systemd.rs`, WIRE §4.13) and the two-host receipt is re-run
with the probe built from `main` `d63912244` (sha256 `bdd5f5b6…`, **byte-identical** on both hosts):
a never-asked `hob134-ghost-…slice` and `no-such-unit.slice` both answer **`unit-unresolvable`**
on v1001 and r1002, while authored inactive services still answer `unit-not-running` and
`chrony.service` (`not-found`) still answers `unit-unresolvable`. Transcripts
`transcript-v1001.txt` (2,526 B, sha256 `227bd80e…`) and `transcript-r1002.txt` (2,568 B,
sha256 `a006df99…`) under
`.controller-state/sessions/vbpub-hostobs-20261128T213401Z-3581770/evidence/hob134-native-20261213/`,
report beside them; a durable excerpt is `docs/reports/NATIVE-RECEIPTS-20261213.md`.

The receipt also found that the same rule over-extends: `system.slice` and `init.scope` are
**running** with an empty fragment, and they now answer `unit-unresolvable`, whose sentence is
false for them. Filed as **HOB-139** and fixed in the P-3 review round.

Source: the P-1 two-host native run (2026-12-13), which is also the first receipt for the
`cpu.max` quota branch (HOB-132).

## HOB-135 — Advertised query verbs answer "budget exhausted" when the source is absent

**Where:** `crates/serve/src/verbs.rs` (`VERBS`: `snapshot_at`, `series_batch`, `procs` marked
`TELEMETRY`), `bins/probe/src/live.rs` (the query/procs pools), `docs/WIRE.md` §4.8, §4.9, §4.11 and
§10's `budget`.

Measured on v1001 (probe `66875b64…`, config with no history tier and no process source; evidence
`evidence/p3-verb-availability-20261213/`):

```
observe  hello.verbs = [hello, status, current, subscribe, unsubscribe, snapshot_at, series_batch, events, spans, procs]
observe  snapshot_at  -> budget {"pool":"rows"}
operator series_batch -> budget {"pool":"rows"}
operator procs        -> budget {"pool":"procs"}
```

With lawful arguments (a valid `Selection`, `tier:"auto"`, `cursor:null`), so the refusal is the
verb's real answer and not a schema error. The three verbs cannot succeed on this probe at any
time: there is no history tier to read and no process reader, which is a **permanent** property, but
the code is the **temporary** one a client reacts to by retrying with backoff (as
`docs/CONSUMERS.md` instructs). One code, two unrelated conditions, the wrong one reported.

**Direction (review decision C).** The verbs a probe advertises must be the verbs its backend can
answer, derived from the backend's capabilities rather than a static table; and the answer for a
verb this probe cannot serve is a single availability refusal (`unknown-verb`, the meaning WIRE §10
rule 9 already gives it), never a budget.

**Exit criteria.**

1. A probe with no history tier and no process source does **not** list `snapshot_at`,
   `series_batch` or `procs` in `hello.verbs`, and asking one at a permitted level answers
   `unknown-verb`; the two-host transcript is re-run to show it.
2. A probe that *has* the source lists and serves them (a unit test with the seam populated, or the
   existing query tests once the capability is threaded).
3. WIRE §4.8/§4.9/§4.11 state which levels serve the verbs and under which backend capability; the
   `budget` sentences stop being the answer for a missing source.
4. `hello.verbs` and the dispatch table cannot drift: one test compares them, and it names the
   mutant (a verb appended to `VERBS` without a capability check).

Source: the review decision C plus the v1001 measurement that confirmed it
(`evidence/p3-verb-availability-20261213/REPORT.md`).

## HOB-136 — The coverage floors divide product lines by product-plus-test lines

**Where:** `hostobs/coverage-floors.toml` (the per-crate line floors), `hostobs/tools/crate-floors.py`
(reads `cov-summary.json`, which `llvm-cov report --summary-only` derives from `lcov.info`), and the
`selftest` lane's argv in `hostobs/run-gate.toml`.

The floors' sentences read as product coverage ("serve line coverage 98.0 %"). The denominator is
every **instrumented** line of the crate, and llvm-cov instruments inline `#[cfg(test)]` modules —
which this repository uses heavily. Measured 2026-12-13 over `hostobs/*.rs` excluding `tests/`
directories, counting each source file's `#[cfg(test)]` region to its closing brace:

| crate | test lines | total lines | share |
|---|---|---|---|
| `crates/serve` | 16,804 | 30,241 | **55.6 %** |
| `crates/store` | 7,282 | 16,992 | 42.9 % |
| `crates/proto` | 5,591 | 11,298 | 49.5 % |
| `bins/probe` | 3,080 | 6,948 | 44.3 % |
| `crates/model` | 1,891 | 4,429 | 42.7 % |
| `crates/kernel` | 1,840 | 7,199 | 25.6 % |
| `crates/client` | 673 | 2,969 | 22.7 % |
| all crates | 37,241 | 80,259 | **46.4 %** |

Method: a brace-depth scan of `#[cfg(test)]` regions; a nested brace inside a string literal can
mis-count a region's end, so the per-crate figures are approximate and the aggregate magnitude is
not (a scanner error cannot move 46 % to a harmless number). The point survives the imprecision.

**Why it matters.** The floor's numerator gains the test lines *because the test run executes them*,
and the denominator gains the same lines. So the ratio is not a product-coverage measurement: a
crate whose product code is 70 % covered but whose test code is 100 % covered can pass a floor of
90 % and look healthy. The floor still catches a *large* regression, but it cannot be quoted as
product coverage — and "a doc claim wider than the code is a defect" applies to a floor's sentence
exactly as to a README's.

**Options, with what each costs.**

- **A. State the denominator precisely.** One sentence beside the floors: "the denominator is every
  instrumented line, including inline tests; a crate above its floor says the crate's *total*
  instrumentation is covered, not its product code". Zero measurement change, zero risk. It removes
  the false claim but not the blind spot.
- **B. Exclude the test regions in one place (recommended).** `tools/crate-floors.py` already parses
  the summary and owns the floor decision; give it the sources and let it drop the line numbers that
  lie inside a `#[cfg(test)]` region before it computes the ratio. One place, no Assay change, no
  lane-argv change, and it can be witnessed against a fixture with **two** test modules in one file
  plus a test module nested inside a function (a scan that stops at the first module, or that treats
  `#[cfg(test)]` on a single-item function as a module, must fail). Requires care: LCOV line numbers
  are 1-based and per-file, so the mapping is exact; `bins/act`/`crates/eval` are 12- and 13-line
  crates with no floor. The floors' **numbers** must not move in the same change — a floor change
  would hide whether the exclusion is right.
- **C. Relocate the inline tests** (to `tests/`, losing access to private items, ~37,000 lines moved).
  The review's decision E already refuses a blanket move; it is listed here only to be refused
  explicitly.

**Exit criteria.** (B) the floor check drops inline test lines before dividing, with the fixture
witness above naming its mutant; (A) the floor document states the denominator in one sentence; the
selftest lane re-renders the per-crate numbers and the release record quotes the product-only figure.
Floors stay unchanged in that change unless a separate decision moves them with its own evidence.

**The exact figure needs an artifact the lane currently discards.** `run-gate` records
`hostobs/lcov.info` and `hostobs/cov-summary.json` as lane artifacts, but the throwaway worktree is
removed after the run and `remote-gate.sh --collect-store <rel>` refuses a **file**
(`STORE-COLLECT-FAILED hostobs/cov-summary.json not-a-directory`, measured 2026-12-13), so the
per-crate covered/executable counts are not retrievable after a gate. A package that wants the exact
product-only number must have the lane write it into a declared directory the store can collect (or
the check print and log the per-crate pair), otherwise the only available method is the source scan
above — which is honest but approximate.

Source: the holistic review's decision D ("product-only coverage denominator"), measured here.

## HOB-137 — `assay.toml`'s own coverage sentence names numbers no receipt can reproduce

**Where:** `hostobs/assay.toml` `:30-42` (the `assay-r1` design comment), against
`artifacts/release-program-20261027/logs/rgw-assay-r1-20261212T113211-v1001.verdict-1.json` (the
only `assay-r1` receipt that is `PASS`).

```
assay.toml:36   coverage:   15100 / 15723 executable lines = 96.0377 %
assay.toml:41   one full point (629 lines of headroom on 15723)
receipt         judgment.r1.claims[1] (R1): covered 48320, executable 49776, considered 70  = 97.07 %
```

The receipt's 49,776 executable lines are **3.2×** the comment's 15,723, and the two headroom
figures (629 versus 1,456 lines) differ by the same factor, so this is not a rounding drift: the
comment describes some earlier scoping of the lane (fewer targets, or a different artifact) and was
never re-stated when the target list grew from 33 to 70. The lane's own document therefore tells a
reader the lane measures 15,723 lines when it measures 49,776, and quotes a floor margin that is
less than half the real one — in the more alarming direction, which is the safe direction to be
wrong in, but still a document that cannot be checked against its own artifact.

**Fix.** Replace the two figures with the newest receipt's — `48392 / 49842` (97.09 %) at head
`a6fee80bb`, `rgw-assay-r1-20261213T033439-v1001`; the older receipt at `08660e7d9` said
`48320 / 49776` (97.07 %), so the figure moves with the head and must name its head. State that rule
in the comment: "a figure in this comment names the receipt it came from, and a new receipt replaces
it". If the older 15,723 figure is reproducible, name that command too; do not keep an unexplained
number.

**Why not just delete the sentence.** It carries the reasoning for `fail_under = 95.0` (the measured
value rounded down one point), which is the policy a reader needs. Keep the reasoning, correct the
inputs.

**Exit criteria.** The numbers match a named receipt; a test or CI step is not required (this is
prose), but the release record's `R1` line and this comment must cite the same head, and the
receipt's path is written in the comment so the next reader can check it.

Source: the package-1 evidence run (2026-12-13), which needed the receipt to answer "is there a live
R1 verdict for this head?" and found the lane's own prose disagreeing with it.

## HOB-138 — Freshness is monotonic, so a suspend does not age a host-facts record

**Where:** `bins/probe/src/main.rs:139-144` (the worker's clock is `SystemClock::mono_ns()`),
`crates/kernel/src/clock.rs:11` and `:211-214` (`CLOCK_MONOTONIC`, "it stops while the system is
suspended"), `bins/probe/src/hostfacts.rs:479` (`acquired_ns = clock()` after the acquisition),
`docs/WIRE.md` §4.13 and `docs/CONSUMERS.md` (they do not state the property).

The review could not settle this by reading; the tree answers it: every age in the host-facts path is
`CLOCK_MONOTONIC`, and the kernel's own clock contract says intervals come from it *because* it
excludes suspend. So after a two-hour suspend, a record acquired just before it is still "fresh" —
`facts_max_age_ms = 5000` bounds elapsed *monotonic* time, not real time, and the map will serve a
two-hour-old systemd resolution as a fresh fact. The kernel's choice is deliberate and right for
intervals; what is missing is the consequence, stated where a consumer reads it.

**Not a defect of the worker, a fact of the contract.** Do not switch the clock: `CLOCK_BOOTTIME`
would make every interval include suspend time and change what a "fresh" record means everywhere.
The fix is documentation in the two places that own it — `PROBE-PROCESS.md` (the worker's clock and
why) and `CONSUMERS.md` (one sentence: freshness is monotonic, so a suspend does not age a record; a
consumer that needs wall-time freshness compares its own timestamps).

**Exit criteria.** Both documents state it; a reader can answer "what happens to a record across a
suspend?" without reading the code; no behaviour change is claimed or made.

Source: the 2026-12-13 series review, F2-9 (a question it could not settle by reading), answered here.
