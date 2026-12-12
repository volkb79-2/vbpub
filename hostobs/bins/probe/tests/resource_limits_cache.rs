//! `resource-limits/1`'s per-tick resolution cache (HOB-126, `D-HOB126-1`).
//!
//! The cache belongs to the published tick, not to the request clock: every request naming
//! one unit inside one tick is answered from the one bounded resolution the first request
//! paid for, and a refusal is kept the same way, so a retry loop cannot multiply the
//! `systemctl show` children either. The slice facts are deliberately not cached: each
//! request reads its own memory, `cpu.max` and PSI files.

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};

use hostobs_kernel::fs::{Entry, Fs, FsError, MemFs, Meta};
use hostobs_probe::live::{HostFacts, ProbeBackend};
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
    /// Every name is refused with this refusal, before any slice is read.
    Refused(LimitsRefusal),
}

/// A resolver that counts its calls and records the units it was asked about.
struct CountingResolver {
    answer: Answer,
    calls: Arc<AtomicUsize>,
    units: Arc<Mutex<Vec<String>>>,
}

impl UnitResolver for CountingResolver {
    fn show(&self, unit: &str) -> Result<Resolution, LimitsRefusal> {
        self.calls.fetch_add(1, Ordering::SeqCst);
        self.units
            .lock()
            .expect("unit log")
            .push(unit.to_owned());
        match self.answer {
            Answer::Unit => Ok(Resolution {
                load_state: String::from("loaded"),
                fragment_path: String::from("/usr/lib/systemd/system/foo.service"),
                control_group: format!("/system.slice/{unit}"),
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
fn backend_for(
    answer: Answer,
    fs: SharedFs,
    temp: &TempDir,
    published: &Arc<Published>,
) -> (ProbeBackend, Arc<AtomicUsize>, Arc<Mutex<Vec<String>>>) {
    published.store(tick(1));
    let calls = Arc::new(AtomicUsize::new(0));
    let units = Arc::new(Mutex::new(Vec::new()));
    let host_facts = HostFacts {
        resolver: Box::new(CountingResolver {
            answer,
            calls: Arc::clone(&calls),
            units: Arc::clone(&units),
        }),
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
    (backend, calls, units)
}

fn args(unit: &str) -> LimitsArgs {
    LimitsArgs {
        unit: unit.to_owned(),
    }
}

/// The fixture cgroup tree: `system.slice` below `/`.
fn slices() -> MemFs {
    let mut fs = MemFs::new();
    add_slice(&mut fs, "/system.slice", "4096\n", 10);
    add_slice(&mut fs, "", "8192\n", 20);
    fs
}

fn add_slice(fs: &mut MemFs, path: &str, memory: &str, inode: u64) {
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
    fs.file(format!("{CGROUP_MOUNT}{path}/cpu.max"), "20000 100000\n", inode + 2);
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

#[test]
fn one_tick_resolves_a_unit_once_however_many_requests_name_it() {
    let temp = TempDir::new("limits-cache-one-tick");
    let published = Arc::new(Published::new(1_000_000, WALL));
    let (backend, calls, units) = backend_for(
        Answer::Unit,
        SharedFs::new(slices()),
        &temp,
        &published,
    );

    for _ in 0..5 {
        let facts = backend
            .resource_limits(&args("foo.service"))
            .expect("an authored unit");
        assert_eq!(facts.unit, "foo.service");
        assert_eq!(facts.control_group, "/system.slice/foo.service");
        assert_eq!(facts.slices[0].memory.current, Fact::u64(4096));
    }
    assert_eq!(
        calls.load(Ordering::SeqCst),
        1,
        "five requests naming one unit inside one published tick are one resolution"
    );
    assert_eq!(
        units.lock().expect("unit log").as_slice(),
        ["foo.service"],
        "a cached answer never asks the resolver again"
    );

    let facts = backend
        .resource_limits(&args("bar.service"))
        .expect("an authored unit");
    assert_eq!(facts.control_group, "/system.slice/bar.service");
    assert_eq!(
        calls.load(Ordering::SeqCst),
        2,
        "a second unit in the same tick pays its own bounded resolution"
    );
    assert_eq!(
        units.lock().expect("unit log").as_slice(),
        ["foo.service", "bar.service"]
    );
}

#[test]
fn a_refusal_is_kept_for_the_same_tick_so_a_retry_loop_cannot_multiply_the_resolver() {
    let temp = TempDir::new("limits-cache-refusal");
    let published = Arc::new(Published::new(1_000_000, WALL));
    let (backend, calls, units) = backend_for(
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
        calls.load(Ordering::SeqCst),
        1,
        "a retry loop inside one tick asks systemd once"
    );
    assert_eq!(
        units.lock().expect("unit log").as_slice(),
        ["missing.service"]
    );
}
