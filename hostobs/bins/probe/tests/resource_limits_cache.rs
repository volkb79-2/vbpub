//! `resource-limits/1`'s per-tick resolution cache (HOB-126, `D-HOB126-1`).
//!
//! The cache belongs to the published tick, not to the request clock: every request naming
//! one unit inside one tick is answered from the one bounded resolution the first request
//! paid for, and a refusal is kept the same way, while the tick's cache keeps the name — so a
//! retry loop cannot multiply the `systemctl show` children either. A name the map has no
//! room to keep (past `MAX_CACHED_UNITS`) is resolved per request. The slice facts are
//! deliberately not cached: each request reads its own memory, `cpu.max` and PSI files.

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};

use hostobs_kernel::fs::{Entry, Fs, FsError, MemFs, Meta};
use hostobs_probe::live::{HostFacts, ProbeBackend, MAX_CACHED_UNITS};
use hostobs_probe::sampler::{Published, Tick};
use hostobs_probe::systemd::{Resolution, UnitResolver};
use hostobs_serve::backend::{Backend, Identity, TickData};
use hostobs_serve::resource_limits::{Fact, LimitsArgs, LimitsRefusal};
use hostobs_store::annotate::Annotator;
use hostobs_store::fsio::testdir::TempDir;
use hostobs_store::store::{Store, StoreConfig};
use hostobs_store::tmpfs::MountTable;

const CGROUP_MOUNT: &str = "/sys/fs/cgroup";
const WALL: i64 = 1_700_000_000_000_000_000;

fn authored_roots() -> Vec<PathBuf> {
    vec![
        PathBuf::from("/etc/systemd/system"),
        PathBuf::from("/usr/lib/systemd/system"),
    ]
}

/// What the counting resolver answers.
#[derive(Clone, Copy)]
enum Answer {
    /// A loaded unit below an authored root; its control group follows the request name.
    Unit,
    /// A loaded, authored unit whose `ControlGroup` is empty: `systemd::resolve` refuses
    /// `unit-not-running` from the chain, after the seam answered.
    NotRunning,
    /// A loaded, authored unit whose `ControlGroup` is not absolute: `systemd::resolve`
    /// refuses `cgroup-path-not-absolute` from the chain, before any slice is read.
    Relative,
    /// Every name is refused with this refusal, before any slice is read.
    Refused(LimitsRefusal),
}

/// The resolver's counting log, and the canned answer a test can switch between ticks.
#[derive(Clone)]
struct ResolverLog {
    calls: Arc<AtomicUsize>,
    units: Arc<Mutex<Vec<String>>>,
    answer: Arc<Mutex<Answer>>,
}

impl ResolverLog {
    /// Answer every later call with `next`, so a test can make a unit start or stop.
    fn answer_with(&self, next: Answer) {
        *self.answer.lock().expect("answer") = next;
    }
}

/// A resolver that counts its calls and records the units it was asked about.
struct CountingResolver {
    log: ResolverLog,
}

impl UnitResolver for CountingResolver {
    fn show(&self, unit: &str) -> Result<Resolution, LimitsRefusal> {
        self.log.calls.fetch_add(1, Ordering::SeqCst);
        self.log
            .units
            .lock()
            .expect("unit log")
            .push(unit.to_owned());
        let answer = *self.log.answer.lock().expect("answer");
        match answer {
            Answer::Unit => Ok(Resolution {
                load_state: String::from("loaded"),
                fragment_path: String::from("/usr/lib/systemd/system/foo.service"),
                control_group: format!("/system.slice/{unit}"),
            }),
            Answer::NotRunning => Ok(Resolution {
                load_state: String::from("loaded"),
                fragment_path: String::from("/usr/lib/systemd/system/foo.service"),
                control_group: String::new(),
            }),
            Answer::Relative => Ok(Resolution {
                load_state: String::from("loaded"),
                fragment_path: String::from("/usr/lib/systemd/system/foo.service"),
                control_group: String::from("system.slice/foo.service"),
            }),
            Answer::Refused(refusal) => Err(refusal),
        }
    }
}

fn fixture_store(temp: &TempDir) -> Store {
    let config = StoreConfig::plan_v4(temp.path(), 42, 1).expect("store config");
    let mounts = MountTable::parse("tmpfs / tmpfs rw 0 0\n").expect("injected tmpfs mount");
    Store::open_with_mounts(config, Some(mounts)).expect("open fixture store")
}

fn identity() -> Identity {
    Identity {
        server: String::from("hostobs-probe"),
        boot_id: String::from("00112233-4455-6677-8899-aabbccddeeff"),
        epoch: 42,
        features: Vec::new(),
    }
}

fn tick(seq: u64) -> Arc<Tick> {
    Arc::new(Tick::new(TickData::example(seq, &[], &[]), 0))
}

/// A backend whose one published tick has already been stored, plus its resolver log.
fn backend_for<F: Fs + Send + 'static>(
    answer: Answer,
    fs: F,
    temp: &TempDir,
    published: &Arc<Published>,
) -> (ProbeBackend, ResolverLog) {
    published.store(tick(1));
    let log = ResolverLog {
        calls: Arc::new(AtomicUsize::new(0)),
        units: Arc::new(Mutex::new(Vec::new())),
        answer: Arc::new(Mutex::new(answer)),
    };
    let host_facts = HostFacts {
        resolver: Box::new(CountingResolver { log: log.clone() }),
        fs: Box::new(fs),
        authored_fragment_roots: authored_roots(),
    };
    let backend = ProbeBackend::new(
        identity(),
        Arc::clone(published),
        fixture_store(temp),
        Annotator::new(50, 64).expect("deployed annotation limits"),
        host_facts,
        || 0,
    );
    (backend, log)
}

fn args(unit: &str) -> LimitsArgs {
    LimitsArgs {
        unit: unit.to_owned(),
    }
}

/// The fixture cgroup tree: `system.slice` below `/`.
fn slices() -> MemFs {
    let mut fs = MemFs::new();
    add_slice(&mut fs, "/system.slice", "4096\n", "20000 100000\n", 10);
    add_slice(&mut fs, "", "8192\n", "max 100000\n", 20);
    fs
}

fn add_slice(fs: &mut MemFs, path: &str, memory: &str, quota: &str, inode: u64) {
    fs.directory(format!("{CGROUP_MOUNT}{path}"), inode);
    fs.file(
        format!("{CGROUP_MOUNT}{path}/memory.current"),
        memory,
        inode,
    );
    fs.file(
        format!("{CGROUP_MOUNT}{path}/memory.max"),
        "max\n",
        inode + 1,
    );
    fs.file(format!("{CGROUP_MOUNT}{path}/cpu.max"), quota, inode + 2);
    fs.file(
        format!("{CGROUP_MOUNT}{path}/cpu.pressure"),
        "some avg10=1.00 avg60=0.50 avg300=0.25 total=1\n\
         full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
        inode + 3,
    );
}

/// The fixture tree behind the request path, with the one write a test needs.
#[derive(Clone, Debug)]
struct SharedFs {
    tree: Arc<Mutex<MemFs>>,
}

impl SharedFs {
    fn new(tree: MemFs) -> SharedFs {
        SharedFs {
            tree: Arc::new(Mutex::new(tree)),
        }
    }

    fn update(&self, path: &str, bytes: &str, inode: u64) {
        self.tree
            .lock()
            .expect("fixture fs")
            .file(path, bytes, inode);
    }
}

impl Fs for SharedFs {
    fn read(&self, path: &Path, max_bytes: usize) -> Result<Vec<u8>, FsError> {
        self.tree.lock().expect("fixture fs").read(path, max_bytes)
    }

    fn list(&self, path: &Path, max_entries: usize) -> Result<Vec<Entry>, FsError> {
        self.tree
            .lock()
            .expect("fixture fs")
            .list(path, max_entries)
    }

    fn read_prefix(&self, path: &Path, max_bytes: usize) -> Result<Vec<u8>, FsError> {
        self.tree
            .lock()
            .expect("fixture fs")
            .read_prefix(path, max_bytes)
    }

    fn meta(&self, path: &Path) -> Result<Meta, FsError> {
        self.tree.lock().expect("fixture fs").meta(path)
    }
}

/// An `Fs` that counts every slice read, so a refusal witness can show that no cgroup file was
/// opened instead of only that the refusal was returned.
#[derive(Clone, Debug)]
struct CountingFs {
    tree: SharedFs,
    reads: Arc<AtomicUsize>,
}

impl Fs for CountingFs {
    fn read(&self, path: &Path, max_bytes: usize) -> Result<Vec<u8>, FsError> {
        self.reads.fetch_add(1, Ordering::SeqCst);
        self.tree.read(path, max_bytes)
    }

    fn list(&self, path: &Path, max_entries: usize) -> Result<Vec<Entry>, FsError> {
        self.reads.fetch_add(1, Ordering::SeqCst);
        self.tree.list(path, max_entries)
    }

    fn read_prefix(&self, path: &Path, max_bytes: usize) -> Result<Vec<u8>, FsError> {
        self.reads.fetch_add(1, Ordering::SeqCst);
        self.tree.read_prefix(path, max_bytes)
    }

    fn meta(&self, path: &Path) -> Result<Meta, FsError> {
        self.reads.fetch_add(1, Ordering::SeqCst);
        self.tree.meta(path)
    }
}

#[test]
fn one_tick_resolves_a_unit_once_however_many_requests_name_it() {
    let temp = TempDir::new("limits-cache-one-tick");
    let published = Arc::new(Published::new(1_000_000, WALL));
    let (backend, log) = backend_for(Answer::Unit, SharedFs::new(slices()), &temp, &published);

    for _ in 0..5 {
        let facts = backend
            .resource_limits(&args("foo.service"))
            .expect("an authored unit");
        assert_eq!(facts.unit, "foo.service");
        assert_eq!(facts.control_group, "/system.slice/foo.service");
        assert_eq!(facts.slices[0].memory.current, Fact::u64(4096));
    }
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        1,
        "five requests naming one unit inside one published tick are one resolution"
    );
    assert_eq!(
        log.units.lock().expect("unit log").as_slice(),
        ["foo.service"],
        "a cached answer never asks the resolver again"
    );

    let facts = backend
        .resource_limits(&args("bar.service"))
        .expect("an authored unit");
    assert_eq!(facts.control_group, "/system.slice/bar.service");
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        2,
        "a second unit in the same tick pays its own bounded resolution"
    );
    assert_eq!(
        log.units.lock().expect("unit log").as_slice(),
        ["foo.service", "bar.service"]
    );
}

#[test]
fn the_tick_cache_is_capped_and_never_evicts_an_answer_it_served() {
    let temp = TempDir::new("limits-cache-cap");
    let published = Arc::new(Published::new(1_000_000, WALL));
    let (backend, log) = backend_for(Answer::Unit, SharedFs::new(slices()), &temp, &published);

    // The documented cap is 128 (`CHANGES.md`, HOB-126's row): one hot unit name per live
    // observer, and the observer level admits 128 connections (`crates/serve/src/limits.rs`, the
    // observer's `max_connections`). This literal is written here, not read from the constant
    // under test, so a cap moved to any other number is a red test rather than a test that moves
    // with the code. The bound on one name (`MAX_UNIT_BYTES`, 256 B) is why 128 names are about
    // 40 KiB, a fraction of the observer level's control queue.
    const DOCUMENTED_CAP: usize = 128;
    assert_eq!(
        MAX_CACHED_UNITS, DOCUMENTED_CAP,
        "the cap is the observer level's distinct-name count, not a free number"
    );

    // Fill the map with exactly the names it keeps: `unit0` .. `unit127`. Every first request
    // pays its own bounded resolution whatever the cap is, so this loop alone cannot tell a cap
    // from no cap.
    for index in 0..MAX_CACHED_UNITS {
        let facts = backend
            .resource_limits(&args(&format!("unit{index}.service")))
            .expect("an authored unit");
        assert_eq!(facts.unit, format!("unit{index}.service"));
    }
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        MAX_CACHED_UNITS,
        "each distinct name inside the cap pays one bounded resolution"
    );

    // The last name that filled the map is kept: repeating it must not call. A cap of 1 would
    // have kept only `unit0`, so this repeat would pay and the count would be `MAX + 1`.
    let last_kept = format!("unit{}.service", MAX_CACHED_UNITS - 1);
    let facts = backend
        .resource_limits(&args(&last_kept))
        .expect("an authored unit");
    assert_eq!(facts.control_group, format!("/system.slice/{last_kept}"));
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        MAX_CACHED_UNITS,
        "the name that filled the map is kept and answered from the tick's cache"
    );

    // A name from the middle of the fill proves filling did not evict an older entry: repeating
    // it must not call either, so "never evicts" names an entry other than the first one.
    let middle = format!("unit{}.service", MAX_CACHED_UNITS / 2);
    backend
        .resource_limits(&args(&middle))
        .expect("an authored unit");
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        MAX_CACHED_UNITS,
        "filling the map evicts no name it already kept"
    );

    // The first name past the cap is answered, and its call count is what proves it was not
    // kept: the first request pays its resolution, then the repeat pays again. A cap of
    // `MAX + 1` (or no cap) would have kept this name, so the repeat would not call and the
    // count would stay at `MAX + 1`.
    let over = format!("unit{MAX_CACHED_UNITS}.service");
    let facts = backend
        .resource_limits(&args(&over))
        .expect("an authored unit");
    assert_eq!(facts.unit, over, "the first name past the cap is answered");
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        MAX_CACHED_UNITS + 1,
        "the first name past the cap pays its bounded resolution"
    );
    let facts = backend
        .resource_limits(&args(&over))
        .expect("an authored unit");
    assert_eq!(
        facts.unit, over,
        "past the cap every distinct name still pays its own bounded resolution and is answered correctly"
    );
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        MAX_CACHED_UNITS + 2,
        "past `MAX_CACHED_UNITS` a name is resolved and not stored"
    );

    // The names kept before those unkept requests are still kept: a policy that evicted on
    // overflow would have dropped them, and this repeat would pay again.
    backend
        .resource_limits(&args(&last_kept))
        .expect("an authored unit");
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        MAX_CACHED_UNITS + 2,
        "a name answered while the map was full never evicts a name the tick already served"
    );
}

#[test]
fn a_refusal_is_kept_for_the_same_tick_so_a_retry_loop_cannot_multiply_the_resolver() {
    let temp = TempDir::new("limits-cache-refusal");
    let published = Arc::new(Published::new(1_000_000, WALL));
    let (backend, log) = backend_for(
        Answer::Refused(LimitsRefusal::UnitUnresolvable),
        SharedFs::new(MemFs::new()),
        &temp,
        &published,
    );

    for _ in 0..4 {
        assert_eq!(
            backend.resource_limits(&args("missing.service")),
            Err(LimitsRefusal::UnitUnresolvable),
            "the cached refusal is the same refusal, not a fresh resolver answer"
        );
    }
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        1,
        "a retry loop inside one tick asks systemd once"
    );
    assert_eq!(
        log.units.lock().expect("unit log").as_slice(),
        ["missing.service"]
    );
}

#[test]
fn a_chain_refusal_is_kept_for_the_tick_and_the_next_tick_sees_the_unit_run() {
    let temp = TempDir::new("limits-cache-chain-refusal");
    let published = Arc::new(Published::new(1_000_000, WALL));
    let (mut backend, log) = backend_for(
        Answer::NotRunning,
        SharedFs::new(slices()),
        &temp,
        &published,
    );

    for _ in 0..3 {
        assert_eq!(
            backend.resource_limits(&args("idle.service")),
            Err(LimitsRefusal::UnitNotRunning),
            "a loaded unit with an empty control group is `unit-not-running` (WIRE §4.13)"
        );
    }
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        1,
        "the refusal the chain produced is kept, not only a refusal from the resolver seam"
    );

    // The unit starts inside the same tick: the seam could now answer a control group, but
    // the tick's resolution is `unit-not-running` and stays so until the tick advances.
    log.answer_with(Answer::Unit);
    assert_eq!(
        backend.resource_limits(&args("idle.service")),
        Err(LimitsRefusal::UnitNotRunning),
        "a unit that starts mid-tick keeps the tick's refusal"
    );
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        1,
        "the cached refusal answers without asking the seam again"
    );

    // The next published tick re-establishes the resolution and sees the running unit.
    published.store(tick(2));
    assert!(backend.begin_turn(2));
    let facts = backend
        .resource_limits(&args("idle.service"))
        .expect("the unit runs in tick 2");
    assert_eq!(facts.control_group, "/system.slice/idle.service");
    assert_eq!(facts.slices[0].memory.current, Fact::u64(4096));
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        2,
        "the tick boundary is where `unit-not-running` becomes a resolved running unit"
    );
}

#[test]
fn the_second_request_does_not_reach_the_resolver_and_reads_fresh_slice_facts() {
    let temp = TempDir::new("limits-cache-second-request");
    let published = Arc::new(Published::new(1_000_000, WALL));
    let fs = SharedFs::new(slices());
    let (mut backend, log) = backend_for(Answer::Unit, fs.clone(), &temp, &published);

    let first = backend
        .resource_limits(&args("foo.service"))
        .expect("an authored unit");
    assert_eq!(first.slices[0].memory.current, Fact::u64(4096));
    assert_eq!(log.calls.load(Ordering::SeqCst), 1);

    // The fixture tree changes between the two requests: the second answer must show the
    // new file contents even though its resolution came from the tick cache.
    fs.update(
        &format!("{CGROUP_MOUNT}/system.slice/memory.current"),
        "8192\n",
        11,
    );
    let second = backend
        .resource_limits(&args("foo.service"))
        .expect("an authored unit");
    assert_eq!(
        second.slices[0].memory.current,
        Fact::u64(8192),
        "the slice facts are read for every request, not cached with the resolution"
    );
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        1,
        "the second request naming the same unit never reaches the resolver"
    );

    // The next published tick no longer owns the cache, so the same unit resolves again.
    published.store(tick(2));
    assert!(backend.begin_turn(2));
    let third = backend
        .resource_limits(&args("foo.service"))
        .expect("an authored unit");
    assert_eq!(third.slices[0].memory.current, Fact::u64(8192));
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        2,
        "a resolution belongs to the tick that paid for it and no longer"
    );

    // The key is the published sequence, not the turn's clock: `begin_turn` sets `now_ns` too,
    // so a cache keyed on the clock would read this as a new turn. Advancing only the clock,
    // while tick 2 stays the published tick, must not resolve again.
    assert!(!backend.begin_turn(3), "the published tick is still 2");
    let fourth = backend
        .resource_limits(&args("foo.service"))
        .expect("an authored unit");
    assert_eq!(fourth.slices[0].memory.current, Fact::u64(8192));
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        2,
        "the cache is keyed by the published sequence: a newer turn's clock alone resolves \
         nothing"
    );
}

#[test]
fn an_authored_unit_answers_with_its_cgroup_and_each_enclosing_slice() {
    let temp = TempDir::new("limits-cache-facts");
    let published = Arc::new(Published::new(1_000_000, WALL));
    let (backend, _log) = backend_for(Answer::Unit, SharedFs::new(slices()), &temp, &published);

    let facts = backend
        .resource_limits(&args("foo.service"))
        .expect("an authored unit");
    assert_eq!(facts.unit, "foo.service");
    assert_eq!(facts.control_group, "/system.slice/foo.service");
    let units: Vec<&str> = facts.slices.iter().map(|row| row.unit.as_str()).collect();
    assert_eq!(units, vec!["system.slice", "-.slice"]);
    assert_eq!(facts.slices[0].control_group, "/system.slice");
    assert_eq!(facts.slices[0].memory.current, Fact::u64(4096));
    assert_eq!(facts.slices[0].memory.max, Fact::max());
    assert_eq!(facts.slices[0].cpu.max.quota, Fact::u64(20_000));
    assert_eq!(facts.slices[0].psi.cpu.some.avg10, Fact::f64(1.0));
    assert_eq!(facts.slices[1].control_group, "/");
    assert_eq!(facts.slices[1].memory.current, Fact::u64(8192));
    assert_eq!(facts.slices[1].cpu.max.quota, Fact::max());
}

#[test]
fn a_relative_control_group_is_refused_before_any_slice_is_read() {
    let temp = TempDir::new("limits-cache-relative-cgroup");
    let published = Arc::new(Published::new(1_000_000, WALL));
    let reads = Arc::new(AtomicUsize::new(0));
    let (backend, log) = backend_for(
        Answer::Relative,
        CountingFs {
            tree: SharedFs::new(MemFs::new()),
            reads: Arc::clone(&reads),
        },
        &temp,
        &published,
    );

    assert_eq!(
        backend.resource_limits(&args("foo.service")),
        Err(LimitsRefusal::CgroupPathNotAbsolute),
        "a relative control group is not a cgroup"
    );
    assert_eq!(
        log.calls.load(Ordering::SeqCst),
        1,
        "the refusal comes from the resolver's chain"
    );
    assert_eq!(
        reads.load(Ordering::SeqCst),
        0,
        "the chain is refused before any slice file is read"
    );
}

#[test]
fn a_resolver_that_systemd_cannot_answer_with_refuses_the_request() {
    let temp = TempDir::new("limits-cache-unresolvable");
    let published = Arc::new(Published::new(1_000_000, WALL));
    let (backend, log) = backend_for(
        Answer::Refused(LimitsRefusal::UnitUnresolvable),
        SharedFs::new(MemFs::new()),
        &temp,
        &published,
    );

    assert_eq!(
        backend.resource_limits(&args("foo.service")),
        Err(LimitsRefusal::UnitUnresolvable),
        "no resolution"
    );
    assert_eq!(log.calls.load(Ordering::SeqCst), 1);
}
