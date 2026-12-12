//! Slice facts for `resource-limits/1` (WIRE §4.3, §4.13): the cgroup files one slice
//! answers with, the closed state vocabulary those files are mapped to, and the
//! enclosing-slice walk.
//!
//! # Contracts
//!
//! - **A fact that was not established keeps its own state, never a zero.** The mapping
//!   from the model quality vocabulary to the four wire states is made here, once
//!   (`DESIGN-GUIDE.md` §"One vocabulary for fact states"): `ok` is `value`, `absent` and
//!   `unsupported` are `unsupported`, `unreadable` and `unknown-topology` are `unknown`.
//!   `not-implemented` is a build capability with no model code, so this module never
//!   derives it from a quality; it is the answer for a fact this build does not read.
//! - **A limit's `max` is the word `max`, not a number.** `memory.max == "max"` is a
//!   readable "no limit", so it keeps `state: value` and the value `"max"`; `cpu.max`'s
//!   quota and period stay two facts, and only the quota can be `max`.
//! - **The read is bounded and root-anchored.** Every file is read through
//!   [`read_file`] with the caller's [`Bounds`], below [`cgroup_dir`], so a reader never
//!   touches a path outside the root the probe gave it.
//! - **A slice directory that is not there is `unknown`, not `unsupported`.** A missing
//!   *file* inside an existing directory is a controller or feature absence and keeps its own
//!   state; a missing *directory* means the cgroup the resolver named is not below the tree
//!   that was read (a cgroup-namespace mismatch, or a root that is not the cgroup mount), so
//!   not one of its facts was established.
//! - **The slice walk is structural.** systemd places a unit's cgroup below the
//!   directories of its enclosing slices, so the enclosing slices are exactly the path
//!   components that end in `.slice`, nearest first, with the root slice `-.slice` at
//!   `/` last. The walk decides no membership and no trust: it reports the cgroup tree
//!   the resolver already returned (WIRE §4.13).

use std::path::Path;

use crate::cgroup::{
    cgroup_dir, parse_cpu_max, parse_limit, parse_pressure, parse_single_u64, read_file, Absence,
    KernelError, Limit, PressureResource, Readings,
};
use crate::fs::Fs;
use crate::quality::QualityCode;
use crate::value::{Reading, Value};
use crate::Bounds;

/// Which leaf of one slice a [`SliceFile`]'s bytes feed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SliceReader {
    /// `memory.current`: one unsigned integer.
    MemoryCurrent,
    /// `memory.max`: a limit, a number or the word `max`.
    MemoryMax,
    /// `memory.high`: the same limit reader as `memory.max`.
    MemoryHigh,
    /// `cpu.max`: the quota and the period, kept apart.
    CpuMax,
    /// `cpu.pressure`: both PSI lines, for the CPU resource.
    CpuPressure,
    /// `memory.pressure`: both PSI lines, for the memory resource.
    MemoryPressure,
}

/// One file of the slice contract: the name, what its absence means, and the leaf it feeds.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SliceFile {
    /// The file name, read below the slice directory.
    pub file: &'static str,
    /// What an absence of this file means ([`Absence`]).
    pub absence: Absence,
    /// The leaf reader this file's bytes feed.
    pub reader: SliceReader,
}

/// The cgroup files one slice is read from, with their absence semantics and their readers.
///
/// **This table is the only place the six names are spelled**: [`read_slice`] walks it, so a
/// file added, renamed or given another absence here changes what is read (a table the reader
/// does not consult would let a test certify a contract production ignores — F6 of the M5
/// series review).
///
/// The memory and CPU limits are a controller's files, so their absence is `absent`; a
/// pressure file is a kernel feature, so its absence is `unsupported` ([`Absence`]).
/// `memory.high`, `cpu.pressure` and `memory.pressure` are deliberately not part of
/// [`CGROUP_FILES`](crate::cgroup::CGROUP_FILES): that list is the per-tick sampler set,
/// and a tick that never stored a pressure file cannot carry one.
pub const SLICE_FILES: [SliceFile; 6] = [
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

/// The state of one fact leaf: WIRE §4.13's closed vocabulary, in order.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FactState {
    /// The fact was read.
    Value,
    /// The kernel does not provide this fact on this host.
    Unsupported,
    /// This build does not read this fact.
    NotImplemented,
    /// The fact could not be determined.
    Unknown,
}

/// The closed fact-state vocabulary, in the order WIRE §4.13 lists it.
pub const FACT_STATES: [FactState; 4] = [
    FactState::Value,
    FactState::Unsupported,
    FactState::NotImplemented,
    FactState::Unknown,
];

/// One fact's value: a number, the kernel's own word `max`, or no value at all.
#[derive(Clone, Copy, Debug)]
pub enum FactValue {
    /// An unsigned integer fact (bytes, microseconds).
    U64(u64),
    /// A ratio fact (a PSI `avg` percentage).
    F64(f64),
    /// The kernel's word `max`: "no limit", not a number.
    Max,
    /// No value; the leaf's state says why.
    Null,
}

impl PartialEq for FactValue {
    fn eq(&self, other: &FactValue) -> bool {
        match (self, other) {
            (FactValue::U64(left), FactValue::U64(right)) => left == right,
            // Bit-exact, as every float in hostobs is compared: the same bytes are the
            // same fact.
            (FactValue::F64(left), FactValue::F64(right)) => left.to_bits() == right.to_bits(),
            (FactValue::Max, FactValue::Max) | (FactValue::Null, FactValue::Null) => true,
            _ => false,
        }
    }
}

// No fact carries a `NaN` past [`Fact::f64`], so comparing the bits is an equivalence.
impl Eq for FactValue {}

/// One fact leaf: a value and the state that says whether to believe it.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Fact {
    /// The value, or [`FactValue::Null`] when the state is not `value`.
    pub value: FactValue,
    /// What the value means.
    pub state: FactState,
}

impl Fact {
    /// A readable unsigned integer.
    #[must_use]
    pub const fn u64(value: u64) -> Fact {
        Fact {
            value: FactValue::U64(value),
            state: FactState::Value,
        }
    }

    /// A readable ratio; a non-finite one becomes `unknown`, because `NaN` and the
    /// infinities are not numbers a consumer can use.
    #[must_use]
    pub fn f64(value: f64) -> Fact {
        if value.is_finite() {
            Fact {
                value: FactValue::F64(value),
                state: FactState::Value,
            }
        } else {
            Fact::unknown()
        }
    }

    /// The kernel's word `max`: a readable "no limit".
    #[must_use]
    pub const fn max() -> Fact {
        Fact {
            value: FactValue::Max,
            state: FactState::Value,
        }
    }

    /// The kernel does not provide this fact on this host.
    #[must_use]
    pub const fn unsupported() -> Fact {
        Fact {
            value: FactValue::Null,
            state: FactState::Unsupported,
        }
    }

    /// This build does not read this fact.
    #[must_use]
    pub const fn not_implemented() -> Fact {
        Fact {
            value: FactValue::Null,
            state: FactState::NotImplemented,
        }
    }

    /// The fact could not be determined.
    #[must_use]
    pub const fn unknown() -> Fact {
        Fact {
            value: FactValue::Null,
            state: FactState::Unknown,
        }
    }

    /// The leaf for one kernel reading, through the one quality→state table.
    #[must_use]
    pub fn from_reading(reading: &Reading) -> Fact {
        match (reading.value(), reading.quality()) {
            (Some(Value::U64(raw)), _) => Fact::u64(raw),
            (Some(Value::F64(raw)), _) => Fact::f64(raw),
            (_, quality) => Fact::from_quality(quality),
        }
    }

    /// The leaf for one quality code, the table `DESIGN-GUIDE.md` fixes.
    ///
    /// `stale`, `reset` and `not-sampled` cannot arise from a current-file read (there is
    /// no stored sample, interval or counter), and an `ok` code without a usable value is
    /// not a fact either; all of them are `unknown` rather than an invented meaning.
    #[must_use]
    pub fn from_quality(quality: QualityCode) -> Fact {
        match quality {
            QualityCode::Absent | QualityCode::Unsupported => Fact::unsupported(),
            _ => Fact::unknown(),
        }
    }

    /// The leaf for one failed read, through the same table.
    #[must_use]
    pub fn from_error(error: &KernelError) -> Fact {
        Fact::from_quality(error.quality())
    }

    /// The leaf for one parsed limit: a number, or the word `max`.
    #[must_use]
    pub fn from_limit(limit: &Limit) -> Fact {
        match (limit.value, limit.quality) {
            (Some(raw), QualityCode::Ok) => Fact::u64(raw),
            (_, QualityCode::Unsupported) => Fact::max(),
            (_, _) => Fact::unknown(),
        }
    }
}

/// One slice's memory facts (`memory.current`, `memory.max`, `memory.high`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MemoryFacts {
    /// `memory.current`.
    pub current: Fact,
    /// `memory.max`.
    pub max: Fact,
    /// `memory.high`.
    pub high: Fact,
}

/// One slice's `cpu.max`, quota and period apart.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CpuMaxFacts {
    /// The quota in microseconds, or the word `max` for no quota.
    pub quota: Fact,
    /// The period in microseconds.
    pub period: Fact,
}

/// One PSI line's three kernel windows.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PsiWindow {
    /// `avg10`.
    pub avg10: Fact,
    /// `avg60`.
    pub avg60: Fact,
    /// `avg300`.
    pub avg300: Fact,
}

/// One PSI resource's `some` and `full` lines.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PsiDomain {
    /// The `some` line.
    pub some: PsiWindow,
    /// The `full` line.
    pub full: PsiWindow,
}

/// One slice's two pressure domains.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PsiFacts {
    /// The `cpu.pressure` facts.
    pub cpu: PsiDomain,
    /// The `memory.pressure` facts.
    pub memory: PsiDomain,
}

/// One slice's facts: the three file groups, each fact a leaf of its own state.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SliceFacts {
    /// `memory.current`, `memory.max` and `memory.high`.
    pub memory: MemoryFacts,
    /// `cpu.max`'s quota and period.
    pub cpu_max: CpuMaxFacts,
    /// `cpu.pressure` and `memory.pressure`.
    pub psi: PsiFacts,
}

impl SliceFacts {
    /// The facts of a slice whose directory could not be reached at all: every leaf `unknown`
    /// ("could not be determined") and never `unsupported`, which would claim the kernel does
    /// not provide a file that was never looked at.
    #[must_use]
    pub const fn undetermined() -> SliceFacts {
        let fact = Fact::unknown();
        let window = PsiWindow {
            avg10: fact,
            avg60: fact,
            avg300: fact,
        };
        let domain = PsiDomain {
            some: window,
            full: window,
        };
        SliceFacts {
            memory: MemoryFacts {
                current: fact,
                max: fact,
                high: fact,
            },
            cpu_max: CpuMaxFacts {
                quota: fact,
                period: fact,
            },
            psi: PsiFacts {
                cpu: domain,
                memory: domain,
            },
        }
    }
}

/// One enclosing slice: its unit name and its absolute `ControlGroup`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SliceAncestor {
    /// The slice's systemd unit name (`foo.slice`, or `-.slice` for the root).
    pub unit: String,
    /// The slice's absolute cgroup path (`/system.slice/foo.slice`, or `/` for the root).
    pub control_group: String,
}

/// The slices enclosing one unit's cgroup, nearest first, the root slice last.
///
/// A cgroup path names its enclosing slices: a unit's own directory is below the
/// directories of the slices it belongs to, so every path component that ends in
/// `.slice` is an enclosing slice (and the last component is the unit itself when the
/// unit is a slice). The root slice `-.slice` is always the outermost ancestor, at `/`.
/// `control_group` is the resolved, absolute path (WIRE §4.13), so a relative one is the
/// resolver's refusal, not this walk's guess.
#[must_use]
pub fn slice_ancestors(control_group: &str) -> Vec<SliceAncestor> {
    let components: Vec<&str> = control_group
        .split('/')
        .filter(|component| !component.is_empty())
        .collect();
    let mut ancestors: Vec<SliceAncestor> = Vec::new();
    for (index, component) in components.iter().enumerate() {
        if !component.ends_with(".slice") {
            continue;
        }
        ancestors.push(SliceAncestor {
            unit: (*component).to_string(),
            control_group: format!("/{}", components[..=index].join("/")),
        });
    }
    ancestors.reverse();
    ancestors.push(SliceAncestor {
        unit: String::from("-.slice"),
        control_group: String::from("/"),
    });
    ancestors
}

/// Read one slice's facts from `root`/`control_group`.
///
/// The result always carries every fact: a file that is absent, unreadable or unparsable
/// keeps its own state, so a consumer never sees an invented zero.
#[must_use]
pub fn read_slice<F: Fs + ?Sized>(
    fs: &F,
    root: &Path,
    control_group: &str,
    bounds: Bounds,
) -> SliceFacts {
    let dir = cgroup_dir(root, control_group);
    if !dir_is_present(fs, &dir) {
        return SliceFacts::undetermined();
    }
    // Every leaf starts `unknown` and each row of `SLICE_FILES` fills the leaf its reader
    // names, so a row that went missing leaves a state that says so rather than an invented
    // value — and a seventh reader cannot be added without a row to drive it.
    let mut slice = SliceFacts::undetermined();
    for spec in SLICE_FILES {
        match spec.reader {
            SliceReader::MemoryCurrent => {
                slice.memory.current = read_u64_fact(fs, &dir, spec, bounds)
            }
            SliceReader::MemoryMax => slice.memory.max = read_limit_fact(fs, &dir, spec, bounds),
            SliceReader::MemoryHigh => slice.memory.high = read_limit_fact(fs, &dir, spec, bounds),
            SliceReader::CpuMax => slice.cpu_max = read_cpu_max_fact(fs, &dir, spec, bounds),
            SliceReader::CpuPressure => {
                slice.psi.cpu = read_psi(fs, &dir, spec, PressureResource::Cpu, bounds);
            }
            SliceReader::MemoryPressure => {
                slice.psi.memory = read_psi(fs, &dir, spec, PressureResource::Memory, bounds);
            }
        }
    }
    slice
}

/// Whether the slice directory itself is there.
///
/// A directory that cannot be stat'ed is not a fact either: a permission failure and a
/// missing directory both leave every fact undetermined, while a missing *file* inside a
/// directory that exists keeps the absence code its reader asked for.
fn dir_is_present<F: Fs + ?Sized>(fs: &F, dir: &Path) -> bool {
    matches!(fs.meta(dir), Ok(meta) if meta.is_directory)
}

fn read_u64_fact<F: Fs + ?Sized>(fs: &F, dir: &Path, spec: SliceFile, bounds: Bounds) -> Fact {
    let bytes = match read_file(fs, dir, spec.file, bounds, spec.absence) {
        Ok(bytes) => bytes,
        Err(error) => return Fact::from_error(&error),
    };
    match parse_single_u64(spec.file, &bytes) {
        Ok(reading) => Fact::from_reading(&reading),
        Err(_) => Fact::unknown(),
    }
}

fn read_limit_fact<F: Fs + ?Sized>(fs: &F, dir: &Path, spec: SliceFile, bounds: Bounds) -> Fact {
    let bytes = match read_file(fs, dir, spec.file, bounds, spec.absence) {
        Ok(bytes) => bytes,
        Err(error) => return Fact::from_error(&error),
    };
    match parse_limit(spec.file, &bytes) {
        Ok(limit) => Fact::from_limit(&limit),
        Err(_) => Fact::unknown(),
    }
}

fn read_psi<F: Fs + ?Sized>(
    fs: &F,
    dir: &Path,
    spec: SliceFile,
    resource: PressureResource,
    bounds: Bounds,
) -> PsiDomain {
    let bytes = match read_file(fs, dir, spec.file, bounds, spec.absence) {
        Ok(bytes) => bytes,
        Err(error) => return domain_of(Fact::from_error(&error)),
    };
    match parse_pressure(resource, &bytes, bounds) {
        Ok(readings) => PsiDomain {
            some: psi_window(&readings, resource, "some"),
            full: psi_window(&readings, resource, "full"),
        },
        Err(_) => domain_of(Fact::unknown()),
    }
}

fn domain_of(fact: Fact) -> PsiDomain {
    let window = PsiWindow {
        avg10: fact,
        avg60: fact,
        avg300: fact,
    };
    PsiDomain {
        some: window,
        full: window,
    }
}

fn psi_window(readings: &Readings, resource: PressureResource, kind: &str) -> PsiWindow {
    PsiWindow {
        avg10: psi_fact(readings, resource, kind, "avg10"),
        avg60: psi_fact(readings, resource, kind, "avg60"),
        avg300: psi_fact(readings, resource, kind, "avg300"),
    }
}

fn psi_fact(readings: &Readings, resource: PressureResource, kind: &str, suffix: &str) -> Fact {
    let metric = format!("psi.{}.{kind}.{suffix}", resource.name());
    readings
        .get(&metric)
        .map_or(Fact::unknown(), Fact::from_reading)
}

fn read_cpu_max_fact<F: Fs + ?Sized>(
    fs: &F,
    dir: &Path,
    spec: SliceFile,
    bounds: Bounds,
) -> CpuMaxFacts {
    let bytes = match read_file(fs, dir, spec.file, bounds, spec.absence) {
        Ok(bytes) => bytes,
        Err(error) => {
            let fact = Fact::from_error(&error);
            return CpuMaxFacts {
                quota: fact,
                period: fact,
            };
        }
    };
    match parse_cpu_max(&bytes) {
        Ok(max) => CpuMaxFacts {
            quota: match max.quota_usec {
                Some(quota) => Fact::u64(quota),
                None => Fact::max(),
            },
            period: Fact::u64(max.period_usec),
        },
        Err(_) => CpuMaxFacts {
            quota: Fact::unknown(),
            period: Fact::unknown(),
        },
    }
}
