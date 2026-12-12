//! `resource-limits/1`'s systemd chain, driven through the resolver seam: the answers are
//! canned, so these tests name the refusal each chain produces and never run `systemctl`.
//! The fact set a resolved unit produces is driven through the backend in
//! `bins/probe/tests/resource_limits_cache.rs`.

use std::path::PathBuf;

use hostobs_probe::systemd::{resolve, Resolution};
use hostobs_serve::resource_limits::LimitsRefusal;

fn authored_roots() -> Vec<PathBuf> {
    vec![
        PathBuf::from("/etc/systemd/system"),
        PathBuf::from("/usr/lib/systemd/system"),
    ]
}

fn loaded(fragment: &str, control_group: &str) -> Resolution {
    Resolution {
        load_state: String::from("loaded"),
        fragment_path: String::from(fragment),
        control_group: String::from(control_group),
    }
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
    resolution.load_state = String::from("not-found");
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
    resolution.load_state = String::from("masked");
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

