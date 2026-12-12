# Observed overhead: the probe's own CPU cost (HOB-99)

This is the recipe for the one number that bounds the probe's interference with the host it
observes: how much CPU the probe itself spends per one-second tick, on a native kernel with a
**release** build. The tool is [`tools/hob99-overhead.py`](../tools/hob99-overhead.py); the
controller records the measured evidence beside this document, and the tool itself hard-codes
no number.

## What is measured, and in what scope

| fact | value |
|---|---|
| **window** | `--ticks` (default 60) tick **intervals** at `tick_ms = 1000`, so 60 s of wall time. The tool subscribes for `--ticks + 1` observe blocks so that the first-to-last block window spans exactly `--ticks` intervals; `HOB99_SCOPE` prints the block count and the seq span it actually saw. |
| **block scope** | `HOB99_ENTITY_CPU_USEC`: the probe-reported `cpu.usage_usec` delta of the sampled entity `/`. In a container that entity is the **container's cgroup**, which holds the probe, the two clients **and** this tool's own process, so this figure is not the probe's cost. `HOB99_SCOPE` prints `entities=` as the count of entities with an `ok cpu.usage_usec` at **both** boundaries, and `block-contents=not-enumerated`: the tool enumerates nothing inside the block. |
| **process scope** | `HOB99_PROBE_PROC_CPU_USEC`: the probe process's own `/proc/<pid>/stat` fields 14 (`utime`) and 15 (`stime`) delta, converted at `SC_CLK_TCK`. This is the HOB-99 figure. `HOB99_PROBE_CPU_PER_TICK_US` is that delta over the measured interval count (floored). The scope carries the raw clock ticks and rate (`proc_utime_stime=`, `proc_hz=`). |
| **probe identity** | `HOB99_PROBE_PATH` and `HOB99_PROBE_SHA256`: the probe file and the SHA-256 of its bytes, read before the spawn. The block does **not** record the build profile; the recipe command's `--release` does. |
| **cadence** | `HOB99_TICK_MS` is read from the observe `hello` line, not assumed. |
| **scan cost** | `HOB99_SCAN_MS`: `status.tick.scan_ms` from one `status` request. It is in the `status` verb's reply only, not in the tick stream. The request is sent immediately after the last observe block, before the operator watch, and `HOB99_STATUS_SEQ` (the reply's own `tick.seq`) must be inside `first_seq..last_seq`; the tool refuses a reply from another tick rather than printing a figure it cannot tie to the window. |
| **sanity** | `HOB99_TICKS_SKIPPED_VALUES`: the distinct `probe.ticks_skipped` values seen; a run whose probe skipped a deadline is refused rather than reported. |
| **environment** | `HOB99_KERNEL` (the running kernel's release) and `HOB99_CPU_MODEL` (`/proc/cpuinfo`). A figure is only comparable within the same command, kernel, build profile, tick cadence, selection and store configuration. |

The stream rules are `tools/live-demo.py`'s own `assess()` (imported, not copied): consecutive
sequences, constant per-tick row counts, the eight-quality vocabulary, `<not-measured>` under every
non-`ok` code, a real `cpu.usage_usec` change, watch exits 0 and a probe that exits 0 on
`SIGTERM`.

## The two measured facts this recipe has to carry

**1. The target must be the container's own cgroup-namespace root, not a bind of the host tree.**
Inside a container with a private cgroup namespace, `/proc/self/cgroup` says `0::/` and
`/sys/fs/cgroup` is that container's own cgroup. The probe then resolves one entity (`/`),
every tick has the same row count, and the verdict is `PASS`. Binding the host's `/sys/fs/cgroup`
instead gives a busy target, and `assess()` correctly fails it:

```
FAIL tick seq=16 has 276 rows where the first tick has 273; a cgroup created or
removed during the run changes the row count, so repeat the run on a quiet target
```

That failure is not a tool defect and must not be "fixed" by loosening the row-count rule: on a
real host the honest target for a probe-alone figure is an **own cgroup** (for example a
systemd transient unit), which is still open work (see `KNOWN_ISSUES_TODO_BACKLOG.md` HOB-99).
The tool therefore refuses before spawning anything when `/proc/self/cgroup` is not `0::/`
(exit 2, no measurement started). That is the only signal available from inside a container: it
cannot see a private namespace whose `/sys/fs/cgroup` (or a `--cgroup-root` override) was
bind-mounted from the host, so such a bind is not certified by the check — the constant-row-count
rule in `assess()` is then the witness, and a quiet host tree could still pass it. Use the
default mount inside the container and read `HOB99_SCOPE`'s `entities=` beside the numbers.

**2. In a container, entity `/` is not the probe.** It is the container's cgroup and holds the
probe, the two `watch` processes, the status client **and** the harness process that reads
`/proc`, so `cpu.usage_usec` there is the whole container's cost, not the probe's. Bounding the
probe's own interference therefore needs the probe's **process** cost, which no shipped verb
reports. The tool reads `/proc/<pid>/stat` when the first and the
last tick block are delivered to the reader (one delivery latency after the probe sampled them),
so both deltas cover the same boundaries to within that latency. **Which pid is the probe is
confirmed by bounded observation, not by one instantaneous read.** `tools/live-demo.py`'s spawner
is `sh`, and the `exec` that becomes the probe happens after `Popen` returns, so the spawner pid
may name `sh` for a moment and a shell
may not replace itself in place at all. The tool polls `<proc-root>/<spawner>/cmdline` for
`PROBE_PID_CONFIRM_MS` (2000) in 50 ms steps (`pid-shape=exec-in-place`), and if that window ends
without a match it walks the spawner's `task/<tid>/children` to depth 4 and takes the descendant
whose `argv[0]` resolves to the `--probe` path (`pid-shape=child-of-spawner`; the probe's own
cmdline does not carry `--probe`). The scope prints the **first** `argv[0]` it read
(`observed_argv0=`, shell-quoted, or `<empty>`/`<unread>`) and the attempt count, and one re-read
after the scan closes an
`exec` that lands between the last poll and the scan. Only then does it sample
that pid at both tick boundaries. When neither shape is found it exits 2 naming **both** facts
(the argv[0] it read and the descendant scan's result) instead of measuring an unconfirmed pid.
`--proc-root` overrides `/proc` (the tests drive the resolver and `main()` through a fixture tree).

`HOB99_SCOPE` also prints `entities=`, the count of entities with an `ok cpu.usage_usec` at both
the first and the last boundary. The figure is still taken over `entity=/` alone, which in a
container is that container's cgroup, so a one-entity window measures the container cgroup's
whole cost, not the probe's; the walk over that one entity is only part of it. The scope
also prints `sampled-cgroup=` (the `0::` membership path the tool actually read) and
`block-contents=not-enumerated`: the tool does not claim what else shares that cgroup, and the
quiet-tree check cannot detect a host-tree bind, so read those tokens beside the number.

## Recipe

Run it in the Rust gate/dev image (`tester-unified-rust:rs-20261124b`), where the container has
its own cgroup namespace. Everything below is offline and locked, and `.cargo/config.toml` pins
`target-dir`, so the release binaries have fixed paths:

```sh
cd hostobs
tools/cargo-offline.sh build --release --locked --offline -p hostobs-probe
tools/cargo-offline.sh build --release --locked --offline -p hostobs-client --example watch
python3 -I tools/hob99-overhead.py \
  --probe /home/gate/.cache/hostobs-target/release/hostobs-probe \
  --watch /home/gate/.cache/hostobs-target/release/examples/watch \
  --ticks 60 \
  --out /tmp/hob99-overhead.txt
```

Two container facts this recipe depends on: the image puts `cargo` on `PATH` only in a
**non-login** shell (`bash -lc` drops `/usr/local/cargo/bin`, so a wrapper must use `bash -c`), and
`hostobs/.cargo/config.toml` must travel with the tree you build -- it is what makes `target-dir`
the pinned path above. A subtree copied without it builds to a local `target/` and the `--probe`
path above then names nothing.

The stdout is the block; the full transcript (hello, both watch sections, the `/proc` samples,
the status reply and the probe's exit) goes to `--out` and its path is announced on stderr. The
command above is the build-profile record: the block names the probe and its SHA-256, but not
`--release`, so keep the command with the figure. On
a checkout whose target directory is not the pinned one, derive it exactly as
[`LIVE-DEMO.md`](LIVE-DEMO.md#part-a-run-in-the-capped-dev-container) does with
`tools/cargo-offline.sh metadata`.

Exit codes: `0` the block is a measurement and the verdict is `PASS`; `1` the verdict is `FAIL`,
and the stdout is the single refusal line (or the block passed but `--out` could not be written,
which is also announced on stderr); `2` nothing was measured (not a dev/lane container, not the
container's own cgroup root, bad arguments, a probe binary that cannot be read, a spawner whose
pid shape was never confirmed as the probe, or any exception before a block is printed -- that
path prints one line naming the exception and never a traceback).

## Reading the block

```
HOB99_KERNEL=7.3.4+deb13-amd64
HOB99_CPU_MODEL=...
HOB99_PROBE_PATH=/home/gate/.cache/hostobs-target/release/hostobs-probe
HOB99_PROBE_SHA256=...
HOB99_TICK_MS=1000
HOB99_TICKS=60
HOB99_WALL_S=60.0...
HOB99_ENTITY_CPU_USEC=...
HOB99_PROBE_PROC_CPU_USEC=...
HOB99_PROBE_CPU_PER_TICK_US=...
HOB99_SCAN_MS=...
HOB99_STATUS_SEQ=...
HOB99_TICKS_SKIPPED_VALUES=[0]
HOB99_SCOPE=entity=/ entities=1 sampled-cgroup=/ block-contents=not-enumerated process=probe(pid=...) pid-shape=... spawner=... observed_argv0=... attempts=... cpu.usage_usec=... proc_utime_stime=... proc_hz=100 status_seq=... observe_blocks=... seq=... intervals=... cgroup_samples=first-and-last-delivered-tick proc_samples=first-and-last-delivered-tick
HOB99_VERDICT PASS
```

`HOB99_SCOPE` is the line to quote next to the numbers: every fact is one `key=value` token, so
it splits unambiguously (`awk`, `cut`, a shell loop). It names the entity and the count of
entities sampled at both boundaries, the `sampled-cgroup=` membership path the tool read
(`block-contents=not-enumerated`, because it does not check what else shares that cgroup), the
process stat and its pid, the confirmed `pid-shape` with its spawner and the resolver's first
`observed_argv0=` (the read argv, or `<empty>`/`<unread>`, which say which read produced nothing)
and `attempts=`, the `cpu.usage_usec` first/last values with their seqs, the
raw `utime+stime` values and the tick rate, the status reply's `status_seq`, the block and
interval counts, and the sample points. A figure copied without its scope line is a number
without its meaning.

The tool prints **no number it did not read**. A missing `status.tick.scan_ms` or a status
reply from a tick outside the window, a missing `/proc/<pid>/stat` sample or pid, a non-zero
`probe.ticks_skipped`, a status reply that never arrived, a probe that did not exit 0 on
`SIGTERM`, a window in which the process CPU did not increase, and a pid that changes between
the first and the last tick are each a single line
`HOB99_VERDICT FAIL <reason naming the fact>`, with no value lines at all — never a zero and
never a guess. An unconfirmed probe pid is refused before the stream starts (exit 2), naming both
the argv[0] that was read and the descendant scan's result, plus what the cleanup could and
could not prove about a descendant.

## The recorded figures (native, release, container)

The controller's run on **r1002, 2026-12-10**, head `08f0de54f`, `HOB99_VERDICT PASS`, kernel
`7.3.4+deb13-amd64` (native, no TCG), CPU `AMD EPYC 9645 96-Core Processor`, release build,
`tick_ms=1000`, 60 intervals, one entity (`/`, the container cgroup). The block, verbatim:

```
HOB99_KERNEL=7.3.4+deb13-amd64
HOB99_CPU_MODEL=AMD EPYC 9645 96-Core Processor
HOB99_PROBE_PATH=/home/gate/.cache/hostobs-target/release/hostobs-probe
HOB99_PROBE_SHA256=340f88ba1b80eb587e5dd350f411870a21cfe0efae28ec2a243fcd6fa599a4c0
HOB99_TICK_MS=1000
HOB99_TICKS=60
HOB99_WALL_S=60.000
HOB99_ENTITY_CPU_USEC=92135
HOB99_PROBE_PROC_CPU_USEC=80000
HOB99_PROBE_CPU_PER_TICK_US=1333
HOB99_SCAN_MS=0
HOB99_STATUS_SEQ=62
HOB99_TICKS_SKIPPED_VALUES=[0]
HOB99_SCOPE=entity=/ entities=1 sampled-cgroup=/ block-contents=not-enumerated process=probe(pid=363) pid-shape=exec-in-place spawner=363 observed_argv0=/home/gate/.cache/hostobs-target/release/hostobs-probe attempts=1 cpu.usage_usec=52570790@seq2->52662925@seq62 proc_utime_stime=0+0->3+5 proc_hz=100 status_seq=62 observe_blocks=61 seq=2..62 intervals=60 cgroup_samples=first-and-last-delivered-tick proc_samples=first-and-last-delivered-tick
HOB99_VERDICT PASS
```

**The HOB-99 figure is the process one: 80,000 µs of probe CPU over 60 one-second ticks,
`80000 / 60 = 1333` µs per tick — about 1.3 ms, ~0.13 % of one core.** The
`HOB99_ENTITY_CPU_USEC=92135` beside it is the container cgroup's `cpu.usage_usec` delta, which
also counts the two `watch` clients and this tool, and it is **not** the probe's cost.

**The counter's quantum bounds the number; the repetition does not.** `SC_CLK_TCK` is 100 Hz, so
`/proc` resolution is 10 ms: this run's process delta is 8 clock ticks (`0+0 -> 3+5` in the scope),
i.e. *between* 75 and 85 ms of CPU over the window, so the per-tick figure is in
**1250–1417 µs**, not 1333 exactly. Four runs of this recipe have printed 7, 8, 8 and 9 clock
ticks (70,000 / 80,000 / 80,000 / 90,000 µs, per-tick 1166 / 1333 / 1333 / 1500 µs) — all inside
the same 10 ms quantum, so they agree on the order of magnitude and disagree on the digit.
Neither the printed integer nor their agreement is evidence of stability; a finer figure needs
a longer window or a higher tick rate.

For scale, the S1 TCG guest measured **4,940,500 µs** over the same 60-tick window (process
scope): ≈62× the probe's process figure here. That guest figure was a debug build under
emulation, so it is an order-of-magnitude contrast, not a baseline.

**The earlier baseline (a different run, its own scope).** Before the block carried the process
figure, the controller recorded the container-cgroup delta alone: `cpu.usage_usec` first
51,373,727 (seq 2), last 51,470,160 (seq 62), delta **96,433 µs** — entity `/`, i.e. probe + both
clients + the harness, over that run's window. It is not the HOB-99 figure and is not comparable
with the process one; it is kept only as the earlier run's observation.

**The identity facts in the block.** `observed_argv0` carries what the resolver's *first* `/proc`
read produced: the shell-quoted argv when that read named something (`sh` when the race is
caught, the probe path here because the `exec` had already landed), `<empty>` when the `cmdline`
was read during the kernel's own in-exec window, and `<unread>` only when the file could not be
read at all. `attempts=` is the poll count that confirmed the shape, so `attempts=1` means the
first read already named the probe and `attempts=2` means one poll waited out the `sh` window —
both are passes, and the pair is what distinguishes them. `HOB99_STATUS_SEQ` must lie inside
`seq=first..last` (62 here, the last delivered tick); the tool refuses a `status` reply from
outside the measured window rather than quoting a `scan_ms` that belongs to another tick.

**What the block does not record.** It carries the probe path and SHA-256 but not the build
profile: the recipe command's `--release` does. A figure is comparable only with the same command,
kernel, cadence, selection and store configuration. `HOB99_TICKS_SKIPPED_VALUES=[0]` is the
value of the **root rows** (`probe.ticks_skipped` is reported on the root row only,
`sampler.rs:394-407`), so on a multi-entity host `[0]` describes the root rows, not every entity.

**What that figure does not cover.** HOB-99's exit criteria also ask for a host tree with at least
30 cgroups; that needs the probe alone in its **own cgroup** (a systemd transient unit on a host),
which is still open (see `KNOWN_ISSUES_TODO_BACKLOG.md` HOB-99).

These are recorded evidence, not tool constants: re-running the recipe prints its own figures,
and only the order of magnitude is expected to reproduce.

## Why re-measuring matters

- **It bounds the observer's own interference.** Per-tick CPU cost multiplied by the tick rate is
  the share of the host the probe takes to observe it. A host owner budgeting hostobs needs this
  number for the specific command and build profile, kernel, entity count, selection and store
  configuration in use; it is not transferable, so the recipe stays runnable.
- **It is the guard for HOB-108's writer-thread decision.** HOB-108 builds a writer thread only
  when measured seal stalls exceed one tick interval in practice. A measurement that shows the
  probe's own per-tick cost (and `scan_ms`) far below the tick interval is evidence *against*
  adding that thread; a later measurement that shows the cost approaching the interval, or a
  store/seal shape that changes it, is the trigger to reopen the decision. Without a re-runnable
  recipe, that guard is an opinion.

## Related

- [`LIVE-DEMO.md`](LIVE-DEMO.md) — the same activated-probe harness and the PASS rules this
  tool inherits.
- [`PROBE-PROCESS.md`](PROBE-PROCESS.md) §(f) — the stop path (`SIGTERM`, exit 0) the verdict
  asserts.
