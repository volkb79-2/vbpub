//! `resource-limits/1` through the production classifier, connection and encoder (WIRE §4.3,
//! §4.13).
//!
//! One request names one systemd unit; the answer is `unit`, `control_group` and `slices`, and a
//! refusal carries one of the four request codes (`unit-unresolvable`, `unit-not-loaded`,
//! `unit-not-running`, `cgroup-path-not-absolute`) or `internal`. Every case here drives the same
//! code a client reaches — `classify_with` for the level and schema rules, `Server` for the bytes — never a
//! handler called directly.
//!
//! # What each case is a witness for
//!
//! - `observer_serves_it_and_the_other_three_levels_do_not` fails if the verb row is reserved,
//!   unserved, or served at another level (`served_at`/`verb_gate`).
//! - `the_reply_bytes_are_the_wire_contract` fails if a field name, the `slices` order convention,
//!   `"max"` or a leaf state drifts (the encoder).
//! - each refusal and each schema defect fails when its own guard is removed: the level guard
//!   (`forbidden`), the row guard (`unknown-verb`), the schema reader (`bad-request`), and the
//!   backend's unit resolution (the four request codes and `internal`).

use std::collections::BTreeMap;

use hostobs_serve::backend::{
    AnnotateArgs, AnnotateRefusal, Backend, BackendError, Caps, FixedBackend, Identity, StatusInfo,
    TickData,
};
use hostobs_serve::classify::{classify_with, Call, ConnFacts, Mode, Phase, Prefix, Query};
use hostobs_serve::codes::{Code, Pool};
use hostobs_serve::conn::Peer;
use hostobs_serve::hub::ConnId;
use hostobs_serve::limits::Level;
use hostobs_serve::resource_limits::{
    self, CpuFacts, CpuMaxFacts, Fact, FactState, FactValue, LimitsArgs, LimitsFacts,
    LimitsRefusal, MemoryFacts, PsiDomain, PsiFacts, PsiWindow, SliceRow,
};
use hostobs_serve::selection::Selection;
use hostobs_serve::server::{Accept, Server, ServerLimits};

const MS: u64 = 1_000_000;
const HELLO: &str =
    "{\"verb\":\"hello\",\"corr\":1,\"args\":{\"client\":\"c\",\"proto\":{\"major\":1,\"minor\":2}}}";

/// One JSON-mode `resource-limits` request line for `unit`.
fn request_line(corr: u32, unit: &str) -> String {
    format!("{{\"verb\":\"resource-limits\",\"corr\":{corr},\"args\":{{\"unit\":\"{unit}\"}}}}")
}

/// A backend that answers `resource-limits` from a scripted map and delegates the rest.
struct LimitsBackend {
    fixed: FixedBackend,
    answers: BTreeMap<String, Result<LimitsFacts, LimitsRefusal>>,
}

hostobs_serve::unavailable_query_backend!(LimitsBackend, Pool::Rows, Pool::Procs);

impl Backend for LimitsBackend {
    fn identity(&self) -> Identity {
        self.fixed.identity()
    }

    fn caps(&self) -> Caps {
        // This fixture installs the explicit no-source query seam over its fixed answers,
        // so it declares no optional source; only `resource-limits` is asked here.
        Caps::NONE
    }

    fn status(&self) -> StatusInfo {
        self.fixed.status()
    }

    fn current(&self, selection: &Selection, max_rows: u32) -> Result<TickData, BackendError> {
        self.fixed.current(selection, max_rows)
    }

    fn annotate(
        &mut self,
        _conn: ConnId,
        _peer: &Peer,
        _args: &AnnotateArgs,
    ) -> Result<hostobs_serve::backend::AnnotateReply, AnnotateRefusal> {
        Err(AnnotateRefusal::Internal)
    }

    fn events(
        &mut self,
        args: &hostobs_serve::backend::EventsArgs,
    ) -> Result<hostobs_serve::backend::EventWindow, hostobs_serve::backend::PageRefusal> {
        self.fixed.events(args)
    }

    fn spans(
        &mut self,
        args: &hostobs_serve::backend::SpansArgs,
    ) -> Result<hostobs_serve::backend::SpanWindow, hostobs_serve::backend::PageRefusal> {
        self.fixed.spans(args)
    }

    fn resource_limits(&self, args: &LimitsArgs) -> Result<LimitsFacts, LimitsRefusal> {
        match self.answers.get(&args.unit) {
            Some(Ok(facts)) => Ok(facts.clone()),
            Some(Err(refusal)) => Err(*refusal),
            // A unit no case scripted is one systemd cannot resolve, which is what an
            // unknown name must answer.
            None => Err(LimitsRefusal::UnitUnresolvable),
        }
    }

    fn connection_closed(&mut self, _conn: ConnId) {}
}

fn window(avg10: f64, avg60: f64, avg300: f64) -> PsiWindow {
    PsiWindow {
        avg10: Fact::f64(avg10),
        avg60: Fact::f64(avg60),
        avg300: Fact::f64(avg300),
    }
}

fn slice(unit: &str, control_group: &str) -> SliceRow {
    SliceRow {
        unit: String::from(unit),
        control_group: String::from(control_group),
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

/// Two slices, nearest first: the unit's own containing slice and the root slice.
fn facts() -> LimitsFacts {
    LimitsFacts {
        unit: String::from("dev.slice"),
        control_group: String::from("/dev.slice"),
        slices: vec![slice("dev.slice", "/dev.slice"), slice("-.slice", "/")],
    }
}

fn backend() -> LimitsBackend {
    let mut answers = BTreeMap::new();
    answers.insert(String::from("dev.slice"), Ok(facts()));
    answers.insert(
        String::from("unloaded.slice"),
        Err(LimitsRefusal::UnitNotLoaded),
    );
    answers.insert(
        String::from("relative.slice"),
        Err(LimitsRefusal::CgroupPathNotAbsolute),
    );
    answers.insert(
        String::from("inactive.slice"),
        Err(LimitsRefusal::UnitNotRunning),
    );
    LimitsBackend {
        fixed: FixedBackend::new(),
        answers,
    }
}

/// One observer connection in JSON mode, fed its `hello`, with every byte it writes collected.
struct Rig {
    server: Server<LimitsBackend>,
    id: ConnId,
    now: u64,
    out: Vec<u8>,
}

impl Rig {
    fn new(level: Level) -> Rig {
        let mut server = Server::new(ServerLimits::new(), backend());
        let peer = Peer {
            uid: 1000,
            pid: Some(7),
            comm: None,
            cgroup: None,
        };
        let id = match server.accept(level, Some(peer), 0) {
            Accept::Accepted(id) => id,
            Accept::Refused => panic!("the first connection is accepted"),
        };
        let mut rig = Rig {
            server,
            id,
            now: 0,
            out: Vec::new(),
        };
        rig.feed(format!("{HELLO}\n").as_bytes());
        let hello = rig.take();
        assert_eq!(hello.len(), 1, "{hello:?}");
        assert!(
            hello[0].contains("\"verbs\":[\"hello\",\"annotate\",\"resource-limits\"]"),
            "observer hello advertises the served verb: {}",
            hello[0]
        );
        rig
    }

    fn feed(&mut self, bytes: &[u8]) {
        self.server.on_bytes(self.id, bytes, self.now);
        self.now += MS;
        self.server.poll(self.now);
        while let Some((first, second)) = self
            .server
            .output(self.id, self.now)
            .map(|[a, b]| (a.to_vec(), b.to_vec()))
        {
            if first.is_empty() && second.is_empty() {
                break;
            }
            self.out.extend_from_slice(&first);
            self.out.extend_from_slice(&second);
            self.server
                .wrote(self.id, first.len().saturating_add(second.len()), self.now);
        }
    }

    /// The lines written since the last `take`.
    fn take(&mut self) -> Vec<String> {
        let text = String::from_utf8_lossy(&self.out).into_owned();
        self.out.clear();
        text.lines().map(String::from).collect()
    }

    fn request(&mut self, line: &str) -> String {
        self.feed(format!("{line}\n").as_bytes());
        let mut lines = self.take();
        assert_eq!(lines.len(), 1, "{lines:?}");
        lines.remove(0)
    }
}

fn binary(level: Level, payload: &[u8]) -> Query<'_> {
    Query {
        frame_type: hostobs_proto::frame::FrameType::Req,
        corr: 1,
        mode: Mode::Binary,
        phase: Phase::Ready,
        level,
        prefix: Prefix { major: 1, minor: 2 },
        payload,
    }
}

#[test]
fn observer_serves_it_and_the_other_three_levels_do_not() {
    let payload = b"{\"verb\":\"resource-limits\",\"args\":{\"unit\":\"dev.slice\"}}";
    let dispatch =
        classify_with(&binary(Level::Observer, payload), &ConnFacts::default()).expect("served");
    assert_eq!(dispatch.corr, 1);
    assert_eq!(
        dispatch.call,
        Call::ResourceLimits(LimitsArgs {
            unit: String::from("dev.slice")
        })
    );
    for level in [Level::Observe, Level::Operator, Level::Control] {
        let refusal = classify_with(&binary(level, payload), &ConnFacts::default())
            .expect_err("served at observer only");
        assert_eq!(refusal.code, Code::Forbidden, "{level:?}");
        assert_eq!(refusal.corr, 1, "{level:?}");
    }
}

#[test]
fn the_request_schema_is_exactly_one_unit_member() {
    let cases = [
        ("{\"unit\":\"dev.slice\"}", None),
        ("{}", Some("unit")),
        ("{\"unit\":\"dev.slice\",\"user\":1}", Some("user")),
        ("{\"unit\":1}", Some("unit")),
        ("{\"unit\":\"dev slice\"}", Some("unit")),
        ("{\"unit\":\"-p\",\"x\":0}", Some("x")),
        ("{\"unit\":true}", Some("unit")),
    ];
    for (args, key) in cases {
        let payload = format!("{{\"verb\":\"resource-limits\",\"args\":{args}}}");
        let result = classify_with(
            &binary(Level::Observer, payload.as_bytes()),
            &ConnFacts::default(),
        );
        match key {
            None => assert!(result.is_ok(), "{args}"),
            Some(key) => {
                let refusal = result.expect_err(args);
                assert_eq!(refusal.code, Code::BadRequest, "{args}");
                match refusal.detail {
                    hostobs_serve::codes::Detail::Key(path) => assert_eq!(path, key, "{args}"),
                    other => panic!("{args}: {other:?}"),
                }
            }
        }
    }
}

#[test]
fn a_backend_with_no_host_fact_reader_answers_internal() {
    // The trait's inherited answer: a backend that reads no host fact refuses the request
    // explicitly instead of inventing a fact set, and it is never `budget` or a state value.
    let backend = FixedBackend::new();
    let args = LimitsArgs {
        unit: String::from("dev.slice"),
    };
    assert_eq!(backend.resource_limits(&args), Err(LimitsRefusal::Internal));
}

#[test]
fn the_reply_bytes_are_the_wire_contract() {
    let mut rig = Rig::new(Level::Observer);
    let line = rig.request(&request_line(2, "dev.slice"));
    assert_eq!(
        line,
        concat!(
            "{\"ok\":true,\"corr\":2,\"result\":{",
            "\"unit\":\"dev.slice\",\"control_group\":\"/dev.slice\",\"slices\":[",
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
            "\"avg300\":{\"value\":0,\"state\":\"value\"}}}}},",
            "{\"unit\":\"-.slice\",\"control_group\":\"/\",",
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
            "\"avg300\":{\"value\":0,\"state\":\"value\"}}}}}]}}"
        )
    );
}

#[test]
fn each_request_refusal_reaches_the_client_as_its_own_code() {
    for (unit, code) in [
        ("unknown.slice", Code::UnitUnresolvable),
        ("unloaded.slice", Code::UnitNotLoaded),
        ("relative.slice", Code::CgroupPathNotAbsolute),
        ("inactive.slice", Code::UnitNotRunning),
    ] {
        let mut rig = Rig::new(Level::Observer);
        let line = rig.request(&request_line(2, unit));
        let prefix = format!(
            "{{\"ok\":false,\"corr\":2,\"error\":{{\"code\":\"{}\"",
            code.name()
        );
        assert!(line.starts_with(&prefix), "{unit}: {line}");
        // `budget` never stands for a unit-resolution failure (WIRE §4.13).
        assert!(!line.contains("\"budget\""), "{unit}: {line}");
        assert!(!line.contains("\"pool\""), "{unit}: {line}");
    }
}

#[test]
fn a_schema_defect_is_bad_request_on_the_frame_corr_and_keeps_the_connection() {
    let mut rig = Rig::new(Level::Observer);
    let line = rig.request("{\"verb\":\"resource-limits\",\"corr\":2,\"args\":{\"unit\":1}}");
    assert!(line.contains("\"code\":\"bad-request\""), "{line}");
    assert!(line.contains("\"detail\":{\"key\":\"unit\"}"), "{line}");
    // The connection stays usable: the next well-formed request is answered.
    let next = rig.request(&request_line(3, "dev.slice"));
    assert!(
        next.starts_with("{\"ok\":true,\"corr\":3,\"result\":{"),
        "{next}"
    );
}

#[test]
fn every_constructor_names_one_legal_leaf() {
    // WIRE §4.13: the state is `"value"` exactly when there is a value. The illegal pair an
    // earlier `Fact { value, state }` literal could build (a `Value` state with no value) now
    // has no field to write and no constructor to name it, so this test pins the remaining
    // surface: every constructor produces one of the two legal shapes.
    let leaves = [
        Fact::u64(1),
        Fact::f64(2.5),
        Fact::f64(f64::NAN),
        Fact::max(),
        Fact::unsupported(),
        Fact::not_implemented(),
        Fact::unknown(),
    ];
    for fact in leaves {
        match fact.state() {
            FactState::Value => assert!(
                !matches!(fact.value(), FactValue::Null),
                "a readable leaf carries a value: {fact:?}"
            ),
            state => assert!(
                matches!(fact.value(), FactValue::Null),
                "{state:?} carries no value: {fact:?}"
            ),
        }
    }
}

#[test]
fn the_encoder_keeps_max_and_states_distinct() {
    let mut facts = facts();
    facts.slices[0].memory.max = Fact::max();
    facts.slices[0].memory.high = Fact::unknown();
    facts.slices[1].cpu.max.quota = Fact::not_implemented();
    let json = resource_limits::result_json(&facts);
    assert!(json.contains("\"max\":{\"value\":\"max\",\"state\":\"value\"}"));
    assert!(json.contains("\"high\":{\"value\":null,\"state\":\"unknown\"}"));
    assert!(json.contains("\"quota\":{\"value\":null,\"state\":\"not-implemented\"}"));
    // `"max"` is never rewritten into a number a consumer would compare as a quota.
    assert!(!json.contains("\"value\":18446744073709551615"));
}
