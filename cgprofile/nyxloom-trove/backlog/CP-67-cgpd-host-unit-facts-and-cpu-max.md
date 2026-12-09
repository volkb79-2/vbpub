---
kind: backlog-entry
schema_version: 1
id: CP-67
title: "cgpd cannot answer host unit facts: add cpu.max to the host snapshot and a read-only `unit` verb (contract 3) for unit→cgroup resolution, instead of a containerised host bridge"
status: open
type: "feature"
severity: "medium"
component: "guard"
context_estimate: "medium"
provenance: "operator question 2026-12-09 (hostctx-bridge position, .controller-state/hostobs/hostctx-bridge-position-20261209.md and its Rev 2); hostobs HOB-124 (requirement owner); measured on the vbpub cockpit: cgprofilectl host returns dev.slice + dev-background.slice memory/PSI but no cpu.max"
filed_by: "vbpub-hostobs sub-controller"
spec_owner: "docs/CGPROFILECTL-SPEC.md section 2.2; docs/PROTOCOL.md section 10 (ctl contract); docs/DESIGN-GUIDE.md"
priority: 2
filed_date: "2026-12-09"
---

## Problem

A consumer that runs **containerised** (vm-lab's inspector today, and any tool
that must judge a slice it does not live in) cannot read the host's cgroup tree
or ask systemd what a unit is. Three facts are missing from what cgpd answers:

1. **`cpu.max` is absent from the host snapshot.** `_slice_snapshot`
   (`src/cgprofile/serve.py:2715-2730`) reads `memory.current|max|high`,
   `memory.swap.current` and both pressure domains, and nothing else — so
   `cgprofilectl host` cannot say how much CPU a slice is capped to. The parser
   and the arithmetic already exist in this package:
   `limits.read_limits` (`limits.py:124-145`) returns
   `cpu_quota_usec`/`cpu_period_usec` via `util.parse_cpu_max`, and
   `machine.quota_cpus` (`machine.py:119-131`) computes the *tightest*
   `cpu.max` over the cgroup and its ancestors. The host snapshot simply never
   calls either. A consumer therefore sees a memory/PSI-honest slice block that
   silently omits the CPU cap — the check is narrower than the question
   ("what is this slice allowed to use?").
2. **There is no read verb that resolves a unit.** `access.verify_systemd_slice`
   (`access.py:168-268`) is the only consumer of `busctl --system GetUnit`; it
   reads `LoadState`, `FragmentPath` and `ControlGroup`, is deliberately
   **fail-closed**, and is **pinned to cgprofile's own gates slice**
   (`serve.py:1769-1773` requires `unit_name == self.gates_slice_name`). That pin
   is correct for its claim ("the gates slice is a loaded, authored, bounded
   unit") and must not be widened. But it leaves no way for a consumer to ask
   "is `dev-background.slice` loaded, is it authored, and which cgroup path
   does it own?" — and a cgroup directory alone cannot answer it, because a
   typo'd slice name produces an *unlimited transient slice* that looks
   identical from inside a container.
3. **No pid→cgroup fact is exposed.** `targets.cgroup_of_pid`
   (`targets.py:190-215`) already resolves a pid through a selected proc view
   for `pid:` start targets; nothing exposes the result. A containerised
   consumer that has a host pid (read from a mounted `/hostproc`) has no typed
   way to ask which cgroup owns it.

The two alternatives measured on 2026-12-09 both lose: a **containerised host
bridge** (`mdt-cockpit/host-setup`'s `hostctx-bridge`) is a second privileged
path with a read-write system-bus socket, a `/hostproc` mount and its own uid
policy, for facts cgpd already reads as root; and **hostobs**
`resource-limits` — the eventual owner (HOB-124) — is *reserved for M5* and its
live backends are deliberately absent (HOB-62). So the interim belongs here.

**Freeze interaction (must be argued, not assumed):** CP-66 freezes cgprofile
to fixes and the M4 mark forwarder until hostobs 1.0 replaces its collector and
observer verbs. This entry is a **scoped exception** to that freeze, and only
this shape qualifies: read-only verbs only, no collector change, no sampling
change, no new privileged surface (same control socket, same uid allowlist,
no `StartUnit`/`AttachProcessesToUnit` on this path), and an explicit
retirement criterion when HOB-124's `resource-limits` ships at M5. It must not
grow into observer-verb work: the observer socket keeps its dictation surface
untouched.

## Design

Four changes, each independently reviewable, one branch.

### 1. `cpu.max` on the slice blocks (additive field, contract 2-safe)

- `_slice_snapshot` (`serve.py:2715`) gains
  `"cpu_max": {"quota_usec": int|null, "period_usec": int|null, "cores": float|null}`,
  read with `util.parse_cpu_max(util.read_text(os.path.join(abs_path, "cpu.max")))`;
  the literal `max` maps to `quota_usec: null` (unlimited), and `cores` is
  `quota/period` or `null`. Do **not** widen to `limits.read_limits` in this
  change: that would add ~13 more file reads per slice per sample, a sampling
  cost this entry does not justify; cite it as the fuller alternative.
- The same field is added to `_gates_slice_snapshot` and `_daemon_slice_snapshot`
  so the three blocks stay one shape; a consumer must not have to know which
  slice got the richer block.
- Contract fixture: `host-v1.1.json` gains the field → a **new fixture
  version** (`host-v1.2.json`) with the old one kept as the compatibility
  fixture, and the daemon's `status` keeps advertising the same `contracts`
  list (this is additive data, not a new operation).
- Optional second field, cheap and same read: `"cpu_max_tightest_cores"`
  from `machine.quota_cpus` for the *slice path*, so a consumer that judges
  admission (vm-lab's `requested_cpus`) gets the ancestor-aware number instead
  of re-walking `/sys/fs/cgroup` itself. Declared additive; if review says it
  duplicates a consumer concern, drop it and keep `cores` only.

### 2. A read-only `unit` verb at **control contract 3**

- Wire operation `unit`, args **exactly one of**
  `{"unit": "<name>"}` or `{"pid": <host pid>}`; response
  `{"schema": 1, "ok": true, "unit": {…}}` with fields
  `name`, `load_state`, `fragment_path`, `authored` (bool: fragment under
  `/etc/systemd/system`, `/run/systemd/system`, `/usr/local/lib/systemd/system`,
  `/usr/lib/systemd/system`, `/lib/systemd/system`), `control_group`,
  `cgroup_path`, and — for the same slice — the `cpu_max` and memory/pressure
  block of §1 by delegating to `_slice_snapshot` rather than re-reading.
- For `{"pid": N}`: `targets.cgroup_of_pid(N, root=self.cgroup_root, proc_root=PROC_ROOT)`
  → derive the owning slice from the cgroup path → `unit` facts for it →
  response additionally carries `"pid": N, "cgroup": "<path>"`. The pid is a
  **host** pid; a containerised caller obtains it from its `/hostproc` view, and
  the docs must say so, because a pid from the caller's own namespace is a
  different process (this is the namespace-translation trap the estate doctrine
  names).
- Refusals are new codes, asserted **by name** in tests, never by message text:
  `unknown-unit` (GetUnit returned no path), `bad-target` (neither or both of
  `unit`/`pid`, a name failing the strict validation, a non-positive pid),
  `unknown-pid` (`/proc/<pid>/cgroup` unreadable), `not-loaded`
  (`LoadState != "loaded"` — returned as a fact *and* as the refusal, per the
  existing `verify_systemd_slice` distinction: the refusal says the unit is
  known but not loaded, the fact says `load_state`).
- Name validation is copied verbatim from `verify_systemd_slice`
  (`access.py:183-199`: str, ends with `.slice`/`.service`, no leading `-`,
  no `/`, no whitespace/control, no `..`) and factored into one helper used by
  both, so the gate assertion and the read cannot drift apart.
- **Control contract 3.** `CONTRACTS` (`serve.py:73`) and `CLIENT_CONTRACTS`
  (`ctlwire.py:17`) become `(1, 2, 3)`; a `CONTRACT_3_VERBS` set gates the new
  verb the way `CONTRACT_2_VERBS` gates `export`/`config` (`serve.py:3321-3327`),
  with the same `bad-argument` refusal text shape; `RESOURCE_OBSERVER_CONTRACTS`
  (`serve.py:81`, `(2, 3)`) is untouched. `status` keeps reporting
  `contracts: [1, 2, 3]` and the skew fields work unchanged; `PROTOCOL.md`
  section 10 gains the contract-3 paragraph and the verb table row.
- **No new privilege, and prove it.** The handler is registered only in the
  control `handlers` map (`serve.py:3341-3352`), which is already uid-allowlisted
  by the daemon; it performs `GetUnit` + three `get-property` reads, exactly the
  argv `verify_systemd_slice` already runs. A guard test asserts this module
  contains no `StartUnit`, `AttachProcessesToUnit`, `FreezeUnit` or bus
  write-path call, so a later edit cannot quietly widen the surface, and a
  second test asserts the observer and observe sockets do **not** answer `unit`.

### 3. CLI: `cgprofilectl unit`

- New read-only verb in `CGPROFILECTL-SPEC.md` section 2.2 (Mutating: no),
  `cgprofilectl unit NAME [--json]` and `cgprofilectl unit --pid N [--json]`,
  implemented in the cli-extended client (CP-47) so `--json`, `doctor` and the
  existing renderers treat it uniformly.
- Output: the wire object unchanged plus `"schema"`/`"ok"` (the `host` shape),
  so an adopter can paste it and assert on fields.
- Failure mapping: refusal codes surface as a non-zero exit with the code
  printed, and `doctor` gains no new check (the verb's own refusals are the
  diagnosis).

### 4. Docs trio and vocabulary

- README: one feature bullet ("host unit facts: `cgprofilectl unit`…") that
  **links** to the DESIGN-GUIDE section rather than re-arguing it.
- `docs/DESIGN-GUIDE.md`: a new section stating why this lives in cgpd and not
  in a bridge (records the rejected alternative: privileged container with a
  system-bus socket and `/hostproc`; and the CP-66 exception in one sentence),
  plus the namespace rule for `--pid`.
- `docs/CONSUMERS.md`: a worked example a vm-lab adopter can paste
  (`cgprofilectl host --json` for the slice block; `cgprofilectl unit
  dev-background.slice --json` for resolution; what to do on
  `unknown-unit`/`not-loaded`).
- `tests/test_docs_sync.py` gains the closed-vocabulary check the estate rules
  require: both new spellings (`cpu_max` field and the `unit` verb) must appear
  in at least one of the three documents, and every refusal code must appear in
  PROTOCOL.md or CGPROFILECTL-SPEC.md.

### 5. Retirement criterion (keeps the freeze honest)

When HOB-124's hostobs `resource-limits` ships at M5 and vm-lab consumes it, the
`unit` verb and the `cpu_max` field are removed from the cgprofilectl contract
(contract 3 withdrawn, docs updated), and CP-66's freeze resumes unqualified.
Until then they are the interim, and **exactly one** of cgpd and hostobs answers
the question — never both.

## Acceptance criteria

- **Red-first, per fact.** On the current tree: a test asserting `cpu_max` in a
  slice block fails (field absent); a test calling verb `unit` fails with
  `unknown verb`; a test asserting `"unit"` is refused on contract 2 fails
  (there is no such verb). Each red proof is captured at its own sha before the
  fix, and the revert is byte-identical (no net diff).
- `cgprofilectl host --json` reports `slices["dev-background.slice"]["cpu_max"]`
  with `cores == quota_usec/period_usec` on a host where that slice is
  capped, and `quota_usec: null` where it is `max`.
- `cgprofilectl unit dev.slice --json` returns `load_state: "loaded"`,
  `authored: true`, `control_group: "/dev.slice"`, `cgroup_path: "/dev.slice"`.
- A **transient** slice (create one typo'd name on the test host, then remove
  it) returns `authored: false` with `load_state: "loaded"` — i.e. the answer
  distinguishes "loaded but not authored" from "not loaded", and the gates
  assertion path still refuses it.
- `cgprofilectl unit --pid <host pid of a test process> --json` returns that
  process's cgroup and the owning slice; a pid from a container-local namespace
  is documented as the wrong input, and the docs carry that sentence.
- Refusals asserted by code, one test each: `unknown-unit`, `bad-target`
  (both/neither, `../escape`, leading `-`, whitespace, non-positive pid),
  `unknown-pid`, `not-loaded`.
- Contract: a contract-2 request for `unit` is refused `bad-argument` naming
  contract 3; `status` advertises `[1, 2, 3]`; an old client at contract 1 or 2
  sees no change in any existing verb's output shape except the additive
  `cpu_max` field, which its fixture tolerates.
- Guard tests: no `StartUnit`/`AttachProcessesToUnit`/`FreezeUnit` in the new
  path; `unit` refused at the observer and observe sockets.
- Docs trio in sync and the closed-vocabulary test above goes red when either
  spelling is removed from the trio.
- `nyxloom backlog index` regenerates `nyxloom-trove/backlog/INDEX.md` in the
  same change, and `nyxloom lint` accepts this entry.

## Dependencies and order

- **HOB-124** (hostobs) owns the *requirement*; this entry owns the *interim
  delivery*. Neither may claim the other's facts.
- **CP-66** (freeze) is the constraint this entry is the exception to; if the
  reviewer judges the exception too wide, the fallback is the smallest end of
  it: `cpu.max` only (a field, no verb), and vm-lab keeps its inspector until
  M5.
- Order inside the change: contract bump + `unit` handler + shared name
  validation first; `cpu_max` fields second; CLI third; docs trio and
  `test_docs_sync` fourth; the guard tests last, so they fail on the tree
  without the handler and pass with it.
- vm-lab's consumer change (drop the bridge's system-bus and `/hostproc`
  mounts, use `cgprofilectl unit`/`host`) is a separate change in `vm-lab`,
  landed after this release, and is out of scope here.

## Updates

- **2026-12-09** filed from the operator's decision to extend cgpd rather than
  build a host bridge; every anchor above was read in the working tree before
  filing (`serve.py:2665-2730`, `serve.py:1755-1773`, `access.py:168-268`,
  `targets.py:190-215`, `limits.py:124-145`, `machine.py:119-131`,
  `serve.py:73-81`, `serve.py:3315-3355`, `ctlwire.py:17`). The host snapshot
  was confirmed live on the cockpit the same day (`cgprofilectl host` returned
  `dev.slice` + `dev-background.slice` memory/PSI and **no** `cpu.max`).
