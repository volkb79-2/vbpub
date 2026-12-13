//! systemd resolution for `resource-limits/1`: the seam, the parsed answer and the pure
//! predicate the answer depends on.
//!
//! The child itself lives in `hostobs_act::command` (the one package the workspace lint
//! lets start a process), so this module stays pure: a test drives every refusal with a
//! canned [`Resolution`] and never runs `systemctl`. The production resolver asks
//! systemd's own client for three properties with a bounded wait and no fallback
//! (DESIGN-GUIDE.md §"Observer host facts", PROBE-PROCESS.md §(b)): when the child cannot answer
//! or its output establishes nothing, the request is refused `internal` rather than guessed.
//! The unit verdicts run in [`resolve`]'s stated order, which is WIRE.md §4.13's: an explicitly
//! empty `FragmentPath` is decided first — no authored definition exists, whatever `LoadState`
//! says, because systemd synthesises a `.slice` and reports it `loaded` with no fragment — and
//! the reported `ControlGroup` then settles the sentence: empty, `unit-unresolvable` (nothing
//! establishes the name); non-empty, `unit-not-loaded` (the unit exists and runs, but no
//! authored file defines it); not carried, `internal`. Then `LoadState=not-found` is
//! `unit-unresolvable`; then any other state than `loaded`, and a fragment that is not a
//! normalised absolute unit file strictly below an authored root, are `unit-not-loaded`; then
//! an explicitly empty `ControlGroup` is `unit-not-running`.
//! The program it runs is not a compiled-in name: it is the deployment's
//! `[resource_limits].systemctl_path`, so no `PATH` entry can substitute a different client.
use std::path::{Path, PathBuf};
use std::time::Duration;

use hostobs_act::command::Answer;
use hostobs_serve::resource_limits::LimitsRefusal;

/// The longest accepted `systemctl show` answer, in bytes.
pub const MAX_SHOW_BYTES: usize = 16 * 1024;

/// How long one `systemctl show` may run before the request is refused.
pub const RESOLVE_DEADLINE: Duration = Duration::from_secs(2);

/// How often the resolver checks whether its child has finished.
pub const RESOLVE_POLL: Duration = Duration::from_millis(10);

/// `LoadState: loaded` is the only state that names an authored unit.
const LOADED: &str = "loaded";

/// `LoadState: not-found` means systemd could not resolve the name at all.
const NOT_FOUND: &str = "not-found";

/// The three systemd properties one request needs, exactly as `systemctl show` printed them.
///
/// Each property is `None` when the answer did not carry it and `Some("")` only when systemd
/// printed it explicitly empty: an omitted property established nothing, while an explicit
/// `ControlGroup=` is systemd saying the unit has no cgroup. Folding the two together made an
/// incomplete answer look like a stopped unit (the defect this shape removes).
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Resolution {
    /// `LoadState` (for example `loaded`, `masked`, `not-found`), when the answer carried it.
    pub load_state: Option<String>,
    /// `FragmentPath`: the unit file systemd loaded, or explicitly empty for a transient unit.
    pub fragment_path: Option<String>,
    /// `ControlGroup`: the unit's absolute cgroup path, or explicitly empty when it has none.
    pub control_group: Option<String>,
}

/// The one fact a resolved unit contributes: its absolute cgroup path.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ResolvedUnit {
    /// The unit's absolute `ControlGroup`.
    pub control_group: String,
}

/// Read one unit's systemd properties. A test replaces this seam with a canned answer.
pub trait UnitResolver {
    /// The three [`Resolution`] properties of `unit`.
    ///
    /// # Errors
    ///
    /// [`LimitsRefusal::Internal`] when systemd could not be asked (a spawn failure, the
    /// deadline, an oversized answer) or answered with output that established nothing about
    /// the unit.
    fn show(&self, unit: &str) -> Result<Resolution, LimitsRefusal>;
}

/// Parse a `systemctl show -p LoadState -p FragmentPath -p ControlGroup` answer.
///
/// The answer is one `Key=Value` line per property. Every property keeps its own state:
/// a name the answer does not carry stays `None` (it established nothing), and an explicit
/// empty value stays `Some("")` (systemd said there is nothing). A repeated property, or a
/// value that is not valid UTF-8, is `internal`: last-wins would hide whichever value systemd
/// meant, and a lossy decode would invent one. An answer without a `LoadState` line is not an
/// answer at all, so the request is `internal` — never `unit-unresolvable`, which is a
/// statement about the unit rather than about this build.
///
/// # Errors
///
/// [`LimitsRefusal::Internal`] when no `LoadState` line was printed, a property repeats, or
/// a value is not valid UTF-8.
pub fn parse_show(text: &[u8]) -> Result<Resolution, LimitsRefusal> {
    let mut resolution = Resolution::default();
    for line in text.split(|byte| *byte == b'\n') {
        let Some(index) = line.iter().position(|byte| *byte == b'=') else {
            continue;
        };
        let (key, raw) = line.split_at(index);
        let value = std::str::from_utf8(&raw[1..]).map_err(|_| LimitsRefusal::Internal)?;
        let slot = match key {
            b"LoadState" => &mut resolution.load_state,
            b"FragmentPath" => &mut resolution.fragment_path,
            b"ControlGroup" => &mut resolution.control_group,
            _ => continue,
        };
        if slot.is_some() {
            return Err(LimitsRefusal::Internal);
        }
        *slot = Some(value.to_owned());
    }
    if resolution.load_state.is_none() {
        return Err(LimitsRefusal::Internal);
    }
    Ok(resolution)
}

/// Whether `path` is absolute and already in normal form.
///
/// Normal form means: one leading separator, no duplicate separator, no trailing separator
/// (except `/` itself), no `.` or `..` component, and no control byte. The check is
/// lexical and runs before any comparison or read, so an authored-root prefix can never be
/// reached with `..` (the classic prefix escape) and a cgroup path is never handed to the
/// filesystem with a component the kernel would resolve away.
#[must_use]
pub fn normalised_absolute(path: &str) -> bool {
    path.starts_with('/')
        && (path == "/" || !path.ends_with('/'))
        && !path.contains("//")
        && !path.bytes().any(|byte| byte < 0x20 || byte == 0x7F)
        && !path
            .split('/')
            .any(|segment| segment == "." || segment == "..")
}

/// Decide whether one systemd answer names an authored, loaded unit.
///
/// The chain fails closed, one refusal per broken link (DESIGN-GUIDE.md §"Observer host
/// facts"), and the fragment decides **before** `LoadState` (WIRE.md §4.13): an explicitly
/// empty `FragmentPath` means no authored definition, whatever `LoadState` says. That order is
/// the rule, not an optimization: systemd synthesises `.slice` units from the requested name's
/// `Slice=` chain (and a scope for a cgroup it starts) and reports them `loaded` with an empty
/// fragment (HOB-134), so keying on `LoadState` first made "no such unit" indistinct from
/// "an existing unit outside my roots".
///
/// The `ControlGroup` settles which of those two sentences an empty fragment answers, because
/// it is systemd's own report of whether the unit runs: a **non-empty** one is a unit that
/// exists and is running with no authored file behind it (`unit-not-loaded` — `system.slice`
/// and `init.scope` on a live host, measured), while an **explicitly empty** one establishes
/// no unit at all (`unit-unresolvable` — the measured inactive synthesised slice, both fields
/// empty). A `ControlGroup` the answer **did not carry** established nothing, so it is
/// `internal`, the same rule every omitted property follows.
///
/// Then `not-found` is `unit-unresolvable`; any other
/// state than `loaded`, and a fragment that is not a normalised absolute unit file strictly
/// below one of the authored roots, are `unit-not-loaded` (a transient, masked or foreign unit
/// looks live but proves nothing); an explicitly empty `ControlGroup` is `unit-not-running`
/// (systemd knows the unit and it is not running, so it has no cgroup *now* — the state of
/// most units on a healthy host, not an error about a path); a non-empty `ControlGroup`
/// without a leading `/` is `cgroup-path-not-absolute`, and an absolute one that is not
/// normalised is `cgroup-path-not-normalised`, both kept at their literal meaning and both
/// refused before any slice file is opened.
///
/// An **omitted** property is different from an explicitly empty one: nothing was established
/// about that link, so the answer is `internal` rather than `unit-not-loaded` or
/// `unit-not-running`. An authored-root comparison runs only on a normalised fragment path, so
/// `..`, `.`, a duplicate separator or a trailing slash is refused here and never repaired into
/// a trusted path; a fragment equal to the root itself is not *below* the root and is refused.
///
/// # Errors
///
/// [`LimitsRefusal::Internal`] for an omitted property,
/// [`LimitsRefusal::UnitUnresolvable`], [`LimitsRefusal::UnitNotLoaded`],
/// [`LimitsRefusal::UnitNotRunning`], [`LimitsRefusal::CgroupPathNotAbsolute`] or
/// [`LimitsRefusal::CgroupPathNotNormalised`] for a chain that cannot be established.
pub fn resolve(
    resolution: &Resolution,
    authored_roots: &[PathBuf],
) -> Result<ResolvedUnit, LimitsRefusal> {
    let Some(fragment_path) = resolution.fragment_path.as_deref() else {
        // `parse_show` cannot produce this; a canned answer can. Nothing was established.
        return Err(LimitsRefusal::Internal);
    };
    // First rule (WIRE.md §4.13): an empty fragment has no authored definition, whatever
    // `LoadState` says. A synthesised `.slice` is `loaded` with this field empty, so reading
    // `LoadState` first would report "not loaded from an authored root" for a name systemd
    // does not know (HOB-134). The reported `ControlGroup` decides the two shapes of this
    // rule before the authored-root comparison runs: a non-empty one is systemd saying the
    // unit exists and is running, so it is `unit-not-loaded` ("there is such a unit, but not
    // from an authored root"); an explicitly empty one establishes no unit at all, so it is
    // `unit-unresolvable`; an omitted one established nothing and is `internal`.
    if fragment_path.is_empty() {
        return Err(match resolution.control_group.as_deref() {
            None => LimitsRefusal::Internal,
            Some("") => LimitsRefusal::UnitUnresolvable,
            Some(_) => LimitsRefusal::UnitNotLoaded,
        });
    }
    let Some(load_state) = resolution.load_state.as_deref() else {
        return Err(LimitsRefusal::Internal);
    };
    if load_state.is_empty() {
        return Err(LimitsRefusal::Internal);
    }
    if load_state == NOT_FOUND {
        return Err(LimitsRefusal::UnitUnresolvable);
    }
    if load_state != LOADED {
        return Err(LimitsRefusal::UnitNotLoaded);
    }
    if !normalised_absolute(fragment_path) {
        return Err(LimitsRefusal::UnitNotLoaded);
    }
    let fragment = Path::new(fragment_path);
    if !authored_roots
        .iter()
        .any(|root| fragment.starts_with(root) && fragment != root)
    {
        return Err(LimitsRefusal::UnitNotLoaded);
    }
    let Some(control_group) = resolution.control_group.as_deref() else {
        return Err(LimitsRefusal::Internal);
    };
    if control_group.is_empty() {
        return Err(LimitsRefusal::UnitNotRunning);
    }
    if !control_group.starts_with('/') {
        return Err(LimitsRefusal::CgroupPathNotAbsolute);
    }
    if !normalised_absolute(control_group) {
        return Err(LimitsRefusal::CgroupPathNotNormalised);
    }
    Ok(ResolvedUnit {
        control_group: control_group.to_owned(),
    })
}

/// The production resolver: one bounded `systemctl show` per `show` call. The acquisition
/// worker calls it once per refresh; the serve turn never calls it (PROBE-PROCESS.md §(b)).
///
/// It runs the program the required `[resource_limits].systemctl_path` names, never a bare
/// name looked up in `PATH`: under the installed unit `PATH` starts at `/usr/local/bin`,
/// where a stray program would silently replace systemd's own client.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SystemctlResolver {
    /// The absolute program path this resolver executes.
    program: String,
}

impl SystemctlResolver {
    /// A resolver that runs `program`, the configured absolute `systemctl` path.
    #[must_use]
    pub fn new(program: &Path) -> SystemctlResolver {
        SystemctlResolver {
            program: program.to_string_lossy().into_owned(),
        }
    }
}

impl UnitResolver for SystemctlResolver {
    fn show(&self, unit: &str) -> Result<Resolution, LimitsRefusal> {
        let args = [
            "show",
            "-p",
            "LoadState",
            "-p",
            "FragmentPath",
            "-p",
            "ControlGroup",
            unit,
        ];
        interpret(hostobs_act::command::bounded(
            &self.program,
            &args,
            RESOLVE_DEADLINE,
            RESOLVE_POLL,
            MAX_SHOW_BYTES,
        ))
    }
}

/// Interpret one child's answer: [`None`] when the child never answered, else its stdout.
///
/// `systemctl show` prints the three properties and exits non-zero for a name it does not
/// know (`LoadState=not-found`), so a failed exit is not by itself a refusal: the stdout is
/// parsed, and `not-found` is the one answer that makes the unit unresolvable. Everything
/// else — no answer at all (a spawn failure, the deadline, an oversized answer, an unreadable
/// pipe), an exit that printed no `LoadState` line, or any other state after a failed exit —
/// established nothing about the named unit, so it is `internal`: this build could not ask
/// systemd. `unit-unresolvable` must never stand for that (review F3).
///
/// The seam is a plain value so a canned [`Answer`] drives the mapping without starting a
/// process (the child itself is only reachable through `hostobs_act::command::bounded`).
fn interpret(answer: Option<Answer>) -> Result<Resolution, LimitsRefusal> {
    let answer = answer.ok_or(LimitsRefusal::Internal)?;
    let resolution = parse_show(&answer.stdout)?;
    if !answer.success && resolution.load_state.as_deref() != Some(NOT_FOUND) {
        return Err(LimitsRefusal::Internal);
    }
    Ok(resolution)
}

#[cfg(test)]
mod tests {
    use super::{interpret, parse_show, Answer, LimitsRefusal};

    /// One canned child answer.
    fn answered(success: bool, stdout: &str) -> Option<Answer> {
        Some(Answer {
            success,
            stdout: stdout.as_bytes().to_vec(),
        })
    }

    #[test]
    fn a_child_that_never_answered_established_nothing() {
        // `bounded` returns `None` for a spawn failure, a deadline, an oversized answer and
        // an unreadable pipe; the interpreter cannot tell them apart and must not pretend
        // it established the unit.
        assert_eq!(interpret(None), Err(LimitsRefusal::Internal));
    }

    #[test]
    fn a_not_found_unit_is_unresolvable_even_when_the_child_exited_non_zero() {
        // `systemctl show` prints `LoadState=not-found` and exits non-zero for a name it
        // does not know; the stdout is the answer that names the unit.
        let resolution = interpret(answered(false, "LoadState=not-found\n")).expect("not-found");
        assert_eq!(resolution.load_state.as_deref(), Some("not-found"));
    }

    #[test]
    fn a_child_that_failed_without_saying_not_found_is_internal() {
        for stdout in [
            "LoadState=loaded\nFragmentPath=/usr/lib/systemd/system/foo.service\n",
            "LoadState=masked\n",
            "noise\n",
            "",
        ] {
            assert_eq!(
                interpret(answered(false, stdout)),
                Err(LimitsRefusal::Internal),
                "{stdout}"
            );
        }
    }

    #[test]
    fn a_child_that_answered_is_parsed() {
        let resolution = interpret(answered(
            true,
            "LoadState=loaded\nFragmentPath=/usr/lib/systemd/system/foo.service\n\
             ControlGroup=/system.slice/foo.service\n",
        ))
        .expect("a complete answer");
        assert_eq!(
            resolution.control_group.as_deref(),
            Some("/system.slice/foo.service")
        );
    }

    #[test]
    fn the_three_properties_are_read_in_any_order() {
        let resolution = parse_show(
            b"ControlGroup=/system.slice/foo.service\n\
              FragmentPath=/usr/lib/systemd/system/foo.service\nLoadState=loaded\n",
        )
        .expect("a complete answer");
        assert_eq!(resolution.load_state.as_deref(), Some("loaded"));
        assert_eq!(
            resolution.fragment_path.as_deref(),
            Some("/usr/lib/systemd/system/foo.service")
        );
        assert_eq!(
            resolution.control_group.as_deref(),
            Some("/system.slice/foo.service")
        );
    }

    #[test]
    fn an_answer_without_a_load_state_established_nothing() {
        assert_eq!(
            parse_show(b"FragmentPath=/usr/lib/systemd/system/foo.service\n"),
            Err(LimitsRefusal::Internal)
        );
        assert_eq!(
            parse_show(b""),
            Err(LimitsRefusal::Internal),
            "systemctl printing nothing is not an answer"
        );
    }

    #[test]
    fn lines_that_are_not_properties_and_other_properties_are_ignored() {
        let resolution = parse_show(
            b"noise\nLoadState=loaded\nDescription=A unit = with an equals sign\n\
              ControlGroup=/system.slice/foo.service\n",
        )
        .expect("load state present");
        assert_eq!(resolution.load_state.as_deref(), Some("loaded"));
        assert_eq!(
            resolution.control_group.as_deref(),
            Some("/system.slice/foo.service")
        );
        assert_eq!(
            resolution.fragment_path, None,
            "an omitted property stays omitted, not empty"
        );
    }

    #[test]
    fn an_explicitly_empty_property_stays_empty_and_is_distinguishable_from_omitted() {
        // Kills the mutation that folds `ControlGroup=` into "not carried": the first answer
        // is a loaded, inactive unit (`unit-not-running`), the second is an incomplete answer
        // (`internal`), and only the distinction can tell them apart.
        let empty = parse_show(b"LoadState=loaded\nControlGroup=\nFragmentPath=\n")
            .expect("three carried properties");
        assert_eq!(empty.control_group.as_deref(), Some(""));
        assert_eq!(empty.fragment_path.as_deref(), Some(""));
        let omitted = parse_show(b"LoadState=loaded\n").expect("load state only");
        assert_eq!(omitted.control_group, None);
        assert_eq!(omitted.fragment_path, None);
        assert_ne!(empty.control_group, omitted.control_group);
    }

    #[test]
    fn a_repeated_property_is_refused_instead_of_last_wins() {
        // Kills last-wins: the second `LoadState` would otherwise decide, and a `not-found`
        // printed after a `loaded` (or the reverse) would pick whichever came last.
        for text in [
            b"LoadState=loaded\nLoadState=not-found\n".as_slice(),
            b"LoadState=loaded\nFragmentPath=/usr/lib/systemd/system/a.service\nFragmentPath=/home/x\n".as_slice(),
            b"LoadState=loaded\nControlGroup=/a\nControlGroup=/b\n".as_slice(),
        ] {
            assert_eq!(
                parse_show(text),
                Err(LimitsRefusal::Internal),
                "{text:?}"
            );
        }
    }

    #[test]
    fn a_value_that_is_not_utf8_is_refused_instead_of_lossy_decoded() {
        // Kills `from_utf8_lossy`: a replacement character would rename the path or the state
        // and the answer would be accepted as if it were systemd's own spelling.
        assert_eq!(
            parse_show(b"LoadState=loaded\nFragmentPath=/usr/lib/systemd/system/\xff.service\n"),
            Err(LimitsRefusal::Internal)
        );
        assert_eq!(
            parse_show(b"LoadState=lo\xffaded\n"),
            Err(LimitsRefusal::Internal)
        );
    }
}
