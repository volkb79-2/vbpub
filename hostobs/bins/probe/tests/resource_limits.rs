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
fn an_empty_fragment_is_unresolvable_whatever_load_state_says() {
    // The HOB-134 mutant: reading `LoadState` first. systemd reports a synthesised
    // `.slice` as `loaded` with an empty `FragmentPath`, so the old order answered
    // `unit-not-loaded` ("there is such a unit, but not mine") for a name that exists
    // nowhere. Both states must answer the same, and the cgroup must not rescue either.
    for load_state in ["loaded", "not-found"] {
        for control_group in ["/foo.slice", "/system.slice/foo.slice"] {
            let mut resolution = loaded("", control_group);
            resolution.load_state = Some(String::from(load_state));
            assert_eq!(
                resolve(&resolution, &authored_roots()),
                Err(LimitsRefusal::UnitUnresolvable),
                "{load_state} {control_group}"
            );
        }
    }
    // The same answer with the state masked: the fragment, not the state, decides.
    let mut resolution = loaded("", "");
    resolution.load_state = Some(String::from("masked"));
    assert_eq!(
        resolve(&resolution, &authored_roots()),
        Err(LimitsRefusal::UnitUnresolvable)
    );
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
