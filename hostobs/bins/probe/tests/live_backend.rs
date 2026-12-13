use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{sync_channel, Receiver, SyncSender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use hostobs_kernel::clock::{ManualClock, Timeline};
use hostobs_kernel::fs::{MemFs, RealFs};
use hostobs_kernel::identity::cgroup_identity;
use hostobs_kernel::procfs::Roots;
use hostobs_model::quality::Quality;
use hostobs_probe::hostfacts::{FactsConfig, HostFacts, HostFactsHandle, HostFactsWorker};
use hostobs_probe::live::ProbeBackend;
use hostobs_probe::sampler::{Published, Sampler, SamplerConfig, Tick};
use hostobs_probe::systemd::{Resolution, UnitResolver};
use hostobs_proto::dict::Entry;
use hostobs_proto::envelope::{check_end, check_rep};
use hostobs_proto::event::{decode_event_frame, EventPayload};
use hostobs_proto::frame::{decode_block, Block, FrameType};
use hostobs_serve::backend::{
    AnnotateArgs, AnnotateCtxKey, AnnotateKind, AnnotateOutcome, AnnotateRefusal, Backend,
    BackendError, Caps, EventsArgs, Identity, SpansArgs,
};
use hostobs_serve::conn::{CgroupKey as PeerCgroupKey, Peer};
use hostobs_serve::hub::ConnId;
use hostobs_serve::limits::Level;
use hostobs_serve::resource_limits::{Fact, LimitsArgs, LimitsFacts, LimitsRefusal};
use hostobs_serve::selection::{Sel, Selection};
use hostobs_serve::server::{Accept, Server, ServerLimits};
use hostobs_store::annotate::Annotator;
use hostobs_store::events::MAX_OPEN_SPANS_PER_ISSUER;
use hostobs_store::fsio::testdir::TempDir;
use hostobs_store::segment::scan_bytes;
use hostobs_store::store::{Store, StoreConfig, StoreDirs};
use hostobs_store::tmpfs::MountTable;

const WALL: i64 = 1_700_000_000_000_000_000;
const ID_BOOT: &str = "00112233-4455-6677-8899-aabbccddeeff";
const ID_EPOCH: u64 = 42;
const HELLO: &str = r#"{"client":"t","proto":{"major":1,"minor":2}}"#;

fn fixture_store(temp: &TempDir) -> Store {
    fixture_store_with_ring(temp, 4 << 20)
}

fn fixture_store_with_ring(temp: &TempDir, ring_bytes: u64) -> Store {
    let mut config = StoreConfig::plan_v4(temp.path(), ID_EPOCH, 1).expect("store config");
    config.events_ring_bytes = ring_bytes;
    let mounts = MountTable::parse("tmpfs / tmpfs rw 0 0\n").expect("injected tmpfs mount");
    Store::open_with_mounts(config, Some(mounts)).expect("open fixture store")
}

fn fixture_annotator() -> Annotator {
    Annotator::new(50, 64).expect("deployed annotation limits")
}

fn host_facts() -> HostFactsHandle {
    // This file never asks a host fact; a `resource-limits` request here would be refused
    // `internal` rather than answered from a fixture that is not a host.
    HostFactsHandle::refusing()
}

fn identity() -> Identity {
    Identity {
        server: "hostobs-probe".into(),
        boot_id: ID_BOOT.into(),
        epoch: ID_EPOCH,
        features: Vec::new(),
    }
}

fn fixture_base() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../crates/kernel/tests/fixtures")
}

fn fixture_sampler() -> (Sampler<RealFs, ManualClock>, Arc<Published>) {
    let base = fixture_base();
    let started = 1_000_000;
    let cfg = SamplerConfig {
        boot_id: [7; 16],
        epoch: 11,
        tick_ms: 1_000,
        cgroup_root: base.join("cgroupfs"),
        max_rows: 16,
    };
    let roots = Roots {
        proc: base.join("proc"),
        sys: base.join("sys"),
        cgroup: base.join("cgroupfs"),
    };
    let sampler = Sampler::new(
        RealFs::new(),
        roots,
        ManualClock::new(Timeline::new([7; 16], 11), started, WALL),
        cfg,
        64,
    )
    .expect("the compiled metric baseline is valid");
    (sampler, Arc::new(Published::new(started, WALL)))
}

fn first_tick() -> (Sampler<RealFs, ManualClock>, Arc<Published>, Arc<Tick>) {
    let (mut sampler, published) = fixture_sampler();
    let tick = Arc::new(sampler.tick());
    published.store(Arc::clone(&tick));
    (sampler, published, tick)
}

fn server(
    published: Arc<Published>,
    max_rows: u32,
    temp: &TempDir,
) -> (Server<ProbeBackend>, ConnId) {
    let mut limits = ServerLimits::new();
    limits.probe.max_rows = max_rows;
    let mut server = Server::new(
        limits,
        ProbeBackend::new(
            identity(),
            published,
            fixture_store(temp),
            fixture_annotator(),
            host_facts(),
            Caps::NONE,
            || 0,
        ),
    );
    let now = 1_003_000_000;
    let id = match server.accept(
        Level::Observe,
        Some(Peer {
            uid: 1000,
            pid: Some(7),
            comm: None,
            cgroup: None,
        }),
        now,
    ) {
        Accept::Accepted(id) => id,
        Accept::Refused => panic!("observe connection refused"),
    };
    (server, id)
}

fn server_with_ring(
    published: Arc<Published>,
    max_rows: u32,
    temp: &TempDir,
    ring_bytes: u64,
) -> (Server<ProbeBackend>, ConnId) {
    let mut limits = ServerLimits::new();
    limits.probe.max_rows = max_rows;
    let mut server = Server::new(
        limits,
        ProbeBackend::new(
            identity(),
            published,
            fixture_store_with_ring(temp, ring_bytes),
            fixture_annotator(),
            host_facts(),
            Caps::NONE,
            || 0,
        ),
    );
    let now = 1_003_000_000;
    let id = match server.accept(
        Level::Observe,
        Some(Peer {
            uid: 1000,
            pid: Some(7),
            comm: None,
            cgroup: None,
        }),
        now,
    ) {
        Accept::Accepted(id) => id,
        Accept::Refused => panic!("observe connection refused"),
    };
    (server, id)
}

fn request(corr: u32, verb: &str, args: &str) -> Vec<u8> {
    let json = format!(r#"{{"verb":"{verb}","args":{args}}}"#);
    let len = u32::try_from(12usize + json.len()).expect("small request");
    let mut out = Vec::with_capacity(len as usize);
    out.extend_from_slice(&len.to_le_bytes());
    out.extend_from_slice(&[FrameType::Req.code(), 0, 0, 0]);
    out.extend_from_slice(&corr.to_le_bytes());
    out.extend_from_slice(json.as_bytes());
    out
}

fn prefix() -> [u8; 8] {
    [b'H', b'O', b'B', 1, 1, 0, 2, 0]
}

fn selection(entities: Vec<Sel>, metrics: &[&str]) -> String {
    format!(r#"{{"selection":{}}}"#, selection_value(entities, metrics))
}

fn selection_value(entities: Vec<Sel>, metrics: &[&str]) -> String {
    let entities: Vec<String> = entities
        .into_iter()
        .map(|entity| match entity {
            Sel::All => r#"{"all":true}"#.to_string(),
            Sel::Inc(inc) => format!(r#"{{"inc":{inc}}}"#),
            Sel::CgroupId { dev, inode } => {
                format!(r#"{{"cgroup_id":{{"dev":{dev},"inode":{inode}}}}}"#)
            }
            Sel::Path(path) => format!(r#"{{"path":{}}}"#, json_string(&path)),
            Sel::Prefix(prefix) => {
                format!(r#"{{"prefix":{}}}"#, json_string(&prefix))
            }
        })
        .collect();
    let metrics: Vec<String> = metrics.iter().map(|name| json_string(name)).collect();
    format!(
        r#"{{"entities":[{}],"metrics":[{}]}}"#,
        entities.join(","),
        metrics.join(",")
    )
}

fn json_string(text: &str) -> String {
    format!("\"{}\"", text.replace('\\', "\\\\").replace('"', "\\\""))
}

#[derive(Debug)]
struct Frame {
    kind: FrameType,
    corr: u32,
    bytes: Vec<u8>,
}

fn drain(server: &mut Server<ProbeBackend>, id: ConnId, now: u64) -> Vec<u8> {
    let mut out = Vec::new();
    while let Some([head, tail]) = server.output(id, now) {
        let mut bytes = head.to_vec();
        bytes.extend_from_slice(tail);
        out.extend_from_slice(&bytes);
        server.wrote(id, bytes.len(), now);
    }
    out
}

fn frames(bytes: &[u8]) -> Vec<Frame> {
    let bytes = bytes.strip_prefix(prefix().as_slice()).unwrap_or(bytes);
    let mut out = Vec::new();
    let mut rest = bytes;
    while rest.len() >= 12 {
        let len = usize::try_from(u32::from_le_bytes(
            rest[..4].try_into().expect("four-byte frame length"),
        ))
        .expect("frame length fits usize");
        let kind = FrameType::from_code(rest[4]).expect("known frame type");
        let corr = u32::from_le_bytes(rest[8..12].try_into().expect("four-byte corr"));
        out.push(Frame {
            kind,
            corr,
            bytes: rest[..len].to_vec(),
        });
        rest = &rest[len..];
    }
    out
}

fn send(server: &mut Server<ProbeBackend>, id: ConnId, now: u64, input: &[u8]) -> Vec<Frame> {
    server.on_bytes(id, input, now);
    frames(&drain(server, id, now))
}

fn hello_frame(server: &mut Server<ProbeBackend>, id: ConnId, now: u64) -> Frame {
    let mut input = prefix().to_vec();
    input.extend_from_slice(&request(1, "hello", HELLO));
    let mut frames = send(server, id, now, &input);
    assert_eq!(frames.len(), 1);
    frames.remove(0)
}

fn body(frame: &Frame) -> String {
    String::from_utf8_lossy(&frame.bytes[12..]).into_owned()
}

fn verbs(payload: &str) -> Vec<String> {
    let marker = "\"verbs\":[";
    let start = payload.find(marker).expect("verbs") + marker.len();
    let end = payload[start..].find(']').expect("verbs end") + start;
    payload[start..end]
        .split(',')
        .map(|name| name.trim_matches('"').to_string())
        .collect()
}

fn event_names(body: &str) -> Vec<String> {
    body.split("\"name\":\"")
        .skip(1)
        .map(|tail| tail.split('\"').next().expect("item name").to_string())
        .collect()
}

fn page_cursor(body: &str) -> Option<String> {
    let marker = "\"next\":\"";
    let start = body.find(marker)? + marker.len();
    let end = body[start..].find('\"')? + start;
    Some(body[start..end].to_string())
}

fn events_args(names: &[&str], cursor: Option<&str>) -> String {
    let names = names
        .iter()
        .map(|name| json_string(name))
        .collect::<Vec<_>>()
        .join(",");
    let cursor = cursor.map(json_string).unwrap_or_else(|| "null".into());
    format!(
        r#"{{"from_real_ns":1699999999000000000,"to_real_ns":1700001000000000000,"names":[{names}],"limit":1,"cursor":{cursor}}}"#
    )
}

fn spans_args(names: &[&str], ctx: &str, limit: u32, cursor: Option<&str>) -> String {
    let names = names
        .iter()
        .map(|name| json_string(name))
        .collect::<Vec<_>>()
        .join(",");
    let cursor = cursor.map(json_string).unwrap_or_else(|| "null".into());
    format!(
        r#"{{"from_real_ns":1699999999000000000,"to_real_ns":1700001000000000000,"names":[{names}],"ctx":{ctx},"limit":{limit},"cursor":{cursor}}}"#
    )
}

fn append_annotate(
    server: &mut Server<ProbeBackend>,
    id: ConnId,
    now: u64,
    corr: u32,
    spec: (&str, &str, &str, &str, &str),
) -> String {
    let (kind, name, key, run, attrs) = spec;
    let outcome = if kind == "end" { r#""ok""# } else { "null" };
    let args = format!(
        r#"{{"kind":"{kind}","name":{},"key":{},"ctx":{{"run":{}}},"outcome":{outcome},"code":null,"attrs":{attrs}}}"#,
        json_string(name),
        json_string(key),
        json_string(run),
    );
    let frames = send(server, id, now, &request(corr, "annotate", &args));
    assert_eq!(frames.len(), 1);
    body(&frames[0])
}

fn span_id(reply: &str) -> u64 {
    let marker = "\"span\":";
    let start = reply
        .find(marker)
        .unwrap_or_else(|| panic!("span field missing from reply: {reply}"))
        + marker.len();
    let end = reply[start..]
        .find(|character: char| !character.is_ascii_digit())
        .map_or(reply.len(), |offset| start + offset);
    reply[start..end].parse().expect("span id")
}

fn append_point(server: &mut Server<ProbeBackend>, id: ConnId, now: u64, corr: u32, name: &str) {
    let args = format!(
        r#"{{"kind":"point","name":{},"key":null,"ctx":{{}},"outcome":null,"code":null,"attrs":{{}}}}"#,
        json_string(name)
    );
    let frames = send(server, id, now, &request(corr, "annotate", &args));
    assert_eq!(frames.len(), 1);
    assert!(
        body(&frames[0]).contains(r#""ok":true"#),
        "{}",
        body(&frames[0])
    );
}

fn current(
    server: &mut Server<ProbeBackend>,
    id: ConnId,
    now: u64,
    corr: u32,
    args: String,
) -> (Block, String) {
    let frames = send(server, id, now, &request(corr, "current", &args));
    assert_eq!(frames.len(), 3, "REP, one BLOCK, END");
    assert_eq!(frames[0].kind, FrameType::Rep);
    let rep = check_rep(body(&frames[0]).as_bytes(), false).expect("REP");
    assert!(rep.ok, "{}", body(&frames[0]));
    assert_eq!(frames[1].kind, FrameType::Block);
    let block = decode_block(&frames[1].bytes).expect("dictionary-bearing block");
    let end = check_end(body(&frames[2]).as_bytes()).expect("END");
    let reason = end
        .reason
        .map(|range| String::from_utf8_lossy(&body(&frames[2]).as_bytes()[range]).into_owned());
    assert_eq!(reason.as_deref(), Some("complete"));
    (block, body(&frames[0]))
}

fn label(block: &Block, row: usize) -> &str {
    let ent = block.rows[row].ent;
    match block
        .dictionary
        .as_ref()
        .expect("dictionary")
        .lookup(ent)
        .expect("entity")
    {
        Entry::Entity { label, .. } => label,
        _ => panic!("row is not an entity"),
    }
}

fn metric(block: &Block, name: &str, row: usize) -> (u64, u8) {
    let dictionary = block.dictionary.as_ref().expect("dictionary");
    let entry = dictionary
        .entries()
        .iter()
        .position(|entry| matches!(entry, Entry::Metric { name: found, .. } if found == name))
        .expect("registered metric entry");
    let entry = u32::try_from(entry).expect("small dictionary");
    let column = block
        .columns
        .iter()
        .find(|column| column.metric == entry)
        .expect("column");
    (column.values[row], column.quality[row])
}

fn inc(tick: &Tick, wanted: &str) -> u64 {
    tick.data()
        .entries
        .iter()
        .find_map(|entry| match entry {
            Entry::Entity { inc, label } if label == wanted => Some(*inc),
            _ => None,
        })
        .expect("fixture label")
}

fn cgroup_id(wanted: &str) -> Sel {
    let relative = wanted.strip_prefix('/').unwrap_or(wanted);
    let path = fixture_base().join("cgroupfs").join(relative);
    let identity = cgroup_identity(&RealFs::new(), &path).expect("fixture cgroup identity");
    Sel::CgroupId {
        dev: identity.device(),
        inode: identity.inode(),
    }
}

#[test]
fn hello_and_status_carry_identity_and_survive_the_first_tick() {
    let published = Arc::new(Published::new(1_000_000, WALL));
    let temp = TempDir::new("live-backend");
    let (mut server, id) = server(Arc::clone(&published), 16, &temp);
    let hello = hello_frame(&mut server, id, 1_003_000_000);
    let text = body(&hello);
    assert!(text.contains(&format!("\"boot_id\":\"{ID_BOOT}\"")));
    assert!(text.contains(&format!("\"epoch\":{ID_EPOCH}")));

    let _ = server.backend_mut().begin_turn(1_003_000_000);
    let frames = send(&mut server, id, 1_003_000_000, &request(2, "status", "{}"));
    let text = body(&frames[0]);
    assert!(
        text.contains(
            r#""started_real_ns":1700000000000000000,"uptime_ms":1002,"tick":{"seq":0,"last_mono_ns":0,"scan_ms":0}"#
        ),
        "{text}"
    );

    let (_, _, tick) = first_tick();
    published.store(tick);
    assert!(server.backend_mut().begin_turn(1_004_000_000));
    let frames = send(&mut server, id, 1_004_000_000, &request(3, "status", "{}"));
    let text = body(&frames[0]);
    assert!(
        text.contains(r#""uptime_ms":1003,"tick":{"seq":1,"last_mono_ns":1000000,"scan_ms":0}"#),
        "{text}"
    );
}

#[test]
fn the_live_backend_advertises_and_answers_no_query_verb_it_has_no_source_for() {
    // HOB-135's witness on the production backend: the store's plan has history tiers and
    // the probe has no reader over them, so `hello.verbs` lists neither history verb and no
    // process verb, and a lawful request for one answers `unknown-verb` (permanently absent),
    // never the temporary `budget` refusal a client would retry with backoff.
    let published = Arc::new(Published::new(1_000_000, WALL));
    let temp = TempDir::new("live-backend");
    let (mut server, id) = server(Arc::clone(&published), 16, &temp);
    assert_eq!(server.backend().caps(), Caps::NONE);
    let hello = hello_frame(&mut server, id, 1_003_000_000);
    let text = body(&hello);
    assert_eq!(
        verbs(&text),
        [
            "hello",
            "status",
            "current",
            "subscribe",
            "unsubscribe",
            "events",
            "spans",
        ]
    );
    assert!(!text.contains("\"snapshot_at\""), "{text}");
    assert!(!text.contains("\"series_batch\""), "{text}");
    assert!(!text.contains("\"procs\""), "{text}");

    let snapshot = format!(
        r#"{{"selection":{},"real_ns":0,"tier":"auto","provenance":false}}"#,
        selection_value(vec![Sel::All], &["cpu.usage_usec"])
    );
    let series = format!(
        concat!(
            r#"{{"selection":{},"from_real_ns":0,"to_real_ns":1,"step_ms":0,"#,
            r#""aggs":["last"],"cursor":null,"max_blocks":1}}"#
        ),
        selection_value(vec![Sel::All], &["cpu.usage_usec"])
    );
    let procs = String::from(
        r#"{"subject":{"inc":1},"descendants":false,"fields":["comm"],"limit":1,"cursor":null}"#,
    );
    let lawful = [
        ("snapshot_at", snapshot),
        ("series_batch", series),
        ("procs", procs),
    ];
    for (corr, (verb, args)) in (2_u32..).zip(lawful) {
        let frames = send(&mut server, id, 1_003_000_000, &request(corr, verb, &args));
        assert_eq!(frames.len(), 1, "{verb}: one reply");
        let text = body(&frames[0]);
        assert!(
            text.contains("\"code\":\"unknown-verb\""),
            "{verb} must be unavailable, not answered: {text}"
        );
        assert!(
            !text.contains("\"code\":\"budget\""),
            "{verb} must not report a temporary pool budget: {text}"
        );
        assert!(
            text.starts_with("{\"ok\":false"),
            "{verb} must be a refusal, not an answer: {text}"
        );
    }
}

#[test]
fn current_all_path_prefix_and_inc_decode_fixture_values() {
    let (_, published, tick) = first_tick();
    let temp = TempDir::new("live-backend");
    let (mut server, id) = server(Arc::clone(&published), 16, &temp);
    hello_frame(&mut server, id, 1_003_000_000);
    let _ = server.backend_mut().begin_turn(1_003_000_000);

    let (all, _) = current(
        &mut server,
        id,
        1_003_000_000,
        2,
        selection(
            vec![Sel::All],
            &[
                "cpu.usage_usec",
                "mem.current",
                "psi.cpu.some.total",
                "limit.cpu.max.quota",
                "limit.cpu.max.period",
            ],
        ),
    );
    assert_eq!(all.header.seq, 1);
    assert_eq!(label(&all, 0), "/");
    assert_eq!(
        metric(&all, "cpu.usage_usec", 0),
        (10_000_000, Quality::Ok.code())
    );
    assert_eq!(
        metric(&all, "mem.current", 3),
        (0, Quality::Absent.code()),
        "a cgroup without the file is absent, never a measured zero"
    );
    assert_eq!(
        metric(&all, "psi.cpu.some.total", 0),
        (5000, Quality::Ok.code()),
        "the configured root publishes its own PSI, not host-wide PSI"
    );
    assert_eq!(
        metric(&all, "limit.cpu.max.quota", 0),
        (0, Quality::Unsupported.code()),
        "cpu.max max has no measured quota"
    );
    assert_eq!(
        metric(&all, "limit.cpu.max.period", 0),
        (100_000, Quality::Ok.code())
    );

    let system = "/system.slice";
    let child = format!("{system}/docker-{}.scope", "a".repeat(64));
    let child_inc = inc(&tick, &child);
    let (selected, _) = current(
        &mut server,
        id,
        1_003_000_000,
        3,
        selection(
            vec![
                Sel::Path(child.clone()),
                Sel::Inc(child_inc),
                cgroup_id(&child),
                Sel::Prefix(system.into()),
            ],
            &[
                "cpu.usage_usec",
                "pids.current",
                "limit.cpu.max.quota",
                "limit.cpu.max.period",
            ],
        ),
    );
    assert_eq!(
        selected.rows.len(),
        2,
        "the duplicate child is resolved once"
    );
    assert_eq!(label(&selected, 0), system);
    assert_eq!(label(&selected, 1), child);
    assert_eq!(
        metric(&selected, "limit.cpu.max.quota", 0),
        (0, Quality::Unsupported.code()),
        "an absent cpu.max has no measured quota"
    );
    assert_eq!(
        metric(&selected, "limit.cpu.max.period", 0),
        (0, Quality::Absent.code()),
        "an absent cpu.max has no measured period"
    );
    assert_eq!(
        metric(&selected, "limit.cpu.max.quota", 1),
        (200_000, Quality::Ok.code())
    );
    assert_eq!(
        metric(&selected, "limit.cpu.max.period", 1),
        (100_000, Quality::Ok.code())
    );
    assert_eq!(
        metric(&selected, "cpu.usage_usec", 1),
        (5_000_000, Quality::Ok.code())
    );
    assert_eq!(
        metric(&selected, "pids.current", 1),
        (34, Quality::Ok.code())
    );

    let (all, _) = current(
        &mut server,
        id,
        1_003_000_000,
        4,
        selection(vec![Sel::All], &["cpu.usage_usec"]),
    );
    assert_eq!(all.rows.len(), tick.data().rows.len());

    let names: Vec<&str> = tick
        .data()
        .entries
        .iter()
        .filter_map(|entry| match entry {
            Entry::Metric { name, .. } => Some(name.as_str()),
            _ => None,
        })
        .collect();
    assert_eq!(
        names.len(),
        53,
        "37 cgroup + 14 host + 2 daemon metrics: every METRIC_MAPPINGS row is a column"
    );
    let (complete, _) = current(
        &mut server,
        id,
        1_003_000_000,
        5,
        selection(vec![Sel::All], &names),
    );
    assert_eq!(complete.rows.len(), tick.data().rows.len());
    assert_eq!(complete.columns.len(), names.len());
}

#[test]
fn cgroup_id_selects_one_row_by_all_keys_and_rejects_unpublished_keys() {
    let (_, published, tick) = first_tick();
    let target = format!("/system.slice/docker-{}.scope", "a".repeat(64));
    let target_inc = inc(&tick, &target);
    let temp = TempDir::new("live-backend");
    let (mut server, id) = server(Arc::clone(&published), 16, &temp);
    hello_frame(&mut server, id, 1_003_000_000);
    let _ = server.backend_mut().begin_turn(1_003_000_000);

    let (selected, rep) = current(
        &mut server,
        id,
        1_003_000_000,
        2,
        selection(
            vec![
                Sel::Inc(target_inc),
                Sel::Path(target.clone()),
                cgroup_id(&target),
            ],
            &["cpu.usage_usec"],
        ),
    );
    assert!(rep.contains(r#""ok":true"#), "{rep}");
    assert_eq!(selected.rows.len(), 1);
    assert_eq!(label(&selected, 0), target);
    assert_eq!(
        metric(&selected, "cpu.usage_usec", 0),
        (5_000_000, Quality::Ok.code())
    );
    let Sel::CgroupId { dev, inode } = cgroup_id(&target) else {
        panic!("cgroup_id helper returned another selector");
    };
    let wrong_dev = if dev == u64::MAX { dev - 1 } else { dev + 1 };
    let (wrong_device, rep) = current(
        &mut server,
        id,
        1_003_000_000,
        3,
        selection(
            vec![Sel::CgroupId {
                dev: wrong_dev,
                inode,
            }],
            &["cpu.usage_usec"],
        ),
    );
    assert!(rep.contains(r#""ok":true"#), "{rep}");
    assert!(wrong_device.rows.is_empty());

    let outside_root = fixture_base().join("cgroupfs-files/state");
    let outside_identity = cgroup_identity(&RealFs::new(), &outside_root)
        .expect("fixture directory identity outside configured cgroup root");
    let (unpublished, rep) = current(
        &mut server,
        id,
        1_003_000_000,
        4,
        selection(
            vec![Sel::CgroupId {
                dev: outside_identity.device(),
                inode: outside_identity.inode(),
            }],
            &["cpu.usage_usec"],
        ),
    );
    assert!(rep.contains(r#""ok":true"#), "{rep}");
    assert!(unpublished.rows.is_empty());

    let (unknown, rep) = current(
        &mut server,
        id,
        1_003_000_000,
        5,
        selection(
            vec![Sel::CgroupId {
                dev: u64::MAX,
                inode: u64::MAX,
            }],
            &["cpu.usage_usec"],
        ),
    );
    assert!(rep.contains(r#""ok":true"#), "{rep}");
    assert!(unknown.rows.is_empty());
}

#[test]
fn current_budget_missing_path_and_unregistered_metric_are_client_facts() {
    let (_, published, _) = first_tick();
    let temp = TempDir::new("live-backend");
    let (mut server, id) = server(Arc::clone(&published), 9, &temp);
    hello_frame(&mut server, id, 1_003_000_000);
    let _ = server.backend_mut().begin_turn(1_003_000_000);

    let frames = send(
        &mut server,
        id,
        1_003_000_000,
        &request(
            2,
            "current",
            &selection(vec![Sel::All], &["cpu.usage_usec"]),
        ),
    );
    assert_eq!(frames.len(), 1, "budget is refused before REP data");
    let rep = check_rep(body(&frames[0]).as_bytes(), false).expect("REP");
    assert!(!rep.ok);
    let text = body(&frames[0]);
    assert!(text.contains(r#""code":"budget""#), "{text}");
    assert!(text.contains(r#""detail":{"pool":"rows"}"#), "{text}");

    let (block, _) = current(
        &mut server,
        id,
        1_003_000_000,
        3,
        selection(
            vec![Sel::Path("/does-not-exist".into())],
            &["cpu.usage_usec", "not.registered"],
        ),
    );
    assert!(block.rows.is_empty());
    assert_eq!(
        block.columns.len(),
        1,
        "an unregistered request name yields no column"
    );
}

#[test]
fn subscribe_pushes_one_new_tick_and_nothing_when_begin_turn_is_stale() {
    let (mut sampler, published, tick1) = first_tick();
    assert_eq!(tick1.seq(), 1);
    let temp = TempDir::new("live-backend");
    let (mut server, id) = server(Arc::clone(&published), 16, &temp);
    hello_frame(&mut server, id, 1_003_000_000);
    let _ = server.backend_mut().begin_turn(1_003_000_000);

    let args = format!(
        r#"{{"selection":{},"interval_ms":1000}}"#,
        selection_value(vec![Sel::Path("/system.slice".into())], &["cpu.usage_usec"],)
    );
    let replies = send(
        &mut server,
        id,
        1_003_000_000,
        &request(2, "subscribe", &args),
    );
    assert_eq!(replies.len(), 1);
    assert_eq!(replies[0].kind, FrameType::Rep);
    assert!(drain(&mut server, id, 1_003_000_000).is_empty());

    let tick2 = Arc::new(sampler.tick());
    assert_eq!(tick2.seq(), 2);
    published.store(tick2);
    assert!(server.backend_mut().begin_turn(1_004_000_000));
    server.on_tick(1_004_000_000);
    let pushed = frames(&drain(&mut server, id, 1_004_000_000));
    assert_eq!(pushed.len(), 1);
    assert_eq!((pushed[0].kind, pushed[0].corr), (FrameType::Block, 2));
    let block = decode_block(&pushed[0].bytes).expect("subscription block");
    assert_eq!(block.header.seq, 2);

    assert!(!server.backend_mut().begin_turn(1_005_000_000));
    assert!(drain(&mut server, id, 1_005_000_000).is_empty());
}

#[test]
fn direct_backend_unavailable_is_distinct_from_a_nonexistent_path() {
    let published = Arc::new(Published::new(0, WALL));
    let temp = TempDir::new("live-backend");
    let mut backend = ProbeBackend::new(
        identity(),
        Arc::clone(&published),
        fixture_store(&temp),
        fixture_annotator(),
        host_facts(),
        Caps::NONE,
        || 0,
    );
    let selection =
        Selection::new(vec![Sel::All], vec!["cpu.usage_usec".into()]).expect("selection");
    assert_eq!(
        backend.current(&selection, 16),
        Err(BackendError::Unavailable)
    );
    assert!(!backend.begin_turn(1));
    let (_, _, tick) = first_tick();
    published.store(tick);
    assert!(backend.begin_turn(2));
}

#[test]
fn production_events_pages_sort_ties_and_reject_displaced_continuations() {
    let published = Arc::new(Published::new(1_000_000, WALL));
    let temp = TempDir::new("live-backend-events-page");
    let (mut server, id) = server_with_ring(Arc::clone(&published), 16, &temp, 4096);
    let base = 1_003_000_000;
    hello_frame(&mut server, id, base);
    let observer = match server.accept(
        Level::Observer,
        Some(Peer {
            uid: 1000,
            pid: Some(8),
            comm: None,
            cgroup: None,
        }),
        base,
    ) {
        Accept::Accepted(id) => id,
        Accept::Refused => panic!("observer connection refused"),
    };
    hello_frame(&mut server, observer, base);

    for (offset, corr, name) in [(30, 2, "page.a"), (10, 3, "page.b"), (10, 4, "page.c")] {
        let now = base + offset;
        server.backend_mut().begin_turn(now);
        append_point(&mut server, observer, now, corr, name);
    }

    let names = ["page.a", "page.b", "page.c"];
    let first_args = events_args(&names, None);
    let first = send(
        &mut server,
        id,
        base + 30,
        &request(10, "events", &first_args),
    );
    assert_eq!(first.len(), 1);
    let first_body = body(&first[0]);
    assert_eq!(event_names(&first_body), ["page.b"]);
    assert_eq!(first_body.matches("\"name\":").count(), 1);
    assert!(first_body.contains(r#""kind":"point""#), "{first_body}");
    assert!(first_body.contains(r#""key":"page.b""#), "{first_body}");
    let page_b_mono = base + 10;
    let page_b_real = WALL + i64::try_from(page_b_mono - 1_000_000).expect("real time delta");
    assert!(
        first_body.contains(&format!(r#""t_mono_ns":{page_b_mono}"#)),
        "{first_body}"
    );
    assert!(
        first_body.contains(&format!(r#""real_ns":{page_b_real}"#)),
        "{first_body}"
    );
    assert_eq!(
        page_b_real - WALL,
        i64::try_from(page_b_mono - 1_000_000).expect("time relation")
    );
    let displaced_cursor = page_cursor(&first_body).expect("continuation cursor");

    let second = send(
        &mut server,
        id,
        base + 30,
        &request(11, "events", &events_args(&names, Some(&displaced_cursor))),
    );
    assert_eq!(second.len(), 1);
    let second_body = body(&second[0]);
    assert_eq!(event_names(&second_body), ["page.c"]);
    assert_eq!(second_body.matches("\"name\":").count(), 1);
    let surviving_before_displacement =
        page_cursor(&second_body).expect("second continuation cursor");

    let third = send(
        &mut server,
        id,
        base + 30,
        &request(
            12,
            "events",
            &events_args(&names, Some(&surviving_before_displacement)),
        ),
    );
    assert_eq!(third.len(), 1);
    let third_body = body(&third[0]);
    assert_eq!(event_names(&third_body), ["page.a"]);
    assert_eq!(third_body.matches("\"name\":").count(), 1);
    assert!(page_cursor(&third_body).is_none());
    assert_eq!(
        [
            event_names(&first_body),
            event_names(&second_body),
            event_names(&third_body)
        ]
        .concat(),
        ["page.b", "page.c", "page.a"]
    );

    for index in 0..40u64 {
        let now = base + 100 + index;
        server.backend_mut().begin_turn(now);
        append_point(
            &mut server,
            observer,
            now,
            20 + index as u32,
            &format!("filler.{index:02}"),
        );
    }

    let stale = send(
        &mut server,
        id,
        base + 200,
        &request(61, "events", &events_args(&names, Some(&displaced_cursor))),
    );
    assert_eq!(stale.len(), 1);
    assert!(body(&stale[0]).contains(r#""code":"cursor-invalid""#));

    let filler_names = ["filler.38", "filler.39"];
    let current = send(
        &mut server,
        id,
        base + 200,
        &request(62, "events", &events_args(&filler_names, None)),
    );
    assert_eq!(current.len(), 1);
    let current_body = body(&current[0]);
    assert_eq!(event_names(&current_body), ["filler.38"]);
    assert_eq!(current_body.matches("\"name\":").count(), 1);
    let surviving_cursor = page_cursor(&current_body).expect("surviving continuation");
    let continued = send(
        &mut server,
        id,
        base + 200,
        &request(
            63,
            "events",
            &events_args(&filler_names, Some(&surviving_cursor)),
        ),
    );
    assert_eq!(continued.len(), 1);
    let continued_body = body(&continued[0]);
    assert_eq!(event_names(&continued_body), ["filler.39"]);
    assert_eq!(continued_body.matches("\"name\":").count(), 1);
}

#[test]
fn production_spans_pair_span_ids_and_keep_begin_identity_across_connections() {
    let published = Arc::new(Published::new(1_000_000, WALL));
    let temp = TempDir::new("live-backend-spans-pair");
    let (mut server, observe) = server_with_ring(Arc::clone(&published), 16, &temp, 4096);
    let base = 1_003_000_000;
    hello_frame(&mut server, observe, base);
    let mut open_observer = |pid| {
        server.accept(
            Level::Observer,
            Some(Peer {
                uid: 1000,
                pid: Some(pid),
                comm: None,
                cgroup: None,
            }),
            base,
        )
    };
    let first = match open_observer(8) {
        Accept::Accepted(id) => id,
        Accept::Refused => panic!("first observer refused"),
    };
    let second = match open_observer(9) {
        Accept::Accepted(id) => id,
        Accept::Refused => panic!("second observer refused"),
    };
    hello_frame(&mut server, first, base);
    hello_frame(&mut server, second, base);

    server.backend_mut().begin_turn(base + 10);
    let begin_a = append_annotate(
        &mut server,
        first,
        base + 10,
        2,
        ("begin", "pair.same", "shared", "first", "{\"side\":\"A\"}"),
    );
    let begin_a_span = span_id(&begin_a);
    server.backend_mut().begin_turn(base + 20);
    let begin_b = append_annotate(
        &mut server,
        second,
        base + 20,
        2,
        ("begin", "pair.same", "shared", "second", "{\"side\":\"B\"}"),
    );
    let begin_b_span = span_id(&begin_b);
    server.backend_mut().begin_turn(base + 30);
    let end_b = append_annotate(
        &mut server,
        second,
        base + 30,
        3,
        (
            "end",
            "pair.end",
            "shared",
            "end-second",
            "{\"closed\":\"B\"}",
        ),
    );
    assert_eq!(span_id(&end_b), begin_b_span);
    server.backend_mut().begin_turn(base + 40);
    let end_a = append_annotate(
        &mut server,
        first,
        base + 40,
        3,
        (
            "end",
            "pair.end",
            "shared",
            "end-first",
            "{\"closed\":\"A\"}",
        ),
    );
    assert_eq!(span_id(&end_a), begin_a_span);

    let first_page = send(
        &mut server,
        observe,
        base + 50,
        &request(2, "spans", &spans_args(&["pair.same"], "{}", 1, None)),
    );
    assert_eq!(first_page.len(), 1);
    let first_result = body(&first_page[0]);
    assert_eq!(
        first_result.matches("\"span\":").count(),
        1,
        "{first_result}"
    );
    assert!(first_result.contains(&format!("\"span\":{begin_a_span},\"name\":\"pair.same\",\"key\":\"shared\",\"issuer\":\"uid:1000\"")), "{first_result}");
    assert!(first_result.contains("\"run\":\"first\""), "{first_result}");
    assert!(first_result.contains("\"pid\":8"), "{first_result}");
    assert!(
        first_result.contains("\"key\":\"shared\""),
        "{first_result}"
    );
    assert!(
        first_result.contains("\"name\":\"pair.same\""),
        "{first_result}"
    );
    assert!(!first_result.contains("end-first"), "{first_result}");
    assert!(first_result.contains("\"side\":\"A\""), "{first_result}");
    assert!(first_result.contains("\"closed\":\"A\""), "{first_result}");
    let cursor = page_cursor(&first_result).expect("second begin cursor");
    let second_page = send(
        &mut server,
        observe,
        base + 50,
        &request(
            3,
            "spans",
            &spans_args(&["pair.same"], "{}", 1, Some(&cursor)),
        ),
    );
    let second_result = body(&second_page[0]);
    assert_eq!(
        second_result.matches("\"span\":").count(),
        1,
        "{second_result}"
    );
    assert!(second_result.contains(&format!("\"span\":{begin_b_span},\"name\":\"pair.same\",\"key\":\"shared\",\"issuer\":\"uid:1000\"")), "{second_result}");
    assert!(
        second_result.contains("\"run\":\"second\""),
        "{second_result}"
    );
    assert!(second_result.contains("\"pid\":9"), "{second_result}");
    assert!(
        second_result.contains("\"key\":\"shared\""),
        "{second_result}"
    );
    assert!(
        second_result.contains("\"name\":\"pair.same\""),
        "{second_result}"
    );
    assert!(!second_result.contains("end-second"), "{second_result}");
    assert!(second_result.contains("\"side\":\"B\""), "{second_result}");
    assert!(
        second_result.contains("\"closed\":\"B\""),
        "{second_result}"
    );
    assert!(
        second_result.contains("\"duration_ns\":10"),
        "{second_result}"
    );
    assert!(
        !second_result.contains(&format!("\"span\":{begin_a_span}")),
        "{second_result}"
    );

    let bounded = server
        .backend_mut()
        .spans(&SpansArgs {
            from_real_ns: WALL,
            to_real_ns: i64::MAX,
            names: vec!["pair.same".to_owned()],
            ctx: BTreeMap::new(),
            limit: 1,
            cursor: None,
        })
        .expect("bounded backend page");
    assert!(
        bounded.items.len() <= 2,
        "{} retained span items",
        bounded.items.len()
    );

    let begin_b_real = WALL + i64::try_from(base + 20 - 1_000_000).expect("begin real time");
    let end_real = WALL + i64::try_from(base + 30 - 1_000_000).expect("end real time");
    let in_window = send(
        &mut server,
        observe,
        base + 51,
        &request(
            4,
            "spans",
            &format!(
                r#"{{"from_real_ns":{begin_b_real},"to_real_ns":{end_real},"names":["pair.same"],"ctx":{{}},"limit":10,"cursor":null}}"#
            ),
        ),
    );
    assert_eq!(body(&in_window[0]).matches("\"span\":").count(), 1);
    let end_only = send(
        &mut server,
        observe,
        base + 52,
        &request(
            5,
            "spans",
            &format!(
                r#"{{"from_real_ns":{end_real},"to_real_ns":{},"names":["pair.same"],"ctx":{{}},"limit":10,"cursor":null}}"#,
                end_real + 1
            ),
        ),
    );
    assert!(body(&end_only[0]).contains("\"spans\":[]"));

    append_point(&mut server, first, base + 60, 6, "pair.point");
    let orphan = append_annotate(
        &mut server,
        first,
        base + 61,
        7,
        ("end", "pair.orphan", "missing", "first", "{}"),
    );
    assert!(orphan.contains("\"code\":\"span-unknown\""), "{orphan}");
    let non_spans = send(
        &mut server,
        observe,
        base + 62,
        &request(
            8,
            "spans",
            &spans_args(&["pair.point", "pair.orphan"], "{}", 10, None),
        ),
    );
    assert!(body(&non_spans[0]).contains("\"spans\":[]"));
}

#[test]
fn production_annotate_accepts_a_quote_heavy_legal_span() {
    let published = Arc::new(Published::new(1_000_000, WALL));
    let temp = TempDir::new("live-backend-spans-legal-maximum");
    let (mut server, observe) = server_with_ring(Arc::clone(&published), 16, &temp, 1 << 20);
    let base = 1_003_000_000;
    hello_frame(&mut server, observe, base);
    let observer = match server.accept(
        Level::Observer,
        Some(Peer {
            uid: 1000,
            pid: Some(8),
            comm: Some("\"".repeat(15)),
            cgroup: None,
        }),
        base,
    ) {
        Accept::Accepted(id) => id,
        Accept::Refused => panic!("observer refused"),
    };
    hello_frame(&mut server, observer, base);

    let name = "n".repeat(64);
    let key = "\"".repeat(64);
    let quote = "\"".repeat(128);
    let ctx = ["run", "lane", "candidate", "txn", "session"]
        .into_iter()
        .map(|name| format!("{}:{}", json_string(name), json_string(&quote)))
        .collect::<Vec<_>>()
        .join(",");
    let attrs = (0..8)
        .map(|index| {
            format!(
                "{}:{}",
                json_string(&format!("a{index:02}{}", "b".repeat(61))),
                json_string(&"\"".repeat(256))
            )
        })
        .collect::<Vec<_>>()
        .join(",");
    for (corr, kind, outcome, code) in [
        (2, "begin", "null", "null"),
        (3, "end", "\"abandoned\"", &json_string(&"\"".repeat(64))),
    ] {
        server.backend_mut().begin_turn(base + u64::from(corr));
        let args = format!(
            r#"{{"kind":"{kind}","name":{},"key":{},"ctx":{{{ctx}}},"outcome":{outcome},"code":{code},"attrs":{{{attrs}}}}}"#,
            json_string(&name),
            json_string(&key),
        );
        let reply = send(
            &mut server,
            observer,
            base + u64::from(corr),
            &request(corr, "annotate", &args),
        );
        assert_eq!(reply.len(), 1);
        assert!(
            body(&reply[0]).contains("\"ok\":true"),
            "{}",
            body(&reply[0])
        );
    }
    let result = send(
        &mut server,
        observe,
        base + 10,
        &request(4, "spans", &spans_args(&[&name], "{}", 10, None)),
    );
    assert_eq!(result.len(), 1);
    let reply = body(&result[0]);
    assert!(
        reply.contains(&format!("\"name\":{}", json_string(&name))),
        "{reply}"
    );
    assert!(
        reply.contains(&format!("\"key\":{}", json_string(&key))),
        "{reply}"
    );
    for field in ["run", "lane", "candidate", "txn", "session"] {
        assert!(
            reply.contains(&format!("{}:{}", json_string(field), json_string(&quote))),
            "{reply}"
        );
    }
    let attr_key = format!("a00{}", "b".repeat(61));
    let attr = format!(
        "{}:{}",
        json_string(&attr_key),
        json_string(&"\"".repeat(256))
    );
    assert_eq!(
        reply.matches(&attr).count(),
        2,
        "begin and end attrs: {reply}"
    );
    assert!(reply.contains("\"issuer\":\"uid:1000\""), "{reply}");
    assert!(reply.contains("\"peer\":{\"pid\":8,\"comm\":"), "{reply}");
    assert!(reply.contains(&json_string(&"\"".repeat(15))), "{reply}");
    assert!(
        reply.contains(&format!(
            "\"outcome\":\"abandoned\",\"code\":{}",
            json_string(&"\"".repeat(64))
        )),
        "{reply}"
    );
    assert!(reply.contains("\"inferred\":false"), "{reply}");
    assert!(reply.contains("\"duration_ns\":1"), "{reply}");
}

#[test]
fn production_spans_cursor_rejects_displaced_begin_and_continues_at_surviving_begin() {
    let published = Arc::new(Published::new(1_000_000, WALL));
    let temp = TempDir::new("live-backend-spans-displacement");
    let (mut server, observe) = server_with_ring(Arc::clone(&published), 16, &temp, 4096);
    let base = 1_003_000_000;
    hello_frame(&mut server, observe, base);
    let observer = match server.accept(
        Level::Observer,
        Some(Peer {
            uid: 1000,
            pid: Some(8),
            comm: None,
            cgroup: None,
        }),
        base,
    ) {
        Accept::Accepted(id) => id,
        Accept::Refused => panic!("observer connection refused"),
    };
    hello_frame(&mut server, observer, base);
    for index in 0..3u32 {
        let now = base + 10 + u64::from(index);
        server.backend_mut().begin_turn(now);
        let reply = append_annotate(
            &mut server,
            observer,
            now,
            2 + index,
            ("begin", "span.page", "same", "run", "{}"),
        );
        assert!(span_id(&reply) > 0, "{reply}");
    }
    let first = send(
        &mut server,
        observe,
        base + 20,
        &request(2, "spans", &spans_args(&["span.page"], "{}", 1, None)),
    );
    let first_body = body(&first[0]);
    assert_eq!(first_body.matches("\"span\":").count(), 1);
    let displaced_cursor = page_cursor(&first_body).expect("second begin cursor");
    let second = send(
        &mut server,
        observe,
        base + 21,
        &request(
            3,
            "spans",
            &spans_args(&["span.page"], "{}", 1, Some(&displaced_cursor)),
        ),
    );
    let second_body = body(&second[0]);
    let surviving_cursor = page_cursor(&second_body).expect("third begin cursor");

    let mut displaced_with_survivors = false;
    for index in 0..1000u32 {
        let now = base + 30 + u64::from(index) * 20_000_000;
        server.backend_mut().begin_turn(now);
        append_point(
            &mut server,
            observer,
            now,
            10 + index,
            "displacement.filler",
        );
        let snapshot = server
            .backend_mut()
            .spans(&SpansArgs {
                from_real_ns: WALL - 1_000_000_000,
                to_real_ns: WALL + 1_000_000_000_000,
                names: vec![String::from("span.page")],
                ctx: BTreeMap::new(),
                limit: 10,
                cursor: None,
            })
            .expect("span snapshot");
        if snapshot.displaced > 1 && snapshot.items.len() == 1 {
            displaced_with_survivors = true;
            break;
        }
    }
    assert!(
        displaced_with_survivors,
        "one begin displaced while two survive"
    );
    let facts = send(
        &mut server,
        observe,
        base + 99,
        &request(6, "spans", &spans_args(&["span.page"], "{}", 1, None)),
    );
    assert!(
        !body(&facts[0]).contains("\"displaced\":0"),
        "{}",
        body(&facts[0])
    );
    let stale = send(
        &mut server,
        observe,
        base + 100,
        &request(
            4,
            "spans",
            &spans_args(&["span.page"], "{}", 1, Some(&displaced_cursor)),
        ),
    );
    assert!(body(&stale[0]).contains("\"code\":\"cursor-invalid\""));
    let continued = send(
        &mut server,
        observe,
        base + 101,
        &request(
            5,
            "spans",
            &spans_args(&["span.page"], "{}", 1, Some(&surviving_cursor)),
        ),
    );
    let continued_body = body(&continued[0]);
    assert!(
        continued_body.contains("\"name\":\"span.page\""),
        "{continued_body}"
    );
    assert_eq!(
        continued_body.matches("\"span\":").count(),
        1,
        "{continued_body}"
    );
    assert!(continued_body.contains("\"end\":null"), "{continued_body}");
}

#[test]
fn production_cursor_minted_before_displacement_continues_at_surviving_event() {
    let published = Arc::new(Published::new(1_000_000, WALL));
    let temp = TempDir::new("live-backend-events-surviving-cursor");
    let (mut server, id) = server_with_ring(Arc::clone(&published), 16, &temp, 4096);
    let base = 1_003_000_000;
    hello_frame(&mut server, id, base);
    let observer = match server.accept(
        Level::Observer,
        Some(Peer {
            uid: 1000,
            pid: Some(8),
            comm: None,
            cgroup: None,
        }),
        base,
    ) {
        Accept::Accepted(id) => id,
        Accept::Refused => panic!("observer connection refused"),
    };
    hello_frame(&mut server, observer, base);

    server.backend_mut().begin_turn(base + 1);
    append_point(&mut server, observer, base + 1, 2, "before");
    server.backend_mut().begin_turn(base + 2);
    append_point(&mut server, observer, base + 2, 3, "survivor");
    let names = ["before", "survivor"];
    let initial = send(
        &mut server,
        id,
        base + 2,
        &request(10, "events", &events_args(&names, None)),
    );
    assert_eq!(initial.len(), 1);
    let initial_body = body(&initial[0]);
    assert_eq!(event_names(&initial_body), ["before"]);
    let original_cursor = page_cursor(&initial_body).expect("cursor minted before displacement");

    let mut displaced_before_survivor = false;
    for index in 0..100u64 {
        let now = base + 100 + index;
        server.backend_mut().begin_turn(now);
        append_point(
            &mut server,
            observer,
            now,
            20 + index as u32,
            &format!("filler.{index:02}"),
        );
        let snapshot = server
            .backend_mut()
            .events(&EventsArgs {
                from_real_ns: WALL,
                to_real_ns: WALL + 10_000_000_000,
                names: Vec::new(),
                limit: 1000,
                cursor: None,
            })
            .expect("event snapshot");
        if snapshot.displaced > 0 && snapshot.items.iter().any(|item| item.name == "survivor") {
            displaced_before_survivor = true;
            break;
        }
    }
    assert!(
        displaced_before_survivor,
        "the older item must be displaced while survivor remains"
    );

    let continued = send(
        &mut server,
        id,
        base + 300,
        &request(11, "events", &events_args(&names, Some(&original_cursor))),
    );
    assert_eq!(continued.len(), 1);
    let continued_body = body(&continued[0]);
    assert_eq!(event_names(&continued_body), ["survivor"]);
    assert_eq!(continued_body.matches("\"name\":").count(), 1);
    assert!(page_cursor(&continued_body).is_none());
}

// ---- annotate: the probe's mapping from the checked arguments to stored event/1 records ---

const STARTED: u64 = 1_000_000;

fn annotating_backend(temp: &TempDir, annotator: Annotator) -> ProbeBackend {
    backend_with_host_facts(temp, host_facts(), annotator)
}

/// The production backend over one store, one host-fact map and one annotator.
fn backend_with_host_facts(
    temp: &TempDir,
    host_facts: HostFactsHandle,
    annotator: Annotator,
) -> ProbeBackend {
    ProbeBackend::new(
        identity(),
        Arc::new(Published::new(STARTED, WALL)),
        fixture_store(temp),
        annotator,
        host_facts,
        Caps::NONE,
        || 0,
    )
}

fn emitter() -> Peer {
    Peer {
        uid: 1000,
        pid: Some(7),
        comm: Some("emitter".into()),
        cgroup: Some(PeerCgroupKey { dev: 3, inode: 9 }),
    }
}

fn annotation(kind: AnnotateKind, key: &str) -> AnnotateArgs {
    AnnotateArgs {
        kind,
        name: "lane".into(),
        key: Some(key.into()),
        ctx: BTreeMap::new(),
        outcome: None,
        code: None,
        attrs: BTreeMap::new(),
        idempotency: None,
    }
}

fn ending(key: &str) -> AnnotateArgs {
    let mut args = annotation(AnnotateKind::End, key);
    args.outcome = Some(AnnotateOutcome::Ok);
    args
}

/// Every event record on disk, in server-time order.
fn stored_events(temp: &TempDir) -> Vec<EventPayload> {
    let events_dir = StoreDirs::under(temp.path()).events;
    let mut out = Vec::new();
    for entry in std::fs::read_dir(&events_dir).expect("events directory") {
        let entry = entry.expect("directory entry");
        let name = entry.file_name().to_string_lossy().into_owned();
        if !name.starts_with("events-") {
            continue;
        }
        let bytes = std::fs::read(entry.path()).expect("segment bytes");
        let scan = scan_bytes(&name, &bytes, 4096).expect("events segment");
        for record in scan.records {
            out.push(decode_event_frame(&record.payload).expect("event/1 frame"));
        }
    }
    out.sort_by_key(|event| (event.t_mono_ns, event.span));
    out
}

fn mono(ns: u64) -> i64 {
    i64::try_from(ns).expect("small test time")
}

#[test]
fn annotate_stores_the_checked_fields_with_peer_facts_and_server_time() {
    let temp = TempDir::new("live-backend");
    let mut backend = annotating_backend(&temp, fixture_annotator());
    let now = STARTED + 5_000;
    backend.begin_turn(now);
    let mut begin = annotation(AnnotateKind::Begin, "k");
    begin.ctx = BTreeMap::from([
        (AnnotateCtxKey::Run, "r".into()),
        (AnnotateCtxKey::Lane, "l".into()),
        (AnnotateCtxKey::Candidate, "c".into()),
        (AnnotateCtxKey::Txn, "t".into()),
        (AnnotateCtxKey::Session, "s".into()),
    ]);
    begin.attrs = BTreeMap::from([("host".into(), "v".into())]);

    let reply = backend
        .annotate(ConnId(4), &emitter(), &begin)
        .expect("begin");
    assert_eq!((reply.t_mono_ns, reply.span), (now, Some(1)));

    let events = stored_events(&temp);
    assert_eq!(events.len(), 1);
    let event = &events[0];
    assert_eq!((event.kind, event.outcome, event.inferred), (1, 0, false));
    assert_eq!((event.span, event.t_mono_ns), (1, mono(now)));
    assert_eq!(
        (event.uid, event.peer_pid, event.peer_dev, event.peer_inode),
        (1000, 7, 3, 9)
    );
    assert_eq!(event.comm.as_deref(), Some("emitter"));
    assert_eq!((event.name.as_str(), event.key.as_str()), ("lane", "k"));
    let ctx: Vec<(u8, &str)> = event
        .ctx
        .iter()
        .map(|entry| (entry.key, entry.value.as_str()))
        .collect();
    assert_eq!(ctx, [(0, "r"), (1, "l"), (2, "c"), (3, "t"), (4, "s")]);
    let attrs: Vec<(&str, &str)> = event
        .attrs
        .iter()
        .map(|entry| (entry.key.as_str(), entry.value.as_str()))
        .collect();
    assert_eq!(attrs, [("host", "v")]);
}

#[test]
fn annotate_drops_peer_labels_that_event_1_cannot_carry() {
    let temp = TempDir::new("live-backend");
    let mut backend = annotating_backend(&temp, fixture_annotator());
    let unusable = [
        ("", 0, 9),
        ("sixteen-bytes-xx", 3, 0),
        ("two\nlines", 0, 0),
        ("del\u{7f}", 0, 9),
    ];
    for (index, (comm, dev, inode)) in (0u64..).zip(unusable) {
        backend.begin_turn(STARTED + 1_000 + index);
        let peer = Peer {
            uid: 1000,
            pid: Some(0),
            comm: Some(comm.into()),
            cgroup: Some(PeerCgroupKey { dev, inode }),
        };
        backend
            .annotate(ConnId(4), &peer, &annotation(AnnotateKind::Point, "p"))
            .expect("an unusable label never refuses the event");
    }

    let events = stored_events(&temp);
    assert_eq!(events.len(), 4);
    for event in events {
        assert_eq!(event.comm, None);
        assert_eq!(
            (event.peer_pid, event.peer_dev, event.peer_inode),
            (0, 0, 0)
        );
        assert_eq!((event.kind, event.span), (3, 0));
    }
}

#[test]
fn every_end_outcome_and_its_code_reach_the_stored_record() {
    let temp = TempDir::new("live-backend");
    let mut backend = annotating_backend(&temp, fixture_annotator());
    let outcomes = [
        AnnotateOutcome::Ok,
        AnnotateOutcome::Fail,
        AnnotateOutcome::Error,
        AnnotateOutcome::Skipped,
        AnnotateOutcome::Cancelled,
        AnnotateOutcome::Timeout,
        AnnotateOutcome::Abandoned,
    ];
    for (index, outcome) in (0u64..).zip(outcomes) {
        let key = format!("k{index}");
        // Two minutes apart, so each pair also seals the previous events segment.
        let now = STARTED + index * 120_000_000_000;
        backend.begin_turn(now);
        let begin = backend
            .annotate(
                ConnId(4),
                &emitter(),
                &annotation(AnnotateKind::Begin, &key),
            )
            .expect("begin");
        backend.begin_turn(now + 1_000);
        let mut end = annotation(AnnotateKind::End, &key);
        end.outcome = Some(outcome);
        end.code = Some(format!("c{index}"));
        let reply = backend.annotate(ConnId(4), &emitter(), &end).expect("end");
        assert_eq!(reply.span, begin.span);
    }

    let ends: Vec<(u8, bool, Option<String>)> = stored_events(&temp)
        .into_iter()
        .filter(|event| event.kind == 2)
        .map(|event| (event.outcome, event.inferred, event.code))
        .collect();
    let expected: Vec<(u8, bool, Option<String>)> = (1u8..=7)
        .map(|code| (code, false, Some(format!("c{}", code - 1))))
        .collect();
    assert_eq!(ends, expected);
}

#[test]
fn a_repeated_idempotent_point_replies_as_before_and_is_stored_once() {
    let temp = TempDir::new("live-backend");
    let mut backend = annotating_backend(&temp, fixture_annotator());
    let mut point = annotation(AnnotateKind::Point, "p");
    point.idempotency = Some((ID_BOOT.into(), 5));

    backend.begin_turn(STARTED + 1_000);
    let first = backend
        .annotate(ConnId(4), &emitter(), &point)
        .expect("first point");
    backend.begin_turn(STARTED + 2_000);
    let again = backend
        .annotate(ConnId(5), &emitter(), &point)
        .expect("repeated point");

    assert_eq!(again, first);
    assert_eq!(first.t_mono_ns, STARTED + 1_000);
    assert_eq!(stored_events(&temp).len(), 1);
}

#[test]
fn closing_a_connection_ends_only_its_own_open_spans() {
    let temp = TempDir::new("live-backend");
    let mut backend = annotating_backend(&temp, fixture_annotator());
    backend.begin_turn(STARTED + 1_000);
    for (conn, key) in [(ConnId(4), "a"), (ConnId(5), "b")] {
        backend
            .annotate(conn, &emitter(), &annotation(AnnotateKind::Begin, key))
            .expect("begin");
    }

    backend.begin_turn(STARTED + 2_000);
    backend.connection_closed(ConnId(4));

    let events = stored_events(&temp);
    assert_eq!(events.len(), 3);
    let end = &events[2];
    assert_eq!((end.kind, end.outcome, end.inferred), (2, 7, true));
    assert_eq!(
        (end.span, end.key.as_str(), end.t_mono_ns),
        (1, "a", mono(STARTED + 2_000))
    );
    assert_eq!(
        backend.annotate(ConnId(4), &emitter(), &ending("a")),
        Err(AnnotateRefusal::SpanUnknown)
    );
    let other = backend
        .annotate(ConnId(5), &emitter(), &ending("b"))
        .expect("the other connection keeps its span");
    assert_eq!(other.span, Some(2));
}

#[test]
fn a_turn_time_before_startup_refuses_appends_and_forgets_a_closed_connection() {
    let temp = TempDir::new("live-backend");
    let mut backend = annotating_backend(&temp, fixture_annotator());
    backend.begin_turn(STARTED + 1_000);
    backend
        .annotate(ConnId(4), &emitter(), &annotation(AnnotateKind::Begin, "a"))
        .expect("begin");

    backend.begin_turn(STARTED - 1);
    assert_eq!(
        backend.annotate(ConnId(5), &emitter(), &annotation(AnnotateKind::Point, "p")),
        Err(AnnotateRefusal::Internal)
    );
    backend.connection_closed(ConnId(4));
    assert_eq!(stored_events(&temp).len(), 1, "no inferred end has a time");

    backend.begin_turn(STARTED + 2_000);
    assert_eq!(
        backend.annotate(ConnId(4), &emitter(), &ending("a")),
        Err(AnnotateRefusal::SpanUnknown)
    );
}

#[test]
fn rate_and_span_limits_reach_the_caller_as_typed_refusals() {
    let temp = TempDir::new("live-backend");
    let one = Annotator::new(1, 1).expect("one token per second");
    let mut backend = annotating_backend(&temp, one);
    backend.begin_turn(STARTED + 1_000);
    let point = annotation(AnnotateKind::Point, "p");
    backend
        .annotate(ConnId(4), &emitter(), &point)
        .expect("the one token");
    assert_eq!(
        backend.annotate(ConnId(4), &emitter(), &point),
        Err(AnnotateRefusal::RateLimited {
            retry_after_ms: 1_000
        })
    );

    let temp = TempDir::new("live-backend");
    let roomy = Annotator::new(1_000, 1_024).expect("largest limits");
    let mut backend = annotating_backend(&temp, roomy);
    backend.begin_turn(STARTED + 1_000);
    for index in 0..MAX_OPEN_SPANS_PER_ISSUER {
        let begin = annotation(AnnotateKind::Begin, &format!("k{index}"));
        backend
            .annotate(ConnId(4), &emitter(), &begin)
            .expect("under the span limit");
    }
    assert_eq!(
        backend.annotate(
            ConnId(4),
            &emitter(),
            &annotation(AnnotateKind::Begin, "over")
        ),
        Err(AnnotateRefusal::Budget)
    );
}

// ---- resource-limits: the production backend's mapping of one worker answer (F2-4) ----

const HOST_FACT_CLOCK: u64 = 7_000_000;
const HOST_FACT_WAIT: Duration = Duration::from_secs(30);
const SLICE_MOUNT: &str = "/sys/fs/cgroup";

fn host_facts_config() -> FactsConfig {
    // One shipped-shaped configuration: a 5 s window on the worker's clock below, eight
    // entries, and the observer reply bound. The cases that need a different queue capacity
    // override `max_entries` only.
    FactsConfig {
        max_age_ns: 5_000_000_000,
        max_entries: 8,
        max_bytes: 64 * 1024,
        reply_max_bytes: 16 * 1024,
    }
}

fn host_facts_worker(
    resolver: Box<dyn UnitResolver + Send>,
    fs: MemFs,
    config: FactsConfig,
) -> (HostFactsHandle, HostFactsWorker) {
    host_facts_worker_published_at(resolver, fs, config, HOST_FACT_CLOCK)
}

/// The same worker with an explicit publication clock, so a test can publish a record *before*
/// the turn clock it is read at and drive the stale arm with a real age instead of a sleep.
fn host_facts_worker_published_at(
    resolver: Box<dyn UnitResolver + Send>,
    fs: MemFs,
    config: FactsConfig,
    published_at_ns: u64,
) -> (HostFactsHandle, HostFactsWorker) {
    let sources = HostFacts {
        resolver,
        fs: Box::new(fs),
        authored_fragment_roots: vec![PathBuf::from("/usr/lib/systemd/system")],
    };
    let clock: Arc<dyn Fn() -> u64 + Send + Sync> = Arc::new(move || published_at_ns);
    HostFactsWorker::spawn(sources, config, clock).expect("the acquisition worker starts")
}

/// One slice directory with the six files `kernel::resource_limits::read_slice` reads.
fn slice_directory(fs: &mut MemFs, path: &str, inode: u64) {
    fs.directory(format!("{SLICE_MOUNT}{path}"), inode);
    fs.file(
        format!("{SLICE_MOUNT}{path}/memory.current"),
        "4096\n",
        inode,
    );
    fs.file(
        format!("{SLICE_MOUNT}{path}/memory.max"),
        "max\n",
        inode + 1,
    );
    fs.file(
        format!("{SLICE_MOUNT}{path}/memory.high"),
        "max\n",
        inode + 2,
    );
    fs.file(
        format!("{SLICE_MOUNT}{path}/cpu.max"),
        "20000 100000\n",
        inode + 3,
    );
    let pressure = "some avg10=1.00 avg60=0.50 avg300=0.25 total=1\n\
                    full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n";
    fs.file(
        format!("{SLICE_MOUNT}{path}/cpu.pressure"),
        pressure,
        inode + 4,
    );
    fs.file(
        format!("{SLICE_MOUNT}{path}/memory.pressure"),
        pressure,
        inode + 5,
    );
}

/// A resolved, authored unit whose control group is `/<name>`'s slice path.
fn canned_resolution(unit: &str) -> Resolution {
    Resolution {
        load_state: Some(String::from("loaded")),
        fragment_path: Some(String::from("/usr/lib/systemd/system/foo.service")),
        control_group: Some(format!("/system.slice/{unit}")),
    }
}

/// A resolver that answers a complete, authored unit.
struct CannedResolver;

impl UnitResolver for CannedResolver {
    fn show(&self, unit: &str) -> Result<Resolution, LimitsRefusal> {
        Ok(canned_resolution(unit))
    }
}

/// A resolver that refuses the one way systemd's own answer does: the unit is not running.
struct NotRunningResolver;

impl UnitResolver for NotRunningResolver {
    fn show(&self, _unit: &str) -> Result<Resolution, LimitsRefusal> {
        Err(LimitsRefusal::UnitNotRunning)
    }
}

/// A resolver that holds its first acquisition until the test releases it.
struct BlockingOnceResolver {
    entered: Mutex<SyncSender<()>>,
    release: Mutex<Receiver<()>>,
    blocked: AtomicBool,
}

impl UnitResolver for BlockingOnceResolver {
    fn show(&self, unit: &str) -> Result<Resolution, LimitsRefusal> {
        if !self.blocked.swap(true, Ordering::SeqCst) {
            self.entered
                .lock()
                .expect("entered")
                .send(())
                .expect("test observes the acquisition");
            self.release
                .lock()
                .expect("release")
                .recv_timeout(HOST_FACT_WAIT)
                .expect("test releases the acquisition");
        }
        Ok(canned_resolution(unit))
    }
}

/// Answer one request, waiting (bounded) for the worker's first publication.
fn await_limits_answer(backend: &ProbeBackend, unit: &str) -> Result<LimitsFacts, LimitsRefusal> {
    let args = LimitsArgs {
        unit: String::from(unit),
    };
    let deadline = Instant::now() + HOST_FACT_WAIT;
    loop {
        match backend.resource_limits(&args) {
            Err(LimitsRefusal::FactsCold) => {
                assert!(
                    Instant::now() < deadline,
                    "the acquisition worker never published {unit}"
                );
                std::thread::sleep(Duration::from_millis(2));
            }
            answer => return answer,
        }
    }
}

#[test]
fn the_production_backend_maps_every_worker_answer_to_the_verbs_reply() {
    // F2-4: this is the first test that drives `ProbeBackend::resource_limits` itself, so
    // each arm of the one `From<FactsAnswer>` mapping now has a witness. The mutations it
    // kills, by section:
    //  1. `FactsAnswer::Facts(facts) => Ok(<a different facts set>)` or `=> Err(Internal)`:
    //     the assertions below are the record the worker read from the fixture tree, so an
    //     answer built from anywhere else, or none at all, fails here;
    //  2. `FactsAnswer::Retry(_) => Err(Internal)` (or `Retry(Stale)`): a cold request that
    //     found the bounded queue full must answer `facts-overloaded`, not `internal`;
    //  3. `FactsAnswer::Refused(UnitNotRunning) => Ok(_)` or `=> Err(Internal)`: the stored
    //     refusal is answered with its own code, never as a fact set or a build failure.
    //
    // The three states a request never reaches by admission — `Stale`, `SourceLost` and
    // `TooLarge` — cannot be produced by the queue alone, so each has its own sibling test
    // below: `a_stale_record_answers_facts_stale_through_the_production_backend`,
    // `a_vanished_slice_answers_facts_source_lost_through_the_production_backend`, and
    // `a_record_past_the_reply_bound_answers_facts_too_large_through_the_production_backend`.
    // `Retry(Stale) => Err(Internal)` used to survive here because only Cold and Overloaded
    // were driven.

    // 1. A map answer: the published record, cloned into the verb's reply.
    let temp = TempDir::new("live-backend-host-facts");
    let mut fs = MemFs::new();
    slice_directory(&mut fs, "/system.slice", 10);
    slice_directory(&mut fs, "", 20);
    let (handle, worker) = host_facts_worker(Box::new(CannedResolver), fs, host_facts_config());
    let mut backend = backend_with_host_facts(&temp, handle, fixture_annotator());
    backend.begin_turn(HOST_FACT_CLOCK);
    let facts = await_limits_answer(&backend, "foo.service").expect("a published record");
    assert_eq!(facts.unit, "foo.service");
    assert_eq!(facts.control_group, "/system.slice/foo.service");
    let units: Vec<&str> = facts.slices.iter().map(|row| row.unit.as_str()).collect();
    assert_eq!(units, ["system.slice", "-.slice"], "every enclosing slice");
    assert_eq!(
        facts.slices[0].memory.current,
        Fact::u64(4096),
        "the fact the fixture file holds"
    );
    assert_eq!(facts.slices[0].memory.max, Fact::max());
    worker.shutdown();

    // 2. The overloaded answer: one acquisition in flight, the queue full, a third name.
    let temp = TempDir::new("live-backend-host-facts");
    let (entered_tx, entered_rx) = sync_channel(1);
    let (release_tx, release_rx) = sync_channel(1);
    let blocking = Box::new(BlockingOnceResolver {
        entered: Mutex::new(entered_tx),
        release: Mutex::new(release_rx),
        blocked: AtomicBool::new(false),
    });
    let mut one_slot = host_facts_config();
    one_slot.max_entries = 1;
    let (handle, worker) = host_facts_worker(blocking, MemFs::new(), one_slot);
    let mut backend = backend_with_host_facts(&temp, handle, fixture_annotator());
    backend.begin_turn(HOST_FACT_CLOCK);
    let request = |unit: &str| LimitsArgs {
        unit: String::from(unit),
    };
    assert_eq!(
        backend.resource_limits(&request("a.service")),
        Err(LimitsRefusal::FactsCold),
        "the first cold request is admitted"
    );
    entered_rx
        .recv_timeout(HOST_FACT_WAIT)
        .expect("the worker started a.service's acquisition");
    assert_eq!(
        backend.resource_limits(&request("b.service")),
        Err(LimitsRefusal::FactsCold),
        "the second cold request fills the one-slot queue"
    );
    assert_eq!(
        backend.resource_limits(&request("c.service")),
        Err(LimitsRefusal::FactsOverloaded),
        "one acquisition in flight plus a full queue is facts-overloaded, never internal"
    );
    release_tx
        .send(())
        .expect("release a.service's acquisition");
    worker.shutdown();

    // 3. The refusal answer: the unit itself is not running.
    let temp = TempDir::new("live-backend-host-facts");
    let (handle, worker) = host_facts_worker(
        Box::new(NotRunningResolver),
        MemFs::new(),
        host_facts_config(),
    );
    let mut backend = backend_with_host_facts(&temp, handle, fixture_annotator());
    backend.begin_turn(HOST_FACT_CLOCK);
    assert_eq!(
        await_limits_answer(&backend, "foo.service"),
        Err(LimitsRefusal::UnitNotRunning),
        "the map's stored refusal is answered with its own code"
    );
    worker.shutdown();
}

/// One fixture tree with the two enclosing slice directories a `foo.service` record reads.
fn two_slice_tree() -> MemFs {
    let mut fs = MemFs::new();
    slice_directory(&mut fs, "/system.slice", 10);
    slice_directory(&mut fs, "", 20);
    fs
}

#[test]
fn a_stale_record_answers_facts_stale_through_the_production_backend() {
    // F2-4's `Retry(FactsState::Stale)` arm. `Retry(Stale) => Err(Internal)` survived every
    // test before this one: the published record is older than the window, so `answer` takes
    // the stale branch and the mapping must turn it into `facts-stale`, never `internal`.
    let temp = TempDir::new("live-backend-host-facts");
    let mut stale_window = host_facts_config();
    stale_window.max_age_ns = 1_000;
    let (handle, worker) =
        host_facts_worker_published_at(Box::new(CannedResolver), two_slice_tree(), stale_window, 0);
    let mut backend = backend_with_host_facts(&temp, handle, fixture_annotator());
    backend.begin_turn(HOST_FACT_CLOCK);
    assert_eq!(
        await_limits_answer(&backend, "foo.service"),
        Err(LimitsRefusal::FactsStale),
        "a record older than the window is facts-stale, never internal"
    );
    worker.shutdown();
}

#[test]
fn a_vanished_slice_answers_facts_source_lost_through_the_production_backend() {
    // F2-4's `Retry(FactsState::SourceLost)` arm: the resolver names a unit whose enclosing
    // slice directories are not in the tree, which is the vanished-source state the worker
    // reports instead of rows whose every leaf is `unknown`.
    let temp = TempDir::new("live-backend-host-facts");
    let (handle, worker) =
        host_facts_worker(Box::new(CannedResolver), MemFs::new(), host_facts_config());
    let mut backend = backend_with_host_facts(&temp, handle, fixture_annotator());
    backend.begin_turn(HOST_FACT_CLOCK);
    assert_eq!(
        await_limits_answer(&backend, "foo.service"),
        Err(LimitsRefusal::FactsSourceLost),
        "a slice directory that is gone is facts-source-lost, never internal"
    );
    worker.shutdown();
}

#[test]
fn a_record_past_the_reply_bound_answers_facts_too_large_through_the_production_backend() {
    // F2-4's `Retry(FactsState::TooLarge)` arm: the reply bound is projected before any slice
    // file is read, and a record that cannot fit answers `facts-too-large` rather than a
    // truncated fact set or a build failure.
    let temp = TempDir::new("live-backend-host-facts");
    let mut tiny_reply = host_facts_config();
    tiny_reply.reply_max_bytes = 1;
    let (handle, worker) =
        host_facts_worker(Box::new(CannedResolver), two_slice_tree(), tiny_reply);
    let mut backend = backend_with_host_facts(&temp, handle, fixture_annotator());
    backend.begin_turn(HOST_FACT_CLOCK);
    assert_eq!(
        await_limits_answer(&backend, "foo.service"),
        Err(LimitsRefusal::FactsTooLarge),
        "a record past the reply bound is facts-too-large, never internal"
    );
    worker.shutdown();
}
