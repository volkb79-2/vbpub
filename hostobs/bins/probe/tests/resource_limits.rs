//! `resource-limits/1`'s systemd chain, driven through the resolver seam: the answers are
//! canned, so these tests name the refusal each chain produces and never run `systemctl`.
//! The fact set a resolved unit produces is driven through the worker in
//! `bins/probe/src/hostfacts.rs`'s unit tests.

use std::path::PathBuf;

use hostobs_probe::systemd::{resolve, Resolution};
use hostobs_serve::resource_limits::LimitsRefusal;

fn authored_roots() -> Vec<PathBuf> {
    vec![
        PathBuf::from("/etc/systemd/system"),
        PathBuf::from("/usr/lib/systemd/system"),
    ]
}

fn answer(
    load_state: Option<&str>,
    fragment_path: Option<&str>,
    control_group: Option<&str>,
) -> Resolution {
    Resolution {
        load_state: load_state.map(str::to_owned),
        fragment_path: fragment_path.map(str::to_owned),
        control_group: control_group.map(str::to_owned),
    }
}

fn loaded(fragment: &str, control_group: &str) -> Resolution {
    answer(Some("loaded"), Some(fragment), Some(control_group))
}

#[test]
fn an_authored_unit_below_a_configured_root_resolves_to_its_cgroup() {
    let resolution = loaded(
        "/usr/lib/systemd/system/foo.service",
        "/system.slice/foo.service",
    );
    let unit = resolve(&resolution, &authored_roots()).expect("an authored loaded unit");
    assert_eq!(unit.control_group, "/system.slice/foo.service");
}

#[test]
fn a_unit_systemd_does_not_know_is_unresolvable() {
    let mut resolution = loaded("", "");
    resolution.load_state = Some(String::from("not-found"));
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitUnresolvable)
    );
}

#[test]
fn a_not_found_unit_with_a_fragment_is_unresolvable() {
    // Rule 2's witness. The report argued the branch was equivalent to deleting it, on the
    // premise that systemd never prints `LoadState=not-found` with a non-empty `FragmentPath`.
    // The premise is false: a unit-file symlink that points at nothing (a dangling
    // `/etc/systemd/system/*.service` link) is exactly that shape, and so is a fragment this
    // host cannot read. With the branch present the answer is `unit-unresolvable` ("systemd
    // does not know the name"); with it deleted, a non-empty fragment plus a state other
    // than `loaded` reaches rule 3 and answers `unit-not-loaded`, so this test fails.
    let resolution = answer(
        Some("not-found"),
        Some("/etc/systemd/system/hob-p3fix-dangling.service"),
        Some(""),
    );
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitUnresolvable)
    );
}

#[test]
fn a_masked_unit_is_not_loaded() {
    let mut resolution = loaded(
        "/usr/lib/systemd/system/foo.service",
        "/system.slice/foo.service",
    );
    resolution.load_state = Some(String::from("masked"));
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitNotLoaded)
    );
}

#[test]
fn an_empty_fragment_is_decided_by_the_reported_control_group() {
    // HOB-134's rule 1, split where systemd itself separates the two shapes (P-3 review
    // item 2). A synthesised unit is `loaded` with an empty `FragmentPath`, so `LoadState`
    // never decides this rule; the reported `ControlGroup` does. Nothing carries it: a
    // name systemd printed a load state for but that has no cgroup and no definition
    // refers to nothing the probe can read (`unit-unresolvable`). A cgroup is systemd
    // saying the unit exists and is running, so "systemd does not resolve the named unit"
    // would be false for it (`unit-not-loaded` is the true sentence). Neither field may
    // rescue the other, whichever load state was printed.
    for load_state in ["loaded", "not-found"] {
        let mut ghost = loaded("", "");
        ghost.load_state = Some(String::from(load_state));
        assert_eq!(
            resolve(&ghost, &authored_roots()),
            Err(LimitsRefusal::UnitUnresolvable),
            "no cgroup, {load_state}"
        );
        let mut running = loaded("", "/system.slice");
        running.load_state = Some(String::from(load_state));
        assert_eq!(
            resolve(&running, &authored_roots()),
            Err(LimitsRefusal::UnitNotLoaded),
            "a reported cgroup, {load_state}"
        );
    }
    // The same answer with the state masked: the fragment, not the state, decides.
    let mut resolution = loaded("", "");
    resolution.load_state = Some(String::from("masked"));
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitUnresolvable)
    );
    // A `ControlGroup` the answer did not carry established nothing about whether the unit
    // runs, so the empty-fragment branch cannot answer a unit verdict for it: `internal`,
    // the same rule the other two properties follow when omitted.
    assert_eq!(
        resolve(&answer(Some("loaded"), Some(""), None), &authored_roots()),
        Err(LimitsRefusal::Internal)
    );
}

#[test]
fn a_running_synthesised_slice_is_not_loaded_not_unresolvable() {
    // Measured on v1001 and r1002 (`evidence/p3fix-native-20261213`): `system.slice`,
    // `init.scope` and `user-1003.slice` are `loaded`, have an explicitly empty
    // `FragmentPath` and report an absolute `ControlGroup`. Before this split the probe
    // answered `unit-unresolvable` for them, whose frozen message ("systemd does not
    // resolve the named unit") is false for that input: systemd resolved the unit and
    // reported its cgroup. "there is such a unit, but not from an authored fragment root"
    // is the sentence that is true.
    for cgroup in [
        "/system.slice",
        "/init.scope",
        "/user.slice/user-1003.slice",
    ] {
        let resolution = loaded("", cgroup);
        assert_eq!(
            resolve(&resolution, &authored_roots()),
            Err(LimitsRefusal::UnitNotLoaded),
            "{cgroup}"
        );
    }
}

#[test]
fn a_synthesised_inactive_slice_is_unresolvable_not_not_loaded() {
    // The measured shape (HOB-134, byte-identical on v1001 and r1002): asking systemd about
    // a `.slice` name that exists in no fragment makes it `loaded` with an empty
    // `FragmentPath`, and an inactive synthesised slice also has an empty `ControlGroup`.
    // The fragment rule is applied first, so both-empty answers `unit-unresolvable` ("no
    // such unit"), never `unit-not-loaded` ("there is such a unit outside your roots") and
    // never `unit-not-running`. The old fixture gave an empty fragment to a *transient*
    // unit, which has a non-empty fragment and so described a shape that does not exist.
    let resolution = loaded("", "");
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitUnresolvable)
    );
}

#[test]
fn a_transient_unit_with_a_fragment_outside_the_root_is_not_loaded() {
    // `systemd-run` writes a transient fragment: non-empty, and outside every authored
    // root, so "there is such a unit, but not mine" is the right sentence.
    let resolution = loaded("/run/systemd/transient/foo.slice", "/foo.slice");
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitNotLoaded)
    );
}

#[test]
fn a_fragment_below_an_unauthored_root_is_not_loaded() {
    let resolution = loaded("/home/someone/foo.slice", "/foo.slice");
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitNotLoaded)
    );
}

#[test]
fn a_fragment_that_is_not_absolute_is_not_loaded() {
    let resolution = loaded(
        "usr/lib/systemd/system/foo.service",
        "/system.slice/foo.service",
    );
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitNotLoaded)
    );
}

#[test]
fn a_loaded_unit_with_no_control_group_is_not_running() {
    // A loaded, inactive unit (`ControlGroup=`): the commonest healthy host state.
    let resolution = loaded("/usr/lib/systemd/system/foo.service", "");
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitNotRunning)
    );
}

#[test]
fn a_relative_control_group_is_not_absolute() {
    let resolution = loaded(
        "/usr/lib/systemd/system/foo.service",
        "system.slice/foo.service",
    );
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::CgroupPathNotAbsolute)
    );
}

#[test]
fn an_omitted_property_is_internal_not_a_unit_verdict() {
    // Kills folding "not carried" into "empty": an omitted FragmentPath is not a foreign
    // unit (`unit-not-loaded`) and an omitted ControlGroup is not a stopped unit
    // (`unit-not-running`); the answer established nothing about that link.
    assert_eq!(
        resolve(
            &answer(Some("loaded"), None, Some("/system.slice/foo.service")),
            &authored_roots()
        ),
        Err(LimitsRefusal::Internal)
    );
    assert_eq!(
        resolve(
            &answer(
                Some("loaded"),
                Some("/usr/lib/systemd/system/foo.service"),
                None
            ),
            &authored_roots()
        ),
        Err(LimitsRefusal::Internal)
    );
    assert_eq!(
        resolve(
            &answer(
                None,
                Some("/usr/lib/systemd/system/foo.service"),
                Some("/system.slice/foo.service")
            ),
            &authored_roots()
        ),
        Err(LimitsRefusal::Internal)
    );
}

#[test]
fn an_unnormalised_fragment_path_is_not_loaded_before_any_root_comparison() {
    // Kills comparing an unnormalised path with an authored root: every string below starts
    // with `/usr/lib/systemd/system` and the first one still escapes it.
    for fragment in [
        "/usr/lib/systemd/system/../system/foo.service",
        "/usr/lib/systemd/./system/foo.service",
        "/usr/lib/systemd//system/foo.service",
        "/usr/lib/systemd/system/",
    ] {
        let resolution = loaded(fragment, "/system.slice/foo.service");
        assert_eq!(
            resolve(&resolution, &authored_roots()),
            Err(LimitsRefusal::UnitNotLoaded),
            "{fragment}"
        );
    }
}

#[test]
fn an_authored_root_itself_is_not_a_unit_file_below_it() {
    // Kills a membership check that accepts the root as its own member: the directory is not
    // the unit file systemd loaded.
    let resolution = loaded("/usr/lib/systemd/system", "/system.slice/foo.service");
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitNotLoaded)
    );
}

#[test]
fn a_prefix_sibling_of_an_authored_root_is_not_below_it() {
    // Kills a string-prefix comparison: `/usr/lib/systemd/systemfoo` shares the bytes but not
    // the components.
    let resolution = loaded(
        "/usr/lib/systemd/systemfoo/foo.service",
        "/system.slice/foo.service",
    );
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitNotLoaded)
    );
}

#[test]
fn an_absolute_but_unnormalised_control_group_is_refused_before_any_read() {
    // Kills handing the kernel a path it would resolve differently (`..`, `.`, `//`, trailing
    // `/`): each is absolute, each is refused with the literal `cgroup-path-not-normalised`.
    for control_group in [
        "/system.slice//foo.service",
        "/system.slice/./foo.service",
        "/system.slice/../foo.service",
        "/system.slice/foo.service/",
    ] {
        let resolution = loaded("/usr/lib/systemd/system/foo.service", control_group);
        assert_eq!(
            resolve(&resolution, &authored_roots()),
            Err(LimitsRefusal::CgroupPathNotNormalised),
            "{control_group}"
        );
    }
    let root = loaded("/usr/lib/systemd/system/foo.service", "/");
    assert_eq!(
        resolve(&root, &authored_roots())
            .expect("the root cgroup is normal")
            .control_group,
        "/"
    );
}
