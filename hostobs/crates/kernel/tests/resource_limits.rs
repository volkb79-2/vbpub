//! `resource-limits/1` slice facts against an in-memory cgroup tree: every absence, every
//! unparsable file, the `max` word, the root-anchored read and the enclosing-slice walk.
//!
//! These tests never touch the live host: [`MemFs`] holds the bytes the kernel would write,
//! and each test names the exact state the reader must report for them.

use std::path::{Path, PathBuf};

use hostobs_kernel::cgroup::Absence;
use hostobs_kernel::fs::MemFs;
use hostobs_kernel::resource_limits::{
    read_slice, slice_ancestors, Fact, FactState, FactValue, SliceAncestor, SliceFacts, SliceFile,
    SliceReader, FACT_STATES, SLICE_FILES,
};
use hostobs_kernel::Bounds;

const ROOT: &str = "/sys/fs/cgroup";

fn root() -> PathBuf {
    PathBuf::from(ROOT)
}

fn below(control_group: &str) -> PathBuf {
    Path::new(ROOT).join(control_group.trim_start_matches('/'))
}

/// A complete slice tree below [`ROOT`]: the four controller files and both pressure files.
fn complete_slice(control_group: &str) -> MemFs {
    let mut fs = MemFs::new();
    let path = below(control_group);
    fs.directory(path.clone(), 1);
    fs.file(path.join("memory.current"), "1048576\n", 2);
    fs.file(path.join("memory.max"), "max\n", 3);
    fs.file(path.join("memory.high"), "524288\n", 4);
    fs.file(path.join("cpu.max"), "20000 100000\n", 5);
    fs.file(
        path.join("cpu.pressure"),
        "some avg10=1.25 avg60=2.50 avg300=3.75 total=100\n\
         full avg10=0.50 avg60=0.25 avg300=0.00 total=50\n",
        6,
    );
    fs.file(
        path.join("memory.pressure"),
        "some avg10=4.00 avg60=1.50 avg300=0.25 total=7\n\
         full avg10=3.00 avg60=1.00 avg300=0.00 total=6\n",
        7,
    );
    fs
}

fn facts(fs: &MemFs, control_group: &str) -> SliceFacts {
    read_slice(fs, &root(), control_group, Bounds::POLICY)
}

/// A slice directory that exists and holds no files.
///
/// The per-file absence tests assert what a missing *file* means, so the directory they read
/// must be there: a directory that is not there makes every fact `unknown`, which is a
/// different fact and is asserted by its own test.
fn empty_slice(control_group: &str) -> MemFs {
    let mut fs = MemFs::new();
    fs.directory(below(control_group), 1);
    fs
}

fn ancestor(unit: &str, control_group: &str) -> SliceAncestor {
    SliceAncestor {
        unit: String::from(unit),
        control_group: String::from(control_group),
    }
}

fn root_slice() -> SliceAncestor {
    ancestor("-.slice", "/")
}

#[test]
fn the_memory_and_cpu_facts_are_the_kernel_values() {
    let fs = complete_slice("system.slice/foo.service");
    let slice = facts(&fs, "/system.slice/foo.service");
    assert_eq!(slice.memory.current, Fact::u64(1_048_576));
    assert_eq!(
        slice.memory.max,
        Fact::max(),
        "memory.max == `max`: no limit"
    );
    assert_eq!(slice.memory.high, Fact::u64(524_288));
    assert_eq!(slice.cpu_max.quota, Fact::u64(20_000));
    assert_eq!(slice.cpu_max.period, Fact::u64(100_000));
}

#[test]
fn the_pressure_facts_are_the_kernel_ratios_window_by_window() {
    let fs = complete_slice("system.slice/foo.service");
    let slice = facts(&fs, "/system.slice/foo.service");
    assert_eq!(slice.psi.cpu.some.avg10, Fact::f64(1.25));
    assert_eq!(slice.psi.cpu.some.avg60, Fact::f64(2.50));
    assert_eq!(slice.psi.cpu.some.avg300, Fact::f64(3.75));
    assert_eq!(slice.psi.cpu.full.avg10, Fact::f64(0.50));
    assert_eq!(slice.psi.cpu.full.avg60, Fact::f64(0.25));
    assert_eq!(slice.psi.cpu.full.avg300, Fact::f64(0.0));
    assert_eq!(slice.psi.memory.some.avg10, Fact::f64(4.0));
    assert_eq!(slice.psi.memory.some.avg60, Fact::f64(1.5));
    assert_eq!(slice.psi.memory.some.avg300, Fact::f64(0.25));
    assert_eq!(slice.psi.memory.full.avg10, Fact::f64(3.0));
    assert_eq!(slice.psi.memory.full.avg60, Fact::f64(1.0));
    assert_eq!(slice.psi.memory.full.avg300, Fact::f64(0.0));
}

#[test]
fn a_max_quota_is_the_word_max_and_the_period_stays_its_own_fact() {
    let mut fs = empty_slice("system.slice/bar.slice");
    fs.file(
        below("system.slice/bar.slice").join("cpu.max"),
        "max 100000\n",
        2,
    );
    let slice = facts(&fs, "/system.slice/bar.slice");
    assert_eq!(slice.cpu_max.quota, Fact::max());
    assert_eq!(slice.cpu_max.period, Fact::u64(100_000));
}

#[test]
fn absent_controller_files_are_unsupported_and_never_a_zero() {
    let mut fs = empty_slice("system.slice/foo.service");
    fs.file(
        below("system.slice/foo.service").join("memory.current"),
        "4096\n",
        2,
    );
    let slice = facts(&fs, "/system.slice/foo.service");
    assert_eq!(slice.memory.current, Fact::u64(4096));
    assert_eq!(slice.memory.max, Fact::unsupported());
    assert_eq!(slice.memory.high, Fact::unsupported());
    assert_eq!(slice.cpu_max.quota, Fact::unsupported());
    assert_eq!(slice.cpu_max.period, Fact::unsupported());
}

#[test]
fn absent_pressure_files_are_unsupported_and_a_missing_full_line_is_unsupported_too() {
    let mut fs = empty_slice("system.slice/foo.service");
    // A kernel with PSI but no `full` line for CPU: `some` is a fact, `full` is not.
    fs.file(
        below("system.slice/foo.service").join("cpu.pressure"),
        "some avg10=1.00 avg60=0.50 avg300=0.25 total=10\n",
        2,
    );
    let slice = facts(&fs, "/system.slice/foo.service");
    assert_eq!(slice.psi.cpu.some.avg10, Fact::f64(1.0));
    assert_eq!(slice.psi.cpu.some.avg60, Fact::f64(0.5));
    assert_eq!(slice.psi.cpu.some.avg300, Fact::f64(0.25));
    assert_eq!(slice.psi.cpu.full.avg10, Fact::unsupported());
    assert_eq!(slice.psi.cpu.full.avg300, Fact::unsupported());
    // No `memory.pressure` at all: every one of its six leaves is unsupported.
    assert_eq!(slice.psi.memory.some.avg10, Fact::unsupported());
    assert_eq!(slice.psi.memory.some.avg300, Fact::unsupported());
    assert_eq!(slice.psi.memory.full.avg10, Fact::unsupported());
    assert_eq!(slice.psi.memory.full.avg300, Fact::unsupported());
}

#[test]
fn an_unparsable_file_is_unknown_for_every_fact_it_would_carry() {
    let mut fs = empty_slice("system.slice/foo.service");
    let path = below("system.slice/foo.service");
    fs.file(path.join("memory.current"), "not-a-number\n", 2);
    fs.file(path.join("memory.max"), "12 34\n", 3);
    fs.file(path.join("memory.high"), "\n", 4);
    fs.file(path.join("cpu.max"), "20000\n", 5);
    fs.file(path.join("cpu.pressure"), "bogus 1\n", 6);
    let slice = facts(&fs, "/system.slice/foo.service");
    assert_eq!(slice.memory.current, Fact::unknown());
    assert_eq!(slice.memory.max, Fact::unknown());
    assert_eq!(slice.memory.high, Fact::unknown());
    assert_eq!(slice.cpu_max.quota, Fact::unknown());
    assert_eq!(slice.cpu_max.period, Fact::unknown());
    for window in [slice.psi.cpu.some, slice.psi.cpu.full] {
        assert_eq!(window.avg10, Fact::unknown());
        assert_eq!(window.avg300, Fact::unknown());
    }
}

#[test]
fn an_over_long_file_is_unknown_and_not_a_prefix() {
    let mut fs = empty_slice("system.slice/foo.service");
    fs.file(
        below("system.slice/foo.service").join("memory.current"),
        "1048576\n",
        2,
    );
    // Four bytes is less than the file: the reader refuses it instead of truncating it.
    let tiny = Bounds::new(4, 4096, 4096);
    let slice = read_slice(&fs, &root(), "/system.slice/foo.service", tiny);
    assert_eq!(slice.memory.current, Fact::unknown());
}

#[test]
fn the_read_is_root_anchored_below_the_given_root() {
    let mut fs = MemFs::new();
    fs.directory("/cg/system.slice", 1);
    fs.directory("/system.slice", 4);
    fs.file("/cg/system.slice/memory.current", "4096\n", 2);
    // A cgroup with the same path *outside* the root the reader was given is invisible.
    fs.file("/system.slice/memory.current", "1\n", 3);
    let below_root = read_slice(&fs, Path::new("/cg"), "/system.slice", Bounds::POLICY);
    assert_eq!(below_root.memory.current, Fact::u64(4096));
    let at_the_root = read_slice(&fs, Path::new("/"), "/system.slice", Bounds::POLICY);
    assert_eq!(at_the_root.memory.current, Fact::u64(1));
}

#[test]
fn the_enclosing_slices_are_nearest_first_and_the_root_slice_is_last() {
    assert_eq!(slice_ancestors("/"), vec![root_slice()]);
    assert_eq!(
        slice_ancestors("/system.slice/foo.service"),
        vec![ancestor("system.slice", "/system.slice"), root_slice(),]
    );
    assert_eq!(
        slice_ancestors("/system.slice/foo.slice/bar.service"),
        vec![
            ancestor("foo.slice", "/system.slice/foo.slice"),
            ancestor("system.slice", "/system.slice"),
            root_slice(),
        ]
    );
    // A non-slice unit at the top level has no enclosing slice but the root one.
    assert_eq!(slice_ancestors("/foo.service"), vec![root_slice()]);
}

#[test]
fn the_unit_itself_is_first_when_the_unit_is_a_slice() {
    assert_eq!(
        slice_ancestors("/system.slice/foo.slice"),
        vec![
            ancestor("foo.slice", "/system.slice/foo.slice"),
            ancestor("system.slice", "/system.slice"),
            root_slice(),
        ]
    );
}

#[test]
fn a_slice_directory_that_is_not_there_is_unknown_not_unsupported() {
    // The tree the reader was given does not hold the cgroup the resolution named (a cgroup
    // namespace that differs from systemd's, or a root that is not the cgroup mount): every
    // fact is `unknown` — "could not be determined" — and never `unsupported`, which claims
    // the kernel does not provide it.
    let fs = MemFs::new();
    let slice = read_slice(&fs, &root(), "/system.slice/foo.service", Bounds::POLICY);
    for fact in [
        slice.memory.current,
        slice.memory.max,
        slice.memory.high,
        slice.cpu_max.quota,
        slice.cpu_max.period,
        slice.psi.cpu.some.avg10,
        slice.psi.memory.full.avg300,
    ] {
        assert_eq!(fact, Fact::unknown());
    }
}

#[test]
fn the_slice_file_names_are_spelled_only_in_the_table() {
    // A table only a test consults certifies nothing: add a seventh read below this module
    // and the "six file contract" test stays green. Every name this module reads is therefore
    // spelled exactly once, as a literal — in `SLICE_FILES`, which `read_slice` walks.
    let source = std::fs::read_to_string(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/src/resource_limits.rs"
    ))
    .expect("the module source");
    for spec in SLICE_FILES {
        let quoted = format!("\"{}\"", spec.file);
        assert_eq!(
            source.matches(&quoted).count(),
            1,
            "{} is read by name outside the table",
            spec.file
        );
    }
}

#[test]
fn the_slice_file_list_is_the_six_file_contract() {
    let expected: [SliceFile; 6] = [
        SliceFile {
            file: "memory.current",
            absence: Absence::Controller,
            reader: SliceReader::MemoryCurrent,
        },
        SliceFile {
            file: "memory.max",
            absence: Absence::Controller,
            reader: SliceReader::MemoryMax,
        },
        SliceFile {
            file: "memory.high",
            absence: Absence::Controller,
            reader: SliceReader::MemoryHigh,
        },
        SliceFile {
            file: "cpu.max",
            absence: Absence::Controller,
            reader: SliceReader::CpuMax,
        },
        SliceFile {
            file: "cpu.pressure",
            absence: Absence::Feature,
            reader: SliceReader::CpuPressure,
        },
        SliceFile {
            file: "memory.pressure",
            absence: Absence::Feature,
            reader: SliceReader::MemoryPressure,
        },
    ];
    assert_eq!(SLICE_FILES.as_slice(), expected.as_slice());
    // Each reader appears exactly once, so the walk fills every leaf of `SliceFacts` and no leaf
    // is left `unknown` because its row went missing.
    for reader in [
        SliceReader::MemoryCurrent,
        SliceReader::MemoryMax,
        SliceReader::MemoryHigh,
        SliceReader::CpuMax,
        SliceReader::CpuPressure,
        SliceReader::MemoryPressure,
    ] {
        assert_eq!(
            SLICE_FILES
                .iter()
                .filter(|spec| spec.reader == reader)
                .count(),
            1,
            "{reader:?}"
        );
    }
    assert_eq!(
        FACT_STATES,
        [
            FactState::Value,
            FactState::Unsupported,
            FactState::NotImplemented,
            FactState::Unknown,
        ]
    );
    assert_eq!(
        Fact::max().value,
        FactValue::Max,
        "`max` is a value, not a null"
    );
}
