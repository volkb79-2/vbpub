//! systemd resolution for `resource-limits/1`: the seam, the parsed answer and the pure
//! predicate the answer depends on.
//!
//! The child itself lives in `hostobs_act::command` (the one package the workspace lint
//! lets start a process), so this module stays pure: a test drives every refusal with a
//! canned [`Resolution`] and never runs `systemctl`. The production resolver asks
//! systemd's own client for three properties with a bounded wait and no fallback
//! (DESIGN-GUIDE.md §"Observer host facts", PROBE-PROCESS.md §(b)): when the child cannot answer
//! or its output establishes nothing, the request is refused `internal` rather than guessed, and
//! `unit-unresolvable` is kept for the one condition systemd itself reports (`not-found`).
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
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Resolution {
    /// `LoadState` (for example `loaded`, `masked`, `not-found`).
    pub load_state: String,
    /// `FragmentPath`: the unit file systemd loaded, or empty for a transient unit.
    pub fragment_path: String,
    /// `ControlGroup`: the unit's absolute cgroup path, or empty when the unit has none.
    pub control_group: String,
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
/// The answer is one `Key=Value` line per property. A property the answer does not carry
/// stays empty, and an answer without a `LoadState` line is not an answer at all: it
/// established nothing about the unit, so the request is `internal` — never
/// `unit-unresolvable`, which is a statement about the unit rather than about this build.
///
/// # Errors
///
/// [`LimitsRefusal::Internal`] when no `LoadState` line was printed.
pub fn parse_show(text: &[u8]) -> Result<Resolution, LimitsRefusal> {
    let mut resolution = Resolution::default();
    let mut saw_load_state = false;
    for line in text.split(|byte| *byte == b'\n') {
        let Some((key, value)) = property(line) else {
            continue;
        };
        match key {
            b"LoadState" => {
                resolution.load_state = value;
                saw_load_state = true;
            }
            b"FragmentPath" => resolution.fragment_path = value,
            b"ControlGroup" => resolution.control_group = value,
            _ => {}
        }
    }
    if !saw_load_state {
        return Err(LimitsRefusal::Internal);
    }
    Ok(resolution)
}

/// One `Key=Value` line, split at the first `=`.
fn property(line: &[u8]) -> Option<(&[u8], String)> {
    let index = line.iter().position(|byte| *byte == b'=')?;
    let value = String::from_utf8_lossy(&line[index + 1..]).into_owned();
    Some((&line[..index], value))
}

/// Decide whether one systemd answer names an authored, loaded unit.
///
/// The chain fails closed, one refusal per broken link (DESIGN-GUIDE.md §"Observer host
/// facts"): `not-found` is `unit-unresolvable` (systemd does not know the name), any other
/// state than `loaded` and a fragment that is not an absolute unit file below one of the
/// authored roots are `unit-not-loaded` (a transient, masked or foreign unit looks live but
/// proves nothing), an empty `ControlGroup` is `unit-not-running` (systemd knows the unit and
/// it is not running, so it has no cgroup *now* — the state of most units on a healthy host,
/// not an error about a path), and a non-empty `ControlGroup` without a leading `/` is
/// `cgroup-path-not-absolute`, which keeps that literal meaning.
///
/// # Errors
///
/// [`LimitsRefusal::UnitUnresolvable`], [`LimitsRefusal::UnitNotLoaded`],
/// [`LimitsRefusal::UnitNotRunning`] or [`LimitsRefusal::CgroupPathNotAbsolute`] for a chain
/// that cannot be established.
pub fn resolve(
    resolution: &Resolution,
    authored_roots: &[PathBuf],
) -> Result<ResolvedUnit, LimitsRefusal> {
    if resolution.load_state == NOT_FOUND {
        return Err(LimitsRefusal::UnitUnresolvable);
    }
    if resolution.load_state != LOADED {
        return Err(LimitsRefusal::UnitNotLoaded);
    }
    let fragment = Path::new(&resolution.fragment_path);
    if resolution.fragment_path.is_empty()
        || !fragment.is_absolute()
        || !authored_roots.iter().any(|root| fragment.starts_with(root))
    {
        return Err(LimitsRefusal::UnitNotLoaded);
    }
    if resolution.control_group.is_empty() {
        return Err(LimitsRefusal::UnitNotRunning);
    }
    if !resolution.control_group.starts_with('/') {
        return Err(LimitsRefusal::CgroupPathNotAbsolute);
    }
    Ok(ResolvedUnit {
        control_group: resolution.control_group.clone(),
    })
}

/// The production resolver: one bounded `systemctl show` per `show` call. How many `show`
/// calls one `resource-limits` request costs is the backend's per-tick cache, not this type's
/// contract.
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
    if !answer.success && resolution.load_state != NOT_FOUND {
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
        assert_eq!(resolution.load_state, "not-found");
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
        assert_eq!(resolution.control_group, "/system.slice/foo.service");
    }

    #[test]
    fn the_three_properties_are_read_in_any_order() {
        let resolution = parse_show(
            b"ControlGroup=/system.slice/foo.service\n\
              FragmentPath=/usr/lib/systemd/system/foo.service\nLoadState=loaded\n",
        )
        .expect("a complete answer");
        assert_eq!(resolution.load_state, "loaded");
        assert_eq!(
            resolution.fragment_path,
            "/usr/lib/systemd/system/foo.service"
        );
        assert_eq!(resolution.control_group, "/system.slice/foo.service");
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
        assert_eq!(resolution.load_state, "loaded");
        assert_eq!(resolution.control_group, "/system.slice/foo.service");
        assert_eq!(resolution.fragment_path, "");
    }
}
