# Python client: `hostobs-mark`

The standard-library `hostobs-client` distribution provides `hostobs-mark`, a
command that sends one `annotate` line to the observer socket. Packaging details
are in [`PACKAGING.md`](PACKAGING.md).

**No release exists yet**, so there is no released wheel to install. When an
approved wheel is provided, set `HOSTOBS_CLIENT_WHEEL` to that wheel's full path
and install that file directly. On Debian 13, use a virtual environment because
the system Python is externally managed. The package has no runtime dependencies,
and `--no-index` avoids resolving the distribution name from a package index:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --no-deps "$HOSTOBS_CLIENT_WHEEL"
```

The command is installed at `.venv/bin/hostobs-mark` and is available as
`hostobs-mark` while the environment is active. Its target is
`hostobs_client.mark:main`.

**Current server and deployment status:** The probe serves `annotate` on the
observer socket. `deploy/` installs the observer socket
(`hostobs-observer.socket`), and connecting to it needs membership in the
`hostobs-observer` group. `hostobs-mark` exits 0 once the probe accepts the
annotation. When the annotation cannot be written (variable unset, socket
unreachable, error reply or bad reply), `hostobs-mark` prints a notice and exits
0; adding `--require` makes it exit 1.

Set the socket path and pass an annotation name accepted by WIRE §4.12:

```sh
HOSTOBS_OBSERVER_SOCKET=/run/hostobs/observer/hostobs.sock \
  hostobs-mark point hostobs.consumer-check --require
```

Usage errors exit 2 (WIRE §8.5 and `hostobs/python/hostobs_client/mark.py`).

## Observer host facts: `resource-limits/1` (served at `observer`)

The observer-level `resource-limits/1` request asks for one systemd unit and returns its
resolved cgroup plus per-slice facts for its containing slice and slice ancestors; if the requested unit is itself a slice, that slice is included. Connect through the public socket
config key `HOSTOBS_OBSERVER_SOCKET`. The host config also requires a nonempty
`[resource_limits].authored_fragment_roots` list in `/etc/hostobs/hostobsd.toml` and an absolute
`[resource_limits].systemctl_path`: the systemd client the probe executes (the shipped file names
`/usr/bin/systemctl`, never a name looked up in `PATH`). The daemon
refuses to start without the table, will not invent a root when the list is empty, and refuses a
program path that is not absolute. The
request is one JSON line in JSON mode:

```sh
python3 -c 'import os,socket; s=socket.socket(socket.AF_UNIX); s.connect(os.environ["HOSTOBS_OBSERVER_SOCKET"]); s.sendall(b"{\"verb\":\"resource-limits\",\"corr\":1,\"args\":{\"unit\":\"dev.slice\"}}\n"); print(s.makefile("r").readline(), end="")'
```

The request line sent by that example is:

```json
{"verb":"resource-limits","corr":1,"args":{"unit":"dev.slice"}}
```

A representative successful reply has these exact WIRE field names (ellipses stand for values):

```json
{"ok":true,"corr":1,"result":{"unit":"dev.slice","control_group":"/dev.slice","slices":[{"unit":"dev.slice","control_group":"/dev.slice","memory":{"current":{"value":123456,"state":"value"},"max":{"value":"max","state":"value"},"high":{"value":262144,"state":"value"}},"cpu":{"max":{"quota":{"value":"max","state":"value"},"period":{"value":100000,"state":"value"}}},"psi":{"cpu":{"some":{"avg10":{"value":0.01,"state":"value"},"avg60":{"value":0.02,"state":"value"},"avg300":{"value":0.03,"state":"value"}},"full":{"avg10":{"value":0,"state":"value"},"avg60":{"value":0,"state":"value"},"avg300":{"value":0,"state":"value"}}},"memory":{"some":{"avg10":{"value":0,"state":"value"},"avg60":{"value":0,"state":"value"},"avg300":{"value":0,"state":"value"}},"full":{"avg10":{"value":0,"state":"value"},"avg60":{"value":0,"state":"value"},"avg300":{"value":0,"state":"value"}}}}}]}}

```

The serve turn reads a published acquisition map, not the host: a request never waits for
`systemctl` and never reads a cgroup file. The first request naming a unit normally answers
`facts-cold`; the probe has admitted one refresh and the next request returns the complete record
or one of the typed failures. Retryable states are `facts-cold` (no acquisition completed yet),
`facts-stale` (the record is older than the configured `facts_max_age_ms`), `facts-overloaded`
(a cold request found the bounded refresh queue full), `facts-source-lost` (an enclosing slice
directory vanished before the record was read) and `facts-too-large` (the complete record would
not fit the reply bound). Each is answered immediately and leaves the connection open; a retry
after the record's maximum age — or a retry of a `facts-cold`/`facts-overloaded` name, which has
no record — admits one refresh. A stored `facts-source-lost` or `facts-too-large` is repeated
while its entry is fresh, so its recovery latency is bounded by `facts_max_age_ms`; the answer
after that window is `facts-stale`. A completed record is never partial: the worker verifies every enclosing
slice directory before it reads a file (`WIRE` §4.13), and one missing directory is
`facts-source-lost`, not a set of `unknown` leaves.

Refusal values are closed: `unit-unresolvable`, `unit-not-loaded`, `unit-not-running`,
`cgroup-path-not-absolute` and `cgroup-path-not-normalised` identify distinct unit-resolution
failures. `unit-unresolvable` means nothing systemd printed establishes a readable unit: `LoadState=not-found`,
or the `FragmentPath` is explicitly empty **and** the `ControlGroup` is too, which is how systemd
reports an inactive synthesised `.slice` while saying `loaded` (HOB-134); a synthesised unit that
is *running* reports a `ControlGroup`, so it answers `unit-not-loaded` instead — there is such a
unit, but no authored fragment root defines it. When the probe cannot
get an answer at all — no client, a deadline, an oversized or `LoadState`-less answer — the
refusal is `internal` (WIRE §10), which is a statement about this build rather than about the
unit. `unit-not-running` means the unit is loaded but was not running when the record was
acquired, so it had no cgroup at that acquisition: start it, or ask again after
`facts_max_age_ms` (or after a `facts-stale` answer). A record — a refusal included — is served
while it is fresh, and a request naming it after the maximum age answers `facts-stale` and
admits one refresh. An adopter chooses `facts_max_age_ms` against its own decision interval, not
against its poll rate; the shipped value is a chosen policy multiple — five times the shipped
`probe.tick_ms` (`5 * 1000 ms` = 5 s) — not a count of publication windows: the record's age is
measured from its acquisition's completion, which has no relation to the tick's phase. A reader
that acts within its own decision interval can treat
`facts-stale` as the signal to retry rather than as an error. A fact state of `unsupported` means the kernel does not provide it;
`not-implemented` means this build does not read it; `unknown` means it could not be determined.
`budget` is not used for any of these. The verb is served at `observer` only: a request at
`observe`, `operator` or `control` is `forbidden` (that level does not know the verb, so it is
not `unknown-verb`; WIRE §4.2). What the lanes prove is the adapter's seams and the vocabulary;
no gate here runs a real systemd or reads a real cgroup tree, so a host or VM run is still the
only proof of a real answer.

**Retargeting.** The interim is cgpd extended with `cpu.max` and one generic unit/pid fact verb
until vm-lab moves onto this verb; then vm-lab drops the bridge's D-Bus mount and `/hostproc`.
The design keeps one privileged path, never both. See [the rationale](DESIGN-GUIDE.md#observer-host-facts-hob-124)
and [HOB-124](../KNOWN_ISSUES_TODO_BACKLOG.md#hob-124-host-facts-for-containerised-consumers-the-requirement-is-hostobss-resource-limits-is-the-delivery-vm-lab-is-the-first-consumer).

# Using the hostobs Rust lanes

`model`, `proto`, `serve`, `kernel`, `store`, `client` and `bins/probe` are functional;
`eval` and `bins/act` are still the M0 scaffold (`crates/act` is a judged package now: its
`command.rs` is the probe's one child-process wrapper and the R1/R2 lanes carry its root). The registered default lanes are `lint`, `selftest`, `assay-r1`
and `conformance` (the Python tests). The estate wraps every lane run in the controller's gate wrappers, which take the
shared gate slots and the lane's lock (see `scripts/controller/README.md`, "Running the
registered gate" and "Run one lane on a remote gate worker"); a bare `run-gate <lane>` skips
that admission and `run-gate` refuses container lanes on the main checkout, so do not use it
as the way to run these.

The separately registered `assay-r2` command lane is hand-run only. `assay.toml` scopes its
changed-line mutation judge to the same eight `src` roots `assay-r1` judges (seven crates and
`bins/probe`); registration does not establish a passing run (HOB-45/K15).

**Locally**, from the project directory `hostobs/` of a *linked worktree* (never the main
checkout):

```sh
cd <linked-worktree>/hostobs
# no sourcing: the controller config is parsed by controller_init, never executed
scripts_dir=<repo>/scripts/controller
"$scripts_dir/gate-run.sh" lint
"$scripts_dir/gate-run.sh" selftest
"$scripts_dir/gate-run.sh" assay-r1
"$scripts_dir/gate-run.sh" conformance
```

**Remotely**, on a remote gate worker (needs `CONTROLLER_REMOTE_GATE_HOSTS=v1001`, or the
alias set the host table defines), one lane at a time, pinned to a commit or branch:

```sh
CONTROLLER_REMOTE_GATE_HOSTS=v1001 \
  scripts/controller/remote-gate.sh v1001 hostobs lint <commit-or-branch>
```

The lane's own exit code is returned (2 refusal, 3 identity or transport failure, 75 slots or
PSI busy, 76 `INCONCLUSIVE-OOM`, none of which is a lane verdict). The run log is written to
`$CONTROLLER_LOGS_DIR/<run>.log` with the binding line `run-gate.commit=<sha>`.

**The Rust lanes need the `tester-unified-rust` image on the executing host** (the local
Docker daemon, or the remote worker). If it is missing the lane stops with `verdict ERROR;
docker run failed (exit 125)` and `Unable to find image 'tester-unified-rust:rs-20261124b'`
(the image named by the `tester-unified-rust` environment in `run-gate.root.toml`); that is
an environment fault, not a verdict on the code.

The registered Rust lanes (`lint`, `selftest`, `assay-r1` and hand-run `assay-r2`) use
`tester-unified-rust` with Docker networking disabled. The image contains the
stable Rust toolchain, the cargo tools, Python for the cache/floor helpers, and the crate
archive closure for this exact `Cargo.lock`. Do not run Cargo from the cockpit or use a
network fallback. The lane image (`tester-unified-rust:rs-20261124b`) has a Cargo wrapper that refuses before
invoking Cargo if the mounted lock's registry-set digest, crate set, lock checksums, or cached
archive bytes disagree with the image (the registry set is the downloaded packages plus the
lock version; workspace members' own entries are not part of it). An image built before this
identity checks the sha256 of the whole `Cargo.lock` file instead; no lane runs on one (which
tag a host carries is a fact of that host, not recorded here).

## What `assay-r1` judges, and what it says

`assay-r1` is a `kind = "command"` lane: it runs the judge straight from this worktree's
own source (`PYTHONPATH={worktree}/assay/src`, plus `assay/analysis/src` for the
post-checks) and the judge runs the lane declared in [`assay.toml`](../assay.toml)
(`[lanes.assay-r1]`). `assay` is stdlib-only, so nothing is installed and the Rust image
needs no `pip` — that is the whole reason the lane has this shape instead of
`kind = "assay"`, which would have Run-Gate `pip install` the worktree first and fail
here (see [`HOB-44`](#hob-44-closed-the-lanes-own-declaration-shape) below). Its
own argv is the same offline/locked cargo-llvm-cov + nextest + doctest + crate-floor
command `selftest` runs, so the two cannot disagree about what was executed; what changes
is who renders the coverage verdict. The artifacts are `lcov.info` and `cov-summary.json` in
this directory (git-ignored), and the verdict is
`hostobs/.assay/verdict-assay-r1.json`.

The verdict's R1 claim carries measured totals, not a restated floor. The current declaration
in `assay.toml` judges 70 `src` files across the seven judged crates and `bins/probe` (eight
`source_roots`). The
example below is a historical verdict from head `3b46df06`, when the declaration had 33 files;
it shows the shape, not the current file count or a current-head result:

```json
{"covered": 15100, "executable": 15723, "considered": 33,
 "branch_capability": "unavailable", "branches_total": 0,
 "missing_lines": {"hostobs/crates/kernel/src/cgroup.rs": [270, 319, ...], ...}}
```

Read it as: at that historical head, 33 declared `src` files of `model`, `proto`, `kernel` and `store` were judged,
15100 of their 15723 executable lines ran (96.04 %), the floor in the lane file is 95.0 %,
and every uncovered executable line is listed by file as a finding (`missing_lines`).
`branch_capability: "unavailable"` and `branches_total: 0` are the honest answer for stable
Rust (cargo-llvm-cov writes no `BRDA:` arcs), not a zero-of-zero pass: the crate's R1 claim
is line-only, and the lane declares `require_branch = false` rather than pretending.

Fields to look at, in order: `outcome` (`PASS`/`FAIL`/`NO_MEASUREMENT`/`ERROR`),
`claims[].coverage.missing_lines`, `claims[].coverage.covered/executable`, and
`commit` (must be the head you meant to judge). `assay verify` and
`assay analyze report` read the same file independently.

### Floors and where they come from

The floor is `judge.fail_under = 95.0`, one full point BELOW the measured 96.04 % (15100
/ 15723 executable lines on this workspace at head `3b46df06`). Per crate at that head:
`model` 98.09 % (2004/2043), `proto` 99.71 % (3454/3464), `kernel` 93.52 % (2627/2809),
`store` 94.71 % (7015/7407). The derivation, the one-point margin and the rule that a
floor is never lowered live in [`assay.toml`](../assay.toml)'s header. The per-crate line and
region floors in [`coverage-floors.toml`](../coverage-floors.toml) stay in the lane's argv and
remain the tighter bound; Assay's line claim does not replace them, and region coverage is
not part of Assay's R1 claim.

### Proof it is a real judge, not a renamed floor

At head `3b46df06`, Run-Gate proved the judge in this workspace's own lane (no throwaway
copies): the same 33 targets returned:

| run | nextest | assay R1 |
|---|---|---|
| `run-gate assay-r1` at head `3b46df06` | 333 tests pass | `PASS`, 15100/15723 = 96.0377 % |
| that historical lane, one kernel test file deleted and committed in a temporary worktree | 322 tests pass (all green) | `FAIL/UNCOVERED_LINES`, 14777/15723 = 93.9833 % |

So the verdict is the measured number and the failure is the coverage claim itself; the
test command stays green in the negative case, which is exactly the difference between a
coverage verdict and a test result. The negative lane logged both its claims and its
totals (`assay-r1 claim: R1 FAIL UNCOVERED_LINES`, `lines 14777/15723 = 93.9833%`), which
is why the lane captures the judge's exit status instead of aborting on it. Earlier, the
same deletion was also measured in throwaway copies with the lane's crate-floor step
neutralized (`true` in place of `tools/crate-floors.py`), so nothing but the Assay R1
claim could have failed it; re-running that step over a negative copy confirms it refuses
the deletion independently (`ERROR: crate crates/kernel line coverage is 81.24%
(2364/2910); floor is 92.00%`). In that historical registered lane no neutralization was
needed: R0 FAILed first (`COMMAND_FAILED`) and R1 FAILed on `UNCOVERED_LINES`, both in one log.

### `HOB-44` (closed): the lane's own declaration shape

`tester-unified-rust` carries `python3` but no `pip`, no `ensurepip` and no
`python3-venv`. Under the original `kind = "assay"` declaration that was fatal: Run-Gate
installed `assay` from the bind-mounted worktree before the judge ran, so the lane stopped
at `run-gate: editable assay install failed` / `/usr/bin/python3: No module named pip` and
reported `ERROR` with no verdict artifact. The fix is a declaration change, not an image
change: the
lane is now a **command lane** that runs `python3 -m assay.cli run assay-r1` with
`PYTHONPATH` pointing at the worktree's own `assay/src` — which is exactly how assay is
consumed from inside this monorepo — so there is nothing to install. The image is unchanged
and should stay that way (it is offline and lock-bound by design). `HOB-44` is CLOSED; assay
B549 records the same finding from the judge's side.

### What is not covered

- **Branches** — unavailable on stable Rust (see above). A branch number here would be invented.
- **Mutation (R2)** — a hand-run `assay-r2` lane is registered. `assay.toml` judges changed
  lines in `crates/model/src`, `proto/src`, `serve/src`, `kernel/src`, `store/src`,
  `client/src`, `act/src` and `bins/probe/src` by ingesting cargo-mutants' outcomes;
  `run-gate.toml` declares
  the command lane and does not put it in a default sequence. The first hostobs-sized campaign
  is tracked by K15, so lane registration is not a pass. The hand-mutation campaigns in
  [`HAND-MUTANTS-M1.md`](HAND-MUTANTS-M1.md), [`HAND-MUTANTS-M1B.md`](HAND-MUTANTS-M1B.md) and
  [`HAND-MUTANTS-M1C.md`](HAND-MUTANTS-M1C.md) remain the test-quality evidence;
  [`HAND-MUTANTS-M1D.md`](HAND-MUTANTS-M1D.md) holds the stored patches of the P0 bug fold-in,
  whose campaign ran on 2026-11-18 (54 of 54 patches killed on `6fa50236f`).
- **Dead second bound in `decode_block`.** Its own `declared > MAX_FRAME_BYTES` check cannot
  fire any more, because `FrameHeader::parse` refuses the same length first. It is kept as a
  second bound whose multi-line `return Err(..)` is uncovered and the coverage floor may count; see
  [`HAND-MUTANTS-M1D.md`](HAND-MUTANTS-M1D.md), "Known limit".
- **Canaries (R3)** — needs a receipt-writing test-break canary (assay B246 / R-4); not registered.
- **Inline `#[cfg(test)] mod tests` blocks inside a judged file** are measured (LCOV has no
  per-region exclusion, assay K5). They are NOT a small effect: at historical head `3b46df06`,
  counting from each file's `#[cfg(test)]` line to its end, roughly a third of the four crates'
  source lines (about 10.5k of 28.7k) were inline test code, whose executable lines sat in the
  15723 denominator and were covered whenever the tests ran. The 96.04 % therefore overstated
  product-code coverage for that historical 33-file set, and
  a drop of the 163-line headroom (15100 covered minus 95.0 % of 15723, 14936.9) lands
  almost entirely on product code, so 95.0 % is looser
  on product code than it reads (the sampled uncovered line `store/src/tier.rs:1553` is a test
  `assert!` message argument). The per-crate floors in the lane's argv carry the same bias.
- **Five of the seven `crates/*/src/lib.rs` files** (`model`, `proto`, `serve`, `store`,
  `client`) are module declarations and `//!` documentation only, so cargo-llvm-cov emits no
  LCOV record for them and they are not declared targets; Assay refuses a declared target it
  cannot measure rather than excusing it. `crates/kernel/src/lib.rs` does carry `Bounds`
  (7 executable lines, all covered), so it is one of the current 70 targets. The seventh,
  `crates/act/src/lib.rs`, carries `package_name`, so the artifact DOES record it; it is still
  not a declared target (HOB-130 added only the `crates/act/src` source root that
  `crates/act/src/command.rs` needs).

## The independent Python cross-check run

The fixtures in `fixtures/` are the contract between two implementations written from the
same specification. Regenerate and check them with:

```sh
python3 python/reference/make_fixtures.py /tmp/fixtures-expected     # wire cases
python3 python/reference/make_segment_fixtures.py /tmp/segment-expected  # segment files
diff -r fixtures/wire /tmp/fixtures-expected                         # committed bytes are current
diff -r fixtures/segment /tmp/segment-expected                       # ditto, whole files
python3 -I -m unittest discover -s python/tests -v                   # decoders, rate reference, hostobs_client
```

The same run covers the Python client package `python/hostobs_client` (`wire`, `stream`, `rates`):
`test_client_wire.py` (the 70 wire fixtures and a differential fuzz against the reference),
`test_client_stream.py` (the 12 reader and 6 client stream fixtures), `test_client_rates.py`,
`test_client_stdlib_only.py` and `test_client_budgets.py` (the gated §7.8 line-count and memory
bounds; the absolute memory bound runs on CPython 3.14.10 only). `python3 -I python/bench_decode.py`
prints the ungated CPU timings.

The connection layer (`conn`, `envelope`, `profiling`, `mark`) is tested without a live probe:
`test_client_conn.py` steps a scripted fake probe (`fake_probe.py`, one `socketpair`, the fake clock jumps
instead of sleeping), `test_client_path.py` covers `Connection.open`, `reconnect`, `require_profiling` and
`hostobs-mark` over real `AF_UNIX` paths (the only server thread of the suite), and `test_client_zipimport.py`
builds a zip of the package in a temporary directory and runs `python3 -I` against it. Run one file with
`python3 -I -m unittest discover -s python/tests -p 'test_client_conn.py' -v` (one Python process at a time on a shared host).
A consumer calls `require_profiling("observer", required)` once at start and shows `state.notice` verbatim;
`python3 -m hostobs_client.mark point NAME` writes one annotation (exit 0 when hostobs is unavailable, `--require` makes that 1).

`python/tests` needs only the standard library and never imports the Rust code. The
regeneration must reproduce the committed bytes exactly: the Python encoders are
independent of the Rust ones, so a difference is a real divergence rather than a cache
artefact. Do not edit a `.bin` or a `.seg` by hand — change the case description in the
matching `make_*.py` and regenerate. The segment layout they implement is specified in
[`SEGMENT-FORMAT.md`](SEGMENT-FORMAT.md), and the Rust side asserts the same files in
`crates/store/tests/golden_segment.rs`.

**This run is the registered `conformance` lane** (`HOB-4`): `run-gate.toml` runs
`python3 -B -I -W error::ResourceWarning -m unittest discover -s python/tests` on
`tester-unified-rust` with `network = "none"`, so a failure fails the gate. That image's `python3` is
Debian's apt package (CPython 3.13.5 on Debian 13, no pip), not the CPython 3.14.10 the WIRE.md §7.8
absolute memory bound was measured on: that one test is skipped there (its reason names the pinned
version), while the growth and line-count gates and every other test run. The lane is not judged by
Assay. Run it the same way as any lane (`scripts/controller/gate-run.sh conformance` in a linked
worktree, or `remote-gate.sh v1001 hostobs conformance <commit>`).

## Adopting the client: one run, one span, one event read

A consumer writes one `annotate` line per span (rule 2, in the Boundaries section) and reads the events ring for
the events its own lanes emitted. The package is standard-library only: adopting it adds a distribution to
the consumer's environment, never a runtime dependency (rule 2a, also in rule 2). `hostobs_client` needs no
release to be importable from a checkout; the wheel's own story is in [`PACKAGING.md`](PACKAGING.md).

The socket paths come from the environment, one variable per level: `HOSTOBS_OBSERVER_SOCKET`,
`HOSTOBS_OBSERVE_SOCKET` and `HOSTOBS_OPERATOR_SOCKET`. `HOSTOBS_CTX_RUN`, `HOSTOBS_CTX_LANE`,
`HOSTOBS_CTX_CANDIDATE`, `HOSTOBS_CTX_TXN` and `HOSTOBS_CTX_SESSION` are the run context
`context_from_environment()` collects; an unset or empty variable is simply absent from `ctx`.

### Ask only for the verbs the probe answers

`Connection.verbs` is the `hello.verbs` array of WIRE §4.3: the verbs this probe answers at this
level, not the verbs the client or the server version knows. Check it before a query verb. A verb
that is absent answers `unknown-verb` forever on this probe; that is a permanent absence, not a
`budget` refusal to retry.

```python
import os

from hostobs_client import Connection

SOCKET = os.environ["HOSTOBS_OBSERVE_SOCKET"]
connection = Connection.open(SOCKET, "observe", client="my-lane", timeout_s=2.0)
if "snapshot_at" not in connection.verbs:
    # No history source on this probe: use the live forms (current/subscribe) instead.
    print("history unavailable here; not retrying")
```

`budget` is retryable (read your queued blocks, or retry later); `unknown-verb` is not (the probe
will not grow the source while it runs). A wrong level is `forbidden`, which is a third answer
again: the level does not know the verb at all.

`status.tiers` is not a capability list. It reports the store layout the backend opened (each
segment's step, retention and byte bounds); a non-empty array says those segments exist, not that
a reader exists over them. The shipped probe answers `"tiers":[]` even though its plan declares
the hot/warm/cold tiers, because a tier is bytes, not an answer. Ask `hello.verbs` (WIRE §4.3),
or `Connection.verbs`, for what can be answered.

`resource-limits` is the one verb whose absence is not a capability answer: a probe that serves
`observer` always lists it, because what it needs is a deployment fact (a `systemctl` program that
can reach systemd, and the cgroup tree), not a backend source. When that deployment fact is
missing the request answers `internal`, not `unknown-verb`; the acquisition states `facts-cold`,
`facts-stale`, `facts-overloaded`, `facts-source-lost` and `facts-too-large` say the same thing
with more detail. Read those as "this host has not given me the facts", never as "this probe does
not serve the verb".

### The first connection after a start

`deploy/systemd/*.socket` sets `Accept=no`, so on a host where the probe is not already running
the first connection is the one that starts it under `systemd-socket-activate`. Measured on both
test hosts: that first connection is consumed (a request sent immediately gets `BrokenPipe`, or
the connection stalls) and the next connection answers normally. Open once more before declaring
the probe unreachable, and treat a second failure as the real one. `require_profiling` reports
the state of the one connection it opened; it does not retry for you.

### One state per run

`require_profiling(level, required)` probes the level's socket once at start and returns the state of plan
D.2: `absent`, `unconfigured`, `unreachable`, `refused`, `lost`, or `available`. `state.notice` is printed
verbatim — it is the text an operator reads, and rewording it destroys the diagnosis. `state.refuse` is a
required run that must not start; `state.connection` is the open connection for the read verbs below and is
`None` in every other state.

```python
import os
import sys

from hostobs_client import require_profiling
from hostobs_client.mark import build_args, context_from_environment, send_mark

SOCKET = os.environ.get("HOSTOBS_OBSERVER_SOCKET", "/run/hostobs/observer/hostobs.sock")
REQUIRED = os.environ.get("HOSTOBS_REQUIRED") == "1"

state = require_profiling("observer", REQUIRED)   # access needed: hostobs-observer group
if state.notice:
    print(state.notice, file=sys.stderr)          # verbatim, once per run
if state.refuse:
    raise SystemExit(2)                           # required profiling is unavailable
connection = state.connection                     # None unless state.name == "available"
```

`state.outcome` is `"EVIDENCE_INVALID"` for a required run after `lost`; a consumer that reaches that state
records it in its own results rather than reporting a profile it no longer has.

### One span: `begin`, `end` and a `point`

`build_args(kind, name, *, key, outcome, code, attrs, ctx)` builds the `annotate` args of WIRE §4.12
(every key present) and validates them locally; `send_mark(path, args)` sends that one line and returns the
result, raising `MarkError` when the line could not be written and `ServerError` when the probe refused it.
Kinds are `begin`, `end` and `point`; `outcome` is only valid on `end`, and is one of `ok`, `fail`,
`error`, `skipped`, `cancelled`, `timeout` or `abandoned` (with `code` for the reason, `None` for none);
`ctx` carries `run`, `lane`, `candidate`, `txn` and `session`, and `attrs` at most eight pairs whose keys
may not be the reserved `uid`, `gid`, `pid`, `comm`, `peer` or `issuer`.

```python
# Continues the block above: the same socket path and the same imports.
import os

SOCKET = os.environ.get("HOSTOBS_OBSERVER_SOCKET", "/run/hostobs/observer/hostobs.sock")

# `cgroup_id` is ONE text form: "dev:inode" from stat(2) on the cgroup directory
# (`st_dev`:`st_ino`). The emitter and every reader compare that same text, and `dev`
# is not a mount id. See "Select a published cgroup" for the selector, which wants the
# pair, not this text.
CGROUP = "/sys/fs/cgroup/run.slice/candidate-7"   # the cgroup directory this run publishes
CAND = "candidate-7"                              # this run's candidate id
STEP = "step-1"                                   # this run's step id
TXN = "txn-1"                                     # the transaction id, if you have one
SESSION = "session-1"                             # the run-session id, if you have one
BOOT_ID = open("/proc/sys/kernel/random/boot_id", encoding="utf-8").read().strip()
SEQ = 1                                           # your own per-run counter, monotonic

st = os.stat(CGROUP)
CGID = f"{st.st_dev}:{st.st_ino}"                 # the text both sides of the stream use

ctx = context_from_environment(os.environ)
attrs = {"cgroup_id": CGID}

send_mark(SOCKET, build_args("begin", "candidate.run", key=f"cand-{CAND}", ctx=ctx, attrs=attrs))
# ... the candidate runs ...
send_mark(SOCKET, build_args("end", "candidate.run", key=f"cand-{CAND}", outcome="ok", code=None,
                             ctx=ctx, attrs=attrs))

# A `point`: `key` names the step; `boot_id` and `seq` must be sent together (WIRE §4.12 idempotency).
send_mark(SOCKET, build_args("point", "txn.step", key=STEP,
                             ctx=dict(ctx, txn=TXN, session=SESSION),
                             attrs={"cgroup_id": CGID, "boot_id": BOOT_ID, "seq": str(SEQ)}))
```

Both sides of the stream use this same `dev:inode` text: the emitter formats it, and a reader that
compares events to a cgroup (the freeze-state reader below) compares the identical string.

**`send_mark` opens its own short connection for each call.** So a `begin`/`end` pair sent as two
`send_mark` calls is two connections: the `begin` connection closes first, the probe records its open span
with `outcome: "abandoned"` and `inferred: true` (WIRE §4.12, "Spans belong to the connection"), and the
second `end` closes nothing. That is the honest shape for a one-shot emitter — `python3 -m
hostobs_client.mark begin NAME` is the same thing — but a consumer that needs **one** closed span must keep
one connection open across both lines (`connection.request("annotate", args)` twice on the same
connection) or accept the inferred close. `thrashguard.freeze`/`.thaw` are `point`s with `ctx.run`, `key` =
the unit, `attrs` `cgroup`, `cgroup_id`, `boot_id` and `seq`, `seconds` on the thaw only and `code` as the
thaw reason (WIRE, "Registered names").

### Reading the events ring for freeze and thaw

`events` args are all required: `from_real_ns` and `to_real_ns` (i64), `names` (0..16 names, here the two
freeze names), `limit` (1..1000) and `cursor` (`null` or ≤ 256 B — the previous page's `next`). The result
carries `events`, `next`, `displaced`, `oldest_real_ns` and `started_real_ns`. `ctx` is **not** an `events`
argument: filter `ctx` and `attrs` client-side (attrs are not filterable in M3).

The completeness rule (WIRE §4.10): a page set covers the window completely only when
`from_real_ns >= started_real_ns` and (`displaced == 0` or, on the first page,
`from_real_ns > oldest_real_ns`). Anything else is a gap: restart the read and accept the reported gap.
Iterate `next` until it is `null`; an item repeated across continuation pages is page overlap, not a
duplicate event; a displaced continuation is `cursor-invalid` and restarts the read.

```python
FREEZE_NAMES = ["thrashguard.freeze", "thrashguard.thaw"]

def read_events(connection, t0, t1):
    """Every freeze/thaw item in [t0, t1), or None when the window is incomplete."""
    window = {"from_real_ns": t0, "to_real_ns": t1, "names": FREEZE_NAMES,
              "limit": 1000, "cursor": None}
    seen = []
    first = True
    while True:
        try:
            reply = connection.request("events", window)
        except Exception:
            return None                       # a failed read is unknown, never an empty window
        # WIRE §4.10: complete iff `from >= started` and (`displaced == 0` or, on the first
        # page, `from > oldest`). Anything else is a gap: restart the read and accept it.
        if t0 < reply["started_real_ns"]:
            return None
        if reply["displaced"] != 0:
            oldest = reply["oldest_real_ns"]
            if first and oldest is not None and t0 > oldest:
                pass                          # the first page's displacement is covered
            else:
                return None                   # a displaced continuation: restart the read
        seen.extend(reply["events"])
        if reply["next"] is None:
            return seen
        window["cursor"] = reply["next"]
        first = False
```

### A freeze-state reader (fleetd, run-gate, assay)

The question is "was this guard unit frozen at any point in the window, and is it frozen now"; this is the
shape the freeze-state readers are meant to take, and fleetd, run-gate and assay do not implement it yet.
The window must cover **at least** the guard's own `max_park_s` — a shorter window cannot see the freeze that
parked it. The answer is a three-valued state, and an incomplete or failed read is `unknown`, never 0: no
freeze seen is not the same as no freeze taken.

```python
def freeze_state(connection, cgid, t0, t1, frozen_now):
    """True = frozen, False = not frozen in the window, "unknown" = could not tell.

    `frozen_now` is the cgroup's `cgevents.frozen` reading for the same window — a registered State
    metric (`0`/`1`), which a consumer reads with a `current` selection naming that metric and the
    cgroup's `cgroup_id` pair (see "Select a published cgroup"); pass `None` when it has no such reading.
    """
    items = read_events(connection, t0, t1)
    if items is None:
        return "unknown"                        # incomplete or failed read: never 0
    ours = [i for i in items if i["attrs"].get("cgroup_id") == cgid]   # attrs are matched client-side
    freezes = [i for i in ours if i["name"] == "thrashguard.freeze"]
    thaws = [i for i in ours if i["name"] == "thrashguard.thaw"]
    unmatched = [f for f in freezes if f["key"] not in {t["key"] for t in thaws}]
    if unmatched:
        # A lost thaw leaves the freeze unmatched. Cross-check the sampler's cgevents.frozen for the
        # window; without that sample the honest answer is unknown.
        return "unknown" if frozen_now is None else bool(frozen_now)
    return False if thaws else bool(freezes)
```

A freeze with no matching thaw at the end of the window leaves `unmatched` non-empty: the answer is the
supplied `cgevents.frozen` sample when there is one, and `"unknown"` when it is `None` — a window that
ends while the unit is still frozen cannot be decided from the annotation stream alone.

`cgroup.freeze` is the cgroup's own setting and `cgevents.frozen` its effective state (DESIGN-GUIDE,
"Collecting the host"); the sampler records both, so a consumer reads the sample for the same window rather
than guessing from the annotation stream alone. A probe restart empties the ring: `from_real_ns <
started_real_ns`, or `displaced != 0` except a first page whose `from_real_ns > oldest_real_ns`, is exactly
when the reader must say `unknown, never 0`.

### Provenance: `issuer` is the fact, everything else is a label

The subject of an event — the `ctx` (`run`, `lane`, `candidate`, `txn`, `session`) and the `attrs`
(`cgroup`, `cgroup_id`) — is written by the client and never verified by the probe. A reader therefore
accepts a `thrashguard.*` event only when its `issuer` is the expected uid: `uid:0` for the root emitter, or
the uid the consumer configured for thrashguard. `issuer` comes from `SO_PEERCRED` on the server side and
is the one field a non-root peer cannot forge. The advisory `peer` label (`pid`, `comm`, `cgroup`, read
from `/proc` after the connect) may describe another process and carries no authority, dedupe or quota
weight; no name is authorized by issuer yet (`HOB-106`).

**Root emitters share one bucket.** The annotate rate limit is one token bucket per uid, probe-wide across
all of that uid's connections (`annotate_rate_per_s` 50, `annotate_burst` 64). Every root emitter — root
cmru, root run-gate, a root campaign — draws from the same bucket, so a busy root campaign can drain it and
make another root annotate call `rate-limited` with `retry_after_ms`. A non-root consumer has its own
bucket; a root consumer must either retry or keep its own emission rate well under the limit.

## Working with the model in a probe or test

Identity is an incarnation, never a path:

```rust
use hostobs_model::identity::{CgroupKey, IncarnationRegistry};

let key = CgroupKey::new(31, 0x1234)?;        // (mount id, cgroup inode); zeros are refused
let mut registry = IncarnationRegistry::new();
registry.begin_round();
let inc = registry.observe(key, Some("/system.slice/unit.scope"))?;
registry.end_round();                          // one absent scan is not deletion
```

Rates come from two readings and two monotonic instants; the interval is the real one:

```rust
use hostobs_model::rate::{derive_rate, MonoTime};
use hostobs_model::value::{Sample, Value};

let outcome = derive_rate(
    Sample::measured(Value::U64(1_000)),
    MonoTime::from_nanos(1_000_000_000),
    Sample::measured(Value::U64(3_000)),
    MonoTime::from_nanos(3_000_000_000),
    1_000_000_000,                             // nominal interval: reports gaps only
);
assert_eq!(outcome.rate().expect("a rate").per_second(), 1_000.0);
```

A missing reading is built with `Sample::missing(quality)?`, which refuses `Quality::Ok`;
read a value with the `measured_*` accessors and it returns `None` unless the sample is
real.

## Encoding and decoding a block

```rust
use hostobs_proto::dict::{Dictionary, Entry, MetricFacts, MetricKind, MetricScope, MetricSource, MetricUnit, MetricValueType};
use hostobs_proto::frame::{encode_block, decode_block, Block, BlockHeaderFacts, Column, FrameType, Row};
use hostobs_proto::quality::Quality;

let mut dictionary = Dictionary::new(0);
dictionary.intern(Entry::Entity { inc: 11, label: "/a".into() })?;
dictionary.intern(Entry::Metric {
    facts: MetricFacts {
        unit: MetricUnit::Microseconds,
        kind: MetricKind::Counter,
        scope: MetricScope::Cgroup,
        source: MetricSource::CgroupFs,
    },
    name: "cpu.usage_usec".into(),
})?;

let block = Block {
    frame_type: FrameType::Block,
    corr: 7,
    header: BlockHeaderFacts { /* boot_id, epoch, seq, monotonic bounds, real_ns, dict_gen, n_rows, dropped, flags */ },
    rows: vec![Row { ent: 0, t_off_us: 0 }],
    time: Vec::new(),
    columns: vec![Column::new(1, MetricValueType::U64, MetricKind::Counter, vec![1234], vec![Quality::Ok.code()])?],
    dictionary: Some(dictionary),
    skipped_sections: Vec::new(),
};

let bytes = encode_block(&block)?;            // canonical bytes
let decoded = decode_block(&bytes)?;          // the same typed block, or one typed error
```

`decode_block` returns either a complete validated `Block` or one `ProtoError`; it never
panics on untrusted bytes, never returns a partial result, and reports an unknown optional
section in `skipped_sections` while refusing an unknown required one.

The refusals a producer will meet while assembling blocks, with their `kind()` names:

| Condition | Refusal |
|---|---|
| the dictionary body repeats one identity (an `inc`, a metric name, a label, free text) | `duplicate-dictionary-entry` |
| a metric entry's aggregation mask is not the mask its kind derives | `dictionary-entry-mask` |
| a row names a dictionary entry that is not an incarnation | `row-reference-not-entity` |
| a column names a dictionary entry that is not a metric | `column-reference-not-metric` |
| a column's kind contradicts the dictionary's metric facts | `column-kind-mismatch` |
| a non-zero row count with neither a rows nor a time section | `no-rows-or-time` |
| both a rows and a time section, even when both are empty | `rows-and-time` |

A dictionary body is reproduced position for position: `Dictionary::decode` refuses a
repeated identity instead of merging it, because merging would shift every later index away
from the sender's numbering. Use `Dictionary::encode_with` to write an exact list of entries
when a test needs to express a wire list a live table would never build.

## Writing and reading history through the store

A store is configured, opened, fed from the writer queue, and queried by time. The layout it
writes is specified in [`SEGMENT-FORMAT.md`](SEGMENT-FORMAT.md); nothing below writes a file
directly, because `fsio` is the only module that may.

```rust
use hostobs_store::queue::Job;
use hostobs_store::store::{Store, StoreConfig};

// plan v4's hot/warm/cold/events set, with every bound set explicitly (no defaults).
let config = StoreConfig::plan_v4(Path::new("/run/hostobs"), 7, 1)?; // epoch, dict generation
let mut store = Store::open(config)?;         // rescans the directories and repairs tails

// Submit is bounded. An oversize job is refused as `job-too-large`; a full queue drops the
// oldest job and *says* which bytes it lost.
let report = store.submit(Job::new(payload, real_ns, vec![incarnation]))?;
if report.dropped_anything() {
    // lost records are a report, never silence
}

store.write_pending(now_ns, 64)?;   // bounded drain; a write failure is counted, not fatal
store.evict(now_ns)?;               // keep_s first, then cap_bytes, whole segments oldest first
store.seal_all()?;                   // temp name -> write -> fsync -> rename -> fsync dir

// A range query is bounded in records and bytes across the whole store, and answers with the
// stored payload byte for byte. Decoding it is the caller's step: the store carries no column
// codec (`HOB-39`), only the quality vocabulary.
let answer = store.range(from_ns, to_ns, 4096, 1 << 20)?;
for routed in &answer.records {      // `routed.tier` says which tier it came from
    // routed.record.payload, routed.record.real_ns, routed.record.incarnations
}
```

Every refusal a caller will meet, with its `kind()` name:

| Condition | Refusal |
|---|---|
| a tier directory the config requires to be tmpfs is not (`require_tmpfs`) | `not-tmpfs` |
| the mount table cannot be read while such a tier is required | `mount-table-unreadable` |
| a write fails with `ENOSPC` | `no-space` |
| a job is larger than the whole queue bound | `job-too-large` |
| a segment's header declares a payload its tier kind does not carry | `tier-kind-mismatch` |
| a record's envelope kind is not the segment's corpus | `record-corpus` |
| a record's payload is not the frame type its corpus requires | `payload-frame-type` |
| the dictionary is at `dict_active_max` | `dictionary-full` |
| a segment still names an incarnation the retirement pass was about to free, a queued job's payload names it, or a minted record has not yet reached a segment | (not retired; `retired` count) |
| a range asks for zero rows or zero bytes | `query-limit` |
| a tier directory the config requires to be tmpfs is spelled with `..`, is relative, or crosses a link | `not-tmpfs` (the check resolves first; the mount table lists what the kernel resolved) |

The four failures that must never be silent have their own answers, and a test each:

| failure | what a caller sees |
|---|---|
| disk fill | `no-space` from the write, counted in `StoreStats::write_failures`; nothing is lost silently because the job is still queued |
| RAM growth | a full queue drops the **oldest** job and returns it; the dictionary and the query limits are refusals |
| torn file | `torn_repaired` (truncated back to the last good record) or `quarantined` (renamed `.corrupt`), both counted and both reported by `notes()`. A tail of pure zeros is the unwritten part of a crash and is truncated, not quarantined; a tail of any other bytes is corrupt. |
| a file bigger than the read bound | quarantined `.corrupt` and counted in `TierScan::oversized`; never skipped, because a file outside the ring is outside the byte total and eviction would never reach it |
| a segment whose header cannot be read (EACCES, EIO, a race) | counted in `TierScan::unreadable`, reported in `notes()`, left in place; the rest of the tier still opens |
| a seal that fails before its rename | the open handle and the ring entry come back, no `.tmp` is left behind, and the next write goes to the same open segment |
| silent loss | `Submit::dropped_jobs`/`dropped_records`/`dropped_bytes` and the matching `StoreStats` counters; `StoreStats::lossless()` is true only when every one is zero |

A store only ever deletes a file that is its own by name **and** header kind. A file that
looks like a segment but holds another corpus (or a link, or a subdirectory) is reported in
`notes()` and left in place — which is what lets hot and warm share a directory. The one file
it removes without reading it is its own stale `<n>.seg.open` twin beside an already-sealed
`<n>.seg`: the crash window between the seal's rename and its unlink. Removing the twin is
safe only because the name parse and the sealed file's header both prove it is the store's,
and keeping it would count its bytes twice and reopen a file whose records already left.

## Changing a Rust dependency

Adding, removing or changing a registry or git package (name, version, checksum, source)
or the top-level lock `version` requires rebuilding `tester-unified-rust` from the reviewed
lock before the lanes can pass. An edit that only touches workspace members (a path
dependency between workspace crates rewrites their `dependencies` arrays and adds no
downloaded crate) does not change the image identity and needs no rebuild. This initial
image build is a local bootstrap; CMRU-owned version resolution and image refresh belong to
the later R-5 work package. Do not edit `Cargo.lock` by hand to satisfy a lane: the baked
registry-set digest is the authority, and a mismatch is a signal to rebuild the image, not
to hand-edit the lock.

Which image runs what: the Rust lanes run on `tester-unified-rust:rs-20261124b`, which carries
the registry-set identity, so a workspace-only lock edit (a path dependency between members)
needs no image rebuild. An image with the older whole-lock identity rejects ANY lock byte
change. Which tag a host carries is a fact of that host and is not recorded in this repository.

## Select a published cgroup

A minor-2 `current` request can select a cgroup by its `stat(2)` identity and read its CPU usage and
CPU limit readings:

```json
{
  "verb": "current",
  "args": {
    "selection": {
      "entities": [{"cgroup_id": {"dev": 2049, "inode": 5159}}],
      "metrics": ["cpu.usage_usec", "limit.cpu.max.period", "limit.cpu.max.quota"]
    }
  }
}
```

Call `stat(2)` on the cgroup directory and use `st_dev` for `dev` and `st_ino` for `inode`; `dev` is
not a mount ID. The selector resolves only against the tick served for that request. It is not a
durable record key, and hostobs does not guarantee that the pair never names a later cgroup,
including after a reboot or on another host. Keep the reply's `inc` together with `boot_id` and
`epoch` when recording identity, then compare those fields. `limit.cpu.max.quota` and
`limit.cpu.max.period` are gauge values in microseconds: quota is `unsupported` for `max` and for an
absent `cpu.max`; period reports `P` for a readable `Q P` or `max P` line and is `absent` when the
file is missing.

Send `cgroup_id` only when the negotiated minor is 2 or higher. A pre-minor-2 server refuses the
member as `bad-request` with `detail.key` `selection.entities.cgroup_id`; a minor-2 server whose
negotiated minor is below 2 refuses it as `unsupported-feature` with `detail.feature`
`cgroup_id`. A container has to receive the host key from its launcher; no launcher passes one
yet (HOB-105). This document makes no claim about a container-local `stat`.

### Select every metric the sampler serves

A selection that names the whole served table is pasteable. It carries the **53** non-derived
names `sampler_baseline()` registers, in the canonical sorted order the server stores
(`crates/serve/src/selection.rs` sorts the metric list); `derived.cpu_pct` is deliberately not
among them, because the sampler produces no column for a derived metric (WIRE §4.7). Naming it
anyway is not a refusal: the selection is accepted and the block simply has no column for that
name — a selection naming only it returns `rows=<n> columns=0`. `probe.resets` is no longer
declared (HOB-129 removed it; see [`CHANGES.md`](../CHANGES.md)): a selection that still names it
gets no column for that name, exactly as for any name the server does not register — the
selection is accepted, not refused.

```sh
hostobs-watch --socket /run/hostobs/observe/hostobs.sock --level observe --ticks 60 \
  --selection '{
  "entities":[{"all":true}],"metrics":[
  "cgevents.frozen", "cgevents.populated", "cgroup.freeze", "cpu.busy_pct", "cpu.system_usec",
  "cpu.usage_usec", "cpu.user_usec", "host.ctxt", "host.forks", "host.load1",
  "host.load15", "host.load5", "host.procs_blocked", "host.procs_running", "io.cost.indelay",
  "io.cost.usage", "io.cost.vrate", "io.cost.wait", "io.dbytes", "io.dios",
  "io.rbytes", "io.rios", "io.wbytes", "io.wios", "ksm.pages_sharing",
  "ksm.run", "limit.cpu.max.period", "limit.cpu.max.quota", "mem.anon", "mem.current",
  "mem.file", "mem.swap_current", "memev.oom_kill", "memevl.oom_kill", "pids.current",
  "probe.cgroups_skipped", "probe.ticks_skipped", "psi.cpu.full.avg10", "psi.cpu.full.total", "psi.cpu.some.avg10",
  "psi.cpu.some.total", "psi.io.full.avg10", "psi.io.full.total", "psi.io.some.avg10", "psi.io.some.total",
  "psi.memory.full.avg10", "psi.memory.full.total", "psi.memory.some.avg10", "psi.memory.some.total", "zswap.enabled",
  "zswap.max_pool_percent", "zswap.pool_bytes", "zswap.stored_bytes"
]}'
```

Every one of those names has a column on every tick. Whether a cell is a measurement is the
host's answer, not the column's presence: the host/daemon facts are `absent` on every row but
the root (WIRE §4.7), and a host without zswap debugfs, without KSM or without a readable
`/proc/self/auxv` answers `unsupported`/`absent` in those cells with its reason. A narrower
entity selector (`{"path":"/system.slice"}`, `{"prefix":"/system.slice"}`, an `inc`, or the
`cgroup_id` pair above) reads the same columns for its rows. A cgroup whose directory name is
not valid UTF-8 has no label, so it is in no block: the probe counts it in
`probe.cgroups_skipped` and publishes no row for it or its subtree (WIRE §4.7, D-P6A-2). There
is no escaped or lossy spelling to select by.

## Status: the live slice

The hostobs live slice is on `main`. It is **not** a versioned release: no tag, package or
installer. Use it from a checkout (`PYTHONPATH=hostobs/python`; the units in `hostobs/deploy`
are installed by hand).

**Available:** the observe and operator sockets; observer `hello`, `annotate` and `resource-limits`
(`python/tests/test_probe_socket.py:323` pins that three-word list at the observer level); the observe and
operator verbs `hello`, `status`, `current`, `subscribe`, `unsubscribe`, `events` and `spans`
(that is the order of the server's verb table in
[`crates/serve/src/verbs.rs`](../crates/serve/src/verbs.rs), which is what `hello.verbs`
reports); fixed-width BLOCK
frames with a quality byte per value; the Rust client (`hostobs/crates/client`) and the stdlib-only
Python `hostobs_client`; the `cgroup_id` selector and the `limit.cpu.max.*` metrics (wire minor 2).
`deploy/` installs the observer socket.

`snapshot_at`, `series_batch` and `procs` are wired (P5b-3), but the live probe has no production
source behind them yet: no history store, `/proc` reader, cgroup-membership or provenance reader
exists (P5c, `HOB-62`). A backend that holds no source does not advertise the verb and answers a
lawful request `unknown-verb` (permanent), never `budget` (retryable), so the live probe's
`hello.verbs` is the seven-word list above; when P5c lands, the same capability derivation adds
the verbs. `procs` accepts the field `cmdline` only at operator; while no process reader is
installed the verb is absent at both levels, so `hostobs-operator` and `hostobs-observe` answer
the same verbs.

**Not available yet:** the control level and sessions; the install CLI. Version 0.1.0 follows after M3, once the release
packages are in.

Limits:

1. **Performance is not established.** The only probe CPU figure is a debug build under QEMU
   emulation (27.3 CPU-s in 59 s, median 434 ms per 1 s tick). No release build was measured on
   native hardware. The VM result is functional only.
2. **What the demo exercised.** Only `cpu.usage_usec`, `mem.current` and `pids.current`. It did
   not exercise PSI, `io.stat`, `memory.stat`, the host `/proc` metrics, `probe.*`, the observer
   socket, the `cgroup_id` selector, the `limit.cpu.max.*` metrics, a reboot, or a non-root
   operator-group member. The observer socket did not exist in the recorded run.
3. **The root cgroup is not a share denominator.** The root's `cpu.usage_usec` is tick-accounted
   and is not comparable with child cgroups; do not compute shares against `/`. On the root,
   `mem.current` and `pids.current` are always `absent` (expected — see the table below).
4. **`current` before the probe's first tick** answers `unavailable` (WIRE §4.6/§10; HOB-94):
   retry until the first tick, or use `subscribe`, which was never affected.

For the live-demo verdict, each `closed` line must keep the exact
`closed<TAB>blocks=<n><TAB>reason=<reason>` form, and `<n>` must be an integer at least as large
as the requested tick count (N observe ticks, one operator tick). The count can be higher because
`unsubscribe` counts blocks that arrive while it waits for its reply
(`hostobs/crates/client/src/client.rs:550-558`).

### Expected `absent` cells in the recorded Debian 13 guest

`absent` means the file is not there (WIRE's quality vocabulary: only `0` is a measurement, and
`absent` is "the file or key is not present"). Permission-denied and I/O read failures are
`unreadable`, never `absent`. For cgroup-v2 controller files, a controller must be enabled in the parent
cgroup's `cgroup.subtree_control` for its files to be exposed in a child; other delegated trees
can therefore have additional `absent` cells. The kernel reader maps a missing controller file
to `absent` and permission/I/O failures to `unreadable`; bounded-overflow cases can be
`not-sampled` (`crates/kernel/src/cgroup.rs`, `Absence` and `read_file_error`, and
`crates/kernel/src/fs.rs`, `FsError::quality`). The table below records one guest, not every host.

| cgroup | metric | quality | why |
|---|---|---|---|
| `/` (the true cgroup v2 root) | `mem.current`, `pids.current` | `absent` | both files are registered `CFTYPE_NOT_ON_ROOT` in the kernel, so the root has no such file; `cpu.stat` (hence `cpu.usage_usec`) and `*.pressure` exist on every cgroup, root included |
| `/system.slice/systemd-udevd.service/udev` | `mem.current`, `pids.current` | `absent` | systemd 257 runs udevd under `Delegate=` with `DelegateSubgroup=udev`, and nothing writes `memory`/`pids` into that parent's `cgroup.subtree_control`; the leaf therefore has only core files, while its parent `systemd-udevd.service` still shows `pids.current=1` (hierarchical) |
| every other entity in this transcript | all three | `ok` | the files exist and are read |

The host `/proc` metrics this slice publishes only appear on the root row (WIRE §4.7). **The model
table has no host-wide memory metric — there is no `/proc/meminfo` metric** — so a consumer that
needs host memory cannot get it from a hostobs row today; that is a new-metric item for the
consumer's own backlog, not something to derive from the root's `mem.current`.

In part (a)'s container run (`.controller-state/hostobs/evidence/live-container-20261124.txt`) the root row is `ok` for all
three metrics, and that is consistent: `/sys/fs/cgroup` there is the container's
cgroup-namespace root, a non-root cgroup of the real hierarchy, so `memory.current` exists.

## Boundaries

These four rules say where hostobs ends and its neighbours begin; later packages and other tools
follow them.

1. **cgprofile is frozen and shares no code.** Until hostobs 1.0 runs on both hosts with one R2
   campaign each, cgprofile 3.x takes fixes and the M4 `mark` forwarder only, and no code is
   shared between the two (plan v4 §G, §D.1; cgprofile backlog item CP-66). New collector and
   observer features are built in hostobs.
2. **A span is one JSON line on the observer socket.** The line is a JSON-mode request
   (WIRE §8.1, §8.2) with verb `annotate` and the args of WIRE §4.12 (typed span fields in plan v4
   §C.4). WIRE §4.12 fixes its args and result, and the probe serves `annotate` on the observer
   socket. The future control client sends
   the same line to act on the control socket. The intended integration keeps the judges, assay and
   run-gate dependency-free; they write that line themselves. `hostobs_client` (WIRE §7) and
   `hostobs-mark` (WIRE §8.5) serve importers such as cmru, iobench and `cgprofile mark`:
   programs and scripts that would rather call a helper than speak the wire.

   **Rule 2a.**

   assay and run-gate may import `hostobs_client` for read verbs (`current`, `subscribe`, `events`) behind an
   optional resource source whose default is off. The import is lazy and its absence changes no verdict. Spans
   are still written as raw lines (rule 2).

   Rule 2 still holds for `annotate` itself: a judge writes its span line itself, and `hostobs_client` is an
   optional import for a consumer that would rather call a helper — never a new dependency of assay or run-gate.

   The server takes `t_mono_ns` from the current turn's monotonic clock. It derives `real_ns` from
   the startup wall-clock and monotonic-clock pair, so a wall-clock step after startup does not move
   event time. Peer `uid` comes from `SO_PEERCRED`; pid, comm and cgroup are advisory labels. Every
   observer member may emit any grammar-valid event name, so a reader trusts `thrashguard.*` only
   when `issuer` is the expected uid. All root emitters share one uid rate bucket across connections.

   A span belongs to its connection. It may stay quiet longer than `idle_ms`, and it ends when its
   connection closes; until then it holds one connection slot. The observer caps remain 128 open
   connections total and 64 per peer uid. A one-shot `hostobs-mark begin` connection closes when
   the command exits, so its open span is recorded as `abandoned`. A normal connection close also
   writes inferred abandoned ends. On `SIGTERM` the probe runs that same close path: it finishes
   every connection, writes the inferred `abandoned` ends for open spans, seals the store
   (`Store::seal_all`) so those records are in a sealed segment a consumer reads, and exits 0, so
   `systemctl stop` and `systemctl restart` are the normal upgrade path, not a crash. The
   `closing shutting-down` EVT is one best-effort non-blocking write a client must not depend on
   (WIRE §5.4); a full socket drops or truncates it. A crash or `SIGKILL` does none of this and
   leaves those spans open.

   Appends run synchronously on the server thread and do not fsync for an ordinary record. Sealing
   a segment (and any eviction during that append) can fsync and stall the turn. All clients' replies
   and subscription ticks wait for it. A stall shorter than a tick interval delays the tick; a longer
   stall lets the sampler publish several ticks while the server is blocked, then the next
   `begin_turn` reads the newest published tick and delivers only that one. A new epoch or bucket
   seal that keeps failing (for example, a full disk) makes every append return `internal` until an
   append succeeds again. Appends are unsynced and can be lost on a host crash.

   A probe restart empties the events ring, spans and idempotency cache. For an idempotent point,
   readers may dedupe by `(name, boot_id, seq)` using the `attrs` carried by that point; generic
   event items do not carry that identity. `annotate_rate_per_s` and `annotate_burst` are
   required `[limits]` keys; installed configurations must add both.

   **Reading the event ring.** `events` is a process-local RAM window. Treat any request with
   `from_real_ns < started_real_ns` as incomplete; `displaced` resets to zero at restart, so it
   cannot identify events lost before that process started. A page set is complete only under the
   WIRE §4.10 completeness rule; restart the read when a gap appears. Order generic items by
   `(t_mono_ns, ordinal)`. A repeated item across continuation pages is overlap, not a duplicate
   event; a displaced window means restart the read and accept the reported gap. Size `events_ring_bytes` for the consumer's expected lane
   length: at the roughly 9.5 KB worst item, a 4 MiB ring holds about 440 events, and one observer
   member emitting at the 64-event burst plus 50/s rate can fill it in about 8 seconds. `attrs`
   are not filterable in M3; readers match them client-side.
   **Reading intervals.** `spans` returns closed and open spans with `duration_ns`; an open span
   may remain open forever, so a reader must not assume it will close. A displaced span window
   must be restarted, and the required `ctx` filter may be `{}` to match every span.
3. **act never writes `io.cost`, `io.weight` or sysctl.** `hostobs-act` serves only the verbs
   of plan v4 §A.2, and iogovmon owns `io.cost.*`, `io.weight` and the sysctls (plan v4 §A.1,
   "Never does" column for `hostobs-act`).
4. **iogovmon reads hostobs only after M3, and only to do less.** It reads through the library
   once the M3 release exists, and hostobs data may only make iogovmon less active (iogovmon's
   asymmetric trust rule H2, `docs/design/iogovmon/DESIGN-rev9-2026-11-06.md`; plan v4 §D.1, §G).
