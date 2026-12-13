//! `sysfs` readers: the optional kernel features hostobs publishes beside its cgroup facts.
//!
//! zswap and KSM are optional: `/sys/module/zswap/parameters/` exists only when the module
//! is loaded, `/sys/kernel/debug/zswap/` only when debugfs is mounted, and
//! `/sys/kernel/mm/ksm/` only when KSM is compiled in. Every file therefore takes
//! [`Absence::Feature`]'s code — a missing file is `unsupported` (the kernel does not
//! provide the fact on this host), never a zero. A file that is present but does not parse
//! is `unreadable` ([`KernelError::Parse`]), which is the rule `cgroup.rs` already applies.
//!
//! # Units the files do not write
//!
//! `zswap.enabled` is the kernel's `Y`/`N` and KSM's `run` is `0`/`1`; both are one
//! two-state fact, and a `MetricKind::State` column carries [`Switch`]'s code, never the
//! file's text. `zswap.max_pool_percent` is a percentage, not a byte count.
//! `zswap.stored_bytes` is the one conversion: the debugfs file counts *pages*, so the byte
//! value is `stored_pages * page_bytes`, where `page_bytes` is the base page size read from
//! `/proc/self/auxv` ([`crate::procfs::read_page_bytes`]). When the page size cannot be
//! read, the cell is missing with that read's own quality rather than a page count wearing
//! a byte unit.
//!
//! Every read goes through [`Fs`] with [`Bounds`]'s byte bound, so the same code runs
//! against a committed fixture, a [`MemFs`](crate::fs::MemFs) tree and the live `/sys`.

use std::path::{Path, PathBuf};

use crate::cgroup::{read_file_error, Absence, KernelError};
use crate::fs::Fs;
use crate::parse::{parse_u64, trim};
use crate::quality::QualityCode;
use crate::value::{Reading, Value};
use crate::Bounds;

/// zswap's module-parameter directory below a `/sys` root.
pub const ZSWAP_PARAMETERS: &str = "module/zswap/parameters";
/// zswap's debugfs directory below a `/sys` root.
pub const ZSWAP_DEBUG: &str = "kernel/debug/zswap";
/// KSM's directory below a `/sys` root.
pub const KSM: &str = "kernel/mm/ksm";

/// One optional kernel fact and the one file it is read from.
///
/// The file is named here once. Every reader below takes its path from [`Fact::path`], and
/// a producer that has to *derive* the files a tick reads (the sampler's mapping-driven
/// read-set witness, HOB-76) takes it from the same place, so a check cannot disagree with
/// what a reader opens.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Fact {
    /// zswap's `enabled` module parameter (`Y`/`N`).
    ZswapEnabled,
    /// zswap's `max_pool_percent` module parameter.
    ZswapMaxPoolPercent,
    /// zswap's debugfs `pool_total_size`.
    ZswapPoolBytes,
    /// zswap's debugfs `stored_pages`.
    ZswapStoredBytes,
    /// KSM's `run` switch (`0`/`1`).
    KsmRun,
    /// KSM's `pages_sharing`.
    KsmPagesSharing,
}

impl Fact {
    /// The file this fact is read from, below a `/sys` root.
    #[must_use]
    pub fn path(self, sys: &Path) -> PathBuf {
        let (directory, file) = match self {
            Fact::ZswapEnabled => (ZSWAP_PARAMETERS, "enabled"),
            Fact::ZswapMaxPoolPercent => (ZSWAP_PARAMETERS, "max_pool_percent"),
            Fact::ZswapPoolBytes => (ZSWAP_DEBUG, "pool_total_size"),
            Fact::ZswapStoredBytes => (ZSWAP_DEBUG, "stored_pages"),
            Fact::KsmRun => (KSM, "run"),
            Fact::KsmPagesSharing => (KSM, "pages_sharing"),
        };
        sys.join(directory).join(file)
    }
}

/// The two values of a kernel on/off switch, as the code a `MetricKind::State` column stores.
///
/// The table is closed: [`Switch::from_code`] answers `None` for every code outside it, so
/// a consumer never has to guess what a state cell's number means.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[repr(u8)]
pub enum Switch {
    /// The feature is off.
    Off = 0,
    /// The feature is on.
    On = 1,
}

impl Switch {
    /// Every code, in table order.
    pub const ALL: [Switch; 2] = [Switch::Off, Switch::On];

    /// The stored code.
    #[must_use]
    pub const fn code(self) -> u8 {
        self as u8
    }

    /// Parse a stored code; the table is closed.
    #[must_use]
    pub const fn from_code(code: u8) -> Option<Switch> {
        match code {
            0 => Some(Switch::Off),
            1 => Some(Switch::On),
            _ => None,
        }
    }

    /// The kernel's own text: `Y`/`N` for a module parameter, `1`/`0` for KSM's `run`.
    ///
    /// Those four spellings are the whole vocabulary; `yes`, `true` or an empty file are a
    /// file this reader does not understand (`unreadable`), not an off switch.
    fn from_text(text: &[u8], file: &'static str) -> Result<Switch, KernelError> {
        match trim(text) {
            b"Y" | b"1" => Ok(Switch::On),
            b"N" | b"0" => Ok(Switch::Off),
            _ => Err(KernelError::Parse { file, line: None }),
        }
    }
}

/// Read one feature file through the filesystem bridge; a missing file is `unsupported`.
fn read_bytes<F: Fs + ?Sized>(fs: &F, path: &Path, bounds: Bounds) -> Result<Vec<u8>, KernelError> {
    fs.read(path, bounds.max_file_bytes)
        .map_err(|error| read_file_error(error, Absence::Feature))
}

/// Read one plain-number feature file, refusing anything that is not one unsigned number.
fn number<F: Fs + ?Sized>(
    fs: &F,
    path: &Path,
    file: &'static str,
    bounds: Bounds,
) -> Result<Reading, KernelError> {
    let bytes = read_bytes(fs, path, bounds)?;
    match parse_u64(&bytes) {
        Ok(raw) => Ok(Reading::measured(Value::U64(raw))),
        Err(_) => Err(KernelError::Parse { file, line: None }),
    }
}

/// Read zswap's `enabled` module parameter (`Y`/`N`) as a state code.
///
/// States: `ok` with [`Switch`]'s code; `unsupported` when the module's parameters are
/// absent; `unreadable` when the file is present but is neither `Y`/`N` nor `1`/`0`.
///
/// # Errors
///
/// [`KernelError::Absent`]`(unsupported)` for a missing file, [`KernelError::Parse`] for a
/// text outside the switch vocabulary, [`KernelError::Read`] for a failed read.
pub fn zswap_enabled<F: Fs + ?Sized>(
    fs: &F,
    sys: &Path,
    bounds: Bounds,
) -> Result<Reading, KernelError> {
    let path = Fact::ZswapEnabled.path(sys);
    let bytes = read_bytes(fs, &path, bounds)?;
    let switch = Switch::from_text(&bytes, "zswap.enabled")?;
    Ok(Reading::measured(Value::U64(u64::from(switch.code()))))
}

/// Read zswap's `max_pool_percent` (a percentage in `0..=100`).
///
/// States: `ok` with the percentage; `unsupported` when the module is absent;
/// `unreadable` for a non-number or a percentage above 100, which is not a pool size.
///
/// # Errors
///
/// [`KernelError::Absent`]`(unsupported)` for a missing file, [`KernelError::Parse`] for a
/// value outside the file's shape, [`KernelError::Read`] for a failed read.
pub fn zswap_max_pool_percent<F: Fs + ?Sized>(
    fs: &F,
    sys: &Path,
    bounds: Bounds,
) -> Result<Reading, KernelError> {
    let path = Fact::ZswapMaxPoolPercent.path(sys);
    let reading = number(fs, &path, "zswap.max_pool_percent", bounds)?;
    match reading.u64() {
        Some(percent) if percent <= 100 => Ok(reading),
        _ => Err(KernelError::Parse {
            file: "zswap.max_pool_percent",
            line: None,
        }),
    }
}

/// Read zswap's debugfs `pool_total_size` (already bytes).
///
/// States: `ok` with the pool's byte total; `unsupported` when debugfs is not mounted
/// (the default on most hosts, and the reason this metric may be absent in practice);
/// `unreadable` for a non-number.
///
/// # Errors
///
/// [`KernelError::Absent`]`(unsupported)` for a missing file, [`KernelError::Parse`] for a
/// non-number, [`KernelError::Read`] for a failed read.
pub fn zswap_pool_bytes<F: Fs + ?Sized>(
    fs: &F,
    sys: &Path,
    bounds: Bounds,
) -> Result<Reading, KernelError> {
    let path = Fact::ZswapPoolBytes.path(sys);
    number(fs, &path, "zswap.pool_bytes", bounds)
}

/// Read zswap's debugfs `stored_pages` and convert it to bytes with the base page size.
///
/// `page_bytes` is the caller's `AT_PAGESZ` read ([`crate::procfs::read_page_bytes`]); its
/// failure code becomes the cell's quality, because the page count alone is not a byte
/// count. A page count whose multiplication overflows `u64` is `unreadable`, never a
/// wrapped number.
///
/// States: `ok` with the byte total; `absent`/`unreadable` when the page size could not be
/// read (its own code); `unsupported` when debugfs is not mounted; `unreadable` for a
/// non-number or an overflowing product.
///
/// # Errors
///
/// [`KernelError::Absent`] for a missing file or an unreadable page size, [`KernelError::Parse`]
/// for a non-number or an overflow, [`KernelError::Read`] for a failed read.
pub fn zswap_stored_bytes<F: Fs + ?Sized>(
    fs: &F,
    sys: &Path,
    page_bytes: Result<u64, QualityCode>,
    bounds: Bounds,
) -> Result<Reading, KernelError> {
    let path = Fact::ZswapStoredBytes.path(sys);
    let pages = number(fs, &path, "zswap.stored_bytes", bounds)?;
    let page_bytes = page_bytes.map_err(KernelError::Absent)?;
    let bytes = pages
        .u64()
        .and_then(|pages| pages.checked_mul(page_bytes))
        .ok_or(KernelError::Parse {
            file: "zswap.stored_bytes",
            line: None,
        })?;
    Ok(Reading::measured(Value::U64(bytes)))
}

/// Read KSM's `run` switch (`0`/`1`) as a state code.
///
/// States: `ok` with [`Switch`]'s code; `unsupported` when KSM is not built in or its
/// directory is absent; `unreadable` for text outside the switch vocabulary.
///
/// # Errors
///
/// [`KernelError::Absent`]`(unsupported)` for a missing file, [`KernelError::Parse`] for a
/// text outside the switch vocabulary, [`KernelError::Read`] for a failed read.
pub fn ksm_run<F: Fs + ?Sized>(fs: &F, sys: &Path, bounds: Bounds) -> Result<Reading, KernelError> {
    let path = Fact::KsmRun.path(sys);
    let bytes = read_bytes(fs, &path, bounds)?;
    let switch = Switch::from_text(&bytes, "ksm.run")?;
    Ok(Reading::measured(Value::U64(u64::from(switch.code()))))
}

/// Read KSM's `pages_sharing`, a page count.
///
/// States: `ok` with the count; `unsupported` when KSM's directory is absent;
/// `unreadable` for a non-number.
///
/// # Errors
///
/// [`KernelError::Absent`]`(unsupported)` for a missing file, [`KernelError::Parse`] for a
/// non-number, [`KernelError::Read`] for a failed read.
pub fn ksm_pages_sharing<F: Fs + ?Sized>(
    fs: &F,
    sys: &Path,
    bounds: Bounds,
) -> Result<Reading, KernelError> {
    let path = Fact::KsmPagesSharing.path(sys);
    number(fs, &path, "ksm.pages_sharing", bounds)
}

/// Read one fact, dispatching on the fact rather than on a caller's match arm.
///
/// # Errors
///
/// The reader's own refusals: [`KernelError::Absent`]`(unsupported)` for a missing file,
/// [`KernelError::Parse`] for text outside the fact's shape, [`KernelError::Read`] for a
/// failed read. [`Fact::ZswapStoredBytes`] also carries the page size's failure.
pub fn read_fact<F: Fs + ?Sized>(
    fs: &F,
    sys: &Path,
    fact: Fact,
    page_bytes: Result<u64, QualityCode>,
    bounds: Bounds,
) -> Result<Reading, KernelError> {
    match fact {
        Fact::ZswapEnabled => zswap_enabled(fs, sys, bounds),
        Fact::ZswapMaxPoolPercent => zswap_max_pool_percent(fs, sys, bounds),
        Fact::ZswapPoolBytes => zswap_pool_bytes(fs, sys, bounds),
        Fact::ZswapStoredBytes => zswap_stored_bytes(fs, sys, page_bytes, bounds),
        Fact::KsmRun => ksm_run(fs, sys, bounds),
        Fact::KsmPagesSharing => ksm_pages_sharing(fs, sys, bounds),
    }
}

#[cfg(test)]
mod tests {
    use super::{
        ksm_pages_sharing, ksm_run, read_fact, zswap_enabled, zswap_max_pool_percent,
        zswap_pool_bytes, zswap_stored_bytes, Fact, Switch,
    };
    use crate::cgroup::KernelError;
    use crate::fs::MemFs;
    use crate::quality::QualityCode;
    use crate::value::Reading;
    use crate::Bounds;

    const SYS: &str = "/sys";

    fn tree(files: &[(&str, &str)]) -> MemFs {
        let mut fs = MemFs::new();
        for (inode, (path, text)) in files.iter().enumerate() {
            fs.file(*path, *text, u64::try_from(inode).expect("fixture inode"));
        }
        fs
    }

    fn outcome(reading: Result<Reading, KernelError>) -> (Option<u64>, QualityCode) {
        match reading {
            Ok(reading) => (reading.u64(), reading.quality()),
            Err(error) => (None, error.quality()),
        }
    }

    #[test]
    fn every_fact_reads_the_one_file_its_path_names() {
        // One file per case, at the path `Fact::path` names: a reader that opened any other
        // path would report `unsupported`, so this binds the fact table to the readers.
        for (fact, text, expected) in [
            (Fact::ZswapEnabled, "Y\n", Some(1)),
            (Fact::ZswapMaxPoolPercent, "20\n", Some(20)),
            (Fact::ZswapPoolBytes, "8192\n", Some(8192)),
            (Fact::ZswapStoredBytes, "3\n", Some(12288)),
            (Fact::KsmRun, "1\n", Some(1)),
            (Fact::KsmPagesSharing, "42\n", Some(42)),
        ] {
            let path = fact.path(std::path::Path::new(SYS));
            let fs = tree(&[(path.to_str().expect("a fixture path is UTF-8"), text)]);
            assert_eq!(
                outcome(read_fact(
                    &fs,
                    std::path::Path::new(SYS),
                    fact,
                    Ok(4096),
                    Bounds::POLICY
                )),
                (expected, QualityCode::Ok),
                "{fact:?} is read from {}",
                path.display()
            );
        }
    }

    #[test]
    fn the_switch_table_is_closed_and_the_files_are_matched_through_it() {
        for switch in Switch::ALL {
            assert_eq!(Switch::from_code(switch.code()), Some(switch));
        }
        for code in 2u8..=u8::MAX {
            assert_eq!(
                Switch::from_code(code),
                None,
                "code {code} is outside the table"
            );
        }

        let fs = tree(&[
            ("/sys/module/zswap/parameters/enabled", "Y\n"),
            ("/sys/kernel/mm/ksm/run", "1\n"),
        ]);
        assert_eq!(
            outcome(zswap_enabled(
                &fs,
                std::path::Path::new(SYS),
                Bounds::POLICY
            )),
            (Some(u64::from(Switch::On.code())), QualityCode::Ok)
        );
        assert_eq!(
            outcome(ksm_run(&fs, std::path::Path::new(SYS), Bounds::POLICY)),
            (Some(u64::from(Switch::On.code())), QualityCode::Ok)
        );

        for (text, expected) in [
            ("N\n", Switch::Off),
            ("0\n", Switch::Off),
            ("1\n", Switch::On),
            ("Y\n", Switch::On),
        ] {
            let fs = tree(&[("/sys/module/zswap/parameters/enabled", text)]);
            assert_eq!(
                outcome(zswap_enabled(
                    &fs,
                    std::path::Path::new(SYS),
                    Bounds::POLICY
                )),
                (Some(u64::from(expected.code())), QualityCode::Ok),
                "{text:?} is one of the four switch spellings"
            );
        }
    }

    #[test]
    fn switch_text_outside_the_vocabulary_is_unreadable_and_a_missing_file_is_unsupported() {
        for text in ["yes\n", "true\n", "", "2\n"] {
            let fs = tree(&[("/sys/module/zswap/parameters/enabled", text)]);
            assert_eq!(
                outcome(zswap_enabled(
                    &fs,
                    std::path::Path::new(SYS),
                    Bounds::POLICY
                )),
                (None, QualityCode::Unreadable),
                "{text:?} must not be read as an off switch"
            );
        }
        let empty = tree(&[]);
        assert_eq!(
            outcome(zswap_enabled(
                &empty,
                std::path::Path::new(SYS),
                Bounds::POLICY
            )),
            (None, QualityCode::Unsupported),
            "a kernel without the zswap module does not provide the fact"
        );
        assert_eq!(
            outcome(ksm_run(&empty, std::path::Path::new(SYS), Bounds::POLICY)),
            (None, QualityCode::Unsupported),
            "a kernel without KSM does not provide the fact"
        );
    }

    #[test]
    fn numbers_measure_and_refuse_a_shape_they_do_not_have() {
        let fs = tree(&[
            ("/sys/module/zswap/parameters/max_pool_percent", "20\n"),
            ("/sys/kernel/debug/zswap/pool_total_size", "8192\n"),
            ("/sys/kernel/mm/ksm/pages_sharing", "42\n"),
        ]);
        assert_eq!(
            outcome(zswap_max_pool_percent(
                &fs,
                std::path::Path::new(SYS),
                Bounds::POLICY
            )),
            (Some(20), QualityCode::Ok)
        );
        assert_eq!(
            outcome(zswap_pool_bytes(
                &fs,
                std::path::Path::new(SYS),
                Bounds::POLICY
            )),
            (Some(8192), QualityCode::Ok)
        );
        assert_eq!(
            outcome(ksm_pages_sharing(
                &fs,
                std::path::Path::new(SYS),
                Bounds::POLICY
            )),
            (Some(42), QualityCode::Ok)
        );

        for text in ["101\n", "twenty\n", "-1\n"] {
            let fs = tree(&[("/sys/module/zswap/parameters/max_pool_percent", text)]);
            assert_eq!(
                outcome(zswap_max_pool_percent(
                    &fs,
                    std::path::Path::new(SYS),
                    Bounds::POLICY
                )),
                (None, QualityCode::Unreadable),
                "{text:?} is not a pool percentage"
            );
        }
        for text in ["not-a-number\n", ""] {
            let fs = tree(&[("/sys/kernel/mm/ksm/pages_sharing", text)]);
            assert_eq!(
                outcome(ksm_pages_sharing(
                    &fs,
                    std::path::Path::new(SYS),
                    Bounds::POLICY
                )),
                (None, QualityCode::Unreadable),
                "{text:?} is not a page count"
            );
        }
        let empty = tree(&[]);
        for reading in [
            zswap_max_pool_percent(&empty, std::path::Path::new(SYS), Bounds::POLICY),
            zswap_pool_bytes(&empty, std::path::Path::new(SYS), Bounds::POLICY),
            ksm_pages_sharing(&empty, std::path::Path::new(SYS), Bounds::POLICY),
        ] {
            assert_eq!(
                outcome(reading),
                (None, QualityCode::Unsupported),
                "a missing feature file is unsupported, not a measured zero"
            );
        }
    }

    #[test]
    fn stored_pages_become_bytes_only_with_a_page_size_and_never_overflow() {
        let fs = tree(&[("/sys/kernel/debug/zswap/stored_pages", "3\n")]);
        assert_eq!(
            outcome(zswap_stored_bytes(
                &fs,
                std::path::Path::new(SYS),
                Ok(16_384),
                Bounds::POLICY
            )),
            (Some(3 * 16_384), QualityCode::Ok),
            "stored_pages is a page count; the byte value needs the page size"
        );
        assert_eq!(
            outcome(zswap_stored_bytes(
                &fs,
                std::path::Path::new(SYS),
                Err(QualityCode::Absent),
                Bounds::POLICY
            )),
            (None, QualityCode::Absent),
            "without a page size the cell is missing, never the page count as bytes"
        );
        assert_eq!(
            outcome(zswap_stored_bytes(
                &fs,
                std::path::Path::new(SYS),
                Err(QualityCode::Unreadable),
                Bounds::POLICY
            )),
            (None, QualityCode::Unreadable),
            "the page size's own failure keeps its quality"
        );

        let huge = tree(&[(
            "/sys/kernel/debug/zswap/stored_pages",
            "18446744073709551615\n",
        )]);
        assert_eq!(
            outcome(zswap_stored_bytes(
                &huge,
                std::path::Path::new(SYS),
                Ok(4096),
                Bounds::POLICY
            )),
            (None, QualityCode::Unreadable),
            "an overflowing product is refused, never wrapped"
        );

        let empty = tree(&[]);
        assert_eq!(
            outcome(zswap_stored_bytes(
                &empty,
                std::path::Path::new(SYS),
                Ok(4096),
                Bounds::POLICY
            )),
            (None, QualityCode::Unsupported),
            "a missing debugfs file is a missing feature, whatever the page size"
        );
    }
}
