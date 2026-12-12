//! `resource-limits/1`'s systemd half, driven through the resolver seam: the answers are
//! canned, so these tests name the refusal each chain produces and never run `systemctl`.

use std::path::PathBuf;

use hostobs_kernel::fs::MemFs;
use hostobs_probe::live::{limits_facts, HostFacts};
use hostobs_probe::systemd::{resolve, Resolution, UnitResolver};
use hostobs_serve::resource_limits::{Fact, LimitsRefusal};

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

struct CannedResolver {
    answer: Result<Resolution, LimitsRefusal>,
}

impl UnitResolver for CannedResolver {
    fn show(&self, _unit: &str) -> Result<Resolution, LimitsRefusal> {
        self.answer.clone()
    }
}

fn host(answer: Result<Resolution, LimitsRefusal>, fs: MemFs) -> HostFacts {
    HostFacts {
        resolver: Box::new(CannedResolver { answer }),
        fs: Box::new(fs),
        authored_fragment_roots: authored_roots(),
    }
}

/// The cgroup mount systemd's absolute `ControlGroup` paths are relative to.
const CGROUP_MOUNT: &str = "/sys/fs/cgroup";

fn add_slice(fs: &mut MemFs, path: &str, memory: &str, quota: &str, inode: u64) {
    fs.directory(format!("{CGROUP_MOUNT}{path}"), inode);
    fs.file(
        format!("{CGROUP_MOUNT}{path}/memory.current"),
        memory,
        inode,
    );
    fs.file(
        format!("{CGROUP_MOUNT}{path}/memory.max"),
        "max\n",
        inode + 1,
    );
    fs.file(format!("{CGROUP_MOUNT}{path}/cpu.max"), quota, inode + 2);
    fs.file(
        format!("{CGROUP_MOUNT}{path}/cpu.pressure"),
        "some avg10=1.00 avg60=0.50 avg300=0.25 total=1\n\
         full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
        inode + 3,
    );
}

#[test]
fn an_authored_unit_answers_with_its_cgroup_and_each_enclosing_slice() {
    let mut fs = MemFs::new();
    add_slice(&mut fs, "/system.slice", "4096\n", "20000 100000\n", 10);
    add_slice(&mut fs, "", "8192\n", "max 100000\n", 20);
    let answer = Ok(loaded(
        "/usr/lib/systemd/system/foo.service",
        "/system.slice/foo.service",
    ));
    let facts = limits_facts(&host(answer, fs), "foo.service").expect("an authored unit");
    assert_eq!(facts.unit, "foo.service");
    assert_eq!(facts.control_group, "/system.slice/foo.service");
    let units: Vec<&str> = facts.slices.iter().map(|row| row.unit.as_str()).collect();
    assert_eq!(units, vec!["system.slice", "-.slice"]);
    assert_eq!(facts.slices[0].control_group, "/system.slice");
    assert_eq!(facts.slices[0].memory.current, Fact::u64(4096));
    assert_eq!(facts.slices[0].memory.max, Fact::max());
    assert_eq!(facts.slices[0].cpu.max.quota, Fact::u64(20_000));
    assert_eq!(facts.slices[0].psi.cpu.some.avg10, Fact::f64(1.0));
    assert_eq!(facts.slices[1].control_group, "/");
    assert_eq!(facts.slices[1].memory.current, Fact::u64(8192));
    assert_eq!(facts.slices[1].cpu.max.quota, Fact::max());
}

#[test]
fn a_relative_control_group_is_refused_before_any_slice_is_read() {
    let answer = Ok(loaded(
        "/usr/lib/systemd/system/foo.service",
        "system.slice/foo.service",
    ));
    let error = limits_facts(&host(answer, MemFs::new()), "foo.service")
        .expect_err("a relative control group is not a cgroup");
    assert_eq!(error, LimitsRefusal::CgroupPathNotAbsolute);
}

#[test]
fn a_resolver_that_systemd_cannot_answer_with_refuses_the_request() {
    let error = limits_facts(
        &host(Err(LimitsRefusal::UnitUnresolvable), MemFs::new()),
        "foo.service",
    )
    .expect_err("no resolution");
    assert_eq!(error, LimitsRefusal::UnitUnresolvable);
}
