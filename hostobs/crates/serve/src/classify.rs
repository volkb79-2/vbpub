//! The request precedence function (design R11, WIRE.md section 4.2): one pure function that
//! turns a request frame or line into a [`Dispatch`] or a [`Refusal`].
//!
//! The order is fixed, the first failing step wins:
//!
//! 1. the frame type is not REQ: `bad-frame`, `corr` 0, fatal (binary mode only);
//! 2. the frame `corr` is 0 or already in use: `bad-frame`, `corr` 0, fatal (binary mode
//!    only);
//! 3. `check_req` fails: `bad-request` on the frame `corr` (binary) or on the `corr` recovered
//!    under R12 (JSON), `detail.key` from the envelope error under R14;
//! 4. binary mode before `hello`: a verb other than `hello` is `hello-required` on its own
//!    `corr`; `hello` with a `corr` other than 1 is `bad-frame`, `corr` 0 (R9);
//! 5. the verb is not in the table or is reserved: `unknown-verb`;
//! 6. the level does not know the verb: `forbidden`;
//! 7. `hello` when the connection is `Ready` (either mode): `bad-request`, key `verb` (R8);
//! 8. retired (D-W51: JSON mode never reaches a block level, see mode detection);
//! 9. the verb is known but not served at this level by this package: `unknown-verb`;
//! 10. a one-block verb (`current`, `snapshot_at`) while the connection's Query pool holds
//!     unwritten blocks: `too-many-requests` (other verbs are never refused by it);
//! 11. the argument schema (`hello`, `status`, `current`, `subscribe`, `unsubscribe`, `annotate`,
//!     `events`, `spans`, `snapshot_at`, `series_batch`, `procs`):
//!     `bad-request` with the schema path, or, for a JSON-mode `hello` with a `proto.major`
//!     other than 1, `unsupported-version` (fatal, R8); a binary `hello.proto` must equal the
//!     client's own prefix (R7).
//!
//! In JSON mode there are no frames, so steps 1 and 2 do not apply and the `frame_type` and
//! `corr` of the [`Query`] are ignored; JSON mode has no `hello` gate here (the first line is
//! the connection state machine's rule, R8). The function reads no clock and keeps no state.

use hostobs_proto::envelope::{check_req, members, EnvelopeError, Kind};
use hostobs_proto::frame::{FrameType, PROTO_MINOR};

use crate::args::{self, bounded_key, HelloArgs, SubscribeArgs};
use crate::backend::{AnnotateArgs, Caps, EventsArgs, SpansArgs};
use crate::codes::{Code, Detail};
use crate::limits::{IntervalRule, Level};
use crate::selection::Selection;
use crate::verbs::{find, serves, Verb};

/// The only protocol major version the probe serves.
pub const SERVER_MAJOR: u16 = 1;

/// The first protocol minor that accepts the `cgroup_id` selector.
const CGROUP_ID_MINOR: u16 = 2;

/// The `corr` the first request of a binary connection must carry.
pub const HELLO_CORR: u32 = 1;

/// The verb every connection starts with.
const HELLO: &str = "hello";

/// How the connection speaks.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Mode {
    /// Frames with a 12-byte header.
    Binary,
    /// One JSON object per line.
    Json,
}

/// Whether `hello` has been answered.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Phase {
    /// No successful `hello` yet.
    BeforeHello,
    /// `hello` was answered.
    Ready,
}

/// The client's own 8-byte prefix versions (binary mode).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Prefix {
    /// The client's major version.
    pub major: u16,
    /// The client's highest minor version C.
    pub minor: u16,
}

/// The connection facts that join the pure precedence after the verb table.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ConnFacts {
    /// The optional sources the serving backend answers from (WIRE.md section 4.4). Its
    /// default is empty: nothing is declared, so no optional verb is answerable until a
    /// backend supplies its own set. A test that asks a query verb names the set it means.
    pub caps: Caps,
    /// The binary frame `corr` is a live subscription.
    pub corr_in_use: bool,
    /// The connection's Query pool holds at least one unwritten block.
    pub query_occupied: bool,
    /// The intervals accepted by the connection's level.
    pub interval: IntervalRule,
    /// The negotiated protocol minor (the history subject-section bound).
    pub minor: u16,
    /// The configured per-page block bound.
    pub max_page_blocks: u32,
    /// Whether this connection serves the operator level (the `cmdline` gate).
    pub operator: bool,
}

/// The default is a **source-less** connection: [`Caps::NONE`], so no optional verb is
/// answerable. That is not a neutral fixture. A test that calls [`classify_with`] with a bare
/// `default()` silently measures the backend's availability rule instead of the step it
/// names — two fix rounds in this module came from exactly that — and nothing in the result
/// says which happened. A test that is not about an *absent* source starts from
/// `ConnFacts::capable` and overrides only what it measures; a test that does want the
/// source-less answer names [`Caps::NONE`] explicitly.
impl Default for ConnFacts {
    fn default() -> Self {
        ConnFacts {
            caps: Caps::NONE,
            corr_in_use: false,
            query_occupied: false,
            interval: IntervalRule::default(),
            minor: 0,
            max_page_blocks: 64,
            operator: false,
        }
    }
}

impl ConnFacts {
    /// The facts of a fully capable backend: every optional source installed, everything else
    /// at its default. A test that measures a step other than the availability rule starts
    /// here, so "this backend holds the source" is a fixture fact rather than an accident of
    /// an unset field.
    #[cfg(test)]
    #[must_use]
    pub(crate) fn capable() -> ConnFacts {
        ConnFacts {
            caps: Caps::ALL,
            ..ConnFacts::default()
        }
    }
}

/// One request to classify.
#[derive(Clone, Copy, Debug)]
pub struct Query<'a> {
    /// The frame type (binary mode; ignored in JSON mode).
    pub frame_type: FrameType,
    /// The frame `corr` (binary mode; ignored in JSON mode, where the payload carries it).
    pub corr: u32,
    /// The connection mode.
    pub mode: Mode,
    /// Whether `hello` was answered.
    pub phase: Phase,
    /// The serving level.
    pub level: Level,
    /// The client's prefix (binary mode; `hello.proto` must equal it).
    pub prefix: Prefix,
    /// The frame payload or the line without its `\n`.
    pub payload: &'a [u8],
}

/// The checked call.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Call {
    /// `hello` with its checked arguments.
    Hello(HelloArgs),
    /// `status` (no arguments).
    Status,
    /// `current` with its checked selection.
    Current(Selection),
    /// `subscribe` with its checked selection and interval.
    Subscribe(SubscribeArgs),
    /// `unsubscribe` with its checked subscription corr.
    Unsubscribe(u32),
    /// `annotate` with its checked event fields.
    Annotate(AnnotateArgs),
    /// `events` with its checked page request.
    Events(EventsArgs),
    /// `spans` with its checked page request.
    Spans(SpansArgs),
    /// `snapshot_at` with its checked typed request.
    Snapshot(crate::query::SnapshotArgs),
    /// `series_batch` with its checked page arguments.
    Series(crate::query::SeriesArgs),
    /// `procs` with its checked page arguments.
    Procs(crate::query::ProcsArgs),
    /// `resource-limits` with its checked unit name.
    ResourceLimits(crate::resource_limits::LimitsArgs),
}

/// A request that passed every check.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Dispatch {
    /// The `corr` the reply carries.
    pub corr: u32,
    /// The call to execute.
    pub call: Call,
}

/// A request the server refuses.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Refusal {
    /// The wire code.
    pub code: Code,
    /// The `corr` of the error reply (0 when none can be trusted).
    pub corr: u32,
    /// The bounded `detail` of the error envelope.
    pub detail: Detail,
}

impl Refusal {
    /// Whether the refusal closes the connection.
    #[must_use]
    pub const fn fatal(&self) -> bool {
        self.code.fatal()
    }
}

fn refuse(code: Code, corr: u32) -> Refusal {
    Refusal {
        code,
        corr,
        detail: Detail::Empty,
    }
}

fn refuse_key(code: Code, corr: u32, path: &str) -> Refusal {
    Refusal {
        code,
        corr,
        detail: Detail::key(path),
    }
}

/// The `bad-request` for an argument defect: the schema path of the member.
fn bad_args(corr: u32, error: &args::ArgError) -> Refusal {
    refuse_key(Code::BadRequest, corr, &error.key)
}

/// Apply the selector feature gate after the full argument schema (request step 11).
/// JSON has no BLK verbs; `current` and `subscribe` fail the level gate before this check.
fn cgroup_id_feature(query: &Query<'_>, corr: u32, selection: &Selection) -> Result<(), Refusal> {
    let uses_cgroup_id = selection
        .entities()
        .iter()
        .any(|entity| matches!(entity, crate::selection::Sel::CgroupId { .. }));
    let negotiated_minor = query.prefix.minor.min(PROTO_MINOR);
    if uses_cgroup_id && negotiated_minor < CGROUP_ID_MINOR {
        return Err(Refusal {
            code: Code::UnsupportedFeature,
            corr,
            detail: Detail::Feature("cgroup_id"),
        });
    }
    Ok(())
}

/// The `detail.key` of an envelope defect (R14).
fn envelope_key(payload: &[u8], error: &EnvelopeError) -> String {
    let echoed = |key: &core::ops::Range<usize>| {
        let name = payload.get(key.clone()).unwrap_or_default();
        bounded_key(name).unwrap_or_default().to_string()
    };
    match error {
        EnvelopeError::Json => String::new(),
        EnvelopeError::MissingKey(name) | EnvelopeError::WrongType(name) => String::from(*name),
        EnvelopeError::DuplicateKey { key } | EnvelopeError::UnknownKey { key } => echoed(key),
    }
}

/// The `corr` of a JSON line that failed `check_req` (R12): echoed only when the members read
/// and `corr` is one exact u32 other than 0, else 0.
fn recovered_corr(payload: &[u8]) -> u32 {
    let Ok(found) = members(payload) else {
        return 0;
    };
    let corr_key = b"corr".as_slice();
    let member = found
        .iter()
        .find(|member| payload.get(member.key.clone()) == Some(corr_key));
    let Some(member) = member else {
        return 0;
    };
    if member.kind != Kind::Number {
        return 0;
    }
    payload
        .get(member.value.clone())
        .and_then(|text| core::str::from_utf8(text).ok())
        .and_then(|text| text.parse::<u32>().ok())
        .unwrap_or_default()
}

/// Steps 1 and 2: the frame itself (binary mode).
fn frame_gate(query: &Query<'_>, facts: &ConnFacts) -> Result<(), Refusal> {
    if query.frame_type != FrameType::Req || query.corr == 0 || facts.corr_in_use {
        return Err(refuse(Code::BadFrame, 0));
    }
    Ok(())
}

/// Steps 4 to 9: the verb row, or the refusal.
fn verb_gate(query: &Query<'_>, corr: u32, name: &[u8]) -> Result<&'static Verb, Refusal> {
    let binary = query.mode == Mode::Binary;
    let hello = name == HELLO.as_bytes();
    if binary && query.phase == Phase::BeforeHello {
        if !hello {
            return Err(refuse(Code::HelloRequired, corr));
        }
        if corr != HELLO_CORR {
            return Err(refuse(Code::BadFrame, 0));
        }
    }
    let verb = match find(name) {
        Some(row) if !row.reserved => row,
        _ => return Err(refuse(Code::UnknownVerb, corr)),
    };
    if !verb.at(query.level) {
        return Err(refuse(Code::Forbidden, corr));
    }
    if hello && query.phase == Phase::Ready {
        return Err(refuse_key(Code::BadRequest, corr, "verb"));
    }
    Ok(verb)
}

/// Step 10 for `hello`: the schema, then the version rules.
fn hello_call(query: &Query<'_>, corr: u32, text: &[u8]) -> Result<Call, Refusal> {
    let hello = match args::hello(text) {
        Ok(hello) => hello,
        Err(error) => return Err(bad_args(corr, &error)),
    };
    match query.mode {
        Mode::Json => {
            if hello.major != SERVER_MAJOR {
                return Err(refuse(Code::UnsupportedVersion, corr));
            }
        }
        Mode::Binary => {
            if hello.major != query.prefix.major {
                return Err(refuse_key(Code::BadRequest, corr, "proto.major"));
            }
            if hello.minor != query.prefix.minor {
                return Err(refuse_key(Code::BadRequest, corr, "proto.minor"));
            }
        }
    }
    Ok(Call::Hello(hello))
}

/// Step 10: the argument schema of the served verb.
fn call_of(
    query: &Query<'_>,
    corr: u32,
    verb: &Verb,
    text: &[u8],
    facts: &ConnFacts,
) -> Result<Call, Refusal> {
    match verb.name {
        HELLO => hello_call(query, corr, text),
        "status" => match args::status(text) {
            Ok(()) => Ok(Call::Status),
            Err(error) => Err(bad_args(corr, &error)),
        },
        "current" => match args::current(text) {
            Ok(selection) => {
                cgroup_id_feature(query, corr, &selection)?;
                Ok(Call::Current(selection))
            }
            Err(error) => Err(bad_args(corr, &error)),
        },
        "subscribe" => match args::subscribe(text, facts.interval) {
            Ok(subscribe) => {
                cgroup_id_feature(query, corr, &subscribe.selection)?;
                Ok(Call::Subscribe(subscribe))
            }
            Err(error) => Err(bad_args(corr, &error)),
        },
        "unsubscribe" => match args::unsubscribe(text) {
            Ok(sub) => Ok(Call::Unsubscribe(sub)),
            Err(error) => Err(bad_args(corr, &error)),
        },
        "annotate" => match args::annotate(text) {
            Ok(args) => Ok(Call::Annotate(args)),
            Err(error) => Err(bad_args(corr, &error)),
        },
        "events" => match args::events(text) {
            Ok(args) => Ok(Call::Events(args)),
            Err(error) => Err(bad_args(corr, &error)),
        },
        "spans" => match args::spans(text) {
            Ok(args) => Ok(Call::Spans(args)),
            Err(error) => Err(bad_args(corr, &error)),
        },
        "snapshot_at" => match crate::query::parse_snapshot(text) {
            Ok(snapshot) => Ok(Call::Snapshot(snapshot)),
            Err(error) => Err(bad_args(corr, &error)),
        },
        "series_batch" => match crate::query::parse_series(text, facts.max_page_blocks) {
            Ok(_series) if facts.minor == 0 => Err(Refusal {
                code: Code::UnsupportedFeature,
                corr,
                detail: Detail::Feature("subject"),
            }),
            Ok(series) => Ok(Call::Series(series)),
            Err(error) => Err(bad_args(corr, &error)),
        },
        "resource-limits" => match crate::resource_limits::args(text) {
            Ok(args) => Ok(Call::ResourceLimits(args)),
            Err(error) => Err(bad_args(corr, &error)),
        },
        "procs" => match crate::query::parse_procs(text, facts.operator) {
            Ok(procs) => Ok(Call::Procs(procs)),
            Err(crate::query::ProcsArgError::Bad(error)) => Err(bad_args(corr, &error)),
            Err(crate::query::ProcsArgError::ForbiddenCmdline) => {
                Err(refuse(Code::Forbidden, corr))
            }
        },
        // Unreachable while `verb_gate` passes only served verbs with a schema here: a served
        // verb without one is a server defect, never the client's `unknown-verb`.
        _ => Err(refuse(Code::Internal, corr)),
    }
}

/// Whether `verb` answers one block in a single turn (WIRE.md section 5.1).
fn one_block(verb: &Verb) -> bool {
    matches!(verb.name, "current" | "snapshot_at")
}

/// Step 10 after the served check. A one-block request is refused with `too-many-requests`
/// while the connection's Query pool holds unwritten blocks; subscriptions and JSON-shaped
/// requests remain answerable.
fn call_after_served(
    query: &Query<'_>,
    corr: u32,
    verb: &Verb,
    text: &[u8],
    facts: &ConnFacts,
) -> Result<Call, Refusal> {
    if query.mode == Mode::Binary && facts.query_occupied && one_block(verb) {
        return Err(refuse(Code::TooManyRequests, corr));
    }
    call_of(query, corr, verb, text, facts)
}

/// Classify one request (module doc: the precedence list) for a source-less connection.
///
/// The facts are [`ConnFacts::default`], so an optional verb answers `unknown-verb`: this is
/// the convenience for tests that do not measure availability. A test that measures anything
/// else passes [`classify_with`] with `ConnFacts::capable`.
///
/// # Errors
///
/// A [`Refusal`]; [`Refusal::fatal`] says whether the connection closes.
pub fn classify(query: &Query<'_>) -> Result<Dispatch, Refusal> {
    classify_with(query, &ConnFacts::default())
}

/// Classify one request with the connection's live `corr`, Query pool and interval facts.
/// Callers never pass a JSON query at a block level (D-W51, mode detection); debug builds
/// assert it.
///
/// # Errors
///
/// A [`Refusal`]; [`Refusal::fatal`] says whether the connection closes.
pub fn classify_with(query: &Query<'_>, facts: &ConnFacts) -> Result<Dispatch, Refusal> {
    debug_assert!(!(query.mode == Mode::Json && query.level.serves_blocks()));
    let binary = query.mode == Mode::Binary;
    if binary {
        frame_gate(query, facts)?;
    }
    let req = match check_req(query.payload, !binary) {
        Ok(req) => req,
        Err(error) => {
            let corr = if binary {
                query.corr
            } else {
                recovered_corr(query.payload)
            };
            let path = envelope_key(query.payload, &error);
            return Err(refuse_key(Code::BadRequest, corr, &path));
        }
    };
    let corr = if binary {
        query.corr
    } else {
        req.corr.unwrap_or_default()
    };
    let name = query.payload.get(req.verb.clone()).unwrap_or_default();
    let verb = verb_gate(query, corr, name)?;
    // Step 9, one decision with `hello.verbs` (WIRE.md section 4.2): the level knows the
    // verb (`verb_gate` already refused a wrong level `forbidden`), but this build does not
    // serve it at that level or this backend does not hold the source its answer needs.
    if !serves(verb, query.level, facts.caps) {
        return Err(refuse(Code::UnknownVerb, corr));
    }
    let text = query.payload.get(req.args.clone()).unwrap_or_default();
    let call = call_after_served(query, corr, verb, text, facts)?;
    Ok(Dispatch { corr, call })
}

#[cfg(test)]
mod tests {
    use super::{
        call_after_served, call_of, classify, classify_with, one_block, Call, ConnFacts, Dispatch,
        EventsArgs, Mode, Phase, Prefix, Query, Refusal, SpansArgs, HELLO_CORR, SERVER_MAJOR,
    };
    use crate::args::HelloArgs;
    use crate::backend::Caps;
    use crate::codes::{Code, Detail};
    use crate::limits::{IntervalRule, Level};
    use crate::verbs::{find, Shape};
    use hostobs_proto::frame::FrameType;

    const HELLO_ARGS: &str = "{\"client\":\"t\",\"proto\":{\"major\":1,\"minor\":2}}";

    fn prefix(major: u16, minor: u16) -> Prefix {
        Prefix { major, minor }
    }

    fn binary(payload: &[u8]) -> Query<'_> {
        Query {
            frame_type: FrameType::Req,
            corr: 5,
            mode: Mode::Binary,
            phase: Phase::Ready,
            level: Level::Observe,
            prefix: prefix(1, 2),
            payload,
        }
    }

    fn json(payload: &[u8]) -> Query<'_> {
        Query {
            mode: Mode::Json,
            corr: 0,
            level: Level::Control,
            ..binary(payload)
        }
    }

    fn req(verb: &str, args: &str) -> String {
        format!("{{\"verb\":\"{verb}\",\"args\":{args}}}")
    }

    fn line(verb: &str, args: &str, corr: u32) -> String {
        format!("{{\"verb\":\"{verb}\",\"args\":{args},\"corr\":{corr}}}")
    }

    fn hello_with(major: u32, minor: u32) -> String {
        let proto = format!("{{\"major\":{major},\"minor\":{minor}}}");
        format!("{{\"client\":\"t\",\"proto\":{proto}}}")
    }

    fn refused(query: &Query<'_>) -> Refusal {
        classify(query).expect_err("refused")
    }

    fn dispatched(query: &Query<'_>) -> Dispatch {
        classify(query).expect("dispatched")
    }

    fn status_dispatch(corr: u32) -> Dispatch {
        Dispatch {
            corr,
            call: Call::Status,
        }
    }

    fn key(path: &str) -> Detail {
        Detail::Key(path.to_string())
    }

    fn assert_refusal(query: &Query<'_>, code: Code, corr: u32, detail: &Detail) {
        let refusal = refused(query);
        assert_eq!(refusal.code, code, "{refusal:?}");
        assert_eq!(refusal.corr, corr, "{refusal:?}");
        assert_eq!(&refusal.detail, detail, "{refusal:?}");
        assert_eq!(refusal.fatal(), code.fatal());
    }

    fn assert_plain(query: &Query<'_>, code: Code, corr: u32) {
        assert_refusal(query, code, corr, &Detail::Empty);
    }

    fn with_key(name: &str) -> String {
        format!("{{\"verb\":\"status\",\"args\":{{}},\"{name}\":1}}")
    }

    fn before_hello(payload: &[u8]) -> Query<'_> {
        Query {
            phase: Phase::BeforeHello,
            corr: HELLO_CORR,
            ..binary(payload)
        }
    }

    // ---- the accepted shapes

    #[test]
    fn a_status_request_dispatches_in_both_modes() {
        let text = req("status", "{}");
        let done = dispatched(&binary(text.as_bytes()));
        assert_eq!(done, status_dispatch(5));
        let text = line("status", "{}", 9);
        let done = dispatched(&json(text.as_bytes()));
        assert_eq!(done, status_dispatch(9));
    }

    #[test]
    fn a_hello_dispatches_with_its_arguments() {
        let text = req("hello", HELLO_ARGS);
        let query = Query {
            corr: HELLO_CORR,
            ..before_hello(text.as_bytes())
        };
        let done = dispatched(&query);
        assert_eq!(done.corr, 1);
        match done.call {
            Call::Hello(hello) => {
                assert_eq!(hello.client, "t");
                assert_eq!((hello.major, hello.minor), (1, 2));
            }
            _ => panic!("status"),
        }
    }

    // ---- step 1: the frame type

    #[test]
    fn step_1_a_frame_that_is_not_a_request_is_bad_frame() {
        let text = req("status", "{}");
        for frame_type in [FrameType::Rep, FrameType::Evt, FrameType::End] {
            let query = Query {
                frame_type,
                ..binary(text.as_bytes())
            };
            assert_refusal(&query, Code::BadFrame, 0, &Detail::Empty);
            assert!(refused(&query).fatal());
        }
    }

    #[test]
    fn step_1_beats_step_3_and_step_4() {
        let query = Query {
            frame_type: FrameType::Rep,
            ..binary(b"garbage")
        };
        assert_refusal(&query, Code::BadFrame, 0, &Detail::Empty);
        let text = req("status", "{}");
        let query = Query {
            frame_type: FrameType::Evt,
            ..before_hello(text.as_bytes())
        };
        assert_refusal(&query, Code::BadFrame, 0, &Detail::Empty);
    }

    #[test]
    fn step_1_does_not_apply_in_json_mode() {
        let text = line("status", "{}", 3);
        let query = Query {
            frame_type: FrameType::Rep,
            ..json(text.as_bytes())
        };
        assert_eq!(dispatched(&query).corr, 3);
    }

    // ---- step 2: corr 0

    #[test]
    fn step_2_a_binary_corr_of_zero_is_bad_frame() {
        let text = req("status", "{}");
        let query = Query {
            corr: 0,
            ..binary(text.as_bytes())
        };
        assert_refusal(&query, Code::BadFrame, 0, &Detail::Empty);
    }

    #[test]
    fn step_2_beats_step_3_and_step_4() {
        let query = Query {
            corr: 0,
            ..binary(b"{")
        };
        assert_refusal(&query, Code::BadFrame, 0, &Detail::Empty);
        let text = req("status", "{}");
        let query = Query {
            corr: 0,
            ..before_hello(text.as_bytes())
        };
        assert_refusal(&query, Code::BadFrame, 0, &Detail::Empty);
    }

    // ---- step 3: check_req

    #[test]
    fn step_3_a_defective_payload_is_bad_request_on_the_frame_corr() {
        let query = binary(b"not json");
        assert_refusal(&query, Code::BadRequest, 5, &key(""));
        assert!(!refused(&query).fatal());
        let query = binary(b"{\"verb\":\"status\"}");
        assert_refusal(&query, Code::BadRequest, 5, &key("args"));
        let query = binary(b"{\"verb\":7,\"args\":{}}");
        assert_refusal(&query, Code::BadRequest, 5, &key("verb"));
        let query = binary(b"{\"args\":{}}");
        assert_refusal(&query, Code::BadRequest, 5, &key("verb"));
        let query = binary(b"{\"verb\":\"status\",\"args\":[]}");
        assert_refusal(&query, Code::BadRequest, 5, &key("args"));
    }

    #[test]
    fn step_3_a_corr_key_in_a_binary_payload_is_an_unknown_key() {
        let text = line("status", "{}", 4);
        let query = binary(text.as_bytes());
        assert_refusal(&query, Code::BadRequest, 5, &key("corr"));
    }

    #[test]
    fn step_3_beats_step_4_and_step_5() {
        let query = Query {
            payload: b"{\"verb\":\"status\"}",
            ..before_hello(b"")
        };
        assert_refusal(&query, Code::BadRequest, 1, &key("args"));
        let query = binary(b"{\"verb\":\"nope\"}");
        assert_refusal(&query, Code::BadRequest, 5, &key("args"));
    }

    #[test]
    fn step_3_names_a_duplicate_and_an_unknown_key_when_bounded() {
        let query = binary(b"{\"verb\":\"status\",\"args\":{},\"verb\":\"x\"}");
        assert_refusal(&query, Code::BadRequest, 5, &key("verb"));
        let query = binary(b"{\"verb\":\"status\",\"args\":{},\"uid\":0}");
        assert_refusal(&query, Code::BadRequest, 5, &key("uid"));
        let long = "k".repeat(64);
        let text = format!("{{\"verb\":\"status\",\"args\":{{}},\"{long}\":0}}");
        let query = binary(text.as_bytes());
        assert_refusal(&query, Code::BadRequest, 5, &key(&long));
    }

    #[test]
    fn step_3_stops_at_the_parent_for_an_unbounded_key() {
        let long = "k".repeat(65);
        let text = format!("{{\"verb\":\"status\",\"args\":{{}},\"{long}\":0}}");
        assert_refusal(&binary(text.as_bytes()), Code::BadRequest, 5, &key(""));
        let huge = "k".repeat(30_000);
        let text = format!("{{\"verb\":\"status\",\"args\":{{}},\"{huge}\":0}}");
        let refusal = refused(&binary(text.as_bytes()));
        assert_eq!(refusal.detail, key(""));
        let spaced = "{\"verb\":\"status\",\"args\":{},\"a b\":0}";
        assert_refusal(&binary(spaced.as_bytes()), Code::BadRequest, 5, &key(""));
        let slash = char::from(0x5c);
        let text = with_key(&format!("v{slash}u0065rb"));
        assert_refusal(&binary(text.as_bytes()), Code::BadRequest, 5, &key(""));
    }

    #[test]
    fn step_3_refuses_a_verb_that_spells_itself_with_an_escape() {
        let slash = char::from(0x5c);
        let text = format!("{{\"verb\":\"sta{slash}u0074us\",\"args\":{{}}}}");
        assert_refusal(&binary(text.as_bytes()), Code::BadRequest, 5, &key("verb"));
    }

    // ---- R12: the JSON corr

    #[test]
    fn r12_a_defective_line_echoes_one_exact_nonzero_corr() {
        let text = "{\"verb\":7,\"args\":{},\"corr\":9}";
        assert_refusal(&json(text.as_bytes()), Code::BadRequest, 9, &key("verb"));
        let text = "{\"verb\":\"status\",\"args\":{},\"corr\":4,\"x\":1}";
        assert_refusal(&json(text.as_bytes()), Code::BadRequest, 4, &key("x"));
        let text = "{\"verb\":\"status\",\"args\":{},\"corr\":4294967295,\"x\":1}";
        let max = u32::MAX;
        assert_refusal(&json(text.as_bytes()), Code::BadRequest, max, &key("x"));
    }

    #[test]
    fn r12_otherwise_the_corr_is_zero() {
        let cases = [
            "{\"verb\":\"status\",\"args\":{},\"corr\":0}",
            "{\"verb\":\"status\",\"args\":{},\"corr\":\"4\"}",
            "{\"verb\":\"status\",\"args\":{},\"corr\":4294967296}",
            "{\"verb\":\"status\",\"args\":{},\"corr\":1.5}",
            "{\"verb\":\"status\",\"args\":{},\"corr\":1e2}",
            "{\"verb\":\"status\",\"args\":{},\"corr\":-1}",
            "{\"verb\":\"status\",\"args\":{},\"corr\":4,\"corr\":4}",
            "{\"verb\":\"status\",\"args\":{}}",
            "{\"verb\":\"status\",\"corr\":5",
            "garbage",
        ];
        for text in cases {
            let refusal = refused(&json(text.as_bytes()));
            assert_eq!(refusal.code, Code::BadRequest, "{text}");
            assert_eq!(refusal.corr, 0, "{text}");
            assert!(!refusal.fatal(), "{text}");
        }
    }

    #[test]
    fn r12_a_json_corr_of_zero_is_bad_request_key_corr_and_not_fatal() {
        let text = line("status", "{}", 0);
        assert_refusal(&json(text.as_bytes()), Code::BadRequest, 0, &key("corr"));
    }

    #[test]
    fn r12_a_missing_corr_is_bad_request_key_corr() {
        let text = req("status", "{}");
        assert_refusal(&json(text.as_bytes()), Code::BadRequest, 0, &key("corr"));
    }

    #[test]
    fn r12_a_json_defect_wins_the_key_in_member_order() {
        let text = "{\"verb\":\"status\",\"args\":{},\"corr\":\"x\"}";
        assert_refusal(&json(text.as_bytes()), Code::BadRequest, 0, &key("corr"));
        let text = "{\"verb\":1,\"args\":{},\"corr\":0}";
        assert_refusal(&json(text.as_bytes()), Code::BadRequest, 0, &key("verb"));
    }

    // ---- step 4: the hello gate (binary)

    #[test]
    fn step_4_a_verb_before_hello_is_hello_required_on_its_corr() {
        let text = req("status", "{}");
        let query = Query {
            corr: 7,
            ..before_hello(text.as_bytes())
        };
        assert_refusal(&query, Code::HelloRequired, 7, &Detail::Empty);
        assert!(refused(&query).fatal());
    }

    #[test]
    fn step_4_hello_on_another_corr_is_bad_frame_corr_zero() {
        let text = req("hello", HELLO_ARGS);
        for corr in [2, 5, u32::MAX] {
            let query = Query {
                corr,
                ..before_hello(text.as_bytes())
            };
            assert_refusal(&query, Code::BadFrame, 0, &Detail::Empty);
        }
    }

    #[test]
    fn step_4_beats_step_5_and_step_6() {
        let text = req("nope", "{}");
        let query = Query {
            corr: 3,
            ..before_hello(text.as_bytes())
        };
        assert_refusal(&query, Code::HelloRequired, 3, &Detail::Empty);
        let text = req("gc", "{}");
        let query = Query {
            corr: 3,
            ..before_hello(text.as_bytes())
        };
        assert_refusal(&query, Code::HelloRequired, 3, &Detail::Empty);
        let text = req("annotate", "{}");
        let query = Query {
            corr: 3,
            ..before_hello(text.as_bytes())
        };
        assert_refusal(&query, Code::HelloRequired, 3, &Detail::Empty);
    }

    #[test]
    fn step_4_beats_step_10() {
        let text = req("hello", "{\"x\":1}");
        let query = Query {
            corr: 2,
            ..before_hello(text.as_bytes())
        };
        assert_refusal(&query, Code::BadFrame, 0, &Detail::Empty);
    }

    #[test]
    fn step_4_json_mode_has_no_hello_gate() {
        let text = line("status", "{}", 2);
        let query = Query {
            phase: Phase::BeforeHello,
            ..json(text.as_bytes())
        };
        assert_eq!(dispatched(&query).call, Call::Status);
        let text = line("hello", HELLO_ARGS, 2);
        let query = Query {
            phase: Phase::BeforeHello,
            ..json(text.as_bytes())
        };
        assert_eq!(dispatched(&query).corr, 2);
    }

    // ---- step 5: the table and the reserved verbs

    #[test]
    fn step_5_an_unknown_or_reserved_verb_is_unknown_verb() {
        let spelled = ["nope", "", "Status", "status ", "session.watch"];
        let reserved = ["gc", "reload", "export"];
        for verb in spelled.iter().chain(reserved.iter()) {
            let text = req(verb, "{}");
            let query = Query {
                level: Level::Control,
                ..binary(text.as_bytes())
            };
            assert_refusal(&query, Code::UnknownVerb, 5, &Detail::Empty);
        }
    }

    #[test]
    fn step_5_beats_step_6() {
        let text = req("gc", "{}");
        assert_plain(&binary(text.as_bytes()), Code::UnknownVerb, 5);
        let text = line("export", "{}", 6);
        let query = Query {
            level: Level::Control,
            ..json(text.as_bytes())
        };
        assert_refusal(&query, Code::UnknownVerb, 6, &Detail::Empty);
    }

    #[test]
    fn step_5_never_looks_inside_the_args_of_an_unknown_verb() {
        let text = req("nope", "{\"a\":1,\"a\":2}");
        assert_plain(&binary(text.as_bytes()), Code::UnknownVerb, 5);
    }

    // ---- step 6: the level

    #[test]
    fn step_6_a_verb_the_level_does_not_know_is_forbidden() {
        let text = req("annotate", "{}");
        assert_refusal(&binary(text.as_bytes()), Code::Forbidden, 5, &Detail::Empty);
        let text = req("status", "{}");
        let query = Query {
            level: Level::Observer,
            ..binary(text.as_bytes())
        };
        assert_refusal(&query, Code::Forbidden, 5, &Detail::Empty);
        let text = req("current", "{}");
        let query = Query {
            level: Level::Observer,
            ..binary(text.as_bytes())
        };
        assert_refusal(&query, Code::Forbidden, 5, &Detail::Empty);
    }

    #[test]
    fn annotate_is_served_only_at_observer_and_unknown_at_control() {
        let args = r#"{"kind":"point","name":"run","key":null,"ctx":{},"outcome":null,"code":null,"attrs":{}}"#;
        let observer_line = line("annotate", args, 2);
        let query = Query {
            level: Level::Observer,
            ..json(observer_line.as_bytes())
        };
        assert!(matches!(dispatched(&query).call, Call::Annotate(_)));

        for level in [Level::Observe, Level::Operator] {
            let text = req("annotate", args);
            let query = Query {
                level,
                ..binary(text.as_bytes())
            };
            assert_refusal(&query, Code::Forbidden, 5, &Detail::Empty);
        }

        let control_line = line("annotate", args, 2);
        let query = Query {
            level: Level::Control,
            ..json(control_line.as_bytes())
        };
        assert_refusal(&query, Code::UnknownVerb, 2, &Detail::Empty);
    }

    #[test]
    fn step_6_beats_step_9_and_step_10() {
        let text = line("current", "{}", 8);
        let query = Query {
            level: Level::Observer,
            ..json(text.as_bytes())
        };
        assert_refusal(&query, Code::Forbidden, 8, &Detail::Empty);
        let text = req("status", "{\"x\":1}");
        let query = Query {
            level: Level::Observer,
            ..binary(text.as_bytes())
        };
        assert_refusal(&query, Code::Forbidden, 5, &Detail::Empty);
    }

    // ---- step 7: a second hello

    #[test]
    fn step_7_hello_when_ready_is_bad_request_key_verb_in_both_modes() {
        let text = req("hello", HELLO_ARGS);
        assert_refusal(&binary(text.as_bytes()), Code::BadRequest, 5, &key("verb"));
        let text = line("hello", HELLO_ARGS, 6);
        assert_refusal(&json(text.as_bytes()), Code::BadRequest, 6, &key("verb"));
    }

    #[test]
    fn step_7_beats_step_10() {
        let text = req("hello", "{\"x\":1}");
        assert_refusal(&binary(text.as_bytes()), Code::BadRequest, 5, &key("verb"));
        let text = line("hello", &hello_with(2, 1), 6);
        assert_refusal(&json(text.as_bytes()), Code::BadRequest, 6, &key("verb"));
    }

    // ---- step 9: known but not served

    #[test]
    fn step_9_a_known_verb_that_is_not_served_is_unknown_verb() {
        // The P5b-3 query verbs are served by this build (verbs.rs rows), so the known-but-not
        // -served case is `events`/`spans` at `control`, where their level mask admits them and
        // their served mask does not. Their shape assertions live in the next test.
        {
            let text = line("spans", "{}", 5);
            let query = Query {
                level: Level::Observer,
                ..json(text.as_bytes())
            };
            assert_refusal(&query, Code::Forbidden, 5, &Detail::Empty);
        }
        let text = req("events", "{}");
        let query = Query {
            level: Level::Observer,
            ..binary(text.as_bytes())
        };
        assert_refusal(&query, Code::Forbidden, 5, &Detail::Empty);
        let query = Query {
            level: Level::Control,
            ..binary(text.as_bytes())
        };
        assert_refusal(&query, Code::UnknownVerb, 5, &Detail::Empty);

        let text = req("spans", "{}");
        let query = Query {
            level: Level::Observer,
            ..binary(text.as_bytes())
        };
        assert_refusal(&query, Code::Forbidden, 5, &Detail::Empty);
        let query = Query {
            level: Level::Control,
            ..binary(text.as_bytes())
        };
        assert_refusal(&query, Code::UnknownVerb, 5, &Detail::Empty);
    }

    #[test]
    fn step_9_unsubscribe_and_current_are_served() {
        let text = req("current", CURRENT_ARGS);
        assert!(matches!(
            dispatched(&binary(text.as_bytes())).call,
            Call::Current(_)
        ));
        let text = req("unsubscribe", "{\"sub\":2}");
        assert_eq!(
            dispatched(&binary(text.as_bytes())).call,
            Call::Unsubscribe(2)
        );
    }

    #[test]
    fn step_9_beats_step_10() {
        // A verb that this build does not serve at the querying level is `unknown-verb` (step 9)
        // before any argument schema is read (step 11), even when the arguments are malformed.
        for verb in ["events", "spans"] {
            let text = req(verb, "{\"a\":1,\"a\":2}");
            let query = Query {
                level: Level::Control,
                ..binary(text.as_bytes())
            };
            let refusal = classify_with(&query, &full_facts()).expect_err("step 9 wins");
            assert_eq!(
                (refusal.code, refusal.corr, refusal.detail),
                (Code::UnknownVerb, 5, Detail::Empty),
                "{verb}"
            );
        }
        let text = req("events", "{}");
        let refusal = classify_with(&binary(text.as_bytes()), &full_facts())
            .expect_err("events schema validation runs after step 9");
        assert_eq!(
            (refusal.code, refusal.corr, refusal.detail),
            (Code::BadRequest, 5, key("from_real_ns"))
        );
    }

    #[test]
    fn p5b3_served_verbs_reach_their_shape_gates() {
        // Each of these needs a source, so the backend must declare it, and the shape gate
        // (step 11) is only the answering step when the Query pool is free. Both
        // preconditions are named here because they, not a kitchen-sink fixture's value,
        // decide which step answers:
        // - `free_pool_facts` ("the Query pool is free"): a one-block verb is not refused
        //   at step 10 first (kills a fixture that keeps `query_occupied: true`, under which
        //   `snapshot_at` would answer `too-many-requests` where this test claims a schema
        //   refusal);
        // - `Caps::ALL` (from `full_facts`): step 9 does not answer `unknown-verb` (kills a
        //   step 9 that ignores the backend's declared sources).
        let facts = free_pool_facts();
        let text = req("procs", "{}");
        let refusal = classify_with(&binary(text.as_bytes()), &facts).expect_err("procs schema");
        assert_eq!(
            (refusal.code, refusal.corr, refusal.detail),
            (Code::BadRequest, 5, key("subject"))
        );
        let text = req("snapshot_at", "{}");
        let refusal = classify_with(&binary(text.as_bytes()), &facts).expect_err("snapshot schema");
        assert_eq!(
            (refusal.code, refusal.corr, refusal.detail),
            (Code::BadRequest, 5, key("selection"))
        );
        let text = req("series_batch", "{}");
        let refusal = classify_with(&binary(text.as_bytes()), &facts).expect_err("series schema");
        assert_eq!(
            (refusal.code, refusal.corr, refusal.detail),
            (Code::BadRequest, 5, key("selection"))
        );

        // The other direction, so the two preconditions above are a contract and not a way
        // of looking away. With the pool occupied (`full_facts`), `snapshot_at` — one block
        // (WIRE.md section 5.1, `one_block`) — is refused at step 10 BEFORE its schema, on
        // the same arguments that reached `selection` above: kills an `one_block` list that
        // drops `snapshot_at`, a step 10 that ignores `query_occupied`, and a step 10
        // ordered after the argument schema.
        let occupied = full_facts();
        let text = req("snapshot_at", "{}");
        let refusal = classify_with(&binary(text.as_bytes()), &occupied)
            .expect_err("the occupied pool answers first");
        assert_eq!(
            (refusal.code, refusal.corr, refusal.detail),
            (Code::TooManyRequests, 5, Detail::Empty)
        );
        // `series_batch` plans its own blocks per page, so the one-block rule leaves it
        // alone and its malformed arguments reach step 11: kills an `one_block` list that
        // grows `series_batch` (that would answer `too-many-requests` here) and a step 10
        // that refuses every block-shaped verb rather than the one-block ones.
        let text = req("series_batch", "{}");
        let refusal =
            classify_with(&binary(text.as_bytes()), &occupied).expect_err("the series schema");
        assert_eq!(
            (refusal.code, refusal.corr, refusal.detail),
            (Code::BadRequest, 5, key("selection"))
        );
    }

    #[test]
    fn step_9_a_query_verb_on_a_source_less_backend_is_unknown_verb() {
        // Kills a step 9 that still reads only the static served mask: with `Caps::NONE` the
        // three verbs must be refused as unavailable, before any argument schema, even for
        // lawful arguments. The same reason the same verb on a capable backend is not.
        let selection = concat!(
            r#"{"selection":{"entities":[{"inc":1}],"metrics":["cpu.usage_usec"]},"#,
            r#""real_ns":0,"tier":"auto","provenance":false}"#
        );
        let series = concat!(
            r#"{"selection":{"entities":[{"inc":1}],"metrics":["cpu.usage_usec"]},"#,
            r#""from_real_ns":0,"to_real_ns":1,"step_ms":0,"aggs":["last"],"#,
            r#""cursor":null,"max_blocks":1}"#
        );
        let procs = concat!(
            r#"{"subject":{"inc":1},"descendants":false,"fields":["comm"],"#,
            r#""limit":1,"cursor":null}"#
        );
        for (verb, args) in [
            ("snapshot_at", selection),
            ("series_batch", series),
            ("procs", procs),
        ] {
            let text = req(verb, args);
            let query = binary(text.as_bytes());
            let refusal = classify_with(&query, &ConnFacts::default())
                .expect_err("a source-less backend cannot answer");
            assert!(!refusal.fatal(), "{verb}");
            assert_eq!(
                (refusal.code, refusal.corr, refusal.detail),
                (Code::UnknownVerb, 5, Detail::Empty),
                "{verb}"
            );
            // The declared set is what changes the answer, not the arguments or the level:
            // with the Query pool free, lawful arguments reach the call. Not `full_facts`:
            // its occupied pool answers `snapshot_at` at step 10 before any schema, so the
            // question this half asks — did step 9 let a sourced verb through? — would be
            // hidden behind that refusal (kills a step 9 that keeps refusing a sourced verb,
            // and an occupancy fixture that masks the check).
            let capable = classify_with(&query, &free_pool_facts());
            assert!(capable.is_ok(), "{verb} on a capable backend: {capable:?}");
        }
    }

    #[test]
    fn step_9_keeps_a_wrong_level_forbidden_when_the_source_is_absent() {
        // Kills folding "the source is absent" into "the level does not know it": a verb
        // that is known and served but unsourced must be `unknown-verb`, while a verb the
        // level does not know stays `forbidden` in the same backend.
        for verb in ["snapshot_at", "series_batch", "procs"] {
            let text = req(verb, "{}");
            let query = Query {
                level: Level::Observer,
                ..binary(text.as_bytes())
            };
            assert_eq!(
                refused(&query).code,
                Code::Forbidden,
                "{verb} is not known at observer"
            );
            let query = Query {
                level: Level::Observe,
                ..binary(text.as_bytes())
            };
            assert_eq!(
                classify_with(&query, &ConnFacts::default())
                    .expect_err("unsourced")
                    .code,
                Code::UnknownVerb,
                "{verb} is known at observe but unsourced"
            );
        }
    }

    #[test]
    fn step_11_cgroup_id_is_unsupported_below_minor_two_after_schema_validation() {
        let selection = concat!(
            r#"{"entities":[{"cgroup_id":{"dev":7,"inode":11}}],"#,
            r#""metrics":["cpu.usage_usec"]}"#,
        );
        let current = format!(r#"{{"selection":{selection}}}"#);
        let text = req("current", &current);
        let mut legacy = binary(text.as_bytes());
        legacy.prefix = prefix(1, 1);
        assert_refusal(
            &legacy,
            Code::UnsupportedFeature,
            5,
            &Detail::Feature("cgroup_id"),
        );

        let invalid = concat!(
            r#"{"selection":{"entities":[{"cgroup_id":{"dev":0,"inode":11}}],"#,
            r#""metrics":["cpu.usage_usec"]}}"#,
        );
        let text = req("current", invalid);
        let mut legacy = binary(text.as_bytes());
        legacy.prefix = prefix(1, 1);
        assert_refusal(
            &legacy,
            Code::BadRequest,
            5,
            &key("selection.entities.cgroup_id.dev"),
        );

        let subscribe = format!(r#"{{"selection":{selection},"interval_ms":1000}}"#);
        let text = req("subscribe", &subscribe);
        let mut legacy = binary(text.as_bytes());
        legacy.prefix = prefix(1, 1);
        // The default facts accept no interval, which would refuse the schema before step 11.
        let paced = ConnFacts {
            interval: IntervalRule {
                min_ms: 1_000,
                tick_ms: 1_000,
            },
            ..ConnFacts::capable()
        };
        let refusal = classify_with(&legacy, &paced).expect_err("refused");
        assert_eq!(refusal.code, Code::UnsupportedFeature, "{refusal:?}");
        assert_eq!(refusal.corr, 5);
        assert_eq!(refusal.detail, Detail::Feature("cgroup_id"));

        let text = req("current", &current);
        let supported = binary(text.as_bytes());
        assert!(matches!(dispatched(&supported).call, Call::Current(_)));
    }

    #[test]
    fn step_11_selection_refusal_details_match_the_schema_order() {
        let cases: [(&str, &str); 4] = [
            (
                r#"{
                    "selection": {
                        "entities": [{"cgroup_id": {"dev": 0}}],
                        "metrics": ["m"]
                    }
                }"#,
                "selection.entities.cgroup_id.dev",
            ),
            (
                r#"{
                    "selection": {
                        "entities": [{"cgroup_id": {"dev": "x"}}],
                        "metrics": ["m"]
                    }
                }"#,
                "selection.entities.cgroup_id.dev",
            ),
            (
                r#"{
                    "selection": {
                        "entities": [
                            {"cgroup_id": {"dev": 1, "inode": 2}},
                            {"cgroup_id": {"dev": 1, "inode": 2}}
                        ],
                        "metrics": ["Bad"]
                    }
                }"#,
                "selection.metrics",
            ),
            (
                r#"{
                    "selection": {
                        "entities": [{"cgroup_id": {"dev": 0, "inode": 1}}]
                    }
                }"#,
                "selection.entities.cgroup_id.dev",
            ),
        ];
        for (args, path) in cases {
            let text = req("current", args);
            assert_refusal(&binary(text.as_bytes()), Code::BadRequest, 5, &key(path));
        }
    }

    // ---- step 10: the argument schemas

    #[test]
    fn step_10_status_takes_no_arguments() {
        let text = req("status", "{\"a\":1}");
        assert_refusal(&binary(text.as_bytes()), Code::BadRequest, 5, &key("a"));
        let text = req("status", "{\"uid\":0}");
        assert_refusal(&binary(text.as_bytes()), Code::BadRequest, 5, &key("uid"));
        let text = line("status", "{\"pid\":1,\"pid\":1}", 6);
        assert_refusal(&json(text.as_bytes()), Code::BadRequest, 6, &key("pid"));
    }

    #[test]
    fn step_10_hello_arguments_name_the_member() {
        let cases = [
            ("{\"proto\":{\"major\":1,\"minor\":1}}", "client"),
            (
                "{\"client\":1,\"proto\":{\"major\":1,\"minor\":1}}",
                "client",
            ),
            ("{\"client\":\"t\"}", "proto"),
            ("{\"client\":\"t\",\"proto\":{\"minor\":1}}", "proto.major"),
            ("{\"client\":\"t\",\"proto\":{\"major\":1}}", "proto.minor"),
            (
                "{\"client\":\"t\",\"proto\":{\"major\":1,\"minor\":65536}}",
                "proto.minor",
            ),
            (
                "{\"client\":\"t\",\"proto\":{\"major\":-1,\"minor\":1}}",
                "proto.major",
            ),
            (
                "{\"client\":\"t\",\"proto\":{\"major\":1,\"minor\":1.0}}",
                "proto.minor",
            ),
            (
                "{\"client\":\"t\",\"proto\":{\"major\":1,\"minor\":1},\"uid\":0}",
                "uid",
            ),
        ];
        for (args, path) in cases {
            let text = req("hello", args);
            let query = Query {
                corr: HELLO_CORR,
                ..before_hello(text.as_bytes())
            };
            assert_refusal(&query, Code::BadRequest, 1, &key(path));
        }
    }

    #[test]
    fn r6_invalid_hello_arguments_keep_the_connection() {
        let text = req("hello", "{}");
        let query = before_hello(text.as_bytes());
        assert!(!refused(&query).fatal());
    }

    #[test]
    fn r7_a_binary_hello_must_equal_the_client_prefix() {
        let text = req("hello", &hello_with(1, 3));
        let query = Query {
            prefix: prefix(1, 3),
            ..before_hello(text.as_bytes())
        };
        let done = dispatched(&query);
        match done.call {
            Call::Hello(hello) => assert_eq!(hello.minor, 3),
            _ => panic!("status"),
        }
        let query = Query {
            prefix: prefix(1, 2),
            ..before_hello(text.as_bytes())
        };
        assert_refusal(&query, Code::BadRequest, 1, &key("proto.minor"));
        let text = req("hello", &hello_with(2, 1));
        let query = before_hello(text.as_bytes());
        assert_refusal(&query, Code::BadRequest, 1, &key("proto.major"));
        assert!(!refused(&query).fatal());
        let text = req("hello", &hello_with(2, 9));
        let query = before_hello(text.as_bytes());
        assert_refusal(&query, Code::BadRequest, 1, &key("proto.major"));
    }

    #[test]
    fn r7_a_binary_hello_with_major_0_or_minor_0_is_refused_against_prefix_1_2() {
        let text = req("hello", &hello_with(0, 1));
        let query = before_hello(text.as_bytes());
        assert_refusal(&query, Code::BadRequest, 1, &key("proto.major"));
        assert!(!refused(&query).fatal());
        let text = req("hello", &hello_with(1, 0));
        let query = before_hello(text.as_bytes());
        assert_refusal(&query, Code::BadRequest, 1, &key("proto.minor"));
        assert!(!refused(&query).fatal());
    }

    #[test]
    fn r8_a_json_hello_negotiates_from_any_minor_and_refuses_another_major() {
        let phase = Phase::BeforeHello;
        for minor in [0, 1, 7, 65_535] {
            let text = line("hello", &hello_with(1, minor), 2);
            let query = Query {
                phase,
                ..json(text.as_bytes())
            };
            match dispatched(&query).call {
                Call::Hello(hello) => assert_eq!(u32::from(hello.minor), minor),
                _ => panic!("status"),
            }
        }
        for major in [0, 2, 65_535] {
            let text = line("hello", &hello_with(major, 1), 2);
            let query = Query {
                phase,
                ..json(text.as_bytes())
            };
            assert_refusal(&query, Code::UnsupportedVersion, 2, &Detail::Empty);
            assert!(refused(&query).fatal());
        }
        assert_eq!(SERVER_MAJOR, 1);
    }

    #[test]
    fn r8_the_schema_is_checked_before_the_json_major() {
        let args = "{\"client\":1,\"proto\":{\"major\":2,\"minor\":2}}";
        let text = line("hello", args, 2);
        let query = Query {
            phase: Phase::BeforeHello,
            ..json(text.as_bytes())
        };
        assert_refusal(&query, Code::BadRequest, 2, &key("client"));
    }

    #[test]
    fn r23_a_member_naming_an_identity_is_bad_request() {
        for name in ["uid", "pid", "cgroup"] {
            let base = hello_with(1, 1);
            let open = base.strip_suffix('}').unwrap_or(&base);
            let args = format!("{open},\"{name}\":1}}");
            let text = req("hello", &args);
            let query = Query {
                corr: HELLO_CORR,
                ..before_hello(text.as_bytes())
            };
            assert_refusal(&query, Code::BadRequest, 1, &key(name));
        }
    }

    // ---- P5b-2a: connection facts and the new calls

    const CURRENT_ARGS: &str = "{\"selection\":{\"entities\":[{\"inc\":1}],\"metrics\":[\"cpu\"]}}";
    const SUBSCRIBE_ARGS: &str = concat!(
        "{\"selection\":{\"entities\":[{\"inc\":1}],\"metrics\":[\"cpu\"]},",
        "\"interval_ms\":1000}"
    );

    /// The facts of a fully capable backend whose Query pool holds an unwritten block: the
    /// step-10 witnesses read exactly that (`classify_step_10_...`). Caps, a paced 1000 ms
    /// interval, an operator connection and a negotiated minor ride along. A test that
    /// measures a one-block verb's argument schema must not inherit the occupied pool: it
    /// names [`free_pool_facts`] instead, because step 10 otherwise answers first.
    fn full_facts() -> ConnFacts {
        ConnFacts {
            caps: Caps::ALL,
            corr_in_use: false,
            query_occupied: true,
            interval: IntervalRule {
                min_ms: 1_000,
                tick_ms: 1_000,
            },
            minor: crate::conn::SERVER_MINOR,
            max_page_blocks: 64,
            operator: true,
        }
    }

    /// The same capable backend with a FREE Query pool (`query_occupied: false`): step 10
    /// does not apply, so a one-block verb's request is judged by its argument schema
    /// (step 11). A schema test for `current` or `snapshot_at` names this value explicitly
    /// rather than relying on a fixture whose pool happens to be empty.
    fn free_pool_facts() -> ConnFacts {
        ConnFacts {
            query_occupied: false,
            ..full_facts()
        }
    }

    /// A frozen P5b-1a result. These literals are the oracle for `classify` itself.
    #[derive(Debug, Eq, PartialEq)]
    enum OldOutcome {
        Dispatch(Dispatch),
        Refusal {
            code: Code,
            corr: u32,
            detail: Detail,
            fatal: bool,
        },
    }

    fn assert_old_outcome(query: &Query<'_>, expected: OldOutcome) {
        let actual = match classify(query) {
            Ok(dispatch) => OldOutcome::Dispatch(dispatch),
            Err(refusal) => {
                let fatal = refusal.fatal();
                OldOutcome::Refusal {
                    code: refusal.code,
                    corr: refusal.corr,
                    detail: refusal.detail,
                    fatal,
                }
            }
        };
        assert_eq!(actual, expected);
    }

    #[test]
    fn classify_step_2_corr_in_use_is_bad_frame_before_check_req() {
        let valid = req("status", "{}");
        let facts = ConnFacts {
            corr_in_use: true,
            ..ConnFacts::capable()
        };
        let refusal = classify_with(&binary(valid.as_bytes()), &facts).expect_err("corr in use");
        assert_eq!(
            (refusal.code, refusal.corr, refusal.detail),
            (Code::BadFrame, 0, Detail::Empty)
        );
        let refusal = classify_with(&binary(b"{"), &facts).expect_err("before check_req");
        assert_eq!(
            (refusal.code, refusal.corr, refusal.detail),
            (Code::BadFrame, 0, Detail::Empty)
        );
    }

    #[test]
    fn classify_step_10_too_many_requests_after_served_before_schema() {
        let current = find(b"current").expect("current row");
        let query = binary(b"{}");
        let refusal = call_after_served(&query, 5, current, b"{}", &full_facts())
            .expect_err("the occupied Query pool wins");
        assert_eq!(
            (refusal.code, refusal.corr, refusal.detail),
            (Code::TooManyRequests, 5, Detail::Empty)
        );
        let unknown = req("nope", "{}");
        assert_plain(&binary(unknown.as_bytes()), Code::UnknownVerb, 5);
        // `snapshot_at` is one block too: the occupied Query pool refuses it before its schema.
        let snapshot = req("snapshot_at", "{\"selection\":1}");
        let refusal = classify_with(&binary(snapshot.as_bytes()), &full_facts())
            .expect_err("the occupied Query pool wins");
        assert_eq!(
            (refusal.code, refusal.corr, refusal.detail),
            (Code::TooManyRequests, 5, Detail::Empty)
        );
        // A `series_batch` request plans its own blocks per page, so the one-block rule never
        // refuses it: its malformed arguments are judged by the schema.
        let series = req("series_batch", "{\"selection\":1}");
        let refusal = classify_with(&binary(series.as_bytes()), &full_facts())
            .expect_err("the series schema");
        assert_eq!(refusal.code, Code::BadRequest, "{refusal:?}");
        let current = find(b"current").expect("current row");
        let snapshot = find(b"snapshot_at").expect("snapshot row");
        let series = find(b"series_batch").expect("series row");
        assert_eq!(current.shape, Shape::Block);
        assert_eq!(snapshot.shape, Shape::Block);
        assert_eq!(series.shape, Shape::Block);
        assert!(one_block(current));
        assert!(one_block(snapshot));
        assert!(!one_block(series));
    }

    #[test]
    fn classify_step_10_spares_subscriptions_and_json_shape_verbs() {
        let subscribe = find(b"subscribe").expect("subscribe row");
        let subscribe_text = req("subscribe", SUBSCRIBE_ARGS);
        let query = binary(subscribe_text.as_bytes());
        let call = call_after_served(
            &query,
            5,
            subscribe,
            SUBSCRIBE_ARGS.as_bytes(),
            &full_facts(),
        )
        .expect("subscribe starts a live stream, not a query block");
        assert!(matches!(call, Call::Subscribe(_)));
        assert_eq!(subscribe.shape, Shape::Block);

        let status = find(b"status").expect("status row");
        let status_text = req("status", "{}");
        let query = binary(status_text.as_bytes());
        let call = call_after_served(&query, 5, status, b"{}", &full_facts())
            .expect("status is JSON-shaped");
        assert_eq!(call, Call::Status);
        let unsubscribe = find(b"unsubscribe").expect("unsubscribe row");
        let text = req("unsubscribe", "{\"sub\":4}");
        let query = binary(text.as_bytes());
        let call = call_after_served(&query, 5, unsubscribe, b"{\"sub\":4}", &full_facts())
            .expect("unsubscribe is JSON-shaped");
        assert_eq!(call, Call::Unsubscribe(4));
        assert_eq!(status.shape, Shape::Json);
        assert_eq!(unsubscribe.shape, Shape::Json);

        let facts = ConnFacts {
            corr_in_use: true,
            ..full_facts()
        };
        let text = line("status", "{}", 5);
        let query = json(text.as_bytes());
        let done = classify_with(&query, &facts).expect("JSON ignores the binary facts");
        assert_eq!(
            done,
            Dispatch {
                corr: 5,
                call: Call::Status,
            }
        );
    }

    #[test]
    fn classify_new_calls_via_call_of() {
        let current = find(b"current").expect("current row");
        let current_text = req("current", CURRENT_ARGS);
        let query = binary(current_text.as_bytes());
        let call = call_of(&query, 5, current, CURRENT_ARGS.as_bytes(), &full_facts())
            .expect("current schema");
        match call {
            Call::Current(selection) => assert_eq!(selection.entities().len(), 1),
            other => panic!("current: {other:?}"),
        }

        let subscribe = find(b"subscribe").expect("subscribe row");
        let subscribe_text = req("subscribe", SUBSCRIBE_ARGS);
        let query = binary(subscribe_text.as_bytes());
        let call = call_of(
            &query,
            5,
            subscribe,
            SUBSCRIBE_ARGS.as_bytes(),
            &full_facts(),
        )
        .expect("subscribe schema");
        match call {
            Call::Subscribe(args) => assert_eq!(args.interval_ms, 1_000),
            other => panic!("subscribe: {other:?}"),
        }

        let unsubscribe = find(b"unsubscribe").expect("unsubscribe row");
        let text = req("unsubscribe", "{\"sub\":0}");
        let query = binary(text.as_bytes());
        let call = call_of(&query, 5, unsubscribe, b"{\"sub\":0}", &full_facts())
            .expect("unsubscribe schema");
        assert_eq!(call, Call::Unsubscribe(0));
    }

    #[test]
    fn classify_default_facts_equal_old_classify() {
        let binary_status_text = req("status", "{}");
        let json_status_text = line("status", "{}", 9);
        let binary_hello_text = req("hello", HELLO_ARGS);
        let json_hello_text = line("hello", &hello_with(1, 7), 2);
        let missing_args_text = "{\"verb\":\"status\"}";
        let status_args_text = req("status", "{\"a\":1}");
        let json_bad_verb_text = "{\"verb\":7,\"args\":{},\"corr\":9}";
        let unknown_text = req("nope", "{}");
        let hello_required_text = req("status", "{}");
        let wrong_hello_corr_text = req("hello", HELLO_ARGS);
        let ready_hello_text = req("hello", HELLO_ARGS);
        let observer_status_text = req("status", "{}");
        let unsupported_hello_text = line("hello", &hello_with(2, 2), 2);
        let bad_hello_text = line(
            "hello",
            "{\"client\":1,\"proto\":{\"major\":2,\"minor\":2}}",
            2,
        );
        // main serves `events` at the telemetry levels, so the step-9 row asks for it at Control
        // (known there, served only at telemetry) with `{}` args, proving step 9 beats the schema.
        let unserved_text = req("events", "{}");
        let events_text = req(
            "events",
            r#"{"from_real_ns":0,"to_real_ns":1,"names":[],"limit":1,"cursor":null}"#,
        );
        let spans_text = req(
            "spans",
            r#"{"from_real_ns":0,"to_real_ns":1,"names":[],"ctx":{},"limit":1,"cursor":null}"#,
        );
        let mismatched_hello_text = req("hello", &hello_with(2, 2));
        let duplicate_status_text = line("status", "{\"pid\":1,\"pid\":1}", 6);

        let binary_status = binary(binary_status_text.as_bytes());
        let json_status = Query {
            phase: Phase::BeforeHello,
            ..json(json_status_text.as_bytes())
        };
        let binary_hello = Query {
            corr: HELLO_CORR,
            ..before_hello(binary_hello_text.as_bytes())
        };
        let json_hello = Query {
            phase: Phase::BeforeHello,
            ..json(json_hello_text.as_bytes())
        };
        let rep_frame = Query {
            frame_type: FrameType::Rep,
            ..binary(binary_status_text.as_bytes())
        };
        let evt_frame = Query {
            frame_type: FrameType::Evt,
            ..before_hello(binary_status_text.as_bytes())
        };
        let end_frame = Query {
            frame_type: FrameType::End,
            ..binary(binary_status_text.as_bytes())
        };
        let zero_corr = Query {
            corr: 0,
            ..binary(binary_status_text.as_bytes())
        };
        let malformed = binary(b"not json");
        let missing_args = binary(missing_args_text.as_bytes());
        let status_args = binary(status_args_text.as_bytes());
        let json_bad_verb = json(json_bad_verb_text.as_bytes());
        let unknown = binary(unknown_text.as_bytes());
        let hello_required = Query {
            corr: 7,
            ..before_hello(hello_required_text.as_bytes())
        };
        let wrong_hello_corr = Query {
            corr: 2,
            ..before_hello(wrong_hello_corr_text.as_bytes())
        };
        let ready_hello = binary(ready_hello_text.as_bytes());
        let observer_status = Query {
            level: Level::Observer,
            ..binary(observer_status_text.as_bytes())
        };
        let unsupported_hello = Query {
            phase: Phase::BeforeHello,
            ..json(unsupported_hello_text.as_bytes())
        };
        let bad_hello = Query {
            phase: Phase::BeforeHello,
            ..json(bad_hello_text.as_bytes())
        };
        let unserved = Query {
            level: Level::Control,
            ..binary(unserved_text.as_bytes())
        };
        let events = binary(events_text.as_bytes());
        let spans = binary(spans_text.as_bytes());
        let mismatched_hello = before_hello(mismatched_hello_text.as_bytes());
        let duplicate_status = json(duplicate_status_text.as_bytes());

        let table = [
            (
                binary_status,
                OldOutcome::Dispatch(Dispatch {
                    corr: 5,
                    call: Call::Status,
                }),
            ),
            (
                json_status,
                OldOutcome::Dispatch(Dispatch {
                    corr: 9,
                    call: Call::Status,
                }),
            ),
            (
                binary_hello,
                OldOutcome::Dispatch(Dispatch {
                    corr: 1,
                    call: Call::Hello(HelloArgs {
                        client: "t".to_string(),
                        major: 1,
                        minor: 2,
                    }),
                }),
            ),
            (
                json_hello,
                OldOutcome::Dispatch(Dispatch {
                    corr: 2,
                    call: Call::Hello(HelloArgs {
                        client: "t".to_string(),
                        major: 1,
                        minor: 7,
                    }),
                }),
            ),
            (
                rep_frame,
                OldOutcome::Refusal {
                    code: Code::BadFrame,
                    corr: 0,
                    detail: Detail::Empty,
                    fatal: true,
                },
            ),
            (
                evt_frame,
                OldOutcome::Refusal {
                    code: Code::BadFrame,
                    corr: 0,
                    detail: Detail::Empty,
                    fatal: true,
                },
            ),
            (
                end_frame,
                OldOutcome::Refusal {
                    code: Code::BadFrame,
                    corr: 0,
                    detail: Detail::Empty,
                    fatal: true,
                },
            ),
            (
                zero_corr,
                OldOutcome::Refusal {
                    code: Code::BadFrame,
                    corr: 0,
                    detail: Detail::Empty,
                    fatal: true,
                },
            ),
            (
                malformed,
                OldOutcome::Refusal {
                    code: Code::BadRequest,
                    corr: 5,
                    detail: key(""),
                    fatal: false,
                },
            ),
            (
                missing_args,
                OldOutcome::Refusal {
                    code: Code::BadRequest,
                    corr: 5,
                    detail: key("args"),
                    fatal: false,
                },
            ),
            (
                status_args,
                OldOutcome::Refusal {
                    code: Code::BadRequest,
                    corr: 5,
                    detail: key("a"),
                    fatal: false,
                },
            ),
            (
                json_bad_verb,
                OldOutcome::Refusal {
                    code: Code::BadRequest,
                    corr: 9,
                    detail: key("verb"),
                    fatal: false,
                },
            ),
            (
                unknown,
                OldOutcome::Refusal {
                    code: Code::UnknownVerb,
                    corr: 5,
                    detail: Detail::Empty,
                    fatal: false,
                },
            ),
            (
                hello_required,
                OldOutcome::Refusal {
                    code: Code::HelloRequired,
                    corr: 7,
                    detail: Detail::Empty,
                    fatal: true,
                },
            ),
            (
                wrong_hello_corr,
                OldOutcome::Refusal {
                    code: Code::BadFrame,
                    corr: 0,
                    detail: Detail::Empty,
                    fatal: true,
                },
            ),
            (
                ready_hello,
                OldOutcome::Refusal {
                    code: Code::BadRequest,
                    corr: 5,
                    detail: key("verb"),
                    fatal: false,
                },
            ),
            (
                observer_status,
                OldOutcome::Refusal {
                    code: Code::Forbidden,
                    corr: 5,
                    detail: Detail::Empty,
                    fatal: false,
                },
            ),
            (
                unsupported_hello,
                OldOutcome::Refusal {
                    code: Code::UnsupportedVersion,
                    corr: 2,
                    detail: Detail::Empty,
                    fatal: true,
                },
            ),
            (
                bad_hello,
                OldOutcome::Refusal {
                    code: Code::BadRequest,
                    corr: 2,
                    detail: key("client"),
                    fatal: false,
                },
            ),
            (
                unserved,
                OldOutcome::Refusal {
                    code: Code::UnknownVerb,
                    corr: 5,
                    detail: Detail::Empty,
                    fatal: false,
                },
            ),
            (
                events,
                OldOutcome::Dispatch(Dispatch {
                    corr: 5,
                    call: Call::Events(EventsArgs {
                        from_real_ns: 0,
                        to_real_ns: 1,
                        names: Vec::new(),
                        limit: 1,
                        cursor: None,
                    }),
                }),
            ),
            (
                spans,
                OldOutcome::Dispatch(Dispatch {
                    corr: 5,
                    call: Call::Spans(SpansArgs {
                        from_real_ns: 0,
                        to_real_ns: 1,
                        names: Vec::new(),
                        ctx: std::collections::BTreeMap::new(),
                        limit: 1,
                        cursor: None,
                    }),
                }),
            ),
            (
                mismatched_hello,
                OldOutcome::Refusal {
                    code: Code::BadRequest,
                    corr: 1,
                    detail: key("proto.major"),
                    fatal: false,
                },
            ),
            (
                duplicate_status,
                OldOutcome::Refusal {
                    code: Code::BadRequest,
                    corr: 6,
                    detail: key("pid"),
                    fatal: false,
                },
            ),
        ];

        for (query, expected) in table {
            assert_old_outcome(&query, expected);
        }
    }

    // ---- a deterministic hostile table

    fn hostile() -> Vec<Vec<u8>> {
        let mut table: Vec<Vec<u8>> = vec![
            Vec::new(),
            b"x".to_vec(),
            b"{".to_vec(),
            b"}".to_vec(),
            b"[]".to_vec(),
            b"null".to_vec(),
            b"{}".to_vec(),
            b"{\"verb\":\"status\",\"args\":{}} x".to_vec(),
            b"{\"verb\":\"status\",\"args\":{}".to_vec(),
            b"{\"verb\":\"status\",\"args\":{\"a\":".to_vec(),
            b"\xEF\xBB\xBF{\"verb\":\"status\",\"args\":{}}".to_vec(),
            b"{\"verb\":\"\xFF\",\"args\":{}}".to_vec(),
            b"{\"verb\":\"status\",\"args\":{}}\r".to_vec(),
            b"{\"verb\":\"status\",\"args\":{},}".to_vec(),
        ];
        let deep = format!("{}1{}", "{\"a\":".repeat(9), "}".repeat(9));
        let text = format!("{{\"verb\":\"status\",\"args\":{deep}}}");
        table.push(text.into_bytes());
        let huge = "k".repeat(30_000);
        table.push(format!("{{\"{huge}\":1}}").into_bytes());
        table.push(vec![b'{'; 5_000]);
        table.push(vec![0; 64]);
        table
    }

    #[test]
    fn hostile_payloads_are_non_fatal_bad_requests_in_both_modes() {
        for payload in hostile() {
            let refusal = refused(&binary(&payload));
            assert_eq!(refusal.code, Code::BadRequest);
            assert_eq!(refusal.corr, 5);
            assert!(!refusal.fatal());
            match &refusal.detail {
                Detail::Key(path) => assert!(path.len() <= Detail::MAX_KEY_BYTES),
                Detail::Empty => panic!("an error detail is a key"),
                Detail::Feature(feature) => panic!("unexpected feature detail {feature}"),
                Detail::Pool(pool) => panic!("unexpected pool {pool:?}"),
                Detail::RetryAfterMs(value) => panic!("unexpected rate delay {value}"),
            }
            let refusal = refused(&json(&payload));
            assert_eq!(refusal.code, Code::BadRequest);
            assert!(!refusal.fatal());
        }
    }

    #[test]
    fn hostile_payloads_before_hello_are_bad_request_not_hello_required() {
        for payload in hostile() {
            let refusal = refused(&before_hello(&payload));
            assert_eq!(refusal.code, Code::BadRequest);
            assert_eq!(refusal.corr, 1);
        }
    }

    #[test]
    fn the_closed_list_of_refusal_codes_is_the_documented_one() {
        let text = req("status", "{}");
        let queries = [
            Query {
                corr: 0,
                ..binary(text.as_bytes())
            },
            Query {
                corr: 3,
                ..before_hello(text.as_bytes())
            },
            Query {
                level: Level::Observer,
                ..binary(text.as_bytes())
            },
        ];
        let allowed = [
            Code::BadFrame,
            Code::HelloRequired,
            Code::Forbidden,
            Code::UnknownVerb,
            Code::BadRequest,
            Code::UnsupportedVersion,
        ];
        for query in queries {
            assert!(allowed.contains(&refused(&query).code));
        }
    }
}
