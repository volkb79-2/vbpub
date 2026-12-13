//! `resource-limits/1` (WIRE.md §4.3, §4.13): the strict one-key request schema, the typed
//! result, and the encoder for the closed fact vocabulary.
//!
//! This module is pure: it reads no host fact and touches no clock. A backend hands it a
//! [`LimitsFacts`] (or a [`LimitsRefusal`]) and [`result_json`] writes the exact WIRE field names.
//!
//! # Contracts
//!
//! - **`cpu.max` keeps quota and period apart.** A quota of `max` is the string `"max"` with
//!   `state: "value"` — no quota, never a large number — and the period stays its own fact.
//! - **A fact that was not established keeps `value: null` and its own state.** `unsupported`
//!   (the kernel does not provide it), `not-implemented` (this build does not read it) and
//!   `unknown` (it could not be determined) are distinct; none of them is a `0`, a budget, or a
//!   second quality language.
//! - **A non-finite float is not a value.** `NaN` and the infinities cannot be written as JSON
//!   numbers, so [`Fact::f64`] turns them into an `unknown` fact instead of emitting `NaN`.
//! - **The unit name is the only client string in the request**, and it is checked against
//!   systemd's own charset before any resolver sees it; a leading `-` is refused because the name
//!   reaches a resolver as one argv element.

use crate::args::{ArgError, Obj};
use crate::codes::Code;
use crate::encode::{push_string, string_bytes};

/// The longest accepted systemd unit name (a `name` of WIRE §4.2 is 64 bytes; a unit file name
/// is longer, and the kernel's own limit is 255 for a file name).
pub const MAX_UNIT_BYTES: usize = 256;

/// The checked `resource-limits` arguments: exactly one member, `unit`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LimitsArgs {
    /// The requested systemd unit name.
    pub unit: String,
}

/// Read the `resource-limits` arguments: exactly `{"unit": <systemd-unit-name>}`.
///
/// # Errors
///
/// An [`ArgError`] for any member other than `unit`, a missing or non-string `unit`, a name over
/// [`MAX_UNIT_BYTES`] or one outside the unit-name grammar.
pub fn args(text: &[u8]) -> Result<LimitsArgs, ArgError> {
    let object = Obj::parse(text, "")?;
    object.only(&["unit"])?;
    let unit = object.string("unit", MAX_UNIT_BYTES)?;
    if !unit_name(&unit) {
        return Err(ArgError {
            key: String::from("unit"),
        });
    }
    Ok(LimitsArgs { unit })
}

/// Whether `name` is a systemd unit name this reader accepts.
///
/// The grammar is systemd's own charset (`A-Za-z0-9`, `:`, `_`, `.`, `@`, `\`, `-`), applied to
/// **every** byte including the first, without a leading `-` and at most [`MAX_UNIT_BYTES`]. A
/// first-byte-only test is not the grammar: it accepted a name whose openers are outside the
/// charset (`é` is not `-`, so it passed the old first-byte check). This decides only that the
/// name is *shapeable*: it never decides that the unit exists, and it is never evidence of
/// trust (WIRE §4.13).
#[must_use]
pub fn unit_name(name: &str) -> bool {
    let bytes = name.as_bytes();
    let Some(first) = bytes.first() else {
        return false;
    };
    bytes.len() <= MAX_UNIT_BYTES && *first != b'-' && bytes.iter().all(|byte| unit_byte(*byte))
}

/// One byte of systemd's unit-name charset.
fn unit_byte(byte: u8) -> bool {
    byte.is_ascii_alphanumeric() || matches!(byte, b':' | b'_' | b'.' | b'@' | b'\\' | b'-')
}

/// The state of one fact leaf (WIRE §4.13's closed vocabulary).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FactState {
    /// A readable value.
    Value,
    /// The kernel does not provide this fact.
    Unsupported,
    /// This build does not read this fact.
    NotImplemented,
    /// The fact could not be determined.
    Unknown,
}

impl FactState {
    /// Every fact state, in the order WIRE §4.13 lists it.
    //
    // The kernel's `FACT_STATES` is the same vocabulary, and the kernel crate is not a dependency
    // of this one, so `python/tests/test_closed_vocabularies.py` compares the two lists as text:
    // the identifiers and their order only. The wire spellings are pinned by this crate's reply-bytes
    // tests (`a_missing_fact_keeps_a_null_and_its_own_state`), not by that text comparison.
    pub const ALL: [FactState; 4] = [
        FactState::Value,
        FactState::Unsupported,
        FactState::NotImplemented,
        FactState::Unknown,
    ];

    /// The wire spelling of the state.
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            FactState::Value => "value",
            FactState::Unsupported => "unsupported",
            FactState::NotImplemented => "not-implemented",
            FactState::Unknown => "unknown",
        }
    }
}

/// One fact's value: a number, the kernel's own word `max`, or `null` when there is no value.
#[derive(Clone, Copy, Debug)]
pub enum FactValue {
    /// An unsigned integer fact (bytes, microseconds, a count).
    U64(u64),
    /// A ratio fact (a PSI `avg` percentage).
    F64(f64),
    /// The kernel's word `max`: "no limit", not a number.
    Max,
    /// No value; the state says why.
    Null,
}

impl PartialEq for FactValue {
    fn eq(&self, other: &FactValue) -> bool {
        match (self, other) {
            (FactValue::U64(left), FactValue::U64(right)) => left == right,
            (FactValue::F64(left), FactValue::F64(right)) => left.to_bits() == right.to_bits(),
            (FactValue::Max, FactValue::Max) | (FactValue::Null, FactValue::Null) => true,
            _ => false,
        }
    }
}

// Two floats with the same bits are the same value, so the relation is an equivalence even when
// one of them is `NaN`; no fact carries a `NaN` past `Fact::f64` anyway.
impl Eq for FactValue {}

/// One fact leaf: `{"value": <u64|f64|"max"|null>, "state": <state>}`.
///
/// The value and the state cannot disagree, because they are one private `Leaf`: a readable
/// leaf carries a value and reports state `value`, and a leaf with no value carries one of the
/// three reasons. WIRE §4.13 states that invariant; a pair of public fields could only uphold
/// it with an assertion the release binary does not compile in (review F8).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Fact {
    leaf: Leaf,
}

/// The two legal leaf shapes: a value, or no value with the reason it is missing.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Leaf {
    /// A readable value; this leaf's state is [`FactState::Value`].
    Readable(FactValue),
    /// No value, with the state that says why.
    Missing(FactState),
}

impl Fact {
    /// A readable unsigned integer.
    #[must_use]
    pub const fn u64(value: u64) -> Fact {
        Fact {
            leaf: Leaf::Readable(FactValue::U64(value)),
        }
    }

    /// A readable float; a non-finite one becomes an `unknown` fact, because `NaN` and the
    /// infinities are not JSON numbers.
    #[must_use]
    pub fn f64(value: f64) -> Fact {
        if value.is_finite() {
            Fact {
                leaf: Leaf::Readable(FactValue::F64(value)),
            }
        } else {
            Fact::unknown()
        }
    }

    /// The kernel's word `max`: a readable "no limit".
    #[must_use]
    pub const fn max() -> Fact {
        Fact {
            leaf: Leaf::Readable(FactValue::Max),
        }
    }

    /// The kernel does not provide this fact.
    #[must_use]
    pub const fn unsupported() -> Fact {
        Fact {
            leaf: Leaf::Missing(FactState::Unsupported),
        }
    }

    /// This build does not read this fact.
    #[must_use]
    pub const fn not_implemented() -> Fact {
        Fact {
            leaf: Leaf::Missing(FactState::NotImplemented),
        }
    }

    /// The fact could not be determined.
    #[must_use]
    pub const fn unknown() -> Fact {
        Fact {
            leaf: Leaf::Missing(FactState::Unknown),
        }
    }

    /// The value this leaf carries, [`FactValue::Null`] when it carries none.
    #[must_use]
    pub const fn value(self) -> FactValue {
        match self.leaf {
            Leaf::Readable(value) => value,
            Leaf::Missing(_) => FactValue::Null,
        }
    }

    /// The state this leaf carries: [`FactState::Value`] for a readable leaf, else its reason.
    #[must_use]
    pub const fn state(self) -> FactState {
        match self.leaf {
            Leaf::Readable(_) => FactState::Value,
            Leaf::Missing(state) => state,
        }
    }
}

/// One slice's memory facts (`current`, `max`, `high`).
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
    /// The quota in microseconds, or `"max"` for no quota.
    pub quota: Fact,
    /// The period in microseconds.
    pub period: Fact,
}

/// One slice's CPU facts.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CpuFacts {
    /// `cpu.max`.
    pub max: CpuMaxFacts,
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

/// One item of `slices`: a slice, its cgroup, and its facts.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SliceRow {
    /// The slice's systemd unit name (`-.slice` for the root).
    pub unit: String,
    /// The slice's absolute `ControlGroup`.
    pub control_group: String,
    /// The memory facts.
    pub memory: MemoryFacts,
    /// The CPU facts.
    pub cpu: CpuFacts,
    /// The pressure facts.
    pub psi: PsiFacts,
}

/// The checked answer of one `resource-limits/1` request: exactly `unit`, `control_group` and
/// `slices`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LimitsFacts {
    /// The requested unit name.
    pub unit: String,
    /// The requested unit's absolute `ControlGroup`.
    pub control_group: String,
    /// The nearest slice containing the unit's cgroup (or the unit itself when it is a slice),
    /// then each ancestor, nearest first.
    pub slices: Vec<SliceRow>,
}

/// A refused `resource-limits/1` request.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LimitsRefusal {
    /// No authored definition exists for the named unit: systemd reported `LoadState=not-found`,
    /// or an explicitly empty `FragmentPath` with an explicitly empty `ControlGroup` too (a
    /// synthesised name that nothing establishes as running).
    UnitUnresolvable,
    /// Systemd knows the unit, but no authored fragment root defines it: a synthesised unit that
    /// is running (a `ControlGroup` was reported, so it exists and is not a ghost name), a state
    /// other than `loaded`, or a fragment outside the configured roots.
    UnitNotLoaded,
    /// The resolved `ControlGroup` is not absolute.
    CgroupPathNotAbsolute,
    /// The unit is loaded but has no control group: it is not running.
    UnitNotRunning,
    /// The probe could not answer at all, or the resolver's answer established nothing about
    /// the unit (it never said `not-found` and this build could not ask systemd).
    Internal,
    /// The resolved `ControlGroup` is absolute but not normalised (`..`, `.`, duplicate
    /// separators or a trailing slash).
    CgroupPathNotNormalised,
    /// No acquisition has completed for the named unit yet; a refresh is in flight.
    FactsCold,
    /// The published record is older than the configured maximum age; a refresh was admitted,
    /// or the queue was full and the old record itself was the answer.
    FactsStale,
    /// A cold request found the acquisition queue full, so its refresh was not admitted.
    FactsOverloaded,
    /// An enclosing slice directory vanished before the record could be read; the state is
    /// repeated while its entry is fresh and refreshed after the maximum age.
    FactsSourceLost,
    /// The complete record would not fit the reply bound; the state is repeated while its
    /// entry is fresh and refreshed after the maximum age.
    FactsTooLarge,
}

impl LimitsRefusal {
    /// The wire code of the refusal (WIRE §10).
    #[must_use]
    pub const fn code(self) -> Code {
        match self {
            LimitsRefusal::UnitUnresolvable => Code::UnitUnresolvable,
            LimitsRefusal::UnitNotLoaded => Code::UnitNotLoaded,
            LimitsRefusal::CgroupPathNotAbsolute => Code::CgroupPathNotAbsolute,
            LimitsRefusal::UnitNotRunning => Code::UnitNotRunning,
            LimitsRefusal::Internal => Code::Internal,
            LimitsRefusal::CgroupPathNotNormalised => Code::CgroupPathNotNormalised,
            LimitsRefusal::FactsCold => Code::FactsCold,
            LimitsRefusal::FactsStale => Code::FactsStale,
            LimitsRefusal::FactsOverloaded => Code::FactsOverloaded,
            LimitsRefusal::FactsSourceLost => Code::FactsSourceLost,
            LimitsRefusal::FactsTooLarge => Code::FactsTooLarge,
        }
    }
}

fn push_fact(out: &mut String, fact: &Fact) {
    out.push_str("{\"value\":");
    match fact.value() {
        FactValue::U64(value) => out.push_str(&format!("{value}")),
        FactValue::F64(value) => out.push_str(&format!("{value}")),
        FactValue::Max => out.push_str("\"max\""),
        FactValue::Null => out.push_str("null"),
    }
    out.push_str(",\"state\":");
    push_string(out, fact.state().name());
    out.push('}');
}

fn push_window(out: &mut String, window: &PsiWindow) {
    out.push_str("{\"avg10\":");
    push_fact(out, &window.avg10);
    out.push_str(",\"avg60\":");
    push_fact(out, &window.avg60);
    out.push_str(",\"avg300\":");
    push_fact(out, &window.avg300);
    out.push('}');
}

fn push_domain(out: &mut String, domain: &PsiDomain) {
    out.push_str("{\"some\":");
    push_window(out, &domain.some);
    out.push_str(",\"full\":");
    push_window(out, &domain.full);
    out.push('}');
}

fn push_slice(out: &mut String, row: &SliceRow) {
    out.push_str("{\"unit\":");
    push_string(out, &row.unit);
    out.push_str(",\"control_group\":");
    push_string(out, &row.control_group);
    out.push_str(",\"memory\":{\"current\":");
    push_fact(out, &row.memory.current);
    out.push_str(",\"max\":");
    push_fact(out, &row.memory.max);
    out.push_str(",\"high\":");
    push_fact(out, &row.memory.high);
    out.push_str("},\"cpu\":{\"max\":{\"quota\":");
    push_fact(out, &row.cpu.max.quota);
    out.push_str(",\"period\":");
    push_fact(out, &row.cpu.max.period);
    out.push_str("}},\"psi\":{\"cpu\":");
    push_domain(out, &row.psi.cpu);
    out.push_str(",\"memory\":");
    push_domain(out, &row.psi.memory);
    out.push_str("}}");
}

/// The widest value a fact leaf may render, in bytes.
///
/// A `u64` is at most 20 digits. An `f64` is bounded at the acquisition boundary instead:
/// [`f64_wire_bytes`] renders full decimal notation (no exponent), so a tiny value such as
/// `1e-300` is hundreds of bytes, and a leaf budget without that refusal would not be a bound.
pub const WORST_FACT_VALUE_BYTES: usize = 24;

/// The widest fact leaf: `{"value":` 9 + a value ≤ [`WORST_FACT_VALUE_BYTES`] + `,"state":"`
/// 10 + the longest state name (`not-implemented`, 15) + `"}` 2 would be 60, but a readable
/// leaf's state is `value` (5), and a missing one has a null value (4): 50 is the true worst.
pub const WORST_LEAF_BYTES: usize = 9 + WORST_FACT_VALUE_BYTES + 10 + 5 + 2;

/// The punctuation one slice row spends around its strings and its 17 leaves.
///
/// Counted from `push_slice`: `{"unit":` 8, `,"control_group":` 17, `,"memory":{"current":`
/// 21, `,"max":` 7, `,"high":` 8, `},` 2, `"cpu":` 6, `{"max":{"quota":` 16, `,"period":` 10,
/// `}}` 2, `,"psi":` 7, `{"cpu":` 7, two domains of 75, `,"memory":` 10, `}}` 2 = 273.
pub const WORST_ROW_BYTES: usize = 273 + 17 * WORST_LEAF_BYTES;

/// The punctuation around the result: `{"unit":` 8, `,"control_group":` 17, `,"slices":[` 11
/// and `]}` 2 = 38, plus one separator between every pair of rows.
pub const RESULT_PUNCTUATION_BYTES: usize = 38;

/// The envelope a reply adds around the result: the JSON line `{"ok":true,"corr":N,"result":R}`
/// without its newline, with `N` at a `u32`'s 10 digits = 39. The binary REP's payload envelope
/// is narrower (21), and WIRE §5.1 measures the JSON form including `,"corr":N`, so the check
/// uses this one.
pub const REP_ENVELOPE_BYTES: usize = 39;

/// The decimal width the wire renderer gives `value`, in bytes.
///
/// `push_fact` renders an `f64` with `Display`; that is full decimal notation, never an
/// exponent, so `1e-300` is over 300 bytes. The acquisition boundary refuses a value wider than
/// [`WORST_FACT_VALUE_BYTES`] as `unknown`, which is what keeps [`WORST_LEAF_BYTES`] a bound
/// rather than a hope.
#[must_use]
pub fn f64_wire_bytes(value: f64) -> usize {
    format!("{value}").len()
}

/// The widest REP the result could render, from the strings known **before** any slice file is
/// read: the requested `unit`, the resolved `control_group`, and each enclosing row's
/// `(unit, control_group)`.
///
/// This is the arithmetic WIRE §4.13 states, and the worker checks it against the level's
/// `max_reply_bytes` before the tree is read, so an oversized answer is `facts-too-large` rather
/// than a complete record the encoder must replace with `internal`.
#[must_use]
pub fn reply_bytes_upper(unit: &str, control_group: &str, slices: &[(&str, &str)]) -> usize {
    let mut bytes = RESULT_PUNCTUATION_BYTES
        .saturating_add(string_bytes(unit))
        .saturating_add(string_bytes(control_group))
        .saturating_add(slices.len().saturating_sub(1));
    for (row_unit, row_control_group) in slices {
        bytes = bytes
            .saturating_add(WORST_ROW_BYTES)
            .saturating_add(string_bytes(row_unit))
            .saturating_add(string_bytes(row_control_group));
    }
    bytes
}

/// The `result` member of one `resource-limits/1` REP, with WIRE §4.13's exact field names.
#[must_use]
pub fn result_json(facts: &LimitsFacts) -> String {
    let mut out = String::from("{\"unit\":");
    push_string(&mut out, &facts.unit);
    out.push_str(",\"control_group\":");
    push_string(&mut out, &facts.control_group);
    out.push_str(",\"slices\":[");
    for (index, row) in facts.slices.iter().enumerate() {
        if index > 0 {
            out.push(',');
        }
        push_slice(&mut out, row);
    }
    out.push_str("]}");
    out
}

#[cfg(test)]
mod tests {
    use super::{
        args, result_json, unit_name, CpuFacts, CpuMaxFacts, Fact, LimitsArgs, LimitsFacts,
        LimitsRefusal, MemoryFacts, PsiDomain, PsiFacts, PsiWindow, SliceRow, MAX_UNIT_BYTES,
    };
    use crate::codes::Code;

    fn window(avg10: f64, avg60: f64, avg60_x100: f64) -> PsiWindow {
        PsiWindow {
            avg10: Fact::f64(avg10),
            avg60: Fact::f64(avg60),
            avg300: Fact::f64(avg60_x100),
        }
    }

    fn slice(unit: &str) -> SliceRow {
        SliceRow {
            unit: String::from(unit),
            control_group: format!("/{unit}"),
            memory: MemoryFacts {
                current: Fact::u64(123_456),
                max: Fact::max(),
                high: Fact::u64(262_144),
            },
            cpu: CpuFacts {
                max: CpuMaxFacts {
                    quota: Fact::max(),
                    period: Fact::u64(100_000),
                },
            },
            psi: PsiFacts {
                cpu: PsiDomain {
                    some: window(0.01, 0.02, 0.03),
                    full: window(0.0, 0.0, 0.0),
                },
                memory: PsiDomain {
                    some: window(0.0, 0.0, 0.0),
                    full: window(0.0, 0.0, 0.0),
                },
            },
        }
    }

    fn facts() -> LimitsFacts {
        LimitsFacts {
            unit: String::from("dev.slice"),
            control_group: String::from("/dev.slice"),
            slices: vec![slice("dev.slice")],
        }
    }

    #[test]
    fn the_request_is_exactly_one_unit_member() {
        assert_eq!(
            args(b"{\"unit\":\"dev.slice\"}"),
            Ok(LimitsArgs {
                unit: String::from("dev.slice")
            })
        );
        for refused in [
            &b"{}"[..],
            b"{\"unit\":\"dev.slice\",\"extra\":1}",
            b"{\"unit\":1}",
            b"{\"unit\":\"\"}",
            b"{\"unit\":\"-p\"}",
            b"{\"unit\":\"a/b\"}",
            b"{\"unit\":\"a b\"}",
            b"{\"unit\":\"dev.slice\",\"unit\":\"x\"}",
            b"[]",
        ] {
            let error = args(refused).expect_err("refused");
            assert!(error.key.is_empty() || error.key == "unit" || error.key == "extra");
        }
    }

    #[test]
    fn the_unit_name_grammar_is_systemds_charset_without_a_leading_dash() {
        for accepted in [
            "dev.slice",
            "system-getty.slice",
            "a@b.service",
            "foo\\x2dbar.service",
            "getty@tty1.service",
            "x.scope",
            "session-3.scope",
        ] {
            assert!(unit_name(accepted), "{accepted}");
        }
        for refused in [
            "",
            "-p",
            "--property=x",
            "a/b",
            "a b",
            "a\"b",
            // Kills the first-byte-only check: each opener is outside the charset and none is
            // `-`, so a check that tested only "first != '-'" accepted all three.
            "$x",
            "é.service",
            "\u{7f}x",
            " x",
            // The whole-name half: a bad byte after a legal opener is refused too.
            "a\u{85}b",
        ] {
            assert!(!unit_name(refused), "{refused}");
        }
        // `a..b` is inside systemd's charset and the name is never one of our path components.
        assert!(unit_name("a..b"));
        let long = "a".repeat(MAX_UNIT_BYTES);
        assert!(unit_name(&long));
        let too_long = "a".repeat(MAX_UNIT_BYTES + 1);
        assert!(!unit_name(&too_long));
    }

    #[test]
    fn the_result_carries_exactly_the_wire_field_names() {
        let json = result_json(&facts());
        assert_eq!(
            json,
            concat!(
                "{\"unit\":\"dev.slice\",\"control_group\":\"/dev.slice\",\"slices\":[",
                "{\"unit\":\"dev.slice\",\"control_group\":\"/dev.slice\",",
                "\"memory\":{\"current\":{\"value\":123456,\"state\":\"value\"},",
                "\"max\":{\"value\":\"max\",\"state\":\"value\"},",
                "\"high\":{\"value\":262144,\"state\":\"value\"}},",
                "\"cpu\":{\"max\":{\"quota\":{\"value\":\"max\",\"state\":\"value\"},",
                "\"period\":{\"value\":100000,\"state\":\"value\"}}},",
                "\"psi\":{\"cpu\":{",
                "\"some\":{\"avg10\":{\"value\":0.01,\"state\":\"value\"},",
                "\"avg60\":{\"value\":0.02,\"state\":\"value\"},",
                "\"avg300\":{\"value\":0.03,\"state\":\"value\"}},",
                "\"full\":{\"avg10\":{\"value\":0,\"state\":\"value\"},",
                "\"avg60\":{\"value\":0,\"state\":\"value\"},",
                "\"avg300\":{\"value\":0,\"state\":\"value\"}}},",
                "\"memory\":{",
                "\"some\":{\"avg10\":{\"value\":0,\"state\":\"value\"},",
                "\"avg60\":{\"value\":0,\"state\":\"value\"},",
                "\"avg300\":{\"value\":0,\"state\":\"value\"}},",
                "\"full\":{\"avg10\":{\"value\":0,\"state\":\"value\"},",
                "\"avg60\":{\"value\":0,\"state\":\"value\"},",
                "\"avg300\":{\"value\":0,\"state\":\"value\"}}}}}]}"
            )
        );
        assert_eq!(json.matches("\"value\":").count(), 3 + 2 + 12);
    }

    #[test]
    fn a_missing_fact_keeps_a_null_and_its_own_state() {
        let mut facts = facts();
        facts.slices[0].memory.high = Fact::unsupported();
        facts.slices[0].cpu.max.period = Fact::not_implemented();
        facts.slices[0].psi.memory.full.avg300 = Fact::unknown();
        let json = result_json(&facts);
        assert!(json.contains("\"high\":{\"value\":null,\"state\":\"unsupported\"}"));
        assert!(json.contains("\"period\":{\"value\":null,\"state\":\"not-implemented\"}"));
        assert!(!json.contains("NaN"));
        let states = ["unsupported", "not-implemented", "unknown"];
        for state in states {
            assert!(json.contains(&format!("\"state\":\"{state}\"")), "{state}");
        }
    }

    #[test]
    fn a_non_finite_float_is_an_unknown_fact() {
        for value in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
            let fact = Fact::f64(value);
            assert_eq!(fact.value(), super::FactValue::Null);
            assert_eq!(fact.state(), super::FactState::Unknown);
        }
        assert_eq!(Fact::f64(0.5).state(), super::FactState::Value);
    }

    #[test]
    fn each_refusal_maps_to_its_wire_code() {
        assert_eq!(
            LimitsRefusal::UnitUnresolvable.code(),
            Code::UnitUnresolvable
        );
        assert_eq!(LimitsRefusal::UnitNotLoaded.code(), Code::UnitNotLoaded);
        assert_eq!(
            LimitsRefusal::CgroupPathNotAbsolute.code(),
            Code::CgroupPathNotAbsolute
        );
        assert_eq!(LimitsRefusal::UnitNotRunning.code(), Code::UnitNotRunning);
        assert_eq!(LimitsRefusal::Internal.code(), Code::Internal);
        assert_eq!(
            LimitsRefusal::CgroupPathNotNormalised.code(),
            Code::CgroupPathNotNormalised
        );
        assert_eq!(LimitsRefusal::FactsCold.code(), Code::FactsCold);
        assert_eq!(LimitsRefusal::FactsStale.code(), Code::FactsStale);
        assert_eq!(LimitsRefusal::FactsOverloaded.code(), Code::FactsOverloaded);
        assert_eq!(LimitsRefusal::FactsSourceLost.code(), Code::FactsSourceLost);
        assert_eq!(LimitsRefusal::FactsTooLarge.code(), Code::FactsTooLarge);
    }

    #[test]
    fn every_variant_is_a_listed_state() {
        // One arm per variant and no wildcard: a variant added to `FactState` does not compile
        // until it is named here, and each arm answers for itself whether `ALL` carries it. `ALL`'s
        // declared length is a literal, so this match — not that number — is what makes an added
        // variant a compile error; the count itself is held on the serving side by
        // `python/tests/test_closed_vocabularies.py`, which compares `name()`'s arms with the
        // kernel's `FACT_STATES`.
        fn listed(state: super::FactState) -> bool {
            let all: [super::FactState; 4] = super::FactState::ALL;
            match state {
                super::FactState::Value => all.contains(&super::FactState::Value),
                super::FactState::Unsupported => all.contains(&super::FactState::Unsupported),
                super::FactState::NotImplemented => all.contains(&super::FactState::NotImplemented),
                super::FactState::Unknown => all.contains(&super::FactState::Unknown),
            }
        }
        for state in super::FactState::ALL {
            assert!(listed(state), "{state:?} is missing from `FactState::ALL`");
        }
    }

    #[test]
    fn two_fact_values_are_equal_by_bits() {
        assert_eq!(super::FactValue::U64(1), super::FactValue::U64(1));
        assert_ne!(super::FactValue::U64(1), super::FactValue::U64(2));
        assert_eq!(super::FactValue::Max, super::FactValue::Max);
        assert_ne!(super::FactValue::Max, super::FactValue::Null);
        assert_eq!(Fact::u64(7), Fact::u64(7));
        assert_ne!(Fact::u64(7), Fact::max());
    }
}

#[cfg(test)]
mod reply_size_tests {
    use super::{
        f64_wire_bytes, reply_bytes_upper, result_json, Fact, LimitsFacts, SliceRow,
        MAX_UNIT_BYTES, REP_ENVELOPE_BYTES, RESULT_PUNCTUATION_BYTES, WORST_FACT_VALUE_BYTES,
        WORST_LEAF_BYTES, WORST_ROW_BYTES,
    };
    use crate::encode::{json_string, string_bytes};

    /// One row whose every leaf is the widest value the wire can carry.
    fn widest_row(unit: &str, control_group: &str) -> SliceRow {
        let fact = Fact::u64(u64::MAX);
        let window = super::PsiWindow {
            avg10: fact,
            avg60: fact,
            avg300: fact,
        };
        let domain = super::PsiDomain {
            some: window,
            full: window,
        };
        SliceRow {
            unit: unit.to_owned(),
            control_group: control_group.to_owned(),
            memory: super::MemoryFacts {
                current: fact,
                max: fact,
                high: fact,
            },
            cpu: super::CpuFacts {
                max: super::CpuMaxFacts {
                    quota: fact,
                    period: fact,
                },
            },
            psi: super::PsiFacts {
                cpu: domain,
                memory: domain,
            },
        }
    }

    #[test]
    fn string_bytes_is_the_rendered_length_for_every_escape_shape() {
        for text in ["", "a", "\"q\"", "\\", "\n\t", "\u{7f}", "é", "aé\"\\\u{1}"] {
            assert_eq!(string_bytes(text), json_string(text).len(), "{text:?}");
        }
    }

    #[test]
    fn the_reply_bound_arithmetic_is_the_one_wire_states() {
        assert_eq!(WORST_LEAF_BYTES, 9 + WORST_FACT_VALUE_BYTES + 10 + 5 + 2);
        assert_eq!(WORST_LEAF_BYTES, 50);
        assert_eq!(WORST_ROW_BYTES, 273 + 17 * WORST_LEAF_BYTES);
        assert_eq!(RESULT_PUNCTUATION_BYTES, 38);
        assert_eq!(REP_ENVELOPE_BYTES, 39);
        // 38 is the result's punctuation alone (WIRE §4.13). The empty `unit` and
        // `control_group` still render as two 2-byte `""` pairs, so the smallest result is
        // 42 bytes, not 38: 8 + 2 + 17 + 2 + 11 + 2. Pin the arithmetic and the bytes
        // `result_json` actually renders, so a future change cannot drift one without the other.
        assert_eq!(reply_bytes_upper("", "", &[]), RESULT_PUNCTUATION_BYTES + 4);
        let empty = LimitsFacts {
            unit: String::new(),
            control_group: String::new(),
            slices: Vec::new(),
        };
        assert_eq!(result_json(&empty).len(), RESULT_PUNCTUATION_BYTES + 4);
        // One row with empty strings spends the row punctuation, its 17 widest leaves and
        // the two byte pairs each empty string renders: four around the result strings and
        // four inside the row.
        assert_eq!(
            reply_bytes_upper("", "", &[("", "")]),
            RESULT_PUNCTUATION_BYTES + WORST_ROW_BYTES + 8
        );
    }

    #[test]
    fn a_rendered_worst_case_result_is_below_its_upper_bound() {
        let facts = LimitsFacts {
            unit: "a".repeat(MAX_UNIT_BYTES),
            control_group: String::from("/system.slice/foo.service"),
            slices: vec![
                widest_row("system.slice", "/system.slice"),
                widest_row("-.slice", "/"),
            ],
        };
        let json = result_json(&facts);
        let rows: Vec<(&str, &str)> = facts
            .slices
            .iter()
            .map(|row| (row.unit.as_str(), row.control_group.as_str()))
            .collect();
        let upper = reply_bytes_upper(&facts.unit, &facts.control_group, &rows);
        assert!(
            json.len() <= upper,
            "the rendered result {} exceeds its upper bound {}",
            json.len(),
            upper
        );
        // The upper bound still fits the observer level's 16 KiB for this ordinary shape,
        // which is why an ordinary record is served rather than refused.
        assert!(upper + REP_ENVELOPE_BYTES <= 16 * 1024, "{upper}");
    }

    #[test]
    fn the_observer_bound_is_crossed_by_depth_not_by_an_ordinary_record() {
        let unit = "a".repeat(MAX_UNIT_BYTES);
        let six = [("system.slice", "/system.slice"); 6];
        let fifteen = [("system.slice", "/system.slice"); 15];
        assert!(
            reply_bytes_upper(&unit, "/system.slice/foo.service", &six) + REP_ENVELOPE_BYTES
                <= 16 * 1024
        );
        assert!(
            reply_bytes_upper(&unit, "/system.slice/foo.service", &fifteen) + REP_ENVELOPE_BYTES
                > 16 * 1024,
            "a deeper ancestor list is refused before the tree is read"
        );
    }

    #[test]
    fn a_f64_wider_than_the_leaf_budget_is_not_what_the_bound_covers() {
        assert!(f64_wire_bytes(99.99) <= WORST_FACT_VALUE_BYTES);
        assert!(f64_wire_bytes(1e-300) > WORST_FACT_VALUE_BYTES);
        assert!(f64_wire_bytes(f64::MAX) > WORST_FACT_VALUE_BYTES);
    }
}
