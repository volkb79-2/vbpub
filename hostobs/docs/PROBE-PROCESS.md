# hostobs probe: process and thread model

Status: implemented by P-hostobs-09, P-hostobs-10 and M3 B5, 2026-11-26. It decides how the
`hostobs-probe` process runs the sans-IO serving core (`crates/serve/src/{server,conn}.rs`) and
the `kernel` readers: threads, the backend rule, wakeup, syscalls, socket activation, shutdown,
config and the test harness. WIRE.md stays the protocol, this file is the process around it.
Binding inputs: plan decisions D5 (no server-side waiting), D6, D7, D8; plan v4 §A.1, §A.3,
§B.4; review F3, F7, F8, F10. Each section gives the decision, then the strongest alternative
and why it lost.

## (a) Threads

| Thread | Owns | Never does |
|---|---|---|
| **server loop** (the main thread after start-up) | the one `Server<ProbeBackend>` (and with it the one `SendHub`), the listeners, every accepted `UnixStream`, the read end of the wake fd and the `SIGTERM` signalfd | block: every socket is non-blocking, every call into the core is bounded (§(b), P-09 rule 4) |
| **sampler** (`hostobs-sampler`) | the `kernel` readers over `RealFs`, the `IncarnationRegistry`, the clocks; builds one immutable `Tick` per `tick_ms` and publishes it as `Arc<Tick>` | touch a socket, the `Server` or the hub; wait for the server |

`ProbeBackend` owns the `Store` and `Annotator`; annotate requests and connection-close ends append
to the events ring on the server thread during that request or close turn. There is no writer
thread. The probe opens the store before the sampler starts and keeps it alive until `driver::run`
returns, sealing it (`Store::seal_all`, through `Backend::stopped`) on the stop path before it
does. Record appends do not fsync; an append that seals a segment (and may evict one) does fsync
inside the server turn. The probe measures each append with an injected monotonic clock, logs one
line when a segment is sealed, and logs only the transition into and out of append failures.

P-16 adds a writer thread only when measured seal stalls exceed one tick interval in practice.
Until then, the events ring and connection-owned span table stay on the server thread; HOB-92
wires process termination into that loop.

- **Publication.** `Published` is a `Mutex<Arc<Tick>>`. The sampler swaps the `Arc` under the
  lock (`mem::replace`) and drops the old one after unlocking; the server loop clones the `Arc`
  once per turn in `begin_turn` and drops its previous one after unlocking (§(b)). No lock is held
  across I/O, a scan or an encode. A poisoned lock is recovered with `PoisonError::into_inner` (the
  guarded value is one pointer, never half-written).
- **Process-detail reads such as `cmdline` and every other `/proc/<pid>/*` read never run on the
  server thread.** The B1 exception is the accept-time peer label: the driver reads
  `/proc/<pid>/comm` and `/proc/<pid>/cgroup` once, and every failed or invalid check becomes
  `None`. The cgroup membership read is limited to 4 KiB and its path to 64 components; a deeper
  path is refused before any cgroup metadata lookup. These labels are advisory and never affect
  authorization, dedupe, rate limits, quotas or the per-uid connection cap. The package that
  serves process detail gives those reads a bounded worker pool on the sampler side (the archived
  sampler's shape: a few workers, a bounded queue, one in-flight read per pid) and publishes the
  results in the tick.
- **A slow client cannot delay another one** because the loop never waits on any one socket: a
  full socket buffer is `WouldBlock`, the hub keeps or sheds that client's queue (WIRE §5.3) and the
  turn moves on. This supersedes plan v4 §B.4 "Control/observer verbs have their own serving
  threads": the probe serves no control level, and bounded turns give the observer level the same
  isolation.

**Alternative: a thread per connection** (the archived sampler, `archive/topos-sampler-poc-20261105`
`serve.rs`). Lost: WIRE §5.3 picks an overflow victim with every queue in view, so per-connection
threads would share the `Server` behind a mutex (the stale "one mutex" text) and re-introduce lock
order and blocking writes with deadlines, while every D5 guarantee is stated per server turn. Kept from the
archive: `Arc` publish, the sampler's deadline schedule and the stall evidence (`status.tick`).

## (b) The backend rule

1. Read verbs use **only the turn's published immutable state**: the `Arc<Tick>` and the turn's
   `now_ns`, which the driver sets before the turn's first core call (`Turn::begin_turn`, §(b)
   seam). `current` stops at `max_rows + 1` rows (`TooManyRows`), as it does now.
2. `annotate` is the one backend exception that still blocks. `resource-limits` no longer
   blocks: the serve turn reads the acquisition worker's published map, admits one refresh with
   a non-blocking `try_send`, and answers `facts-cold`, `facts-stale` or `facts-overloaded` when
   the map has no usable record. One named worker thread resolves the unit with one bounded
   child (`hostobs_act::command::bounded`: a two-second deadline and a 16 KiB output bound, read
   only after a readiness poll while it runs — the deadline covers the exit wait, the stdout
   read and the reap, so a descendant that keeps the pipe open cannot hang the worker past it —
   and killed and reaped at the deadline) and then reads six files of each enclosing slice through
   `kernel::resource_limits`, every read bounded by `Bounds::POLICY`. It projects the widest reply from the resolved strings before reading a slice file and refuses
   an oversized one as `facts-too-large` (WIRE §4.13's arithmetic). It publishes one complete
   record or a typed failure: a resolver that never answered (or answered with output that
   established nothing about the unit) is `internal`, the unit verdicts run in WIRE §4.13's order
   (an empty `FragmentPath` with no `ControlGroup` is `unit-unresolvable`, with one it is
   `unit-not-loaded`, and `LoadState=not-found` is `unit-unresolvable`), and a missing
   enclosing-slice directory is `facts-source-lost` before
   any file is read. The queue is bounded and entered with `try_send` only, one refresh per name
   is in flight, and no request retains a connection, a correlation id or a pending reply.
   `annotate` synchronously calls `Store::record_event` on the
   server thread and may perform filesystem I/O. It does not fsync for an ordinary append; sealing
   a segment and any eviction done by that append can fsync. The injected monotonic clock measures
   around each append; a seal emits `hostobs-probe: events segment <name> sealed, the append
   stalled the server turn <ms> ms`. Append errors produce one line when failures begin and one
   when appends succeed again; requests do not log client strings.
   Both calls still finish in the turn that parsed the request.
3. The sampler publishes the newest `Arc<Tick>` under `Published`'s short mutex, and `begin_turn`
   clones that pointer before the turn's core calls. A seal stall blocks the server loop, including
   every client's reply and subscription tick. A stall shorter than a tick interval delays that
   tick; a longer stall lets the sampler publish several ticks, then the next `begin_turn` loads
   only the newest sequence and the server delivers that tick once. Eventfd wakeups coalesce.
4. A read verb never answers "not yet". Before the first tick it answers `Unavailable`. A history
   verb whose source the backend declares is answered from an in-RAM published index; a backend
   with no such source does not advertise it and answers `unknown-verb` (P-3, design R11's
   step 9), never a retryable `budget`.
5. With D5 every request therefore finishes in the turn that parsed it: there is no completion to
   route back, so there is no request record.

**The P-09/P-10 seam** (as merged from P-09 and P-10; this text is binding):

```rust
// crates/serve/src/backend.rs
/// The driver's per-turn hook (docs/PROBE-PROCESS.md §(b)).
pub trait Turn: Backend {
    /// Load the turn's published state; `true` when its tick is newer than the previous turn's.
    fn begin_turn(&mut self, now_ns: u64) -> bool;
}
```

- `driver::run<B: Turn + QueryBackend>(server, listeners, descriptors, stop, signal_cause, …)`;
  the driver and its tests need only `Turn` and `QueryBackend`, and call `now_ns()` once per
  served turn. `FixedBackend` implements it
  with two new fields, `seq` (the test bumps it) and `seen` (both 0 in `new()`):
  `let fresh = self.seq != self.seen; self.seen = self.seq; fresh`.
- P-09 alone owns the `Turn` trait and the `FixedBackend` `seq`/`seen` implementation. P-10
  owns the inherent `ProbeBackend::begin_turn(&mut self, now_ns) -> bool`; P-09's wiring commit
  adds the five-line `impl Turn for ProbeBackend` delegation at the end of `live.rs`.
- `Published::new(started_mono_ns, started_real_ns)`; `store(Arc<Tick>)` does `mem::replace`
  under the lock and drops the old `Arc` outside it; `load() -> Arc<Tick>` clones under the lock.
- `ProbeBackend::new(identity, Arc<Published>, Store, Annotator, append_clock)`; its inherent
  `begin_turn` calls `load`.
- `sampler::spawn(cfg, Arc<Published>, wake: OwnedFd, stop: Arc<AtomicBool>) ->
  Result<JoinHandle<()>, SamplerError>`, where `cfg` carries `boot_id`, `epoch`, `tick_ms`,
  `cgroup_root` and `max_rows`. `Sampler::new` is also fallible: a missing compiled metric
  baseline, a required lookup that is absent, or a cgroup root that is not a readable cgroup2
  tree (§(g)) is a typed start-up refusal, not an `expect`. `main` computes
  `epoch` (`CLOCK_BOOTTIME` ns at start, P-10 rule 3), reads `boot_id`, and maps either
  start-up error to exit 2 with one stderr line.

**Alternative: blocking backend calls on a worker pool, with completion events to the loop.**
Lost: a completion needs a pending request record, a retry or resume pass and close-path cleanup,
which is exactly the machinery D5 and P-05 delete.

## (c) Tick wakeup: eventfd

`main` creates one `eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK)` and gives the sampler a dup
(`OwnedFd::try_clone`). After each publish the sampler writes the 8-byte value 1 (`EAGAIN` is
ignored: the counter is already non-zero). The loop polls the read end for `POLLIN` and reads
8 bytes, which clears the counter. Several publishes between two turns coalesce into one wakeup.
The loop compares the tick `seq` it loaded with the last one it delivered and calls
`Server::on_tick` once if it is newer, never once per missed tick. A lagging server serves the
newest tick, and the `seq` gap shows what it skipped. The same fd carries the stop wakeup (§(f)).

**Alternative: a `UnixStream::pair()` self-pipe.** It would work with std alone, but rustix is
needed anyway for `poll` and the peer credentials (§(d)), so that gain is void. It costs two fds, a
socket buffer that can fill, and a drain-until-`WouldBlock` loop, where eventfd has one fd and a
counter that coalesces by construction.

## (d) Syscall surface: rustix and raw peer credentials, audited `unsafe` in `kernel`

std has no `poll`, no eventfd and no absolute `CLOCK_MONOTONIC`/`CLOCK_BOOTTIME`, and
`UnixStream::peer_cred` is unstable (E0658, `peer_credentials_unix_socket`, rustc 1.99.1).

- **Crate:** `rustix`, `default-features = false`, features exactly `std` (the std fd types),
  `event` (`poll`, `eventfd`), `net` (the `SO_DOMAIN`, `SO_TYPE` and
  `SO_ACCEPTCONN` checks of an adopted fd) and `time` (`clock_gettime` for `Monotonic` and
  `Boottime`). `crates/kernel` uses `net` (activation) and `time` (`kernel::clock`); `bins/probe`
  uses `event`. `fcntl_setfd` and `read`/`write` are in rustix's always-on `io` module. It is
  licensed `Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT`, which `deny.toml` allows, and it
  builds no `libc` on Linux. A later feature of the same crate needs no image rebuild unless it
  pulls in a new crate. `getpid` comes from `std::process::id`, so `process` is not enabled.
- **Version floor policy:** P-08 picks the newest rustix release that is at least 14 days past
  its crates.io release on the day P-08 resolves it. It is written once, in `[workspace.dependencies]`,
  in the same caret-floor form and reason-comment style as the existing entries; members say
  `rustix.workspace = true`, and `Cargo.lock` is the resolved authority. One rustix version only
  (`multiple-versions = "deny"`), a dependency of `crates/kernel` and `bins/probe`.
- **Who resolves the lock:** the offline cache lacks rustix, so P-08 cannot resolve it offline.
  P-08 writes the manifest entries offline (`[workspace.dependencies] rustix = { version = "<ver>",
  default-features = false, features = [...] }` plus `rustix.workspace = true` in `crates/kernel`
  and `bins/probe`) and hands them to T2. T2's networked step runs `cargo update -p rustix
  --precise <ver>` once and hands back the `Cargo.lock` diff. Each new transitive crate takes the
  newest release that is at least 14 days old (`--precise` where needed). P-08 commits exactly
  that diff.
- **The audited `unsafe` sites:** both live in `crates/kernel/src/activation.rs`, the kernel's
  existing raw-fd boundary. Its `raw` submodule carries the one `#[allow(unsafe_code)]`; the lint pins
  exactly two unsafe expressions, each with a `// SAFETY:` comment: `OwnedFd::from_raw_fd` in
  `adopt_raw`, and raw `getsockopt(SO_PEERCRED)` in `peer_credentials_raw`.
  - **Socket activation API:** `kernel::activation::take(listen_pid, listen_fds,
    listen_fdnames, my_pid) -> Result<Vec<(String, UnixListener)>, ActivationError>`. It calls
    `parse` (§(e)), refuses a second call through a process-wide `AtomicBool`, and passes only
    fds in `parse`'s range `3..3+LISTEN_FDS` to `adopt_raw`. `take` checks and sets its
    once-guard before calling `parse`, so a second call is refused even when the first call
    failed. It is the only entry point that can adopt a raw fd number; no safe public function
    accepts one directly, so no caller can adopt an fd something else owns.
  - **Peer credential API:** `kernel::activation::peer_credentials_raw(fd: impl AsFd)` borrows a
    safe fd handle and returns the raw `SO_PEERCRED` bytes plus their returned length. It neither
    takes ownership of the descriptor nor accepts a raw fd number.
  - **`adopt_raw`:** before `from_raw_fd` it checks, with the safe
    `std::fs::read_link("/proc/self/fd/<n>")`, that the target starts with `socket:`, which
    proves the fd is open and is a socket (no `mem::forget` path). The SAFETY argument:
    `LISTEN_PID` equals our pid, the fd lies in systemd's passed range, and `take` runs once and
    first in `main`, before any thread exists, so nothing else owns the fd. Tests release the
    fds they own with `into_raw_fd`; a non-socket is refused before `from_raw_fd`. After adoption
    `adopt_raw(fd, name)` refuses the fd (closing it) unless `SO_DOMAIN` is `AF_UNIX`,
    `SO_TYPE` is `SOCK_STREAM` and `SO_ACCEPTCONN` is 1; it sets `FD_CLOEXEC` and returns a
    non-blocking std `UnixListener` (`From<OwnedFd>`).

  Everything else in the probe stays safe code: rustix `poll`, `eventfd` and `clock_gettime`.
  Peer credentials do not use rustix's `socket_peercred` decoder. The raw read returns exactly
  12 bytes plus the kernel's returned length; the driver refuses any other length and any
  negative pid before constructing a peer. Pid 0 becomes `pid: None`, and that peer is served
  normally. The probe and clients may use different PID namespaces because no rustix `Pid` is
  constructed from the peer's pid.
  - HOB-92 adds two audited unsafe expressions in `bins/probe/src/driver.rs`: the libc signal
    set/mask/signalfd calls and ownership of the returned descriptor. `SignalSet` matches the
    Linux libc `sigset_t` size and alignment; the FFI calls receive a live pointer to it. The
    calling thread blocks `SIGTERM` before creating the sampler, and POSIX thread creation
    inherits that mask. Linux then queues a process-directed blocked `SIGTERM` for the
    `signalfd`; the returned descriptor is new and uniquely owned, so `OwnedFd::from_raw_fd`
    takes ownership exactly once. A signal-set ABI mismatch would make the libc calls access
    an invalid layout; a false descriptor-ownership assumption could double-close or leak an
    fd. `check-lints.py` pins these two expressions and this one module-level
    `allow(unsafe_code)` (the package itself denies `unsafe_code` crate-wide) alongside the
    existing kernel boundary. No safe signal-mask or signalfd API exists in the locked
    rustix 1.1.6 dependency set, and adding a crate is outside this offline locked change.

**Alternatives.** `libc` plus an unsafe module (the strongest): every call becomes an audited
`unsafe` block, about ten instead of one. `nix` pulls in `libc` too and adds nothing over rustix.
std thread-per-connection still needs the peer credentials and gives up the single hub (§(a)).
For the kernel boundary, a new `crates/sys` would change `_EXPECTED_PACKAGES` and the override
table. HOB-92 adds a separate, explicitly audited signal boundary in `bins/probe`.

## (e) Socket activation

The probe never binds. `main` adopts the systemd-passed sockets before anything else:

1. `kernel::activation::parse(listen_pid, listen_fds, listen_fdnames, my_pid)` is pure, private to
   the module and tested without an environment. It refuses an absent or unparsable variable, `LISTEN_PID` !=
   `std::process::id()`, `LISTEN_FDS` of 0 or more than 3, a name count other than `LISTEN_FDS`,
   and an empty or duplicate name. It yields `(fd = 3 + i, name)`.
2. `kernel::activation::take(...)` (§(d)) runs `parse` and turns each fd into a non-blocking
   `UnixListener` through the private `adopt_raw`.
3. The probe maps the names to levels against the config's `levels`. The names are `observe`,
   `operator` and `observer`; `control` (it belongs to act) and **any other name are refused**. The
   check runs both ways: every fd's name is a configured level, and every configured level has
   exactly one fd. The units set `FileDescriptorName=observe` and so on with `Accept=no`. The
   systemd default name (the unit name) is therefore refused, not guessed.

**Accept-time peer credential audit (HOB-90).** `driver::peer` calls
`kernel::activation::peer_credentials_raw` once on the accepted stream. The raw `getsockopt`
site reads the 12-byte Linux `ucred` and returns its actual length. `driver::decode_ucred`
requires length 12, maps pid 0 to `None`, and refuses a negative pid before constructing any
rustix `Pid` or `NonZeroI32`. A peer with `pid: None` remains accepted. This is the second
unsafe expression in `activation.rs`, and `check-lints.py` pins both expressions' count.
`comm` is kept only when valid UTF-8 with no control characters after one trailing newline is
removed. `cgroup` is kept only for a `0::/…` path with no `..` component, at most 64 components,
and a target whose nonzero `st_dev` equals the configured cgroup root's `st_dev` and whose inode
is nonzero; the membership read is at most 4 KiB. Every failed check gives `None`.

**Signal boundary audit (HOB-92).** `driver::signal_fd` makes two audited unsafe expressions:
one calls libc's `sigemptyset`, `sigaddset`, `pthread_sigmask` and `signalfd` against a live
128-byte, 8-byte-aligned Linux `sigset_t` layout; the other transfers the new `signalfd`
descriptor into `OwnedFd`. The signal mask is installed before the sampler is spawned, and new
threads inherit it. If the ABI layout were wrong, libc could access invalid memory; if the fd
were not newly owned, converting it could double-close or leak a descriptor. The unsafe override
and count are pinned in `tools/check-lints.py`. The locked rustix 1.1.6 set has no safe
`sigprocmask` or `signalfd` API, and this offline change adds no dependency.

The process labels are read after accept and can describe a different process if the connector's
pid was reused before the read, the socket was passed to another process, or `/proc` belongs to a
different PID namespace. They carry no authority. Every consumer, including future event or
watch surfaces, must show them as **unverified**.

A refusal exits 2 before the sampler starts, with one line naming the variable or the adopted
socket name. `LISTEN_PID` and `LISTEN_FDS` refuse leading-zero decimal spellings. The
environment is read once and not unset (the probe spawns nothing).

**Alternative: map by fd order, or accept unnamed fds.** Lost: the order comes from the unit
files, so a mis-ordered unit would serve the operator socket (cmdline detail) as observe, or the
reverse, silently.

## (f) Shutdown

- **`SIGTERM` is blocked and watched through `signalfd` in the existing poll loop.** `main`
  creates the signal fd before starting the sampler, so the sampler inherits the blocked mask.
  A readable signal fd sets the existing stop flag and records that the signal caused the stop
  (a readable descriptor alone does not: a signal queued behind an internal stop leaves it
  readable; see the internal path below). The loop then follows the same `Server::shutdown()`
  path as an internal stop: it makes the one non-blocking final write of `closing shutting-down`
  per connection, finishes every connection, and every open span gets its inferred `abandoned`
  end. That final write is the best-effort one WIRE §5.4 describes: a connection whose head is
  partially written, or whose write is short or `WouldBlock`, sees the close without the closing
  frame, and a client must not depend on receiving it. The probe exits 0 after the turn that
  observed the signal completes — a turn already sealing a segment runs to its end first, so the
  signal is not a wall-clock bound on a loaded host. Connections arriving during a restart wait
  in the systemd socket backlog for the next probe.
- **The shipped unit permits `signalfd`.** `deploy/systemd/hostobs-probe.service:28` sets
  `SystemCallFilter=@system-service`, whose expansion includes `@signal` (so `signalfd4` is
  permitted). Measured 2026-12-10 on v1001 (systemd 257.13-1~deb13u1):
  `systemd-analyze syscall-filter @system-service | grep -c @signal` printed `1`, and a
  `systemd-run --user --scope -p SystemCallFilter=@system-service -p SystemCallArchitectures=native`
  run of a program that calls `signalfd()` printed `SF_OK` and exited 0. A future narrowing of
  `SystemCallFilter` must re-run both checks before it lands.
- **`SIGKILL` and a crash are not handled.** They do not let the poll loop run, so clients can
  observe EOF or `ECONNRESET` and open spans do not receive inferred ends.
- **The internal stop path:** the sampler thread holds a drop guard that sets the shared stop
  flag and signals the wake fd, so a sampler panic (`panic = "unwind"`) or return reaches the
  loop. At the top of a turn with the flag set, the loop calls `Server::shutdown()`, makes one
  non-blocking write of each connection's final bytes (`closing shutting-down`; a short write is
  abandoned), `finish`es every connection and returns; `finish` calls `connection_closed` and
  writes inferred `abandoned` ends for spans that connection left open. Both stop paths share
  this close, and both end in the one `Server::stopped()` call, which reaches
  `ProbeBackend::stopped` after the last `connection_closed`: the store is sealed
  (`Store::seal_all`), so the records this process wrote — the inferred ends of the stop turn
  included — carry the footer and sealed name a reader may rely on, instead of staying in the
  segment the process was still writing. A refused seal is one stderr line naming what stays
  unsealed and does not change the exit status. The exit status follows the cause recorded where
  the stop flag was set, never the signal fd's readiness: an internal sampler stop exits 1
  (`Restart=on-failure`), a `SIGTERM` stop exits 0. A `SIGTERM` queued behind an internal stop
  does not turn that stop into exit 0. Tests stop the loop the same way.
- A sampler that is stuck (say, in a D-state read) is not a stop: the published tick stops
  advancing, which `status.tick.seq`/`last_mono_ns` show.

**Alternative: a signal handler that writes the eventfd.** Lost: handlers have a smaller set of
async-signal-safe operations and would need global state or an atomic descriptor. `signalfd`
keeps signal delivery in the existing poll loop, alongside sockets and the sampler wake fd.
`SIGKILL` and a process crash remain unhandled, as neither permits the loop to run.

## (g) Config

`hostobs-probe --config <path>` (and `--version`); anything else exits 2. `--config` is required;
no path is compiled in. The installed path is `/etc/hostobs/hostobsd.toml`, and the systemd
unit/P-11 passes it explicitly. The file is read whole, bounded to 64 KiB, and parsed with
`toml::from_str` into serde-derived structs carrying `toml::Spanned` fields. `toml` and `serde`
are workspace dependencies from the P-09 lock patch; `deny_unknown_fields` is applied at the
root, `[probe]`, `[limits]`, `[store]` and `[resource_limits]`. **Every key is required and
there are no others:**

```toml
[probe]
levels = ["observe", "operator"]   # served levels; each arrives as one named LISTEN_FDS socket
tick_ms = 1000                     # sampler period, and the block levels' tick_ms; 100..=60000
cgroup_root = "/sys/fs/cgroup"     # absolute, no `..`; the sampler walks under it

[limits]
max_rows = 1024                    # D8; probe-wide; 1..=4096
annotate_rate_per_s = 50           # required; 1..=1000; probe-wide per uid
annotate_burst = 64                # required; 1..=1024; probe-wide per uid

[store]
dir = "/var/lib/hostobs/probe"     # durable cold and events root
tmpfs_dir = "/run/hostobs/tiers"   # hot and warm tiers; must be on tmpfs
events_cap_bytes = 67108864        # positive, at most 16 GiB, at least one segment bound
events_ring_bytes = 4194304        # 4096..=1 GiB

[resource_limits]
authored_fragment_roots = ["/usr/lib/systemd/system", "/etc/systemd/system"]
                                   # required and nonempty; absolute, no `..`; the roots a
                                   # unit's FragmentPath must be under for resource-limits
systemctl_path = "/usr/bin/systemctl"
                                   # required; absolute, no `..`; the systemd client the
                                   # resolver executes
facts_max_age_ms = 5000            # required; 100..=60000; a record older than this is stale;
                                   # policy: five times the shipped probe.tick_ms, and the age
                                   # is measured from the acquisition's completion, not a tick
facts_max_entries = 256            # required; 1..=4096; the map's entry bound and queue capacity
facts_max_bytes = 524288           # required; 32768..=16777216; the map's projected wire-byte
                                   # bound (the reply-bound arithmetic, not heap bytes)
```

- `levels` is a non-empty subset of `observe`, `operator` and `observer`, with no duplicates.
  The shipped `deploy/hostobsd.toml` serves all three.
- `cgroup_root` is absolute, has no `..` component and contains no NUL or control character.
- `authored_fragment_roots` is nonempty and every root is absolute with no `..` component and
  no control character; an empty list is a start-up refusal, because it would accept no unit
  while the observer advertises `resource-limits`. The list must name **authored unit
  directories** — the directories an administrator or a package writes unit files into. A unit
  created at run time (a `systemd-run` transient unit) keeps its unit file under
  `/run/systemd/transient`, so it is refused `unit-not-loaded` only because that directory is
  not one of the configured roots: list `/run/systemd` or `/run/systemd/transient` here and the
  same fragment resolves, and the resolver then answers that ephemeral unit's facts. That
  refusal is therefore a property of this list, not of the resolver. (A *synthesised* unit — an
  explicitly empty `FragmentPath`, such as the slices systemd builds from a `Slice=` chain —
  never reaches this comparison; the earlier fragment rule decides it.)
- `systemctl_path` is an absolute path with no `..` component and no control character: it is
  the program the resolver executes, so the deployment names it instead of letting a `PATH`
  entry substitute a client (under the installed unit `PATH` begins at `/usr/local/bin`).
  Only the shape is checked at start-up. Whether the program exists and can reach systemd is
  a host fact: it is never a start-up condition, and a resolver that cannot answer refuses
  the request `internal` (DESIGN-GUIDE.md §"Observer host facts").
- `facts_max_age_ms` is how long one published host-fact record stays fresh; the serve side
  compares it with the worker's acquisition timestamp, never with the sampler tick. A record
  older than this answers `facts-stale` even when the refresh queue is full; a cold name with
  no record and a full queue answers `facts-overloaded`. It is required, like the two map bounds:
  `facts_max_entries` (also the refresh queue's capacity) and `facts_max_bytes` (the map's
  projected wire-byte charge -- each record's reply-bound size, not its heap size). At either
  bound the worker evicts the oldest entry first.
  A missing value is a start-up refusal (`serde`'s missing-field error names the key); a value
  outside its range is a semantic refusal naming the key at its line. The shipped 5 s is a
  chosen consumer-policy multiple: five times the shipped `probe.tick_ms` (1000 ms here). It is
  NOT counted in publication windows, because the record's timestamp is taken when the
  acquisition completes on the monotonic clock, which has no relation to the tick's phase; it is
  a policy choice whose cost is that a fresh record is up to one window late. The deployment
  changes both values together by policy when it changes the tick. The window answers the
  consumer's decision question (how old a limit fact may be when a reader acts on it), not the
  sampler's publication cadence.
- `store.dir` and `store.tmpfs_dir` are absolute, have no `..` component or control character,
  differ, and neither contains the other. Startup refuses an unknown or non-tmpfs
  `store.tmpfs_dir`; it never redirects tmpfs tiers below durable `store.dir`.
- `events_cap_bytes` is checked against the configured events segment file bound, and
  `events_ring_bytes` is large enough for the largest valid event/1 record.
- **Store startup limit (M3 B4).** The probe opens the store before `sampler::spawn` and before
  recording events. A durable-directory failure (including a full disk or directory fsync
  error), a symlinked root, or a tier directory over its entry bound stops startup with exit 2;
  no samples or events have been recorded. `RestartPreventExitStatus=2` prevents an automatic
  service restart. A non-tmpfs path, unreadable mount table, or missing mount entry for
  `store.tmpfs_dir` is collapsed to `hostobs-probe: store.tmpfs_dir must be on tmpfs; store.dir is durable storage`,
  without the underlying mount cause. Other store-open errors are printed
  as `hostobs-probe: store: <StoreError>`; that prefix does not identify `store.dir` or
  `store.tmpfs_dir` as a key, although some error variants include a path or segment name.
- The only probe-wide spelling is the one shown above. A per-level form such as
  `[limits.observe] max_rows = 2` is an unknown-field refusal, not a silent override (P-06
  backlog B3).
- Diagnostic output is one stderr line built from the TOML span's `line:column` and short
  message; the multi-line `Display` rendering is never used. Valid TOML spellings such as
  `+100`, `1_000`, `1_024` and a trailing array comma are accepted when their semantic values
  are in range.
- Every other bound stays at its compiled default (WIRE §5.1 as amended by P-06) and is announced
  in `hello.limits`. A package that needs a key adds it, required from then on.
- `cgroup_root` is configurable so the probe can watch a subtree, or a fixture tree in a test.
  Start-up refuses a root that is absent, unreadable, not a directory, or not a cgroup2 tree (a
  readable directory with no usable `cgroup.controllers`: missing, larger than the 4 KiB
  read bound, or a body that is not a space-separated lower-case controller list — the marker is
  judged by its shape, and an empty list stays legal for a namespace root) with exit 2 and one
  stderr line naming
  the configured path (HOB-78, D-P5-1): such a root yields zero rows on every tick, and the
  `probe.*` metrics that would say so live on the root row, which is then absent. A fixture
  tree in a test carries `cgroup.controllers` too. The check is at start-up only: a root that
  disappears while the probe runs is not a start-up condition.
  A symbolic link is judged by the tree it names, not by being a link: the marker read follows
  it, so a link to a cgroup2 tree is accepted, a link to a plain directory is refused for the
  missing marker, and a trailing slash changes nothing.
  `/proc` is fixed. It is the sampler's root and nothing else: `resource-limits` reads systemd's
  absolute `ControlGroup` paths below `/sys/fs/cgroup` and never below this key (WIRE §4.13).

**Alternative: a full `[limits.<level>]` table mirroring `Limits`.** Lost: 69 keys (23 per level,
three levels) that nobody changes in the slice, and P-06 is moving the unified ones to probe-wide
keys, so the shape would change twice.

## (h) Test harness: no spawning, no check-lints spawn allowance

`Command::new` stays banned outside `crates/act` and `crates/store/src/fsio.rs`.

- **Rust tests run the driver in-process.**
  `driver::run` is a binary-crate function, driven in tests by `FixedBackend` (§(b) seam). A test
  binds a `UnixListener` on a Linux
  **abstract** address
  (`SocketAddrExt::from_abstract_name`, `UnixListener::bind_addr`, a name unique per test and pid):
  no file is created, and the lane's private network namespace scopes the name. The test runs the
  loop on a thread and connects with `UnixStream::connect_addr`. That covers the real accept,
  `SO_PEERCRED`'s uid reaching the per-uid cap (the pid value has no client-visible effect),
  the poll loop, partial writes and EOF.
- **`kernel::activation`:** unit tests inside `activation.rs` test `parse` purely and call the
  private `adopt_raw` directly on fds whose ownership the test released with `into_raw_fd`: a
  listening abstract socket is adopted, and a connected `UnixStream::pair()` end, a `UnixDatagram`
  and a read-only file are refused. The read-only-file case closes its fd after the refusal: it
  passes the `as_raw_fd()` of a `File` the test keeps owning (`adopt_raw` refuses a non-socket
  before `from_raw_fd`), and dropping that `File` closes it. A second `take` call is refused.
- **The one Python run over a real socket** is `python/tests/test_probe_socket.py`. It binds an
  abstract listener (falling back to a temporary socket file only if the client cannot connect
  to an abstract name) and spawns the built probe with that listener as fd 3, through
  `sh -c 'exec 3<&"$2" && LISTEN_PID=$$ exec "$0" --config "$1"' <probe> <config> <fd>`
  (`pass_fds`, env `LISTEN_FDS=1`, `LISTEN_FDNAMES=observe`). Its config points `cgroup_root` at a
  committed kernel fixture tree. If `HOSTOBS_PROBE_BIN` is unset or not executable the test
  **fails**, naming the variable and the `conformance` lane; it never skips. That lane builds
  the probe (`tools/cargo-offline.sh build -p hostobs-probe --locked --offline`), reads
  `target_directory` from the same wrapper's offline locked `cargo metadata`, exports
  `HOSTOBS_PROBE_BIN`, and refuses loudly if that executable is absent before the existing
  Python suite. The test sends
  signals, so it runs only inside `tools/dev` or a lane container with a private PID namespace.
- **The check-lints contract (P-09, extended by M3 B1 and HOB-92)** audits the `unsafe` sites instead of permitting a spawn:
  exactly two lint overrides naming `unsafe_code` may occur in the workspace outside
  `crates/act` — one in `crates/kernel/src/activation.rs`, one in
  `bins/probe/src/driver.rs`; each boundary holds exactly two unsafe expressions; the probe
  package denies `unsafe_code` crate-wide; `crates/kernel/src/lib.rs` must contain
  `#![deny(unsafe_code)]`; and `tools/check-lints-mutation.py` pins list-form `allow`,
  `expect`, whitespace variants, crate-level `warn`, a bare unsafe expression in a kernel
  integration test, a second allowance in `activation.rs`, and an unlisted third unsafe
  expression in `activation.rs`.

**Alternative: allow `Command::new` in `bins/probe/tests/` and spawn the binary with `LISTEN_FDS`.**
Lost: it widens the spawn lint to a directory. Setting `LISTEN_PID` after the fork also needs
`CommandExt::pre_exec`, which is `unsafe` in a test crate. The in-process loop is the same code
`main` runs.

## (i) The hub text

The hub module doc (then `crates/proto/src/hub.rs`, now `crates/serve/src/hub.rs`) said "P5b
wraps one `SendHub` in one mutex". That is wrong: the server loop thread owns the one `SendHub`
inside `Server`, with no lock (§(a)). WIRE §5.3 already states that no mutex is needed (design
R27); only the hub.rs module doc was stale, and this package fixes it.

## Rules for P-09 (driver)

1. Files: `bins/probe/src/{driver,config}.rs`, `main.rs`, the `Turn` hunk of
   `crates/serve/src/backend.rs` and
   `crates/kernel/src/activation.rs`. `driver` and `config` are modules of the binary crate,
   declared by `main.rs`; `lib.rs` belongs to P-10. Their in-process tests are unit tests in
   those files. Before the wiring commit the two `mod` declarations carry
   `#[cfg_attr(not(test), allow(dead_code))]`; the wiring commit removes both attributes and
   leaves no `allow(dead_code)` in `bins/probe`. Each new `src` file is added to `assay.toml`
   `targets`.
2. `main` order: parse the arguments; `kernel::activation::take` (§(e) 1-2, reading the
   environment); read and parse the config; map names to levels; read `boot_id` once and
   compute `epoch`; build the identity; create the eventfd and `Arc<Published>`;
   `sampler::spawn`; `ProbeBackend::new`; `Server::new`; `driver::run`. Exit 2 on any start-up
   refusal, 1 when the loop returns on the stop flag or fails. The driver and its tests need
   only `Turn` (§(b) seam); the `main.rs` wiring to `sampler`/`ProbeBackend` is P-09's **last
   commit, after P-10 merged**.
3. The poll set: the eventfd (`POLLIN`), each listener (`POLLIN`) and each connection (`POLLIN`
   until its read returned 0, `POLLOUT` only while the hub queues output for it). The timeout is
   `TURN_MS = 100`. `EINTR` counts as a turn with no events. `now_ns` is
   `kernel::clock::SystemClock::mono_ns()`, read once per turn through the `now_ns` callback:
   the same absolute `CLOCK_MONOTONIC` the sampler stamps with.
4. **One turn, in this order, each step bounded:**
   1. check the stop flag;
   2. `begin_turn(now)`, and `on_tick(now)` once if the `seq` is new;
   3. accept up to 8 per readable listener;
   4. one read of at most 64 KiB per readable connection (design R20's read size), then
      `on_bytes`, or `on_eof` on 0;
   5. `Server::poll(now)`;
   6. writes in `ConnId` order: `output` → `write_vectored` of the two slices → `wrote`, until
      `WouldBlock`, an empty queue or 256 KiB written to that connection this turn (the budget is
      per connection).
5. On accept, set the stream non-blocking and read raw `SO_PEERCRED` into
   `Peer{uid,pid,comm,cgroup}`. A syscall failure, truncated credential or negative pid passes
   `None`, which `Server::accept` refuses uncounted. Pid 0 gives `pid: None` and remains accepted;
   unreadable or invalid process labels give `comm: None` or `cgroup: None`. `Refused` drops the
   stream.
   An accept error other than `WouldBlock`, `EINTR` or `ECONNABORTED` (for example `EMFILE`)
   stops polling that listener for one turn, so the level-triggered loop cannot spin.
6. **Close ownership:** the driver keeps one `UnixStream` per `ConnId` and drops it exactly when
   it calls `Server::finish(id)`, or when the id comes back from a sweep or `is_closed` for an
   unknown id; never earlier. A closed connection gets `take_final`, one non-blocking write (a
   short write is abandoned), then `finish`. Any other read or write error is `finish` (Rust
   ignores `SIGPIPE`, so a gone peer is `EPIPE`). A connection still open after a turn whose poll
   reported `POLLHUP` or `POLLERR` is `finish`ed.
7. Never bind, install a signal *handler*, use `SO_PEERPIDFD` or spawn a process. The loop's own
   `signalfd` is the sanctioned alternative to a handler (§(f)): it delivers the signal into the
   poll loop instead of running code in signal context. The P-11 systemd units set
   `RestartPreventExitStatus=2`, so `Restart=` does not retry a start-up refusal; socket
   activation can start it again until the start limit.
8. Tests (§(h)): hello, `current`, `subscribe` over a real socket on `FixedBackend` (`Turn` via its
   `seq` field);
   a slow reader (the hub sheds, others are served); EOF; refused unknown and missing fd names;
   the stop path's `closing shutting-down`; and the one Python run.

## Rules for P-10 (sampler and `ProbeBackend`)

1. Files: `bins/probe/src/sampler.rs` (thread, schedule, `Published`, `sampler::spawn`),
   `bins/probe/src/live.rs` (`ProbeBackend` and its inherent `begin_turn`) and
   `crates/kernel/src/clock.rs`; interfaces exactly as in the §(b) seam. P-09 alone supplies
   the `Turn` trait and `FixedBackend` implementation, and its wiring commit adds
   `impl Turn for ProbeBackend`. The work is a `Sampler::tick(&mut self) -> Tick` step, tested
   with `ManualClock` and the committed fixture trees. The thread loop is a thin wrapper
   around it.
2. **Deadline schedule:** `next += tick_ms` and sleep until `next`. When behind, skip to now and
   count the skipped deadlines. `seq` counts published ticks.
3. **Clocks:** P-10 adds `boot_ns()` to `kernel::Clock` and a boot field to `ManualClock`;
   `SystemClock` reads absolute `CLOCK_MONOTONIC` and `CLOCK_BOOTTIME` through `rustix::time`
   (so the `time` feature belongs to `kernel`), and the kernel crate-doc bullet on clocks changes
   with it. Each tick stamps `mono_*_ns` from `mono_ns()`, `boot_ns` from `boot_ns()` (both
   absolute, so a consumer can correlate them with its own clock) and `real_ns` from the wall
   clock. The epoch `main` passes in is `boot_ns()` at process start. That keeps WIRE §6.4's
   "greater than every earlier epoch of this boot" with no persisted file.
4. **Publish order:** build the whole immutable `Tick`, `Published::store` it (`mem::replace`
   under the lock, the old `Arc` dropped outside), then write the wake eventfd. The sampler has no other channel to the
   server and never waits for it.
5. Read only cgroupfs under `cgroup_root` and host-wide `/proc` files, bounded by
   `kernel::Bounds::POLICY`. Read no `/proc/<pid>/*` and no cmdline. Identity comes from
   `IncarnationRegistry` (P-07). A failed read is a missing value with its quality code, never a
   zero, and a walk cut by a bound is a quality state, never a silent cut. The P-10-refined row
   model (WIRE D-W55) publishes one root row and one row per incarnation, with host and daemon
   metrics on the root row only and dense quality-bearing cgroup columns. The walk
   publishes at most `max_rows + 1` rows so a later `current {"all": true}` can make its
   truthful bounded refusal; every omitted cgroup or refused directory listing is counted by
   the root row's `probe.cgroups_skipped` gauge. `probe.ticks_skipped` is the root row's
   counter for missed sampler deadlines.
6. `ProbeBackend::new(identity, Arc<Published>, Store, Annotator, append_clock)` holds the turn's
   `Arc<Tick>`, `now_ns` and the annotation append state. Its
   inherent `begin_turn(&mut self, now_ns) -> bool` calls `Published::load` (the server thread's
   only lock, §(b) 2), sets `now_ns`, and is `true` when the loaded `seq` is newer than the
   previous turn's. P-09's `Turn` impl delegates to it.
   - `current`, `status` and `identity` follow §(b).
   - A selection that resolves to zero rows is successful with zero rows; only seq 0, before
     any sampler publication, is `unavailable`.
   - `status.tick` has `seq`, `last_mono_ns` and `scan_ms`; there is no `stalled` field.
   - `status.tiers` is empty until the store runs.
7. The sampler thread holds the stop drop guard (§(f)). Its body must not hold the `Published`
   lock across anything that can panic.

## Request to T2 (image crate cache), forwarded verbatim

> **hostobs (P-hostobs-08) asks T2:** please add the crate `rustix` to the offline crate cache of
> the `tester-unified-rust` and `tester-unified-rust-dev` images. The version is the one P-08
> records: the newest rustix release that is at least 14 days past its crates.io release on the
> day P-08 resolves it. Include every crate `cargo fetch --locked` then lists for it from
> `hostobs/Cargo.lock` (on Linux, `bitflags` 2.x and `linux-raw-sys`, plus whatever
> target-specific entries the lock records), so that `--offline --locked` builds resolve. hostobs
> uses it with `default-features = false` and only the features `std`, `event` (`poll`,
> `eventfd`), `net` (`SO_PEERCRED`, because std's `UnixStream::peer_cred` is unstable, and
> socket-type checks on systemd-passed fds) and `time` (absolute `CLOCK_MONOTONIC` and
> `CLOCK_BOOTTIME`). Why rustix: std lacks these calls, rustix wraps them in a safe API, its
> licence (`Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT`) is inside hostobs `deny.toml`,
> and it builds no `libc` on Linux. With it, the probe needs exactly one `unsafe` line,
> adopting a `LISTEN_FDS` descriptor. The offline cache lacks rustix, so hostobs cannot resolve
> the lock itself. P-08 writes the manifest entries offline (`[workspace.dependencies] rustix =
> { version = "<ver>", default-features = false, features = [...] }` plus
> `rustix.workspace = true` in `crates/kernel` and `bins/probe`) and hands them to T2. T2's
> networked step runs `cargo update -p rustix --precise <ver>` once and hands back the
> `Cargo.lock` diff. Each new transitive crate takes the newest release that is at least 14 days
> old (`--precise` where needed). P-08 commits exactly that diff. Expect also libc, errno and windows-sys
> (with windows-link/windows-targets depending on the version) in the lock: not built on Linux,
> but they must be in the cache (verify-crate-cache matches the lock exactly; deny.toml has no
> targets filter). All are MIT OR Apache-2.0. The images get a new registry-set identity, and
> P-08 moves `hostobs/run-gate.toml` and `hostobs/tools/dev` to the new tag. Design:
> `hostobs/docs/PROBE-PROCESS.md` §(d).
