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
| **block scope** | `HOB99_PROBE_CGROUP_CPU_USEC`: the probe-reported `cpu.usage_usec` delta of the sampled entity `/`. In a container that entity is the **container's cgroup**, which holds the probe, the two clients **and** this tool's own process, so this figure is not the probe's cost. |
| **process scope** | `HOB99_PROBE_PROC_CPU_USEC`: the probe process's own `/proc/<pid>/stat` fields 14 (`utime`) and 15 (`stime`) delta, converted at `SC_CLK_TCK`. This is the HOB-99 figure. `HOB99_PROBE_CPU_PER_TICK_US` is that delta over the measured interval count (floored). |
| **cadence** | `HOB99_TICK_MS` is read from the observe `hello` line, not assumed. |
| **scan cost** | `HOB99_SCAN_MS`: `status.tick.scan_ms` from one `status` request. It is in the `status` verb's reply only, not in the tick stream. |
| **sanity** | `HOB99_TICKS_SKIPPED_VALUES`: the distinct `probe.ticks_skipped` values seen; a run whose probe skipped a deadline is refused rather than reported. |
| **environment** | `HOB99_KERNEL` (the running kernel's release) and `HOB99_CPU_MODEL` (`/proc/cpuinfo`). A figure is only comparable within the same kernel, build profile, tick cadence, selection and store configuration. |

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
last tick block arrive (the same instant the cgroup value for those blocks was sampled), so both
deltas cover the same window. **Which pid is the probe is confirmed by bounded observation, not
by one instantaneous read.** `tools/live-demo.py`'s spawner is `sh`, and the `exec` that becomes
the probe happens after `Popen` returns, so the spawner pid may name `sh` for a moment and a shell
may not replace itself in place at all. The tool polls `<proc-root>/<spawner>/cmdline` for
`PROBE_PID_CONFIRM_MS` (2000) in 50 ms steps (`pid-shape=exec-in-place`), and if that window ends
without a match it walks the spawner's `task/<tid>/children` to depth 4 and takes the descendant
whose cmdline names the `--probe` path (`pid-shape=child-of-spawner`). Only then does it sample
that pid at both tick boundaries. When neither shape is found it exits 2 naming **both** facts
(the argv[0] it read and the descendant scan's result) instead of measuring an unconfirmed pid.
`--proc-root` overrides `/proc` (the unit test drives the resolver through a fixture tree).

`HOB99_SCOPE` also prints `entities=`, the number of sampled entities: the probe's per-tick cost
includes the cgroup walk, so a figure over one entity (the container root) is the probe's fixed
per-tick cost plus one entity's files, not a host tree's per-cgroup walk cost.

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

The stdout is the block; the full transcript (hello, both watch sections, the `/proc` samples,
the status reply and the probe's exit) goes to `--out` and its path is announced on stderr. On
a checkout whose target directory is not the pinned one, derive it exactly as
[`LIVE-DEMO.md`](LIVE-DEMO.md#part-a-run-in-the-capped-dev-container) does with
`tools/cargo-offline.sh metadata`.

Exit codes: `0` the block is a measurement and the verdict is `PASS`; `1` the verdict is `FAIL`,
and the stdout is the single refusal line (or the block passed but `--out` could not be written,
which is also announced on stderr); `2` nothing was measured (not a dev/lane container,
not the container's own cgroup root, bad arguments, or a spawner whose pid shape was never
confirmed as the probe).

## Reading the block

```
HOB99_KERNEL=7.3.4+deb13-amd64
HOB99_CPU_MODEL=...
HOB99_TICK_MS=1000
HOB99_TICKS=60
HOB99_WALL_S=60.0...
HOB99_PROBE_CGROUP_CPU_USEC=...
HOB99_PROBE_PROC_CPU_USEC=...
HOB99_PROBE_CPU_PER_TICK_US=...
HOB99_SCAN_MS=...
HOB99_TICKS_SKIPPED_VALUES=[0]
HOB99_SCOPE=entity=/ block-cgroup=container(probe+clients+tool) process-cgroup=probe-only(pid=...) pid-shape=... spawner=... entities=...
 ...
HOB99_VERDICT PASS
```

`HOB99_SCOPE` is the line to quote next to the numbers: it names the entity, both scopes, the
confirmed `pid-shape` and its spawner, the number of sampled entities, the
`cpu.usage_usec` first/last values with their seqs, the `utime+stime` first/last values with the
tick rate, the block and interval counts, and the sample points. A figure copied without its
scope line is a number without its meaning.

The tool prints **no number it did not read**. A missing `status.tick.scan_ms`, a missing
`/proc/<pid>/stat` sample or pid, a non-zero `probe.ticks_skipped`, a status reply that never
arrived, a probe that did not exit 0 on `SIGTERM`, a window in which the process CPU did not
increase, and a pid that changes between the first and the last tick are each a single line
`HOB99_VERDICT FAIL <reason naming the fact>`, with no value lines at all — never a zero and
never a guess. An unconfirmed probe pid is refused before the stream starts (exit 2), naming both
the argv[0] that was read and the descendant scan's result.

## The first recorded figures (native, release, container)

Controller run on **r1002, 2026-12-10**, kernel `7.3.4+deb13-amd64` (native, no TCG), release
build, `tick_ms=1000`, 60 intervals, entity `/` (the container cgroup, so the block figure is
probe + clients + harness):

```
cpu.usage_usec   first 51373727 (seq 2)   last 51470160 (seq 62)   delta 96433 usec
```

For scale, the S1 TCG guest measured **4,940,500 µs** over the same 60-tick window: the same
window, about **51×** apart. That is exactly why the emulated guest figure was never HOB-99's
answer, and why the build profile and the execution mode are recorded beside every number.

**What that figure does not cover.** The container root is `entities=1`, so the measured delta
is the probe's fixed per-tick cost plus one entity's cgroup files. HOB-99's exit criteria also
ask for a host tree with at least 30 cgroups; that needs the probe alone in its **own cgroup**
(a systemd transient unit on a host), which is still open (see
`KNOWN_ISSUES_TODO_BACKLOG.md` HOB-99).

These are recorded evidence, not tool constants: re-running the recipe prints its own figures,
and only the order of magnitude is expected to reproduce.

## Why re-measuring matters

- **It bounds the observer's own interference.** Per-tick CPU cost multiplied by the tick rate is
  the share of the host the probe takes to observe it. A host owner budgeting hostobs needs this
  number for the specific kernel, entity count, selection and store configuration in use; it is
  not transferable, so the recipe stays runnable.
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
