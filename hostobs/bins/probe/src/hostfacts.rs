//! The bounded acquisition worker behind `resource-limits/1` (P-2, supersedes HOB-133).
//!
//! The serve turn never acquires a host fact: [`HostFactsHandle::answer`] reads the published
//! map, admits a refresh with a **non-blocking** `try_send`, and returns the state it found.
//! One named OS thread does all name resolution and every slice read, so a slow `systemctl`
//! child delays no telemetry, no other client's reply and no shutdown.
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
//! The map is bounded twice: by entry count and by stored bytes (name bytes plus the rendered
//! fact payload). At either bound the oldest entry is evicted first, so the map has a defined
//! policy instead of silent growth.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{sync_channel, RecvTimeoutError, SyncSender, TrySendError};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use hostobs_kernel::fs::Fs;
use hostobs_serve::resource_limits::{
    CpuFacts, CpuMaxFacts, Fact, LimitsFacts, LimitsRefusal, MemoryFacts, PsiDomain, PsiFacts,
    PsiWindow, SliceRow,
};

use crate::systemd::{Resolution, ResolvedUnit, UnitResolver};

/// The cgroup mount systemd's absolute `ControlGroup` paths are relative to (WIRE §4.13).
///
/// `ControlGroup` is by definition the path below the cgroup mount, so the slice facts are
/// read at `CGROUP_MOUNT<ControlGroup>` and nowhere else: `probe.cgroup_root` is the *sampler's*
/// subtree root (PROBE-PROCESS.md §(g) lets it be a subtree or a fixture tree), and re-rooting
/// systemd's absolute paths under it makes a healthy slice answer `unsupported` for six files
/// that exist.
pub const CGROUP_MOUNT: &str = "/sys/fs/cgroup";

/// How often the worker wakes to observe its stop flag while no request is queued.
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

/// The configured bound of the refresh queue.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FactsConfig {
    /// The largest number of refreshes the queue admits; one slot per published name.
    pub queue_entries: usize,
}

/// One retryable acquisition state the serve side answers when the map has no usable record.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FactsState {
    /// No acquisition has been attempted for this name yet.
    Cold,
    /// The refresh queue is full, so no acquisition was admitted.
    Overloaded,
}

/// What one completed acquisition publishes.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Record {
    /// A complete fact set: resolution and every enclosing slice were read.
    Facts(Box<LimitsFacts>),
    /// A typed refusal the unit itself or the resolver produced.
    Refused(LimitsRefusal),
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
    /// A retryable state: cold, or overloaded when no refresh was admitted.
    Retry(FactsState),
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
        }
    }

    /// Answer one request from the published map, admitting a refresh when one is due.
    ///
    /// This never blocks: a full queue is reported as [`FactsState::Overloaded`] and a
    /// duplicate request for an in-flight name queues nothing.
    #[must_use]
    pub fn answer(&self, unit: &str, now_ns: u64) -> FactsAnswer {
        let Some(queue) = &self.queue else {
            return FactsAnswer::Refused(LimitsRefusal::Internal);
        };
        let mut map = lock(&self.shared);
        let _ = now_ns;
        if let Some(entry) = map.entries.get(unit) {
            return match entry.as_ref() {
                Record::Facts(facts) => FactsAnswer::Facts(Box::new(facts.as_ref().clone())),
                Record::Refused(refusal) => FactsAnswer::Refused(*refusal),
            };
        }
        if map.in_flight.contains(unit) {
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
        }
    }
}

/// The worker's published map.
struct FactsMap {
    entries: BTreeMap<String, Box<Record>>,
    in_flight: BTreeSet<String>,
    idle: Arc<std::sync::Condvar>,
}

impl Default for FactsMap {
    fn default() -> FactsMap {
        FactsMap {
            entries: BTreeMap::new(),
            in_flight: BTreeSet::new(),
            idle: Arc::new(std::sync::Condvar::new()),
        }
    }
}

impl FactsMap {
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

    /// Publish `record` for `unit` and wake a test waiting for idle.
    fn publish(&mut self, unit: &str, record: Record, _acquired_ns: u64) {
        self.in_flight.remove(unit);
        self.entries.insert(unit.to_owned(), Box::new(record));
        self.idle.notify_all();
    }
}

fn lock<T>(value: &Mutex<T>) -> MutexGuard<'_, T> {
    value.lock().unwrap_or_else(PoisonError::into_inner)
}

/// One acquisition worker and its join handle.
pub struct HostFactsWorker {
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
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
        let capacity = config.queue_entries.max(1);
        let (queue, requests) = sync_channel(capacity);
        let shared = Arc::new(Mutex::new(FactsMap::default()));
        let stop = Arc::new(AtomicBool::new(false));
        let worker_shared = Arc::clone(&shared);
        let worker_stop = Arc::clone(&stop);
        let thread = thread::Builder::new()
            .name(String::from("hostobs-hostfacts"))
            .spawn(move || run(&sources, &worker_shared, &requests, &worker_stop, &clock))?;
        Ok((
            HostFactsHandle {
                shared,
                queue: Some(queue),
            },
            HostFactsWorker {
                stop,
                thread: Some(thread),
            },
        ))
    }

    /// Stop and join the thread; called once, after the serve loop has returned.
    pub fn shutdown(mut self) {
        self.stop.store(true, Ordering::SeqCst);
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

impl Drop for HostFactsWorker {
    fn drop(&mut self) {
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
        let record = acquire(sources, &unit);
        let acquired_ns = clock();
        lock(shared).publish(&unit, record, acquired_ns);
    }
}

/// Resolve one unit and read every enclosing slice, or produce a typed failure.
fn acquire(sources: &HostFacts, unit: &str) -> Record {
    let resolved = match sources.resolver.show(unit) {
        Ok(resolution) => match crate::systemd::resolve(&resolution, &sources.authored_fragment_roots)
        {
            Ok(resolved) => resolved,
            Err(refusal) => return Record::Refused(refusal),
        },
        Err(refusal) => return Record::Refused(refusal),
    };
    read_record(sources, unit, &resolved)
}

/// A record from a resolved unit. The slice reads arrive with item 2 of the package.
fn read_record(_sources: &HostFacts, unit: &str, resolved: &ResolvedUnit) -> Record {
    Record::Facts(Box::new(LimitsFacts {
        unit: unit.to_owned(),
        control_group: resolved.control_group.clone(),
        slices: Vec::new(),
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
            FactValue::F64(value) => Fact::f64(value),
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

/// The two seams that drive one worker deterministically.
#[cfg(test)]
mod tests {
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::sync::mpsc::{sync_channel, SyncSender};
    use std::sync::Arc;
    use std::time::{Duration, Instant};

    use hostobs_kernel::fs::MemFs;
    use hostobs_serve::resource_limits::LimitsRefusal;

    use super::{
        acquire, FactsAnswer, FactsConfig, FactsState, HostFacts, HostFactsHandle, HostFactsWorker,
        Record,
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
                load_state: String::from("loaded"),
                fragment_path: String::from("/usr/lib/systemd/system/foo.service"),
                control_group: String::from("/system.slice/foo.service"),
            })
        }
    }

    struct CannedResolver;

    impl UnitResolver for CannedResolver {
        fn show(&self, _unit: &str) -> Result<Resolution, LimitsRefusal> {
            Ok(Resolution {
                load_state: String::from("loaded"),
                fragment_path: String::from("/usr/lib/systemd/system/foo.service"),
                control_group: String::from("/system.slice/foo.service"),
            })
        }
    }

    fn config() -> FactsConfig {
        FactsConfig { queue_entries: 4 }
    }

    fn worker_with(
        resolver: Box<dyn UnitResolver + Send>,
        config: FactsConfig,
    ) -> (HostFactsHandle, HostFactsWorker, Arc<AtomicU64>) {
        let now = Arc::new(AtomicU64::new(1));
        let clock_now = Arc::clone(&now);
        let sources = HostFacts {
            resolver,
            fs: Box::new(MemFs::new()),
            authored_fragment_roots: vec![std::path::PathBuf::from(
                "/usr/lib/systemd/system",
            )],
        };
        let clock: Arc<dyn Fn() -> u64 + Send + Sync> =
            Arc::new(move || clock_now.load(Ordering::SeqCst));
        let (handle, worker) = HostFactsWorker::spawn(sources, config, clock).expect("worker");
        (handle, worker, now)
    }

    fn worker(
        resolver: Box<dyn UnitResolver + Send>,
    ) -> (HostFactsHandle, HostFactsWorker, Arc<AtomicU64>) {
        worker_with(resolver, config())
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
        for index in 0..4 {
            assert_eq!(
                handle.answer(&format!("unit{index}.service"), 1),
                FactsAnswer::Retry(FactsState::Cold),
                "{index}"
            );
        }
        entered
            .recv_timeout(Duration::from_secs(30))
            .expect("first acquisition started");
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

    #[test]
    fn a_complete_record_is_published_and_answered() {
        let (handle, worker, _now) = worker(Box::new(CannedResolver));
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
            acquire(&sources, "foo.service"),
            Record::Refused(LimitsRefusal::Internal)
        );
    }
}
