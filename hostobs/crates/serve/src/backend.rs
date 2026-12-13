//! The injected backend of the serving core (design R5 and section 1; WIRE.md sections 4.4 and
//! 4.5).
//!
//! A [`Conn`](crate::conn::Conn) never reads the sampler, the store or a clock: everything the
//! two P5b-1 verbs need from the probe comes through [`Backend`]. `hello` needs the server's
//! identity ([`Identity`]); `status` needs the facts only the backend knows ([`StatusInfo`]:
//! start time, uptime, the tick and the tier list).
//!
//! # Who fills what in `status` (WIRE.md section 4.5)
//!
//! - `queues.queued_bytes` is read by the connection from the send hub it is handed
//!   (`global_pools()`: Live plus Query bytes; the control pool exists per connection only).
//! - `clients` (connections per level) is the server layer's: the server wraps its backend in
//!   an adapter whose [`Backend::status`] returns the counters in [`StatusInfo::clients`].
//! - `queues.dropped_blocks` comes from the server's send hub, not from
//!   [`StatusInfo::dropped_blocks`]; the connection reads the hub's count.

use std::cell::RefCell;
use std::collections::BTreeMap;

use hostobs_proto::dict::{
    Entry, MetricFacts, MetricKind, MetricScope, MetricSource, MetricUnit, MetricValueType,
};
use hostobs_proto::frame::{BlockHeaderFacts, Column, Row};
use hostobs_proto::quality::Quality;

use crate::limits::Level;
use crate::query::{
    HistoryBlockData, ProcField, ProcProjectionId, ProcRow, ProcScanView, ProcsRequest,
    QueryBackend, QueryBounds, QuerySourceError, QueryViewId, SeriesGroup, SeriesPosition,
    SeriesRequest, SeriesView, SeriesViewId, SnapshotData, SnapshotRequest, SnapshotView,
    SnapshotViewId,
};
use crate::resource_limits::{LimitsArgs, LimitsFacts, LimitsRefusal};
use crate::selection::Selection;
use crate::{conn::Peer, hub::ConnId};

pub use crate::args::{EventsArgs, SpansArgs};

/// Event kind crossing the serve/backend seam.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EventKindView {
    /// A span begins.
    Begin,
    /// A span ends.
    End,
    /// A point event.
    Point,
}

impl EventKindView {
    /// The wire spelling.
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            Self::Begin => "begin",
            Self::End => "end",
            Self::Point => "point",
        }
    }
}

/// Event context key crossing the serve/backend seam.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum EventCtxKeyView {
    /// `run`.
    Run,
    /// `lane`.
    Lane,
    /// `candidate`.
    Candidate,
    /// `txn`.
    Txn,
    /// `session`.
    Session,
}

impl EventCtxKeyView {
    /// The wire spelling.
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            Self::Run => "run",
            Self::Lane => "lane",
            Self::Candidate => "candidate",
            Self::Txn => "txn",
            Self::Session => "session",
        }
    }
}

/// Event outcome crossing the serve/backend seam.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EventOutcomeView {
    /// `ok`.
    Ok,
    /// `fail`.
    Fail,
    /// `error`.
    Error,
    /// `skipped`.
    Skipped,
    /// `cancelled`.
    Cancelled,
    /// `timeout`.
    Timeout,
    /// `abandoned`.
    Abandoned,
}

impl EventOutcomeView {
    /// The wire spelling.
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            Self::Ok => "ok",
            Self::Fail => "fail",
            Self::Error => "error",
            Self::Skipped => "skipped",
            Self::Cancelled => "cancelled",
            Self::Timeout => "timeout",
            Self::Abandoned => "abandoned",
        }
    }
}

/// The unverified peer label on a stored event.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct EventPeerView {
    /// PID, or null when unavailable.
    pub pid: Option<u32>,
    /// Command label, or null when unavailable.
    pub comm: Option<String>,
    /// Device and inode pair, or null when unavailable.
    pub cgroup: Option<(u64, u64)>,
}

/// One typed event returned by a backend, with its stable ring ordinal.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EventItem {
    /// Stable acceptance ordinal used only for paging.
    pub ordinal: u64,
    /// Event kind.
    pub kind: EventKindView,
    /// Event name.
    pub name: String,
    /// Event key.
    pub key: String,
    /// Client context.
    pub ctx: BTreeMap<EventCtxKeyView, String>,
    /// Span outcome, if this is an end.
    pub outcome: Option<EventOutcomeView>,
    /// Client event code.
    pub code: Option<String>,
    /// Client attributes.
    pub attrs: BTreeMap<String, String>,
    /// Server-stamped monotonic nanoseconds.
    pub t_mono_ns: u64,
    /// Wall-clock nanoseconds.
    pub real_ns: i64,
    /// Stored issuer text.
    pub issuer: String,
    /// Unverified peer label.
    pub peer: EventPeerView,
    /// Span id, null for points.
    pub span: Option<u64>,
    /// Whether the end was inferred.
    pub inferred: bool,
}

/// The bounded facts needed to serve one event window.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct EventWindow {
    /// Matching ring items, ordered by `(t_mono_ns, ordinal)`.
    pub items: Vec<EventItem>,
    /// Oldest real time still in the ring.
    pub oldest_real_ns: Option<i64>,
    /// Cumulative ring displacements.
    pub displaced: u64,
    /// The process start time also reported by `status`.
    pub started_real_ns: i64,
}

/// The end event attached to a derived span.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SpanEnd {
    /// End event monotonic time.
    pub t_mono_ns: u64,
    /// End event real time.
    pub real_ns: i64,
    /// End outcome.
    pub outcome: EventOutcomeView,
    /// End code.
    pub code: Option<String>,
    /// End attributes.
    pub attrs: BTreeMap<String, String>,
    /// Whether the close was inferred.
    pub inferred: bool,
}

/// One begin event, optionally paired with its stored-span-id end event.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SpanItem {
    /// Begin event's stable ring ordinal, used only for paging.
    pub ordinal: u64,
    /// Stored span id.
    pub span: u64,
    /// Begin event name.
    pub name: String,
    /// Begin event key.
    pub key: String,
    /// Begin event issuer.
    pub issuer: String,
    /// Begin event peer label.
    pub peer: EventPeerView,
    /// Begin event context.
    pub ctx: BTreeMap<EventCtxKeyView, String>,
    /// Begin event attributes.
    pub attrs: BTreeMap<String, String>,
    /// Begin event monotonic time.
    pub t_mono_ns: u64,
    /// Begin event real time.
    pub real_ns: i64,
    /// Paired end event, or null for an open span.
    pub end: Option<SpanEnd>,
    /// Checked real-time duration, or null for an open/negative-difference span.
    pub duration_ns: Option<u64>,
}

/// The bounded facts needed to serve one derived span window.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct SpanWindow {
    /// Matching begin events, ordered by `(t_mono_ns, ordinal)`.
    pub items: Vec<SpanItem>,
    /// Oldest real time still in the ring.
    pub oldest_real_ns: Option<i64>,
    /// Cumulative ring displacements.
    pub displaced: u64,
    /// Process start time.
    pub started_real_ns: i64,
}

/// A typed refusal from the event page source.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PageRefusal {
    /// The requested cursor is no longer available or is malformed at the backend boundary.
    CursorInvalid,
    /// The backend failed internally.
    Internal,
}

/// The checked `annotate` event kind.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AnnotateKind {
    /// Open a connection-owned span.
    Begin,
    /// Close the innermost matching span on this connection.
    End,
    /// Record a point event.
    Point,
}

/// The checked outcome for an `end` event.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AnnotateOutcome {
    /// Work completed successfully.
    Ok,
    /// Work completed unsuccessfully.
    Fail,
    /// Work failed with an error.
    Error,
    /// Work was skipped.
    Skipped,
    /// Work was cancelled.
    Cancelled,
    /// Work timed out.
    Timeout,
    /// Work was abandoned by connection close.
    Abandoned,
}

/// The checked context keys accepted by `annotate`.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum AnnotateCtxKey {
    /// `run`.
    Run,
    /// `lane`.
    Lane,
    /// `candidate`.
    Candidate,
    /// `txn`.
    Txn,
    /// `session`.
    Session,
}

/// Schema-checked `annotate` arguments.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AnnotateArgs {
    /// Event kind.
    pub kind: AnnotateKind,
    /// Event name.
    pub name: String,
    /// Explicit key, or `None` to use `name`.
    pub key: Option<String>,
    /// Client-written context.
    pub ctx: BTreeMap<AnnotateCtxKey, String>,
    /// End outcome, required only for `end`.
    pub outcome: Option<AnnotateOutcome>,
    /// Optional event code.
    pub code: Option<String>,
    /// Client-written attributes.
    pub attrs: BTreeMap<String, String>,
    /// Validated point-only `(boot_id, seq)` idempotency key, when present.
    pub idempotency: Option<(String, u64)>,
}

/// Successful `annotate` reply values.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AnnotateReply {
    /// Server-stamped monotonic nanoseconds.
    pub t_mono_ns: u64,
    /// Opened or closed span id, or `None` for a point.
    pub span: Option<u64>,
}

/// A typed refusal from the annotation engine.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AnnotateRefusal {
    /// The per-uid token bucket refused the request.
    RateLimited {
        /// Milliseconds until one token is available.
        retry_after_ms: u32,
    },
    /// The span table is at its uid or global bound.
    Budget,
    /// No span with this key is open on this connection.
    SpanUnknown,
    /// Timestamp derivation, event encoding or store append failed.
    Internal,
}

/// What `hello` announces about the server (WIRE.md section 4.4).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Identity {
    /// `server`: the server's name and version text.
    pub server: String,
    /// `boot_id`: the UUID text of this boot.
    pub boot_id: String,
    /// `epoch`.
    pub epoch: u64,
    /// `features`, a subset of `peak_reset`, `placement`, `damon` and `enrich`.
    pub features: Vec<String>,
}

/// The `tick` member of `status`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct TickInfo {
    /// The latest tick's sequence number.
    pub seq: u64,
    /// The latest tick's monotonic time.
    pub last_mono_ns: u64,
    /// How long the latest scan took.
    pub scan_ms: u32,
}

/// One entry of the `tiers` list of `status`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TierInfo {
    /// The tier name (`hot`, `warm`, `cold`).
    pub name: String,
    /// The bucket width.
    pub step_ms: u32,
    /// The retention.
    pub keep_s: u32,
    /// The bytes held now.
    pub bytes: u64,
    /// The byte cap.
    pub cap_bytes: u64,
}

/// What `status` reports (WIRE.md section 4.5), minus what the connection reads itself.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct StatusInfo {
    /// `started_real_ns`: the wall-clock start of this boot.
    pub started_real_ns: i64,
    /// `uptime_ms`.
    pub uptime_ms: u64,
    /// `tick`.
    pub tick: TickInfo,
    /// `clients`: connections per level, in the order given (the server layer fills it).
    pub clients: Vec<(Level, u32)>,
    /// `queues.dropped_blocks` (ignored by the connection, which reads the hub's count).
    pub dropped_blocks: u64,
    /// `tiers`, at most 8 (a longer list overflows `max_reply_bytes` and answers `internal`).
    pub tiers: Vec<TierInfo>,
}

/// One backend tick: the dictionary plus the live block's rows and columns.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TickData {
    /// `boot_id`, `epoch`, `seq`, `mono_start_ns`, `mono_end_ns`, `boot_ns` and `real_ns` are
    /// taken as given; `dict_gen`, `n_rows`, `dropped` and `flags` are overwritten by the
    /// server (design S16).
    pub header: BlockHeaderFacts,
    /// The dictionary of this tick: index `i` of a row's `ent` or a column's `metric` is
    /// `entries[i]`.
    pub entries: Vec<Entry>,
    /// The task's entity rows.
    pub rows: Vec<Row>,
    /// The task's metric columns.
    pub columns: Vec<Column>,
}

impl TickData {
    /// A deterministic sample for tests and the P5b-4 bring-up: one [`Entry::Entity`] per
    /// incarnation (label `inc-<n>`), then one [`Entry::Metric`] per name. Rows are in
    /// incarnation order; every metric is a gauge/count/probe/U64 column whose value is
    /// `inc.wrapping_mul(1000).wrapping_add(seq)` with quality [`Quality::Ok`]. The header
    /// has `seq = seq`, epoch 1, zero boot id and times, and zero server-owned fields.
    #[must_use]
    pub fn example(seq: u64, incs: &[u64], metrics: &[&str]) -> TickData {
        let mut entries = Vec::with_capacity(incs.len().saturating_add(metrics.len()));
        for &inc in incs {
            entries.push(Entry::Entity {
                inc,
                label: format!("inc-{inc}"),
            });
        }
        let entity_count = u32::try_from(entries.len()).unwrap_or(u32::MAX);
        for name in metrics {
            entries.push(Entry::Metric {
                facts: MetricFacts {
                    unit: MetricUnit::Count,
                    kind: MetricKind::Gauge,
                    scope: MetricScope::Cgroup,
                    source: MetricSource::Probe,
                },
                name: (*name).to_string(),
            });
        }
        let rows: Vec<Row> = incs
            .iter()
            .enumerate()
            .map(|(index, _)| Row {
                ent: u32::try_from(index).unwrap_or(u32::MAX),
                t_off_us: 0,
            })
            .collect();
        let quality = vec![Quality::Ok.code(); incs.len()];
        let columns = metrics
            .iter()
            .enumerate()
            .map(|(index, _)| Column {
                metric: entity_count.saturating_add(u32::try_from(index).unwrap_or(u32::MAX)),
                value_type: MetricValueType::U64,
                kind: MetricKind::Gauge,
                values: incs
                    .iter()
                    .map(|inc| inc.wrapping_mul(1_000).wrapping_add(seq))
                    .collect(),
                quality: quality.clone(),
            })
            .collect();
        TickData {
            header: BlockHeaderFacts {
                boot_id: [0; 16],
                epoch: 1,
                seq,
                mono_start_ns: 0,
                mono_end_ns: 0,
                boot_ns: 0,
                real_ns: 0,
                dict_gen: 0,
                n_rows: u32::try_from(rows.len()).unwrap_or(u32::MAX),
                dropped: 0,
                flags: 0,
            },
            entries,
            rows,
            columns,
        }
    }
}

/// What a backend can answer beyond the verbs every build serves (WIRE.md section 4.4).
///
/// The set is the backend's own declaration, derived from the sources it constructs at
/// start-up; the serving core never decides which sources exist and carries no verb names of
/// its own. `hello.verbs` and the step-9 availability refusal are both read from this one
/// set, so an advertised verb and a dispatched verb cannot disagree: a verb whose answer
/// needs a capability absent here is not listed and answers `unknown-verb` (WIRE.md section
/// 4.2 step 9), never a temporary code.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct Caps {
    bits: u8,
}

impl Caps {
    /// No optional source: only the verbs that need none are answerable.
    pub const NONE: Caps = Caps { bits: 0 };
    /// A readable history tier: the source of `snapshot_at` and `series_batch`.
    pub const HISTORY: Caps = Caps { bits: 1 };
    /// A process reader: the source of `procs`.
    pub const PROCS: Caps = Caps { bits: 2 };
    /// Every optional source this build knows: the union of the two source bits, built
    /// through [`Caps::with`] so the set and its algebra cannot drift apart.
    pub const ALL: Caps = Caps::HISTORY.with(Caps::PROCS);

    /// This set plus `other`: the union of the two, and the form `ALL` is built in. A source
    /// that is added later adds a bit here and nowhere else.
    #[must_use]
    pub const fn with(self, other: Caps) -> Caps {
        Caps {
            bits: self.bits | other.bits,
        }
    }

    /// Whether `needed` is fully in this set.
    #[must_use]
    pub const fn has(self, needed: Caps) -> bool {
        self.bits & needed.bits == needed.bits
    }
}

/// Why a backend could not answer [`Backend::current`].
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BackendError {
    /// No current tick resolves this selection.
    Unavailable,
    /// Resolution would exceed the request's row bound.
    TooManyRows,
}

/// The probe's side of the serving core: identity, status and the current tick data.
pub trait Backend {
    /// The facts `hello` announces.
    fn identity(&self) -> Identity;
    /// The optional sources this backend answers from (WIRE.md section 4.4). It is
    /// required, not defaulted: a backend that forgets to declare its set would advertise
    /// verbs it cannot answer, which is the defect this set exists to prevent.
    fn caps(&self) -> Caps;
    /// The facts `status` reports.
    fn status(&self) -> StatusInfo;
    /// The latest tick's data for `selection`. Resolution is the backend's: the protocol has
    /// none. The backend stops resolving at `max_rows + 1` rows and answers
    /// [`BackendError::TooManyRows`], so one request costs at most that many rows of work.
    fn current(&self, selection: &Selection, max_rows: u32) -> Result<TickData, BackendError>;
    /// Append one schema-checked annotation on the server thread.
    fn annotate(
        &mut self,
        conn: ConnId,
        peer: &Peer,
        args: &AnnotateArgs,
    ) -> Result<AnnotateReply, AnnotateRefusal>;
    /// Read one bounded page from the process-local event view.
    fn events(&mut self, args: &EventsArgs) -> Result<EventWindow, PageRefusal>;
    /// Read one bounded derived page from the process-local event view.
    fn spans(&mut self, args: &SpansArgs) -> Result<SpanWindow, PageRefusal>;
    /// Read one unit's host facts through systemd and the cgroup tree (WIRE §4.13
    /// `resource-limits/1`). The backend resolves the unit before it reads any cgroup file and
    /// answers a [`LimitsRefusal`] when the chain cannot be established.
    ///
    /// A backend with no host-fact reader inherits this one answer: an explicit `internal`
    /// refusal, never an invented fact set. The probe's own backend overrides it with the
    /// systemd adapter; a wire-level test pins the inherited answer so the branch cannot rot.
    fn resource_limits(&self, _args: &LimitsArgs) -> Result<LimitsFacts, LimitsRefusal> {
        Err(LimitsRefusal::Internal)
    }
    /// Close spans owned by a connection that the server is removing.
    fn connection_closed(&mut self, conn: ConnId);
    /// The server has stopped serving and closed every connection; a backend with buffered
    /// state publishes it here. Called exactly once per served process, by the stop path, after
    /// the last `connection_closed` of both stop causes (see
    /// [`Server::stopped`](crate::server::Server::stopped)).
    fn stopped(&mut self) {}
}

/// The driver's per-turn hook (docs/PROBE-PROCESS.md §(b)).
pub trait Turn: Backend {
    /// Load the turn's published state; `true` when its tick is newer than the previous turn's.
    fn begin_turn(&mut self, now_ns: u64) -> bool;
}

/// A backend with fixed answers, for tests and the P5b-4 bring-up.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct FixedBackend {
    /// The answer of [`Backend::identity`].
    pub identity: Identity,
    /// The optional sources this backend answers from. The default is every source: this
    /// fixture answers every query open from its own maps, so a test that needs a
    /// source-less backend sets [`Caps::NONE`] explicitly.
    pub caps: Caps,
    /// The answer of [`Backend::status`].
    pub status: StatusInfo,
    /// The answer of [`Backend::current`], keyed by the canonical selection.
    pub current: BTreeMap<Selection, Result<TickData, BackendError>>,
    /// The events returned by [`Backend::events`].
    pub event_window: EventWindow,
    /// The spans returned by [`Backend::spans`].
    pub span_window: SpanWindow,
    /// The test-controlled sequence number of the current published tick.
    pub seq: u64,
    /// The last sequence number announced by [`Turn::begin_turn`].
    pub seen: u64,
    /// `snapshot_open` answers.
    pub snapshot_open: BTreeMap<SnapshotRequest, Result<SnapshotView, QuerySourceError>>,
    /// `snapshot_read` answers.
    pub snapshot_read: BTreeMap<SnapshotViewId, Result<SnapshotData, QuerySourceError>>,
    /// `series_open` answers.
    pub series_open: BTreeMap<SeriesRequest, Result<SeriesView, QuerySourceError>>,
    /// `series_group` answers.
    pub series_group:
        BTreeMap<(SeriesViewId, SeriesPosition), Result<Option<SeriesGroup>, QuerySourceError>>,
    /// `series_read` answers.
    pub series_read:
        BTreeMap<(SeriesViewId, SeriesPosition, u32), Result<HistoryBlockData, QuerySourceError>>,
    /// `procs_open` answers.
    pub procs_open: BTreeMap<ProcsRequest, Result<ProcScanView, QuerySourceError>>,
    /// `procs_read` answers.
    pub procs_read: BTreeMap<(ProcProjectionId, u32), Result<Option<ProcRow>, QuerySourceError>>,
    /// Every `release_view` call, for lifecycle assertions.
    pub released: RefCell<Vec<QueryViewId>>,
}

impl FixedBackend {
    /// A backend named `hostobs-probe`, epoch 1, no features, no tiers, all counters 0, and
    /// every optional source (its query maps are the answers).
    #[must_use]
    pub fn new() -> FixedBackend {
        FixedBackend {
            identity: Identity {
                server: String::from("hostobs-probe"),
                boot_id: String::from("00000000-0000-4000-8000-000000000001"),
                epoch: 1,
                features: Vec::new(),
            },
            caps: Caps::ALL,
            status: StatusInfo::default(),
            current: BTreeMap::new(),
            event_window: EventWindow::default(),
            span_window: SpanWindow::default(),
            seq: 0,
            seen: 0,
            snapshot_open: BTreeMap::new(),
            snapshot_read: BTreeMap::new(),
            series_open: BTreeMap::new(),
            series_group: BTreeMap::new(),
            series_read: BTreeMap::new(),
            procs_open: BTreeMap::new(),
            procs_read: BTreeMap::new(),
            released: RefCell::new(Vec::new()),
        }
    }
}

impl Default for FixedBackend {
    fn default() -> FixedBackend {
        FixedBackend::new()
    }
}

pub(crate) fn select_page<T>(
    items: &mut Vec<T>,
    displaced: u64,
    cursor: Option<&str>,
    limit: u32,
    include: impl Fn(&T) -> bool,
    order: impl Fn(&T) -> (u64, u64),
) -> Result<(), PageRefusal> {
    let cursor_ordinal = cursor
        .map(|value| {
            value
                .rsplit(':')
                .next()
                .and_then(|ordinal| ordinal.parse::<u64>().ok())
                .ok_or(PageRefusal::CursorInvalid)
        })
        .transpose()?;
    if cursor_ordinal.is_some_and(|ordinal| ordinal < displaced) {
        return Err(PageRefusal::CursorInvalid);
    }
    items.retain(include);
    items.sort_by_key(&order);
    if let Some(ordinal) = cursor_ordinal {
        let position = items
            .iter()
            .position(|item| order(item).1 == ordinal)
            .ok_or(PageRefusal::CursorInvalid)?;
        items.drain(..position);
    }
    items.truncate(
        usize::try_from(limit)
            .unwrap_or(usize::MAX)
            .saturating_add(1),
    );
    Ok(())
}

impl Backend for FixedBackend {
    fn identity(&self) -> Identity {
        self.identity.clone()
    }

    fn caps(&self) -> Caps {
        self.caps
    }

    fn status(&self) -> StatusInfo {
        self.status.clone()
    }

    fn current(&self, selection: &Selection, max_rows: u32) -> Result<TickData, BackendError> {
        match self.current.get(selection) {
            None => Err(BackendError::Unavailable),
            Some(Err(error)) => Err(*error),
            Some(Ok(data)) => {
                let limit = usize::try_from(max_rows).unwrap_or(usize::MAX);
                if data.rows.len() > limit {
                    Err(BackendError::TooManyRows)
                } else {
                    Ok(data.clone())
                }
            }
        }
    }

    fn annotate(
        &mut self,
        _conn: ConnId,
        _peer: &Peer,
        _args: &AnnotateArgs,
    ) -> Result<AnnotateReply, AnnotateRefusal> {
        Err(AnnotateRefusal::Internal)
    }

    fn events(&mut self, args: &EventsArgs) -> Result<EventWindow, PageRefusal> {
        let mut window = self.event_window.clone();
        select_page(
            &mut window.items,
            window.displaced,
            args.cursor.as_deref(),
            args.limit,
            |item| {
                item.real_ns >= args.from_real_ns
                    && item.real_ns < args.to_real_ns
                    && (args.names.is_empty() || args.names.iter().any(|name| name == &item.name))
            },
            |item| (item.t_mono_ns, item.ordinal),
        )?;
        Ok(window)
    }

    fn spans(&mut self, args: &SpansArgs) -> Result<SpanWindow, PageRefusal> {
        let mut window = self.span_window.clone();
        select_page(
            &mut window.items,
            window.displaced,
            args.cursor.as_deref(),
            args.limit,
            |item| {
                item.real_ns >= args.from_real_ns
                    && item.real_ns < args.to_real_ns
                    && (args.names.is_empty() || args.names.iter().any(|name| name == &item.name))
                    && args
                        .ctx
                        .iter()
                        .all(|(key, value)| item.ctx.get(key) == Some(value))
            },
            |item| (item.t_mono_ns, item.ordinal),
        )?;
        Ok(window)
    }

    fn connection_closed(&mut self, _conn: ConnId) {}
}

impl QueryBackend for FixedBackend {
    fn snapshot_open(
        &self,
        request: &SnapshotRequest,
        _now_ns: u64,
        _bounds: QueryBounds,
    ) -> Result<SnapshotView, QuerySourceError> {
        self.snapshot_open
            .get(request)
            .cloned()
            .unwrap_or(Err(QuerySourceError::NotFound))
    }

    fn snapshot_read(&self, view: SnapshotViewId) -> Result<SnapshotData, QuerySourceError> {
        self.snapshot_read
            .get(&view)
            .cloned()
            .unwrap_or(Err(QuerySourceError::ViewInvalid))
    }

    fn series_open(
        &self,
        request: &SeriesRequest,
        _now_ns: u64,
        _bounds: QueryBounds,
    ) -> Result<SeriesView, QuerySourceError> {
        self.series_open
            .get(request)
            .cloned()
            .unwrap_or(Err(QuerySourceError::NotFound))
    }

    fn series_group(
        &self,
        view: SeriesViewId,
        at: SeriesPosition,
    ) -> Result<Option<SeriesGroup>, QuerySourceError> {
        self.series_group
            .get(&(view, at))
            .cloned()
            .unwrap_or(Err(QuerySourceError::ViewInvalid))
    }

    fn series_read(
        &self,
        view: SeriesViewId,
        at: SeriesPosition,
        buckets: u32,
    ) -> Result<HistoryBlockData, QuerySourceError> {
        self.series_read
            .get(&(view, at, buckets))
            .cloned()
            .unwrap_or(Err(QuerySourceError::ViewInvalid))
    }

    fn procs_open(
        &self,
        request: &ProcsRequest,
        _now_ns: u64,
        _max_rows: u32,
    ) -> Result<ProcScanView, QuerySourceError> {
        self.procs_open
            .get(request)
            .cloned()
            .unwrap_or(Err(QuerySourceError::Budget(crate::codes::Pool::Procs)))
    }

    fn procs_read(
        &self,
        view: ProcProjectionId,
        index: u32,
        _fields: &[ProcField],
    ) -> Result<Option<ProcRow>, QuerySourceError> {
        self.procs_read
            .get(&(view, index))
            .cloned()
            .unwrap_or(Err(QuerySourceError::ViewInvalid))
    }

    fn release_view(&self, view: QueryViewId) {
        self.released.borrow_mut().push(view);
    }
}

impl Turn for FixedBackend {
    fn begin_turn(&mut self, _now_ns: u64) -> bool {
        let fresh = self.seq != self.seen;
        self.seen = self.seq;
        fresh
    }
}

#[cfg(test)]
mod tests {
    use std::collections::BTreeMap;

    use hostobs_proto::dict::Entry;

    use super::{
        Backend, BackendError, Caps, EventCtxKeyView, EventKindView, EventOutcomeView,
        EventPeerView, FixedBackend, SpanItem, SpansArgs, TickData, Turn,
    };
    use crate::selection::{Sel, Selection};

    fn selection() -> Selection {
        Selection::new(vec![Sel::Inc(1)], vec!["m".to_string()]).expect("selection")
    }

    #[test]
    fn fixed_backend_announces_each_sequence_change_once() {
        let mut backend = FixedBackend::new();
        assert!(!backend.begin_turn(1));
        backend.seq = 2;
        assert!(backend.begin_turn(2));
        assert!(!backend.begin_turn(3));
        backend.seq = 2;
        assert!(!backend.begin_turn(4));
        backend.seq = 3;
        assert!(backend.begin_turn(5));
        assert_eq!(backend.seen, 3);
    }

    #[test]
    fn a_capability_set_is_the_union_of_its_sources() {
        // `ALL` is the union built through `with`; these assertions read the algebra through
        // `has`, so a `with` (or `has`) that loses or ignores a bit still fails here.
        assert!(!Caps::NONE.has(Caps::HISTORY));
        assert!(!Caps::NONE.has(Caps::PROCS));
        assert!(Caps::HISTORY.has(Caps::HISTORY));
        assert!(!Caps::HISTORY.has(Caps::PROCS));
        assert!(Caps::PROCS.has(Caps::PROCS));
        assert!(!Caps::PROCS.has(Caps::HISTORY));
        let both = Caps::HISTORY.with(Caps::PROCS);
        assert_eq!(both, Caps::ALL);
        assert!(both.has(Caps::HISTORY));
        assert!(both.has(Caps::PROCS));
        assert!(Caps::ALL.has(Caps::NONE), "an empty need is always met");
        assert_ne!(Caps::NONE, Caps::ALL);
    }

    #[test]
    fn fixed_backend_answers_what_it_holds() {
        let mut backend = FixedBackend::new();
        assert_eq!(backend.identity().server, "hostobs-probe");
        assert_eq!(backend.caps(), Caps::ALL);
        assert_eq!(backend.identity().epoch, 1);
        assert!(backend.status().tiers.is_empty());
        backend.identity.epoch = 7;
        backend.status.uptime_ms = 9;
        assert_eq!(backend.identity().epoch, 7);
        assert_eq!(backend.status().uptime_ms, 9);
        assert_eq!(FixedBackend::default(), FixedBackend::new());
        backend.caps = Caps::NONE;
        assert_eq!(backend.caps(), Caps::NONE);
    }

    #[test]
    fn backend_fixed_too_many_rows() {
        let key = selection();
        let mut backend = FixedBackend::new();
        backend
            .current
            .insert(key.clone(), Ok(TickData::example(3, &[1, 2, 3], &["m"])));
        assert_eq!(backend.current(&key, 2), Err(BackendError::TooManyRows));
        let found = backend.current(&key, 3).expect("three rows fit");
        assert_eq!(found.rows.len(), 3);
        let other = Selection::new(vec![Sel::Inc(2)], vec!["m".to_string()]).expect("other");
        assert_eq!(backend.current(&other, 4), Err(BackendError::Unavailable));
    }

    #[test]
    fn tick_example_wraps() {
        let data = TickData::example(u64::MAX, &[u64::MAX], &["m"]);
        assert_eq!(
            data.entries.first(),
            Some(&Entry::Entity {
                inc: u64::MAX,
                label: format!("inc-{}", u64::MAX),
            })
        );
        let column = data.columns.first().expect("column");
        let expected = u64::MAX.wrapping_mul(1_000).wrapping_add(u64::MAX);
        assert_eq!(column.values.first(), Some(&expected));
    }

    #[test]
    fn event_view_vocabularies_are_pinned() {
        assert_eq!(
            [
                EventKindView::Begin.name(),
                EventKindView::End.name(),
                EventKindView::Point.name(),
            ],
            ["begin", "end", "point"]
        );
        assert_eq!(
            [
                EventOutcomeView::Ok.name(),
                EventOutcomeView::Fail.name(),
                EventOutcomeView::Error.name(),
                EventOutcomeView::Skipped.name(),
                EventOutcomeView::Cancelled.name(),
                EventOutcomeView::Timeout.name(),
                EventOutcomeView::Abandoned.name(),
            ],
            [
                "ok",
                "fail",
                "error",
                "skipped",
                "cancelled",
                "timeout",
                "abandoned"
            ]
        );
        assert_eq!(
            [
                EventCtxKeyView::Run.name(),
                EventCtxKeyView::Lane.name(),
                EventCtxKeyView::Candidate.name(),
                EventCtxKeyView::Txn.name(),
                EventCtxKeyView::Session.name(),
            ],
            ["run", "lane", "candidate", "txn", "session"]
        );
    }

    #[test]
    fn fixed_backend_spans_filters_orders_and_keeps_one_bounded_lookahead() {
        let mut backend = FixedBackend::new();
        backend.span_window.displaced = 1;
        backend.span_window.items = [(2, 2, "run"), (1, 1, "run"), (3, 3, "other")]
            .into_iter()
            .map(|(ordinal, t_mono_ns, run)| SpanItem {
                ordinal,
                span: ordinal + 10,
                name: String::from("work"),
                key: String::from("key"),
                issuer: String::from("uid:1000"),
                peer: EventPeerView::default(),
                ctx: BTreeMap::from([(EventCtxKeyView::Run, String::from(run))]),
                attrs: BTreeMap::new(),
                t_mono_ns,
                real_ns: 5,
                end: None,
                duration_ns: None,
            })
            .collect();
        let args = SpansArgs {
            from_real_ns: 0,
            to_real_ns: 10,
            names: vec![String::from("work")],
            ctx: BTreeMap::from([(EventCtxKeyView::Run, String::from("run"))]),
            limit: 1,
            cursor: None,
        };
        let page = backend.spans(&args).expect("first span page");
        assert_eq!(
            page.items
                .iter()
                .map(|item| item.ordinal)
                .collect::<Vec<_>>(),
            [1, 2]
        );
        let continued = backend
            .spans(&SpansArgs {
                cursor: Some(String::from("v1:1:0:2")),
                ..args.clone()
            })
            .expect("continued span page");
        assert_eq!(continued.items[0].ordinal, 2);
        assert_eq!(
            backend.spans(&SpansArgs {
                cursor: Some(String::from("v1:1:0:0")),
                ..args.clone()
            }),
            Err(super::PageRefusal::CursorInvalid)
        );
        assert_eq!(
            backend.spans(&SpansArgs {
                cursor: Some(String::from("bad")),
                ..args
            }),
            Err(super::PageRefusal::CursorInvalid)
        );
    }
}
