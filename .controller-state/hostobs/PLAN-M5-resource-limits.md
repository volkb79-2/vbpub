# M5 carve: `resource-limits/1` (HOB-124)

**Size:** M/L. This is a privileged systemd and cgroup fact path, a served JSON contract, and a deployment boundary. The contract is already declared in `hostobs/docs/WIRE.md`; this plan implements it. The current head still reserves the verb and does not serve it.

## Contract to implement

Implement WIRE §4.3/§4.13 `resource-limits/1` at `observer` only. It accepts exactly `{"unit": <systemd-unit-name>}` and returns exactly the fields documented in WIRE: `unit`, `load_state`, `control_group`, `slices`; each slice row contains `unit`, `control_group`, `memory.current/max/high`, `cpu.max.quota/period`, and cpu/memory PSI `some/full.avg10/avg60/avg300`. A fact leaf is `{"value": <u64|f64|"max"|null>, "state": <state>}`. Keep `cpu.max` quota and period separate; `"max"` is no quota, never a large numeric value.

Return the nearest slice containing the resolved unit's cgroup (or the requested unit itself if it is a slice), followed by each slice ancestor, nearest first. Resolve through systemd and accept only `LoadState = loaded`, `FragmentPath` beneath an authored fragment root, and an absolute `ControlGroup`. The public refusal vocabulary is closed: `unit-unresolvable`, `unit-not-loaded`, `cgroup-path-not-absolute`, `unsupported`, `unavailable`, `unknown`. The first three are request refusals; the last three are fact states: kernel does not provide it, this build does not read it, or it could not be determined, respectively. Never use `budget` for these outcomes. A request at observe/operator is `forbidden`; control is also forbidden because the verb is observer-only. This is an annotation-grade fact read, not a metric, sample, or window.

The caller uses `HOSTOBS_OBSERVER_SOCKET`. The host configuration key is `[resource_limits].authored_fragment_roots`, a required, nonempty array in `/etc/hostobs/hostobsd.toml`; add `/etc/systemd/system` and `/usr/lib/systemd/system` to the committed `hostobs/deploy/hostobsd.toml` policy. A host may explicitly add its managed fragment roots beside the shipped config. The resolver accepts only an absolute `FragmentPath` equal to or beneath one of those configured roots; there is no code fallback. Document this public key in WIRE and each document of the README/DESIGN-GUIDE/CONSUMERS trio. Do not infer trust from a unit name, a cgroup directory, or an ambient default.

## Change order and red conditions

1. **`hostobs/crates/serve/src/verbs.rs` (served mask and static expectations).** Keep the row known only at observer, JSON shape, no serving at observe/operator/control, change `served` from zero to observer only, and clear `reserved` so the row becomes served. Update the row's independent expected value in `all_25_rows_are_pinned_independently_of_the_static_array` and the served-list expectation. **Red if:** observer hello omits `resource-limits`; it appears at another level; or the verb remains reserved/unserved after the handler is connected. The test must assert the served mask and `hello.verbs`, not merely the array length.

2. **`hostobs/crates/serve/src/resource_limits.rs` (new pure handler), then `classify.rs`, `args.rs`, `server.rs`, and `lib.rs` (dispatch integration).** Add a strict one-key `unit` schema and a typed response/refusal boundary. The handler formats the exact WIRE field names and preserves `"max"`, null values, and per-leaf states. Integrate the call into dispatch only after level classification; wrong-level requests remain `forbidden`. **Red if:** an extra/missing arg is accepted, a field name drifts from WIRE, `max` becomes a number, a null loses its state, or observer requests are still classified as unknown/unserved. Add `hostobs/crates/serve/tests/resource_limits.rs`: use the production classifier/encoder path, assert the request/reply bytes and each level outcome, and show each refusal when its corresponding branch is reverted.

3. **Kernel and host readers: `hostobs/crates/kernel/src/cgroup.rs` plus new `hostobs/crates/kernel/src/resource_limits.rs`; systemd adapter in `hostobs/bins/probe/src/live.rs` (or a new `hostobs/bins/probe/src/systemd.rs` if it remains a cohesive adapter).** Reuse the bounded root-anchored `Fs` readers; add per-cgroup memory current/max/high, cpu.max pair, and both PSI files without introducing sampling. Walk from the resolved cgroup to the configured root and include each slice ancestor. Resolve the requested unit's `LoadState`, `FragmentPath`, and `ControlGroup` from systemd before any cgroup fact read. Keep blocking bus/filesystem work outside the sans-IO serve core and bounded by existing probe backend rules. **Red if:** fixtures show only the requested leaf, omit any PSI domain/window, collapse quota/period, invent zero on absent/read-failed facts, accept a transient fragment, or allow a relative path. Add fixture-backed behavioral cases in `hostobs/crates/kernel/tests/resource_limits.rs` and `hostobs/bins/probe/tests/resource_limits.rs`; if implementation stays in existing test files, the new cases must still name each trigger and assert the resulting value/state.

4. **`hostobs/deploy/hostobsd.toml`, `hostobs/deploy/systemd/hostobs-probe.service`, `hostobs/python/tests/test_deploy_units.py`, and `hostobs/python/tests/test_docs_contract.py`.** Add only the required host-side access and the explicit authored-fragment-root configuration needed by the adapter. Keep the listener group-gated by the existing observer socket. Do not mount a bus socket or `/hostproc` into a consumer container. **Red if:** the service cannot reach the configured systemd API or cgroup tree; missing/empty authored-root configuration silently trusts a unit; a path outside configured roots is accepted; or the consumer needs both hostobs and bridge/cgpd paths. Extend `hostobs/python/tests/test_deploy_units.py` and `hostobs/python/tests/test_docs_contract.py`; the former must inspect the rendered unit/config contract and reject a missing/empty root list, while the latter pins the public key and all six refusal/state values in README, DESIGN-GUIDE and CONSUMERS and checks their links. Verify missing or untrusted roots through the probe fixture tests, not by accepting an empty configuration.

5. **`hostobs/docs/WIRE.md` §4.3 and §4.13 plus `hostobs/docs/CONSUMERS.md`, `hostobs/docs/DESIGN-GUIDE.md`, `hostobs/README.md`, and `hostobs/CHANGES.md`.** Make the served row, request/result schema, errors, current serving status, and config key agree. Remove the `resource-limits/1` unserved wording only when the complete production path is wired. **Red if:** one table says served while another says reserved, the consumer example differs from the schema, the public config key is absent from the docs trio, or any of the six refusal/state values disappears or changes meaning.

6. **Behavioral tests (changed/added in the paths above), then registered `lint` and `conformance` lanes on the test host.** Cover parser/read fixtures, systemd property resolution, classify/serve output, permission/config wiring, and exact consumer schema. Each refusal case below must independently fail if its guard is removed. Do not treat source presence, a mock returning a prebuilt JSON blob, or a passing parser-only test as proof of the end-to-end contract. The implementing controller binds both registered lanes to the committed head; this cockpit does not run them.

## Refusal table

| Value | Trigger | Required behavioral witness |
|---|---|---|
| `unit-unresolvable` | systemd cannot resolve the requested unit; no resolved properties are used | Unknown unit fixture yields this refusal before cgroup reads; removing the resolution check makes it red. |
| `unit-not-loaded` | `LoadState` is not `loaded`, or `FragmentPath` is not under any configured authored fragment root; includes transient/typo-created units | Loaded-but-transient and unloaded fixtures refuse; a name that points at a real cgroup still refuses. Removing either predicate makes its case red. |
| `cgroup-path-not-absolute` | Resolved `ControlGroup` is relative or empty | A successful unit lookup with a relative/empty path refuses before file access; removing the absolute-path guard makes it red. |
| `unsupported` | The kernel does not provide the requested fact | Missing kernel feature fixture returns null with `state: "unsupported"`, not zero or `unavailable`; mapping it differently makes it red. |
| `unavailable` | This build does not read the fact | A deliberately unimplemented fact returns null with `state: "unavailable"`; labeling it unsupported or unknown makes it red. |
| `unknown` | The fact cannot be determined from the available read/parse result | Indeterminate/read failure fixture returns null with `state: "unknown"`; emitting a value or either of the other states makes it red. |

`budget` is not a member of this vocabulary and must not appear for any row above. Ordinary schema errors remain the WIRE `bad-request`; they are not additions to the resource-limits refusal vocabulary.

## Level contract

| Level | Result |
|---|---|
| `observer` | `resource-limits/1` is served after implementation; observer socket access remains group-gated. |
| `observe` | `forbidden` |
| `operator` | `forbidden` |
| `control` | `forbidden` |

## `window/1` neighbour (HOB-103)

Do not derive effective CPU time, frozen seconds, or interval attribution here; do not open/close a window, join events, or reuse this answer as a `window/1` result. `resource-limits/1` is an instantaneous host-fact read. HOB-103 owns the separate `window/1` effective CPU result and its event matching.

## Package sequence

1. **M5a — serve contract and routing:** verb mask, strict args, typed result/refusal, classifier and server integration.
2. **M5b — fact sources:** bounded cgroup memory/cpu/PSI readers, ancestor walk, and fail-closed systemd unit resolver.
3. **M5c — deployment boundary:** explicit authored roots and hostobs service access, with deployment refusal coverage.
4. **M5d — conformance and consumers:** fixture-to-wire behavioral coverage, aligned docs, then `lint` and `conformance` on the test host.

This is one M/L delivery; the sequence is dependency order, not permission to ship partial privileged paths.

## Retirement condition

cgpd retires only after `resource-limits/1` is served successfully on both hosts, as required by HOB-124 exit criterion (4). Until then, the interim consumer path is cgpd extended with `cpu.max` and one generic unit/pid fact verb. When hostobs ships on both hosts, vm-lab drops the bridge D-Bus mount and `/hostproc`; the two privileged paths are never kept together.
