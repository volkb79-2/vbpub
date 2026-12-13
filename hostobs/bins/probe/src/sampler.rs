//! The probe's producer: bounded cgroup walking, identity, clocked ticks and publication.

use std::collections::{BTreeMap, BTreeSet};
use std::io;
use std::os::fd::OwnedFd;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use hostobs_kernel::cgroup::{
    self, Absence, CgroupSnapshot, DeviceTopology, FixedTopology, KernelError,
};
use hostobs_kernel::clock::{Clock, SystemClock, Timeline};
use hostobs_kernel::fs::{Fs, FsError, RealFs};
use hostobs_kernel::identity::cgroup_identity;
use hostobs_kernel::procfs::{self, HostSnapshot, Proc, Roots};
use hostobs_kernel::sysfs;
use hostobs_kernel::Bounds;
use hostobs_model::identity::{
    CgroupKey, IdentityError as ModelIdentityError, IncarnationRegistry, DEFAULT_ACTIVE_MAX,
    MAX_LABEL_LEN,
};
use hostobs_model::metric::{sampler_baseline, Metric, MetricError, MetricRegistry};
use hostobs_model::quality::Quality;
use hostobs_model::value::{Sample, Value};
use hostobs_proto::dict::{Entry, MetricFacts, MetricValueType};
use hostobs_proto::frame::{BlockHeaderFacts, Column, Row};
use hostobs_serve::backend::TickData;

const MAX_SLEEP_NS: u64 = 100_000_000;

/// A refusal to start the sampler.
#[derive(Debug)]
pub enum SamplerError {
    /// The compiled metric baseline or one of its required lookups is invalid.
    Metrics(MetricError),
    /// The configured period cannot drive a sampler.
    InvalidTickMs,
    /// The sampler thread could not be created.
    Spawn(io::Error),
}

impl std::fmt::Display for SamplerError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            SamplerError::Metrics(error) => write!(f, "sampler metrics: {error}"),
            SamplerError::InvalidTickMs => f.write_str("sampler tick_ms must be non-zero"),
            SamplerError::Spawn(error) => write!(f, "cannot start sampler thread: {error}"),
        }
    }
}

impl std::error::Error for SamplerError {}

type MetricMapping = (&'static str, &'static str, &'static str);
const METRIC_MAPPINGS: &[MetricMapping] = &[
    ("cgroup.freeze", "cgroup.freeze", "cgroup.freeze"),
    ("cgroup.events", "cgevents.frozen", "cgevents.frozen"),
    ("cgroup.events", "cgevents.populated", "cgevents.populated"),
    ("cpu.max", "limit.cpu.max.quota", "limit.cpu.max.quota"),
    ("cpu.max", "limit.cpu.max.period", "limit.cpu.max.period"),
    ("cpu.stat", "cpu.usage_usec", "cpu.usage_usec"),
    ("cpu.stat", "cpu.user_usec", "cpu.user_usec"),
    ("cpu.stat", "cpu.system_usec", "cpu.system_usec"),
    ("memory.current", "mem.current", "mem.current"),
    ("memory.stat", "mem.stat.anon", "mem.anon"),
    ("memory.stat", "mem.stat.file", "mem.file"),
    (
        "memory.swap.current",
        "mem.swap_current",
        "mem.swap_current",
    ),
    ("pids.current", "pids.current", "pids.current"),
    ("io.stat", "io.rbytes", "io.rbytes"),
    ("io.stat", "io.wbytes", "io.wbytes"),
    ("io.stat", "io.rios", "io.rios"),
    ("io.stat", "io.wios", "io.wios"),
    ("io.stat", "io.dbytes", "io.dbytes"),
    ("io.stat", "io.dios", "io.dios"),
    ("io.stat", "io.cost.usage", "io.cost.usage"),
    ("io.stat", "io.cost.wait", "io.cost.wait"),
    ("io.stat", "io.cost.indelay", "io.cost.indelay"),
    ("io.stat", "io.cost.vrate", "io.cost.vrate"),
    ("memory.events", "memev.oom_kill", "memev.oom_kill"),
    ("memory.events.local", "memevl.oom_kill", "memevl.oom_kill"),
    ("cpu.pressure", "psi.cpu.some.avg10", "psi.cpu.some.avg10"),
    ("cpu.pressure", "psi.cpu.full.avg10", "psi.cpu.full.avg10"),
    ("cpu.pressure", "psi.cpu.some.total", "psi.cpu.some.total"),
    ("cpu.pressure", "psi.cpu.full.total", "psi.cpu.full.total"),
    (
        "memory.pressure",
        "psi.memory.some.avg10",
        "psi.memory.some.avg10",
    ),
    (
        "memory.pressure",
        "psi.memory.full.avg10",
        "psi.memory.full.avg10",
    ),
    (
        "memory.pressure",
        "psi.memory.some.total",
        "psi.memory.some.total",
    ),
    (
        "memory.pressure",
        "psi.memory.full.total",
        "psi.memory.full.total",
    ),
    ("io.pressure", "psi.io.some.avg10", "psi.io.some.avg10"),
    ("io.pressure", "psi.io.full.avg10", "psi.io.full.avg10"),
    ("io.pressure", "psi.io.some.total", "psi.io.some.total"),
    ("io.pressure", "psi.io.full.total", "psi.io.full.total"),
    ("proc.stat", "proc.ctxt", "host.ctxt"),
    ("proc.stat", "proc.processes", "host.forks"),
    ("proc.stat", "proc.procs_running", "host.procs_running"),
    ("proc.stat", "proc.procs_blocked", "host.procs_blocked"),
    ("proc.stat", "cpu.busy_pct", "cpu.busy_pct"),
    ("loadavg", "one", "host.load1"),
    ("loadavg", "five", "host.load5"),
    ("loadavg", "fifteen", "host.load15"),
    ("sysfs.zswap", "enabled", "zswap.enabled"),
    ("sysfs.zswap", "max_pool_percent", "zswap.max_pool_percent"),
    ("sysfs.zswap.debugfs", "pool_total_size", "zswap.pool_bytes"),
    ("sysfs.zswap.debugfs", "stored_pages", "zswap.stored_bytes"),
    ("sysfs.ksm", "run", "ksm.run"),
    ("sysfs.ksm", "pages_sharing", "ksm.pages_sharing"),
    ("daemon", "cgroups_skipped", "probe.cgroups_skipped"),
    ("daemon", "ticks_skipped", "probe.ticks_skipped"),
];

type MetricColumnIndex = BTreeMap<String, usize>;
type EntityIndex = BTreeMap<u64, usize>;
type CgroupKeyIndex = BTreeMap<CgroupKey, usize>;
type LabelIndex = BTreeMap<String, usize>;

/// The fixed facts of one sampler process.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SamplerConfig {
    /// The boot id the process is sampling.
    pub boot_id: [u8; 16],
    /// The process epoch, the boot clock at process start.
    pub epoch: u64,
    /// The nominal period.
    pub tick_ms: u32,
    /// The cgroup tree to walk.
    pub cgroup_root: PathBuf,
    /// The largest number of rows a query may ask for.
    pub max_rows: u32,
}

/// One immutable, published sampler snapshot.
#[derive(Debug)]
pub struct Tick {
    data: TickData,
    scan_ms: u32,
    metric_columns: Arc<MetricColumnIndex>,
    entity_inc: EntityIndex,
    entity_key: CgroupKeyIndex,
    entity_label: LabelIndex,
}

impl Tick {
    /// Build a tick, indexing the metric dictionary entries clients may request. This constructor
    /// has no cgroup key index, so no `cgroup_id` selector can select its rows.
    #[must_use]
    pub fn new(data: TickData, scan_ms: u32) -> Tick {
        let metric_columns = Arc::new(metric_column_index(&data));
        let (entity_inc, entity_label) = entity_index(&data);
        Tick {
            data,
            scan_ms,
            metric_columns,
            entity_inc,
            entity_key: CgroupKeyIndex::new(),
            entity_label,
        }
    }

    fn with_metric_columns(
        data: TickData,
        scan_ms: u32,
        metric_columns: Arc<MetricColumnIndex>,
        entity_key: CgroupKeyIndex,
    ) -> Tick {
        let (entity_inc, entity_label) = entity_index(&data);
        Tick {
            data,
            scan_ms,
            metric_columns,
            entity_inc,
            entity_key,
            entity_label,
        }
    }

    /// The immutable block data.
    #[must_use]
    pub fn data(&self) -> &TickData {
        &self.data
    }

    /// The latest scan's duration.
    #[must_use]
    pub const fn scan_ms(&self) -> u32 {
        self.scan_ms
    }

    /// The tick sequence; zero is the state before the first tick.
    #[must_use]
    pub fn seq(&self) -> u64 {
        self.data.header.seq
    }

    pub(crate) fn metric_column(&self, name: &str) -> Option<(u32, &Column)> {
        let column = self.data.columns.get(*self.metric_columns.get(name)?)?;
        Some((column.metric, column))
    }

    pub(crate) fn row_for_inc(&self, inc: u64) -> Option<usize> {
        self.entity_inc.get(&inc).copied()
    }

    pub(crate) fn row_for_key(&self, key: CgroupKey) -> Option<usize> {
        self.entity_key.get(&key).copied()
    }

    pub(crate) fn row_for_label(&self, label: &str) -> Option<usize> {
        self.entity_label.get(label).copied()
    }
}

fn metric_column_index(data: &TickData) -> MetricColumnIndex {
    data.columns
        .iter()
        .enumerate()
        .filter_map(|(column, value)| {
            let Entry::Metric { name, .. } = data.entries.get(value.metric as usize)? else {
                return None;
            };
            Some((name.clone(), column))
        })
        .collect()
}

fn entity_index(data: &TickData) -> (EntityIndex, LabelIndex) {
    let mut by_inc = EntityIndex::new();
    let mut by_label = LabelIndex::new();
    for (row_index, row) in data.rows.iter().enumerate() {
        let Some(Entry::Entity { inc, label }) = data.entries.get(row.ent as usize) else {
            continue;
        };
        by_inc.entry(*inc).or_insert(row_index);
        by_label.entry(label.clone()).or_insert(row_index);
    }
    (by_inc, by_label)
}

/// The sampler's single-slot publication.
#[derive(Debug)]
pub struct Published {
    current: Mutex<Arc<Tick>>,
    started_mono_ns: u64,
    started_real_ns: i64,
}

impl Published {
    /// The seq-0 state before the first tick.
    #[must_use]
    pub fn new(started_mono_ns: u64, started_real_ns: i64) -> Published {
        Published {
            current: Mutex::new(Arc::new(Tick::new(empty_tick_data(), 0))),
            started_mono_ns,
            started_real_ns,
        }
    }

    /// Replace the published tick; the old `Arc` is dropped after the lock is released.
    pub fn store(&self, tick: Arc<Tick>) {
        let old = {
            let mut guard = lock(&self.current);
            std::mem::replace(&mut *guard, tick)
        };
        drop(old);
    }

    /// Clone the current `Arc` under the lock.
    #[must_use]
    pub fn load(&self) -> Arc<Tick> {
        let guard = lock(&self.current);
        Arc::clone(&guard)
    }

    /// The monotonic process start.
    #[must_use]
    pub const fn started_mono_ns(&self) -> u64 {
        self.started_mono_ns
    }

    /// The wall-clock process start.
    #[must_use]
    pub const fn started_real_ns(&self) -> i64 {
        self.started_real_ns
    }
}

fn lock<T>(value: &Mutex<T>) -> MutexGuard<'_, T> {
    match value.lock() {
        Ok(guard) => guard,
        Err(error) => error.into_inner(),
    }
}

/// A clocked sampler over an injected filesystem and clock.
#[derive(Debug)]
pub struct Sampler<F, C> {
    fs: F,
    clock: C,
    proc_root: Proc,
    sys_root: PathBuf,
    cgroup_root: PathBuf,
    cfg: SamplerConfig,
    registry: IncarnationRegistry,
    metrics: Vec<MetricSpec>,
    positions: BTreeMap<&'static str, usize>,
    metric_columns: Arc<MetricColumnIndex>,
    seq: u64,
    ticks_skipped: u64,
    prev_cpu: Option<CpuTicks>,
    page_bytes: Result<u64, Quality>,
    next_deadline_ns: u64,
}

#[derive(Clone, Copy, Debug)]
struct MetricSpec {
    name: &'static str,
    facts: MetricFacts,
    value_type: MetricValueType,
}

impl<F: Fs, C: Clock> Sampler<F, C> {
    /// Build a sampler from the filesystem, roots, clock, config and registry bound.
    pub fn new(
        fs: F,
        roots: Roots,
        clock: C,
        cfg: SamplerConfig,
        registry_max: usize,
    ) -> Result<Sampler<F, C>, SamplerError> {
        let registry = sampler_baseline().map_err(SamplerError::Metrics)?;
        let metrics = supported_metrics(&registry)?;
        let positions = metrics
            .iter()
            .enumerate()
            .map(|(index, metric)| (metric.name, index))
            .collect();
        let metric_columns = Arc::new(
            metrics
                .iter()
                .enumerate()
                .map(|(column, metric)| (metric.name.to_string(), column))
                .collect(),
        );
        let next_deadline_ns = clock.mono_ns();
        // `AT_PAGESZ` is a fact of the process, not of a tick: read it once here and carry
        // its own code, so a host whose vector cannot be read answers the same state on
        // every tick instead of flickering with a per-tick read.
        let proc_root = Proc::new(roots.proc);
        let page_bytes = procfs::read_page_bytes(&fs, &proc_root, Bounds::POLICY)
            .map_err(|error| error.quality());
        Ok(Sampler {
            fs,
            clock,
            proc_root,
            sys_root: roots.sys,
            cgroup_root: roots.cgroup,
            cfg,
            registry: IncarnationRegistry::with_max(registry_max),
            metrics,
            positions,
            metric_columns,
            seq: 0,
            ticks_skipped: 0,
            prev_cpu: None,
            page_bytes,
            next_deadline_ns,
        })
    }

    /// Run one complete scan and build the next immutable tick.
    pub fn tick(&mut self) -> Tick {
        let now_ns = self.clock.mono_ns();
        let tick_ns = u64::from(self.cfg.tick_ms) * 1_000_000;
        let skipped = advance_deadline(&mut self.next_deadline_ns, now_ns, tick_ns);
        self.ticks_skipped = self.ticks_skipped.saturating_add(skipped);
        self.seq = self.seq.saturating_add(1);
        let mono_start_ns = now_ns;

        let walk = self.walk();
        let host = procfs::read_host(&self.fs, &self.proc_root, Bounds::POLICY);
        let busy = self.cpu_busy(&host);
        let topology = FixedTopology::with_default(DeviceTopology::Unknown);
        let mut all_samples = Vec::with_capacity(walk.rows.len());
        for row in &walk.rows {
            let snapshot = cgroup::read_cgroup(&self.fs, &row.path, Bounds::POLICY, &topology);
            let mut samples = self.absent_samples();
            fill_cgroup(
                &self.fs,
                &self.positions,
                &mut samples,
                &row.path,
                &snapshot,
            );
            if row.label == "/" {
                fill_host(
                    &self.fs,
                    &self.sys_root,
                    &self.positions,
                    &mut samples,
                    &host,
                    busy,
                    self.page_bytes,
                );
                set(
                    &self.positions,
                    &mut samples,
                    "probe.cgroups_skipped",
                    measured(Value::U64(walk.skipped)),
                );
                set(
                    &self.positions,
                    &mut samples,
                    "probe.ticks_skipped",
                    measured(Value::U64(self.ticks_skipped)),
                );
            }
            all_samples.push(samples);
        }
        // The walk's own bounds (HOB-74): a tick that visited or stacked more than the row
        // cap is a defect, never a partly published tick.
        debug_assert!(walk.visits <= row_cap(self.cfg.max_rows));
        debug_assert!(walk.stack_high_water <= row_cap(self.cfg.max_rows));

        let mono_end_ns = self.clock.mono_ns();
        let scan_ms = u32::try_from(mono_end_ns.saturating_sub(mono_start_ns) / 1_000_000)
            .unwrap_or(u32::MAX);
        let boot_ns = self.clock.boot_ns();
        let real_ns = self.clock.wall_ns();
        let times = ScanTimes {
            mono_start_ns,
            mono_end_ns,
            boot_ns,
            real_ns,
        };
        let data = build_tick_data(
            &self.cfg,
            self.seq,
            times,
            &walk.rows,
            &self.metrics,
            &all_samples,
        );
        let entity_key = cgroup_key_index(&walk.rows);
        Tick::with_metric_columns(data, scan_ms, Arc::clone(&self.metric_columns), entity_key)
    }

    /// `cpu.busy_pct` over the sampler's own two readings of `/proc/stat`.
    ///
    /// The interval is the sampler's tick period, widened by any skipped deadline: the delta
    /// is between the previous tick's aggregate ticks and this one's, and a host with no
    /// skipped tick is measured over exactly one period. The states a cell can take, enumerated
    /// because a consumer must be able to tell them apart:
    ///
    /// - `ok`: `delta_busy / delta_total * 100` over that interval;
    /// - `absent`: the first tick has no previous reading, so there is no interval yet, and
    ///   a `/proc/stat` with no aggregate `cpu` row at all (only per-CPU rows) has none of
    ///   the aggregate keys the percentage divides;
    /// - `unsupported`: a known tick column the file does not list (an older kernel writes
    ///   fewer than ten columns, and the parser records the missing ones as unsupported);
    /// - `unreadable`: `/proc/stat` or one of the CPU tick fields did not parse;
    /// - `reset`: **any** of the eight tick fields decreased between the two readings, so the
    ///   interval is not a measurement and there is no non-negative delta to divide. This is
    ///   per component, not on the sums: `iowait` is documented as non-monotonic and `nice`
    ///   moves when a task is reniced, so one field can fall while the sums grow, and a sum
    ///   comparison would publish a percentage the interval never had;
    /// - `not-sampled`: no tick advanced between the two readings, so `0/0` has no rate.
    ///
    /// Because every field is monotonic when the cell is `ok`, `delta_busy <= delta_total`
    /// holds and a published percentage is never above 100 (WIRE §4.7).
    fn cpu_busy(&mut self, host: &HostSnapshot) -> Sample {
        let current = match &host.stat {
            Ok(readings) => match cpu_ticks(readings) {
                Ok(totals) => totals,
                Err(quality) => return missing(quality),
            },
            Err(error) => return missing(error.quality()),
        };
        let previous = self.prev_cpu.replace(current);
        let Some(previous) = previous else {
            // The first tick is a baseline, not a measurement: there is no interval to divide
            // by, and a zero here would be an invented reading.
            return missing(Quality::Absent);
        };
        if !previous.is_monotonic_to(current) {
            return missing(Quality::Reset);
        }
        let total = current.total() - previous.total();
        if total == 0 {
            return missing(Quality::NotSampled);
        }
        let busy = current.busy() - previous.busy();
        Sample::measured(Value::F64(100.0 * busy as f64 / total as f64))
    }

    fn absent_samples(&self) -> Vec<Sample> {
        self.metrics
            .iter()
            .map(|_| missing(Quality::Absent))
            .collect()
    }

    /// Walk the cgroup tree, bounded by the row cap (HOB-74).
    ///
    /// The row cap is `max_rows + 1`: one more than the largest number of rows a query
    /// may ask for, because the dictionary-bearing refusal path asks the walk for exactly
    /// that many rows. The walk's own bound is the same number:
    ///
    /// - it visits at most `cap` cgroups (`visits <= cap`);
    /// - it keeps at most `cap` cgroup candidates on the stack
    ///   (`rows.len() + stack.len() <= cap`, because a slot is only spent when the
    ///   cgroup in it can become one row);
    /// - it therefore lists at most `cap` directories of at most
    ///   `Bounds::POLICY.max_entries` entries each, so a hostile tree cannot make the
    ///   walk allocate or read beyond `cap × max_entries` names. That is arithmetic, not
    ///   a timing claim: no test here asserts wall time.
    ///
    /// A cgroup past the cap is never expanded. Every directory the walk saw but did not
    /// push (`skipped`) is counted once, and so is every cgroup popped after the visit
    /// bound was spent; a subtree below a cgroup the walk never listed is not counted,
    /// which is why `probe.cgroups_skipped` is a lower bound ("at least N"), as WIRE §4.7
    /// says. A label past `MAX_LABEL_LEN` is not expanded either: every descendant's label
    /// is only longer, so the subtree cannot be published.
    fn walk(&mut self) -> WalkReport {
        self.registry.begin_round();
        let cap = row_cap(self.cfg.max_rows);
        let mut stack = vec![(self.cgroup_root.clone(), "/".to_string())];
        let mut report = WalkReport::default();
        let mut seen = BTreeSet::new();

        while let Some((path, label)) = stack.pop() {
            report.stack_high_water = report.stack_high_water.max(stack.len());
            if report.visits >= cap {
                // Past the visit bound: counted, never expanded. Its own children are not
                // listed, so the counter only promises a lower bound.
                report.skipped = report.skipped.saturating_add(1);
                continue;
            }
            report.visits = report.visits.saturating_add(1);
            let publishable = report.rows.len() < cap && label.len() <= MAX_LABEL_LEN;
            let identity = if publishable {
                cgroup_identity(&self.fs, &path).ok().and_then(|identity| {
                    CgroupKey::new(identity.device(), identity.inode())
                        .ok()
                        .map(|key| (identity, key))
                })
            } else {
                None
            };
            let mut published = false;
            if publishable {
                match identity {
                    Some((_, key)) => match self.registry.observe(key, Some(&label)) {
                        Ok(inc) if seen.insert(inc) => {
                            report.rows.push(WalkedRow {
                                path: path.clone(),
                                label: label.clone(),
                                inc: inc.raw(),
                                key,
                            });
                            published = true;
                        }
                        Ok(_) => report.skipped = report.skipped.saturating_add(1),
                        Err(ModelIdentityError::RegistryFull { .. }) => {
                            report.skipped = report.skipped.saturating_add(1);
                        }
                        Err(_) => report.skipped = report.skipped.saturating_add(1),
                    },
                    None => report.skipped = report.skipped.saturating_add(1),
                }
            } else {
                report.skipped = report.skipped.saturating_add(1);
            }
            if !publishable {
                // A row at the cap and a label past its bound both stop the descent here:
                // nothing below either one can be published this tick.
                continue;
            }

            let children = match self.fs.list(&path, Bounds::POLICY.max_entries) {
                Ok(children) => children,
                Err(FsError::NotFound) if published => continue,
                Err(_) => {
                    report.skipped = report.skipped.saturating_add(1);
                    continue;
                }
            };
            let mut directories: Vec<_> = children
                .into_iter()
                .filter(|entry| entry.is_dir())
                .collect();
            directories.sort_by(|left, right| left.name.as_bytes().cmp(right.name.as_bytes()));
            let room = cap.saturating_sub(report.rows.len() + stack.len());
            if directories.len() > room {
                // Every cgroup not pushed is left out of this tick. Its subtree is not
                // listed, so this counts the frontier only: the counter is a lower bound.
                let left_out = directories.len() - room;
                report.skipped = report
                    .skipped
                    .saturating_add(u64::try_from(left_out).unwrap_or(u64::MAX));
                directories.truncate(room);
            }
            for entry in directories.into_iter().rev() {
                let mut child_label = String::from(&label);
                if child_label != "/" {
                    child_label.push('/');
                }
                child_label.push_str(&entry.name);
                stack.push((path.join(entry.name), child_label));
            }
            report.stack_high_water = report.stack_high_water.max(stack.len());
        }
        self.registry.end_round();
        report
    }

    fn sleep_until_deadline(&self, stop: &AtomicBool) {
        while !stop.load(Ordering::Acquire) {
            let now = self.clock.mono_ns();
            if now >= self.next_deadline_ns {
                return;
            }
            let wait = self.next_deadline_ns.saturating_sub(now).min(MAX_SLEEP_NS);
            thread::sleep(Duration::from_nanos(wait));
        }
    }
}

#[derive(Debug, Default)]
struct WalkReport {
    rows: Vec<WalkedRow>,
    skipped: u64,
    visits: usize,
    stack_high_water: usize,
}

/// The row cap a tick publishes: `max_rows + 1` rows.
///
/// One more than the largest number of rows a query may ask for, because the
/// dictionary-bearing refusal path asks the walk for exactly that many (`current`'s
/// `max_rows + 1` rule, WIRE §4.6). The walk's visit and stack bounds both come from it.
fn row_cap(max_rows: u32) -> usize {
    usize::try_from(max_rows)
        .unwrap_or(usize::MAX)
        .saturating_add(1)
}

#[derive(Debug)]
struct WalkedRow {
    path: PathBuf,
    label: String,
    inc: u64,
    key: CgroupKey,
}

fn cgroup_key_index(rows: &[WalkedRow]) -> CgroupKeyIndex {
    let mut index = CgroupKeyIndex::new();
    for (row, walked) in rows.iter().enumerate() {
        index.entry(walked.key).or_insert(row);
    }
    index
}

fn empty_tick_data() -> TickData {
    TickData {
        header: BlockHeaderFacts {
            boot_id: [0; 16],
            epoch: 0,
            seq: 0,
            mono_start_ns: 0,
            mono_end_ns: 0,
            boot_ns: 0,
            real_ns: 0,
            dict_gen: 0,
            n_rows: 0,
            dropped: 0,
            flags: 0,
        },
        entries: Vec::new(),
        rows: Vec::new(),
        columns: Vec::new(),
    }
}

fn supported_metrics(registry: &MetricRegistry) -> Result<Vec<MetricSpec>, SamplerError> {
    METRIC_MAPPINGS
        .iter()
        .map(|&(_, _, name)| {
            let metric = registry.get(name).map_err(SamplerError::Metrics)?;
            Ok(MetricSpec {
                name,
                facts: facts(metric),
                value_type: value_type(name),
            })
        })
        .collect()
}

fn facts(metric: Metric) -> MetricFacts {
    MetricFacts {
        unit: metric.unit(),
        kind: metric.kind(),
        scope: metric.scope(),
        source: metric.source(),
    }
}

fn value_type(name: &str) -> MetricValueType {
    if matches!(
        name,
        "io.cost.vrate" | "host.load1" | "host.load5" | "host.load15" | "cpu.busy_pct"
    ) || name.starts_with("psi.") && name.ends_with(".avg10")
    {
        MetricValueType::F64
    } else {
        MetricValueType::U64
    }
}

fn missing(quality: Quality) -> Sample {
    Sample::from_raw(Value::U64(0), quality)
}

fn measured(value: Value) -> Sample {
    Sample::measured(value)
}

fn set(
    positions: &BTreeMap<&'static str, usize>,
    samples: &mut [Sample],
    name: &str,
    sample: Sample,
) {
    if let Some(index) = positions.get(name).copied() {
        samples[index] = sample;
    }
}

fn fill_cgroup<F: Fs>(
    fs: &F,
    positions: &BTreeMap<&'static str, usize>,
    samples: &mut [Sample],
    dir: &Path,
    snapshot: &CgroupSnapshot,
) {
    let mut current_file = None;
    let mut readings = None;
    let mut failure_quality = Quality::Absent;
    let mut pressure = None;
    for &(file, reader, published) in METRIC_MAPPINGS {
        if matches!(
            file,
            "proc.stat"
                | "loadavg"
                | "daemon"
                | "sysfs.zswap"
                | "sysfs.zswap.debugfs"
                | "sysfs.ksm"
        ) {
            continue;
        }
        if current_file != Some(file) {
            current_file = Some(file);
            if let Some(resource) = pressure_resource(file) {
                let loaded = cgroup::read_file(fs, dir, file, Bounds::POLICY, Absence::Feature)
                    .and_then(|bytes| cgroup::parse_pressure(resource, &bytes, Bounds::POLICY));
                pressure = Some(loaded);
                readings = None;
            } else {
                readings = snapshot.readings_of(file);
                failure_quality = snapshot
                    .failure_of(file)
                    .map_or(Quality::Absent, KernelError::quality);
                pressure = None;
            }
        }
        let absent_quota = file == "cpu.max"
            && reader == "limit.cpu.max.quota"
            && matches!(snapshot.failure_of(file), Some(KernelError::Absent(_)));
        let sample = if let Some(result) = &pressure {
            match result {
                Ok(contents) => contents
                    .get(reader)
                    .copied()
                    .unwrap_or_else(|| missing(Quality::Unsupported)),
                Err(error) => missing(error.quality()),
            }
        } else if let Some(contents) = readings {
            // A missing key in a successfully read file is an absence, not a failed read
            // and never a measured zero.
            contents
                .get(reader)
                .copied()
                .unwrap_or_else(|| missing(Quality::Absent))
        } else {
            missing(if absent_quota {
                Quality::Unsupported
            } else {
                failure_quality
            })
        };
        set(positions, samples, published, sample);
    }
}

fn pressure_resource(file: &str) -> Option<cgroup::PressureResource> {
    match file {
        "cpu.pressure" => Some(cgroup::PressureResource::Cpu),
        "memory.pressure" => Some(cgroup::PressureResource::Memory),
        "io.pressure" => Some(cgroup::PressureResource::Io),
        _ => None,
    }
}

/// The aggregate `cpu` row's eight tick fields, kept apart.
///
/// The fields are not pre-summed: `cpu.busy_pct`'s policy is per component (see
/// [`Sampler::cpu_busy`]), and a sum would hide a field that went backwards while another
/// grew. `guest` and `guest_nice` are left out on purpose: the kernel already counts them
/// inside `user`/`nice` (proc(5)), so adding them would double-count a guest's time.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct CpuTicks {
    user: u64,
    nice: u64,
    system: u64,
    irq: u64,
    softirq: u64,
    steal: u64,
    idle: u64,
    iowait: u64,
}

impl CpuTicks {
    /// `user + nice + system + irq + softirq + steal`, in that order.
    ///
    /// The order is fixed and the additions saturate, so the value is the one the cell
    /// published before the per-component policy existed (a clean interval is bit-identical).
    fn busy(self) -> u64 {
        [
            self.user,
            self.nice,
            self.system,
            self.irq,
            self.softirq,
            self.steal,
        ]
        .into_iter()
        .fold(0u64, u64::saturating_add)
    }

    /// The whole interval: `busy() + idle + iowait`.
    fn total(self) -> u64 {
        self.busy()
            .saturating_add(self.idle)
            .saturating_add(self.iowait)
    }

    /// True when no field decreased from `self` (the earlier reading) to `next`.
    fn is_monotonic_to(self, next: CpuTicks) -> bool {
        self.user <= next.user
            && self.nice <= next.nice
            && self.system <= next.system
            && self.irq <= next.irq
            && self.softirq <= next.softirq
            && self.steal <= next.steal
            && self.idle <= next.idle
            && self.iowait <= next.iowait
    }
}

/// The aggregate CPU tick fields from `/proc/stat`.
///
/// A field that is not a measurement keeps its own quality; a known column the file does
/// not list is `unsupported` (the parser records it so), and a field whose text does not
/// parse keeps `unreadable`.
fn cpu_ticks(readings: &cgroup::Readings) -> Result<CpuTicks, Quality> {
    let field = |name: &str| -> Result<u64, Quality> {
        let metric = format!("proc.cpu.{name}");
        match readings.get(&metric) {
            Some(reading) => reading.u64().ok_or_else(|| reading.quality()),
            None => Err(Quality::Absent),
        }
    };
    Ok(CpuTicks {
        user: field("user")?,
        nice: field("nice")?,
        system: field("system")?,
        irq: field("irq")?,
        softirq: field("softirq")?,
        steal: field("steal")?,
        idle: field("idle")?,
        iowait: field("iowait")?,
    })
}

fn sample_of(reading: Result<Sample, KernelError>) -> Sample {
    match reading {
        Ok(reading) => reading,
        Err(error) => missing(error.quality()),
    }
}

fn fill_host<F: Fs>(
    fs: &F,
    sys: &Path,
    positions: &BTreeMap<&'static str, usize>,
    samples: &mut [Sample],
    host: &HostSnapshot,
    busy: Sample,
    page_bytes: Result<u64, Quality>,
) {
    for &(file, reader, published) in METRIC_MAPPINGS {
        let sample = match file {
            "proc.stat" => {
                if reader == "cpu.busy_pct" {
                    busy
                } else {
                    match &host.stat {
                        Ok(readings) => readings
                            .get(reader)
                            .copied()
                            .unwrap_or_else(|| missing(Quality::Unsupported)),
                        Err(error) => missing(error.quality()),
                    }
                }
            }
            "loadavg" => match &host.loadavg {
                Ok(load) => measured(Value::F64(match reader {
                    "one" => load.one,
                    "five" => load.five,
                    "fifteen" => load.fifteen,
                    _ => continue,
                })),
                Err(error) => missing(error.quality()),
            },
            "sysfs.zswap" => sample_of(match reader {
                "enabled" => sysfs::zswap_enabled(fs, sys, Bounds::POLICY),
                "max_pool_percent" => sysfs::zswap_max_pool_percent(fs, sys, Bounds::POLICY),
                _ => continue,
            }),
            "sysfs.zswap.debugfs" => sample_of(match reader {
                "pool_total_size" => sysfs::zswap_pool_bytes(fs, sys, Bounds::POLICY),
                "stored_pages" => sysfs::zswap_stored_bytes(fs, sys, page_bytes, Bounds::POLICY),
                _ => continue,
            }),
            "sysfs.ksm" => sample_of(match reader {
                "run" => sysfs::ksm_run(fs, sys, Bounds::POLICY),
                "pages_sharing" => sysfs::ksm_pages_sharing(fs, sys, Bounds::POLICY),
                _ => continue,
            }),
            "daemon" => continue,
            _ => continue,
        };
        set(positions, samples, published, sample);
    }
}

#[derive(Clone, Copy, Debug)]
struct ScanTimes {
    mono_start_ns: u64,
    mono_end_ns: u64,
    boot_ns: u64,
    real_ns: i64,
}

fn build_tick_data(
    cfg: &SamplerConfig,
    seq: u64,
    times: ScanTimes,
    rows: &[WalkedRow],
    metrics: &[MetricSpec],
    samples: &[Vec<Sample>],
) -> TickData {
    let mut entries = Vec::with_capacity(rows.len().saturating_add(metrics.len()));
    for row in rows {
        entries.push(Entry::Entity {
            inc: row.inc,
            label: row.label.clone(),
        });
    }
    let metric_base = u32::try_from(entries.len()).unwrap_or(u32::MAX);
    for metric in metrics {
        entries.push(Entry::Metric {
            facts: metric.facts,
            name: metric.name.to_string(),
        });
    }
    let block_rows: Vec<Row> = (0..rows.len())
        .map(|index| Row {
            ent: u32::try_from(index).unwrap_or(u32::MAX),
            t_off_us: 0,
        })
        .collect();
    let mut columns = Vec::with_capacity(metrics.len());
    for (metric_index, metric) in metrics.iter().enumerate() {
        let mut values = Vec::with_capacity(rows.len());
        let mut quality = Vec::with_capacity(rows.len());
        for row_samples in samples {
            let sample = row_samples
                .get(metric_index)
                .copied()
                .unwrap_or_else(|| missing(Quality::Absent));
            let (value, code) = encode(sample, metric.value_type);
            values.push(value);
            quality.push(code.code());
        }
        columns.push(Column {
            metric: metric_base.saturating_add(u32::try_from(metric_index).unwrap_or(u32::MAX)),
            value_type: metric.value_type,
            kind: metric.facts.kind,
            values,
            quality,
        });
    }
    TickData {
        header: BlockHeaderFacts {
            boot_id: cfg.boot_id,
            epoch: cfg.epoch,
            seq,
            mono_start_ns: times.mono_start_ns,
            mono_end_ns: times.mono_end_ns,
            boot_ns: times.boot_ns,
            real_ns: times.real_ns,
            dict_gen: 0,
            n_rows: u32::try_from(rows.len()).unwrap_or(u32::MAX),
            dropped: 0,
            flags: 0,
        },
        entries,
        rows: block_rows,
        columns,
    }
}

fn encode(sample: Sample, expected: MetricValueType) -> (u64, Quality) {
    let quality = sample.quality();
    if !quality.is_measurement() {
        return (0, quality);
    }
    match (sample.value(), expected) {
        (Some(Value::U64(value)), MetricValueType::U64) => (value, quality),
        (Some(Value::I64(value)), MetricValueType::I64) => {
            (u64::from_le_bytes(value.to_le_bytes()), quality)
        }
        (Some(Value::F64(value)), MetricValueType::F64) => (value.to_bits(), quality),
        _ => (0, Quality::Unreadable),
    }
}

/// Advance to the first deadline at or after `now`, returning the deadlines skipped.
fn advance_deadline(next: &mut u64, now_ns: u64, tick_ns: u64) -> u64 {
    if tick_ns == 0 {
        return 0;
    }
    let after = next.saturating_add(tick_ns);
    if after >= now_ns {
        *next = after;
        return 0;
    }
    let late = now_ns.saturating_sub(after);
    let skipped = late.saturating_add(tick_ns - 1) / tick_ns;
    *next = after.saturating_add(skipped.saturating_mul(tick_ns));
    skipped
}

fn signal(wake: &OwnedFd) {
    let one = 1u64.to_le_bytes();
    match rustix::io::write(wake, &one) {
        Ok(_) => {}
        Err(rustix::io::Errno::AGAIN) => {}
        Err(_) => {
            // No error channel here: a lost publish wake delays the server until the
            // next one; the stop guard also sets the flag.
        }
    }
}

fn publish(published: &Published, wake: &OwnedFd, tick: Arc<Tick>) {
    published.store(tick);
    signal(wake);
}

struct StopGuard {
    stop: Arc<AtomicBool>,
    wake: Arc<OwnedFd>,
}

impl Drop for StopGuard {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Release);
        signal(&self.wake);
    }
}

/// Start the named sampler thread.
///
/// # Errors
///
/// [`SamplerError::InvalidTickMs`] for a zero period,
/// [`SamplerError::Metrics`] for a startup metric refusal, and
/// [`SamplerError::Spawn`] when the named thread cannot be created.
pub fn spawn(
    cfg: SamplerConfig,
    published: Arc<Published>,
    wake: OwnedFd,
    stop: Arc<AtomicBool>,
) -> Result<JoinHandle<()>, SamplerError> {
    if cfg.tick_ms == 0 {
        return Err(SamplerError::InvalidTickMs);
    }
    let roots = Roots {
        proc: PathBuf::from("/proc"),
        sys: PathBuf::from("/sys"),
        cgroup: cfg.cgroup_root.clone(),
    };
    let clock = SystemClock::new(Timeline::new(cfg.boot_id, cfg.epoch));
    let mut sampler = Sampler::new(RealFs::new(), roots, clock, cfg, DEFAULT_ACTIVE_MAX)?;
    let wake = Arc::new(wake);
    thread::Builder::new()
        .name("hostobs-sampler".to_string())
        .spawn(move || {
            let _guard = StopGuard {
                stop: Arc::clone(&stop),
                wake: Arc::clone(&wake),
            };
            loop {
                if stop.load(Ordering::Acquire) {
                    break;
                }
                let tick = Arc::new(sampler.tick());
                publish(&published, &wake, tick);
                if stop.load(Ordering::Acquire) {
                    break;
                }
                sampler.sleep_until_deadline(&stop);
            }
        })
        .map_err(SamplerError::Spawn)
}

#[cfg(test)]
mod tests {
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;
    use std::time::{Duration, Instant};

    use hostobs_kernel::fs::MemFs;
    use hostobs_model::identity::Incarnation;
    use hostobs_model::metric::MetricRegistry;
    use hostobs_model::quality::Quality;

    use super::{
        advance_deadline, publish, signal, spawn, supported_metrics, Published, Sampler,
        SamplerConfig, SamplerError, StopGuard, Tick, Timeline, METRIC_MAPPINGS,
    };
    use hostobs_kernel::clock::{Clock, ManualClock};
    use hostobs_kernel::procfs::Roots;
    use hostobs_kernel::sysfs::Switch;
    use hostobs_model::metric::{sampler_baseline, MetricKind, Source};
    use hostobs_serve::backend::TickData as Data;

    const WALL: i64 = 1_700_000_000_000_000_000;

    fn timeline() -> Timeline {
        Timeline::new([7; 16], 11)
    }

    fn config(root: &str, max_rows: u32) -> SamplerConfig {
        SamplerConfig {
            boot_id: [7; 16],
            epoch: 11,
            tick_ms: 100,
            cgroup_root: root.into(),
            max_rows,
        }
    }

    fn sampler(
        fs: MemFs,
        root: &str,
        max_rows: u32,
        registry_max: usize,
    ) -> Sampler<MemFs, ManualClock> {
        let cfg = config(root, max_rows);
        Sampler::new(
            fs,
            Roots {
                proc: "/proc".into(),
                sys: "/sys".into(),
                cgroup: cfg.cgroup_root.clone(),
            },
            ManualClock::new(timeline(), 100, WALL),
            cfg,
            registry_max,
        )
        .expect("the compiled metric baseline is valid")
    }

    fn filled() -> MemFs {
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.file(
            "/cg/cpu.stat",
            "usage_usec 10\nuser_usec 7\nsystem_usec 3\n",
            2,
        );
        fs.file("/cg/memory.current", "4096\n", 3);
        fs.file("/cg/memory.stat", "anon 1000\nfile 2000\n", 4);
        fs.file("/cg/io.stat", "8:0 rbytes=5 wbytes=6 rios=7 wios=8\n", 5);
        fs.file(
            "/cg/cpu.pressure",
            "some avg10=1.00 avg60=0.50 avg300=0.20 total=5000\n\
             full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
            11,
        );
        fs.directory("/cg/a.slice", 6);
        fs.file("/cg/a.slice/cpu.stat", "usage_usec 20\n", 7);
        fs.directory("/cg/b.slice", 8);
        fs.directory("/cg/broken.slice", 9);
        fs.file("/cg/broken.slice/memory.current", "not-a-number\n", 10);
        fs
    }

    fn value(tick: &Tick, name: &str, row: usize) -> (u64, u8) {
        let (_, column) = tick.metric_column(name).expect("registered column");
        (
            *column.values.get(row).expect("row value"),
            *column.quality.get(row).expect("row quality"),
        )
    }

    fn labels(tick: &Tick) -> Vec<&str> {
        tick.data()
            .rows
            .iter()
            .filter_map(|row| {
                tick.data()
                    .entries
                    .get(row.ent as usize)
                    .and_then(|entry| match entry {
                        hostobs_proto::dict::Entry::Entity { label, .. } => Some(label.as_str()),
                        _ => None,
                    })
            })
            .collect()
    }

    fn incs(tick: &Tick) -> Vec<u64> {
        tick.data()
            .rows
            .iter()
            .filter_map(|row| {
                tick.data()
                    .entries
                    .get(row.ent as usize)
                    .and_then(|entry| match entry {
                        hostobs_proto::dict::Entry::Entity { inc, .. } => Some(*inc),
                        _ => None,
                    })
            })
            .collect()
    }

    fn skipped(sampler: &mut Sampler<MemFs, ManualClock>) -> u64 {
        let tick = sampler.tick();
        let (_, column) = tick
            .metric_column("probe.cgroups_skipped")
            .expect("skip counter");
        column.values[0]
    }

    #[test]
    fn fixture_rows_carry_hand_derived_values_and_absence_qualities() {
        let mut sampler = sampler(filled(), "/cg", 16, 64);
        let tick = sampler.tick();
        assert_eq!(
            labels(&tick),
            ["/", "/a.slice", "/b.slice", "/broken.slice",]
        );
        assert_eq!(value(&tick, "cpu.usage_usec", 0), (10, Quality::Ok.code()));
        assert_eq!(value(&tick, "mem.current", 0), (4096, Quality::Ok.code()));
        assert_eq!(value(&tick, "mem.anon", 0), (1000, Quality::Ok.code()));
        assert_eq!(
            value(&tick, "psi.cpu.some.total", 0),
            (5000, Quality::Ok.code()),
            "the root row publishes its own cgroup PSI"
        );
        assert_eq!(value(&tick, "cpu.usage_usec", 1), (20, Quality::Ok.code()));
        assert_eq!(
            value(&tick, "cpu.user_usec", 1),
            (0, Quality::Absent.code()),
            "a key missing from a successful read is absent, not unsupported"
        );
        assert_eq!(
            value(&tick, "io.rbytes", 0),
            (0, Quality::UnknownTopology.code()),
            "unknown topology is a quality state, never a measured aggregate"
        );
        assert_eq!(
            value(&tick, "mem.current", 3),
            (0, Quality::Unreadable.code()),
            "the broken fixture is unreadable, not a measured zero"
        );
        for daemon in ["probe.cgroups_skipped", "probe.ticks_skipped"] {
            assert_eq!(value(&tick, daemon, 0), (0, Quality::Ok.code()));
            assert_eq!(
                value(&tick, daemon, 1),
                (0, Quality::Absent.code()),
                "{daemon} is root-row only"
            );
        }
    }

    #[test]
    fn an_unparseable_cpu_max_is_unreadable_not_a_measured_zero() {
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.file("/cg/cpu.max", "200000 not-a-period\n", 2);

        let mut sampler = sampler(fs, "/cg", 16, 64);
        let tick = sampler.tick();
        for name in ["limit.cpu.max.quota", "limit.cpu.max.period"] {
            assert_eq!(
                value(&tick, name, 0),
                (0, Quality::Unreadable.code()),
                "a parse failure carries no measured value for {name}"
            );
        }
    }

    #[test]
    fn one_tick_publishes_freezer_state_as_u64_columns() {
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.file("/cg/cgroup.freeze", "1\n", 2);
        fs.file("/cg/cgroup.events", "populated 0\nfrozen 1\n", 3);

        let mut sampler = sampler(fs, "/cg", 16, 64);
        let tick = sampler.tick();
        for name in ["cgroup.freeze", "cgevents.frozen", "cgevents.populated"] {
            let (_, column) = tick.metric_column(name).expect("freezer metric column");
            assert_eq!(
                column.value_type,
                hostobs_proto::dict::MetricValueType::U64,
                "{name} is published as u64"
            );
        }
        assert_eq!(value(&tick, "cgroup.freeze", 0), (1, Quality::Ok.code()));
        assert_eq!(value(&tick, "cgevents.frozen", 0), (1, Quality::Ok.code()));
        assert_eq!(
            value(&tick, "cgevents.populated", 0),
            (0, Quality::Ok.code()),
            "a frozen but empty cgroup has a measured populated=0"
        );
    }

    #[test]
    fn missing_freezer_files_publish_unsupported_not_a_measured_zero() {
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);

        let mut sampler = sampler(fs, "/cg", 16, 64);
        let tick = sampler.tick();

        // The state is unknown when these kernel feature files are absent; zero is a
        // placeholder.
        for name in ["cgroup.freeze", "cgevents.frozen", "cgevents.populated"] {
            assert_eq!(
                value(&tick, name, 0),
                (0, Quality::Unsupported.code()),
                "{name} must not publish unknown state as measured zero"
            );
        }
    }

    #[test]
    fn missing_cgroup_event_key_is_absent_when_the_file_is_present() {
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.file("/cg/cgroup.events", "populated 0\n", 2);

        let mut sampler = sampler(fs, "/cg", 16, 64);
        let tick = sampler.tick();

        assert_eq!(
            value(&tick, "cgevents.frozen", 0),
            (0, Quality::Absent.code()),
            "the missing key is absent, not a missing kernel feature file"
        );
        assert_eq!(
            value(&tick, "cgevents.populated", 0),
            (0, Quality::Ok.code())
        );
    }

    #[test]
    fn the_registry_and_the_sampler_publish_one_set_of_names_in_both_directions() {
        let registry = sampler_baseline().expect("the compiled metric baseline is valid");
        // `derived.cpu_pct` is the one deliberate exception: WIRE §4.7 says derived
        // metrics are not produced, and its `Source` is what says so here rather than a
        // hand-kept list of names.
        let registered: std::collections::BTreeSet<String> = registry
            .metrics()
            .iter()
            .filter(|metric| metric.source() != Source::Derived)
            .map(|metric| metric.name().to_string())
            .collect();
        let published: std::collections::BTreeSet<String> = METRIC_MAPPINGS
            .iter()
            .map(|&(_, _, name)| name.to_string())
            .collect();
        let registry_only: Vec<&str> = registered
            .difference(&published)
            .map(String::as_str)
            .collect();
        let sampler_only: Vec<&str> = published
            .difference(&registered)
            .map(String::as_str)
            .collect();
        assert!(
            registry_only.is_empty(),
            "the registry declares names with no METRIC_MAPPINGS row, so they never become \
             a column: {registry_only:?}"
        );
        assert!(
            sampler_only.is_empty(),
            "METRIC_MAPPINGS publishes names the registry does not declare, so the sampler \
             refuses to start: {sampler_only:?}"
        );
    }

    fn proc_stat_tree(cpu_line: &str) -> MemFs {
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.file("/proc/stat", cpu_line, 2);
        fs
    }

    /// One auxiliary vector carrying `AT_PAGESZ` and terminated by `AT_NULL`, in the
    /// target's own `usize` words. The test builds a real `/proc/self/auxv` rather than
    /// hardcoding 4096, so a page size is a measured fact here too.
    fn auxv(page_bytes: u64) -> Vec<u8> {
        fn push_word(out: &mut Vec<u8>, value: u64) {
            if core::mem::size_of::<usize>() == 8 {
                out.extend_from_slice(&value.to_ne_bytes());
            } else {
                let word = u32::try_from(value).expect("a 32-bit auxiliary-vector word");
                out.extend_from_slice(&word.to_ne_bytes());
            }
        }
        let mut out = Vec::new();
        for (kind, value) in [(6u64, page_bytes), (0, 0)] {
            push_word(&mut out, kind);
            push_word(&mut out, value);
        }
        out
    }

    #[test]
    fn cpu_busy_pct_needs_two_ticks_and_names_every_state_it_can_hold() {
        let mut sampler = sampler(
            proc_stat_tree("cpu 10 0 10 80 0 0 0 0 0 0\nctxt 1\n"),
            "/cg",
            16,
            64,
        );
        let first = sampler.tick();
        assert_eq!(
            value(&first, "cpu.busy_pct", 0),
            (0, Quality::Absent.code()),
            "the first tick is a baseline: no interval, so no percentage"
        );

        sampler.fs = proc_stat_tree("cpu 20 0 10 100 0 0 0 0 0 0\nctxt 2\n");
        let second = sampler.tick();
        let (bits, quality) = value(&second, "cpu.busy_pct", 0);
        assert_eq!(quality, Quality::Ok.code());
        assert!(
            (f64::from_bits(bits) - 100.0 * 10.0 / 30.0).abs() < 1e-12,
            "busy 10 of 30 ticks between the readings"
        );

        let unchanged = sampler.tick();
        assert_eq!(
            value(&unchanged, "cpu.busy_pct", 0),
            (0, Quality::NotSampled.code()),
            "no tick advanced between the readings: 0/0 has no rate"
        );

        sampler.fs = proc_stat_tree("cpu 5 0 10 100 0 0 0 0 0 0\nctxt 3\n");
        let backwards = sampler.tick();
        assert_eq!(
            value(&backwards, "cpu.busy_pct", 0),
            (0, Quality::Reset.code()),
            "a tick counter that went backwards has no non-negative delta"
        );
    }

    #[test]
    fn cpu_busy_pct_is_reset_when_one_component_falls_even_though_the_sums_grow() {
        // `nice` falls by 10 while `user`, `system`, `idle` and `iowait` grow: busy rises
        // 300 -> 320 and total rises 500 -> 550, so the old sum comparison
        // (`current.0 < previous_busy || current.1 < previous_total`) does not fire and
        // publishes 20/50 = 40 %. The interval is not a measurement: `nice` moved because
        // a task was reniced, and the cell must say so.
        let mut sampler = sampler(
            proc_stat_tree("cpu 100 100 100 100 100 0 0 0 0 0\nctxt 1\n"),
            "/cg",
            16,
            64,
        );
        sampler.tick();
        sampler.fs = proc_stat_tree("cpu 120 90 110 120 110 0 0 0 0 0\nctxt 2\n");
        let tick = sampler.tick();
        assert_eq!(
            value(&tick, "cpu.busy_pct", 0),
            (0, Quality::Reset.code()),
            "a component that went backwards is a reset, not the 40 % the sums imply"
        );
        assert_eq!(
            (320u64 - 300, 550u64 - 500),
            (20, 50),
            "the witness's premise: both sums grew, so no sum comparison can fire"
        );
    }

    #[test]
    fn cpu_busy_pct_never_publishes_a_percentage_above_one_hundred() {
        // `idle` and `iowait` both fall by 40 while `user` grows by 100: busy rises
        // 100 -> 200 and total rises only 300 -> 320. A sum comparison published
        // 100/20 = 500 %, a value the column's contract cannot mean.
        let mut sampler = sampler(
            proc_stat_tree("cpu 100 0 0 100 100 0 0 0 0 0\nctxt 1\n"),
            "/cg",
            16,
            64,
        );
        sampler.tick();
        sampler.fs = proc_stat_tree("cpu 200 0 0 60 60 0 0 0 0 0\nctxt 2\n");
        let tick = sampler.tick();
        let (bits, quality) = value(&tick, "cpu.busy_pct", 0);
        assert_eq!(
            quality,
            Quality::Reset.code(),
            "the interval is not a measurement"
        );
        assert!(
            quality != Quality::Ok.code() || f64::from_bits(bits) <= 100.0,
            "no published percentage exceeds 100 %"
        );
        assert_eq!(
            (200u64 - 100, 320u64 - 300),
            (100, 20),
            "the witness's premise: the busy delta exceeds the total delta"
        );
    }

    #[test]
    fn cpu_busy_pct_of_a_clean_interval_is_the_exact_ratio() {
        // busy 30 -> 60 and total 100 -> 190, every field monotonic: 30/90, computed with
        // the same expression the sampler uses, so the assertion is on the value's bits.
        let mut sampler = sampler(
            proc_stat_tree("cpu 20 0 10 60 10 0 0 0 0 0\nctxt 1\n"),
            "/cg",
            16,
            64,
        );
        sampler.tick();
        sampler.fs = proc_stat_tree("cpu 40 0 20 130 10 0 0 0 0 0\nctxt 2\n");
        let tick = sampler.tick();
        let (bits, quality) = value(&tick, "cpu.busy_pct", 0);
        assert_eq!(quality, Quality::Ok.code());
        assert_eq!(
            bits,
            (100.0f64 * 30.0 / 90.0).to_bits(),
            "a clean interval keeps its exact percentage"
        );
    }

    #[test]
    fn cpu_busy_pct_keeps_the_quality_of_a_refused_proc_stat() {
        let mut unreadable = sampler(proc_stat_tree("not a status file\n"), "/cg", 16, 64);
        let tick = unreadable.tick();
        for name in ["cpu.busy_pct", "host.ctxt"] {
            assert_eq!(
                value(&tick, name, 0),
                (0, Quality::Unreadable.code()),
                "{name}: a present file that does not parse is unreadable"
            );
        }

        let mut empty = MemFs::new();
        empty.directory("/cg", 1);
        let mut missing = sampler(empty, "/cg", 16, 64);
        let tick = missing.tick();
        assert_eq!(
            value(&tick, "cpu.busy_pct", 0),
            (0, Quality::Absent.code()),
            "a missing /proc/stat is an absence, not a measured zero"
        );
    }

    #[test]
    fn cpu_busy_pct_is_unsupported_when_a_known_tick_column_is_missing() {
        // An older kernel writes seven columns and no `steal`; the parser records the
        // known-but-unlisted columns as `unsupported`, so the percentage must say so on
        // any tick — not `absent` (no reading yet) and not a zero it never measured.
        let mut sampler = sampler(
            proc_stat_tree("cpu 10 0 10 80 0 0 0\nctxt 1\n"),
            "/cg",
            16,
            64,
        );
        let first = sampler.tick();
        assert_eq!(
            value(&first, "cpu.busy_pct", 0),
            (0, Quality::Unsupported.code()),
            "a known tick column the file does not list is unsupported, even on the first tick"
        );
    }

    #[test]
    fn cpu_busy_pct_is_absent_when_the_aggregate_row_is_missing() {
        // `/proc/stat` with only per-CPU rows still parses (those readings are measured),
        // but the aggregate `proc.cpu.*` keys the percentage divides are not there, so the
        // cell is an absence — never an invented zero and never a parse failure. The second
        // tick tells the two apart: if the aggregate keys were invented as zeros, the
        // interval would be `0/0` and the cell would turn `not-sampled`, not stay `absent`.
        let mut sampler = sampler(
            proc_stat_tree("cpu0 1 0 1 8 0 0 0 0 0 0\ncpu1 2 0 2 16 0 0 0 0 0 0\nctxt 1\n"),
            "/cg",
            16,
            64,
        );
        for tick_number in 1..=2 {
            let tick = sampler.tick();
            assert_eq!(
                value(&tick, "cpu.busy_pct", 0),
                (0, Quality::Absent.code()),
                "tick {tick_number}: no aggregate row is an absence, even though the per-CPU rows are measured"
            );
        }
    }

    #[test]
    fn sysfs_features_are_state_codes_and_measured_numbers_on_the_root_row() {
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.file("/sys/module/zswap/parameters/enabled", "Y\n", 2);
        fs.file("/sys/module/zswap/parameters/max_pool_percent", "20\n", 3);
        fs.file("/sys/kernel/debug/zswap/pool_total_size", "8192\n", 4);
        fs.file("/sys/kernel/debug/zswap/stored_pages", "3\n", 5);
        fs.file("/sys/kernel/mm/ksm/run", "1\n", 6);
        fs.file("/sys/kernel/mm/ksm/pages_sharing", "42\n", 7);
        fs.directory("/cg/a.slice", 8);
        fs.directory("/proc/self", 9);
        fs.file("/proc/self/auxv", auxv(16_384), 10);

        let mut sampler = sampler(fs, "/cg", 16, 64);
        let tick = sampler.tick();
        for (name, expected, quality) in [
            ("zswap.enabled", u64::from(Switch::On.code()), Quality::Ok),
            ("zswap.max_pool_percent", 20, Quality::Ok),
            ("zswap.pool_bytes", 8192, Quality::Ok),
            ("zswap.stored_bytes", 3 * 16_384, Quality::Ok),
            ("ksm.run", u64::from(Switch::On.code()), Quality::Ok),
            ("ksm.pages_sharing", 42, Quality::Ok),
        ] {
            assert_eq!(
                value(&tick, name, 0),
                (expected, quality.code()),
                "{name} is a measured host fact on the root row"
            );
        }
        for name in ["zswap.enabled", "ksm.run"] {
            let (_, column) = tick.metric_column(name).expect("state column");
            let kind = MetricKind::from_code(column.kind.code()).expect("a model metric kind");
            assert_eq!(
                kind,
                MetricKind::State,
                "{name} is a state fact and publishes a code, not a string"
            );
            let (cell, quality) = value(&tick, name, 0);
            assert_eq!(quality, Quality::Ok.code());
            assert_eq!(
                Switch::from_code(u8::try_from(cell).expect("a state code byte")),
                Some(Switch::On),
                "{name}'s cell is matched through the closed code table"
            );
        }

        assert_eq!(
            value(&tick, "zswap.enabled", 1),
            (0, Quality::Absent.code()),
            "host facts are root-row only"
        );
    }

    #[test]
    fn absent_sysfs_sources_are_unsupported_and_an_absent_page_size_is_its_own_reason() {
        let mut bare = MemFs::new();
        bare.directory("/cg", 1);
        let mut empty = sampler(bare, "/cg", 16, 64);
        let tick = empty.tick();
        for name in [
            "zswap.enabled",
            "zswap.max_pool_percent",
            "zswap.pool_bytes",
            "zswap.stored_bytes",
            "ksm.run",
            "ksm.pages_sharing",
        ] {
            assert_eq!(
                value(&tick, name, 0),
                (0, Quality::Unsupported.code()),
                "{name}: a kernel feature that is not there is unsupported, not zero"
            );
        }

        // The debugfs page count exists, but the page size does not: the cell is absent
        // with the page-size read's own reason, never the page count wearing a byte unit.
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.file("/sys/kernel/debug/zswap/stored_pages", "3\n", 2);
        let mut pages_only = sampler(fs, "/cg", 16, 64);
        let tick = pages_only.tick();
        assert_eq!(
            value(&tick, "zswap.stored_bytes", 0),
            (0, Quality::Absent.code()),
            "an absent AT_PAGESZ is an absence, not a 4096-byte guess"
        );
        // The page size is read once at construction and carried: a vector that appears
        // later must not turn the cell into a measurement without a restart, and a
        // per-tick read would.
        pages_only.fs.file("/proc/self/auxv", auxv(16_384), 4);
        let second = pages_only.tick();
        assert_eq!(
            value(&second, "zswap.stored_bytes", 0),
            (0, Quality::Absent.code()),
            "the construction-time absence is stable across ticks"
        );
    }

    #[test]
    fn a_local_oom_kill_comes_from_memory_events_local_on_every_cgroup_row() {
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.file("/cg/memory.events.local", "oom_kill 0\n", 2);
        fs.directory("/cg/a.slice", 3);
        fs.file("/cg/a.slice/memory.events.local", "oom_kill 2\n", 4);

        let mut sampler = sampler(fs, "/cg", 16, 64);
        let tick = sampler.tick();
        assert_eq!(
            value(&tick, "memevl.oom_kill", 0),
            (0, Quality::Ok.code()),
            "a measured zero is a value"
        );
        assert_eq!(
            value(&tick, "memevl.oom_kill", 1),
            (2, Quality::Ok.code()),
            "a child cgroup reads its own local count"
        );
        assert_eq!(
            value(&tick, "memev.oom_kill", 0),
            (0, Quality::Absent.code()),
            "the hierarchical file is not read here, and its absence is `absent`"
        );
    }

    #[test]
    fn a_missing_compiled_metric_is_a_typed_startup_refusal() {
        assert!(matches!(
            supported_metrics(&MetricRegistry::new()),
            Err(SamplerError::Metrics(_))
        ));
        assert_eq!(
            SamplerError::InvalidTickMs.to_string(),
            "sampler tick_ms must be non-zero"
        );
    }

    #[test]
    fn identity_survives_one_absent_round_and_retires_after_two_then_recycles() {
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.directory("/cg/a.slice", 2);
        let mut sampler = sampler(fs, "/cg", 16, 16);
        let first = sampler.tick();
        let child = incs(&first)[1];
        let second = sampler.tick();
        assert_eq!(
            incs(&second)[1],
            child,
            "a continuously present cgroup keeps one incarnation"
        );

        sampler.fs = {
            let mut gone = MemFs::new();
            gone.directory("/cg", 1);
            gone
        };
        sampler.tick();
        assert!(sampler.registry.is_active(Incarnation::from_raw(child)));
        sampler.fs = {
            let mut back = MemFs::new();
            back.directory("/cg", 1);
            back.directory("/cg/a.slice", 2);
            back
        };
        let back = sampler.tick();
        assert_eq!(
            incs(&back)[1],
            child,
            "a cgroup missing one round and coming back keeps its inc"
        );

        sampler.fs = {
            let mut gone = MemFs::new();
            gone.directory("/cg", 1);
            gone
        };
        sampler.tick();
        sampler.tick();
        assert!(!sampler.registry.is_active(Incarnation::from_raw(child)));

        let mut recycled = MemFs::new();
        recycled.directory("/cg", 1);
        recycled.directory("/cg/a.slice", 2);
        sampler.fs = recycled;
        let next = sampler.tick();
        assert_ne!(
            incs(&next)[1],
            child,
            "a recycled inode mints a new inc after retirement"
        );
    }

    #[test]
    fn every_walk_bound_increments_the_visible_skip_gauge() {
        let mut cap = MemFs::new();
        cap.directory("/cg", 1);
        for inode in 2..=4 {
            cap.directory(format!("/cg/{inode}.slice"), inode);
        }
        assert_eq!(skipped(&mut sampler(cap, "/cg", 1, 16)), 2);

        let mut cut = MemFs::new();
        cut.directory("/cg", 1);
        for inode in 0..=u64::try_from(hostobs_kernel::Bounds::POLICY.max_entries)
            .expect("policy bound fits u64")
        {
            cut.directory(format!("/cg/{inode:04}.slice"), inode + 2);
        }
        assert_eq!(skipped(&mut sampler(cut, "/cg", 512, 1024)), 1);

        let mut long = MemFs::new();
        long.directory("/cg", 1);
        long.directory(format!("/cg/{}", "a".repeat(130)), 2);
        long.directory(format!("/cg/{}/{}", "a".repeat(130), "b".repeat(130)), 3);
        assert_eq!(skipped(&mut sampler(long, "/cg", 16, 16)), 1);

        let mut full = MemFs::new();
        full.directory("/cg", 1);
        full.directory("/cg/a.slice", 2);
        assert_eq!(skipped(&mut sampler(full, "/cg", 16, 1)), 1);
    }

    #[test]
    fn the_walk_visits_at_most_the_row_cap_of_a_tree_far_larger_than_it() {
        // Three levels of five children: 156 cgroups, far past the cap of 4 (`max_rows`
        // 3). The walk may visit, stack and publish at most 4, and the labels it keeps
        // are the first four in preorder.
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        let mut inode = 2u64;
        let mut frontier = vec![PathBuf::from("/cg")];
        let mut total = 1u64;
        for level in 0..3 {
            let mut next = Vec::new();
            for parent in &frontier {
                for child in 0..5 {
                    let path = parent.join(format!("l{level}n{child}"));
                    fs.directory(path.clone(), inode);
                    inode += 1;
                    total += 1;
                    next.push(path);
                }
            }
            frontier = next;
        }
        let mut sampler = sampler(fs, "/cg", 3, 64);
        let report = sampler.walk();
        let labels: Vec<&str> = report.rows.iter().map(|row| row.label.as_str()).collect();
        assert_eq!(total, 156, "the fixture tree is far larger than the cap");
        assert_eq!(
            labels,
            ["/", "/l0n0", "/l0n1", "/l0n2"],
            "exactly the cap is published"
        );
        assert!(
            report.visits <= 4,
            "the walk visits no more cgroups than it can publish"
        );
        assert!(
            report.stack_high_water <= 4,
            "the stack holds no more candidates than the cap"
        );
        assert!(
            report.skipped >= 2,
            "the two siblings the cap left out are counted"
        );
    }

    #[test]
    fn a_tree_deeper_than_the_walk_bound_is_truncated_and_counted_not_overflowed() {
        // A 60-deep chain of publishable cgroups whose labels stay under MAX_LABEL_LEN
        // (60 names of `nNN`), so the label bound cannot stop it: the visit bound must.
        // The walk publishes the cap, counts the one cgroup it saw past it, and does not
        // list anything below that (the counter is a lower bound, WIRE §4.7).
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        let mut path = PathBuf::from("/cg");
        for (inode, level) in (2u64..).zip(0..60) {
            path = path.join(format!("n{level:02}"));
            fs.directory(path.clone(), inode);
        }
        let mut sampler = sampler(fs, "/cg", 3, 64);
        let report = sampler.walk();
        assert_eq!(report.rows.len(), 4, "the cap, not the chain's length");
        assert_eq!(report.visits, 4, "the visit bound is the cap");
        assert_eq!(report.skipped, 1, "the cgroup past the cap is counted once");
        assert!(
            report.stack_high_water <= 4,
            "the chain never grows the stack past the cap"
        );
    }

    #[test]
    fn deadline_schedule_skips_to_the_first_deadline_at_or_after_now() {
        let mut clock = ManualClock::new(timeline(), 10, WALL);
        let mut next = clock.mono_ns();
        assert_eq!(advance_deadline(&mut next, clock.mono_ns(), 5), 0);
        clock.advance(11);
        assert_eq!(advance_deadline(&mut next, clock.mono_ns(), 5), 1);
        assert_eq!(next, 25);
        clock.advance(29);
        assert_eq!(advance_deadline(&mut next, clock.mono_ns(), 5), 4);
        assert_eq!(next, 50);
    }

    #[test]
    fn tick_headers_count_sequence_and_clock_facts() {
        let mut sampler = sampler(filled(), "/cg", 16, 64);
        let first = sampler.tick().data().header.clone();
        assert_eq!((first.seq, first.boot_id, first.epoch), (1, [7; 16], 11));
        assert_eq!(
            (first.mono_start_ns, first.mono_end_ns, first.boot_ns),
            (100, 100, 100)
        );
        assert_eq!(first.real_ns, WALL);

        sampler.clock.advance(250_000_000);
        let second = sampler.tick();
        let header = &second.data().header;
        assert_eq!(
            (
                header.seq,
                header.mono_start_ns,
                header.mono_end_ns,
                header.boot_ns,
                header.real_ns
            ),
            (2, 250_000_100, 250_000_100, 250_000_100, WALL + 250_000_000)
        );
        assert_eq!(value(&second, "probe.ticks_skipped", 0).0, 1);
    }

    #[test]
    fn published_ticks_are_loadable_and_eventfd_counts_coalesce() {
        let wake = rustix::event::eventfd(
            0,
            rustix::event::EventfdFlags::CLOEXEC | rustix::event::EventfdFlags::NONBLOCK,
        )
        .expect("eventfd");
        let published = Published::new(1, WALL);
        publish(
            &published,
            &wake,
            Arc::new(Tick::new(Data::example(1, &[1], &["m"]), 3)),
        );
        assert_eq!(published.load().seq(), 1);
        assert!(read_counter(&wake) >= 1);
        publish(
            &published,
            &wake,
            Arc::new(Tick::new(Data::example(2, &[1], &["m"]), 3)),
        );
        publish(
            &published,
            &wake,
            Arc::new(Tick::new(Data::example(3, &[1], &["m"]), 3)),
        );
        assert_eq!(read_counter(&wake), 2);
        assert_eq!(published.load().seq(), 3);
    }

    fn read_counter(fd: &std::os::fd::OwnedFd) -> u64 {
        let mut bytes = [0u8; 8];
        rustix::io::read(fd, &mut bytes).expect("eventfd read");
        u64::from_le_bytes(bytes)
    }

    #[test]
    fn a_panicking_owner_leaves_stop_set_and_the_wake_readable() {
        let wake = rustix::event::eventfd(
            0,
            rustix::event::EventfdFlags::CLOEXEC | rustix::event::EventfdFlags::NONBLOCK,
        )
        .expect("eventfd");
        let read = wake.try_clone().expect("dup");
        let stop = Arc::new(AtomicBool::new(false));
        let guard_stop = Arc::clone(&stop);
        let guard_wake = Arc::new(wake);
        let joined = std::thread::spawn(move || {
            let _guard = StopGuard {
                stop: guard_stop,
                wake: guard_wake,
            };
            panic!("sampler panic");
        })
        .join();
        assert!(joined.is_err());
        assert!(stop.load(Ordering::Acquire));
        assert!(read_counter(&read) >= 1);
    }

    #[test]
    fn spawn_smoke_uses_the_fixture_tree_and_honours_stop() {
        let fixture = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../crates/kernel/tests/fixtures");
        let mut cfg = config(
            fixture
                .join("cgroupfs")
                .to_str()
                .expect("utf-8 fixture path"),
            16,
        );
        cfg.tick_ms = 100;
        let wake = rustix::event::eventfd(
            0,
            rustix::event::EventfdFlags::CLOEXEC | rustix::event::EventfdFlags::NONBLOCK,
        )
        .expect("eventfd");
        let read = wake.try_clone().expect("dup");
        let stop = Arc::new(AtomicBool::new(false));
        let published = Arc::new(Published::new(0, WALL));
        let joined = spawn(
            cfg,
            Arc::clone(&published),
            wake.try_clone().expect("dup"),
            Arc::clone(&stop),
        )
        .expect("spawn sampler");
        let timeout = rustix::time::Timespec {
            tv_sec: 30,
            tv_nsec: 0,
        };
        let mut polls = [rustix::event::PollFd::new(
            &read,
            rustix::event::PollFlags::IN,
        )];
        assert!(rustix::event::poll(&mut polls, Some(&timeout)).expect("poll") > 0);
        let first = published.load();
        assert!(first.seq() >= 1);
        assert!(
            !labels(&first).contains(&"/state"),
            "parser-only fixtures must not become a walked cgroup row"
        );
        stop.store(true, Ordering::Release);
        signal(&read);
        let deadline = Instant::now() + Duration::from_secs(30);
        while !joined.is_finished() {
            assert!(
                Instant::now() < deadline,
                "sampler thread did not join within 30 s"
            );
            std::thread::sleep(Duration::from_millis(10));
        }
        joined.join().expect("sampler thread");
    }
}
