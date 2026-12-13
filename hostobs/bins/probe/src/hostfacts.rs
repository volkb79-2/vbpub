//! The bounded acquisition worker behind `resource-limits/1` (P-2, supersedes HOB-133).
//!
//! The serve turn never acquires a host fact: [`HostFactsHandle::answer`] reads the published
//! map, admits a refresh with a **non-blocking** `try_send`, and returns the state it found.
//! One named OS thread does all name resolution and every slice read, so a slow `systemctl`
//! child delays no telemetry and no other client's reply -- and it delays no serve turn either.
//! [`HostFactsWorker::shutdown`] joins that thread with no deadline, so the stop path finishes
//! after at most one child deadline and one drain, not instantly.
//!
//! # Admission
//!
//! - The queue is bounded (`FactsConfig::max_entries`, one slot per name the publication map
//!   can keep) and is entered with `try_send` only. The serve loop is never parked on it.
//! - One refresh per name is in flight. A duplicate request observes the in-flight mark and
//!   queues nothing; a request naming a cold name with a full queue answers `overloaded`.
//! - A request never retains a connection, a correlation id or a pending reply: it is
//!   answered in the turn that parsed it, either from the map or with a typed retryable state.
//!
//! # Publication
//!
//! The worker resolves the unit, verifies every enclosing slice directory, and only then reads
//! the six files of each slice. It publishes one complete [`Record`] or a typed failure — never
//! a partial record. Each entry carries the acquisition timestamp that the serve side compares
//! with the configured maximum age.
//!
//! The map is bounded twice: by entry count and by each record's projected wire size (the
//! reply bound's own arithmetic, with every stored string's actual length). At either bound the
//! oldest entry is evicted first, so the map has a defined policy instead of silent growth.
//!
//! A stored failure is answered while its entry is fresh; a retry after the configured maximum
//! age answers `stale` and admits one refresh, so the recovery latency of a stored failure is
//! bounded by that window.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{sync_channel, RecvTimeoutError, SyncSender, TrySendError};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use hostobs_kernel::fs::Fs;
use hostobs_serve::resource_limits::{
    f64_wire_bytes, reply_bytes_upper, CpuFacts, CpuMaxFacts, Fact, LimitsFacts, LimitsRefusal,
    MemoryFacts, PsiDomain, PsiFacts, PsiWindow, SliceRow, REP_ENVELOPE_BYTES,
    WORST_FACT_VALUE_BYTES,
};

use crate::systemd::{Resolution, ResolvedUnit, UnitResolver};

/// The cgroup mount systemd's absolute `ControlGroup` paths are relative to (WIRE §4.13).
///
/// An implementation fact, not configuration: `ControlGroup` is by definition the path below
/// the cgroup mount, so the slice facts are read at `CGROUP_MOUNT<ControlGroup>` and nowhere
/// else. `probe.cgroup_root` is the *sampler's* subtree root (PROBE-PROCESS.md §(g) lets it be a
/// subtree or a fixture tree); re-rooting systemd's absolute paths under it would make a
/// healthy slice answer `unsupported` for six files that exist. There is no key for this
/// value, and this constant is not test-only: `read_record` and `slice_rows` both read through
/// it in the production path.
pub const CGROUP_MOUNT: &str = "/sys/fs/cgroup";

/// How often the worker wakes to observe its stop flag while no request is queued.
///
/// An implementation bound, not configuration: it bounds how long `shutdown` can take to notice
/// the flag on an idle queue, and no deployment key exists for it.
const WORKER_POLL: Duration = Duration::from_millis(50);

/// The host-fact seams the worker reads through.
///
/// Its production value is systemd's own client, the real cgroup tree and the configured
/// fragment roots; a test substitutes a canned [`UnitResolver`] and an in-memory [`Fs`], so no
/// test needs the host's systemd or its cgroup tree.
pub struct HostFacts {
    /// The unit resolver (systemd's own client in production).
    pub resolver: Box<dyn UnitResolver + Send>,
    /// The filesystem the slice files are read through (the real tree, or a fixture).
    pub fs: Box<dyn Fs + Send>,
    /// The authored systemd fragment roots from the required configuration list.
    pub authored_fragment_roots: Vec<std::path::PathBuf>,
}

impl HostFacts {
    /// A worker with no host-fact reader: every request is refused `internal`, the same answer
    /// the serve crate's inherited body gives.
    ///
    /// This exists for a test or a build that has no resolver; it states the refusal
    /// explicitly instead of answering an invented fact set.
    #[must_use]
    pub fn refusing() -> HostFacts {
        HostFacts {
            resolver: Box::new(RefusingResolver),
            fs: Box::new(hostobs_kernel::fs::RealFs::new()),
            authored_fragment_roots: Vec::new(),
        }
    }
}

struct RefusingResolver;

impl UnitResolver for RefusingResolver {
    fn show(&self, _unit: &str) -> Result<Resolution, LimitsRefusal> {
        Err(LimitsRefusal::Internal)
    }
}

/// The configured bounds of the publication map and its queue.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FactsConfig {
    /// How long one published entry stays fresh, in nanoseconds.
    pub max_age_ns: u64,
    /// The largest number of entries the map keeps; also the refresh queue's capacity.
    pub max_entries: usize,
    /// The largest projected wire-byte total the map keeps (`entry_bytes`); not heap bytes.
    pub max_bytes: usize,
    /// The reply bound the acquisition computes before reading any slice.
    pub reply_max_bytes: usize,
}

/// One retryable acquisition state the serve side answers when the map has no usable record.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FactsState {
    /// No acquisition has been attempted for this name yet.
    Cold,
    /// The published record is older than the configured maximum age.
    Stale,
    /// The refresh queue is full, so no acquisition was admitted.
    Overloaded,
    /// An enclosing slice directory vanished before the record could be read.
    SourceLost,
    /// The complete record would not fit the reply bound.
    TooLarge,
}

impl FactsState {
    /// The typed refusal one state answers with.
    #[must_use]
    pub const fn refusal(self) -> LimitsRefusal {
        match self {
            FactsState::Cold => LimitsRefusal::FactsCold,
            FactsState::Stale => LimitsRefusal::FactsStale,
            FactsState::Overloaded => LimitsRefusal::FactsOverloaded,
            FactsState::SourceLost => LimitsRefusal::FactsSourceLost,
            FactsState::TooLarge => LimitsRefusal::FactsTooLarge,
        }
    }
}

/// What one completed acquisition publishes.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Record {
    /// A complete fact set: resolution and every enclosing slice were read.
    Facts(Box<LimitsFacts>),
    /// A typed refusal the unit itself or the resolver produced.
    Refused(LimitsRefusal),
    /// A retryable state: the source vanished or the record could not be rendered within the
    /// reply bound.
    Retry(FactsState),
}

/// One published entry: its record, the monotonic time the acquisition completed, and the
/// bytes it charges against the map's byte bound.
struct Entry {
    record: Record,
    acquired_ns: u64,
    bytes: usize,
}

/// The answer to one serve-side request.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum FactsAnswer {
    /// A complete, fresh record.
    Facts(Box<LimitsFacts>),
    /// A typed unit refusal (fresh within the maximum age).
    Refused(LimitsRefusal),
    /// A retryable state: cold, stale, overloaded, source lost or too large.
    Retry(FactsState),
}

/// The `resource-limits` surface's shape of one serve-side answer.
///
/// The mapping exists once, here, because both callers need the same three answers: the
/// production backend (`ProbeBackend::resource_limits`) and the driver's test backend. A
/// changed meaning of one state therefore cannot reach one call site and miss the other;
/// `bins/probe/tests/live_backend.rs` drives the production arm through all three.
impl From<FactsAnswer> for Result<LimitsFacts, LimitsRefusal> {
    fn from(answer: FactsAnswer) -> Self {
        match answer {
            FactsAnswer::Facts(facts) => Ok(facts.as_ref().clone()),
            FactsAnswer::Refused(refusal) => Err(refusal),
            FactsAnswer::Retry(state) => Err(state.refusal()),
        }
    }
}

/// Why a refresh was not admitted.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Admission {
    /// The bounded queue is full; the request is answered as overloaded.
    Full,
    /// The worker is gone; the request is answered `internal`.
    Gone,
}

/// The shared map plus the refresh queue handle the serve side holds.
pub struct HostFactsHandle {
    shared: Arc<Mutex<FactsMap>>,
    queue: Option<SyncSender<String>>,
    /// Whether the acquisition thread is still running. Cleared when [`run`] returns and by
    /// [`HostFactsWorker`]'s `Drop`, so a mark a dead worker left behind cannot answer
    /// `facts-cold` — a positive statement about a refresh that will never happen, which is
    /// what the in-flight guard's own doc condemns. It is one atomic load, not a lock: the
    /// map's mutex is taken anyway, and this must not depend on which order the two are read.
    alive: Arc<AtomicBool>,
}

impl HostFactsHandle {
    /// A handle with no worker: every request is refused `internal`.
    ///
    /// This is the explicit answer of a build with no resolver, and the one a test backend
    /// uses when it never serves `resource-limits`.
    #[must_use]
    pub fn refusing() -> HostFactsHandle {
        HostFactsHandle {
            shared: Arc::new(Mutex::new(FactsMap::default())),
            queue: None,
            alive: Arc::new(AtomicBool::new(false)),
        }
    }

    /// Answer one request from the published map, admitting a refresh when one is due.
    ///
    /// This never blocks: a cold request whose refresh is refused by a full queue is
    /// [`FactsState::Overloaded`], a stale record still answers [`FactsState::Stale`] while
    /// nothing is queued, and a duplicate request for an in-flight name queues nothing. A mark
    /// whose worker has stopped answers [`LimitsRefusal::Internal`]: the mark is not a promise
    /// of a refresh once nothing can publish it.
    #[must_use]
    pub fn answer(&self, unit: &str, now_ns: u64) -> FactsAnswer {
        let Some(queue) = &self.queue else {
            return FactsAnswer::Refused(LimitsRefusal::Internal);
        };
        let mut map = lock(&self.shared);
        if let Some(entry) = map.entries.get(unit) {
            if map.is_stale(entry, now_ns) {
                // The record exists, so its own state is the answer even when the refresh
                // cannot be admitted: `overloaded` means a cold request found the queue full.
                return match map.admit(unit, queue) {
                    Ok(()) | Err(Admission::Full) => FactsAnswer::Retry(FactsState::Stale),
                    Err(Admission::Gone) => FactsAnswer::Refused(LimitsRefusal::Internal),
                };
            }
            return match &entry.record {
                Record::Facts(facts) => FactsAnswer::Facts(Box::new(facts.as_ref().clone())),
                Record::Refused(refusal) => FactsAnswer::Refused(*refusal),
                Record::Retry(state) => FactsAnswer::Retry(*state),
            };
        }
        // A mark left by a worker that is gone is not a promise of a refresh: with the thread
        // ended, `admit` below answers `internal` (the queue is disconnected), and that is the
        // honest answer for a name nobody is acquiring. Checking `alive` here rather than
        // trusting the mark keeps the "facts-cold is a refresh in progress" sentence true for
        // every way a worker can stop, not only for the guarded ones.
        if map.in_flight.contains(unit) && self.alive.load(Ordering::SeqCst) {
            return FactsAnswer::Retry(FactsState::Cold);
        }
        match map.admit(unit, queue) {
            Ok(()) => FactsAnswer::Retry(FactsState::Cold),
            Err(Admission::Full) => FactsAnswer::Retry(FactsState::Overloaded),
            Err(Admission::Gone) => FactsAnswer::Refused(LimitsRefusal::Internal),
        }
    }

    /// Wait until no acquisition is in flight, for tests that drive the real thread.
    ///
    /// Returns `false` when the map still has an in-flight acquisition after `deadline`.
    #[cfg(test)]
    #[must_use]
    pub fn wait_idle(&self, deadline: std::time::Instant) -> bool {
        loop {
            let map = lock(&self.shared);
            if map.in_flight.is_empty() {
                return true;
            }
            let now = std::time::Instant::now();
            if now >= deadline {
                return false;
            }
            let left = deadline.saturating_duration_since(now);
            let idle = Arc::clone(&map.idle);
            let _ = idle
                .wait_timeout(map, left)
                .unwrap_or_else(|error| error.into_inner());
        }
    }
}

impl Clone for HostFactsHandle {
    fn clone(&self) -> HostFactsHandle {
        HostFactsHandle {
            shared: Arc::clone(&self.shared),
            queue: self.queue.clone(),
            alive: Arc::clone(&self.alive),
        }
    }
}

/// The worker's map and its two bounds.
struct FactsMap {
    entries: BTreeMap<String, Entry>,
    in_flight: BTreeSet<String>,
    bytes: usize,
    config: FactsConfig,
    idle: Arc<std::sync::Condvar>,
}

impl Default for FactsMap {
    fn default() -> FactsMap {
        FactsMap {
            entries: BTreeMap::new(),
            in_flight: BTreeSet::new(),
            bytes: 0,
            config: FactsConfig {
                max_age_ns: 0,
                max_entries: 0,
                max_bytes: 0,
                reply_max_bytes: 0,
            },
            idle: Arc::new(std::sync::Condvar::new()),
        }
    }
}

impl FactsMap {
    fn new(config: FactsConfig) -> FactsMap {
        FactsMap {
            config,
            ..FactsMap::default()
        }
    }

    /// Whether `entry` is older than the configured maximum age.
    fn is_stale(&self, entry: &Entry, now_ns: u64) -> bool {
        now_ns.saturating_sub(entry.acquired_ns) > self.config.max_age_ns
    }

    /// Mark `unit` in flight and enqueue one refresh; one in flight per name.
    fn admit(&mut self, unit: &str, queue: &SyncSender<String>) -> Result<(), Admission> {
        if self.in_flight.contains(unit) {
            return Ok(());
        }
        match queue.try_send(unit.to_owned()) {
            Ok(()) => {
                self.in_flight.insert(unit.to_owned());
                Ok(())
            }
            Err(TrySendError::Full(_)) => Err(Admission::Full),
            Err(TrySendError::Disconnected(_)) => Err(Admission::Gone),
        }
    }

    /// Publish `record` for `unit`, evicting the oldest entries until both bounds hold.
    fn publish(&mut self, unit: &str, record: Record, acquired_ns: u64) {
        self.in_flight.remove(unit);
        let mut record = record;
        let mut bytes = entry_bytes(unit, &record);
        if bytes > self.config.max_bytes {
            record = Record::Retry(FactsState::TooLarge);
            bytes = entry_bytes(unit, &record);
        }
        if let Some(old) = self.entries.remove(unit) {
            self.bytes = self.bytes.saturating_sub(old.bytes);
        }
        self.entries.insert(
            unit.to_owned(),
            Entry {
                record,
                acquired_ns,
                bytes,
            },
        );
        self.bytes = self.bytes.saturating_add(bytes);
        self.evict(unit);
        self.idle.notify_all();
    }

    /// Evict the oldest entries first until the entry and byte bounds hold.
    ///
    /// The entry just published is the newest acquisition, so it is never its own victim unless
    /// it is the only one: a single record larger than the byte bound cannot be published, and
    /// the caller has already turned that into [`FactsState::TooLarge`].
    fn evict(&mut self, keep: &str) {
        while self.entries.len() > self.config.max_entries
            || (self.entries.len() > 1 && self.bytes > self.config.max_bytes)
        {
            let oldest = self
                .entries
                .iter()
                .filter(|(unit, _)| unit.as_str() != keep)
                .min_by_key(|(_, entry)| entry.acquired_ns)
                .map(|(unit, _)| unit.clone());
            let Some(unit) = oldest else {
                break;
            };
            if let Some(entry) = self.entries.remove(&unit) {
                self.bytes = self.bytes.saturating_sub(entry.bytes);
            }
        }
    }
}

/// The bytes an entry charges against the map's byte bound.
///
/// A completed record is charged its projected wire size — the reply-bound arithmetic, with
/// every string's actual escaped length — so ancestor paths wider than a unit name are charged
/// what they store. A failure stores no facts, so it charges the name key it is filed under.
fn entry_bytes(unit: &str, record: &Record) -> usize {
    match record {
        Record::Facts(facts) => {
            let rows: Vec<(&str, &str)> = facts
                .slices
                .iter()
                .map(|row| (row.unit.as_str(), row.control_group.as_str()))
                .collect();
            reply_bytes_upper(&facts.unit, &facts.control_group, &rows)
                .saturating_add(REP_ENVELOPE_BYTES)
        }
        Record::Refused(_) | Record::Retry(_) => unit.len(),
    }
}

fn lock<T>(value: &Mutex<T>) -> MutexGuard<'_, T> {
    value.lock().unwrap_or_else(PoisonError::into_inner)
}

/// One acquisition worker and its join handle.
pub struct HostFactsWorker {
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
    /// Shared with the handle: see [`HostFactsHandle::alive`].
    alive: Arc<AtomicBool>,
}

impl HostFactsWorker {
    /// Start the named acquisition thread.
    ///
    /// # Errors
    ///
    /// The thread could not be created.
    pub fn spawn(
        sources: HostFacts,
        config: FactsConfig,
        clock: Arc<dyn Fn() -> u64 + Send + Sync>,
    ) -> std::io::Result<(HostFactsHandle, HostFactsWorker)> {
        let capacity = config.max_entries.max(1);
        let (queue, requests) = sync_channel(capacity);
        let shared = Arc::new(Mutex::new(FactsMap::new(config)));
        let stop = Arc::new(AtomicBool::new(false));
        let alive = Arc::new(AtomicBool::new(true));
        let worker_shared = Arc::clone(&shared);
        let worker_stop = Arc::clone(&stop);
        let worker_alive = Arc::clone(&alive);
        let worker_config = config;
        let thread = thread::Builder::new()
            .name(String::from("hostobs-hostfacts"))
            .spawn(move || {
                run(
                    &sources,
                    &worker_shared,
                    &requests,
                    &worker_stop,
                    &clock,
                    worker_config,
                );
                // The loop has ended: the queue stops being served, so no later mark is a
                // refresh in progress. A panic inside `run` unwinds past this; the worker's
                // `Drop` clears it for that path.
                worker_alive.store(false, Ordering::SeqCst);
            })?;
        Ok((
            HostFactsHandle {
                shared,
                queue: Some(queue),
                alive: Arc::clone(&alive),
            },
            HostFactsWorker {
                stop,
                thread: Some(thread),
                alive,
            },
        ))
    }

    /// Stop and join the thread; called once, after the serve loop has returned.
    pub fn shutdown(mut self) {
        self.alive.store(false, Ordering::SeqCst);
        self.stop.store(true, Ordering::SeqCst);
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

impl Drop for HostFactsWorker {
    fn drop(&mut self) {
        self.alive.store(false, Ordering::SeqCst);
        self.stop.store(true, Ordering::SeqCst);
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

fn run(
    sources: &HostFacts,
    shared: &Arc<Mutex<FactsMap>>,
    requests: &std::sync::mpsc::Receiver<String>,
    stop: &AtomicBool,
    clock: &Arc<dyn Fn() -> u64 + Send + Sync>,
    config: FactsConfig,
) {
    while !stop.load(Ordering::SeqCst) {
        let unit = match requests.recv_timeout(WORKER_POLL) {
            Ok(unit) => unit,
            Err(RecvTimeoutError::Timeout) => continue,
            Err(RecvTimeoutError::Disconnected) => break,
        };
        if stop.load(Ordering::SeqCst) {
            break;
        }
        let mut in_flight = InFlightGuard {
            shared,
            unit: &unit,
            armed: true,
        };
        let record = acquire(sources, &config, &unit);
        let acquired_ns = clock();
        // `publish` removes the mark under the lock, so disarm BEFORE taking it: a request
        // that re-admits this name after the mark is gone must not have its mark removed by
        // this iteration's guard. `publish` itself is allocation-only; a panic inside it is
        // the abort path, not a path that leaves the mark behind for a live worker.
        in_flight.armed = false;
        lock(shared).publish(&unit, record, acquired_ns);
    }
}

/// Clears an in-flight mark when the acquisition holding it did not publish.
///
/// A panic in [`acquire`] unwinds this worker thread. Without the guard the mark stays in the map
/// for the life of the process, `answer` takes its InFlight branch, and every later request is
/// told a refresh is in flight -- a positive statement about a refresh that will never happen.
/// With it the mark is cleared, the queue's receiver is dropped with the thread, and the next
/// answer is `internal`: the worker is gone, which is what the client should be told.
struct InFlightGuard<'a> {
    shared: &'a Arc<Mutex<FactsMap>>,
    unit: &'a str,
    armed: bool,
}

impl Drop for InFlightGuard<'_> {
    fn drop(&mut self) {
        if self.armed {
            lock(self.shared).in_flight.remove(self.unit);
        }
    }
}

/// Resolve one unit and read every enclosing slice, or produce a typed failure.
fn acquire(sources: &HostFacts, config: &FactsConfig, unit: &str) -> Record {
    let resolved = match sources.resolver.show(unit) {
        Ok(resolution) => {
            match crate::systemd::resolve(&resolution, &sources.authored_fragment_roots) {
                Ok(resolved) => resolved,
                Err(refusal) => return Record::Refused(refusal),
            }
        }
        Err(refusal) => return Record::Refused(refusal),
    };
    read_record(sources, config, unit, &resolved)
}

/// Read the fact set of a resolved unit: every enclosing slice, or `source-lost` when a
/// directory that the resolved cgroup names is gone.
///
/// The directories are verified before the first file is read, so a vanished source is
/// reported as one typed failure and never as rows whose every leaf is `unknown`.
fn read_record(
    sources: &HostFacts,
    config: &FactsConfig,
    unit: &str,
    resolved: &ResolvedUnit,
) -> Record {
    let ancestors = hostobs_kernel::resource_limits::slice_ancestors(&resolved.control_group);
    // The reply bound is computed from the strings alone, before any slice file is opened or
    // read: an oversized answer is `facts-too-large` here, not a complete record the encoder
    // would have to replace with `internal` after paying for the tree reads.
    let rows: Vec<(&str, &str)> = ancestors
        .iter()
        .map(|ancestor| (ancestor.unit.as_str(), ancestor.control_group.as_str()))
        .collect();
    if reply_bytes_upper(unit, &resolved.control_group, &rows).saturating_add(REP_ENVELOPE_BYTES)
        > config.reply_max_bytes
    {
        return Record::Retry(FactsState::TooLarge);
    }
    let mount = std::path::Path::new(CGROUP_MOUNT);
    for ancestor in &ancestors {
        let directory = hostobs_kernel::cgroup::cgroup_dir(mount, &ancestor.control_group);
        if !matches!(sources.fs.meta(&directory), Ok(meta) if meta.is_directory) {
            return Record::Retry(FactsState::SourceLost);
        }
    }
    Record::Facts(Box::new(LimitsFacts {
        unit: unit.to_owned(),
        control_group: resolved.control_group.clone(),
        slices: slice_rows(sources, ancestors),
    }))
}

/// The facts of every enclosing slice, nearest first.
fn slice_rows(
    sources: &HostFacts,
    ancestors: Vec<hostobs_kernel::resource_limits::SliceAncestor>,
) -> Vec<SliceRow> {
    ancestors
        .into_iter()
        .map(|ancestor| {
            let facts = hostobs_kernel::resource_limits::read_slice(
                sources.fs.as_ref(),
                std::path::Path::new(CGROUP_MOUNT),
                &ancestor.control_group,
                hostobs_kernel::Bounds::POLICY,
            );
            SliceRow {
                unit: ancestor.unit,
                control_group: ancestor.control_group,
                memory: MemoryFacts {
                    current: limits_fact(facts.memory.current),
                    max: limits_fact(facts.memory.max),
                    high: limits_fact(facts.memory.high),
                },
                cpu: CpuFacts {
                    max: CpuMaxFacts {
                        quota: limits_fact(facts.cpu_max.quota),
                        period: limits_fact(facts.cpu_max.period),
                    },
                },
                psi: PsiFacts {
                    cpu: limits_domain(facts.psi.cpu),
                    memory: limits_domain(facts.psi.memory),
                },
            }
        })
        .collect()
}

fn limits_fact(leaf: hostobs_kernel::resource_limits::Fact) -> Fact {
    use hostobs_kernel::resource_limits::{FactState, FactValue};
    match leaf.state {
        FactState::Value => match leaf.value {
            FactValue::U64(value) => Fact::u64(value),
            // A `f64` renders in full decimal notation, so a tiny value is hundreds of bytes:
            // one wider than the leaf budget is not reportable and becomes `unknown` here,
            // which is what keeps `reply_bytes_upper` a real bound.
            FactValue::F64(value) if f64_wire_bytes(value) <= WORST_FACT_VALUE_BYTES => {
                Fact::f64(value)
            }
            FactValue::F64(_) => Fact::unknown(),
            FactValue::Max => Fact::max(),
            FactValue::Null => Fact::unknown(),
        },
        FactState::Unsupported => Fact::unsupported(),
        FactState::NotImplemented => Fact::not_implemented(),
        FactState::Unknown => Fact::unknown(),
    }
}

fn limits_domain(domain: hostobs_kernel::resource_limits::PsiDomain) -> PsiDomain {
    PsiDomain {
        some: limits_window(domain.some),
        full: limits_window(domain.full),
    }
}

fn limits_window(window: hostobs_kernel::resource_limits::PsiWindow) -> PsiWindow {
    PsiWindow {
        avg10: limits_fact(window.avg10),
        avg60: limits_fact(window.avg60),
        avg300: limits_fact(window.avg300),
    }
}

/// A test clock and the two seams that drive one worker deterministically.
#[cfg(test)]
mod tests {
    use std::path::Path;
    use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
    use std::sync::mpsc::{sync_channel, SyncSender};
    use std::sync::{Arc, Mutex};
    use std::time::{Duration, Instant};

    use hostobs_kernel::fs::MemFs;
    use hostobs_serve::resource_limits::{
        CpuFacts, CpuMaxFacts, Fact, LimitsFacts, LimitsRefusal, MemoryFacts, PsiDomain, PsiFacts,
        PsiWindow, SliceRow,
    };

    use super::{
        acquire, limits_fact, FactsAnswer, FactsConfig, FactsMap, FactsState, HostFacts,
        HostFactsHandle, HostFactsWorker, Record, CGROUP_MOUNT,
    };

    use crate::systemd::{Resolution, UnitResolver};

    struct BlockingResolver {
        entered: std::sync::Mutex<SyncSender<()>>,
        release: std::sync::Mutex<std::sync::mpsc::Receiver<()>>,
    }

    impl UnitResolver for BlockingResolver {
        fn show(&self, _unit: &str) -> Result<Resolution, LimitsRefusal> {
            self.entered
                .lock()
                .expect("entered")
                .send(())
                .expect("test observes acquisition");
            self.release
                .lock()
                .expect("release")
                .recv_timeout(Duration::from_secs(30))
                .expect("test releases acquisition");
            Ok(Resolution {
                load_state: Some(String::from("loaded")),
                fragment_path: Some(String::from("/usr/lib/systemd/system/foo.service")),
                control_group: Some(String::from("/system.slice/foo.service")),
            })
        }
    }

    struct CgroupResolver(String);

    impl UnitResolver for CgroupResolver {
        fn show(&self, _unit: &str) -> Result<Resolution, LimitsRefusal> {
            Ok(Resolution {
                load_state: Some(String::from("loaded")),
                fragment_path: Some(String::from("/usr/lib/systemd/system/foo.service")),
                control_group: Some(self.0.clone()),
            })
        }
    }

    struct NotRunningResolver;

    impl UnitResolver for NotRunningResolver {
        fn show(&self, _unit: &str) -> Result<Resolution, LimitsRefusal> {
            Err(LimitsRefusal::UnitNotRunning)
        }
    }

    struct CannedResolver;

    impl UnitResolver for CannedResolver {
        fn show(&self, _unit: &str) -> Result<Resolution, LimitsRefusal> {
            Ok(Resolution {
                load_state: Some(String::from("loaded")),
                fragment_path: Some(String::from("/usr/lib/systemd/system/foo.service")),
                control_group: Some(String::from("/system.slice/foo.service")),
            })
        }
    }

    fn config() -> FactsConfig {
        // Seven milliseconds, not the shipped five seconds: every boundary assertion below
        // names `config().max_age_ns`, so a compiled 1 s (or 5 s) literal in `is_stale`
        // answers fresh and fails the test.
        FactsConfig {
            max_age_ns: 7_000_000,
            max_entries: 4,
            max_bytes: 64 * 1024,
            reply_max_bytes: 16 * 1024,
        }
    }

    fn worker_with(
        resolver: Box<dyn UnitResolver + Send>,
        fs: MemFs,
        config: FactsConfig,
    ) -> (HostFactsHandle, HostFactsWorker, Arc<AtomicU64>) {
        let now = Arc::new(AtomicU64::new(1));
        let clock_now = Arc::clone(&now);
        let sources = HostFacts {
            resolver,
            fs: Box::new(fs),
            authored_fragment_roots: vec![std::path::PathBuf::from("/usr/lib/systemd/system")],
        };
        let clock: Arc<dyn Fn() -> u64 + Send + Sync> =
            Arc::new(move || clock_now.load(Ordering::SeqCst));
        let (handle, worker) = HostFactsWorker::spawn(sources, config, clock).expect("worker");
        (handle, worker, now)
    }

    fn worker(
        resolver: Box<dyn UnitResolver + Send>,
    ) -> (HostFactsHandle, HostFactsWorker, Arc<AtomicU64>) {
        worker_with(resolver, MemFs::new(), config())
    }

    fn blocking_worker() -> (
        HostFactsHandle,
        HostFactsWorker,
        Arc<AtomicU64>,
        std::sync::mpsc::Receiver<()>,
        SyncSender<()>,
    ) {
        let (entered_tx, entered_rx) = sync_channel(1);
        let (release_tx, release_rx) = sync_channel(1);
        let resolver = Box::new(BlockingResolver {
            entered: std::sync::Mutex::new(entered_tx),
            release: std::sync::Mutex::new(release_rx),
        });
        let (handle, worker, now) = worker(resolver);
        (handle, worker, now, entered_rx, release_tx)
    }

    /// The fixture tree: `/system.slice` and the root slice, each with its six files.
    fn slices_fs() -> MemFs {
        let mut fs = MemFs::new();
        add_slice(&mut fs, "/system.slice", 10);
        add_slice(&mut fs, "", 20);
        fs
    }

    fn add_slice(fs: &mut MemFs, path: &str, inode: u64) {
        fs.directory(format!("{CGROUP_MOUNT}{path}"), inode);
        fs.file(
            format!("{CGROUP_MOUNT}{path}/memory.current"),
            "4096\n",
            inode,
        );
        fs.file(
            format!("{CGROUP_MOUNT}{path}/memory.max"),
            "max\n",
            inode + 1,
        );
        fs.file(
            format!("{CGROUP_MOUNT}{path}/cpu.max"),
            "20000 100000\n",
            inode + 2,
        );
        fs.file(
            format!("{CGROUP_MOUNT}{path}/cpu.pressure"),
            "some avg10=1.00 avg60=0.50 avg300=0.25 total=1\n\
             full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
            inode + 3,
        );
    }

    fn fresh_facts(unit: &str) -> LimitsFacts {
        LimitsFacts {
            unit: unit.to_owned(),
            control_group: format!("/system.slice/{unit}"),
            slices: vec![row("system.slice")],
        }
    }

    fn row(unit: &str) -> SliceRow {
        let fact = Fact::u64(1);
        let window = PsiWindow {
            avg10: fact,
            avg60: fact,
            avg300: fact,
        };
        let domain = PsiDomain {
            some: window,
            full: window,
        };
        SliceRow {
            unit: unit.to_owned(),
            control_group: format!("/{unit}"),
            memory: MemoryFacts {
                current: fact,
                max: fact,
                high: fact,
            },
            cpu: CpuFacts {
                max: CpuMaxFacts {
                    quota: fact,
                    period: fact,
                },
            },
            psi: PsiFacts {
                cpu: domain,
                memory: domain,
            },
        }
    }

    #[test]
    fn a_cold_request_is_answered_immediately_and_queued_once() {
        let (handle, worker, _now, entered, release) = blocking_worker();
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Retry(FactsState::Cold)
        );
        entered
            .recv_timeout(Duration::from_secs(30))
            .expect("acquisition started");
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Retry(FactsState::Cold),
            "a duplicate request naming an in-flight unit queues nothing"
        );
        release.send(()).expect("release acquisition");
        assert!(
            handle.wait_idle(Instant::now() + Duration::from_secs(30)),
            "the one acquisition finished"
        );
        drop(handle);
        worker.shutdown();
    }

    #[test]
    fn a_full_queue_answers_overloaded_without_blocking() {
        let (handle, worker, _now, entered, release) = blocking_worker();
        assert_eq!(
            handle.answer("unit0.service", 1),
            FactsAnswer::Retry(FactsState::Cold)
        );
        entered
            .recv_timeout(Duration::from_secs(30))
            .expect("first acquisition started");
        // The worker holds unit0 and the queue is empty again, so four more names fill the
        // queue exactly: the next cold name is the one that finds it full.
        for index in 1..=4 {
            assert_eq!(
                handle.answer(&format!("unit{index}.service"), 1),
                FactsAnswer::Retry(FactsState::Cold),
                "{index}"
            );
        }
        assert_eq!(
            handle.answer("cold.service", 1),
            FactsAnswer::Retry(FactsState::Overloaded),
            "one in flight plus a full queue is an overloaded cold miss"
        );
        release.send(()).expect("release acquisition");
        drop(handle);
        worker.shutdown();
    }

    #[test]
    fn a_handle_without_a_worker_refuses_internal() {
        let handle = HostFactsHandle::refusing();
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Refused(LimitsRefusal::Internal)
        );
    }

    struct PanickingResolver {
        entered: SyncSender<()>,
    }

    impl UnitResolver for PanickingResolver {
        fn show(&self, _unit: &str) -> Result<Resolution, LimitsRefusal> {
            // Signal entry before the panic. The test must know the acquisition was entered
            // rather than hope the worker won a race with `shutdown`: `run` consumes a queued
            // unit without arming the guard when `stop` is already set, so a test that only
            // joins can observe the mark left behind by a unit no guard ever covered.
            self.entered.send(()).expect("test observes entry");
            panic!("the resolver panicked while a name was in flight");
        }
    }

    #[test]
    fn a_panicking_acquisition_answers_internal_instead_of_an_eternal_in_flight() {
        // Kills "drop the in-flight guard": without it the panic leaves `foo.service` in
        // `in_flight` for the life of the process, every later request takes the InFlight
        // branch, and the client is told `facts-cold` -- a positive statement about a refresh
        // that can never happen. It also kills "disarm the guard before the acquisition
        // returns": with `armed` cleared ahead of `acquire` the unwind clears nothing and the
        // mark assertion fails the same way. The guard clears the mark on the unwind, so the
        // answer is `internal` instead: the worker is gone, and the map says so.
        let (entered_tx, entered_rx) = sync_channel(1);
        let (handle, worker, _now) = worker(Box::new(PanickingResolver {
            entered: entered_tx,
        }));
        // The answer that admits the refresh holds the map lock the unwinding guard needs, so
        // it observes the state it created, not a half-cleared one.
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Retry(FactsState::Cold)
        );
        // Wait for the acquisition to be entered, so the test asserts the guard rather than a
        // schedule. `FactsMap::admit` marks the name in flight when it enqueues the request, not
        // when the worker takes it, and `run` breaks out of its loop after dequeuing a unit and
        // before arming the guard when `stop` is already set: shutting down straight after the
        // answer would leave the mark behind on a loaded host and clear it on an idle one.
        entered_rx
            .recv_timeout(Duration::from_secs(30))
            .expect("acquisition entered the resolver");
        // Entering the resolver proves the guard is armed, so the panic necessarily unwinds
        // through its `Drop`; the join is the only remaining wait, and it also drops the queue's
        // receiver, so the next answer cannot be an in-flight `facts-cold`.
        worker.shutdown();
        assert!(
            handle.shared.lock().expect("map").in_flight.is_empty(),
            "a panicked acquisition leaves no in-flight mark"
        );
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Refused(LimitsRefusal::Internal),
            "with the worker gone the name answers internal, never facts-cold"
        );
    }

    #[test]
    fn an_in_flight_mark_a_dead_worker_left_behind_is_not_facts_cold() {
        // F2-10's sentence, unconditionally. `answer` returned `facts-cold` on a mark alone,
        // before it ever asked the queue, so a mark left by a worker that exited before
        // publishing (a unit dequeued and never armed, or a panic outside the guard) was a
        // permanent `facts-cold` — a promise of a refresh that can never happen, which is what
        // the guard's own doc condemns. The mark is constructed directly against a handle with
        // no worker and a disconnected queue, which is the residue itself rather than a race
        // that a loaded host may or may not reach.
        let (queue, requests) = sync_channel(1);
        drop(requests);
        let shared = Arc::new(Mutex::new(FactsMap::new(config())));
        shared
            .lock()
            .expect("map")
            .in_flight
            .insert(String::from("foo.service"));
        let handle = HostFactsHandle {
            shared,
            queue: Some(queue),
            alive: Arc::new(AtomicBool::new(false)),
        };
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Refused(LimitsRefusal::Internal),
            "a mark whose worker is gone answers internal, never a promised facts-cold"
        );
        // The same map with a live worker keeps the sentence this way round: the mark IS a
        // refresh in progress, and the answer is cold.
        let (queue, requests) = sync_channel(1);
        let shared = Arc::new(Mutex::new(FactsMap::new(config())));
        shared
            .lock()
            .expect("map")
            .in_flight
            .insert(String::from("foo.service"));
        let handle = HostFactsHandle {
            shared,
            queue: Some(queue),
            alive: Arc::new(AtomicBool::new(true)),
        };
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Retry(FactsState::Cold)
        );
        drop(requests);
    }

    #[test]
    fn a_complete_record_is_published_with_every_enclosing_slice() {
        let (handle, worker, _now) = worker_with(Box::new(CannedResolver), slices_fs(), config());
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Retry(FactsState::Cold)
        );
        assert!(handle.wait_idle(Instant::now() + Duration::from_secs(30)));
        let answer = handle.answer("foo.service", 1);
        let FactsAnswer::Facts(facts) = answer else {
            panic!("a complete record: {answer:?}");
        };
        assert_eq!(facts.unit, "foo.service");
        assert_eq!(facts.control_group, "/system.slice/foo.service");
        let units: Vec<&str> = facts.slices.iter().map(|row| row.unit.as_str()).collect();
        assert_eq!(units, vec!["system.slice", "-.slice"]);
        assert_eq!(facts.slices[0].memory.current, Fact::u64(4096));
        drop(handle);
        worker.shutdown();
    }

    #[test]
    fn a_missing_slice_directory_is_source_lost_not_a_partial_record() {
        let (handle, worker, _now) = worker_with(Box::new(CannedResolver), MemFs::new(), config());
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Retry(FactsState::Cold)
        );
        assert!(handle.wait_idle(Instant::now() + Duration::from_secs(30)));
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Retry(FactsState::SourceLost)
        );
        drop(handle);
        worker.shutdown();
    }

    #[test]
    fn the_max_age_boundary_is_inclusive_and_staleness_is_reported() {
        let (handle, worker, now) = worker_with(Box::new(CannedResolver), slices_fs(), config());
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Retry(FactsState::Cold)
        );
        assert!(handle.wait_idle(Instant::now() + Duration::from_secs(30)));
        // The worker's clock stayed at 1: exactly the maximum age is still fresh.
        assert!(matches!(
            handle.answer("foo.service", 1 + config().max_age_ns),
            FactsAnswer::Facts(_)
        ));
        now.store(1 + config().max_age_ns + 1, Ordering::SeqCst);
        assert_eq!(
            handle.answer("foo.service", 1 + config().max_age_ns + 1),
            FactsAnswer::Retry(FactsState::Stale),
            "one nanosecond past the maximum age is stale"
        );
        assert!(handle.wait_idle(Instant::now() + Duration::from_secs(30)));
        assert!(matches!(
            handle.answer("foo.service", 1 + config().max_age_ns + 1),
            FactsAnswer::Facts(_)
        ));
        drop(handle);
        worker.shutdown();
    }

    #[test]
    fn the_max_age_is_the_configured_value_and_two_configs_differ_at_their_own_bounds() {
        // Two different windows, each checked at its own boundary: no single compiled
        // age (1 s, 5 s, 7 s) can answer both. This is the worker-side witness that the
        // age comes from `FactsConfig`, which `Config::facts_config` fills from the keys.
        for age in [3_000_000, 9_000_000] {
            let mut map = FactsMap::new(FactsConfig {
                max_age_ns: age,
                ..config()
            });
            map.publish(
                "foo.service",
                Record::Facts(Box::new(fresh_facts("foo.service"))),
                10,
            );
            let entry = map.entries.get("foo.service").expect("published");
            assert!(!map.is_stale(entry, 10 + age), "exactly the age is fresh");
            assert!(
                map.is_stale(entry, 11 + age),
                "one nanosecond past is stale"
            );
        }
    }

    #[test]
    fn the_entry_bound_evicts_the_oldest_record_first() {
        let mut map = FactsMap::new(FactsConfig {
            max_entries: 2,
            ..config()
        });
        map.publish(
            "old.service",
            Record::Facts(Box::new(fresh_facts("old.service"))),
            10,
        );
        map.publish(
            "middle.service",
            Record::Facts(Box::new(fresh_facts("middle.service"))),
            20,
        );
        map.publish(
            "new.service",
            Record::Facts(Box::new(fresh_facts("new.service"))),
            30,
        );
        let kept: Vec<&str> = map.entries.keys().map(String::as_str).collect();
        assert_eq!(kept, vec!["middle.service", "new.service"]);
        assert_eq!(map.entries.len(), 2, "the entry bound holds");
        assert_eq!(map.in_flight.len(), 0);
    }

    #[test]
    fn the_byte_bound_evicts_the_oldest_and_a_single_oversized_record_is_too_large() {
        // 2 KiB holds one projected record of this shape but not two.
        let mut map = FactsMap::new(FactsConfig {
            max_bytes: 2_000,
            ..config()
        });
        map.publish(
            "one.service",
            Record::Facts(Box::new(fresh_facts("one.service"))),
            10,
        );
        map.publish(
            "two.service",
            Record::Facts(Box::new(fresh_facts("two.service"))),
            20,
        );
        map.publish(
            "three.service",
            Record::Facts(Box::new(fresh_facts("three.service"))),
            30,
        );
        let kept: Vec<&str> = map.entries.keys().map(String::as_str).collect();
        assert_eq!(kept, vec!["three.service"]);
        assert!(map.bytes <= map.config.max_bytes, "the byte bound holds");

        let mut huge = fresh_facts("huge.service");
        huge.slices = vec![row("a.slice"), row("b.slice")];
        map.publish("huge.service", Record::Facts(Box::new(huge)), 40);
        let entry = map
            .entries
            .get("huge.service")
            .expect("the typed failure is kept");
        assert_eq!(entry.record, Record::Retry(FactsState::TooLarge));
        assert_eq!(map.entries.len(), 2, "the entry bound still holds");
    }

    #[test]
    fn a_record_with_paths_wider_than_a_unit_name_is_charged_what_it_stores() {
        // Kills the per-row charge that reserved only two unit-name strings: a deep control
        // group's ancestor strings are longer, and the record would then exceed
        // `facts_max_bytes` while the map still claimed it fit.
        let wide = format!("/{}", "a".repeat(1_000));
        let mut facts = fresh_facts("foo.service");
        facts.control_group = wide.clone();
        facts.slices[0].control_group = wide;
        let mut map = FactsMap::new(FactsConfig {
            max_bytes: 2_000,
            ..config()
        });
        map.publish("foo.service", Record::Facts(Box::new(facts)), 10);
        let entry = map.entries.get("foo.service").expect("published");
        assert_eq!(entry.record, Record::Retry(FactsState::TooLarge));
        assert!(map.bytes <= map.config.max_bytes);
    }

    #[test]
    fn a_stored_failure_is_repeated_without_reacquiring_while_fresh() {
        // The chosen retry policy: a stored failure is answered immediately and is re-acquired
        // only after its entry is stale. A per-retry re-admission would put `foo.service`
        // in flight here and spawn a child for every retry of a structural failure.
        let (queue, _requests) = sync_channel(1);
        let mut map = FactsMap::new(config());
        map.publish("foo.service", Record::Retry(FactsState::SourceLost), 10);
        let handle = HostFactsHandle {
            shared: Arc::new(std::sync::Mutex::new(map)),
            queue: Some(queue),
            alive: Arc::new(AtomicBool::new(true)),
        };
        assert_eq!(
            handle.answer("foo.service", 11),
            FactsAnswer::Retry(FactsState::SourceLost)
        );
        assert!(handle.shared.lock().expect("map").in_flight.is_empty());
    }

    #[test]
    fn a_stale_record_answers_stale_when_its_refresh_cannot_be_queued() {
        // The record is the answer: a full queue must not turn a stale fact into an
        // admission failure. Only a cold name with no record can answer `overloaded`.
        let (queue, _requests) = sync_channel(1);
        queue
            .send(String::from("other.service"))
            .expect("fill the queue");
        let mut map = FactsMap::new(config());
        map.publish(
            "foo.service",
            Record::Facts(Box::new(fresh_facts("foo.service"))),
            10,
        );
        let handle = HostFactsHandle {
            shared: Arc::new(std::sync::Mutex::new(map)),
            queue: Some(queue),
            alive: Arc::new(AtomicBool::new(true)),
        };
        assert_eq!(
            handle.answer("foo.service", 11 + config().max_age_ns),
            FactsAnswer::Retry(FactsState::Stale)
        );
        assert!(handle.shared.lock().expect("map").in_flight.is_empty());
    }

    #[test]
    fn a_reply_over_the_observer_bound_is_refused_before_any_slice_is_read() {
        // The fixture has no cgroup directory at all, so a worker that verified the tree
        // before it judged the reply would answer `facts-source-lost`. `facts-too-large`
        // proves the projection ran first; the second run with a wide bound proves the
        // bound — not the absent tree — is what decided the first answer.
        let mut control_group = String::new();
        for index in 0..10 {
            control_group.push_str(&format!("/s{index}.slice"));
        }
        control_group.push_str("/foo.service");
        let sources = HostFacts {
            resolver: Box::new(CgroupResolver(control_group)),
            fs: Box::new(MemFs::new()),
            authored_fragment_roots: vec![std::path::PathBuf::from("/usr/lib/systemd/system")],
        };
        let narrow = FactsConfig {
            reply_max_bytes: 4_096,
            ..config()
        };
        assert_eq!(
            acquire(&sources, &narrow, "foo.service"),
            Record::Retry(FactsState::TooLarge)
        );
        let wide = FactsConfig {
            reply_max_bytes: 65_536,
            ..config()
        };
        assert_eq!(
            acquire(&sources, &wide, "foo.service"),
            Record::Retry(FactsState::SourceLost),
            "with a wide bound the missing directory is what refuses"
        );
    }

    #[test]
    fn a_f64_fact_wider_than_the_leaf_budget_is_unknown() {
        // `Display` prints an `f64` in full decimal notation, so 1e-300 is 300+ bytes.
        // Kills the mutation that adds the fact to the record without the width check:
        // no leaf budget could bound a reply that carries it.
        use hostobs_kernel::resource_limits::Fact as KernelFact;
        assert_eq!(limits_fact(KernelFact::f64(1e-300)), Fact::unknown());
        assert_eq!(limits_fact(KernelFact::f64(99.99)), Fact::f64(99.99));
    }

    #[test]
    fn a_stored_refusal_is_served_with_its_own_code() {
        let (handle, worker, _now) =
            worker_with(Box::new(NotRunningResolver), MemFs::new(), config());
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Retry(FactsState::Cold)
        );
        assert!(handle.wait_idle(Instant::now() + Duration::from_secs(30)));
        assert_eq!(
            handle.answer("foo.service", 1),
            FactsAnswer::Refused(LimitsRefusal::UnitNotRunning),
            "the map returns the refusal the worker published, not Internal"
        );
        drop(handle);
        worker.shutdown();
    }

    #[test]
    fn a_resolver_refusal_is_a_complete_typed_answer() {
        let sources = HostFacts {
            resolver: Box::new(super::RefusingResolver),
            fs: Box::new(MemFs::new()),
            authored_fragment_roots: Vec::new(),
        };
        assert_eq!(
            acquire(&sources, &config(), "foo.service"),
            Record::Refused(LimitsRefusal::Internal),
            "no refusal is a partial slice read"
        );

        let mut map = FactsMap::new(config());
        map.publish(
            "foo.service",
            Record::Refused(LimitsRefusal::UnitNotRunning),
            5,
        );
        let handle = HostFactsHandle {
            shared: Arc::new(std::sync::Mutex::new(map)),
            queue: None,
            alive: Arc::new(AtomicBool::new(true)),
        };
        assert_eq!(
            handle.answer("foo.service", 6),
            FactsAnswer::Refused(LimitsRefusal::Internal),
            "a handle without a queue refuses rather than reporting a mutable map"
        );
    }

    #[test]
    fn a_record_is_read_only_after_every_source_directory_is_verified() {
        // The root slice exists, but `system.slice` does not: the record must be one typed
        // failure, never rows whose leaves are `unknown`.
        let mut fs = MemFs::new();
        add_slice(&mut fs, "", 20);
        let sources = HostFacts {
            resolver: Box::new(CannedResolver),
            fs: Box::new(fs),
            authored_fragment_roots: vec![std::path::PathBuf::from("/usr/lib/systemd/system")],
        };
        assert_eq!(
            acquire(&sources, &config(), "foo.service"),
            Record::Retry(FactsState::SourceLost)
        );
        assert!(Path::new(CGROUP_MOUNT).is_absolute());
    }
}
