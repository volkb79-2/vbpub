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
    label_is_usable, CgroupKey, IdentityError as ModelIdentityError, IncarnationRegistry,
    DEFAULT_ACTIVE_MAX,
};
use hostobs_model::metric::{sampler_baseline, Metric, MetricError, MetricRegistry, ValueType};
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
    /// A metric mapping names a cgroup file the kernel does not declare.
    UnmappedCgroupFile(&'static str),
    /// A metric mapping names a host file with no source the sampler can read.
    UnmappedHostSource(&'static str, &'static str),
    /// The configured cgroup root is not a readable cgroup2 tree.
    CgroupRoot {
        /// The configured path, as the operator wrote it.
        path: PathBuf,
        /// Why the root cannot be watched.
        reason: CgroupRootError,
    },
    /// The sampler thread could not be created.
    Spawn(io::Error),
}

impl std::fmt::Display for SamplerError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            SamplerError::Metrics(error) => write!(f, "sampler metrics: {error}"),
            SamplerError::InvalidTickMs => f.write_str("sampler tick_ms must be non-zero"),
            SamplerError::UnmappedCgroupFile(file) => {
                write!(f, "sampler: cgroup file {file} has no declared absence")
            }
            SamplerError::UnmappedHostSource(file, reader) => {
                write!(
                    f,
                    "sampler: host source {file}/{reader} is not a declared fact"
                )
            }
            SamplerError::CgroupRoot { path, reason } => write!(
                f,
                "cgroup_root {}: {reason}; refusing to start",
                path.display()
            ),
            SamplerError::Spawn(error) => write!(f, "cannot start sampler thread: {error}"),
        }
    }
}

impl std::error::Error for SamplerError {}

/// The one file every cgroup2 directory has, the mount root included.
const CGROUP_CONTROLLERS: &str = "cgroup.controllers";

/// The largest `cgroup.controllers` this build reads at start-up. The file lists a kernel's
/// controller names, so a read past this bound is not a controller list.
const CGROUP_CONTROLLERS_MAX_BYTES: usize = 4096;

/// Why the configured `cgroup_root` cannot be watched (HOB-78, D-P5-1).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CgroupRootError {
    /// The path does not exist (or a parent component is not a directory).
    Missing,
    /// The path exists but is not a directory.
    NotADirectory,
    /// The path cannot be inspected: its metadata or its controllers file could not be read.
    Unreadable,
    /// A readable directory that is not a cgroup2 tree: it has no `cgroup.controllers`.
    NotCgroup2,
}

impl std::fmt::Display for CgroupRootError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            CgroupRootError::Missing => f.write_str("does not exist"),
            CgroupRootError::NotADirectory => f.write_str("is not a directory"),
            CgroupRootError::Unreadable => f.write_str("is not readable"),
            CgroupRootError::NotCgroup2 => f.write_str(
                "is not a cgroup2 tree (cgroup.controllers is missing or not a controller list)",
            ),
        }
    }
}

/// Whether a `cgroup.controllers` body is a plausible controller list (D-P5-1's tightening).
///
/// The kernel writes space-separated names, each `[a-z0-9_]` on every version so far. A body
/// that is only whitespace is legal, because a cgroup-namespace root lists no controller.
/// Anything else — a comma-joined list, an upper-case or non-ASCII name, a non-UTF-8 body, a
/// stray text file — is not this marker, so the root is refused `NotCgroup2`.
fn controllers_are_plausible(bytes: &[u8]) -> bool {
    let Ok(text) = std::str::from_utf8(bytes) else {
        return false;
    };
    if text.trim().is_empty() {
        return true;
    }
    text.split_whitespace().all(|name| {
        name.bytes()
            .all(|byte| matches!(byte, b'a'..=b'z' | b'0'..=b'9' | b'_'))
    })
}

/// Refuse a configured cgroup root that cannot be sampled (HOB-78, D-P5-1).
///
/// A root that is absent, unreadable or not a cgroup2 tree yields zero rows on every tick
/// for ever, which is what an empty selection looks like; the `probe.*` metrics live on the
/// root row, so no published fact would say the tree was never there. The check asks the
/// question a plain "does it exist" check would not: every cgroup2 directory, the mount
/// root included, carries `cgroup.controllers`, while a plain directory does not. The marker's
/// SHAPE is checked as well: a cgroup2 marker is a space-separated list of lower-case controller
/// names ([`controllers_are_plausible`]), so a stray or stale file of the right name is refused
/// `NotCgroup2` instead of passing on its name alone. An empty list is legal (a cgroup
/// namespace root), and the names themselves belong to the kernel version, not to this build;
/// the cost of the shape rule is that a future controller whose name leaves that alphabet would
/// be refused at start-up (DESIGN-GUIDE, "Start-up: a cgroup root …").
///
/// A symbolic link is accepted here rather than refused, because every reader this check and
/// the walk use follows one ([`Fs::read`], [`Fs::list`] and the sampler's own row lookups all
/// resolve the path), so refusing a link would make the verdict depend on how the operator
/// spelled a path rather than on the tree it names. The marker read below follows the link and
/// decides: a link to a cgroup2 tree is accepted, a link to a plain directory is `NotCgroup2`.
/// A trailing slash is the same tree spelled differently — `lstat` resolves it — so it changes
/// nothing either way.
fn check_cgroup_root(fs: &impl Fs, root: &Path) -> Result<(), CgroupRootError> {
    match fs.meta(root) {
        Ok(meta) if meta.is_directory || meta.is_symlink => {}
        Ok(_) => return Err(CgroupRootError::NotADirectory),
        // A parent component that is not a directory answers the same as an absent path.
        Err(FsError::NotFound | FsError::NotADirectory) => return Err(CgroupRootError::Missing),
        Err(_) => return Err(CgroupRootError::Unreadable),
    }
    match fs.read(&root.join(CGROUP_CONTROLLERS), CGROUP_CONTROLLERS_MAX_BYTES) {
        Ok(bytes) if controllers_are_plausible(&bytes) => Ok(()),
        // A readable file of the right name whose body is not a controller list is the stray
        // or stale marker the name-only check accepted.
        Ok(_) => Err(CgroupRootError::NotCgroup2),
        Err(FsError::NotFound | FsError::NotAFile | FsError::NotADirectory) => {
            Err(CgroupRootError::NotCgroup2)
        }
        Err(FsError::PermissionDenied | FsError::Io(_)) => Err(CgroupRootError::Unreadable),
        // A read bound is not a controller list either.
        Err(FsError::TooLarge { .. }) => Err(CgroupRootError::NotCgroup2),
        // Defence, not a claim: `Fs::read` cannot return this (`fs.rs`'s trait contract lists
        // `TooLarge` and not `TooManyEntries`, and both implementations honour it). It is named
        // here rather than folded into `Unreadable` so a future `read` that grows a listing
        // refusal is classified where a reader would look for it, instead of silently
        // becoming "the root is unreadable".
        Err(FsError::TooManyEntries { .. }) => Err(CgroupRootError::NotCgroup2),
    }
}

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
    cgroup_files: Vec<(&'static str, Absence)>,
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
        // HOB-78: a wrong root must not be served as an empty tree. Checked first, so the
        // refusal is the first line a start-up failure prints and no other fact is read.
        check_cgroup_root(&fs, &roots.cgroup).map_err(|reason| SamplerError::CgroupRoot {
            path: roots.cgroup.clone(),
            reason,
        })?;
        let registry = sampler_baseline().map_err(SamplerError::Metrics)?;
        let metrics = supported_metrics(&registry)?;
        validate_host_sources(METRIC_MAPPINGS)?;
        let cgroup_files = cgroup_files_for(METRIC_MAPPINGS)?;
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
            cgroup_files,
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
            let snapshot = cgroup::read_cgroup_files(
                &self.fs,
                &row.path,
                &self.cgroup_files,
                Bounds::POLICY,
                &topology,
            );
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
    /// holds and a published percentage is never above 100 (WIRE §4.7). The one exception is
    /// a `u64` sum that saturated: the monotonic fields can then leave `delta_busy` above
    /// `delta_total`, and that interval publishes `reset` instead of a ratio the sums cannot
    /// support (no host produces such a value, but the wire contract is unconditional).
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
        if busy > total {
            // Only a saturated sum reaches this: with monotonic fields `busy <= total`,
            // because `total` contains `busy`. Publishing the ratio would break the
            // never-above-100 contract (WIRE §4.7).
            return missing(Quality::Reset);
        }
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
    /// push (`skipped`) is counted once; the stack empties before the visit bound is spent
    /// (`rows + stack <= cap`, and a row is added only by a candidate that passed the visit
    /// test, so `visits <= cap`), so the `visits >= cap` branch below is defence and no
    /// cgroup is popped past the bound. A subtree below a cgroup the walk never listed is
    /// not counted, which is why `probe.cgroups_skipped` is a lower bound ("at least N"),
    /// as WIRE §4.7 says. A label the model's own rule refuses (`label_is_usable`: longer than
    /// `MAX_LABEL_LEN`, or carrying a control byte) is not expanded either: a descendant's
    /// label inherits either defect, so the subtree cannot be published. A directory whose
    /// name is not valid UTF-8 has no label at all (D-P6A-2): it is counted once and its
    /// subtree is not listed, because no descendant's label could carry the name.
    fn walk(&mut self) -> WalkReport {
        self.registry.begin_round();
        let cap = row_cap(self.cfg.max_rows);
        let mut stack = vec![(self.cgroup_root.clone(), "/".to_string())];
        let mut report = WalkReport {
            // The seeded root is one candidate, so the high water is one even for a tree
            // that is just that directory. Counting after the pop instead would report an
            // empty stack for a walk that never held fewer than one candidate, and the
            // bound would be dead code for the root (F6-1).
            stack_high_water: 1,
            ..WalkReport::default()
        };
        let mut seen = BTreeSet::new();

        while let Some((path, label)) = stack.pop() {
            if report.visits >= cap {
                // Defence, not a live case: `rows + stack <= cap` (see `walk`'s doc) and a row
                // is added only by a candidate that passed this test, so `visits <= cap` holds
                // for every tree and the stack empties before the visit bound is spent. The
                // branch is kept so a future change to the push accounting cannot make the
                // walk silently unbounded; if it ever fires, the cgroup is counted once and
                // its children are not listed.
                report.skipped = report.skipped.saturating_add(1);
                continue;
            }
            report.visits = report.visits.saturating_add(1);
            let publishable = report.rows.len() < cap && label_is_usable(&label);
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
                // A row at the cap and a label the model refuses both stop the descent
                // here: nothing below either one can be published this tick.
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
            // A directory whose name is not UTF-8 has no path label: the wire carries a label
            // as a UTF-8 string and this build publishes no escaped spelling (D-P6A-2). It is
            // counted at the frontier, like a directory the row cap leaves out, and its
            // subtree is not listed: every descendant's label would have to carry the name
            // (HOB-82).
            let mut unlabelled = 0u64;
            directories.retain(|entry| {
                let labelled = entry.label().is_some();
                if !labelled {
                    unlabelled = unlabelled.saturating_add(1);
                }
                labelled
            });
            report.skipped = report.skipped.saturating_add(unlabelled);
            directories.sort_by(|left, right| {
                left.name
                    .as_encoded_bytes()
                    .cmp(right.name.as_encoded_bytes())
            });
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
                let Some(name) = entry.label() else {
                    // `retain` above removed every unlabelled name; count rather than invent
                    // a label if one reaches here anyway.
                    report.skipped = report.skipped.saturating_add(1);
                    continue;
                };
                let mut child_label = String::from(&label);
                if child_label != "/" {
                    child_label.push('/');
                }
                child_label.push_str(name);
                stack.push((path.join(&entry.name), child_label));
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
        .map(|&(_, _, name)| metric_spec(registry, name))
        .collect()
}

/// One mapping row's published facts and column type, read from the registry (HOB-79):
/// the type is a declaration, never a guess from the name.
fn metric_spec(registry: &MetricRegistry, name: &'static str) -> Result<MetricSpec, SamplerError> {
    let metric = registry.get(name).map_err(SamplerError::Metrics)?;
    Ok(MetricSpec {
        name,
        facts: facts(metric),
        value_type: proto_value_type(metric.value_type()),
    })
}

fn facts(metric: Metric) -> MetricFacts {
    MetricFacts {
        unit: metric.unit(),
        kind: metric.kind(),
        scope: metric.scope(),
        source: metric.source(),
    }
}

/// The wire column type of a model value type (the two crates keep their own copies of
/// the vocabulary, HOB-3/HOB-10; this match is total, so a new model variant cannot
/// silently become `u64`).
fn proto_value_type(value_type: ValueType) -> MetricValueType {
    match value_type {
        ValueType::U64 => MetricValueType::U64,
        ValueType::I64 => MetricValueType::I64,
        ValueType::F64 => MetricValueType::F64,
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
        if is_host_file(file) {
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

/// True when a mapping row names a host-wide fact rather than a file under the cgroup root.
fn is_host_file(file: &str) -> bool {
    matches!(
        file,
        "proc.stat" | "loadavg" | "daemon" | "sysfs.zswap" | "sysfs.zswap.debugfs" | "sysfs.ksm"
    )
}

/// Where one mapping row's host-wide fact comes from.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum HostSource {
    /// The host-wide `/proc/stat`, read once per tick.
    ProcStat,
    /// The host-wide `/proc/loadavg`, read once per tick.
    LoadAvg,
    /// The sampler's own counter, with no file to read.
    Counter,
    /// One optional `/sys` fact.
    Sys(sysfs::Fact),
}

/// The source of one mapping row's host-wide fact, or `None` when the row names one this
/// sampler cannot read.
///
/// This is the mapping's only host-source table: [`fill_host`] dispatches on it and the
/// read-set witness derives "what a tick must read" from it, so a row that names an
/// unknown reader is a start-up refusal ([`SamplerError::UnmappedHostSource`]) and never a
/// published column that is absent forever.
fn host_source(file: &str, reader: &str) -> Option<HostSource> {
    match (file, reader) {
        ("proc.stat", _) => Some(HostSource::ProcStat),
        ("loadavg", _) => Some(HostSource::LoadAvg),
        ("daemon", _) => Some(HostSource::Counter),
        ("sysfs.zswap", "enabled") => Some(HostSource::Sys(sysfs::Fact::ZswapEnabled)),
        ("sysfs.zswap", "max_pool_percent") => {
            Some(HostSource::Sys(sysfs::Fact::ZswapMaxPoolPercent))
        }
        ("sysfs.zswap.debugfs", "pool_total_size") => {
            Some(HostSource::Sys(sysfs::Fact::ZswapPoolBytes))
        }
        ("sysfs.zswap.debugfs", "stored_pages") => {
            Some(HostSource::Sys(sysfs::Fact::ZswapStoredBytes))
        }
        ("sysfs.ksm", "run") => Some(HostSource::Sys(sysfs::Fact::KsmRun)),
        ("sysfs.ksm", "pages_sharing") => Some(HostSource::Sys(sysfs::Fact::KsmPagesSharing)),
        _ => None,
    }
}

/// Refuse a compiled mapping whose host row names no readable source.
fn validate_host_sources(mappings: &[MetricMapping]) -> Result<(), SamplerError> {
    for &(file, reader, _) in mappings {
        if is_host_file(file) && host_source(file, reader).is_none() {
            return Err(SamplerError::UnmappedHostSource(file, reader));
        }
    }
    Ok(())
}

/// True when a mapping row names a file [`cgroup::read_cgroup_files`] opens for a cgroup.
///
/// The pressure files are not in the snapshot: `fill_cgroup` reads and parses them itself
/// because they become a different reading shape.
fn is_snapshot_file(file: &str) -> bool {
    !is_host_file(file) && pressure_resource(file).is_none()
}

/// The cgroup files one tick reads, derived from the compiled metric mapping (HOB-76).
///
/// Only a file a mapping row consumes is listed, so a file no registered metric reads is
/// never opened. Each name takes the absence semantics the kernel declares for it; a mapped
/// file the kernel does not declare is a typed start-up refusal, never a silently absent
/// column.
fn cgroup_files_for(
    mappings: &[MetricMapping],
) -> Result<Vec<(&'static str, Absence)>, SamplerError> {
    let mut files: Vec<(&'static str, Absence)> = Vec::new();
    for &(file, _, _) in mappings {
        if !is_snapshot_file(file) || files.iter().any(|(known, _)| *known == file) {
            continue;
        }
        let Some((_, absence)) = cgroup::CGROUP_FILES.iter().find(|(name, _)| *name == file) else {
            return Err(SamplerError::UnmappedCgroupFile(file));
        };
        files.push((file, *absence));
    }
    Ok(files)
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
        let sample = match host_source(file, reader) {
            Some(HostSource::ProcStat) => {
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
            Some(HostSource::LoadAvg) => match &host.loadavg {
                Ok(load) => measured(Value::F64(match reader {
                    "one" => load.one,
                    "five" => load.five,
                    "fifteen" => load.fifteen,
                    _ => continue,
                })),
                Err(error) => missing(error.quality()),
            },
            Some(HostSource::Sys(fact)) => {
                sample_of(sysfs::read_fact(fs, sys, fact, page_bytes, Bounds::POLICY))
            }
            Some(HostSource::Counter) | None => continue,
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
    use std::collections::BTreeSet;
    use std::path::{Path, PathBuf};
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::{Arc, Mutex};
    use std::time::{Duration, Instant};

    use hostobs_kernel::fs::{Entry, Fs, FsError, MemFs, Meta, RealFs};
    use hostobs_model::identity::Incarnation;
    use hostobs_model::metric::MetricRegistry;
    use hostobs_model::quality::Quality;

    use super::{
        advance_deadline, cgroup_files_for, check_cgroup_root, host_source, is_host_file,
        is_snapshot_file, metric_spec, pressure_resource, proto_value_type, publish, signal, spawn,
        supported_metrics, validate_host_sources, CgroupRootError, HostSource, MetricMapping,
        Published, Sampler, SamplerConfig, SamplerError, StopGuard, Tick, Timeline,
        CGROUP_CONTROLLERS_MAX_BYTES, METRIC_MAPPINGS,
    };
    use hostobs_kernel::clock::{Clock, ManualClock};
    use hostobs_kernel::procfs::{self, Proc, Roots};
    use hostobs_kernel::sysfs::{Fact, Switch};
    use hostobs_model::metric::{sampler_baseline, MetricKind, Scope, Source, Unit, ValueType};
    use hostobs_proto::dict::Entry as DictEntry;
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
        // Every tree these tests build is a cgroup2 fixture for the start-up check (HOB-78):
        // a plain directory is refused, so the helper stamps the one file that makes the
        // root a tree. The check's own cases construct `Sampler::new` directly.
        let mut fs = fs;
        fs.file(
            format!("{root}/cgroup.controllers"),
            "cpu memory pids\n",
            99_000,
        );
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
        fs.file("/cg/cgroup.controllers", "cpu memory pids\n", 12);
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

    #[test]
    fn a_value_type_comes_from_the_declaration_not_from_the_metric_name() {
        // The removed `value_type(name)` returned U64 for every name outside a hand list
        // of `_pct`/`avg10`/load names. The sampler now reads the declaration, so a metric
        // whose name says nothing about a fraction publishes the declared F64: this kills
        // the name-derived function (HOB-79).
        let mut registry = MetricRegistry::new();
        registry
            .declare(
                "test.rate",
                MetricKind::Gauge,
                Unit::Ratio,
                Scope::Host,
                Source::ProcFs,
                ValueType::F64,
            )
            .expect("declare a crafted metric");
        let spec = metric_spec(&registry, "test.rate").expect("the declared metric's spec");
        assert_eq!(
            spec.value_type,
            hostobs_proto::dict::MetricValueType::F64,
            "the declared type is published, not a guess from `test.rate`"
        );
    }

    #[test]
    fn every_published_column_carries_the_registrys_value_type() {
        // The sampler's table and the model's table cannot disagree: every registered
        // metric that is published has a column whose type is its declaration's, and a
        // newly registered metric inherits its declared type instead of a guess. `filled`
        // publishing every mapped column (many as an absence) is what makes this total.
        let registry = sampler_baseline().expect("the compiled metric baseline is valid");
        let mut sampler = sampler(filled(), "/cg", 16, 64);
        let tick = sampler.tick();
        let mut checked = 0;
        for metric in registry.metrics() {
            if metric.source() == Source::Derived {
                // WIRE §4.7: derived metrics are not produced, so they publish no column.
                assert!(
                    tick.metric_column(metric.name()).is_none(),
                    "{} is derived and publishes no column",
                    metric.name()
                );
                continue;
            }
            let (_, column) = tick.metric_column(metric.name()).unwrap_or_else(|| {
                panic!("{} is registered but publishes no column", metric.name())
            });
            assert_eq!(
                column.value_type,
                proto_value_type(metric.value_type()),
                "{} publishes its declared type",
                metric.name()
            );
            checked += 1;
        }
        assert_eq!(
            checked,
            registry.len() - 1,
            "one column per registered metric, minus the one derived name"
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
    }

    #[test]
    fn cpu_busy_pct_never_publishes_a_percentage_above_one_hundred() {
        // `idle` and `iowait` both fall by 40 while `user` grows by 100: busy rises
        // 100 -> 200 and total rises only 300 -> 320. A sum comparison published
        // 100/20 = 500 %, a value the column's contract cannot mean.
        let mut falling = sampler(
            proc_stat_tree("cpu 100 0 0 100 100 0 0 0 0 0\nctxt 1\n"),
            "/cg",
            16,
            64,
        );
        falling.tick();
        falling.fs = proc_stat_tree("cpu 200 0 0 60 60 0 0 0 0 0\nctxt 2\n");
        let tick = falling.tick();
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

        // A second way the percentage could exceed 100: `u64::MAX` in one field makes
        // `busy` and `total` both saturate, so the monotonic fields leave delta_busy above
        // delta_total. No host produces the value, but the contract is unconditional and
        // the sums are the only arithmetic that can break it.
        let mut saturated = sampler(
            proc_stat_tree("cpu 10 0 0 100 100 0 0 0 0 0\nctxt 1\n"),
            "/cg",
            16,
            64,
        );
        saturated.tick();
        saturated.fs = proc_stat_tree("cpu 18446744073709551615 0 0 100 100 0 0 0 0 0\nctxt 2\n");
        let tick = saturated.tick();
        let (bits, quality) = value(&tick, "cpu.busy_pct", 0);
        assert_eq!(
            quality,
            Quality::Reset.code(),
            "a saturated sum is not an interval"
        );
        assert!(
            quality != Quality::Ok.code() || f64::from_bits(bits) <= 100.0,
            "a saturated sum never publishes a percentage above 100 % either"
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
        sampler.fs = proc_stat_tree("cpu 40 0 20 120 10 0 0 0 0 0\nctxt 2\n");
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
    fn a_cgroup_root_that_is_not_a_cgroup2_tree_is_a_startup_refusal() {
        // HOB-78, D-P5-1: a wrong root must be refused, never served as an empty tree for
        // ever. Kills the mutant that skips the check: a plain directory then starts a
        // sampler whose every tick has zero rows, which is what an empty selection looks
        // like and what no published fact distinguishes (`probe.*` lives on the root row).
        let new = |fs: MemFs, root: &str| {
            Sampler::new(
                fs,
                Roots {
                    proc: "/proc".into(),
                    sys: "/sys".into(),
                    cgroup: PathBuf::from(root),
                },
                ManualClock::new(timeline(), 100, WALL),
                config(root, 16),
                64,
            )
        };

        // An absent path, and a path that is not a directory.
        assert!(matches!(
            new(MemFs::new(), "/cg"),
            Err(SamplerError::CgroupRoot {
                reason: CgroupRootError::Missing,
                ..
            })
        ));
        let mut file = MemFs::new();
        file.file("/cg", "not a directory", 1);
        assert!(matches!(
            new(file, "/cg"),
            Err(SamplerError::CgroupRoot {
                reason: CgroupRootError::NotADirectory,
                ..
            })
        ));

        // The witness: a readable directory that an exists-only check would accept, and
        // which the sampler would walk to zero rows on every tick.
        let mut plain = MemFs::new();
        plain.directory("/cg", 1);
        plain.file("/cg/cpu.stat", "usage_usec 1\n", 2);
        assert!(matches!(
            new(plain, "/cg"),
            Err(SamplerError::CgroupRoot {
                reason: CgroupRootError::NotCgroup2,
                ..
            })
        ));

        // The accepted shape: a directory carrying the cgroup2 marker, which is what a
        // real cgroup2 tree, a namespace root and a subtree all have.
        let mut tree = MemFs::new();
        tree.directory("/cg", 1);
        tree.file("/cg/cgroup.controllers", "cpu memory pids\n", 2);
        assert!(
            new(tree, "/cg").is_ok(),
            "a readable cgroup2 tree is accepted"
        );

        // The marker's SHAPE, not only its name (D-P5-1's tightening): a stray or stale file of
        // the right name whose body is not a controller list is refused. The name-only check
        // accepted all of these, which is most of the misconfiguration risk the check exists for.
        for body in [
            "CPU memory\n",
            "cpu,memory\n",
            "cpu_memory-nope\n",
            "cpu\u{00e9}\n",
        ] {
            let mut stray = MemFs::new();
            stray.directory("/cg", 1);
            stray.file("/cg/cgroup.controllers", body, 2);
            assert!(
                matches!(
                    new(stray, "/cg"),
                    Err(SamplerError::CgroupRoot {
                        reason: CgroupRootError::NotCgroup2,
                        ..
                    })
                ),
                "{body:?} is not a controller list"
            );
        }
        let mut not_utf8 = MemFs::new();
        not_utf8.directory("/cg", 1);
        not_utf8.file("/cg/cgroup.controllers", vec![0xff_u8, 0xfe], 2);
        assert!(
            matches!(
                new(not_utf8, "/cg"),
                Err(SamplerError::CgroupRoot {
                    reason: CgroupRootError::NotCgroup2,
                    ..
                })
            ),
            "a non-UTF-8 body is not a controller list"
        );
        // The empty list stays legal: a cgroup-namespace root lists no controller.
        let mut namespace = MemFs::new();
        namespace.directory("/cg", 1);
        namespace.file("/cg/cgroup.controllers", "", 2);
        assert!(
            new(namespace, "/cg").is_ok(),
            "the empty list is a namespace root"
        );

        // The 4 KiB bound, both sides of it: a marker exactly at the bound is a controller list,
        // one byte past it is not. The two cases pin the constant in both directions — raising it
        // lets the oversized marker through, lowering it refuses the legal one — so the bound
        // cannot be changed without a failing test while CHANGES, DESIGN-GUIDE and PROBE-PROCESS
        // keep stating it.
        // A controller list exactly at the bound: 1024 `cpu` tokens (`cpu ` is four bytes), so
        // the shape check accepts it and the bound is the only limit in play. A run of one
        // character would pass the alphabet test as a single token and say nothing about shape.
        let mut plausible = Vec::new();
        while plausible.len() < CGROUP_CONTROLLERS_MAX_BYTES {
            plausible.extend_from_slice(b"cpu ");
        }
        let mut at_bound = MemFs::new();
        at_bound.directory("/cg", 1);
        at_bound.file("/cg/cgroup.controllers", plausible.clone(), 2);
        assert!(
            new(at_bound, "/cg").is_ok(),
            "a marker exactly at the {CGROUP_CONTROLLERS_MAX_BYTES}-byte bound is read"
        );
        plausible.push(b'x');
        let mut past_bound = MemFs::new();
        past_bound.directory("/cg", 1);
        past_bound.file("/cg/cgroup.controllers", plausible, 2);
        assert!(
            matches!(
                new(past_bound, "/cg"),
                Err(SamplerError::CgroupRoot {
                    reason: CgroupRootError::NotCgroup2,
                    ..
                })
            ),
            "one byte past the bound is not a controller list"
        );

        // One stderr line, naming the configured path (D-P5-1's exit-2 line).
        let message = SamplerError::CgroupRoot {
            path: PathBuf::from("/etc/not-cgroup"),
            reason: CgroupRootError::NotCgroup2,
        }
        .to_string();
        assert_eq!(
            message,
            "cgroup_root /etc/not-cgroup: is not a cgroup2 tree (cgroup.controllers is \
             missing or not a controller list); refusing to start"
        );
        assert!(!message.contains('\n'));
    }

    #[test]
    fn the_committed_cgroup_fixture_tree_passes_the_check_through_real_fs() {
        // The production `Fs` implementation, not just `MemFs`: the committed kernel
        // fixture is a real directory tree with the cgroup2 marker, and the plain fixture
        // directory beside it is refused by the same check.
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../crates/kernel/tests/fixtures/cgroupfs");
        check_cgroup_root(&RealFs::new(), &root).expect("a committed cgroup2 fixture tree");
        let plain = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../crates/kernel/tests/fixtures/proc");
        assert_eq!(
            check_cgroup_root(&RealFs::new(), &plain),
            Err(CgroupRootError::NotCgroup2),
            "a readable directory without cgroup.controllers is refused"
        );
    }

    #[test]
    fn an_unreadable_cgroup_root_is_refused() {
        // The `Unreadable` arm (`sampler.rs`: a metadata or marker-read failure that is neither
        // "absent" nor "not a directory") had no witness: CHANGES and the fix commit claimed
        // the four states while only two were constructed. It is witnessed through `RealFs`
        // with a mode-000 path, because `MemFs` cannot refuse a read at all — and adding an
        // error-injection seam to a fixture tree every other test uses would be a wider change
        // than the branch it witnesses. Both spellings of the failure are here: an unreadable
        // marker under a readable root, and an unreadable root (the marker's own lookup then
        // fails with `EACCES`).
        //
        // PREMISE: the lane image runs as an unprivileged uid (1003), so `000` really denies
        // the read. Under a root uid it would not, and this test fails with the message below,
        // which is the honest answer: the branch is then unreachable by permission at all.
        let fs = RealFs::new();
        let temp = hostobs_store::fsio::testdir::TempDir::new("sampler-cgroup-unreadable");
        temp.mkdir("tree");
        temp.write_file("tree/cgroup.controllers", b"cpu memory pids\n");
        temp.chmod("tree/cgroup.controllers", 0o000);
        assert_eq!(
            check_cgroup_root(&fs, &temp.at("tree")),
            Err(CgroupRootError::Unreadable),
            "an unreadable marker is not a controller list this build can read"
        );

        temp.mkdir("closed");
        temp.write_file("closed/cgroup.controllers", b"cpu memory pids\n");
        temp.chmod("closed", 0o000);
        assert_eq!(
            check_cgroup_root(&fs, &temp.at("closed")),
            Err(CgroupRootError::Unreadable),
            "a root this build cannot read is not a directory it can sample"
        );
        // The message states the state, not a guess about the cause.
        assert_eq!(CgroupRootError::Unreadable.to_string(), "is not readable");
    }

    #[test]
    fn a_symlink_cgroup_root_is_judged_by_the_tree_it_names() {
        // P-5's blocking finding: `RealFs::meta` is `lstat`, so a `cgroup_root` that *is* a
        // link to a real cgroup2 tree was refused "is not a directory" — a false line about
        // a path every reader follows, and one the demo tools' `Path.is_dir()` preflight
        // accepts. The verdict must be a fact about the tree, never about the spelling.
        //
        // Through `RealFs`, and through the scratch helper rather than a raw `symlink(2)`:
        // `tools/check-lints.py` refuses that token outside the store's write path, so the
        // only legal way to make a link in this tree is the helper that owns the write.
        let temp = hostobs_store::fsio::testdir::TempDir::new("sampler-cgroup-link");
        temp.mkdir("tree");
        temp.write_file("tree/cgroup.controllers", b"cpu memory pids\n");
        let tree = temp.at("tree");
        let link = temp.at("link-to-tree");
        temp.symlink_to("link-to-tree", &tree);
        assert_eq!(
            check_cgroup_root(&RealFs::new(), &link),
            Ok(()),
            "a link to a cgroup2 tree names a tree this build can sample"
        );
        let slashed = PathBuf::from(format!("{}/", link.display()));
        assert_eq!(
            check_cgroup_root(&RealFs::new(), &slashed),
            Ok(()),
            "the trailing-slash spelling of the same link is the same tree"
        );

        // A link to a plain directory is refused for what it names, not for being a link:
        // the marker is missing, which is the answer a plain directory gets at any spelling.
        temp.mkdir("plain");
        let plain = temp.at("plain");
        temp.symlink_to("link-to-plain", &plain);
        assert_eq!(
            check_cgroup_root(&RealFs::new(), &temp.at("link-to-plain")),
            Err(CgroupRootError::NotCgroup2),
            "a link to a directory with no marker is not a cgroup2 tree"
        );

        // A link to a regular file resolves to the file, and `<file>/cgroup.controllers`
        // does not exist: `NotCgroup2`, never a claim that the path is not a directory.
        temp.write_file("file", b"not a tree\n");
        temp.symlink_to("link-to-file", &temp.at("file"));
        assert_eq!(
            check_cgroup_root(&RealFs::new(), &temp.at("link-to-file")),
            Err(CgroupRootError::NotCgroup2),
            "a link to a file is not a cgroup2 tree either"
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
        assert_eq!(
            report.visits, 4,
            "the walk visits exactly the cap: the figures the changelog states"
        );
        assert_eq!(
            report.stack_high_water, 3,
            "the stack's widest point is the root's three pushed candidates"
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
        assert_eq!(
            report.stack_high_water, 1,
            "a chain holds one candidate at a time, never more than the cap"
        );
    }

    #[test]
    fn the_high_water_counts_the_cgroup_the_walk_starts_with() {
        // F6-1: a tree of one cgroup is the case a post-pop measurement cannot see, because
        // the seed is popped before anything is pushed. The walk must count what it starts
        // with, so the stack bound is not dead code for the root.
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        let mut sampler = sampler(fs, "/cg", 3, 64);
        let report = sampler.walk();
        assert_eq!(report.visits, 1, "only the root is visited");
        assert_eq!(report.rows.len(), 1, "only the root is published");
        assert_eq!(report.skipped, 0, "nothing is left out");
        assert_eq!(
            report.stack_high_water, 1,
            "the walk holds one candidate from its seed push to its only pop"
        );
    }

    #[test]
    fn a_cgroup_name_that_is_not_utf8_is_counted_once_and_never_invented() {
        use std::ffi::OsString;
        use std::os::unix::ffi::OsStringExt;

        // D-P6A-2: a path label is a UTF-8 wire string, so a directory whose name is not
        // valid UTF-8 has no label. The walk counts it once and does not descend; neither a
        // lossy (`bad\u{FFFD}name`) nor an escaped spelling is published or addressed.
        //
        // Kills two mutants: the old `to_string_lossy` name, which pushed a spelling the
        // tree does not hold (the listing then names a path no filesystem has, and the
        // count is two: the failed identity and the failed listing), and a fix that counted
        // the directory but still descended into its invented path.
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.file("/cg/cgroup.controllers", "cpu memory pids\n", 900);
        fs.directory("/cg/good", 2);
        let raw = OsString::from_vec(b"bad\xffname".to_vec());
        fs.directory(PathBuf::from("/cg").join(&raw), 3);
        let mut sampler = Sampler::new(
            CountingFs::new(fs),
            Roots {
                proc: "/proc".into(),
                sys: "/sys".into(),
                cgroup: "/cg".into(),
            },
            ManualClock::new(timeline(), 100, WALL),
            config("/cg", 16),
            64,
        )
        .expect("the compiled metric baseline is valid");
        let tick = sampler.tick();
        assert_eq!(
            labels(&tick),
            ["/", "/good"],
            "only the cgroup whose name is a UTF-8 label is published"
        );
        assert_eq!(
            value(&tick, "probe.cgroups_skipped", 0).0,
            1,
            "the nameless cgroup is counted once, at the frontier"
        );
        assert!(
            labels(&tick)
                .iter()
                .all(|label| !label.contains('\u{FFFD}') && !label.contains("bad")),
            "no lossy and no escaped spelling of the name is published"
        );
        let lists: Vec<String> = sampler
            .fs
            .lists()
            .iter()
            .map(|path| path.display().to_string())
            .collect();
        assert_eq!(
            lists,
            ["/cg", "/cg/good"],
            "the walk never lists a path it cannot label, so it never descends into one"
        );
    }

    #[test]
    fn a_cgroup_name_with_a_control_byte_is_counted_once_and_never_listed() {
        // F6-2: the name is valid UTF-8 with a control byte, so a length-only publishable
        // test accepts it. `observe` then refuses the label through the model's own rule
        // (`validate_text`, the rule `Label::new` applies), so nothing is published — but
        // the walk would still list that directory and descend into it for nothing, and
        // count the name and its child as two skipped cgroups instead of one. The walk asks
        // the same predicate (`identity::label_is_usable`), so the name stops at the parent's
        // frontier: it is counted once and neither listed nor descended.
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        // The root must be a cgroup2 tree for the start-up check (HOB-78, D-P5-1), and this
        // test builds its sampler directly rather than through the `sampler` helper.
        fs.file("/cg/cgroup.controllers", "cpu memory pids\n", 5);
        fs.directory("/cg/good", 2);
        fs.directory("/cg/bad\nname", 3);
        fs.directory("/cg/bad\nname/child", 4);
        let mut sampler = Sampler::new(
            CountingFs::new(fs),
            Roots {
                proc: "/proc".into(),
                sys: "/sys".into(),
                cgroup: "/cg".into(),
            },
            ManualClock::new(timeline(), 100, WALL),
            config("/cg", 16),
            64,
        )
        .expect("the compiled metric baseline is valid");
        let tick = sampler.tick();
        assert_eq!(
            labels(&tick),
            ["/", "/good"],
            "a control-byte name is not published"
        );
        assert_eq!(
            value(&tick, "probe.cgroups_skipped", 0).0,
            1,
            "it is counted once, at the frontier"
        );
        let lists: Vec<String> = sampler
            .fs
            .lists()
            .iter()
            .map(|path| path.display().to_string())
            .collect();
        assert_eq!(
            lists,
            ["/cg", "/cg/good"],
            "the walk never lists a name the model refuses, so it never descends into one"
        );
    }

    /// The fixture the rendered-tick golden pins: every file a published column reads has a
    /// valid content, and the tree has two rows (the root and one child) so a row-scoped fact
    /// and a root-row fact are both visible.
    fn golden_tree() -> MemFs {
        let mut fs = MemFs::new();
        fs.directory("/cg", 1);
        fs.file("/cg/cgroup.freeze", "1\n", 2);
        fs.file("/cg/cgroup.events", "populated 1\nfrozen 1\n", 3);
        fs.file("/cg/cpu.max", "50000 100000\n", 4);
        fs.file(
            "/cg/cpu.stat",
            "usage_usec 5000\nuser_usec 3000\nsystem_usec 2000\n",
            5,
        );
        fs.file("/cg/memory.current", "4096\n", 6);
        fs.file("/cg/memory.stat", "anon 1000\nfile 2000\n", 7);
        fs.file("/cg/memory.events", "oom 0\noom_kill 1\n", 8);
        fs.file("/cg/memory.events.local", "oom 0\noom_kill 2\n", 9);
        fs.file("/cg/memory.swap.current", "8192\n", 10);
        fs.file("/cg/pids.current", "3\n", 11);
        fs.file("/cg/io.stat", "8:0 rbytes=5 wbytes=6 rios=7 wios=8\n", 12);
        fs.file(
            "/cg/cpu.pressure",
            "some avg10=1.00 avg60=0.50 avg300=0.20 total=5000\n\
             full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
            13,
        );
        fs.file(
            "/cg/memory.pressure",
            "some avg10=2.00 avg60=1.00 avg300=0.50 total=6000\n\
             full avg10=0.10 avg60=0.05 avg300=0.01 total=100\n",
            14,
        );
        fs.file(
            "/cg/io.pressure",
            "some avg10=3.00 avg60=1.50 avg300=0.75 total=7000\n\
             full avg10=0.20 avg60=0.10 avg300=0.02 total=200\n",
            15,
        );
        fs.directory("/cg/a.slice", 16);
        fs.file(
            "/cg/a.slice/cpu.stat",
            "usage_usec 200\nuser_usec 100\nsystem_usec 100\n",
            17,
        );
        fs.file("/cg/a.slice/memory.current", "512\n", 18);
        fs.directory("/proc/self", 19);
        fs.file("/proc/self/auxv", auxv(4096), 20);
        fs.file("/proc/stat", GOLDEN_STAT, 21);
        fs.file("/proc/loadavg", "0.50 0.40 0.30 1/10 20\n", 22);
        fs.file("/sys/module/zswap/parameters/enabled", "Y\n", 23);
        fs.file("/sys/module/zswap/parameters/max_pool_percent", "20\n", 24);
        fs.file("/sys/kernel/debug/zswap/pool_total_size", "8192\n", 25);
        fs.file("/sys/kernel/debug/zswap/stored_pages", "3\n", 26);
        fs.file("/sys/kernel/mm/ksm/run", "1\n", 27);
        fs.file("/sys/kernel/mm/ksm/pages_sharing", "42\n", 28);
        fs
    }

    /// The first `/proc/stat` reading (`busy` 20 of `total` 100).
    const GOLDEN_STAT: &str =
        "cpu 10 0 10 80 0 0 0 0 0 0\nctxt 11\nprocesses 12\nprocs_running 13\nprocs_blocked 14\nbtime 1000\n";

    /// The second reading (`busy` 40 of `total` 200), so the rendered tick has a measured
    /// `cpu.busy_pct` and its exact bits are pinned.
    const SECOND_STAT: &str =
        "cpu 20 0 20 160 0 0 0 0 0 0\nctxt 21\nprocesses 22\nprocs_running 23\nprocs_blocked 24\nbtime 1000\n";

    /// A stable text projection of what a tick publishes: the header facts, the dictionary
    /// entities, the rows, and every column's metric name, declared kind and type, and the
    /// raw value bits and quality code of every row.
    ///
    /// Values are their `u64` bits (`f64` cells included) because a percentage's bits, not
    /// its formatting, are the contract: a clean interval must stay bit-identical. The
    /// projection is the HOB-76 witness — it is compared byte for byte with the rendering
    /// captured from the tree before `read_cgroup_files`/`read_host` were cut back to the
    /// files a tick publishes.
    fn render(tick: &Tick) -> String {
        let data = tick.data();
        let header = &data.header;
        let mut out = format!(
            "header seq={} epoch={} mono_start_ns={} mono_end_ns={} boot_ns={} real_ns={} n_rows={} dict_gen={}\n",
            header.seq,
            header.epoch,
            header.mono_start_ns,
            header.mono_end_ns,
            header.boot_ns,
            header.real_ns,
            header.n_rows,
            header.dict_gen,
        );
        for (index, entry) in data.entries.iter().enumerate() {
            match entry {
                DictEntry::Entity { inc, label } => {
                    out.push_str(&format!("entry {index} entity inc={inc} label={label}\n"));
                }
                DictEntry::Metric { name, .. } => {
                    out.push_str(&format!("entry {index} metric {name}\n"));
                }
                DictEntry::Label { kind, source, text } => {
                    out.push_str(&format!("entry {index} label {kind}/{source} {text}\n"));
                }
                DictEntry::Free { text } => {
                    out.push_str(&format!("entry {index} free {text}\n"));
                }
            }
        }
        for (index, row) in data.rows.iter().enumerate() {
            out.push_str(&format!(
                "row {index} ent={} t_off_us={}\n",
                row.ent, row.t_off_us
            ));
        }
        for column in &data.columns {
            let Some(DictEntry::Metric { name, .. }) = data.entries.get(column.metric as usize)
            else {
                continue;
            };
            out.push_str(&format!(
                "column {name} kind={} type={} values={:?} quality={:?}\n",
                column.kind.code(),
                column.value_type.name(),
                column.values,
                column.quality,
            ));
        }
        out
    }

    /// Every published column's value and quality for a full tick, captured before
    /// `read_cgroup_files` stopped reading `cpu.weight`, `memory.max` and `pids.max` and
    /// `read_host` stopped reading `/proc/meminfo`, `/proc/vmstat` and the host-wide
    /// `/proc/pressure/*` files (HOB-76).
    const RENDERED_TICK_GOLDEN: &str = "\
        header seq=2 epoch=11 mono_start_ns=100 mono_end_ns=100 boot_ns=100 real_ns=1700000000000000000 n_rows=2 dict_gen=0\n\
        entry 0 entity inc=1 label=/\n\
        entry 1 entity inc=2 label=/a.slice\n\
        entry 2 metric cgroup.freeze\n\
        entry 3 metric cgevents.frozen\n\
        entry 4 metric cgevents.populated\n\
        entry 5 metric limit.cpu.max.quota\n\
        entry 6 metric limit.cpu.max.period\n\
        entry 7 metric cpu.usage_usec\n\
        entry 8 metric cpu.user_usec\n\
        entry 9 metric cpu.system_usec\n\
        entry 10 metric mem.current\n\
        entry 11 metric mem.anon\n\
        entry 12 metric mem.file\n\
        entry 13 metric mem.swap_current\n\
        entry 14 metric pids.current\n\
        entry 15 metric io.rbytes\n\
        entry 16 metric io.wbytes\n\
        entry 17 metric io.rios\n\
        entry 18 metric io.wios\n\
        entry 19 metric io.dbytes\n\
        entry 20 metric io.dios\n\
        entry 21 metric io.cost.usage\n\
        entry 22 metric io.cost.wait\n\
        entry 23 metric io.cost.indelay\n\
        entry 24 metric io.cost.vrate\n\
        entry 25 metric memev.oom_kill\n\
        entry 26 metric memevl.oom_kill\n\
        entry 27 metric psi.cpu.some.avg10\n\
        entry 28 metric psi.cpu.full.avg10\n\
        entry 29 metric psi.cpu.some.total\n\
        entry 30 metric psi.cpu.full.total\n\
        entry 31 metric psi.memory.some.avg10\n\
        entry 32 metric psi.memory.full.avg10\n\
        entry 33 metric psi.memory.some.total\n\
        entry 34 metric psi.memory.full.total\n\
        entry 35 metric psi.io.some.avg10\n\
        entry 36 metric psi.io.full.avg10\n\
        entry 37 metric psi.io.some.total\n\
        entry 38 metric psi.io.full.total\n\
        entry 39 metric host.ctxt\n\
        entry 40 metric host.forks\n\
        entry 41 metric host.procs_running\n\
        entry 42 metric host.procs_blocked\n\
        entry 43 metric cpu.busy_pct\n\
        entry 44 metric host.load1\n\
        entry 45 metric host.load5\n\
        entry 46 metric host.load15\n\
        entry 47 metric zswap.enabled\n\
        entry 48 metric zswap.max_pool_percent\n\
        entry 49 metric zswap.pool_bytes\n\
        entry 50 metric zswap.stored_bytes\n\
        entry 51 metric ksm.run\n\
        entry 52 metric ksm.pages_sharing\n\
        entry 53 metric probe.cgroups_skipped\n\
        entry 54 metric probe.ticks_skipped\n\
        row 0 ent=0 t_off_us=0\n\
        row 1 ent=1 t_off_us=0\n\
        column cgroup.freeze kind=2 type=u64 values=[1, 0] quality=[0, 6]\n\
        column cgevents.frozen kind=2 type=u64 values=[1, 0] quality=[0, 6]\n\
        column cgevents.populated kind=2 type=u64 values=[1, 0] quality=[0, 6]\n\
        column limit.cpu.max.quota kind=0 type=u64 values=[50000, 0] quality=[0, 6]\n\
        column limit.cpu.max.period kind=0 type=u64 values=[100000, 0] quality=[0, 1]\n\
        column cpu.usage_usec kind=1 type=u64 values=[5000, 200] quality=[0, 0]\n\
        column cpu.user_usec kind=1 type=u64 values=[3000, 100] quality=[0, 0]\n\
        column cpu.system_usec kind=1 type=u64 values=[2000, 100] quality=[0, 0]\n\
        column mem.current kind=0 type=u64 values=[4096, 512] quality=[0, 0]\n\
        column mem.anon kind=0 type=u64 values=[1000, 0] quality=[0, 1]\n\
        column mem.file kind=0 type=u64 values=[2000, 0] quality=[0, 1]\n\
        column mem.swap_current kind=0 type=u64 values=[8192, 0] quality=[0, 1]\n\
        column pids.current kind=0 type=u64 values=[3, 0] quality=[0, 1]\n\
        column io.rbytes kind=1 type=u64 values=[0, 0] quality=[7, 1]\n\
        column io.wbytes kind=1 type=u64 values=[0, 0] quality=[7, 1]\n\
        column io.rios kind=1 type=u64 values=[0, 0] quality=[7, 1]\n\
        column io.wios kind=1 type=u64 values=[0, 0] quality=[7, 1]\n\
        column io.dbytes kind=1 type=u64 values=[0, 0] quality=[7, 1]\n\
        column io.dios kind=1 type=u64 values=[0, 0] quality=[7, 1]\n\
        column io.cost.usage kind=1 type=u64 values=[0, 0] quality=[7, 1]\n\
        column io.cost.wait kind=1 type=u64 values=[0, 0] quality=[7, 1]\n\
        column io.cost.indelay kind=1 type=u64 values=[0, 0] quality=[7, 1]\n\
        column io.cost.vrate kind=0 type=f64 values=[0, 0] quality=[7, 1]\n\
        column memev.oom_kill kind=1 type=u64 values=[1, 0] quality=[0, 1]\n\
        column memevl.oom_kill kind=1 type=u64 values=[2, 0] quality=[0, 1]\n\
        column psi.cpu.some.avg10 kind=0 type=f64 values=[4607182418800017408, 0] quality=[0, 6]\n\
        column psi.cpu.full.avg10 kind=0 type=f64 values=[0, 0] quality=[0, 6]\n\
        column psi.cpu.some.total kind=1 type=u64 values=[5000, 0] quality=[0, 6]\n\
        column psi.cpu.full.total kind=1 type=u64 values=[0, 0] quality=[0, 6]\n\
        column psi.memory.some.avg10 kind=0 type=f64 values=[4611686018427387904, 0] quality=[0, 6]\n\
        column psi.memory.full.avg10 kind=0 type=f64 values=[4591870180066957722, 0] quality=[0, 6]\n\
        column psi.memory.some.total kind=1 type=u64 values=[6000, 0] quality=[0, 6]\n\
        column psi.memory.full.total kind=1 type=u64 values=[100, 0] quality=[0, 6]\n\
        column psi.io.some.avg10 kind=0 type=f64 values=[4613937818241073152, 0] quality=[0, 6]\n\
        column psi.io.full.avg10 kind=0 type=f64 values=[4596373779694328218, 0] quality=[0, 6]\n\
        column psi.io.some.total kind=1 type=u64 values=[7000, 0] quality=[0, 6]\n\
        column psi.io.full.total kind=1 type=u64 values=[200, 0] quality=[0, 6]\n\
        column host.ctxt kind=1 type=u64 values=[21, 0] quality=[0, 1]\n\
        column host.forks kind=1 type=u64 values=[22, 0] quality=[0, 1]\n\
        column host.procs_running kind=0 type=u64 values=[23, 0] quality=[0, 1]\n\
        column host.procs_blocked kind=0 type=u64 values=[24, 0] quality=[0, 1]\n\
        column cpu.busy_pct kind=0 type=f64 values=[4626322717216342016, 0] quality=[0, 1]\n\
        column host.load1 kind=0 type=f64 values=[4602678819172646912, 0] quality=[0, 1]\n\
        column host.load5 kind=0 type=f64 values=[4600877379321698714, 0] quality=[0, 1]\n\
        column host.load15 kind=0 type=f64 values=[4599075939470750515, 0] quality=[0, 1]\n\
        column zswap.enabled kind=2 type=u64 values=[1, 0] quality=[0, 1]\n\
        column zswap.max_pool_percent kind=0 type=u64 values=[20, 0] quality=[0, 1]\n\
        column zswap.pool_bytes kind=0 type=u64 values=[8192, 0] quality=[0, 1]\n\
        column zswap.stored_bytes kind=0 type=u64 values=[12288, 0] quality=[0, 1]\n\
        column ksm.run kind=2 type=u64 values=[1, 0] quality=[0, 1]\n\
        column ksm.pages_sharing kind=0 type=u64 values=[42, 0] quality=[0, 1]\n\
        column probe.cgroups_skipped kind=0 type=u64 values=[0, 0] quality=[0, 1]\n\
        column probe.ticks_skipped kind=1 type=u64 values=[0, 0] quality=[0, 1]\n\
        ";

    #[test]
    fn a_full_tick_renders_byte_for_byte_the_tick_the_read_cut_back_left() {
        let mut sampler = sampler(golden_tree(), "/cg", 16, 64);
        // The warm-up tick is the tick the golden follows: it advances the sampler's
        // interval state, so the second tick carries a measured `cpu.busy_pct`. Its own
        // projection is deliberately not compared with itself — a comparison that cannot
        // fail is worse than none (F6-4); the golden is the assertion.
        let _ = sampler.tick();
        let mut second = golden_tree();
        second.file("/proc/stat", SECOND_STAT, 21);
        sampler.fs = second;
        let tick = sampler.tick();
        assert_eq!(
            render(&tick),
            RENDERED_TICK_GOLDEN,
            "no published column lost its value when the unread files were cut"
        );
    }

    #[test]
    fn the_cgroup_file_list_is_derived_from_the_metric_mapping_and_refuses_an_unknown_name() {
        let files: Vec<&str> = cgroup_files_for(METRIC_MAPPINGS)
            .expect("the compiled mapping names only declared files")
            .into_iter()
            .map(|(file, _)| file)
            .collect();
        assert_eq!(
            files,
            [
                "cgroup.freeze",
                "cgroup.events",
                "cpu.max",
                "cpu.stat",
                "memory.current",
                "memory.stat",
                "memory.swap.current",
                "pids.current",
                "io.stat",
                "memory.events",
                "memory.events.local",
            ],
            "the list is the mapping's cgroup files, in the mapping's order"
        );
        assert!(
            is_snapshot_file("cpu.stat"),
            "a cgroup file is read as a snapshot"
        );
        assert!(
            !is_snapshot_file("cpu.pressure"),
            "a pressure file has its own reader"
        );
        assert!(
            !is_snapshot_file("proc.stat"),
            "a host file is not a cgroup file"
        );
        let bogus: &[MetricMapping] = &[("bogus.file", "bogus.reader", "bogus.metric")];
        let error = cgroup_files_for(bogus).expect_err("an undeclared file is a refusal");
        assert_eq!(
            error.to_string(),
            "sampler: cgroup file bogus.file has no declared absence"
        );
    }

    #[test]
    fn the_host_source_table_covers_every_mapped_host_row_and_refuses_an_unknown_reader() {
        // The read-set witness derives its `/sys` and `/proc` expectation from this table,
        // so a row that resolves to no source must fail here even if no tick is built.
        for &(file, reader, published) in METRIC_MAPPINGS {
            if is_host_file(file) {
                assert!(
                    host_source(file, reader).is_some(),
                    "{file}/{reader} -> {published} is a published host column with a source"
                );
            }
        }
        let bogus: &[MetricMapping] = &[("sysfs.ksm", "invented", "invented.metric")];
        let error =
            validate_host_sources(bogus).expect_err("an undeclared host reader is a refusal");
        assert_eq!(
            error.to_string(),
            "sampler: host source sysfs.ksm/invented is not a declared fact"
        );
    }

    /// A fixture tree that records every path a `read` or a `list` touches, so one test can
    /// assert the exact read set of a tick (HOB-76's witness).
    #[derive(Debug)]
    struct CountingFs {
        inner: MemFs,
        reads: Mutex<Vec<PathBuf>>,
        lists: Mutex<Vec<PathBuf>>,
    }

    impl CountingFs {
        fn new(inner: MemFs) -> CountingFs {
            CountingFs {
                inner,
                reads: Mutex::new(Vec::new()),
                lists: Mutex::new(Vec::new()),
            }
        }

        fn reads(&self) -> Vec<PathBuf> {
            self.reads.lock().expect("read log").clone()
        }

        fn lists(&self) -> Vec<PathBuf> {
            self.lists.lock().expect("list log").clone()
        }
    }

    impl Fs for CountingFs {
        fn read(&self, path: &Path, max_bytes: usize) -> Result<Vec<u8>, FsError> {
            self.reads
                .lock()
                .expect("read log")
                .push(path.to_path_buf());
            self.inner.read(path, max_bytes)
        }

        fn read_prefix(&self, path: &Path, max_bytes: usize) -> Result<Vec<u8>, FsError> {
            self.inner.read_prefix(path, max_bytes)
        }

        fn list(&self, path: &Path, max_entries: usize) -> Result<Vec<Entry>, FsError> {
            self.lists
                .lock()
                .expect("list log")
                .push(path.to_path_buf());
            self.inner.list(path, max_entries)
        }

        fn meta(&self, path: &Path) -> Result<Meta, FsError> {
            self.inner.meta(path)
        }
    }

    /// The exact paths a tick must read for the published rows it has, derived from the
    /// compiled mapping rather than from a hand list (HOB-76's witness).
    ///
    /// Every published cgroup row reads the files `cgroup_files_for` names plus the pressure
    /// file of every mapping row that has one; the root row adds the host source of every
    /// host mapping row — one `/sys` fact file per `sysfs.*` row, `/proc/stat` and
    /// `/proc/loadavg` — and a `daemon` row adds nothing because its value is the sampler's
    /// own counter. A host row that resolves to no source is an explicit failure, so a
    /// published column whose source is not read cannot hide behind a smaller expectation.
    fn expected_tick_reads(roots: &Roots, dirs: &[PathBuf]) -> BTreeSet<String> {
        let mut expected = BTreeSet::new();
        let snapshot = cgroup_files_for(METRIC_MAPPINGS)
            .expect("the compiled mapping names only declared cgroup files");
        for dir in dirs {
            for (file, _) in &snapshot {
                expected.insert(dir.join(file).display().to_string());
            }
            for &(file, _, _) in METRIC_MAPPINGS {
                if pressure_resource(file).is_some() {
                    expected.insert(dir.join(file).display().to_string());
                }
            }
        }
        let proc = Proc::new(roots.proc.clone());
        for &(file, reader, published) in METRIC_MAPPINGS {
            if !is_host_file(file) {
                continue;
            }
            match host_source(file, reader) {
                Some(HostSource::ProcStat) => {
                    expected.insert(proc.file(procfs::STAT_FILE).display().to_string());
                }
                Some(HostSource::LoadAvg) => {
                    expected.insert(proc.file(procfs::LOADAVG_FILE).display().to_string());
                }
                Some(HostSource::Sys(fact)) => {
                    expected.insert(fact.path(&roots.sys).display().to_string());
                }
                Some(HostSource::Counter) => {}
                None => panic!("mapping {file}/{reader} -> {published} names no host source"),
            }
        }
        expected
    }

    #[test]
    fn a_tick_reads_only_the_files_a_published_column_needs() {
        // The fixture has four rows. Both directions are derived from `METRIC_MAPPINGS`:
        // a read for a file no row names fails (the set is larger than the expectation), and
        // a row whose source is not read fails too (the expectation is larger than the
        // set, or the row resolves to no source at all). The nine paths below are a policy
        // statement, not part of the derivation: `cpu.weight`, `memory.max`, `pids.max`,
        // `/proc/meminfo`, `/proc/vmstat`, the host-wide `/proc/pressure/*` files and the
        // boot id feed no registered metric (HOB-76).
        let cfg = config("/cg", 16);
        let roots = Roots {
            proc: "/proc".into(),
            sys: "/sys".into(),
            cgroup: cfg.cgroup_root.clone(),
        };
        let mut sampler = Sampler::new(
            CountingFs::new(filled()),
            roots.clone(),
            ManualClock::new(timeline(), 100, WALL),
            cfg.clone(),
            64,
        )
        .expect("the compiled metric baseline is valid");
        let start = sampler.fs.reads().len();
        let tick = sampler.tick();
        assert_eq!(tick.data().rows.len(), 4, "the fixture's four rows");
        let reads = sampler.fs.reads();
        let per_tick: BTreeSet<String> = reads[start..]
            .iter()
            .map(|path| path.display().to_string())
            .collect();
        // The directories are the published rows' labels, so the expectation tracks what the
        // tick actually published rather than a second hand list of the fixture.
        let dirs: Vec<PathBuf> = labels(&tick)
            .iter()
            .map(|label| match *label {
                "/" => cfg.cgroup_root.clone(),
                label => cfg.cgroup_root.join(label.trim_start_matches('/')),
            })
            .collect();
        assert_eq!(dirs.len(), 4);
        let expected = expected_tick_reads(&roots, &dirs);
        assert_eq!(
            per_tick, expected,
            "a tick reads exactly the files its published columns need"
        );
        for unread in [
            "/cg/cpu.weight",
            "/cg/memory.max",
            "/cg/pids.max",
            "/proc/meminfo",
            "/proc/vmstat",
            "/proc/pressure/cpu",
            "/proc/pressure/memory",
            "/proc/pressure/io",
            "/proc/sys/kernel/random/boot_id",
        ] {
            assert!(
                !per_tick.contains(unread),
                "{unread} feeds no registered metric and must not be read"
            );
        }
        // The six `/sys` facts are the directions the old hand list missed: the expectation
        // above derives them from the mapping rows, so neither deleting their read nor
        // adding an unlisted one can pass.
        for fact in [
            Fact::ZswapEnabled,
            Fact::ZswapMaxPoolPercent,
            Fact::ZswapPoolBytes,
            Fact::ZswapStoredBytes,
            Fact::KsmRun,
            Fact::KsmPagesSharing,
        ] {
            let path = fact.path(&roots.sys).display().to_string();
            assert!(
                per_tick.contains(&path),
                "{path} is the source of a published column and must be read"
            );
        }
        assert_eq!(
            sampler.fs.lists(),
            [
                PathBuf::from("/cg"),
                PathBuf::from("/cg/a.slice"),
                PathBuf::from("/cg/b.slice"),
                PathBuf::from("/cg/broken.slice"),
            ],
            "the walk lists one directory per published row"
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
