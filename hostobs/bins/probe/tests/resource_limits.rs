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
fn a_transient_unit_without_a_fragment_path_is_not_loaded() {
    // `systemd-run --slice`: loaded, live, and outside every authored fragment root.
    let resolution = loaded("", "/foo.slice");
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
