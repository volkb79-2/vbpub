# hostobs design decisions

This guide records *why* hostobs is built the way it is, including the alternatives
that were rejected, so a later agent does not re-argue a settled question. Normative
behavior lives in [`docs/design/hostobs/PLAN-v4-2026-11-08.md`](../../docs/design/hostobs/PLAN-v4-2026-11-08.md);
adoption steps live in [`CONSUMERS.md`](CONSUMERS.md); open items live in
[`../KNOWN_ISSUES_TODO_BACKLOG.md`](../KNOWN_ISSUES_TODO_BACKLOG.md).

The probe's process and thread model (threads, the non-blocking backend rule, activation, shutdown, config, test harness) is decided in [`PROBE-PROCESS.md`](PROBE-PROCESS.md).

## Observer host facts (HOB-124)

`resource-limits/1` is one privileged host-fact reader owned by hostobs. The same slice memory,
`cpu.max`, PSI and systemd facts are currently read through two privileged paths: cgpd and vm-lab's
`hostctx-bridge` (a system-bus socket plus read-only `/hostproc` mounted into a container). Keeping
both means two permission models and two interfaces for one answer. The accepted direction is one
hostobs observer socket contract. The interim remains cgpd extended with `cpu.max` and one generic
unit/pid fact verb; when `resource-limits` ships, vm-lab drops its D-Bus mount and `/hostproc`. The
paths are not retained together. HOB-124 records the evidence and delivery criteria.

The observer-level request uses `HOSTOBS_OBSERVER_SOCKET`. Trusted systemd fragment roots come
from the required, nonempty `[resource_limits].authored_fragment_roots` list in
`/etc/hostobs/hostobsd.toml`, and the systemd client the reader executes comes from the required,
absolute `[resource_limits].systemctl_path` key beside it; the reader has no inline fallback for
either, and since M5 the table is
required: the parser refuses a configuration without it and a start-up refuses an empty list
(an empty list would accept no unit while the observer advertises the verb). It is an annotation-grade host fact: a
caller reads a current answer and writes its own annotation. The result carries facts directly, not
as a metric column, a sample or a time window. Sampling would attach an age and tick boundary to
host policy that the caller needs at the time it acts; a window would attribute facts over an
interval when these values describe the current limits and pressure only. Effective CPU-time
attribution belongs to HOB-103's separate `window/1` work.

Unit resolution fails closed. A systemd unit name and a cgroup directory alone do not prove an
authored unit: inside a container, a transient slice can look the same and may be unlimited. The
estate's documented typo'd-slice hazard is why the reader requires `LoadState = loaded`, a
non-empty `FragmentPath` under an authored fragment root, and an absolute `ControlGroup`. It
refuses the request if any part of that chain cannot be established. The fragment decides before
`LoadState`: an explicitly empty `FragmentPath` means no authored definition exists, whatever
systemd says about the load state, and is `unit-unresolvable` (HOB-134). systemd synthesises a
`.slice` unit from the requested name's `Slice=` chain and reports it `loaded` with an empty
fragment, so keying on `LoadState` first made a name that exists nowhere indistinguishable from
"there is such a unit, but not mine" — the exact question a consumer of this verb asks. The
reported `ControlGroup` then separates the two shapes of that empty fragment, because it is
systemd's own statement that the unit runs: with no cgroup, nothing establishes the name and the
answer is `unit-unresolvable` (the measured inactive synthesised slice); with a cgroup, systemd
resolved the unit and reported its cgroup, so the answer is `unit-not-loaded` — "there is such a
unit, but no authored root defines it" — and the wire's `unit-unresolvable` message ("systemd
does not resolve the named unit") would be false for it. Both shapes are measured on the two test
hosts (HOB-134, P-3 review).

**Verified membership, not a prefix.** The authored-root test is a component-wise descendant
test on a normalised path, not a string prefix and not a comparison of whatever bytes systemd
printed. `..`, `.`, a duplicate separator and a trailing separator are refused before the
comparison, so a `FragmentPath` cannot escape a root lexically: as text,
`/usr/lib/systemd/system/../lib/evil.service` starts with the root, but as components it is not
below it. The root list is normalised at start-up for the same reason, so two spellings of one
root cannot disagree about what is authored. Equality with the root is refused too, because the
root is the directory, not the unit file systemd loaded. The comparison is lexical on purpose:
the only question here is whether the string systemd named is authored, and the files that are
read afterwards come from a separately normalised absolute `ControlGroup`. Resolving a
fragment symlink to its target would need a filesystem read whose answer differs by host, and an
answer that cannot be established must stay `internal` rather than become a trust claim; whether
a host's fragment directory is a symlink farm is a host fact, like the systemd client's reach,
and the reader never opens the fragment at all. A property the answer did not carry, or carried
twice, is `internal` for the same reason: the chain cannot be established from an omission, and
last-wins would silently choose whichever duplicate systemd printed last. An explicitly empty
`ControlGroup` remains `unit-not-running` — that is systemd saying it has no cgroup, not the
reader missing a line — and it is checked after the fragment rules, so a synthesised inactive
slice (both fields empty) is `unit-unresolvable`, not `unit-not-running`.

**One acquisition worker, and the serve turn never acquires a fact.** The systemd read is one
bounded `systemctl show` child (three properties, a two-second deadline and a 16 KiB output
bound) started in `crates/act`, the one package `tools/check-lints.py` lets start a process.
The slice reads are the same byte-bounded reads the sampler's policy uses. Both run on one named
worker thread, and the serve turn reads only that worker's published map: a request naming a cold
unit enqueues one refresh with a non-blocking `try_send` and answers `facts-cold`; a record older
than `facts_max_age_ms` answers `facts-stale`; a cold request whose refresh was refused by a full
queue answers `facts-overloaded`; a vanished enclosing-slice directory answers
`facts-source-lost`; a record that would not fit the observer reply bound answers
`facts-too-large`. One refresh per name is in flight, so a retry loop collapses into the first
request's work — and an in-flight mark is a statement about a *live* worker: the worker shares an
`alive` flag with the handle, cleared where its loop ends and by its `Drop`, and a request finding
a mark whose worker has stopped answers `internal` instead of `facts-cold`. Without that check a
mark left by a worker that exited before publishing (a unit dequeued and never armed, or a panic
outside the guard) would promise a refresh that can never happen, which is the one thing the
in-flight guard exists to prevent. A stored failure is repeated while its entry is fresh; a
retry after
`facts_max_age_ms` answers `facts-stale` and admits one refresh. The cost is a recovery latency
of one maximum-age window, chosen over re-acquiring a structural failure on every retry. The worker computes the widest reply the record could render from the resolved strings
before it reads any slice file, and refuses one over the observer's `max_reply_bytes` as
`facts-too-large`; reading the tree first and answering `internal` afterwards would pay for the
work it refuses and would report a fact that was never established. Every answer still finishes in the turn that parsed it and retains no connection,
correlation id or pending reply (PROBE-PROCESS.md §(b), WIRE §4.13).

Why one worker and not a pool: a request never waits for its answer, so a pool would buy only
parallel acquisition, while every worker multiplies the number of children a hostile or buggy
client can cause at once. One worker bounds that by construction; the queue's entry bound is the
second bound. A worker pool with completion routing was the alternative lost with D5: with no
request record there is nothing to route a completion back to, and the map is the only state a
later turn may read. A per-tick resolution cache (HOB-126, `D-HOB126-1`) is superseded: it bounded
retained names, not work, and the serve turn still paid the child for every new name; it also
served the resolution for a whole tick regardless of how old the fact had become. The
acquisition timestamp is now compared with a configured maximum age, independent of the sampler
tick, because the consumer's decision window — not the publication cadence — is what makes a
limit fact trustworthy. The stamp is the acquisition's completion on the monotonic clock, so the
window is not counted in publication windows either; the shipped 5 s is chosen as five times the
shipped `probe.tick_ms`, a policy multiple whose cost is that a fresh record can be one window
old. It is its own key: a record that misses one
publication is stale only when the configured window says so, not whenever a tick moves. `facts_max_age_ms`, `facts_max_entries` and `facts_max_bytes` are
required configuration values with no inline fallback; the map evicts the oldest entry first at
either bound.

**Freshness is monotonic, so a suspend does not age a record (HOB-138).** `FactsMap::is_stale`
compares the acquisition stamp with `now` on the same monotonic clock
(`bins/probe/src/hostfacts.rs:323-324`), the stamp is taken after the acquisition with the
worker's clock (`bins/probe/src/hostfacts.rs:517`), and that clock is
`SystemClock::mono_ns()` (`bins/probe/src/main.rs:139-140`), i.e. absolute
`CLOCK_MONOTONIC` (`crates/kernel/src/clock.rs:211-214`), which stops while the system is
suspended (`crates/kernel/src/clock.rs:10-11`). So `facts_max_age_ms` bounds elapsed
*monotonic* time, not real time: after a two-hour suspend a record acquired just before it
is still answered fresh. The clock is not changed here: `CLOCK_REALTIME` steps (NTP, a
timezone-less VM clock fix) must neither age nor refresh a record, and `CLOCK_BOOTTIME`
would fold suspend time into every interval the probe reports. The cost is this suspend
case, accepted knowingly; what a consumer can rely on is stated in
[`WIRE.md`](WIRE.md) §4.13, including that the answer carries no timestamp of its own to
age it by.

**No per-UID miss credit (`HOB-133` is superseded, not implemented).** The accepted design
bounds *work*, not identities: one worker, one bounded queue, one in-flight refresh per name. A
per-UID credit would still let N uids queue N refreshes and would add a meter whose window,
replenishment and refusal (`rate-limited`/`too-many-requests`) nobody agreed on; the property the
package needs is that a churn of names cannot delay an unrelated client or the stop path, and the
queue plus the worker gives that without accounting for who asked. A full queue is reported as
`facts-overloaded`, not as a rate limit.

**The slice facts are acquired with the resolution, not per request.** `memory.current`,
`cpu.max` and both PSI windows move between requests, and a consumer acts on them; the answer to
that is a bounded maximum age on the whole record, not a second read on every request. The cost
is that a fresh record can be up to `facts_max_age_ms` old inside its window; the consumer sees
that window in the configuration and in the retryable `facts-stale` answer, and a caller that
needs a new reading waits for the next acquisition rather than forcing one. Reading the six files
per request (the pre-P-2 contract) is rejected: it put six bounded reads on the serve turn per
request and made the reply's latency depend on the cgroup tree, not on the published map.

**The map is process-wide and shareable.** It sits on `ProbeBackend`, one per probe, so one
observer's `control_group`, refusal or retryable state is every observer's answer while it is
fresh. That is accepted because the fact is about a name, not about the caller: the verb is
served at `observer`, where every allowed client may read the same host fact. A per-connection
map was rejected: it would multiply the children by observers and let two observers attribute
different acquisitions to the same name with no published event between them.

The public refusal vocabulary is closed: `unit-unresolvable` (nothing systemd printed establishes
a readable unit: `LoadState=not-found`, or an explicitly empty `FragmentPath` **and** an
explicitly empty `ControlGroup` too, which is how it reports an inactive synthesised `.slice`
while saying `loaded`), `unit-not-loaded` (a synthesised unit that *is* running — its
`ControlGroup` was reported — a non-empty fragment outside the authored roots, a
fragment path that is not normalised absolute, a masked unit, or a transient unit whose
`/run/systemd/transient/` fragment is not authored), `unit-not-running` (loaded, and its
`ControlGroup` was explicitly empty because it is not running), `cgroup-path-not-absolute` (the
`ControlGroup` it did resolve is not absolute), `cgroup-path-not-normalised` (it is absolute but
carries `..`, `.`, a duplicate separator or a trailing slash), and the retryable acquisition states `facts-cold`, `facts-stale`,
`facts-overloaded`, `facts-source-lost` and `facts-too-large`. Fact states stay `unsupported`
(the kernel does not provide a fact), `not-implemented` (this build does not read a fact) and
`unknown` (the fact could not be determined). The fact states are not interchangeable, and
`budget` is never used for them. The verb is served at `observer`: one worker resolves a unit
through systemd and reads each enclosing slice; the serve turn answers from the published map.

**The unit name is shaped before any resolver sees it.** `unit` is 1..256 bytes of systemd's own
charset: the class `[A-Za-z0-9:_.@\-]` plus the backslash `\` systemd uses to escape a
character. It is deliberately not §4.2's 64-byte lower-case `name` grammar — unit names are
case-sensitive and carry `@`, `:` and `\` — and it may not start with `-`: the name is handed to
the configured client as one argv element, so a leading dash is refused before it can look like an
option. A name outside that shape is `bad-request` with `detail.key` `unit`, and systemd is never
asked; the shape decides only that the name is spellable, never that the unit exists.

**One vocabulary for fact states.** A leaf `state` is not a second quality language: it maps the
`model` quality vocabulary to the four `resource-limits/1` states once, here. `value` is the
readable case (`Quality::Ok`). `absent` maps to `unsupported`: the kernel does not provide the fact
on this host — the S1 guest recorded `memory.current` and `pids.current` `absent` on the root cgroup
(`LIVE-DEMO.md` §"`absent` cells"), and M5 reports that as `unsupported` rather than inventing a
sixth state. `unreadable` maps to `unknown`; `unsupported` maps to itself; `unknown-topology` maps
to `unknown`. `stale`, `reset` and `not-sampled` cannot arise: `resource-limits` reads current
files, with no stored sample, interval or counter. `not-implemented` is the one state with no model
code: it describes this build, not the host.

| model quality | `resource-limits/1` state | why |
|---|---|---|
| `ok` | `value` | the fact was read |
| `absent` | `unsupported` | the kernel does not provide it here; the S1 root-cgroup cells |
| `unreadable` | `unknown` | the read failed, so the fact could not be determined |
| `unsupported` | `unsupported` | the kernel does not provide the fact |
| `unknown-topology` | `unknown` | the fact's meaning is not established |
| `stale`, `reset`, `not-sampled` | — | cannot arise: current-file reads have no stored sample, interval or counter |
| (no model code) | `not-implemented` | this build does not read the fact; a build capability, not a host fact |

## Availability: `hello.verbs` is the list of answers, not the list of names

The observe and operator `hello` result carries `verbs`, and a client plans its requests on it.
Before P-3 the array was a pure function of the static verb table: the shipped probe advertised
`snapshot_at`, `series_batch` and `procs`, which it could not answer, and a lawful request for
any of them returned `budget {"pool":"rows"}` / `{"pool":"procs"}` — a code `CONSUMERS.md` tells
an adopter to retry with backoff. An adopter retried forever against a permanent inability, and
the same `budget` meant two unrelated things (a real pool pressure, and "this build has no
source"). HOB-135 records the measurement.

The rule now: availability is a property of the **backend**. `Caps` beside `Backend` is a small
set of the optional sources a backend can answer from; each verb row names the source its answer
reads (`needs`); `serves()` is one function of (row, level, caps). `hello.verbs` and `classify`'s
step 9 both call it, so the advertised list and the dispatched answer cannot disagree. The level
rule is untouched: a verb the level does not know is still `forbidden` at step 6, and a verb known
at the level but unsourced is `unknown-verb` at step 9 — a permanent absence, not a retryable
budget.

**Why derived, and rejected alternatives.** The probe derives its set in `Config::caps` from the
same configuration that constructs the store. A static list duplicated from `VERBS` was rejected:
two lists to drift. A per-request "is the tier open?" probe was rejected: it spends work on the
serve turn, can get a different answer on the next turn, and makes `hello.verbs` a snapshot rather
than a contract. A new code for "known but unsourced" was rejected: `unknown-verb` already means
"known but not served here by this build" (WIRE §4.2 step 9), a client may plan on it, and adding
a code to a closed vocabulary is a wire minor for no new information. `budget` is never the
answer: it is retryable by contract and this build will never grow the missing source at runtime.

**What a probe without a history tier is for.** The live observe slice (`current`, `subscribe`,
`events`, `spans`) is the sampler's current-tick and annotation surface; it needs no stored
history. The plan-v4 store still opens its tiers (segment format, epoch, memory bound), because a
tier is bytes, not an answer, and no reader exists over it yet (P5c, `HOB-62`). The shipped probe
therefore declares `Caps::NONE`, and a build that installs a reader declares `Caps::HISTORY` or
`Caps::PROCS` beside the source it constructs — the table row then appears in `hello.verbs` and
starts answering.

## Package boundaries

`proto`, `serve` and `model` are pure libraries: no I/O, no clock reads, no threads and no
`unsafe`. The probe reads the host and hands facts to them; the store writes bytes
they produce; the client decodes bytes they describe. Purity is what makes the property
tests deterministic and what keeps a wire bug from hiding inside a filesystem call.

The workspace denies unsafe Rust by default. `act` and `kernel` declare a package-level
`allow`, while `bins/probe` declares a package-level `deny` and opts in only in
`driver.rs`. Cargo rejects combining a workspace-lint inheritance stanza with a
package-level override, so those three manifests declare their setting directly while the
other eight inherit the workspace lint. Kernel uses its allowance in exactly one audited
module, the private `activation::raw`, which holds two `unsafe` expressions: `adopt_raw`
claims a systemd-owned `LISTEN_FDS` descriptor after checking that it is an open listening
`AF_UNIX` stream socket, and `peer_credentials_raw` reads the raw `SO_PEERCRED` bytes so a
pid of 0 is rejected before any non-zero pid type exists (`HOB-90`). The kernel crate carries
`#![deny(unsafe_code)]`; outside `crates/act`, `tools/check-lints.py` pins exactly two
`allow(unsafe_code)` module overrides (`crates/kernel/src/activation.rs` and
`bins/probe/src/driver.rs`) and exactly four audited `unsafe` expressions, two in each
boundary. Held-fd adoption is the only raw-fd transfer; every ordinary host read remains
`File::open`, `read_dir` and `symlink_metadata`.

## Wire: cgroup identity selectors

The `cgroup_id` selector resolves through the key index built during the sampler's walk, and the
serve backend reads only the turn's `Arc<Tick>`. The pair therefore selects a cgroup in the tick
being served; it is not a durable record key, and hostobs does not guarantee that a key never names
a later cgroup, including after a reboot or on another host. A record that needs stable identity
keeps the reply's `inc` with `boot_id` and `epoch` and compares those fields. Because the key index is
built with the walk, a cgroup not published in that tick cannot be named by `cgroup_id`.

## Wire: why fixed-width typed columns (D4)

The topos sampler stores varint TLV values. `proto` stores fixed-width typed little-endian
columns instead: one `u32` metric index, one `u8` type, one `u8` kind, a `u16` reserved
field, then `n` eight-byte values and `n` quality bytes, padded to eight.

The measured trade is in [`SP-4-WIRE-SIZES.md`](SP-4-WIRE-SIZES.md). Like for like — both
formats carrying raw absolute counters, which is the whole point of §C.3 — the columns
cost 82.7 B per row against 62.1 B at 100 cgroups and 80.2 B against 62.9 B at 1,000: a
ratio of about 1.3×. That difference is the mandatory `u8` quality column and the row
offset column, both of which the sampler cannot express at all. The rejected alternative
was FlatBuffers: it needs a `flatc` toolchain, a runtime dependency and an image rebuild,
and it still has no zero-cost place to put "absent, not zero". Varints were rejected
because a per-value parse loop is the log2-of-magnitude cost the plan wants to stop paying
and because a varint `u64` above 2^53 invites an `f64` round trip.

## Wire: layout choices the plan left open

- **Section bodies are length-prefixed and eight-byte aligned**, and a reader requires a
  body's declared length to equal what its content needs. There are no inter-body pad
  bytes: `16 + 8 × n_sec` is divisible by eight, so alignment is a property of the layout
  rather than a rule to police at every body.
- **The dictionary travels inside the block frame** (section kind 5) rather than as a
  separate `DICT` frame on the block path. §B.3 allows a complete generation to precede
  the values that use it; carrying it inside the block is what makes an exported segment
  self-contained (§C.5) and a fixture a single file per case. The `DICT` frame type stays
  defined and unconsumed (`HOB-6`), so a later package can split it out without a wire
  change.
- **An unknown *optional* section is skipped by its declared length and reported** in
  `Block::skipped_sections`; an unknown *required* section fails the block. A **known**
  section carrying any version this codec does not implement — older or newer — is
  refused even when optional: decoding an older body as version 1 would report values the
  sender never wrote.
- **The header's row count is the single authoritative count** for rows, columns and
  history buckets. A section that disagrees is a typed refusal, never a truncation or a
  guess.
- **Oversize is refused before allocation.** A frame declaring more than 16 MiB is
  rejected without using that number as an allocation size, and exactly 16 MiB is legal.

## Wire: one registry for the closed code list (D-HOB128-1)

WIRE §10's closed list existed as four copies — `Code::ALL`'s order and `Code::name`'s spellings,
`client::ERROR_CODES`, the Python fixture `python/tests/fake_probe.py`'s list and §10's prose —
held together by pairwise text pins (`ERROR_CODES` against `Code::ALL`, the fixture against
`Code::name`'s arms, `Code::ALL` against `name()`). §10 was pinned only to the enum, pairwise — a
WIRE-side edit and an enum-side edit could agree while the published contract changed with no
third, independent copy to disagree — and the fixture was pinned to `Code::name`'s arms,
never to §10. The drift survived in the pairs
nobody spanned: the fixture was missing `data-gap` and `unit-not-running` while a test asserted
it held every code, and `unit-not-running` reached the server with no client counterpart. A
pairwise pin covers the pair somebody wrote, and the pair nobody wrote is where the list drifts.

**`D-HOB128-1`: the list is one data file, and every copy is compared to it.**
`fixtures/registry/error-codes.json` holds the Rust identifier, the wire spelling, the fixed
`message`, the `detail` keys and the 1-based `position`, in §10's published order. Each copy has
one comparison to that file, one test per copy, and a failure names the copy and the code — the
counts, the first position whose order or spelling disagrees with both sides' text, and every
name one side has and the other lacks. Nothing is generated from the file: the enum, the Rust
lists and §10 are written by hand, and the comparisons are what keep them one list. Add a code
to the registry first;
[the recipe](ADDING-AN-ERROR-CODE.md) is the five-file change.

**The order has a witness of its own.** Every entry states its 1-based `position`, and both
loaders (`test-support/error-codes.rs`, `python/tests/test_closed_vocabularies.py`) assert the
positions are exactly `1..N` in the file's order: a reorder that leaves the numbers behind
fails, and so does a renumbering that contradicts the order, naming the entry and both numbers.
Without it a reorder applied to the registry *and* every copy would be green, because every
comparison reads the registry. `position` does not catch that coordinated edit: moving every
entry, renumbering `1..N` and reordering every copy changes the published contract itself, and
nothing outside the registry records the list's order. The obvious external anchor is not one:
§5.4's connection-fatal sentence and §4.13's refusal vocabulary are set presentations with
orders of their own that differ from this list's (§10 says the fatal codes "are a set, so that
sentence does not define a second ordering"), and the fatal ten are not the first ten positions
— `bad-request`, `unknown-verb` and `forbidden` sit between `shutting-down` and
`binary-required`. `Code::fatal()`'s order is the enum's copy, not a third fact. That anchor
would have encoded a false statement; what `position` does not cover is named here instead of
implied, and the coordinated reorder is a change to the published contract that only review
can catch.

**The header is read, so neither field can go stale silently.** The file also states
`version: 1` and `presented_in: "docs/WIRE.md section 10: Wire error codes"`. Both loaders read
both: the version must be 1, and the named section's number and title must be a heading the
document has, so moving or retitling §10 fails the registry's load instead of leaving the file
pointing at a section that no longer exists.
`presented_in`'s path is repo-relative: each loader resolves it beside the repository root, so
an absolute path is not accepted. The fields of the file and of every entry are closed sets: an
unread field fails the load rather than standing as a claim without a witness.

**Alternatives, and why they lost.**

- **Do nothing: the pins "cover" it.** They do not, and this round's drift is the measurement:
  §10 was pinned only to the enum, pairwise — a WIRE-side edit and an enum-side edit could agree
  while the published contract changed with no third, independent copy to disagree — and the
  fixture was pinned to `Code::name`'s arms, never to §10. A different test asserted the
  fixture held every code. A pin is only as wide as
  the pair in it.
- **A `build.rs`-generated `.rs`, or a generated copy of the list.** The enum's variants must
  exist as source anyway, so generation puts the list back in a second place — a build step
  writing a copy from the registry, which then needs its own comparison or becomes the drift it
  was meant to prevent. It also reads a repo-relative path at build time: a packaged crate and a
  `cargo build --offline` from a clean checkout have no such path, and these crates are
  `publish = false` today only by accident of being internal. The cost buys no failure the
  comparisons do not already have.
- **A doc-rendered table only.** §10 would become a generated copy of the enum, so the writer is
  a pairwise pin with a formatter, and the three code copies stay unjoined.
- **A `const fn`-derived list.** A `const fn` can derive an index sequence; it cannot carry this
  record. The registry holds per-code prose (`message`), a `detail` key list and the Rust
  identifier, the enum's variants are declared by hand whatever happens, and ordering by
  derivation would put order and meaning outside the one file — the defect again.

**Where the file lives, and what is deliberately not in it.** It sits under `fixtures/registry/`,
not `fixtures/wire/`: that directory's enumeration already skips two non-case files
(`quality.json`, `event-names.json`) in five hand-maintained allowlists, and a third vocabulary
there would grow five copies of that list — the same defect one directory over. No build step
reads the registry: the tests read it by path beside `CARGO_MANIFEST_DIR`. A fatality is not in
it: §10 defers "the connection-fatal ones" to `Code::fatal()` and §5.4's own order, so §5.4 owns
that fact and its copies (`FATAL_CODES` and `serving_hostile`'s `FATAL`) stay pinned by §5.4's
own tests.

**The public surface: the vocabulary is the same, the container changed.** `Code::ALL` and
`ERROR_CODES` became slices (`&[Code]`, `&[&str]`; a `const`'s reference is `'static` implicitly,
and clippy's `redundant_static_lifetimes`, denied by the lint lane, rejects the spelled form) so
that neither `[Code; 28]` nor `[&str; 28]` remains: a reorder of the same length was silent under
those counts, and the lists' lengths are now compared to the registry's. Indexing, `.len()`,
`.contains()` and `.iter()` read the same; `for code in ERROR_CODES` and `for code in Code::ALL`
now yield `&&str` and `&Code`. `Code`'s variants are unchanged, so an adopter's exhaustive
`match` on `Code` is unaffected; and no document or example spelled the old array types. The
compatibility fact is where an adopter meets the list: the README's registry paragraph states
both slice types and the `&&str` an iteration yields.

## Data model: why identities are incarnations

Plan v4 §C.1: a cgroup's identity is an incarnation id minted for `(mount id, cgroup
inode)`. The path is a *label*. The reasons, in the order they matter:

1. A path can be re-used by a different cgroup (a re-created container), so a path key
   silently joins two different lifetimes and produces a rate across a boundary.
2. A path can be renamed while the cgroup lives on, so a path key silently splits one
   lifetime into two.
3. Matching by inode survives the rename and separates the re-creation.

The registry therefore retires after **two consecutive absent scans** (missing one scan is
not deletion), a rename keeps its id with an updated label, and a retired key that
reappears is minted again with a fresh id and never reused (`Incarnation::UNASSIGNED` is
0 and ids start at 1). Process identity is `(boot_id, pid, start_ticks)` for the same
reason: a bare pid is recycled.

## Data model: why a cgroup name that is not UTF-8 is counted, not escaped

A label is the cgroup's real path relative to the configured root, carried as a UTF-8 string
(WIRE §4.7). The filesystem's names are bytes, so a name can exist that no label can carry.
D-P6A-2 settles that case by counting: the walk counts the directory once in
`probe.cgroups_skipped`, publishes nothing for it or its subtree, and never invents a
spelling. `kernel::fs::Entry` keeps the name as the bytes the filesystem reports (`OsString`)
and offers `Entry::label()`, so the listing does not decide for the producer and the producer
never receives a rendered name it could mistake for the cgroup's.

Rejected alternatives:

- **A percent (or other) escape, published as a row.** It needs a new WIRE rule — an escape
  prefix, the escape of the prefix itself, and a way for a client to tell an escaped label
  from an ordinary one — and it changes what `path`/`prefix` selectors mean. The cheapest
  forms are also not injective across every byte name without escaping every ordinary label.
- **A lossy rendering (`to_string_lossy`).** This is what the code accidentally did before:
  one replacement character can stand for many distinct byte names, two different cgroups
  collapse into one label, and since the invented path resolves to whatever real directory
  carries the rendering, a row can point at the wrong directory. A consumer cannot tell the
  row from the cgroup it names.
- **Refusing at start-up.** A cgroup can be created after start-up (a delegated subtree), so
  a start-up refusal is not a stable rule, and one odd name would make the probe unstartable
  for every other cgroup.
- **Descending with the raw path and labelling descendants under the parent.** Every
  descendant's label would have to carry the unlabelled component, so no descendant is
  addressable either; giving rows the parent's label would give a row a label that is not its
  path.

The accepted cost: such a cgroup and its subtree are invisible to clients, and the only
signal is the lower-bound counter `probe.cgroups_skipped`. The alternative is an
addressable-looking row that names the wrong thing.

## Data model: why quality is a mandatory column

§C.2: zero is a value; absence is never zero. The sampler stores a value or a state code
per value, but nothing that says "absent" without writing a zero, so a consumer reading a
missing file as `0` is indistinguishable from a real zero. `proto` therefore writes a
`u8` quality for every value and never omits a row: a missing sample keeps its eight
bytes and the quality code says not to read them. `model::Sample::missing` refuses
`Quality::Ok`, so an absence cannot masquerade as a measurement even in memory.

## Data model: rates over the actual interval

§C.3 and SP-2: counters stay raw `u64` on the wire and on disk. `model::derive_rate`
divides the delta by the **actual** monotonic interval between the two readings, so a
missed sample widens the interval and yields the average over the whole gap instead of
inflating one nominal bucket. `dt = 0` and `dt < 0` produce no rate at all (the second is
refused, not clamped). A decreased raw counter is `NoRate::CounterReset`: the current
reading is the new baseline and no delta of either sign is invented.

**Counter wrap is deliberately not inferred** (`HOB-1`). Without a declared counter width
and a plausibility policy, a wrap and a reset are indistinguishable, and guessing one is
an invented rate — exactly what §C.3 forbids. The classifier is the single place a
declared-width policy would be added.

The no-rate outcome maps onto the closed quality vocabulary as: no baseline or zero-length
interval → `not-sampled`; reversed interval → `stale`; reset → `reset`; a missing sample
propagates its own code; a value of the wrong type → `unsupported` (a caller defect
visible in the quality column instead of a panic).

## Data model: the sampler serves the table, and absence carries a reason

`HOB-129` found nine names the model table declared and the sampler never published: a consumer
that built a selection from the table (which [`LIVE-DEMO.md`](LIVE-DEMO.md) tells it to do) got a
silently shorter column set. `D-HOB129-1` decided that the sampler grows to serve the table, not
that the table shrinks to what the sampler happened to read. Three reasons.

**A column is not a promise of a value.** A fact the kernel does not expose on this host still
gets a column, with an `unsupported` or `absent` quality; a name with no column is
indistinguishable from a name the server has never heard of, so the consumer cannot tell "this
host has no zswap" from "this build has no zswap column". The table is the vocabulary and the
quality byte is the answer; folding the two together loses one of them.

**The vocabulary is what the estate acts on.** zswap and KSM state, the OOM-kill count and the
host's busy share are facts a host decision is written against, so their names belong in the
model whatever one kernel version answers.

**A declared name needs a producer.** The table is a promise that a column exists, and a stored
selection, a recorded transcript or a consumer's own config may name any declared metric; a
declared name that no sampler can ever fill is a lie the vocabulary tells. Removing one is
therefore a producer decision, not a compatibility one: an unregistered requested metric yields
**no column**, not a refusal (WIRE §4.7), so a stored selection that still names it simply loses
that column. The one name that did leave (`probe.resets`) left because it could never have a
correct producer, not because it was inconvenient to serve.

**Three reasons a cell can be missing, and they stay distinct.** `unsupported` is a feature the
kernel does not provide here (zswap not loaded, debugfs unmounted, KSM not compiled in);
`unreadable` is a file that is present but does not parse; `absent`/`not-sampled` is a fact the
sampler took no reading for in that tick. A measured zero is a fourth thing, and only a read that
produced `0` may say it. The sysfs readers map a missing feature file through the same
`Absence::Feature` the cgroup readers use, and a parse failure keeps its own `unreadable` code, so
the reasons do not collapse into one another.

**The base page size is read, not assumed.** `/sys/kernel/debug/zswap/stored_pages` counts pages
and the model declares `zswap.stored_bytes` in bytes, so the conversion is
`stored_pages × AT_PAGESZ`, with the page size read once from `/proc/self/auxv` in
`Sampler::new` and carried for the process's life (a constant of the process, not of a tick; a
failed read is the same honest state on every tick rather than flickering). A
literal `4096` is correct only on a 4 KiB-page kernel and under-reports on the 16 KiB and 64 KiB
page targets by a factor of 4 or 16; publishing the page count under a byte name is the same
error without the multiplication. When the page size cannot be read, the cell takes that read's
own code instead of choosing a factor.

**A switch is a closed code, not the file's text.** `/sys/module/zswap/parameters/enabled` writes
`Y`/`N` and KSM's `run` writes `0`/`1`: one two-state fact in two spellings, and a State column
carries `Switch`'s code (`0` off, `1` on). Rejected: passing the text through and letting each
consumer map it, which turns one closed table into as many vocabularies as there are consumers,
and leaves an unmapped spelling to become a silent unknown or a per-consumer error.

**`probe.resets` was un-declared, not stubbed.** `D-HOB129-1` forbids a counter with no producer:
a stub zero cannot be told from a measured "nothing was reset". The daemon's own counters are
`probe.cgroups_skipped` and `probe.ticks_skipped`; the events ring's `EventsStats::displaced` is
event loss and has no path into the sampler. Rejected: declaring the name with an always-`absent`
column (a column that can never carry a value answers no question), and reporting `displaced`
under a reset name (a different fact with a different meaning).

**`cpu.busy_pct` measures its own interval.** The fact is computed from the sampler's own two
`/proc/stat` aggregate readings, so the interval is the tick period widened by any skipped
deadline. The first tick is `absent` (no previous reading, no interval), and so is a `/proc/stat`
with only per-CPU rows (the aggregate keys are not there); a known tick column the file does not
list (an older kernel writes fewer than ten) is `unsupported`, not `absent`; an interval in which
no tick advanced is `not-sampled` (`0/0` has no rate); a tick counter that went backwards is
`reset`. Rejected: carrying the previous value
through a skipped tick (an interval that was not measured would publish a measurement),
clamping a backwards counter, and dividing by the nominal period instead of the actual one — the
rule §C.3 already states for every rate. `guest`/`guest_nice` are excluded from the sum because
the kernel counts them inside `user`/`nice` already (proc(5)); adding them would double-count a
guest's time.

**The drift cannot recur.**
`the_registry_and_the_sampler_publish_one_set_of_names_in_both_directions` compares the two
tables as sets and fails naming `registry-only` and `sampler-only` separately (`derived.cpu_pct`
is excepted by its `Source::Derived`, not by a hand-kept list). A registration with no mapping is
the failure that hid nine names for a release; a mapping with no registration makes
`Sampler::new` refuse at startup. The registry-only direction fails the guard by name; the
sampler-only direction is a startup refusal that the lane's fail-fast reports before the guard
itself can run (the demonstration record in `KNOWN_ISSUES_TODO_BACKLOG.md` shows both). Neither
direction can now pass as a silent column count.

## Start-up: a cgroup root that cannot be sampled is refused (D-P5-1, HOB-78)

`Sampler::new` checks the configured `cgroup_root` before reading anything else: the path must
exist, name a directory, and carry a readable `cgroup.controllers` file — the one entry every
cgroup2 directory has, the mount root included, and which a plain directory does not. A failure
is `SamplerError::CgroupRoot`, which `main` prints as one stderr line naming the configured path
and exits 2 (the same start-up refusal path as a bad store or a missing metric).

**A path is judged by what it names, never by how it was spelled.** The metadata step is `lstat`
(the path's own last component), so a symbolic link is accepted there and the marker read —
which follows the link, as every reader the walk uses does — decides the verdict: a link to a
cgroup2 tree passes, a link to a plain directory is refused for the missing marker, and the
trailing-slash spelling of the same link reaches the same answer, because `lstat` resolves a
trailing slash. Refusing a link with its own reason was rejected: one tree would then have two
start-up verdicts depending on how the operator typed it, and the probe would refuse a root the
documented demo tools' own `Path.is_dir()` preflight accepts. The root row's identity still
comes from the path's own last component (`cgroup_identity` is `lstat`), unchanged by this item:
a link root is keyed by the link's inode, which is a labelling oddity and not a refusal.

**Why refuse rather than publish a status bit.** A wrong root yields zero rows on every tick, and
the `probe.*` metrics that would say so live on the root row, which is then absent: the tree
cannot carry the fact about itself. An honest per-tick signal would need a fact outside the
tree — a new `status` field or a new metric with a producer independent of the walk — plus a
wire statement, a client-side check in every consumer, and it would still have to be told apart
from a legitimately empty selection, which is a successful zero-row answer (WIRE §4.7). The
refusal costs one probe restart and names the path; the status bit would cost an additive wire
key and put the burden on every client to notice a fact the server knew before its first tick.

**What the check does not claim.** It is a start-up check: a root that is unmounted while the
probe runs is not covered. It checks the marker's SHAPE, not its meaning: a cgroup2
`cgroup.controllers` is a space-separated list of lower-case controller names (`[a-z0-9_]`), and
an empty list is legal for a cgroup-namespace root, so a plain directory that carries a file of
that name holding a controller list still passes — what no longer passes is a stray, stale or
unrelated file of the right name, which was most of the misconfiguration this check exists for.
The names themselves belong to the kernel version, and a future controller whose spelling leaves
that alphabet would be refused at start-up: the cost of not re-deriving the alphabet per kernel.
The read's 4 KiB bound is the one other limit on that: a larger file is not a controller list and
the root is
refused. Matching the
mount's `cgroup2` type in `/proc/self/mountinfo` instead would have made a fixture tree and a
bind-mounted subtree depend on mount-table spelling; the kernel's own per-directory file is the
cheaper witness.

## Dictionary decoding: the wire list is the sender's numbering

`Dictionary::intern` de-duplicates and re-labels, which is correct for a *live* table
(plan v4 §C.1: an incarnation's label is not its identity, so a rename keeps the entry and
its index) and wrong for a *wire* body. `decode` therefore never trusts `intern`'s index: it
checks that the entry it just interned came back at the position the sender wrote it and
refuses with `duplicate-dictionary-entry` otherwise. Deduplicating instead would shorten the
table and shift every later index, which is precisely the meaning change §B.3 forbids, and
would make the two decoders disagree with no fixture to catch it.

The aggregation mask is treated the same way: it is **derived** from the metric kind, so the
decoder requires equality, not "no extra bits". A strict subset used to decode and then be
re-widened by `encode`, which silently discarded the sender's restriction; a subset is now
`dictionary-entry-mask`.

A reference is also checked for **kind**, not only for range: a row must name an
incarnation, a column a metric, and a column's declared arithmetic kind must agree with the
dictionary's facts. Range alone would let a consumer print a metric name as a cgroup, or
aggregate a gauge by counter rules, while every individual field looked valid.

Finally, the block's shape rules are about **presence**, not about counts: rows and time
sections are mutually exclusive even when both are empty, and a non-zero row count with
neither section is `no-rows-or-time` on both the encode and the decode path. There is no
"rowless host-scope block" in this codec: values that carry neither an entity nor a bucket
cannot be addressed, so inventing a layout for them would be a new mode with no specification
behind it. If a later package needs host-scope values that are not per-incarnation, that is
a deliberate schema addition (a new section kind with its own fixture), not a relaxation of
this rule.

## Cross-language conformance with one shared vocabulary

`fixtures/wire/*.bin` are canonical bytes and `*.json` their decoded typed values.
`fixtures/rates/rates.json` pins the arithmetic of the rate rules with the computation
written out in each case's `doc`. The contract binds **three** implementations: the Rust
encoder/decoder, the Rust rate derivation, and a standard-library-only Python reference
codec written from the layout, not from the Rust code.

`hostobs-proto` depends on `hostobs-model`: quality, values and the metric facts whose wire
codes the dictionary writes have one Rust definition in `model`. The fixture is still a
cross-language oracle, so the Rust codec, the Rust rate derivation and the independent
standard-library Python codec all assert the same bytes and decoded JSON. The registry-set
identity image allowed this dependency without rebuilding for a workspace-member-only
`Cargo.lock` edit.

The tiny test-only JSON reader lives in `test-support/json.rs`, outside the workspace
members, so the judged codec keeps `model` as its only dependency and its test tree does not
pull `serde_json` into the workspace lock.

## Query views and snapshot labels

The probe's serving core consumes typed immutable query views through `QueryBackend`; production
collection and store/procfs adapters live behind that seam. A snapshot view pins the exact entity-label
bytes selected at open so a delayed read cannot silently change its dictionary. The serving request
retains only the incarnation and UTF-8 label byte length needed for exact frame preflight. P5c owns the
source-side pinning and must bound any retained label generations along with its other view state.
P5b serving tests prove the typed boundary, not the production pinning or collection path; M2 live-data
exit needs the integrated P5c source.

## Query views and snapshot labels

The probe's serving core consumes typed immutable query views through `QueryBackend`; production
collection and store/procfs adapters live behind that seam. A snapshot view pins the exact entity-label
bytes selected at open so a delayed read cannot silently change its dictionary. The serving request
retains only the incarnation and UTF-8 label byte length needed for exact frame preflight. P5c owns the
source-side pinning and must bound any retained label generations along with its other view state.
P5b serving tests prove the typed boundary, not the production pinning or collection path; M2 live-data
exit needs the integrated P5c source.

## Collecting the host: what was ported from the sampler, and what was changed

The `kernel` crate is the port of the topos sampler's collectors (tag
`archive/topos-sampler-poc-20261105`, commit `193bf601f`, path `topos/sampler/`), under
four decisions.

**One `Fs` trait, one root, no ambient filesystem.** Every reader takes a [`Fs`] and a root;
`RealFs` is the only implementation that touches the host and it offers exactly `read`,
`read_prefix`, `list` and `meta` — no write, create, remove, rename or spawn operation
exists to misuse, and `tools/check-lints.py` additionally refuses the write tokens in this
crate's sources. The sampler read paths directly, which is why its fixture tests had to
build real trees and why a path typo was a runtime surprise. Here the whole cgroupfs and
`/proc` fixture trees are committed files, so the tests are host-independent by
construction (this estate's rule that no test result may depend on host load).

**Bounds are arguments, not literals.** Every read takes a byte bound, every listing an
entry bound and every parse a line bound; `Bounds::POLICY` is the probe's policy value and
a test passes a tiny value to force the refusal. The sampler had `SLURP_MAX = 64 MiB`
inline and truncated a too-long directory listing; a truncated listing is a *wrong* answer
(the tasks past the bound look absent), so here an over-long listing is `not-sampled`, and
a file past its byte bound is refused rather than read into memory.

**A parse failure is a code, never a zero.** The sampler stored `0.0` with a state code
beside it, so a consumer that read only the value got a fabricated measurement; several
collectors also skipped a line they could not parse, which made the metric silently
disappear. Here each metric keeps its name and carries a quality code: an unparseable
value is `unreadable` for that metric only, one bad field of `io.stat` makes the whole
counter sum `unreadable` (a partial total is a wrong number that looks right), and a
missing optional file is `absent` or `unsupported` according to a code the caller declares
(`Absence::Controller` versus `Absence::Feature`). Nothing in a reader writes a zero for a
failure.

`cgroup.freeze` is the cgroup's own freeze setting; `cgevents.frozen` is its effective
state, including a frozen ancestor, and `cgevents.populated` says whether the cgroup or any
descendant has a live process.
Missing `cgroup.freeze` or `cgroup.events` files are `unsupported`; a missing key in a
successfully read `cgroup.events` file is `absent`, because the quality vocabulary treats a
missing key as absent and reserves unsupported for a fact the kernel does not provide.

**Unknown device topology is a state, not a bottom device.** The sampler asked each device
whether its `/sys/dev/block/<dev>/slaves` listing was non-empty and reused the last answer
on failure, treating an unclassified device as bottom (`last.get(dev).copied().unwrap_or(true)`);
a failed read therefore summed a stacked device's counters into the cgroup aggregate, and
the aggregate double-counted. `cgroup::TopologySource` makes the answer an explicit
three-valued input and an `Unknown` device makes the aggregate
`QualityCode::UnknownTopology` with **no** values at all. `HOB-20` records the fix, `HOB-21`
the still-missing `/sys` implementation (so every production `io.*` aggregate is
`unknown-topology` until the probe supplies one — an honest state rather than the bug
again).

**No path-keyed identity.** The cgroup key is `(device, inode)` and the process key is
`(boot id, pid, starttime ticks)` (`identity.rs`); a path is a label. `st_dev` stands in for
`statx`'s mount id because `unsafe` is forbidden here (`HOB-18`), and `CLK_TCK` is a
caller-supplied fact (`ClockTicks`) rather than an assumed 100.

**The sampler's scheduling was deliberately not ported.** Reading `/proc/<pid>/cmdline`
takes the target's `mmap` lock, so for a task stuck in `D` state the read blocks; the sampler
hid that behind a three-worker pool, a 64-slot queue, one in-flight read per pid and a 2 s
deadline. `kernel` owns no threads: it exposes a bounded, blocking read plus the privacy
contract (`cut_to_word` + `redact`, with the sampler's own test cases), and the caller that
wants a pool implements one. What *was* ported is the part that can leak a password: a long
line is cut at a word boundary so redaction never sees half a secret, and a vanished
process is a typed `Missing` rather than an empty string.

The production query contract publishes the newest bounded process scan. Acquisition is weakly
consistent: procfs listing and per-process reads cannot promise that every returned process coexisted
at one instant. `coverage.complete` describes a complete bounded listing/inspection procedure, not an
atomic host snapshot. After publication, membership, optional fields and coverage are immutable so
cursor replay is stable. No or expired scan is a `budget` refusal, not an empty process list. Optional
fields are captured before publication; the source must keep potentially blocking cmdline reads behind
a bounded worker policy so one task cannot stall scan publication without bound.

**Clock injection instead of the host clock.** `ManualClock` makes every assertion about a
wall jump, a monotonic interval or a reboot deterministic; `SystemClock` is the only
non-test clock and reads absolute `CLOCK_MONOTONIC`, `CLOCK_BOOTTIME` and `CLOCK_REALTIME`
through rustix's safe `time` API without adding another `unsafe` item.

**A field is named by the kernel's own field number, and the index is derived.** `/proc`
files are positional: `/proc/<pid>/stat` has no names at all, and `statm`, `loadavg` and
the `cpu` rows of `/proc/stat` are the same shape. An index written beside a field number
is a second copy of the same fact, and the two copies can disagree — which is exactly what
happened: `parse_stat` declared `(9, field 12)` for `minflt` and then matched `9 => minflt`,
so it read field 12 (`majflt`) and field 13 (`cmajflt`), the process's *children's* faults
(`HOB-23`). The helper, the fixture and the SP-2 assertions had been written from the same
wrong table, so nothing went red. The rule the fix applies: a reader declares **field
numbers** and derives an index through one `STAT_FIELD_OFFSET` (field 3 is index 0 after
`comm`), the fixture and the test helper are generated from field numbers too, and one test
gives field `n` the value `n` so every assertion proves its own field (a slip of one is a
different number). Keyed files (`cpu.stat`, `memory.*`, `statm`'s sibling `status`, the
PSI files, the limits) cannot slip this way because the name travels with the value; their
tests now use distinct per-position values anyway.

**A read bound applies to bytes read, never to a reported length.** Refusing by `metadata.len()`
looks stricter and is wrong in both directions: a sysfs attribute reports one page (4096)
whatever its content, so a 20-byte attribute under a 256-byte policy cap was refused, while
a `/proc` pseudo-file reports 0 and still answers with text. The bound is therefore a
`take(max_bytes + 1)` on the read, with `saturating_add` so `usize::MAX` ("no bound") means
the whole file rather than a wrapped limit of 0 (`HOB-24`). A sum has the same rule: a total
that overflows is `unreadable`, never clamped at `u64::MAX` — `saturating_add` is for a
budget, `checked_add` for a reading (`HOB-25`).

**What SP-2 joins.** The SP-2 tests feed kernel `Reading` values directly to
`model::derive_rate`; they do not reproduce the rate arithmetic. The clock and identity
claims are observed through that one call across the crate boundary, while `model` keeps its
own `fixtures/rates/rates.json` cases and the classifier test. The hand-computed answers
therefore exercise the production derivation, not a parallel helper.

## Storing the history: one write module, four bounds, and a named tail

The `store` crate is where plan v4 §A.3/§A.4/§C.5 stop being intentions. Five decisions
carry the shape of it.

**One module performs every filesystem mutation.** `crates/store/src/fsio.rs` is the only
place in this crate (and, by extension, in the non-`act` part of the workspace) that opens
anything for writing, creates, truncates, renames, removes or lists a directory. Every other
module holds a `StoreDir` and can only call it. That is not a convention anyone has to
remember: `tools/check-lints.py` refuses the write tokens (`.write(true)`, `O_WRONLY`,
`O_RDWR`, `create_dir(`, `create_dir_all(`, `remove_dir(`, `remove_dir_all(`,
`Command::new`) in every Rust source outside `crates/act` and this one file, **tests
included**, which is why the test temp-directory helper is `fsio::testdir::TempDir` and
nothing else. `tools/check-lints-mutation.py` (a `lint` lane step) proves the guard bites: it
plants a `.write(true)` in `queue.rs`, a `create_dir(` in `tier.rs`, a `Command::new` in
`bins/probe`, a whole new `.rs` file containing a write, and a `#[mutants::skip]` inside
`fsio.rs`, and asserts each is reported — then asserts the baseline and `fsio.rs` are not.
A lint that cannot go red on a planted write is a lint that certifies nothing (plan v4 §A.3
asks for exactly this mutation check).

**Four failures, four typed answers, and a counter for each.** Plan v4 §C.5 names the four
ways a store can fail quietly, and none of them is allowed to be quiet here.

| failure | answer |
|---|---|
| disk fill | `StoreError::NoSpace` from `ENOSPC`, counted as a write failure; a submit that cannot be queued is a *reported* drop |
| RAM growth | `writer_queue_bytes`, `dict_active_max`, the query's own row/byte limits and the events ring's byte cap — all refusals, never a growing collection |
| torn file | the tail is *detected* at open: `TailState::Incomplete` is truncated back to the last good record and counted (`torn_repaired`), `TailState::Corrupt` is renamed `<name>.corrupt` and counted (`quarantined`) |
| silent loss | a drop is returned by `submit` and accumulated in `QueueStats`/`StoreStats`; loss and ``lossless()`` are opposites by construction, so an uncounted drop has no representation |

A corollary that cost a fix round: a segment may only be removed when it is *this* store's
file by both name **and** header kind. A right-looking name holding another corpus's
segment, a symbolic link, a subdirectory, and an unrelated file are all reported as notes and
left untouched (`tier::tests::a_segment_of_another_corpus_in_this_directory_is_reported_and_never_touched`).
A store that deleted a file it merely recognized would be one `rename` away from destroying a
boundary's worth of a neighbouring tier.

**A segment's payload kind is its corpus, not a parameter.** `TierKind` owns
`payload_kind()`, `record_kind()` and `frame_type()`; the header refuses to encode a payload
that disagrees with its kind (`TierKindMismatch`), a record's own envelope kind is checked
against the segment it lives in (`RecordCorpus`), and the reader refuses either mismatch
rather than decoding one corpus's bytes with the other's rules. `store` calls
`hostobs_proto::frame::StoredFrameFields::parse_header` for the fixed header fields, then
applies its configured payload bound, declared length, corpus frame type, exact SECTIONED flag
and reserved-word checks in the order its stored format has always used. The storage parser
deliberately defers `SECTIONED`'s BLOCK-only wire rule because the canonical events segment
stores the EVT+SECTIONED shape. `proto` and `kernel` use `model`'s quality and value types;
`store` keeps only wire bytes and quality bytes, has no local quality or value type, and
declares `model` for the future HOB-39 decoded-row join.

**Eviction is by whole segment, oldest first, and `next_seq` is a water mark.** A tier's
ring is ordered by `(start_s, seq)` and evicts from the front while the segment's entire span
is older than `keep_s`, then while the total bytes exceed `cap_bytes` — `keep_s` first, the
byte cap second, whichever bites first. Sequences only move forward: `seq_water` remembers
the highest sequence the directory has ever shown, so a quarantined or evicted `hot-0-0.seg`
is never reused and a restarted store cannot silently inherit a name whose bytes it did not
write. Re-opening a tier rescans the directory and raises the water mark from what is there.
The cap is strict: exactly at the cap keeps every segment (the bound is `<=`), one byte over
evicts, and a cap below a single segment's size drops the open one too — it is still the
oldest.

**A torn tail is a state, not an exception.** The reader returns `TailState`
(`Complete`/`Incomplete{offset}`/`Corrupt{offset, reason}`) with the good end, the footer
facts and the last good record index, so the caller decides: truncate and continue (an open
segment after a crash) or quarantine (bytes that are not a record at all). A tail of *pure
zeros* is `Incomplete`, not `Corrupt`: it is the shape a power cut leaves on a size-extending
filesystem, so only the unwritten part is cut and the completed records stay in service —
quarantining a whole durable segment for a fault that damaged no record would cost history for
the commonest crash shape. A tail of any other bytes is still `Corrupt`. The seal is atomic
in the only order that survives a crash — write the whole segment to a temporary name, append
the footer, `fsync`, rename onto the final name, `fsync` the directory, unlink the open
name — and `docs/SEGMENT-FORMAT.md` specifies that order because the seal's correctness is a
property of the *sequence*, not of any single call. A test kills each step of it
(`M1c-5`: "the seal copies onto the final name, with no temp name and no rename" survives no
test); a seal that *refuses* before the rename puts the handle and the ring entry back and
leaves no `.tmp` behind (`M1c-21`), because a tier that lost its open handle to a failed seal
would append the next record behind a file nobody owns.

**The crash window a seal creates is repaired at the next open.** Between the seal's rename and
its unlink both `<n>.seg` and `<n>.seg.open` exist with the same `(tier, start_s, seq)`. The
rescan verifies the sealed file first and removes the open twin (reported in
`stale_open_removed`), instead of adopting both: a reader that took both would count the bytes
twice, serve every record twice, and `reopen_open_segment` would append behind a file whose
records had already left (`M1c-14`). The twin is removable because it is provably the store's
own — the same name parse and header check every other removal takes.

**One damaged or unreadable file never makes a tier unopenable.** A header that is *not this
format's* is a foreign file (reported, untouched); a header that *cannot be read* (EACCES, EIO,
a race) is a different fact and is counted in `unreadable`, also untouched, because a store only
removes what it can prove it wrote. A repair or quarantine that itself fails is reported rather
than propagated (`M1c-20`); the two facts stay in two fields so "could not determine" is never
reported as "there is nothing there".

**A file past the read bound is taken out of service, never skipped.** Skipping was the original
shape and it was wrong: a file outside the ring is outside the byte total, so eviction never
reaches it and the disk grows past the configured cap. The bound itself is tied to what the
writer may produce — `StoreConfig::check` refuses a `max_file_bytes` below any tier's own
`segment_file_bound`, which is what makes "a file bigger than the bound is not ours" a fact
rather than an assumption (`M1c-15`).

**The store's own files are owner-only.** Every segment is created `0600` and every directory
`0700`, set at creation through `fsio` rather than left to the caller's umask: a segment carries
the probe's sampled history, and the `lint` boundary means there is exactly one place that can
set this (`M1c-22`).

**A tier's tmpfs check resolves the path before it compares.** The mount table lists what the
kernel resolved, so a configured path that still carries `..` or crosses an intermediate link
is a typed refusal; two mounts at the same point resolve to the **last** line, which is the one
the kernel exposes (the earlier one is shadowed, and treating it as live is exactly the
tmpfs-that-is-really-a-disk case the check exists to catch). `tmpfs_only()`/`all_of()` are
`#[cfg(test)]`, because a production caller that could build its own table would hold a bypass
(`M1c-18`, `M1c-19`).

**Reads are bounded and never panic.** `Tier::range` and `Store::range` skip whole segments
on their recorded `first`/`last` timestamps before reading any record, take a row bound and a
byte bound, and stop at either; a corrupt segment inside the window is a typed decoder error for
that segment, not an abort of the query. Nothing in the crate indexes a slice without a
checked length (`crc::checked_region_len` is the only arithmetic that can wrap, and it refuses)
and nothing panics on fixture-shaped corruption — the golden fixture suite decodes each file
and the Python reference decodes the same bytes independently.

**What an answer is, and is not (`HOB-39`).** A range answer remains the stored payload — the
whole `proto` BLOCK frame, byte-identical to what was written — plus the record's own time and
incarnation list. The quality bytes are inside that payload, so nothing is lost. Decoding is
still the caller's step; the store now has the dependency needed to join the payload to
`model` rows, but no such API exists yet. Keeping the current range answer raw also avoids
making every segment scan decode data the caller may not ask for.

## Why the probe stamps span time

`t_mono_ns` on every event is taken from the server's current turn's monotonic clock, and `real_ns` is
derived from the wall-clock/monotonic pair read at startup (WIRE §4.12). A wall-clock step after startup
— an NTP correction, a guest resuming from a save, a container whose clock is set late — therefore cannot
move an event's time relative to the samples taken around it, because both halves of the join come from
the same monotonic timeline. The server only converts to wall time at the edge, with a fixed offset.

**Rejected: the client's own timestamp.** A timestamp supplied by the annotating process looks simpler
(nothing to convert, the emitter knows when it acted), but it is wrong in exactly the cases this join
exists for: two containers on one host can have skew of seconds, a suspended VM's clock jumps at resume,
and a client is free to send whatever it likes. Time from the client would also have to be validated
against a plausible range, which is a check that can only fail while the wrong value still gets stored.

## Why `issuer` is the kernel-reported uid and `peer` is an unverified label

At accept the probe reads `SO_PEERCRED` and records the peer's uid as `issuer`; that is the only credential
anywhere in `annotate`, and it is the one field a non-root peer cannot forge. The advisory `peer` label —
the `SO_PEERCRED` pid as seen from the probe's PID namespace, that pid's `comm`, and the cgroup key read
from `/proc/<pid>/cgroup` afterwards — may describe a different process: a pid can be reused between the
`connect()` and the read, a containerised probe sees no pid at all, and an unreadable `/proc` simply leaves
the label null. A connection whose label is entirely null is served normally. Nothing authorizes, dedupes,
rate-limits or quotas on that label, and no name is authorized by issuer in M3 (`HOB-106`).

**Rejected: trusting the label as identity.** Recording the pid, comm and cgroup and treating them as
"who sent this" is the attractive shortcut, because they are the names a human recognises. It is a false
certification: the reader would report a verified subject when it holds an unverified guess, and the same
pid reused minutes later would silently re-attribute an event. The label stays a debugging aid, and a
reader that needs authority reads `issuer` and compares it with the uid it expected.

## Why a span belongs to its connection, and closes inferred on disconnect

`end` closes the innermost open span with that `key` on the same connection (WIRE §4.12). A span therefore
survives a long quiet period: the `idle_ms` deadline is not armed while a connection owns an open span, so
a run that never annotates again is still an open span rather than an error. When the connection closes,
each span it left open gets one `end` with `outcome: "abandoned"` and `inferred: true`, stamped at the close.
On `SIGTERM` the probe now runs that same close before it exits: it finishes every connection, writes
each open span's inferred `abandoned` end, seals the store, and exits 0. `systemctl stop` and
`systemctl restart` are the operator's normal upgrade path, so a stop must not look like a crash;
a routine stop that left spans open would make every upgrade indistinguishable from a fault in
the span record. The seal is part of that close because the stop turn's records otherwise stay in
the segment the process was still writing: sealing gives them a footer and the sealed name the
store's naming contract (docs/SEGMENT-FORMAT.md) lets a reader rely on, and `Backend::stopped` is
the one hook that runs it, after the last connection, on both stop causes. The
`closing shutting-down` EVT is one best-effort non-blocking write (WIRE §5.4), not part of the
guarantee. A crash or `SIGKILL` still does none of that and leaves those spans open; HOB-92 is
closed, not an open exception. The connection caps — 128 open connections total and 64 per peer uid — are what
bounds the span bookkeeping: a span that outlives its emitter costs a slot, not memory that grows forever.

**Rejected: a span table keyed by name or by ctx.** Keeping open spans in a server-side map keyed by
`ctx.run` would let two processes that claim the same run id close each other's spans, and it would need
its own expiry policy on top of the connection's. Ownership by connection makes the close event
unambiguous: it happens exactly when the socket does, and a one-shot `hostobs-mark begin` connection is
recorded `abandoned` for that same reason, not as a special case.

## Why `boot_id`+`seq` dedupes for the emitter while a reader matches intervals

A `point` may carry `attrs.boot_id` and `attrs.seq` together (WIRE §4.12). The probe keeps the reply of each
keyed event under `(uid, name, boot_id, seq)` for 4,096 entries and 900 s of monotonic time: a retry inside
that window returns the first reply and records nothing, so an emitter that knows its own counter can
safely re-send after an ambiguous failure. Outside the window the same key is a second event, and readers
must dedupe on `(name, boot_id, seq)` themselves.

**Rejected: matching spans to sampled rows by sequence number.** The tempting join is "the span's `seq`
should line up with the sample's `seq`", but a reader never observes the emitter's counter — the emitter's
`seq` belongs to that emitter's own boot, not to the probe's sample stream. A reader that joins
`thrashguard.freeze`/`.thaw` to the cgroup rows must match **intervals** on `boot_id` and `cgroup_id`
(the window the event covers, against the samples that fall inside it); using the sequence number would
silently pair a freeze with an unrelated row. The consequence to keep in mind is the one above: a repeated
point inside the 900 s window returns the first reply, and the same point outside it is a second event
readers have to dedupe again.

## Gates and coverage

`lint` runs formatting, Clippy with `-D warnings`, rustdoc with `-D warnings`, cargo-deny
and the source lints; `selftest` runs nextest, doctests, llvm-cov and the per-crate
line/region floors from `coverage-floors.toml`; `assay-r1` runs the same workspace command
and lets assay's Rust R1 judge render the coverage verdict over 70 declared `src` files
(its eight `source_roots`: the seven crates and `bins/probe`)
at a 95.0% line floor. `conformance` runs the standard-library-only Python tests (no cargo).
All four run in the `tester-unified-rust` image with Docker networking disabled, and the three
that call cargo are offline and locked.

### Why the coverage verdict comes from assay, and why from this workspace's own command

The estate rule is that a coverage verdict is assay's, not a number a project's own
script re-labels. `assay-r1` therefore keeps the *measured* half where it already was: the
lane's own argv is the identical `cargo llvm-cov nextest` + doctests + `crate-floors.py`
chain `selftest` runs, so nothing about what was executed can drift between the two lanes;
what differs is that assay parses `lcov.info`, binds the totals to the judged commit, lists
the uncovered executable lines as findings, and states the branch capability it actually
has. The alternative — deleting `selftest` and letting one lane do both — was rejected
because `selftest` is the enforced baseline and the judge lane sits on top of it: two lanes
judging the same measured command is deliberate redundancy, and the crate floors in the
argv are the tighter bound that must keep firing regardless of which one renders the verdict.

`assay-r1` is a `kind = "command"` lane, not `kind = "assay"`. assay is stdlib-only, so the
judge runs from the mounted worktree's own source (`PYTHONPATH={worktree}/assay/src`, plus
`assay/analysis/src` for the `assay analyze` post-checks) with no install — which is also
how assay is consumed from inside this monorepo. The rejected alternative, `kind = "assay"`,
was the original declaration: Run-Gate then `pip install`s the worktree's assay first, and
`tester-unified-rust` ships the offline, lock-bound Cargo toolchain with no
`pip`/`ensurepip`/`venv` by design, so that lane died at the install step before the judge
ran (`No module named pip`, verdict `ERROR`, HOB-44). It was the *declaration* that was
wrong, not the image: changing the image to carry pip would weaken a deliberately closed
toolchain to fix a shape that never needed installing at all. The cost of the command-lane
shape is that this project, unlike a `kind = "assay"` consumer, owns the argv that reaches
the judge, so the post-checks are spelled out in [`run-gate.toml`](../run-gate.toml):
`assay verify` for schema consistency, `assay analyze verdict --expected-commit $(git
rev-parse HEAD)` for the commit binding (which `verify` does not compare), and a printout of
the measured totals and branch capability read from the artifact rather than recomputed.
The judge's own exit status is the lane's verdict via `exit_map` (0 `PASS`, 2 `ERROR`,
nonzero otherwise `FAIL`), and the judge's status is captured rather than left to abort the
script, so a red log still states what was measured.

The floor (95.0% line, measured 96.0377%, 15100/15723 executable lines at head `3b46df06`)
is derived and argued in [`assay.toml`](../assay.toml)'s header. The rejected alternatives:
- **100% changed-line only** (assay's Rust default mode) — it passes a commit that touches
  two files while the rest of the workspace decays, which is exactly what the crate floors
  exist to prevent. This lane is deliberately whole-target.
- **Measured to the edge (96.04%)** — the value is a property of the current test
  inventory, not of the code: adding one behavioural test reshuffles instrumented lines,
  and a floor that fails on that is a floor people lower. One point of headroom, with the
  per-crate floors still enforced in the argv, keeps the tripwire honest.
- **`require_branch = true`** — would refuse every run `NO_MEASUREMENT/BRANCH_UNAVAILABLE`,
  because stable cargo-llvm-cov emits no `BRDA` arcs. A refusal is not a measurement,
  and asserting a branch number would be inventing one (assay B523's whole point).

`model`, `proto`, `kernel` and `store` carry behavioral floors (97% line/96% region,
98%/96%, 92%/93% and 94%/93%): the first two were raised from the M0 bootstrap 90%/85% after
their own tests reached 98.06%/97.90% and 99.45%/97.88%, `kernel` after its own tests reached
92.19% line/93.50% region, and `store` after its own tests reached 94.87% line/93.90% region —
a crate whose floor starts at the bootstrap value is treated as scaffold, and one with real
tests raises its own floor instead of hiding code. `serve` takes the stricter 98%/96% floor
of its two P-12 move donors: `proto`, which owned the hub, rather than `probe`'s 90%/85%;
its first post-move measurement was 98.49% line/98.50% region. The other five packages keep
their bootstrap floor: `act`, `client`, `eval`, `bins/act` and `bins/probe` retain 90%/85%.
Scaffold identity tests are not a product-coverage claim. Floors are never lowered and code
is never excluded from coverage.

**The floor's denominator includes inline test code (HOB-136).** The line floor divides
every instrumented line of the crate, and cargo-llvm-cov instruments inline
`#[cfg(test)] mod tests` blocks too. Measured 2026-12-13 over the eight judged source
roots, 46.4 % of their 80,259 source lines are inside a `#[cfg(test)]` region (37,241
lines; `crates/serve` 55.6 %, 16,804 of 30,241), counting each file's region to its
closing brace — a brace-depth scan, so a brace inside a string literal can end a region
early and the per-crate shares are approximate while the aggregate magnitude survives
that error. The test lines are executable and are covered whenever the tests run, so a
crate at its line floor states that its *product-plus-test* lines are covered, not that
its product code is: "`serve` line coverage 98 %" is a bound on 30,241 lines of code
and tests, not a statement about product code. The floor still catches a large
regression; a product-only measure is a separate decision and the floors' numbers do
not move with this paragraph.

The line-only Assay claim sits ON TOP of these per-crate line/region floors: the floors fire
in the lane's argv (R0), assay judges the same artifact (R1), and neither replaces the other.

`assay-r2` is that lane's changed-lines twin: it restricts the requested-base diff to the same
`source_roots` and hands it to `cargo-mutants`, while `assay-r1` judges every executable line of
its declared targets. The two root lists are equal on purpose — equality is what makes a file
judged for coverage reachable by mutation — and `tools/check-assay-roots.py`, run by `lint`,
refuses a root missing from either lane in either direction, checks that every whole-target
`judge.targets` entry lies under a root (assay resolves that containment per run rather than at
declaration time, HOB-130), and re-proves every refusal in `--self-test` (one root removed from
each lane, one target placed outside every root). A difference would make the two halves of a
release verdict describe different trees — coverage over source no mutation campaign can reach,
or mutants in source no coverage target judges — so it is refused before either lane runs.

Rust R2 (`cargo-mutants` judged by assay) is not adopted yet (R-3b in
[`assay/docs/RUST-METHODOLOGY.md`](../../assay/docs/RUST-METHODOLOGY.md)), so the test-quality
claim for this package rests on hand mutation campaigns: one mutation at a time, in the lane
image, each restored and digest-verified. The M1 campaign (twenty-one mutations, all killed,
the two first-pass survivors converted into tests) is in
[`HAND-MUTANTS-M1.md`](HAND-MUTANTS-M1.md); the M1 part-2 campaign (thirty-one mutations
covering the proto/Python refusals, the kernel collectors, the clocks, and the fix round's
`stat` field mapping, iocost overflow and unbounded read — all killed) is
[`HAND-MUTANTS-M1B.md`](HAND-MUTANTS-M1B.md), and the M1 part-3 campaign (thirty mutations
over the store's bounds, eviction order, torn-tail handling, seal order, retirement, drop
accounting, foreign-file refusal, symlink refusal, the two MINOR counter fixes and the fix
round's nine findings — all killed, one of the first round only after a test that pinned the
ring's oldest-first order) is [`HAND-MUTANTS-M1C.md`](HAND-MUTANTS-M1C.md).
A mutation that does not compile is reported
as `NOT-BUILT` rather than counted as a kill, because it proves nothing about the tests; a
patch whose stored fragment no longer matches the source is `NOT APPLIED`, which is also
not a survivor.

`cargo deny` keeps duplicate-version and external wildcard checks strict, with no skip
entry: the lock holds one version of every crate. A future duplicate needs a reviewed
`[[bans.skip]]` naming the exact older version. Workspace
packages are explicitly unpublished; their license metadata is deferred until a
publication decision, while registry dependencies remain license-checked.

Dependencies remain outside Git: the sampler's measured dependency floors are caret
constraints in the workspace manifest, `Cargo.lock` pins the resolved graph, and the
sibling tester image caches its `.crate` archives. Every lane is offline and locked, with
a precheck tying the mounted lock's registry set (the downloaded packages and the lock
version, not the workspace members' own entries) and each registry archive to the image
build; a lane refuses before invoking Cargo when any of them disagree.
