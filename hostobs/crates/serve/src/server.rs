//! The server layer of the probe's serving side (design sections 1 and 3, R20, R22, R23, R27,
//! R28; WIRE.md sections 4.5, 5.1, 5.3 and 5.4), sans-IO like [`Conn`]: no sockets,
//! no threads, no clock reads.
//!
//! A [`Server`] owns ONE `SendHub`, the connections keyed by `ConnId` (iterated in ascending id
//! order), the per-level and per-uid connection counters, the configured limits and the
//! backend. A single-threaded driver calls [`Server::accept`], [`Server::on_bytes`],
//! [`Server::on_eof`], [`Server::poll`], [`Server::on_tick`], [`Server::output`] and
//! [`Server::wrote`], and finishes every connection it is done with.
//!
//! # Contracts
//!
//! - **`accept` (WIRE.md section 5.4 `refuse`).** `Control` is never served by the probe (design
//!   section 1: it belongs to `act`), a missing peer has no identity, a level at its
//!   `max_connections` or a uid at its
//!   `max_connections_per_uid` on that level is full: all four answer [`Accept::Refused`] with
//!   no hub entry, no counter and no byte. Otherwise the connection is added to the hub, a
//!   [`Conn`] is created and the counters grow (accept when `count < cap`). The peer is captured
//!   once for the per-uid connection counter and selection caps (R23).
//! - **`finish` is the single release path (R22).** It decrements the level and uid counters,
//!   deletes a uid entry that reaches 0, removes the connection from the hub and drops it. It is
//!   idempotent and is the only place that does so; every close path ends in it: the driver
//!   calls it after taking the final bytes (and for an I/O error or a mid-stream drop), and
//!   [`Server::poll`] and [`Server::shutdown`] call it for a closed connection that holds no
//!   final bytes (a silent close, a completed `Draining`, a partly written head). A closed
//!   connection that still holds final bytes stays until the driver took them
//!   ([`Server::take_final`]) and finished it.
//! - **A gone connection is closed.** [`Server::is_closed`] is `true` for an id the server does
//!   not know, so a driver that asks after a sweep closes its socket.
//! - **Writing goes through [`Server::wrote`] only**, which delegates to `Conn::on_written` (that
//!   calls the hub's `wrote` itself, R2); the server never calls the hub's `wrote`.
//!   [`Server::output`] pins the head: never call it to test emptiness.
//! - **Tick delivery (design S25 and S27).** [`Server::on_tick`] asks the registry for at most
//!   one shared tick per due stream, then drives each subscriber through [`Conn::push_tick`] or
//!   [`Conn::end_subscription`]. A request never waits for a later clock or write.
//! - **Timer order (R20), per [`Server::poll`].** Connections are polled in `ConnId` order
//!   (the hello deadline, the reader's age, idle); then the hub's `poll` closes the stalled or
//!   dribbled ones with `slow-client` (again in id order); the first fatal outcome of a
//!   connection wins, so a tie is settled by the order: the hello deadline against the writer
//!   stall on the unread server prefix, and the reader's age (`deadline`) against a stall due in
//!   the same `poll` (the reader's age wins, the hub's `slow-client` finds a closed connection).
//! - **One hub, probe-wide block-pool caps.** The Live and Query pool caps have one probe-wide
//!   value ([`ServerLimits::queue_limits`], S20 and D-W52). The hub's control cap and timers are
//!   the widest of the served levels. The observer's smaller `control_queue_bytes` (design R28) is
//!   enforced by the server after every `on_bytes`: a connection whose queued control bytes
//!   exceed its own level's cap is closed with `slow-client`. A frame is at most
//!   `max_reply_bytes`, below the cap, so this equals the hub's rule (a frame into an empty
//!   control queue is always admitted).
//! - **Every push path ends in `enforce_control`.** The server hands a connection the hub and
//!   the backend through one private method (`drive`), which runs the control-cap check right
//!   after the connection returns. Every path that can queue a frame of a connection (today
//!   `on_bytes`; P5b-2 adds the EVT, END, live and query pushes) MUST go through it and never
//!   call into a `Conn` directly, so a new push cannot forget the per-level cap.
//! - **One stall, one frame-completion value.** The hub has a single value of each, so
//!   [`Server::new`] sets `stall_ms` and `frame_completion_ms` of every served level to the
//!   widest of the three ([`ServerLimits::unified`]): what `hello.limits` announces is what the
//!   hub enforces, and a mismatched [`ServerLimits`] cannot be silently half-applied.
//!   [`Server::limits`] returns the unified bounds.
//! - **`status` (WIRE.md section 4.5).** The backend handed to the connections is wrapped so that
//!   `clients` carries the number of connections of each served level that are not closed
//!   (observe, operator, observer, in that order, 0 included). A closed connection that waits
//!   for its final bytes is no longer a client, but it keeps its slot toward the caps
//!   (`accept`) until [`Server::finish`] released it.
//! - **Shutdown has no clock and no flag.** [`Server::shutdown`] closes every connection with
//!   `shutting-down` ([`Conn::close_for`] reads no time). The server keeps no stopping flag: the
//!   driver stops calling [`Server::accept`] after `shutdown` (an `accept` after it would
//!   register a connection that nothing closes).
//! - **The stop path ends in [`Server::stopped`].** `shutdown` closes every connection and the
//!   driver finishes the ones that held final bytes ([`Server::take_final`]); then the driver
//!   calls [`Server::stopped`], which hands the backend its one stop notice
//!   ([`Backend::stopped`]) after the last `connection_closed` of that stop path. It runs on
//!   both stop causes (a `SIGTERM` and an internal sampler stop) and never on an ordinary turn,
//!   so a backend with buffered state (the probe's store) publishes it exactly when serving has
//!   ended. The server calls it nowhere else and does not guard a second call: the driver's one
//!   call site is the contract.

use std::collections::{BTreeMap, HashMap};
use std::hash::Hash;

use crate::backend::{Backend, BackendError, Identity, StatusInfo, TickData};
use crate::codes::{Code, Detail, Pool};
use crate::conn::{Conn, Peer, QueryPending};
use crate::hub::{ConnId, QueryOutcome, QueueLimits, SendHub};
use crate::limits::{ConnLimits, Level, LevelLimits, ProbeLimits};
use crate::query::{
    self, CursorBinding, CursorTable, CursorTarget, PendingSeries, ProcsArgs, QueryBackend,
    QueryBounds, QuerySourceError, QueryViewId, SeriesArgs, SeriesPosition, SnapshotArgs,
    TierCatalog, TierChoice,
};
use crate::registry::{Delivery, SelectionStreams, StreamLimits};
use crate::selection::Selection;
use crate::tick::{query_block, BlockBounds};

/// The levels the probe serves, in the order `status.clients` lists them.
const SERVED: [Level; 3] = [Level::Observe, Level::Operator, Level::Observer];

/// The configured bounds of the served levels (`Control` belongs to `act`). Probe-wide keys
/// live once in `probe`; only per-level facts live in each level.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ServerLimits {
    /// The one probe-wide configuration.
    pub probe: ProbeLimits,
    /// The bounds of the `observe` level.
    pub observe: LevelLimits,
    /// The bounds of the `operator` level.
    pub operator: LevelLimits,
    /// The bounds of the `observer` level.
    pub observer: LevelLimits,
}

impl ServerLimits {
    /// The WIRE.md section 5.1 defaults of every served level. The fields are public, but the
    /// two timers `stall_ms` and `frame_completion_ms` are one value for the whole server:
    /// [`Server::new`] unifies them ([`ServerLimits::unified`]).
    #[must_use]
    pub fn new() -> ServerLimits {
        ServerLimits {
            probe: ProbeLimits::new(),
            observe: LevelLimits::for_level(Level::Observe),
            operator: LevelLimits::for_level(Level::Operator),
            observer: LevelLimits::for_level(Level::Observer),
        }
    }

    /// The per-level bounds of `level`; `None` for `Control`, which the probe never serves.
    #[must_use]
    pub fn get(&self, level: Level) -> Option<&LevelLimits> {
        match level {
            Level::Observe => Some(&self.observe),
            Level::Operator => Some(&self.operator),
            Level::Observer => Some(&self.observer),
            Level::Control => None,
        }
    }

    /// The effective bounds of one served connection.
    #[must_use]
    pub fn conn_limits(&self, level: Level) -> Option<ConnLimits> {
        self.get(level)
            .copied()
            .map(|limits| ConnLimits::new(level, limits, self.probe))
    }

    /// These bounds with the server-wide facts unified (design S20): the two hub timers are the
    /// widest; `max_block_bytes` is clamped to both connection pools. Probe-wide values are
    /// never min/max-unified between levels. [`Server::new`] applies it.
    #[must_use]
    pub fn unified(&self) -> ServerLimits {
        let first = self.observe.stall_ms.max(self.operator.stall_ms);
        let stall_ms = first.max(self.observer.stall_ms);
        let first = self.observe.frame_completion_ms;
        let first = first.max(self.operator.frame_completion_ms);
        let frame_completion_ms = first.max(self.observer.frame_completion_ms);
        let mut out = *self;
        out.probe = out.probe.clamped();
        for limits in [&mut out.observe, &mut out.operator, &mut out.observer] {
            limits.stall_ms = stall_ms;
            limits.frame_completion_ms = frame_completion_ms;
        }
        out
    }

    /// The unified row and byte bounds shared by every live selection stream (design S20).
    #[must_use]
    pub fn stream_limits(&self) -> StreamLimits {
        StreamLimits {
            bounds: self.probe.block_bounds(),
        }
    }

    /// The caps of the one hub: Live and Query pools are probe-wide; the control queue and timers
    /// use the widest value of all served levels (the observer's smaller control queue is
    /// enforced by the server, see the module docs).
    #[must_use]
    pub fn queue_limits(&self) -> QueueLimits {
        let observe = ConnLimits::new(Level::Observe, self.observe, self.probe).queue_limits();
        let operator = ConnLimits::new(Level::Operator, self.operator, self.probe).queue_limits();
        let observer = ConnLimits::new(Level::Observer, self.observer, self.probe).queue_limits();
        QueueLimits {
            control_queue_bytes: observe
                .control_queue_bytes
                .max(operator.control_queue_bytes)
                .max(observer.control_queue_bytes),
            stall_ns: observe
                .stall_ns
                .max(operator.stall_ns)
                .max(observer.stall_ns),
            frame_completion_ns: observe
                .frame_completion_ns
                .max(operator.frame_completion_ns)
                .max(observer.frame_completion_ns),
            ..observe
        }
    }
}

impl Default for ServerLimits {
    fn default() -> ServerLimits {
        ServerLimits::new()
    }
}

/// The answer of [`Server::accept`].
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Accept {
    /// The connection is registered under this id.
    Accepted(ConnId),
    /// Refused: the driver closes the socket at once, no byte written, nothing counted.
    Refused,
}

impl Accept {
    /// The id of an accepted connection.
    #[must_use]
    pub fn id(self) -> Option<ConnId> {
        match self {
            Accept::Accepted(id) => Some(id),
            Accept::Refused => None,
        }
    }
}

/// The connection counters: per level and per (level, uid); an entry at 0 does not exist.
#[derive(Debug, Default)]
struct Counts {
    levels: HashMap<Level, u32>,
    uids: HashMap<(Level, u32), u32>,
}

fn decrement<K: Eq + Hash>(map: &mut HashMap<K, u32>, key: K) {
    let left = match map.get_mut(&key) {
        Some(count) => {
            *count = count.saturating_sub(1);
            *count
        }
        None => return,
    };
    if left == 0 {
        map.remove(&key);
    }
}

fn scan_age_ms(published_mono_ns: u64, now_ns: u64) -> u32 {
    let age = now_ns.saturating_sub(published_mono_ns) / 1_000_000;
    u32::try_from(age).unwrap_or(u32::MAX)
}

fn reply_fits(conn: &Conn, corr: u32, result: &str) -> bool {
    let cap = usize::try_from(conn.reply_cap()).unwrap_or(usize::MAX);
    if conn.json_mode() {
        let line = format!("{{\"ok\":true,\"corr\":{corr},\"result\":{result}}}");
        line.len() <= cap
    } else {
        let payload = crate::encode::ok_payload(result);
        payload.len() <= cap
    }
}

impl Counts {
    fn level(&self, level: Level) -> u32 {
        self.levels.get(&level).copied().unwrap_or(0)
    }

    fn uid(&self, level: Level, uid: u32) -> u32 {
        self.uids.get(&(level, uid)).copied().unwrap_or(0)
    }

    fn add(&mut self, level: Level, uid: u32) {
        let by_level = self.levels.entry(level).or_insert(0);
        *by_level = by_level.saturating_add(1);
        let by_uid = self.uids.entry((level, uid)).or_insert(0);
        *by_uid = by_uid.saturating_add(1);
    }

    fn release(&mut self, level: Level, uid: u32) {
        decrement(&mut self.levels, level);
        decrement(&mut self.uids, (level, uid));
    }
}

/// The backend the connections see: the injected one, with `clients` filled from the
/// connections that are not closed. The connection being driven is not in `others` (the server
/// took it out of the map for the call, see `Server::drive`); it is open and counts as one of
/// level `mine`.
struct StatusView<'a, B> {
    backend: &'a mut B,
    others: &'a BTreeMap<ConnId, Conn>,
    mine: Level,
}

impl<B> StatusView<'_, B> {
    /// The connections of `level` that are not closed.
    fn open(&self, level: Level) -> u32 {
        let others = self
            .others
            .values()
            .filter(|conn| conn.level() == level && !conn.is_closed())
            .count();
        let own = usize::from(self.mine == level);
        u32::try_from(others.saturating_add(own)).unwrap_or(u32::MAX)
    }
}

impl<B: Backend> Backend for StatusView<'_, B> {
    fn identity(&self) -> Identity {
        self.backend.identity()
    }

    fn status(&self) -> StatusInfo {
        let mut status = self.backend.status();
        let mut clients = Vec::new();
        for level in SERVED {
            clients.push((level, self.open(level)));
        }
        status.clients = clients;
        status
    }

    fn current(&self, selection: &Selection, max_rows: u32) -> Result<TickData, BackendError> {
        self.backend.current(selection, max_rows)
    }

    fn annotate(
        &mut self,
        conn: ConnId,
        peer: &Peer,
        args: &crate::backend::AnnotateArgs,
    ) -> Result<crate::backend::AnnotateReply, crate::backend::AnnotateRefusal> {
        self.backend.annotate(conn, peer, args)
    }

    fn events(
        &mut self,
        args: &crate::backend::EventsArgs,
    ) -> Result<crate::backend::EventWindow, crate::backend::PageRefusal> {
        self.backend.events(args)
    }

    fn spans(
        &mut self,
        args: &crate::backend::SpansArgs,
    ) -> Result<crate::backend::SpanWindow, crate::backend::PageRefusal> {
        self.backend.spans(args)
    }

    fn resource_limits(
        &self,
        args: &crate::resource_limits::LimitsArgs,
    ) -> Result<
        crate::resource_limits::LimitsFacts,
        crate::resource_limits::LimitsRefusal,
    > {
        self.backend.resource_limits(args)
    }

    fn connection_closed(&mut self, conn: ConnId) {
        self.backend.connection_closed(conn);
    }
}

/// The serving core: one hub, the connections, the counters and the backend (module docs).
pub struct Server<B: Backend + QueryBackend> {
    limits: ServerLimits,
    hub: SendHub,
    conns: BTreeMap<ConnId, Conn>,
    counts: Counts,
    streams: SelectionStreams,
    catalog: TierCatalog,
    cursors: CursorTable,
    backend: B,
}

impl<B: Backend + QueryBackend> Server<B> {
    /// A server with no connection.
    #[must_use]
    pub fn new(limits: ServerLimits, backend: B) -> Server<B> {
        let limits = limits.unified();
        let hub = SendHub::new(limits.queue_limits());
        let streams = SelectionStreams::new(limits.stream_limits());
        let catalog = TierCatalog::from_status(&backend.status());
        Server {
            limits,
            hub,
            conns: BTreeMap::new(),
            counts: Counts::default(),
            streams,
            catalog,
            cursors: CursorTable::default(),
            backend,
        }
    }

    /// A connection of `level` arrived at `now_ns`. `peer` is the credentials the driver read
    /// from the socket (`None`: unreadable, refused). The server has no stopping flag: after
    /// [`Server::shutdown`] the driver stops calling `accept`.
    pub fn accept(&mut self, level: Level, peer: Option<Peer>, now_ns: u64) -> Accept {
        let Some(peer) = peer else {
            return Accept::Refused;
        };
        let Some(conn_limits) = self.limits.conn_limits(level) else {
            return Accept::Refused;
        };
        if self.counts.level(level) >= conn_limits.level.max_connections {
            return Accept::Refused;
        }
        if self.counts.uid(level, peer.uid) >= conn_limits.level.max_connections_per_uid {
            return Accept::Refused;
        }
        let uid = peer.uid;
        let id = self.hub.add(now_ns);
        let conn = Conn::new(id, level, peer, &conn_limits, now_ns);
        self.counts.add(level, uid);
        self.conns.insert(id, conn);
        Accept::Accepted(id)
    }

    /// Bytes arrived on `id` at `now_ns` (an unknown id is ignored).
    pub fn on_bytes(&mut self, id: ConnId, bytes: &[u8], now_ns: u64) {
        self.drive(id, |c, hub, back, streams| {
            c.on_bytes(bytes, now_ns, hub, back, streams);
        });
        self.serve_queries(now_ns);
    }

    /// The peer of `id` ended its stream.
    pub fn on_eof(&mut self, id: ConnId, now_ns: u64) {
        self.drive(id, |c, hub, _back, streams| c.on_eof(now_ns, hub, streams));
    }

    /// One sampler tick (design S11 and S25): build the due selection streams, then deliver
    /// every push or stream-ending delivery through the per-connection drive path in registry order.
    pub fn on_tick(&mut self, now_ns: u64) {
        let deliveries = self.streams.on_tick(&self.backend);
        for delivery in deliveries {
            match delivery {
                Delivery::Push { tick, to } => {
                    for key in to {
                        self.drive(key.conn, |conn, hub, _backend, _streams| {
                            conn.push_tick(key.corr, &tick, now_ns, hub);
                        });
                    }
                }
                Delivery::End { to, code, detail } => {
                    for key in to {
                        self.drive(key.conn, |conn, hub, _backend, _streams| {
                            conn.end_subscription(key.corr, code, &detail, now_ns, hub);
                        });
                    }
                }
            }
        }
    }

    /// The clock reached `now_ns` (R20): every connection's timers in `ConnId` order, then the
    /// hub's `slow-client` closes, then a sweep of the closed connections that hold no final
    /// bytes. Returns the ids the sweep finished, ascending.
    pub fn poll(&mut self, now_ns: u64) -> Vec<ConnId> {
        for conn in self.conns.values_mut() {
            conn.poll(now_ns, &mut self.hub);
        }
        for (id, _close) in self.hub.poll(now_ns) {
            if let Some(conn) = self.conns.get_mut(&id) {
                conn.close_for(Code::SlowClient, &mut self.hub);
            }
        }
        self.expire_cursors(now_ns);
        self.sweep()
    }

    /// The unwritten rest of the head of `id` as `[prefix part, tail part]`; `None` when the
    /// queue is empty, the connection is closed or unknown. The first call pins the head.
    pub fn output(&mut self, id: ConnId, now_ns: u64) -> Option<[&[u8]; 2]> {
        if self.is_closed(id) {
            return None;
        }
        self.hub.head(id, now_ns)
    }

    /// The driver wrote `n` bytes of the head [`Server::output`] offered.
    pub fn wrote(&mut self, id: ConnId, n: usize, now_ns: u64) {
        if let Some(conn) = self.conns.get_mut(&id) {
            conn.on_written(n, now_ns, &mut self.hub);
        }
    }

    /// The final bytes of a closed connection (module docs): taken once.
    pub fn take_final(&mut self, id: ConnId) -> Option<Vec<u8>> {
        self.conns.get_mut(&id).and_then(Conn::take_final)
    }

    /// Whether `id` is finished: closed, or no longer known.
    #[must_use]
    pub fn is_closed(&self, id: ConnId) -> bool {
        match self.conns.get(&id) {
            Some(conn) => conn.is_closed(),
            None => true,
        }
    }

    /// Release `id`: counters, uid entry, hub entry, the connection. Idempotent (module docs).
    /// Until then a closed connection holds its slot toward the caps.
    pub fn finish(&mut self, id: ConnId) {
        let Some(conn) = self.conns.remove(&id) else {
            return;
        };
        self.backend.connection_closed(id);
        for view in self.cursors.abort_conn(id) {
            self.backend.release_view(view);
        }
        self.counts.release(conn.level(), conn.peer().uid);
        self.streams.release_conn(id);
        self.hub.remove(id);
    }

    /// Close every connection with `shutting-down` (the server is stopping). Returns the ids
    /// of the connections that hold no final bytes and were finished, ascending; the driver
    /// takes the final bytes of the others and finishes them.
    pub fn shutdown(&mut self) -> Vec<ConnId> {
        for conn in self.conns.values_mut() {
            conn.close_for(Code::ShuttingDown, &mut self.hub);
        }
        self.sweep()
    }

    /// The stop path is over: every connection the stop path closed is finished. Hand the
    /// backend its one stop notice ([`Backend::stopped`]), after the last
    /// [`Server::finish`] of that path, so a backend with buffered state publishes it once.
    ///
    /// The driver calls it once per served process and the server calls it nowhere else; see the
    /// module docs. The server keeps no flag, so a second call reaches the backend again.
    pub fn stopped(&mut self) {
        self.backend.stopped();
    }

    /// The connection of `id`, if known.
    #[must_use]
    pub fn conn(&self, id: ConnId) -> Option<&Conn> {
        self.conns.get(&id)
    }

    /// Every known connection id, ascending.
    #[must_use]
    pub fn ids(&self) -> Vec<ConnId> {
        self.conns.keys().copied().collect()
    }

    /// The number of known connections.
    #[must_use]
    pub fn conn_count(&self) -> usize {
        self.conns.len()
    }

    /// The connections counted at `level`.
    #[must_use]
    pub fn count(&self, level: Level) -> u32 {
        self.counts.level(level)
    }

    /// The connections counted at `level` for peer `uid`.
    #[must_use]
    pub fn uid_count(&self, level: Level, uid: u32) -> u32 {
        self.counts.uid(level, uid)
    }

    /// The number of (level, uid) counter entries (0 when no connection is counted).
    #[must_use]
    pub fn uid_entries(&self) -> usize {
        self.counts.uids.len()
    }

    /// The hub, read-only (pools, queue sizes).
    #[must_use]
    pub fn hub(&self) -> &SendHub {
        &self.hub
    }

    /// The shared selection streams, read-only.
    #[must_use]
    pub fn streams(&self) -> &SelectionStreams {
        &self.streams
    }

    /// The bounds the server runs with: the ones given to [`Server::new`], unified
    /// ([`ServerLimits::unified`]).
    #[must_use]
    pub fn limits(&self) -> &ServerLimits {
        &self.limits
    }

    /// The backend.
    #[must_use]
    pub fn backend(&self) -> &B {
        &self.backend
    }

    /// The backend, mutable (tests and the bring-up change what it answers).
    pub fn backend_mut(&mut self) -> &mut B {
        &mut self.backend
    }

    /// The immutable tier catalog captured at construction.
    #[must_use]
    pub fn tiers(&self) -> &TierCatalog {
        &self.catalog
    }

    /// The live cursor count.
    #[must_use]
    pub fn cursor_count(&self) -> usize {
        self.cursors.len()
    }

    /// The current reference count of a query view.
    #[must_use]
    pub fn view_references(&self, view: QueryViewId) -> u32 {
        self.cursors.references(view)
    }

    /// Invalidate a source view and every cursor bound to it.
    pub fn invalidate_query_view(&mut self, view: QueryViewId) {
        self.abort_view(view);
    }

    fn abort_view(&mut self, view: QueryViewId) {
        let release = self.cursors.invalidate(view);
        for view in release {
            self.backend.release_view(view);
        }
    }

    /// Run `act` on connection `id` with the hub and the status-filling backend, then enforce
    /// the control cap. The ONE path through which a connection is handed the hub: every push
    /// path of the server goes through it (module docs), so none can skip `enforce_control`.
    /// The connection is out of the map during `act`, which lets the backend view read the
    /// others; an unknown id does nothing.
    fn drive<F>(&mut self, id: ConnId, act: F)
    where
        F: FnOnce(&mut Conn, &mut SendHub, &mut dyn Backend, &mut SelectionStreams),
    {
        let Some(mut conn) = self.conns.remove(&id) else {
            return;
        };
        let view = StatusView {
            backend: &mut self.backend,
            others: &self.conns,
            mine: conn.level(),
        };
        let mut view = view;
        let backend: &mut dyn Backend = &mut view;
        act(&mut conn, &mut self.hub, backend, &mut self.streams);
        self.conns.insert(id, conn);
        self.enforce_control(id);
    }

    /// Close `id` with `slow-client` when its queued control bytes exceed its level's cap.
    fn enforce_control(&mut self, id: ConnId) {
        let Some(conn) = self.conns.get_mut(&id) else {
            return;
        };
        if conn.is_closed() {
            return;
        }
        let Some(limits) = self.limits.get(conn.level()) else {
            return;
        };
        let cap = usize::try_from(limits.control_queue_bytes).unwrap_or(usize::MAX);
        if self.hub.queued(id).control > cap {
            conn.close_for(Code::SlowClient, &mut self.hub);
        }
    }

    /// Release every cursor-payload view whose token lifetime ended (no request waits, so this
    /// is the only housekeeping the cursor table needs).
    fn expire_cursors(&mut self, now_ns: u64) {
        for view in self.cursors.expire(now_ns) {
            self.backend.release_view(view);
        }
    }

    fn query_bounds(&self, conn: &Conn) -> QueryBounds {
        let limits = conn.limits();
        QueryBounds {
            max_rows: limits.probe.max_rows,
            max_block_buckets: limits.level.max_block_buckets,
            max_block_bytes: limits.probe.max_block_bytes,
        }
    }

    fn cursor_binding(&self, conn: &Conn, verb: &'static str, arguments: Vec<u8>) -> CursorBinding {
        let identity = self.backend.identity();
        CursorBinding {
            boot_id: identity.boot_id,
            epoch: identity.epoch,
            level: conn.level(),
            uid: conn.peer().uid,
            verb,
            arguments,
        }
    }

    fn release_view(&mut self, view: QueryViewId) {
        if self.cursors.release_view(view) {
            self.backend.release_view(view);
        }
    }

    fn invalidate_view(&mut self, view: QueryViewId) {
        self.abort_view(view);
    }

    /// Answer every query request the connections accepted in this serving turn, then finish
    /// the connections it closed. No request record survives the turn (WIRE.md D-W49).
    fn serve_queries(&mut self, now_ns: u64) {
        self.expire_cursors(now_ns);
        let ids: Vec<ConnId> = self
            .conns
            .iter()
            .filter_map(|(id, conn)| conn.has_queries().then_some(*id))
            .collect();
        for id in ids {
            let Some(mut conn) = self.conns.remove(&id) else {
                continue;
            };
            for (corr, query) in conn.take_queries() {
                if conn.is_closed() {
                    break;
                }
                match query {
                    QueryPending::Snapshot(args) => {
                        self.serve_snapshot(&mut conn, corr, *args, now_ns)
                    }
                    QueryPending::Series(args) => self.serve_series(&mut conn, corr, *args, now_ns),
                    QueryPending::Procs(args) => self.serve_procs(&mut conn, corr, *args, now_ns),
                }
                conn.finish_query(&mut self.hub);
            }
            self.conns.insert(id, conn);
            self.enforce_control(id);
            if self.is_closed(id) && !self.conns.get(&id).is_some_and(Conn::has_final) {
                self.finish(id);
            }
        }
    }

    /// The refusal for a query whose exact frame does not fit the Query pools now (design
    /// D-W50): the connection's own pool is `too-many-requests`, the shared pool is `budget`.
    fn query_pool_refusal(&self, conn: &Conn, len: usize) -> (Code, Detail) {
        if !self.hub.conn_query_room(conn.id(), len) {
            (Code::TooManyRequests, Detail::Empty)
        } else {
            (Code::Budget, Detail::Pool(Pool::Query))
        }
    }

    fn serve_snapshot(&mut self, conn: &mut Conn, corr: u32, args: SnapshotArgs, now_ns: u64) {
        if let TierChoice::Explicit(tier) = args.request.tier {
            if self.catalog.explicit(tier).is_none() {
                conn.push_query_error(corr, Code::NotFound, &Detail::Empty, now_ns, &mut self.hub);
                return;
            }
        }
        let bounds = self.query_bounds(conn);
        let view = match self.backend.snapshot_open(&args.request, now_ns, bounds) {
            Ok(view) => view,
            Err(error) => {
                let (code, detail) = query::snapshot_open_error(error);
                conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
                return;
            }
        };
        self.cursors.add_view(QueryViewId::Snapshot(view.id));
        if let Err(error) =
            query::validate_snapshot_meta(&view.meta, &args.request, &self.catalog, bounds.max_rows)
        {
            self.release_view(QueryViewId::Snapshot(view.id));
            let (code, detail) = match error {
                QuerySourceError::Budget(Pool::Rows) => (Code::Budget, Detail::Pool(Pool::Rows)),
                _ => (Code::Internal, Detail::Empty),
            };
            conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
            return;
        }
        if args.request.provenance {
            let Some(cells) = query::provenance_cells(&view.meta) else {
                self.release_view(QueryViewId::Snapshot(view.id));
                conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
                return;
            };
            if cells > query::MAX_PROVENANCE_CELLS {
                self.release_view(QueryViewId::Snapshot(view.id));
                conn.push_query_error(
                    corr,
                    Code::Budget,
                    &Detail::Pool(Pool::Provenance),
                    now_ns,
                    &mut self.hub,
                );
                return;
            }
        }
        let Some(frame_bytes) = query::snapshot_frame_len(&view.meta) else {
            self.release_view(QueryViewId::Snapshot(view.id));
            conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
            return;
        };
        if frame_bytes > usize::try_from(bounds.max_block_bytes).unwrap_or(usize::MAX) {
            self.release_view(QueryViewId::Snapshot(view.id));
            conn.push_query_error(
                corr,
                Code::Budget,
                &Detail::Pool(Pool::Block),
                now_ns,
                &mut self.hub,
            );
            return;
        }
        if !self.hub.query_room(conn.id(), frame_bytes) {
            self.release_view(QueryViewId::Snapshot(view.id));
            let (code, detail) = self.query_pool_refusal(conn, frame_bytes);
            conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
            return;
        }
        let data = match self.backend.snapshot_read(view.id) {
            Ok(data) => data,
            Err(error) => {
                self.release_view(QueryViewId::Snapshot(view.id));
                let (code, detail) = query::snapshot_read_error(error);
                conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
                return;
            }
        };
        if query::validate_snapshot_data(&view.meta, &data, &args.request, now_ns).is_err() {
            self.release_view(QueryViewId::Snapshot(view.id));
            conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
            return;
        }
        let provenance = data.provenance.clone();
        let result = query::snapshot_result(&view.meta, provenance.as_deref(), now_ns);
        if !reply_fits(conn, corr, &result) {
            self.release_view(QueryViewId::Snapshot(view.id));
            conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
            return;
        }
        let limits = conn.limits();
        let block_bounds = BlockBounds {
            max_rows: limits.probe.max_rows,
            max_block_bytes: limits.probe.max_block_bytes,
        };
        let block = match query_block(data.tick, block_bounds) {
            Ok(block) => block,
            Err(error) => {
                self.release_view(QueryViewId::Snapshot(view.id));
                let (code, detail) = error.refusal();
                conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
                return;
            }
        };
        if block.len() != frame_bytes {
            self.release_view(QueryViewId::Snapshot(view.id));
            conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
            return;
        }
        conn.push_query_rep(corr, &result, now_ns, &mut self.hub);
        if conn.is_closed() {
            self.release_view(QueryViewId::Snapshot(view.id));
            return;
        }
        match conn.push_query_block(corr, block, now_ns, &mut self.hub) {
            QueryOutcome::Queued => {
                self.release_view(QueryViewId::Snapshot(view.id));
                conn.push_query_end(
                    corr,
                    crate::encode::EndReason::Complete,
                    None,
                    now_ns,
                    &mut self.hub,
                );
            }
            QueryOutcome::Backpressure(_) => {
                self.release_view(QueryViewId::Snapshot(view.id));
                conn.push_query_end_error(
                    corr,
                    Code::Internal,
                    &Detail::Empty,
                    now_ns,
                    &mut self.hub,
                );
            }
        }
    }

    fn serve_series(&mut self, conn: &mut Conn, corr: u32, args: SeriesArgs, now_ns: u64) {
        if args.request.step_ms != 0 && !self.catalog.has_step(args.request.step_ms) {
            conn.push_query_error(
                corr,
                Code::BadRequest,
                &Detail::key("step_ms"),
                now_ns,
                &mut self.hub,
            );
            return;
        }
        let Some(arguments) = query::canonical_series_arguments(&args.request) else {
            conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
            return;
        };
        let binding = self.cursor_binding(conn, "series_batch", arguments);
        let (view, start, owns_active_ref) = if let Some(token) = args.cursor.as_deref() {
            match self.cursors.lookup(token, &binding, now_ns) {
                Ok(CursorTarget::Series { view, position }) => (view, position, false),
                Ok(_) | Err(_) => {
                    conn.push_query_error(
                        corr,
                        Code::CursorInvalid,
                        &Detail::Empty,
                        now_ns,
                        &mut self.hub,
                    );
                    return;
                }
            }
        } else {
            let bounds = self.query_bounds(conn);
            let view = match self.backend.series_open(&args.request, now_ns, bounds) {
                Ok(view) => view,
                Err(error) => {
                    let (code, detail) = query::series_open_error(error, false);
                    conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
                    return;
                }
            };
            self.cursors.add_view(QueryViewId::Series(view.id));
            let start = view.first.unwrap_or(SeriesPosition(0));
            (std::sync::Arc::new(view), start, true)
        };
        let max_rows = conn.limits().probe.max_rows;
        if let Err(error) =
            query::validate_series_view(&view, &args.request, &self.catalog, max_rows)
        {
            if owns_active_ref {
                self.release_view(QueryViewId::Series(view.id));
            }
            let (code, detail) = query::series_open_error(error, args.cursor.is_some());
            conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
            return;
        }
        let dictionary = match query::series_dictionary(&view, &args.request) {
            Ok(dictionary) => dictionary,
            Err(_) => {
                if owns_active_ref {
                    self.release_view(QueryViewId::Series(view.id));
                }
                conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
                return;
            }
        };
        let page = match query::plan_series_page(
            &self.backend,
            query::SeriesPlanInput {
                view: &view,
                request: &args.request,
                permitted_columns: &dictionary.permitted,
                dictionary_len: dictionary.body.len(),
                bounds: self.query_bounds(conn),
                max_blocks: args.max_blocks,
                start,
            },
        ) {
            Ok(page) => page,
            Err(error) => {
                if owns_active_ref {
                    self.release_view(QueryViewId::Series(view.id));
                }
                if error == QuerySourceError::ViewInvalid {
                    self.invalidate_view(QueryViewId::Series(view.id));
                }
                let (code, detail) = match error {
                    QuerySourceError::Budget(Pool::Block) => {
                        (Code::Budget, Detail::Pool(Pool::Block))
                    }
                    other => query::series_group_error(other, args.cursor.is_some()),
                };
                conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
                return;
            }
        };
        // No request waits (D-W49): choose now how many of the planned blocks fit the Query
        // pools, and end the page early with `next` at the first block that does not fit.
        let mut page = page;
        let planned = page.blocks.len();
        let mut take = planned;
        let mut occupied = 0usize;
        for index in 0..planned {
            let plan = page.blocks[index];
            let dictionary_len = (index == 0).then_some(dictionary.body.len());
            let Some(exact) = query::series_plan_frame_len(
                plan.buckets,
                &dictionary.permitted,
                plan.agg,
                dictionary_len,
            ) else {
                if owns_active_ref {
                    self.release_view(QueryViewId::Series(view.id));
                }
                conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
                return;
            };
            if index == 0 && !self.hub.query_room(conn.id(), exact) {
                if owns_active_ref {
                    self.release_view(QueryViewId::Series(view.id));
                }
                let (code, detail) = self.query_pool_refusal(conn, exact);
                conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
                return;
            }
            if !self
                .hub
                .query_room(conn.id(), occupied.saturating_add(exact))
            {
                take = index;
                break;
            }
            occupied = occupied.saturating_add(exact);
        }
        let continuation = if take < planned {
            page.blocks.get(take).map(|plan| plan.start)
        } else {
            page.continuation
        };
        page.blocks.truncate(take);
        if !page.blocks.is_empty() {
            let caps = conn.limits().probe;
            if self.hub.queued_history_streams(conn.id())
                >= usize::try_from(caps.history_streams_per_connection).unwrap_or(usize::MAX)
            {
                if owns_active_ref {
                    self.release_view(QueryViewId::Series(view.id));
                }
                conn.push_query_error(
                    corr,
                    Code::TooManyRequests,
                    &Detail::Empty,
                    now_ns,
                    &mut self.hub,
                );
                return;
            }
            if self.hub.global_queued_history_streams()
                >= usize::try_from(caps.history_streams).unwrap_or(usize::MAX)
            {
                if owns_active_ref {
                    self.release_view(QueryViewId::Series(view.id));
                }
                conn.push_query_error(
                    corr,
                    Code::Budget,
                    &Detail::Pool(Pool::Query),
                    now_ns,
                    &mut self.hub,
                );
                return;
            }
        }
        let (next_token, next_token_owned) = if let Some(position) = continuation {
            match self.cursors.reserve(
                &binding,
                CursorTarget::Series {
                    view: view.clone(),
                    position,
                },
                Some((conn.id(), corr)),
                now_ns,
            ) {
                Ok(reservation) => (Some(reservation.token), reservation.created),
                Err(_) => {
                    if owns_active_ref {
                        self.release_view(QueryViewId::Series(view.id));
                    }
                    conn.push_query_error(
                        corr,
                        Code::Budget,
                        &Detail::Pool(Pool::Cursors),
                        now_ns,
                        &mut self.hub,
                    );
                    return;
                }
            }
        } else {
            (None, false)
        };
        let result = query::series_result(&view, &dictionary.omitted);
        if !reply_fits(conn, corr, &result) {
            if next_token_owned {
                let token = next_token
                    .as_deref()
                    .expect("a created reservation has a token");
                if let Some(view) = self.cursors.abort_reservation(token) {
                    self.backend.release_view(view);
                }
            }
            if owns_active_ref {
                self.release_view(QueryViewId::Series(view.id));
            }
            conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
            return;
        }
        conn.push_query_rep(corr, &result, now_ns, &mut self.hub);
        if conn.is_closed() {
            if owns_active_ref {
                self.release_view(QueryViewId::Series(view.id));
            }
            if next_token_owned {
                let token = next_token
                    .as_deref()
                    .expect("a created reservation has a token");
                if let Some(view) = self.cursors.abort_reservation(token) {
                    self.backend.release_view(view);
                }
            }
            return;
        }
        let state = PendingSeries {
            args,
            view,
            permitted: dictionary.permitted,
            omitted: dictionary.omitted,
            dictionary: dictionary.body,
            page,
            next_block: 0,
            next_token,
            next_token_owned,
            rep_sent: true,
            owns_active_ref,
        };
        self.serve_series_blocks(conn, corr, state, now_ns);
    }

    fn serve_series_blocks(
        &mut self,
        conn: &mut Conn,
        corr: u32,
        mut state: PendingSeries,
        now_ns: u64,
    ) {
        while state.next_block < state.page.blocks.len() {
            if conn.is_closed() {
                self.abort_series_state(&mut state);
                return;
            }
            let plan = state.page.blocks[state.next_block];
            let dictionary = (state.next_block == 0).then_some(state.dictionary.clone());
            let exact = match query::series_plan_frame_len(
                plan.buckets,
                &state.permitted,
                plan.agg,
                dictionary.as_ref().map(Vec::len),
            ) {
                Some(exact) => exact,
                None => {
                    self.fail_series(conn, corr, &mut state, QuerySourceError::Internal, now_ns);
                    return;
                }
            };
            if !self.hub.query_room(conn.id(), exact) {
                self.fail_series(conn, corr, &mut state, QuerySourceError::Internal, now_ns);
                return;
            }
            let data = match self
                .backend
                .series_read(state.view.id, plan.start, plan.buckets)
            {
                Ok(data) => data,
                Err(error) => {
                    self.fail_series(conn, corr, &mut state, error, now_ns);
                    return;
                }
            };
            let identity = self.backend.identity();
            let block = match query::series_block(
                &identity,
                &state.view,
                &state.args.request,
                &state.permitted,
                dictionary,
                plan,
                data,
            ) {
                Ok(block) => block,
                Err(error) => {
                    self.fail_series(conn, corr, &mut state, error, now_ns);
                    return;
                }
            };
            if block.len() != exact {
                self.fail_series(conn, corr, &mut state, QuerySourceError::Internal, now_ns);
                return;
            }
            match conn.push_series_block(corr, block, now_ns, &mut self.hub) {
                QueryOutcome::Queued => {
                    state.next_block += 1;
                }
                QueryOutcome::Backpressure(_) => {
                    self.fail_series(conn, corr, &mut state, QuerySourceError::Internal, now_ns);
                    return;
                }
            }
        }
        self.finish_series_page(conn, corr, &mut state, now_ns);
    }

    fn finish_series_page(
        &mut self,
        conn: &mut Conn,
        corr: u32,
        state: &mut PendingSeries,
        now_ns: u64,
    ) {
        if state
            .next_token
            .as_deref()
            .is_some_and(|token| !self.cursors.expose(token))
        {
            self.abort_series_state(state);
            conn.push_query_end_error(
                corr,
                Code::CursorInvalid,
                &Detail::Empty,
                now_ns,
                &mut self.hub,
            );
            return;
        }
        conn.push_query_end(
            corr,
            if state.page.continuation.is_some() {
                crate::encode::EndReason::Page
            } else {
                crate::encode::EndReason::Complete
            },
            state.next_token.as_deref(),
            now_ns,
            &mut self.hub,
        );
        if conn.is_closed() && state.next_token_owned {
            if let Some(token) = state.next_token.as_deref() {
                if let Some(view) = self.cursors.abort_reservation(token) {
                    self.backend.release_view(view);
                }
            }
        }
        if state.owns_active_ref {
            self.release_view(state.view_id());
            state.owns_active_ref = false;
        }
    }

    fn fail_series(
        &mut self,
        conn: &mut Conn,
        corr: u32,
        state: &mut PendingSeries,
        error: QuerySourceError,
        now_ns: u64,
    ) {
        let (code, detail) = if state.rep_sent {
            query::series_read_end_error(error)
        } else {
            query::series_open_error(error, state.args.cursor.is_some())
        };
        if error == QuerySourceError::ViewInvalid {
            self.abort_series_state(state);
            self.invalidate_view(state.view_id());
        } else {
            self.abort_series_state(state);
        }
        if state.rep_sent {
            conn.push_query_end_error(corr, code, &detail, now_ns, &mut self.hub);
        } else {
            conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
        }
    }

    fn abort_series_state(&mut self, state: &mut PendingSeries) {
        if state.owns_active_ref {
            self.release_view(state.view_id());
            state.owns_active_ref = false;
        }
        if state.next_token_owned {
            let token = state.next_token.take();
            let token = token.as_deref().unwrap_or_default();
            if let Some(view) = self.cursors.abort_reservation(token) {
                self.backend.release_view(view);
            }
        } else {
            state.next_token = None;
        }
        state.next_token_owned = false;
    }

    fn serve_procs(&mut self, conn: &mut Conn, corr: u32, args: ProcsArgs, now_ns: u64) {
        let Some(arguments) = query::canonical_procs_arguments(&args.request) else {
            conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
            return;
        };
        let binding = self.cursor_binding(conn, "procs", arguments);
        let max_rows = conn.limits().probe.max_rows;
        let (view, mut index, mut last, owns_active_ref) =
            if let Some(token) = args.cursor.as_deref() {
                match self.cursors.lookup(token, &binding, now_ns) {
                    Ok(CursorTarget::Procs { view, index, last }) => (view, index, last, false),
                    Ok(_) | Err(_) => {
                        conn.push_query_error(
                            corr,
                            Code::CursorInvalid,
                            &Detail::Empty,
                            now_ns,
                            &mut self.hub,
                        );
                        return;
                    }
                }
            } else {
                match self.backend.procs_open(&args.request, now_ns, max_rows) {
                    Ok(view) => {
                        self.cursors.add_view(QueryViewId::Procs(view.id));
                        (view, 0, None, true)
                    }
                    Err(error) => {
                        let (code, detail) = query::procs_open_error(error);
                        conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
                        return;
                    }
                }
            };
        if view.row_count > max_rows || view.scanned > view.total || view.published_mono_ns > now_ns
        {
            if owns_active_ref {
                self.release_view(QueryViewId::Procs(view.id));
            }
            conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
            return;
        }
        let mut rows = Vec::new();
        let mut terminal = index >= view.row_count;
        while index < view.row_count
            && rows.len() < usize::try_from(args.limit).unwrap_or(usize::MAX)
        {
            let row = match self
                .backend
                .procs_read(view.id, index, &args.request.fields)
            {
                Ok(Some(row)) => row,
                Ok(None) => {
                    if owns_active_ref {
                        self.release_view(QueryViewId::Procs(view.id));
                    }
                    conn.push_query_error(
                        corr,
                        Code::Internal,
                        &Detail::Empty,
                        now_ns,
                        &mut self.hub,
                    );
                    return;
                }
                Err(error) => {
                    let (code, detail) = query::procs_read_error(error, args.cursor.is_some());
                    if error == QuerySourceError::ViewInvalid {
                        if owns_active_ref {
                            self.release_view(QueryViewId::Procs(view.id));
                        }
                        self.invalidate_view(QueryViewId::Procs(view.id));
                    } else if owns_active_ref {
                        self.release_view(QueryViewId::Procs(view.id));
                    }
                    conn.push_query_error(corr, code, &detail, now_ns, &mut self.hub);
                    return;
                }
            };
            if !query::validate_proc_row(&row, &args.request.fields, last) {
                if owns_active_ref {
                    self.release_view(QueryViewId::Procs(view.id));
                }
                conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
                return;
            }
            last = Some((row.pid, row.start_ticks));
            rows.push(row);
            index = index.saturating_add(1);
            terminal = index >= view.row_count;
            let probe_next = (!terminal).then_some("c0000000000000000");
            let candidate = query::procs_result(
                &rows,
                &args.request.fields,
                scan_age_ms(view.published_mono_ns, now_ns),
                &view,
                probe_next,
            );
            if !reply_fits(conn, corr, &candidate) {
                if rows.len() == 1 {
                    if owns_active_ref {
                        self.release_view(QueryViewId::Procs(view.id));
                    }
                    conn.push_query_error(
                        corr,
                        Code::Internal,
                        &Detail::Empty,
                        now_ns,
                        &mut self.hub,
                    );
                    return;
                }
                rows.pop();
                index = index.saturating_sub(1);
                last = rows.last().map(|row| (row.pid, row.start_ticks));
                terminal = index >= view.row_count;
                break;
            }
        }
        let (next_token, next_token_owned) = if !terminal {
            match self.cursors.reserve(
                &binding,
                CursorTarget::Procs {
                    view: view.clone(),
                    index,
                    last,
                },
                Some((conn.id(), corr)),
                now_ns,
            ) {
                Ok(reservation) => (Some(reservation.token), reservation.created),
                Err(_) => {
                    if owns_active_ref {
                        self.release_view(QueryViewId::Procs(view.id));
                    }
                    conn.push_query_error(
                        corr,
                        Code::Budget,
                        &Detail::Pool(Pool::Cursors),
                        now_ns,
                        &mut self.hub,
                    );
                    return;
                }
            }
        } else {
            (None, false)
        };
        let result = query::procs_result(
            &rows,
            &args.request.fields,
            scan_age_ms(view.published_mono_ns, now_ns),
            &view,
            next_token.as_deref(),
        );
        if !reply_fits(conn, corr, &result) {
            if next_token_owned {
                let token = next_token
                    .as_deref()
                    .expect("a created reservation has a token");
                if let Some(view) = self.cursors.abort_reservation(token) {
                    self.backend.release_view(view);
                }
            }
            if owns_active_ref {
                self.release_view(QueryViewId::Procs(view.id));
            }
            conn.push_query_error(corr, Code::Internal, &Detail::Empty, now_ns, &mut self.hub);
            return;
        }
        conn.push_query_rep(corr, &result, now_ns, &mut self.hub);
        if let Some(token) = next_token.as_deref() {
            if conn.is_closed() {
                if next_token_owned {
                    if let Some(view) = self.cursors.abort_reservation(token) {
                        self.backend.release_view(view);
                    }
                }
            } else {
                self.cursors.expose(token);
            }
        }
        if owns_active_ref {
            self.release_view(QueryViewId::Procs(view.id));
        }
    }

    /// Finish every closed connection that holds no final bytes; the ids, ascending.
    fn sweep(&mut self) -> Vec<ConnId> {
        let mut done = Vec::new();
        for (id, conn) in &self.conns {
            if conn.is_closed() && !conn.has_final() {
                done.push(*id);
            }
        }
        for id in &done {
            self.finish(*id);
        }
        done
    }
}

#[cfg(test)]
mod tests {
    use std::collections::{BTreeMap, BTreeSet};
    use std::sync::{Arc, Mutex};

    use crate::hub::{Close, ConnId, LiveOutcome, Pools, QueryOutcome, TickForms};
    use hostobs_proto::dict::{
        Aggregation, Entry, MetricFacts, MetricKind, MetricScope, MetricSource, MetricUnit,
        MetricValueType,
    };
    use hostobs_proto::envelope::{check_end, check_rep};
    use hostobs_proto::frame::{decode_block_with, Block, FrameType};
    use hostobs_proto::stream_dicts::StreamDicts;

    use super::{Accept, Server, ServerLimits, SERVED};
    use crate::backend::{
        AnnotateArgs, AnnotateKind, AnnotateRefusal, AnnotateReply, Backend, BackendError,
        FixedBackend, Identity, StatusInfo, TickData, TickInfo, TierInfo,
    };
    use crate::codes::{Code, Detail, Pool};
    use crate::conn::{Peer, State, SERVER_MINOR};
    use crate::encode::{control_frame, error_line, server_prefix};
    use crate::limits::{Level, LevelLimits};
    use crate::query::{
        CursorBinding, CursorTarget, HistoryBlockData, HistoryBucket, HistoryColumn, ProcField,
        ProcProjectionId, ProcRow, ProcScanId, ProcScanView, ProcsRequest, QueryBackend,
        QueryColumnMeta, QuerySourceError, QueryViewId, SeriesGroup, SeriesPosition, SeriesRequest,
        SeriesView, SeriesViewId, SnapshotData, SnapshotMeta, SnapshotRequest, SnapshotSubjectMeta,
        SnapshotView, SnapshotViewId, Tier, TierChoice, CURSOR_LIFETIME_NS, MAX_CURSOR_ENTRIES,
    };
    use crate::registry::{Delivery, SelectionCaps, SubKey};
    use crate::selection::{Sel, Selection};
    use crate::test_json::Value;
    use crate::tick::BlockBounds;

    const MS: u64 = 1_000_000;
    const HELLO_ARGS: &str = r#"{"client":"t","proto":{"major":1,"minor":2}}"#;
    const BEGIN_ARGS: &str = concat!(
        r#"{"kind":"begin","name":"run","key":null,"ctx":{},"#,
        r#""outcome":null,"code":null,"attrs":{}}"#,
    );
    const POINT_ARGS: &str = concat!(
        r#"{"kind":"point","name":"run","key":null,"ctx":{},"#,
        r#""outcome":null,"code":null,"attrs":{}}"#,
    );
    const CURRENT_ARGS: &str = r#"{"selection":{"entities":[{"inc":1}],"metrics":["m"]}}"#;

    fn req(corr: u32, verb: &str) -> Vec<u8> {
        request(corr, verb, "{}")
    }

    fn request(corr: u32, verb: &str, args: &str) -> Vec<u8> {
        let args = if verb == "hello" { HELLO_ARGS } else { args };
        let json = format!("{{\"verb\":\"{verb}\",\"args\":{args}}}");
        control_frame(FrameType::Req, corr, json.as_bytes())
    }

    fn subscribe_args(inc: u64, interval_ms: u32) -> String {
        format!(
            "{{\"selection\":{{\"entities\":[{{\"inc\":{inc}}}],\"metrics\":[\"m\"]}},\
             \"interval_ms\":{interval_ms}}}"
        )
    }

    fn line(corr: u32, verb: &str, args: &str) -> Vec<u8> {
        format!("{{\"corr\":{corr},\"verb\":\"{verb}\",\"args\":{args}}}\n").into_bytes()
    }

    fn text(bytes: &[u8]) -> String {
        String::from_utf8_lossy(bytes).into_owned()
    }

    fn client_prefix(minor: u16) -> Vec<u8> {
        server_prefix(1, minor).to_vec()
    }

    /// `(type, corr, payload text)` of every frame of `bytes` (well-formed input only).
    fn frames(bytes: &[u8]) -> Vec<(u8, u32, String)> {
        let mut out = Vec::new();
        let mut rest = bytes;
        while rest.len() >= 12 {
            let len = u32::from_le_bytes([rest[0], rest[1], rest[2], rest[3]]);
            let len = usize::try_from(len).expect("len");
            let corr = u32::from_le_bytes([rest[8], rest[9], rest[10], rest[11]]);
            out.push((rest[4], corr, text(&rest[12..len])));
            rest = &rest[len..];
        }
        out
    }

    /// `(type, corr, whole frame)` of every complete frame in `bytes`.
    fn raw_frames(bytes: &[u8]) -> Vec<(u8, u32, Vec<u8>)> {
        let mut out = Vec::new();
        let mut rest = bytes;
        while rest.len() >= 12 {
            let len = u32::from_le_bytes([rest[0], rest[1], rest[2], rest[3]]);
            let len = usize::try_from(len).expect("len");
            assert!(len >= 12 && len <= rest.len());
            let corr = u32::from_le_bytes([rest[8], rest[9], rest[10], rest[11]]);
            out.push((rest[4], corr, rest[..len].to_vec()));
            rest = &rest[len..];
        }
        out
    }

    fn frame_payload(frame: &[u8]) -> &[u8] {
        frame.get(12..).unwrap_or_default()
    }

    fn is_error(frame: &[u8], code: Code) -> bool {
        let body = text(frame_payload(frame));
        let rep = check_rep(body.as_bytes(), false).expect("REP");
        assert!(!rep.ok, "{body}");
        body.contains(&format!("\"code\":\"{}\"", code.name()))
    }

    fn end_info(frame: &[u8]) -> (bool, u32, u32, Option<String>) {
        let body = frame_payload(frame);
        let end = check_end(body).expect("END");
        let reason = end.reason.map(|range| {
            String::from_utf8(body.get(range).expect("reason range").to_vec()).expect("utf-8")
        });
        (end.ok, end.blocks, end.dropped, reason)
    }

    fn assert_end_ok(frame: &[u8], blocks: u32, dropped: u32, reason: &str) {
        let want = (true, blocks, dropped, Some(reason.to_string()));
        assert_eq!(end_info(frame), want);
    }

    fn accept_block(dicts: &mut StreamDicts, corr: u32, frame: &[u8]) -> Block {
        let decoded = decode_block_with(frame, dicts.held(corr)).expect("stream block");
        dicts.accept(corr, &decoded).expect("dictionary transition");
        decoded
    }

    fn stamped_fields(frame: &[u8]) -> (u32, u32) {
        let corr = u32::from_le_bytes([frame[8], frame[9], frame[10], frame[11]]);
        let n_sec = usize::from(u16::from_le_bytes([frame[12], frame[13]]));
        let dropped_at = 16 + 8 * n_sec + 72;
        let dropped = u32::from_le_bytes([
            frame[dropped_at],
            frame[dropped_at + 1],
            frame[dropped_at + 2],
            frame[dropped_at + 3],
        ]);
        (corr, dropped)
    }

    fn xorshift(state: &mut u64) -> u64 {
        let mut x = *state;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        *state = x;
        x
    }

    /// A block frame of `len` zero bytes: no section (`n_sec` 0), enough for the hub to pin.
    fn block(len: usize) -> Arc<[u8]> {
        Arc::from(vec![0u8; len])
    }

    /// A subscription tick whose two forms are the same bytes, at generation 1.
    struct Tick {
        bytes: Arc<[u8]>,
    }

    impl TickForms for Tick {
        fn generation(&self) -> u32 {
            1
        }

        fn bare(&self) -> Option<Arc<[u8]>> {
            Some(Arc::clone(&self.bytes))
        }

        fn dict_form(&self) -> Arc<[u8]> {
            Arc::clone(&self.bytes)
        }
    }

    struct TickAt {
        generation: u32,
        bytes: Arc<[u8]>,
    }

    impl TickForms for TickAt {
        fn generation(&self) -> u32 {
            self.generation
        }

        fn bare(&self) -> Option<Arc<[u8]>> {
            Some(Arc::clone(&self.bytes))
        }

        fn dict_form(&self) -> Arc<[u8]> {
            Arc::clone(&self.bytes)
        }
    }

    fn pools(live: usize, query: usize) -> Pools {
        Pools {
            live,
            query,
            control: 0,
        }
    }

    /// The driver the server expects: it writes what `output` offers, takes the final bytes
    /// and finishes closed connections.
    struct Driver {
        server: Server<FixedBackend>,
        now: u64,
        out: BTreeMap<ConnId, Vec<u8>>,
        opened: Vec<ConnId>,
        uids: Vec<u32>,
    }

    struct CloseRecordingBackend {
        fixed: FixedBackend,
        closed: Arc<Mutex<Vec<(ConnId, u64)>>>,
        /// Every call of `stopped`, carrying the number of closes recorded before it, so a test
        /// can see that the notice comes once and only after the last `connection_closed`.
        stopped: Arc<Mutex<Vec<usize>>>,
        now_ns: u64,
    }

    // A closed connection releases its views after `finish`; this backend creates none, so it
    // answers the query seam with the explicit "no source yet" budget refusal.
    crate::unavailable_query_backend!(
        CloseRecordingBackend,
        crate::codes::Pool::Rows,
        crate::codes::Pool::Procs
    );

    impl Backend for CloseRecordingBackend {
        fn identity(&self) -> Identity {
            self.fixed.identity()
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
            args: &AnnotateArgs,
        ) -> Result<AnnotateReply, AnnotateRefusal> {
            let span = match args.kind {
                AnnotateKind::Begin | AnnotateKind::End => Some(1),
                AnnotateKind::Point => None,
            };
            Ok(AnnotateReply {
                t_mono_ns: self.now_ns,
                span,
            })
        }

        fn events(
            &mut self,
            args: &crate::backend::EventsArgs,
        ) -> Result<crate::backend::EventWindow, crate::backend::PageRefusal> {
            self.fixed.events(args)
        }

        fn spans(
            &mut self,
            args: &crate::backend::SpansArgs,
        ) -> Result<crate::backend::SpanWindow, crate::backend::PageRefusal> {
            self.fixed.spans(args)
        }

        fn resource_limits(
            &self,
            args: &crate::resource_limits::LimitsArgs,
        ) -> Result<
            crate::resource_limits::LimitsFacts,
            crate::resource_limits::LimitsRefusal,
        > {
            self.fixed.resource_limits(args)
        }

        fn connection_closed(&mut self, conn: ConnId) {
            self.closed        fn connection_closed(&mut self, conn: ConnId) {
            self.closed
                .lock()
                .expect("close-recording lock")
                .push((conn, self.now_ns));
        }

        fn stopped(&mut self) {
            let closed = self.closed.lock().expect("close-recording lock").len();
            self.stopped
                .lock()
                .expect("stop-recording lock")
                .push(closed);
        }
    }

    fn drain_output<B: Backend + QueryBackend>(server: &mut Server<B>, id: ConnId, now_ns: u64) {
        while let Some(written) = server
            .output(id, now_ns)
            .map(|[first, second]| first.len().saturating_add(second.len()))
        {
            if written == 0 {
                break;
            }
            server.wrote(id, written, now_ns);
        }
    }

    impl Driver {
        fn new() -> Driver {
            Driver::with(ServerLimits::new())
        }

        fn with(limits: ServerLimits) -> Driver {
            Driver {
                server: Server::new(limits, FixedBackend::new()),
                now: 0,
                out: BTreeMap::new(),
                opened: Vec::new(),
                uids: Vec::new(),
            }
        }

        /// Remember a uid the run used: `assert_clean` checks its pools.
        fn note_uid(&mut self, uid: u32) {
            if !self.uids.contains(&uid) {
                self.uids.push(uid);
            }
        }

        fn try_open(&mut self, level: Level, uid: u32) -> Accept {
            let peer = Peer {
                uid,
                pid: Some(7),
                comm: None,
                cgroup: None,
            };
            let accept = self.server.accept(level, Some(peer), self.now);
            if let Accept::Accepted(id) = accept {
                self.opened.push(id);
                self.note_uid(uid);
            }
            accept
        }

        /// Push a Live tick of `len` bytes into the hub queue of `id`, as P5b-2 will.
        fn push_live(&mut self, id: ConnId, stream: u32, len: usize) -> LiveOutcome {
            let tick = Tick { bytes: block(len) };
            self.server.hub.push_live(id, stream, &tick, self.now)
        }

        /// Push a Query block of `len` bytes into the hub queue of `id`.
        fn push_query(&mut self, id: ConnId, stream: u32, len: usize) -> QueryOutcome {
            let bytes = block(len);
            self.server.hub.push_query(id, stream, bytes, self.now)
        }

        fn open(&mut self, level: Level, uid: u32) -> ConnId {
            match self.try_open(level, uid) {
                Accept::Accepted(id) => id,
                Accept::Refused => panic!("accept refused"),
            }
        }

        fn send(&mut self, id: ConnId, bytes: &[u8]) {
            self.server.on_bytes(id, bytes, self.now);
        }

        fn eof(&mut self, id: ConnId) {
            self.server.on_eof(id, self.now);
        }

        fn tick(&mut self, ns: u64) -> Vec<ConnId> {
            self.now += ns;
            self.server.poll(self.now)
        }

        fn server_tick(&mut self) {
            self.server.on_tick(self.now);
        }

        fn state(&self, id: ConnId) -> Option<State> {
            self.server.conn(id).map(|conn| conn.state())
        }

        fn close_code(&self, id: ConnId) -> Option<Code> {
            self.server.conn(id).and_then(|conn| conn.close_code())
        }

        /// Write at most `max` bytes of the head queue of `id`.
        fn pump(&mut self, id: ConnId, max: usize) -> usize {
            let mut total = 0;
            while total < max {
                let chunk: Vec<u8> = match self.server.output(id, self.now) {
                    Some([a, b]) => [a, b].concat(),
                    None => break,
                };
                let take = chunk.len().min(max - total);
                if take == 0 {
                    break;
                }
                self.out
                    .entry(id)
                    .or_default()
                    .extend_from_slice(&chunk[..take]);
                self.server.wrote(id, take, self.now);
                total += take;
            }
            total
        }

        fn take_out(&mut self, id: ConnId) -> Vec<u8> {
            self.out.remove(&id).unwrap_or_default()
        }

        /// What a driver does with a closed connection: the final bytes, then `finish`.
        fn close_out(&mut self, id: ConnId) {
            if let Some(last) = self.server.take_final(id) {
                self.out.entry(id).or_default().extend_from_slice(&last);
            }
            self.server.finish(id);
        }

        fn settle_all(&mut self) {
            for id in self.server.ids() {
                if self.server.is_closed(id) {
                    self.close_out(id);
                }
            }
        }

        fn ready(&mut self, id: ConnId) {
            let mut input = client_prefix(2);
            input.extend_from_slice(&req(1, "hello"));
            self.send(id, &input);
            self.pump(id, usize::MAX);
            self.take_out(id);
            assert_eq!(self.state(id), Some(State::Ready));
        }
    }

    fn assert_clean(d: &Driver, what: &str) {
        assert_eq!(d.server.conn_count(), 0, "{what}: connections left");
        for level in Level::ALL {
            assert_eq!(d.server.count(level), 0, "{what}: level counter {level:?}");
        }
        assert_eq!(d.server.uid_entries(), 0, "{what}: uid entries left");
        assert_eq!(d.server.hub().global_pools(), Pools::default(), "{what}");
        for id in &d.opened {
            assert_eq!(d.server.hub().queued(*id), Pools::default(), "{what}");
        }
        assert_eq!(d.server.streams.live_selections(), 0, "{what}: streams");
        assert_eq!(d.server.streams.subscribers(), 0, "{what}: subscribers");
        for uid in &d.uids {
            assert_eq!(
                d.server.streams.uid_selections(*uid),
                0,
                "{what}: selections of uid {uid}"
            );
        }
        let stale = d.server.hub().poll(u64::MAX);
        assert!(stale.is_empty(), "{what}: hub entry left");
    }

    fn selection(inc: u64) -> Selection {
        Selection::new(vec![Sel::Inc(inc)], vec![String::from("m")]).expect("selection")
    }

    fn live_data(seq: u64, label: &str) -> TickData {
        let mut data = TickData::example(seq, &[1], &["m"]);
        for entry in &mut data.entries {
            if let Entry::Entity { label: held, .. } = entry {
                *held = label.to_string();
            }
        }
        data
    }

    fn put_current(d: &mut Driver, selected: &Selection, data: TickData) {
        d.server
            .backend_mut()
            .current
            .insert(selected.clone(), Ok(data));
    }

    /// Queue the subscribe REQ and drain its REP; the first block waits for an explicit tick.
    fn wire_subscribe(d: &mut Driver, id: ConnId, corr: u32, inc: u64, interval_ms: u32) {
        let args = subscribe_args(inc, interval_ms);
        d.send(id, &request(corr, "subscribe", &args));
        d.pump(id, usize::MAX);
        let out = d.take_out(id);
        let raw = raw_frames(&out);
        assert_eq!(raw.len(), 1);
        assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), corr));
        let body = raw[0].2.get(12..).unwrap_or_default();
        assert!(check_rep(body, false).expect("subscribe REP").ok);
        assert_eq!(d.server.conn(id).map(|conn| conn.subscriptions()), Some(1));
    }

    fn stream_block_len(d: &ServerLimits, data: &TickData) -> usize {
        crate::tick::query_block(
            data.clone(),
            BlockBounds {
                max_rows: d.probe.max_rows,
                max_block_bytes: u32::MAX,
            },
        )
        .expect("query block length")
        .len()
    }

    fn query_bound_limits(need: usize) -> ServerLimits {
        let mut limits = ServerLimits::new();
        let size = u32::try_from(need).expect("query size");
        limits.probe.query_queue_bytes = size;
        limits.probe.max_block_bytes = size;
        limits
    }

    /// Fill `blocker`'s own connection Query pool with `len` bytes.
    fn fill_query(d: &mut Driver, blocker: ConnId, len: usize) {
        assert_eq!(d.push_query(blocker, 99, len), QueryOutcome::Queued);
    }

    /// Register a real Conn and registry subscription before 2d serves the wire verb.
    fn register(d: &mut Driver, id: ConnId, corr: u32, inc: u64) {
        let Some(conn) = d.server.conn(id) else {
            return;
        };
        let level = conn.level();
        if !level.serves_blocks() {
            return;
        }
        let limits = d.server.limits.get(level).expect("served level");
        let caps = SelectionCaps {
            per_uid: limits.max_uid_selections,
            per_probe: limits.max_selections,
        };
        if caps.per_uid == 0 || caps.per_probe == 0 {
            return;
        }
        let uid = d.server.conn(id).expect("conn").peer().uid;
        let now_ns = d.now;
        let selected = selection(inc);
        let expected_selection = selected.clone();
        let key = SubKey { conn: id, corr };
        d.server.drive(id, |conn, hub, backend, streams| {
            conn.subscribe_for_server_test(corr, selected, now_ns, hub, backend, streams);
        });
        assert_eq!(d.server.conn(id).map(|conn| conn.subscriptions()), Some(1));
        assert_eq!(d.server.streams.subscribers(), 1);
        assert_eq!(d.server.streams.live_selections(), 1);
        assert_eq!(d.server.streams.uid_selections(uid), 1);
        assert_eq!(
            d.server.streams.selection_of(key),
            Some(&expected_selection)
        );
    }

    // ---- accept rows (WIRE.md 5.1 and 5.4 `refuse`) ----

    #[test]
    fn accept_row_level_cap_refuses_at_count_equal_cap() {
        let mut limits = ServerLimits::new();
        limits.observe.max_connections = 2;
        let mut d = Driver::with(limits);
        let first = d.open(Level::Observe, 1);
        assert_eq!(d.server.count(Level::Observe), 1);
        d.open(Level::Observe, 2);
        assert_eq!(d.try_open(Level::Observe, 3), Accept::Refused);
        assert_eq!(d.server.count(Level::Observe), 2);
        let other = d.try_open(Level::Operator, 3);
        assert!(matches!(other, Accept::Accepted(_)));
        d.server.finish(first);
        assert!(matches!(d.try_open(Level::Observe, 3), Accept::Accepted(_)));
        assert_eq!(d.server.count(Level::Observe), 2);
    }

    #[test]
    fn accept_row_uid_cap_is_per_level() {
        let mut limits = ServerLimits::new();
        limits.observe.max_connections_per_uid = 2;
        limits.operator.max_connections_per_uid = 1;
        let mut d = Driver::with(limits);
        let first = d.open(Level::Observe, 7);
        d.open(Level::Observe, 7);
        assert_eq!(d.try_open(Level::Observe, 7), Accept::Refused);
        assert!(matches!(d.try_open(Level::Observe, 8), Accept::Accepted(_)));
        let operator = d.try_open(Level::Operator, 7);
        assert!(matches!(operator, Accept::Accepted(_)));
        assert_eq!(d.try_open(Level::Operator, 7), Accept::Refused);
        assert_eq!(d.server.uid_count(Level::Observe, 7), 2);
        assert_eq!(d.server.uid_count(Level::Operator, 7), 1);
        d.server.finish(first);
        assert!(matches!(d.try_open(Level::Observe, 7), Accept::Accepted(_)));
    }

    #[test]
    fn accept_row_default_operator_caps_are_8_and_4() {
        let mut d = Driver::new();
        for _ in 0..4 {
            d.open(Level::Operator, 1);
        }
        assert_eq!(d.try_open(Level::Operator, 1), Accept::Refused);
        for _ in 0..4 {
            d.open(Level::Operator, 2);
        }
        assert_eq!(d.try_open(Level::Operator, 3), Accept::Refused);
        assert_eq!(d.server.count(Level::Operator), 8);
        assert_eq!(d.server.uid_entries(), 2);
    }

    #[test]
    fn dw53_observe_level_cap_refuses_a_seventeenth_uid() {
        let mut limits = ServerLimits::new();
        assert_eq!(limits.observe.max_connections, 16);
        // Make the level, not the uid cap, the only possible refusal at 17.
        limits.observe.max_connections_per_uid = limits.observe.max_connections + 1;
        let mut d = Driver::with(limits);
        for _ in 0..16 {
            assert!(matches!(d.try_open(Level::Observe, 7), Accept::Accepted(_)));
        }
        assert_eq!(d.server.count(Level::Observe), 16);
        assert_eq!(d.server.uid_count(Level::Observe, 7), 16);
        assert_eq!(d.try_open(Level::Observe, 7), Accept::Refused);
        assert_eq!(d.try_open(Level::Observe, 8), Accept::Refused);
        assert_eq!(d.server.count(Level::Observe), 16);
        assert_eq!(d.server.uid_count(Level::Observe, 7), 16);
        assert_eq!(d.server.uid_count(Level::Observe, 8), 0);
    }

    #[test]
    fn accept_row_refusal_counts_nothing_and_consumes_no_id() {
        let mut limits = ServerLimits::new();
        limits.observe.max_connections = 1;
        let mut d = Driver::with(limits);
        let first = d.open(Level::Observe, 1);
        assert_eq!(d.try_open(Level::Observe, 2), Accept::Refused);
        assert_eq!(d.server.conn_count(), 1);
        assert_eq!(d.server.count(Level::Observe), 1);
        assert_eq!(d.server.uid_count(Level::Observe, 2), 0);
        assert_eq!(d.server.uid_entries(), 1);
        d.server.finish(first);
        let next = d.open(Level::Observe, 2);
        assert_eq!(next, ConnId(first.0 + 1));
    }

    #[test]
    fn accept_row_control_level_and_missing_peer_are_refused_uncounted() {
        let mut d = Driver::new();
        let peer = Peer {
            uid: 1,
            pid: Some(7),
            comm: None,
            cgroup: None,
        };
        let control = d.server.accept(Level::Control, Some(peer), 0);
        assert_eq!(control, Accept::Refused);
        assert_eq!(d.server.accept(Level::Observe, None, 0), Accept::Refused);
        assert_eq!(d.server.accept(Level::Observer, None, 0), Accept::Refused);
        assert_clean(&d, "refused");
        assert_eq!(d.open(Level::Observe, 1), ConnId(1));
    }

    #[test]
    fn accept_stores_the_peer_and_arms_the_hello_deadline() {
        let mut d = Driver::new();
        let id = d.open(Level::Observer, 42);
        let conn = d.server.conn(id).expect("conn");
        assert_eq!(
            conn.peer(),
            &Peer {
                uid: 42,
                pid: Some(7),
                comm: None,
                cgroup: None,
            }
        );
        assert_eq!(conn.state(), State::Undecided);
        assert_eq!(d.server.uid_count(Level::Observer, 42), 1);
        d.tick(5_001 * MS);
        assert!(d.server.is_closed(id));
    }

    #[test]
    fn accept_serves_an_invisible_pid_and_keeps_the_uid_cap_authoritative() {
        let mut limits = ServerLimits::new();
        limits.observe.max_connections_per_uid = 1;
        let mut d = Driver::with(limits);
        let invisible = Peer {
            uid: 42,
            pid: None,
            comm: None,
            cgroup: None,
        };
        let expected = invisible.clone();
        let id = match d.server.accept(Level::Observe, Some(invisible), 0) {
            Accept::Accepted(id) => id,
            Accept::Refused => panic!("peer with invisible pid was refused"),
        };
        assert_eq!(d.server.conn(id).expect("conn").peer(), &expected);
        assert_eq!(d.server.uid_count(Level::Observe, 42), 1);

        assert_eq!(
            d.server.accept(
                Level::Observe,
                Some(Peer {
                    uid: 42,
                    pid: Some(99),
                    comm: Some(String::from("different-label")),
                    cgroup: None,
                }),
                0,
            ),
            Accept::Refused
        );
        assert_eq!(d.server.uid_count(Level::Observe, 42), 1);
    }

    // ---- R22: every close path releases everything ----

    type Path = fn(&mut Driver, Level);

    fn ready_with_reply(d: &mut Driver, level: Level) -> ConnId {
        let id = d.open(level, 1000);
        d.ready(id);
        d.send(id, &req(2, "status"));
        id
    }

    fn path_silent_eof(d: &mut Driver, level: Level) {
        let id = d.open(level, 1000);
        register(d, id, 2, 1);
        d.eof(id);
        assert!(d.server.is_closed(id));
    }

    fn path_unknown_mode(d: &mut Driver, level: Level) {
        let id = d.open(level, 1000);
        register(d, id, 2, 1);
        d.send(id, b"X");
        assert_eq!(d.close_code(id), Some(Code::UnknownMode));
    }

    fn path_major_mismatch(d: &mut Driver, level: Level) {
        let id = d.open(level, 1000);
        register(d, id, 2, 1);
        d.send(id, &server_prefix(2, 0));
        assert_eq!(d.close_code(id), Some(Code::UnsupportedVersion));
    }

    fn path_closing_with_final(d: &mut Driver, level: Level) {
        let id = d.open(level, 1000);
        d.ready(id);
        register(d, id, 2, 1);
        d.send(id, &req(0, "status"));
        assert_eq!(d.close_code(id), Some(Code::BadFrame));
        assert!(d.server.conn(id).is_some_and(|conn| conn.has_final()));
    }

    fn path_draining_done(d: &mut Driver, level: Level) {
        let id = ready_with_reply(d, level);
        register(d, id, 4, 1);
        d.eof(id);
        assert_eq!(d.state(id), Some(State::Draining));
        d.pump(id, usize::MAX);
        assert!(d.server.is_closed(id));
    }

    fn path_driver_finish_mid_stream(d: &mut Driver, level: Level) {
        let id = ready_with_reply(d, level);
        register(d, id, 4, 1);
        assert!(!d.server.is_closed(id));
        d.server.finish(id);
    }

    fn path_shutdown(d: &mut Driver, level: Level) {
        let id = ready_with_reply(d, level);
        register(d, id, 4, 1);
        d.server.shutdown();
    }

    fn path_slow_client_from_the_hub(d: &mut Driver, level: Level) {
        let id = ready_with_reply(d, level);
        register(d, id, 4, 1);
        d.tick(5_001 * MS);
        assert!(d.server.is_closed(id));
    }

    fn path_idle(d: &mut Driver, level: Level) {
        let id = d.open(level, 1000);
        d.ready(id);
        d.tick(300_001 * MS);
        assert!(d.server.is_closed(id));
    }

    fn path_frame_too_large(d: &mut Driver, level: Level) {
        let id = d.open(level, 1000);
        d.ready(id);
        register(d, id, 2, 1);
        d.send(id, &[0x40, 0x9C, 0, 0, 1, 0, 0, 0, 5, 0, 0, 0]);
        assert_eq!(d.close_code(id), Some(Code::FrameTooLarge));
    }

    fn path_request_deadline(d: &mut Driver, level: Level) {
        let id = d.open(level, 1000);
        d.ready(id);
        register(d, id, 2, 1);
        d.send(id, &[0x0C]);
        let deadline_ms = d
            .server
            .limits()
            .get(level)
            .expect("served level")
            .request_deadline_ms;
        d.tick(u64::from(deadline_ms).saturating_mul(MS).saturating_add(1));
        assert_eq!(d.close_code(id), Some(Code::Deadline));
    }

    fn path_hello_timer(d: &mut Driver, level: Level) {
        let id = d.open(level, 1000);
        register(d, id, 2, 1);
        d.send(id, &client_prefix(2));
        let deadline_ms = d
            .server
            .limits()
            .get(level)
            .expect("served level")
            .hello_deadline_ms;
        d.tick(u64::from(deadline_ms).saturating_mul(MS).saturating_add(1));
        assert!(d.server.is_closed(id));
    }

    #[test]
    fn r22_every_close_path_returns_counters_pools_and_hub_to_zero() {
        let paths: [(&str, Path); 12] = [
            ("silent eof", path_silent_eof),
            ("unknown mode", path_unknown_mode),
            ("major mismatch", path_major_mismatch),
            ("closing with final", path_closing_with_final),
            ("draining done", path_draining_done),
            ("driver finish mid-stream", path_driver_finish_mid_stream),
            ("shutdown", path_shutdown),
            ("slow client from the hub", path_slow_client_from_the_hub),
            ("idle", path_idle),
            ("frame too large", path_frame_too_large),
            ("request deadline", path_request_deadline),
            ("hello timer", path_hello_timer),
        ];
        let mut limits = ServerLimits::new();
        limits.observe.hello_deadline_ms = 10_000;
        limits.operator.hello_deadline_ms = 10_000;
        limits.observer.hello_deadline_ms = 10_000;
        for level in SERVED {
            for &(name, path) in &paths {
                let mut d = Driver::with(limits);
                path(&mut d, level);
                d.settle_all();
                assert_clean(&d, name);
            }
        }
    }

    #[test]
    fn r22_finish_is_idempotent_and_leaves_other_connections_counted() {
        let mut d = Driver::new();
        let a = d.open(Level::Observe, 5);
        let b = d.open(Level::Observe, 5);
        d.server.finish(a);
        d.server.finish(a);
        d.server.finish(ConnId(99));
        assert_eq!(d.server.count(Level::Observe), 1);
        assert_eq!(d.server.uid_count(Level::Observe, 5), 1);
        assert_eq!(d.server.uid_entries(), 1);
        assert_eq!(d.server.conn_count(), 1);
        assert!(d.server.is_closed(a));
        assert!(!d.server.is_closed(b));
        d.server.finish(b);
        d.server.finish(b);
        assert_clean(&d, "after both");
    }

    #[test]
    fn r22_a_closed_connection_with_final_bytes_stays_until_taken_then_finished() {
        let mut d = Driver::new();
        let id = d.open(Level::Observe, 1);
        d.send(id, b"X");
        assert!(d.tick(MS).is_empty());
        assert_eq!(d.server.count(Level::Observe), 1);
        let last = d.server.take_final(id).expect("final");
        assert!(text(&last).contains("unknown-mode"));
        assert_eq!(d.server.take_final(id), None);
        assert_eq!(d.tick(MS), vec![id]);
        assert_clean(&d, "swept after take");
    }

    #[test]
    fn r22_a_closed_connection_offers_no_output_and_ignores_wrote() {
        let mut d = Driver::new();
        let id = ready_with_reply(&mut d, Level::Observe);
        assert!(d.server.output(id, 0).is_some());
        let before = d.server.conn(id).map(|conn| conn.bytes_written());
        d.server.shutdown();
        assert!(d.server.output(id, 0).is_none());
        d.server.wrote(id, 5, 0);
        let after = d.server.conn(id).map(|conn| conn.bytes_written());
        assert!(before.is_some());
        assert_eq!(before, after);
        d.settle_all();
        assert_clean(&d, "after shutdown");
    }

    // ---- R22 with real Live and Query frames in the hub ----

    const LIVE_LEN: usize = 200;
    const QUERY_LEN: usize = 300;

    /// A ready connection of uid 1000 whose hub queue holds a Live tick, a Query block, a second
    /// Live tick and a status reply. The head is pinned (`query_first` puts the Query block
    /// there) and `written` bytes of it are reported written (0: pinned, not partial).
    fn loaded(d: &mut Driver, level: Level, query_first: bool, written: usize) -> ConnId {
        let id = d.open(level, 1000);
        d.ready(id);
        if query_first {
            assert_eq!(d.push_query(id, 2, QUERY_LEN), QueryOutcome::Queued);
            assert_eq!(d.push_live(id, 1, LIVE_LEN), LiveOutcome::Queued);
        } else {
            assert_eq!(d.push_live(id, 1, LIVE_LEN), LiveOutcome::Queued);
            assert_eq!(d.push_query(id, 2, QUERY_LEN), QueryOutcome::Queued);
        }
        assert_eq!(d.push_live(id, 3, LIVE_LEN), LiveOutcome::Queued);
        // The synthetic Query block above uses corr=2; keep the status request's corr distinct.
        d.send(id, &req(4, "status"));
        let held = pools(2 * LIVE_LEN, QUERY_LEN);
        let queued = d.server.hub().queued(id);
        assert_eq!((queued.live, queued.query), (held.live, held.query));
        assert!(queued.control > 0);
        assert_eq!(d.server.hub().global_pools(), held);
        let head = if query_first { QUERY_LEN } else { LIVE_LEN };
        let offered = d.server.output(id, d.now).map(|[a, b]| a.len() + b.len());
        assert_eq!(offered, Some(head));
        if written > 0 {
            d.server.wrote(id, written, d.now);
            assert!(d.server.hub().head_partial(id));
        }
        id
    }

    type LoadedPath = fn(&mut Driver, ConnId);

    fn loaded_finish(d: &mut Driver, id: ConnId) {
        d.server.finish(id);
    }

    fn loaded_shutdown(d: &mut Driver, _id: ConnId) {
        d.server.shutdown();
    }

    /// The hub closed `id` for a slow client. A conn whose head was partly written has no final
    /// bytes (the head is not abandoned mid-frame), so the same `poll` already swept it and its
    /// code is gone; a conn with final bytes stays, with the code.
    fn assert_slow_client_closed(d: &Driver, id: ConnId) {
        assert!(d.server.is_closed(id));
        if let Some(code) = d.close_code(id) {
            assert_eq!(code, Code::SlowClient);
        }
    }

    fn loaded_slow_client(d: &mut Driver, id: ConnId) {
        d.tick(5_001 * MS);
        assert_slow_client_closed(d, id);
    }

    fn loaded_eof_then_slow_client(d: &mut Driver, id: ConnId) {
        d.eof(id);
        assert_eq!(d.state(id), Some(State::Draining));
        d.tick(5_001 * MS);
        assert_slow_client_closed(d, id);
    }

    fn loaded_bad_frame(d: &mut Driver, id: ConnId) {
        d.send(id, &req(0, "status"));
        assert_eq!(d.close_code(id), Some(Code::BadFrame));
    }

    fn loaded_eof_inside_a_frame(d: &mut Driver, id: ConnId) {
        d.send(id, &req(3, "status")[..5]);
        d.eof(id);
        assert!(d.server.is_closed(id));
        assert_eq!(d.close_code(id), None);
    }

    #[test]
    fn r22_pools_return_to_zero_with_real_frames_queued_on_every_close_path() {
        let paths: [(&str, LoadedPath); 6] = [
            ("driver finish mid-stream", loaded_finish),
            ("shutdown", loaded_shutdown),
            ("slow client from the hub", loaded_slow_client),
            ("eof then slow client", loaded_eof_then_slow_client),
            ("bad frame", loaded_bad_frame),
            ("eof inside a frame", loaded_eof_inside_a_frame),
        ];
        for level in SERVED {
            for query_first in [false, true] {
                for written in [0usize, 10] {
                    for &(name, path) in &paths {
                        let mut d = Driver::new();
                        let id = loaded(&mut d, level, query_first, written);
                        path(&mut d, id);
                        d.settle_all();
                        assert_clean(&d, name);
                    }
                }
            }
        }
    }

    #[test]
    fn r22_a_closed_connection_keeps_only_its_pinned_head_in_the_pools_until_finish() {
        for written in [0usize, 10] {
            let mut d = Driver::new();
            let id = loaded(&mut d, Level::Observe, false, written);
            loaded_bad_frame(&mut d, id);
            let head = pools(LIVE_LEN, 0);
            assert_eq!(d.server.hub().queued(id), head);
            assert_eq!(d.server.hub().global_pools(), head);
            let has_final = d.server.conn(id).is_some_and(|conn| conn.has_final());
            assert_eq!(has_final, written == 0);
            d.settle_all();
            assert_clean(&d, "bad frame with a pinned head");
        }
    }

    #[test]
    fn the_hub_counts_only_connection_and_global_pools() {
        let max_rows = ServerLimits::new().probe.max_rows;
        let first = crate::tick::query_block(
            live_data(5, "first"),
            BlockBounds {
                max_rows,
                max_block_bytes: u32::MAX,
            },
        )
        .expect("first query block");
        let second = crate::tick::query_block(
            live_data(6, "second-query-block"),
            BlockBounds {
                max_rows,
                max_block_bytes: u32::MAX,
            },
        )
        .expect("second query block");
        assert_ne!(first.len(), second.len());
        let query_cap = first.len().max(second.len());
        let mut limits = ServerLimits::new();
        // Each connection fits one block; two blocks fit only the global pool.
        limits.probe.query_queue_bytes = u32::try_from(query_cap).expect("query cap");
        let mut d = Driver::with(limits);
        let a = d.open(Level::Observe, 1000);
        let b = d.open(Level::Observe, 1000);
        assert_eq!(d.push_live(a, 1, 200), LiveOutcome::Queued);
        assert_eq!(d.push_live(b, 1, 500), LiveOutcome::Queued);
        let now = d.now;
        assert_eq!(
            d.server.hub.push_query(a, 2, Arc::clone(&first), now),
            QueryOutcome::Queued
        );
        assert_eq!(
            d.server.hub.push_query(b, 2, Arc::clone(&second), now),
            QueryOutcome::Queued
        );
        let query = first.len() + second.len();
        assert_eq!(d.server.hub().global_pools(), pools(700, query));
        assert_eq!(d.server.hub().queued(a), pools(200, first.len()));
        assert_eq!(d.server.hub().queued(b), pools(500, second.len()));
        d.server.finish(a);
        assert_eq!(d.server.hub().global_pools(), pools(500, second.len()));
        d.server.finish(b);
        assert_clean(&d, "both finished");
    }

    #[test]
    fn dw53_same_uid_currents_both_queue_and_share_the_global_query_pool() {
        let data = live_data(5, "same-uid");
        let max_rows = ServerLimits::new().probe.max_rows;
        let encoded = crate::tick::query_block(
            data.clone(),
            BlockBounds {
                max_rows,
                max_block_bytes: u32::MAX,
            },
        )
        .expect("query block");
        let block = u32::try_from(encoded.len()).expect("block");
        let mut limits = ServerLimits::new();
        // One block fills each connection and a retired one-block uid pool.
        limits.probe.query_queue_bytes = block;
        let mut d = Driver::with(limits);
        let a = d.open(Level::Observe, 1000);
        let b = d.open(Level::Observe, 1000);
        d.ready(a);
        d.ready(b);
        put_current(&mut d, &selection(1), data);
        d.send(a, &request(2, "current", CURRENT_ARGS));
        d.send(b, &request(3, "current", CURRENT_ARGS));
        let block = encoded.len();
        assert_eq!(d.server.hub().queued(a).query, block);
        assert_eq!(d.server.hub().queued(b).query, block);
        assert_eq!(d.server.hub().global_pools().query, 2 * block);
        assert!(!d.server.hub().query_room(a, 1));
        for (id, corr) in [(a, 2), (b, 3)] {
            d.pump(id, usize::MAX);
            let raw = raw_frames(&d.take_out(id));
            assert_eq!(raw.len(), 3);
            assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), corr));
            assert!(
                check_rep(frame_payload(&raw[0].2), false)
                    .expect("current REP")
                    .ok
            );
            assert_eq!((raw[1].0, raw[1].1), (FrameType::Block.code(), corr));
            assert_eq!((raw[2].0, raw[2].1), (FrameType::End.code(), corr));
            assert_end_ok(&raw[2].2, 1, 0, "complete");
            d.server.finish(id);
        }
        assert_clean(&d, "same-uid Query bytes");
    }

    // ---- R20: timer order ----

    #[test]
    fn r20_hello_deadline_beats_the_stall_on_the_unread_prefix() {
        let mut d = Driver::new();
        let id = d.open(Level::Observe, 1000);
        d.send(id, &client_prefix(2));
        d.tick(5_001 * MS);
        assert_eq!(d.close_code(id), Some(Code::Deadline));
        let last = d.server.take_final(id).expect("final");
        assert!(last.starts_with(&server_prefix(1, SERVER_MINOR.min(2))));
        assert!(text(&last).contains("deadline"));
    }

    #[test]
    fn r20_the_stall_wins_when_it_is_the_only_due_timer() {
        let mut limits = ServerLimits::new();
        limits.observe.hello_deadline_ms = 10_000;
        let mut d = Driver::with(limits);
        let id = d.open(Level::Observe, 1000);
        d.send(id, &client_prefix(2));
        d.tick(5_000 * MS);
        assert_eq!(d.close_code(id), None);
        d.tick(MS);
        assert_eq!(d.close_code(id), Some(Code::SlowClient));
        let last = d.server.take_final(id).expect("final");
        assert!(last.starts_with(&server_prefix(1, SERVER_MINOR.min(2))));
        assert!(text(&last).contains("slow-client"));
    }

    #[test]
    fn r20_connections_are_polled_and_swept_in_connection_id_order() {
        let mut d = Driver::new();
        let a = d.open(Level::Observe, 1);
        let b = d.open(Level::Operator, 1);
        let c = d.open(Level::Observer, 1);
        d.server.finish(b);
        let e = d.open(Level::Observe, 2);
        assert!(a < c && c < e);
        assert_eq!(d.tick(5_001 * MS), vec![a, c, e]);
        assert_clean(&d, "ordered sweep");
    }

    /// A ready connection with a status reply queued and pinned at t=0 (nothing written): its
    /// stall is due 5 s later.
    fn ready_with_pinned_reply(d: &mut Driver) -> ConnId {
        let id = ready_with_reply(d, Level::Observe);
        let offered = d.server.output(id, d.now).map(|[a, b]| a.len() + b.len());
        assert!(offered.is_some_and(|len| len > 0));
        id
    }

    #[test]
    fn r20_the_request_age_wins_over_a_stall_due_in_the_same_poll() {
        let mut d = Driver::new();
        let id = ready_with_pinned_reply(&mut d);
        d.send(id, &req(3, "status")[..5]);
        d.tick(5_001 * MS);
        assert!(!d.server.hub().poll(5_001 * MS).is_empty());
        assert_eq!(d.close_code(id), Some(Code::Deadline));
        let last = d.server.take_final(id).expect("final");
        assert!(text(&last).contains("deadline"));
        assert!(!text(&last).contains("slow-client"));
    }

    #[test]
    fn r20_the_stall_wins_when_the_request_age_is_not_yet_due() {
        let mut d = Driver::new();
        let id = ready_with_pinned_reply(&mut d);
        d.now = 1_000 * MS;
        d.send(id, &req(3, "status")[..5]);
        d.tick(4_001 * MS);
        assert_eq!(d.close_code(id), Some(Code::SlowClient));
        let last = d.server.take_final(id).expect("final");
        assert!(text(&last).contains("slow-client"));
    }

    // ---- shutdown ----

    #[test]
    fn shutdown_closes_every_connection_and_hands_out_the_final_bytes() {
        let mut d = Driver::new();
        let undecided = d.open(Level::Observe, 1);
        let awaiting = d.open(Level::Operator, 1);
        d.send(awaiting, &client_prefix(2));
        let partial = d.open(Level::Observe, 2);
        d.send(partial, &client_prefix(2));
        assert_eq!(d.pump(partial, 5), 5);
        let swept = d.server.shutdown();
        assert_eq!(swept, vec![undecided, partial]);
        assert!(d.server.is_closed(awaiting));
        let last = d.server.take_final(awaiting).expect("final");
        assert!(last.starts_with(&server_prefix(1, SERVER_MINOR.min(2))));
        assert!(text(&last).contains("shutting-down"));
        assert_eq!(d.server.take_final(partial), None);
        d.settle_all();
        assert_clean(&d, "shutdown");
    }

    #[test]
    fn shutdown_finishes_each_removed_connection_through_the_close_hook_once() {
        let closed = Arc::new(Mutex::new(Vec::new()));
        let stopped = Arc::new(Mutex::new(Vec::new()));
        let backend = CloseRecordingBackend {
            fixed: FixedBackend::new(),
            closed: Arc::clone(&closed),
            stopped: Arc::clone(&stopped),
            now_ns: 0,
        };
        let mut server = Server::new(ServerLimits::new(), backend);
        let id = match server.accept(
            Level::Observer,
            Some(Peer {
                uid: 31,
                pid: None,
                comm: None,
                cgroup: None,
            }),
            0,
        ) {
            Accept::Accepted(id) => id,
            Accept::Refused => panic!("observer connection should be accepted"),
        };

        assert_eq!(server.shutdown(), vec![id]);
        server.finish(id);
        assert_eq!(*closed.lock().expect("close-recording lock"), vec![(id, 0)]);
    }

    #[test]
    fn stopped_is_forwarded_once_and_after_the_last_connection_closed() {
        let closed = Arc::new(Mutex::new(Vec::new()));
        let stopped = Arc::new(Mutex::new(Vec::new()));
        let backend = CloseRecordingBackend {
            fixed: FixedBackend::new(),
            closed: Arc::clone(&closed),
            stopped: Arc::clone(&stopped),
            now_ns: 0,
        };
        let mut server = Server::new(ServerLimits::new(), backend);
        let peer = |uid| Peer {
            uid,
            pid: None,
            comm: None,
            cgroup: None,
        };
        // One connection the shutdown sweep finishes (it holds no final bytes) and one that holds
        // final bytes, so the driver's own loop takes and finishes it: the two halves of the stop
        // path, in the order the driver runs them.
        let swept_one = server
            .accept(Level::Observer, Some(peer(31)), 0)
            .id()
            .expect("the swept connection is accepted");
        let held = server
            .accept(Level::Observe, Some(peer(32)), 0)
            .id()
            .expect("the held connection is accepted");
        server.on_bytes(held, &client_prefix(2), 0);
        assert!(
            stopped.lock().expect("stop-recording lock").is_empty(),
            "an ordinary turn reaches no stop notice"
        );

        assert_eq!(server.shutdown(), vec![swept_one]);
        assert!(
            stopped.lock().expect("stop-recording lock").is_empty(),
            "the notice waits for the connection that holds final bytes"
        );
        assert!(server.take_final(held).is_some());
        server.finish(held);
        assert_eq!(
            *closed.lock().expect("close-recording lock"),
            vec![(swept_one, 0), (held, 0)]
        );
        assert!(
            stopped.lock().expect("stop-recording lock").is_empty(),
            "the server never calls the notice itself"
        );

        server.stopped();
        assert_eq!(
            *stopped.lock().expect("stop-recording lock"),
            vec![2],
            "one notice, after both connection closes"
        );
    }

    #[test]
    fn conn_open_span_survives_idle_until_peer_eof_and_closes_at_that_turn() {
        let closed = Arc::new(Mutex::new(Vec::new()));
        let stopped = Arc::new(Mutex::new(Vec::new()));
        let backend = CloseRecordingBackend {
            fixed: FixedBackend::new(),
            closed: Arc::clone(&closed),
            stopped: Arc::clone(&stopped),
            now_ns: 0,
        };
        let mut server = Server::new(ServerLimits::new(), backend);
        let id = match server.accept(
            Level::Observer,
            Some(Peer {
                uid: 31,
                pid: None,
                comm: None,
                cgroup: None,
            }),
            0,
        ) {
            Accept::Accepted(id) => id,
            Accept::Refused => panic!("observer connection should be accepted"),
        };

        server.on_bytes(id, &line(1, "hello", HELLO_ARGS), 0);
        drain_output(&mut server, id, 0);
        server.on_bytes(id, &line(2, "annotate", BEGIN_ARGS), 0);
        drain_output(&mut server, id, 0);
        server.on_bytes(id, &line(3, "annotate", POINT_ARGS), 0);
        drain_output(&mut server, id, 0);

        let close_ns = 400_000 * MS;
        assert!(server.poll(close_ns - 1).is_empty());
        assert!(server.conn(id).is_some());
        server.backend_mut().now_ns = close_ns;
        server.on_eof(id, close_ns);
        assert_eq!(server.poll(close_ns), vec![id]);
        assert!(server.conn(id).is_none());
        assert_eq!(
            *closed.lock().expect("close-recording lock"),
            vec![(id, close_ns)]
        );
    }

    // ---- interleaving, status, control cap ----

    fn binary_script() -> Vec<u8> {
        let mut input = client_prefix(2);
        input.extend_from_slice(&req(1, "hello"));
        input.extend_from_slice(&req(2, "status"));
        input
    }

    fn json_script() -> Vec<u8> {
        let mut input = line(1, "hello", HELLO_ARGS);
        input.extend_from_slice(&line(2, "status", "{}"));
        input
    }

    #[test]
    fn two_connections_fed_byte_by_byte_answer_like_a_one_shot_feed() {
        let binary = binary_script();
        let json = json_script();
        let mut whole = Driver::new();
        let wa = whole.open(Level::Observe, 1);
        let wb = whole.open(Level::Observer, 2);
        whole.send(wa, &binary);
        whole.send(wb, &json);
        whole.pump(wa, usize::MAX);
        whole.pump(wb, usize::MAX);
        let mut dribble = Driver::new();
        let da = dribble.open(Level::Observe, 1);
        let db = dribble.open(Level::Observer, 2);
        for index in 0..binary.len().max(json.len()) {
            if let Some(byte) = binary.get(index) {
                dribble.send(da, &[*byte]);
                dribble.pump(da, usize::MAX);
            }
            if let Some(byte) = json.get(index) {
                dribble.send(db, &[*byte]);
                dribble.pump(db, usize::MAX);
            }
        }
        let expected_a = whole.take_out(wa);
        let expected_b = whole.take_out(wb);
        assert!(expected_a.len() > 200 && expected_b.len() > 200);
        assert_eq!(dribble.take_out(da), expected_a);
        assert_eq!(dribble.take_out(db), expected_b);
    }

    #[test]
    fn status_reports_the_connections_of_each_level() {
        let mut d = Driver::new();
        d.open(Level::Observe, 1);
        d.open(Level::Observe, 2);
        d.open(Level::Observer, 1);
        d.open(Level::Observer, 2);
        let last_observer = d.open(Level::Observer, 3);
        let asker = d.open(Level::Operator, 1);
        d.ready(asker);
        d.send(asker, &req(2, "status"));
        d.pump(asker, usize::MAX);
        let out = d.take_out(asker);
        let reply = frames(&out).pop().expect("reply").2;
        let want = r#""clients":{"observe":2,"operator":1,"observer":3}"#;
        assert!(reply.contains(want));
        d.server.finish(last_observer);
        d.send(asker, &req(3, "status"));
        d.pump(asker, usize::MAX);
        let out = d.take_out(asker);
        let reply = frames(&out).pop().expect("reply").2;
        let want = r#""clients":{"observe":2,"operator":1,"observer":2}"#;
        assert!(reply.contains(want));
    }

    fn pipeline_of_forbidden_requests() -> Vec<u8> {
        let mut input = client_prefix(2);
        input.extend_from_slice(&req(1, "hello"));
        for corr in 2..122 {
            input.extend_from_slice(&req(corr, "status"));
        }
        input
    }

    #[test]
    fn the_observer_control_cap_is_enforced_by_the_server() {
        let mut limits = ServerLimits::new();
        limits.observer.control_queue_bytes = 8 * 1024;
        let mut d = Driver::with(limits);
        let id = d.open(Level::Observer, 1);
        d.send(id, &pipeline_of_forbidden_requests());
        assert_eq!(d.close_code(id), Some(Code::SlowClient));
        d.settle_all();
        assert_clean(&d, "control cap");
    }

    #[test]
    fn the_default_observer_cap_admits_the_same_pipeline() {
        let mut d = Driver::new();
        let id = d.open(Level::Observer, 1);
        d.send(id, &pipeline_of_forbidden_requests());
        assert_eq!(d.close_code(id), None);
        assert_eq!(d.state(id), Some(State::Ready));
    }

    #[test]
    fn the_default_hub_caps_match_shared_pools_and_widest_controls() {
        let limits = ServerLimits::new();
        let hub = limits.queue_limits();
        assert_eq!(hub.control_queue_bytes, 2 * 1024 * 1024);
        assert_eq!(hub.client_queue_bytes, 4 * 1024 * 1024);
        assert_eq!(hub.global_live_bytes, 32 * 1024 * 1024);
        assert_eq!(hub.global_query_bytes, 4 * 1024 * 1024);
        assert_eq!(hub.query_queue_bytes, 1024 * 1024);
        assert_eq!(hub.stall_ns, 5_000 * MS);
        assert_eq!(hub.frame_completion_ns, 5_000 * MS);
        assert_eq!(limits.get(Level::Control), None);
    }

    #[test]
    fn the_hub_caps_use_one_probe_pool_and_widest_controls_and_timers() {
        let mut limits = ServerLimits::new();
        limits.probe.client_queue_bytes = 300_000;
        limits.probe.query_queue_bytes = 100_000;
        limits.probe.max_block_bytes = 100_000;
        limits.observe.control_queue_bytes = 100_000;
        limits.operator.control_queue_bytes = 200_000;
        limits.observer.control_queue_bytes = 300_000;
        limits.observe.stall_ms = 8_000;
        limits.operator.stall_ms = 7_000;
        limits.observer.stall_ms = 9_000;
        limits.observe.frame_completion_ms = 6_000;
        limits.operator.frame_completion_ms = 8_000;
        limits.observer.frame_completion_ms = 7_000;
        let hub = limits.queue_limits();
        assert_eq!(hub.client_queue_bytes, 300_000);
        assert_eq!(hub.global_live_bytes, 2_400_000);
        assert_eq!(hub.query_queue_bytes, 100_000);
        assert_eq!(hub.global_query_bytes, 400_000);
        assert_eq!(hub.control_queue_bytes, 300_000);
        assert_eq!(hub.stall_ns, 9_000 * MS);
        assert_eq!(hub.frame_completion_ns, 8_000 * MS);
    }

    #[test]
    fn server_limits_clamp_max_block_and_keep_probe_wide_values() {
        let defaults = ServerLimits::new().unified();
        assert_eq!(defaults.probe.tick_ms, 1_000);
        assert_eq!(defaults.probe.max_rows, 1_024);
        assert_eq!(defaults.probe.max_block_bytes, 1 << 20);
        assert!(defaults.probe.max_block_bytes <= defaults.probe.query_queue_bytes);
        assert!(defaults.probe.max_block_bytes <= defaults.probe.client_queue_bytes);
        for level in [Level::Observe, Level::Operator] {
            let limits = defaults.conn_limits(level).expect("served");
            assert_eq!(limits.probe, defaults.probe);
        }
        assert_eq!(
            defaults.stream_limits().bounds,
            BlockBounds {
                max_rows: 1_024,
                max_block_bytes: 1 << 20,
            }
        );

        let mut wrong = ServerLimits::new();
        wrong.probe.tick_ms = 900;
        wrong.probe.max_rows = 100;
        wrong.probe.max_block_bytes = 4_000;
        wrong.probe.query_queue_bytes = 1_000;
        wrong.probe.client_queue_bytes = 500;
        let unified = wrong.unified();
        assert_eq!(unified.probe.tick_ms, 900);
        assert_eq!(unified.probe.max_rows, 100);
        assert_eq!(unified.probe.client_queue_bytes, 500);
        assert_eq!(unified.probe.query_queue_bytes, 1_000);
        assert_eq!(unified.probe.max_block_bytes, 500);
        assert!(unified.probe.max_block_bytes <= unified.probe.query_queue_bytes);
        assert!(unified.probe.max_block_bytes <= unified.probe.client_queue_bytes);
        let server = Server::new(wrong, FixedBackend::new());
        assert_eq!(server.streams().live_selections(), 0);
        assert_eq!(server.limits(), &unified);
        assert_eq!(server.limits().stream_limits(), unified.stream_limits());
    }

    #[test]
    fn server_shared_stream_uses_the_one_clamped_probe_block_bound() {
        let mut limits = ServerLimits::new();
        limits.probe.max_block_bytes = 4_000;
        limits.probe.query_queue_bytes = 500;
        limits.probe.client_queue_bytes = 4_000;

        let selection = selection(1);
        let incarnations: Vec<u64> = (1..=20).collect();
        let data = TickData::example(1, &incarnations, &["m"]);
        let encoded = crate::tick::query_block(
            data.clone(),
            BlockBounds {
                max_rows: 4_096,
                max_block_bytes: u32::MAX,
            },
        )
        .expect("fixture fits the large bound");
        assert!(encoded.len() > 500 && encoded.len() <= 1_500);
        let mut backend = FixedBackend::new();
        backend.current.insert(selection.clone(), Ok(data));
        let mut server = Server::new(limits, backend);
        let uid = 42;
        let Accept::Accepted(observe) = server.accept(
            Level::Observe,
            Some(Peer {
                uid,
                pid: Some(7),
                comm: None,
                cgroup: None,
            }),
            0,
        ) else {
            panic!("observe accepted");
        };
        let Accept::Accepted(operator) = server.accept(
            Level::Operator,
            Some(Peer {
                uid,
                pid: Some(8),
                comm: None,
                cgroup: None,
            }),
            0,
        ) else {
            panic!("operator accepted");
        };

        for level in [Level::Observe, Level::Operator] {
            assert_eq!(
                server
                    .limits()
                    .conn_limits(level)
                    .expect("served")
                    .probe
                    .max_block_bytes,
                500
            );
        }
        assert_eq!(server.limits().stream_limits().bounds.max_block_bytes, 500);

        let observe_caps = {
            let limits = server.limits().get(Level::Observe).expect("observe");
            SelectionCaps {
                per_uid: limits.max_uid_selections,
                per_probe: limits.max_selections,
            }
        };
        let operator_caps = {
            let limits = server.limits().get(Level::Operator).expect("operator");
            SelectionCaps {
                per_uid: limits.max_uid_selections,
                per_probe: limits.max_selections,
            }
        };
        server
            .streams
            .subscribe(
                SubKey {
                    conn: observe,
                    corr: 2,
                },
                uid,
                1,
                &selection,
                observe_caps,
            )
            .expect("observe joins the stream");
        server
            .streams
            .subscribe(
                SubKey {
                    conn: operator,
                    corr: 3,
                },
                uid,
                1,
                &selection,
                operator_caps,
            )
            .expect("operator joins the same stream");

        let deliveries = server.streams.on_tick(&server.backend);
        assert_eq!(deliveries.len(), 1);
        match &deliveries[0] {
            Delivery::End { to, code, .. } => {
                assert_eq!(
                    to,
                    &[
                        SubKey {
                            conn: observe,
                            corr: 2,
                        },
                        SubKey {
                            conn: operator,
                            corr: 3,
                        },
                    ]
                );
                assert_eq!(*code, Code::Internal);
            }
            Delivery::Push { .. } => panic!("oversize shared tick was delivered"),
        }
        assert_eq!(server.streams.live_selections(), 0);
        assert_eq!(server.streams.subscribers(), 0);
        server.finish(observe);
        server.finish(operator);
    }

    #[test]
    fn a_block_above_the_query_pool_is_clamped_to_a_pre_rep_size_refusal() {
        let incarnations: Vec<u64> = (1..=20).collect();
        let data = TickData::example(1, &incarnations, &["m"]);
        let encoded = crate::tick::query_block(
            data.clone(),
            BlockBounds {
                max_rows: 4_096,
                max_block_bytes: u32::MAX,
            },
        )
        .expect("query block");
        assert!(encoded.len() > 500 && encoded.len() <= 1_500);
        let query_cap = u32::try_from(encoded.len() - 8).expect("query cap");

        let mut limits = ServerLimits::new();
        limits.probe.query_queue_bytes = query_cap;
        limits.probe.max_block_bytes = query_cap.saturating_mul(4);
        let mut d = Driver::with(limits);
        let id = d.open(Level::Observe, 1);
        let mut input = client_prefix(2);
        input.extend_from_slice(&req(1, "hello"));
        d.send(id, &input);
        d.pump(id, usize::MAX);
        let hello = d.take_out(id);
        let prefix = server_prefix(1, 2);
        assert_eq!(hello.get(..8), Some(prefix.as_slice()));
        let rep = frames(hello.get(8..).unwrap_or_default());
        assert_eq!(rep.len(), 1);
        assert_eq!((rep[0].0, rep[0].1), (FrameType::Rep.code(), 1));
        assert!(rep[0]
            .2
            .contains(&format!("\"max_block_bytes\":{query_cap}")));
        assert_eq!(d.state(id), Some(State::Ready));

        put_current(&mut d, &selection(1), data);
        d.send(id, &request(2, "current", CURRENT_ARGS));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), 2));
        assert!(is_error(&raw[0].2, Code::Internal));
        assert!(!text(frame_payload(&raw[0].2)).contains("\"pool\":\"query\""));
        assert_eq!(d.server.hub().queued(id).query, 0);

        d.server.finish(id);
        assert_clean(&d, "current above the clamped Query cap");
    }

    #[test]
    fn server_new_unifies_the_two_timers_because_the_hub_has_one_value() {
        let mut limits = ServerLimits::new();
        limits.observe.stall_ms = 4_000;
        limits.operator.stall_ms = 6_000;
        limits.observer.stall_ms = 5_000;
        limits.observe.frame_completion_ms = 3_000;
        limits.operator.frame_completion_ms = 2_000;
        limits.observer.frame_completion_ms = 9_000;
        let unified = limits.unified();
        for level in SERVED {
            let each = unified.get(level).expect("served");
            assert_eq!(each.stall_ms, 6_000);
            assert_eq!(each.frame_completion_ms, 9_000);
            let mut given = *limits.get(level).expect("served");
            given.stall_ms = 6_000;
            given.frame_completion_ms = 9_000;
            assert_eq!(*each, given);
        }
        let mut d = Driver::with(limits);
        assert_eq!(d.server.limits(), &unified);
        let id = d.open(Level::Observe, 1);
        let mut input = client_prefix(2);
        input.extend_from_slice(&req(1, "hello"));
        d.send(id, &input);
        d.pump(id, usize::MAX);
        let hello = text(&d.take_out(id));
        assert!(hello.contains(r#""stall_ms":6000"#));
        assert!(hello.contains(r#""frame_completion_ms":9000"#));
        d.send(id, &req(2, "status"));
        d.tick(5_001 * MS);
        assert_eq!(d.close_code(id), None);
        d.tick(1_000 * MS);
        assert_eq!(d.close_code(id), Some(Code::SlowClient));
    }

    // ---- R28: the control cap boundary ----

    const BURST: u32 = 5;

    fn burst() -> Vec<u8> {
        let mut input = Vec::new();
        for corr in 2..2 + BURST {
            input.extend_from_slice(&req(corr, "status"));
        }
        input
    }

    fn set_control_cap(d: &mut Driver, level: Level, cap: u32) {
        let limits = &mut d.server.limits;
        match level {
            Level::Observe => limits.observe.control_queue_bytes = cap,
            Level::Operator => limits.operator.control_queue_bytes = cap,
            Level::Observer => limits.observer.control_queue_bytes = cap,
            Level::Control => {}
        }
    }

    /// A ready connection of `level` with a control cap of `cap` (set after the hello reply
    /// went out) that then receives the burst.
    fn burst_at_cap(level: Level, cap: usize) -> (Driver, ConnId) {
        let mut d = Driver::new();
        let id = d.open(level, 1);
        d.ready(id);
        set_control_cap(&mut d, level, u32::try_from(cap).expect("cap"));
        d.send(id, &burst());
        (d, id)
    }

    #[test]
    fn r28_the_control_cap_boundary_is_exact_at_every_level() {
        for level in SERVED {
            let (probe, probe_id) = burst_at_cap(level, 1 << 20);
            let total = probe.server.hub().queued(probe_id).control;
            let replies = usize::try_from(BURST).expect("burst");
            assert!(total >= 12 * replies, "{level:?}: {total}");
            assert_eq!(probe.close_code(probe_id), None);
            let (mut at, id) = burst_at_cap(level, total);
            assert_eq!(at.close_code(id), None, "{level:?}: at the cap");
            assert_eq!(at.state(id), Some(State::Ready));
            assert_eq!(at.server.hub().queued(id).control, total);
            at.send(id, &req(2 + BURST, "status"));
            let code = at.close_code(id);
            assert_eq!(code, Some(Code::SlowClient), "{level:?}: one reply over");
            at.settle_all();
            assert_clean(&at, "over the cap");
            let (mut under, id) = burst_at_cap(level, total - 1);
            let code = under.close_code(id);
            assert_eq!(code, Some(Code::SlowClient), "{level:?}: one byte under");
            under.settle_all();
            assert_clean(&under, "one byte under the cap");
        }
    }

    // ---- hello and status pass the backend through ----

    fn other_backend() -> FixedBackend {
        let mut backend = FixedBackend::new();
        backend.identity.server = String::from("other-probe-9");
        backend.identity.boot_id = String::from("boot-xyz");
        backend.identity.epoch = 42;
        backend.identity.features = vec![String::from("peak_reset")];
        backend.status.started_real_ns = 1_700_000_000_123;
        backend.status.uptime_ms = 61_000;
        backend.status.tick = TickInfo {
            seq: 9,
            last_mono_ns: 777,
            scan_ms: 3,
        };
        backend.status.tiers = vec![TierInfo {
            name: String::from("hot"),
            step_ms: 1_000,
            keep_s: 60,
            bytes: 10,
            cap_bytes: 20,
        }];
        backend
    }

    #[test]
    fn hello_and_status_carry_the_backends_identity_and_status() {
        let mut d = Driver::new();
        *d.server.backend_mut() = other_backend();
        let id = d.open(Level::Observe, 1);
        d.send(id, &binary_script());
        d.pump(id, usize::MAX);
        let out = d.take_out(id);
        let list = frames(&out[8..]);
        assert_eq!(list.len(), 2);
        let identity = r#""server":"other-probe-9","boot_id":"boot-xyz","epoch":42"#;
        let hello = &list[0].2;
        assert!(hello.contains(identity));
        assert!(hello.contains(r#""features":["peak_reset"]"#));
        let status = &list[1].2;
        assert!(status.contains(identity));
        let times = r#""started_real_ns":1700000000123,"uptime_ms":61000"#;
        assert!(status.contains(times));
        let tick = r#""tick":{"seq":9,"last_mono_ns":777,"scan_ms":3}"#;
        assert!(status.contains(tick));
        let name = r#""tiers":[{"name":"hot","step_ms":1000,"#;
        let rest = r#""keep_s":60,"bytes":10,"cap_bytes":20}]"#;
        assert!(status.contains(&format!("{name}{rest}")));
    }

    #[test]
    fn status_counts_open_connections_while_a_closed_one_holds_its_slot_until_finish() {
        let mut limits = ServerLimits::new();
        limits.observe.max_connections = 2;
        let mut d = Driver::with(limits);
        let closing = d.open(Level::Observe, 1);
        d.open(Level::Observe, 2);
        let closed_operator = d.open(Level::Operator, 5);
        let closed_observer = d.open(Level::Observer, 6);
        let asker = d.open(Level::Operator, 1);
        d.ready(asker);
        for id in [closing, closed_operator, closed_observer] {
            d.send(id, b"X");
            assert!(d.server.is_closed(id));
            assert!(d.server.conn(id).is_some_and(|conn| conn.has_final()));
        }
        d.send(asker, &req(2, "status"));
        d.pump(asker, usize::MAX);
        let out = d.take_out(asker);
        let reply = frames(&out).pop().expect("reply").2;
        let want = r#""clients":{"observe":1,"operator":1,"observer":0}"#;
        assert!(reply.contains(want));
        assert_eq!(d.server.count(Level::Observe), 2);
        assert_eq!(d.server.count(Level::Operator), 2);
        assert_eq!(d.server.count(Level::Observer), 1);
        assert_eq!(d.try_open(Level::Observe, 3), Accept::Refused);
        d.close_out(closing);
        assert_eq!(d.server.count(Level::Observe), 1);
        assert!(matches!(d.try_open(Level::Observe, 3), Accept::Accepted(_)));
    }

    #[test]
    fn accessors_report_what_the_server_holds() {
        assert_eq!(Accept::Accepted(ConnId(3)).id(), Some(ConnId(3)));
        assert_eq!(Accept::Refused.id(), None);
        let defaults = ServerLimits::default();
        assert_eq!(defaults, ServerLimits::new());
        assert_eq!(defaults.observe, LevelLimits::for_level(Level::Observe));
        assert_eq!(defaults.operator, LevelLimits::for_level(Level::Operator));
        assert_eq!(defaults.observer, LevelLimits::for_level(Level::Observer));
        assert_eq!(defaults.get(Level::Operator), Some(&defaults.operator));
        let mut d = Driver::new();
        assert_eq!(d.server.limits(), &defaults);
        assert_eq!(d.server.backend().identity.epoch, 1);
        d.server.backend_mut().identity.epoch = 5;
        assert_eq!(d.server.backend().identity.epoch, 5);
        let a = d.open(Level::Observe, 1);
        let b = d.open(Level::Operator, 2);
        assert_eq!(d.server.ids(), vec![a, b]);
        assert_eq!(d.server.conn_count(), 2);
        assert_eq!(d.server.conn(b).map(|conn| conn.id()), Some(b));
        assert_eq!(d.server.conn(ConnId(99)).map(|conn| conn.id()), None);
        assert_eq!(d.server.hub().queued(a), Pools::default());
        assert_eq!(d.server.uid_entries(), 2);
        assert_eq!(d.server.uid_count(Level::Operator, 2), 1);
    }

    // ---- P5b-2d: served verbs, tick delivery and retries ----

    #[test]
    fn server_hello_verbs_at_block_levels() {
        let mut d = Driver::new();
        for level in SERVED {
            let id = d.open(level, 1);
            let mut input = client_prefix(2);
            input.extend_from_slice(&req(1, "hello"));
            d.send(id, &input);
            d.pump(id, usize::MAX);
            let out = text(&d.take_out(id));
            let expected = if level.serves_blocks() {
                "\"verbs\":[\"hello\",\"status\",\"current\",\"subscribe\",\"unsubscribe\",\"snapshot_at\",\"series_batch\",\"events\",\"spans\",\"procs\"]"
            } else {
                "\"verbs\":[\"hello\",\"annotate\"]"
            };
            assert!(out.contains(expected), "{level:?}: {out}");
        }
        assert!(d.server.shutdown().is_empty());
        d.settle_all();
        assert_clean(&d, "hello verbs");
    }

    #[test]
    fn server_current_binary_sequence() {
        let mut d = Driver::new();
        for level in [Level::Observe, Level::Operator] {
            let id = d.open(level, 1);
            d.ready(id);
            put_current(&mut d, &selection(1), live_data(7, "one"));
            d.send(id, &request(2, "current", CURRENT_ARGS));
            d.pump(id, usize::MAX);
            let raw = raw_frames(&d.take_out(id));
            assert_eq!(raw.len(), 3);
            assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), 2));
            let rep = check_rep(frame_payload(&raw[0].2), false).expect("current REP");
            assert!(rep.ok);
            assert_eq!((raw[1].0, raw[1].1), (FrameType::Block.code(), 2));
            let mut dicts = StreamDicts::new();
            let block = accept_block(&mut dicts, 2, &raw[1].2);
            assert!(block.dictionary.is_some());
            assert_eq!(block.header.seq, 7);
            assert_eq!((raw[2].0, raw[2].1), (FrameType::End.code(), 2));
            assert_end_ok(&raw[2].2, 1, 0, "complete");
            d.server.finish(id);
        }
        assert_clean(&d, "current sequence");
    }

    #[test]
    fn server_subscribe_binary_sequence() {
        let mut d = Driver::new();
        for level in [Level::Observe, Level::Operator] {
            let id = d.open(level, 1);
            d.ready(id);
            put_current(&mut d, &selection(1), live_data(7, "one"));
            wire_subscribe(&mut d, id, 2, 1, 1_000);
            d.server_tick();
            d.pump(id, usize::MAX);
            let raw = raw_frames(&d.take_out(id));
            assert_eq!(raw.len(), 1);
            assert_eq!((raw[0].0, raw[0].1), (FrameType::Block.code(), 2));
            let mut dicts = StreamDicts::new();
            let block = accept_block(&mut dicts, 2, &raw[0].2);
            assert!(block.dictionary.is_some());
            d.server.finish(id);
        }
        assert_clean(&d, "subscribe sequence");
    }

    #[test]
    fn server_unsubscribe_binary_sequence() {
        let mut d = Driver::new();
        for level in [Level::Observe, Level::Operator] {
            let id = d.open(level, 1);
            d.ready(id);
            wire_subscribe(&mut d, id, 2, 1, 1_000);
            d.send(id, &request(3, "unsubscribe", r#"{"sub":2}"#));
            d.pump(id, usize::MAX);
            let raw = raw_frames(&d.take_out(id));
            assert_eq!(raw.len(), 2);
            assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), 3));
            assert!(
                check_rep(frame_payload(&raw[0].2), false)
                    .expect("unsubscribe REP")
                    .ok
            );
            assert_eq!((raw[1].0, raw[1].1), (FrameType::End.code(), 2));
            assert_end_ok(&raw[1].2, 0, 0, "unsubscribed");
            assert_eq!(d.server.streams().subscribers(), 0);
            d.server.finish(id);
        }
        assert_clean(&d, "unsubscribe sequence");
    }

    #[test]
    fn server_json_is_refused_at_both_block_levels() {
        let mut d = Driver::new();
        let expected = error_line(0, Code::BinaryRequired, &Detail::Empty);
        for level in [Level::Observe, Level::Operator] {
            let id = d.open(level, 1);
            d.send(id, &line(1, "hello", HELLO_ARGS));
            assert_eq!(d.close_code(id), Some(Code::BinaryRequired));
            assert!(d.server.is_closed(id));
            d.close_out(id);
            assert_eq!(d.take_out(id), expected, "{}", level.name());
            assert_eq!(d.server.take_final(id), None);
        }
        assert_clean(&d, "JSON refused at block levels");
    }

    #[test]
    fn server_json_is_served_at_observer() {
        let mut d = Driver::new();
        let id = d.open(Level::Observer, 1);
        d.send(id, &line(1, "hello", HELLO_ARGS));
        d.pump(id, usize::MAX);
        let out = text(&d.take_out(id));
        assert_eq!(out.lines().count(), 1);
        assert!(out.starts_with("{\"ok\":true,\"corr\":1,"));
        assert_eq!(d.state(id), Some(State::Ready));
        d.server.finish(id);
        assert_clean(&d, "JSON observer hello");
    }

    #[test]
    fn server_on_tick_shared_bytes_have_distinct_stamped_prefixes() {
        let mut d = Driver::new();
        let a_conn = d.open(Level::Observe, 1);
        let b_conn = d.open(Level::Observe, 2);
        d.ready(a_conn);
        d.ready(b_conn);
        let selected = selection(1);
        put_current(&mut d, &selected, live_data(9, "one"));
        wire_subscribe(&mut d, a_conn, 2, 1, 1_000);
        wire_subscribe(&mut d, b_conn, 3, 1, 1_000);

        let stale = TickAt {
            generation: 2,
            bytes: block(200),
        };
        assert_eq!(
            d.server.hub.push_live(a_conn, 2, &stale, d.now),
            LiveOutcome::Queued
        );
        d.server_tick();

        let [a_prefix, a_tail] = match d.server.output(a_conn, d.now) {
            Some(output) => output,
            None => panic!("a has no shared tick"),
        };
        let a_parts = (a_prefix.to_vec(), a_tail.to_vec(), a_tail.as_ptr());
        let [b_prefix, b_tail] = match d.server.output(b_conn, d.now) {
            Some(output) => output,
            None => panic!("b has no shared tick"),
        };
        assert_eq!(stamped_fields(&a_parts.0), (2, 1));
        assert_eq!(stamped_fields(b_prefix), (3, 0));
        assert!(std::ptr::eq(b_tail.as_ptr(), a_parts.2));
        assert_eq!(b_tail, a_parts.1.as_slice());

        d.server.finish(a_conn);
        d.server.finish(b_conn);
        assert_clean(&d, "shared tick");
    }

    #[test]
    fn server_on_tick_joiner_at_generation_five_gets_dictionary_then_bare() {
        let mut d = Driver::new();
        let first = d.open(Level::Observe, 1);
        let joiner = d.open(Level::Observe, 2);
        d.ready(first);
        d.ready(joiner);
        let selected = selection(1);
        wire_subscribe(&mut d, first, 2, 1, 1_000);
        for seq in 1..=4 {
            let label = format!("generation-{seq}");
            put_current(&mut d, &selected, live_data(seq, &label));
            d.server_tick();
            d.pump(first, usize::MAX);
            d.take_out(first);
        }
        assert_eq!(
            d.server.conn(first).map(|conn| conn.subscriptions()),
            Some(1)
        );

        wire_subscribe(&mut d, joiner, 2, 1, 1_000);
        put_current(&mut d, &selected, live_data(5, "generation-5"));
        d.server_tick();
        d.pump(joiner, usize::MAX);
        let first_raw = raw_frames(&d.take_out(joiner));
        assert_eq!(first_raw.len(), 1);
        let mut dicts = StreamDicts::new();
        let dictionary = accept_block(&mut dicts, 2, &first_raw[0].2);
        assert_eq!(dictionary.header.dict_gen, 5);
        assert!(dictionary.dictionary.is_some());

        d.server_tick();
        d.pump(joiner, usize::MAX);
        let second_raw = raw_frames(&d.take_out(joiner));
        assert_eq!(second_raw.len(), 1);
        let bare = accept_block(&mut dicts, 2, &second_raw[0].2);
        assert_eq!(bare.header.dict_gen, 5);
        assert!(bare.dictionary.is_none());
        d.server.finish(first);
        d.server.finish(joiner);
        assert_clean(&d, "joiner generation five");
    }

    #[test]
    fn server_on_tick_interval_skips_a_generation_change() {
        let mut d = Driver::new();
        let fast = d.open(Level::Observe, 1);
        let slow = d.open(Level::Observe, 2);
        d.ready(fast);
        d.ready(slow);
        let selected = selection(1);
        wire_subscribe(&mut d, fast, 2, 1, 1_000);
        wire_subscribe(&mut d, slow, 3, 1, 2_000);
        let mut fast_dicts = StreamDicts::new();
        let mut slow_dicts = StreamDicts::new();

        put_current(&mut d, &selected, live_data(1, "one"));
        d.server_tick();
        d.pump(fast, usize::MAX);
        d.pump(slow, usize::MAX);
        let fast_first = raw_frames(&d.take_out(fast));
        let slow_first = raw_frames(&d.take_out(slow));
        assert_eq!(fast_first.len(), 1);
        assert_eq!(slow_first.len(), 1);
        let block = accept_block(&mut fast_dicts, 2, &fast_first[0].2);
        assert_eq!(block.header.dict_gen, 1);
        assert!(block.dictionary.is_some());
        let block = accept_block(&mut slow_dicts, 3, &slow_first[0].2);
        assert_eq!(block.header.dict_gen, 1);
        assert!(block.dictionary.is_some());

        put_current(&mut d, &selected, live_data(2, "two"));
        d.server_tick();
        d.pump(fast, usize::MAX);
        d.pump(slow, usize::MAX);
        let fast_changed = raw_frames(&d.take_out(fast));
        assert_eq!(fast_changed.len(), 1);
        let block = accept_block(&mut fast_dicts, 2, &fast_changed[0].2);
        assert_eq!(block.header.dict_gen, 2);
        assert!(block.dictionary.is_some());
        assert!(d.take_out(slow).is_empty());

        d.server_tick();
        d.pump(fast, usize::MAX);
        d.pump(slow, usize::MAX);
        let fast_bare = raw_frames(&d.take_out(fast));
        let slow_changed = raw_frames(&d.take_out(slow));
        assert_eq!(fast_bare.len(), 1);
        assert_eq!(slow_changed.len(), 1);
        let block = accept_block(&mut fast_dicts, 2, &fast_bare[0].2);
        assert_eq!(block.header.dict_gen, 2);
        assert!(block.dictionary.is_none());
        let block = accept_block(&mut slow_dicts, 3, &slow_changed[0].2);
        assert_eq!(block.header.dict_gen, 2);
        assert!(block.dictionary.is_some());
        d.server.finish(fast);
        d.server.finish(slow);
        assert_clean(&d, "interval generation");
    }

    #[test]
    fn server_on_tick_skips_a_closed_unfinished_subscriber() {
        let mut d = Driver::new();
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        wire_subscribe(&mut d, id, 2, 1, 1_000);
        d.send(id, &req(0, "status"));
        assert_eq!(d.close_code(id), Some(Code::BadFrame));
        assert_eq!(d.server.conn(id).map(|conn| conn.subscriptions()), Some(1));
        let selected = selection(1);
        put_current(&mut d, &selected, live_data(3, "three"));
        d.server_tick();
        assert_eq!(d.server.hub().queued(id), Pools::default());
        assert_eq!(d.server.streams().subscribers(), 1);
        d.server.finish(id);
        assert_clean(&d, "closed subscriber skipped");
    }

    #[test]
    fn server_on_tick_ends_every_subscriber_of_a_failed_stream() {
        let mut d = Driver::new();
        let fast = d.open(Level::Observe, 1);
        let slow = d.open(Level::Observe, 2);
        d.ready(fast);
        d.ready(slow);
        let selected = selection(1);
        wire_subscribe(&mut d, fast, 2, 1, 1_000);
        wire_subscribe(&mut d, slow, 3, 1, 2_000);
        put_current(&mut d, &selected, live_data(1, "one"));
        d.server_tick();
        d.pump(fast, usize::MAX);
        d.pump(slow, usize::MAX);
        d.take_out(fast);
        d.take_out(slow);

        d.server
            .backend_mut()
            .current
            .insert(selected, Err(BackendError::TooManyRows));
        d.server_tick();
        d.pump(fast, usize::MAX);
        d.pump(slow, usize::MAX);
        for id in [fast, slow] {
            let raw = raw_frames(&d.take_out(id));
            assert_eq!(raw.len(), 1);
            assert_eq!(raw[0].0, FrameType::End.code());
            let (ok, blocks, _, _) = end_info(&raw[0].2);
            assert!(!ok);
            assert_eq!(blocks, 1);
            assert!(text(frame_payload(&raw[0].2)).contains("\"code\":\"budget\""));
            assert_eq!(d.server.conn(id).map(|conn| conn.subscriptions()), Some(0));
        }
        assert_eq!(d.server.streams().live_selections(), 0);
        d.server.finish(fast);
        d.server.finish(slow);
        assert_clean(&d, "failed tick");
    }

    #[test]
    fn server_finish_releases_selections() {
        for path in ["finish", "shutdown", "fatal", "draining"] {
            let mut d = Driver::new();
            let id = d.open(Level::Observe, 1);
            d.ready(id);
            wire_subscribe(&mut d, id, 2, 1, 1_000);
            match path {
                "finish" => d.server.finish(id),
                "shutdown" => {
                    d.server.shutdown();
                }
                "fatal" => {
                    d.send(id, &req(0, "status"));
                    assert_eq!(d.close_code(id), Some(Code::BadFrame));
                }
                _ => {
                    d.eof(id);
                    d.pump(id, usize::MAX);
                }
            }
            d.settle_all();
            assert_eq!(d.server.streams().live_selections(), 0, "{path}");
            assert_eq!(d.server.streams().subscribers(), 0, "{path}");
            assert_eq!(d.server.streams().uid_selections(1), 0, "{path}");
            assert_clean(&d, path);
        }
    }

    #[test]
    fn conn_not_idle_with_subscription() {
        let mut d = Driver::new();
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        wire_subscribe(&mut d, id, 2, 1, 1_000);
        let idle_ms = d
            .server
            .limits()
            .get(Level::Observe)
            .expect("observe")
            .idle_ms;
        d.tick(u64::from(idle_ms).saturating_mul(MS).saturating_add(1));
        assert!(!d.server.is_closed(id));
        let selected = selection(1);
        put_current(&mut d, &selected, live_data(1, "one"));
        d.server_tick();
        d.pump(id, usize::MAX);
        d.take_out(id);
        d.tick(u64::from(idle_ms).saturating_mul(MS).saturating_add(1));
        assert!(!d.server.is_closed(id));
        assert_eq!(d.state(id), Some(State::Ready));
        d.server.finish(id);
        assert_clean(&d, "subscription is not idle");
    }

    #[test]
    fn conn_dribbling_reader() {
        let mut d = Driver::new();
        let slow = d.open(Level::Observe, 1);
        let healthy = d.open(Level::Observe, 2);
        d.ready(slow);
        d.ready(healthy);
        let selected = selection(1);
        put_current(&mut d, &selected, live_data(1, "one"));
        wire_subscribe(&mut d, slow, 2, 1, 1_000);
        wire_subscribe(&mut d, healthy, 3, 1, 1_000);

        d.server_tick();
        let _ = match d.server.output(slow, d.now) {
            Some(output) => output,
            None => panic!("slow subscriber has no pinned head"),
        };
        d.pump(healthy, usize::MAX);
        let mut healthy_blocks = raw_frames(&d.take_out(healthy))
            .into_iter()
            .filter(|(kind, corr, _)| *kind == FrameType::Block.code() && *corr == 3)
            .count();
        assert_eq!(healthy_blocks, 1);

        for _ in 0..2 {
            d.tick(2_000 * MS);
            d.server_tick();
            d.pump(healthy, usize::MAX);
            healthy_blocks += raw_frames(&d.take_out(healthy))
                .into_iter()
                .filter(|(kind, corr, _)| *kind == FrameType::Block.code() && *corr == 3)
                .count();
        }
        d.server.wrote(slow, 1, d.now);
        let completion_ms = d
            .server
            .limits()
            .get(Level::Observe)
            .expect("observe")
            .frame_completion_ms;
        let close_at = u64::from(completion_ms)
            .saturating_mul(MS)
            .saturating_add(1);
        assert!(d
            .server
            .hub()
            .poll(close_at)
            .iter()
            .any(|(id, close)| *id == slow && *close == Close::SlowClient));
        let finished = d.server.poll(close_at);
        d.now = close_at;
        assert!(finished.contains(&slow));
        assert!(d.server.is_closed(slow));
        assert!(!d.server.is_closed(healthy));
        assert_eq!(healthy_blocks, 3);
        d.server.shutdown();
        d.settle_all();
        assert_clean(&d, "dribbling reader");
    }

    #[test]
    fn conn_half_close() {
        let mut d = Driver::new();
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        let selected = selection(1);
        put_current(&mut d, &selected, live_data(1, "one"));
        wire_subscribe(&mut d, id, 2, 1, 1_000);
        for _ in 0..2 {
            d.server_tick();
            d.pump(id, usize::MAX);
            d.take_out(id);
        }
        assert_eq!(d.server.conn(id).map(|conn| conn.subscriptions()), Some(1));
        d.eof(id);
        assert_eq!(d.state(id), Some(State::Draining));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert_eq!((raw[0].0, raw[0].1), (FrameType::End.code(), 2));
        assert_end_ok(&raw[0].2, 2, 0, "client-eof");
        assert!(d.server.is_closed(id));
        d.tick(MS);
        assert_clean(&d, "half close");
    }

    #[test]
    fn conn_corr_in_use() {
        let mut d = Driver::new();
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        wire_subscribe(&mut d, id, 2, 1, 1_000);
        d.send(id, &control_frame(FrameType::Req, 2, b"{"));
        assert_eq!(d.close_code(id), Some(Code::BadFrame));
        assert!(d.server.is_closed(id));
        d.settle_all();
        assert_clean(&d, "subscription corr in use");
    }

    #[test]
    fn conn_too_many_requests_spares_status_and_subscribe() {
        let data = live_data(5, "one");
        let selected = selection(1);
        let need = stream_block_len(&ServerLimits::new(), &data);
        let mut d = Driver::with(query_bound_limits(need));
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        put_current(&mut d, &selected, data);
        d.send(id, &request(2, "current", CURRENT_ARGS));
        assert_eq!(d.server.hub().queued(id).query, need);
        d.send(id, &request(3, "current", CURRENT_ARGS));
        d.send(id, &req(4, "status"));
        d.send(id, &request(5, "subscribe", &subscribe_args(1, 1_000)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 6);
        assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), 2));
        assert_eq!((raw[1].0, raw[1].1), (FrameType::Block.code(), 2));
        assert_eq!((raw[2].0, raw[2].1), (FrameType::End.code(), 2));
        assert_end_ok(&raw[2].2, 1, 0, "complete");
        let refused = raw
            .iter()
            .find(|(kind, corr, _)| *kind == FrameType::Rep.code() && *corr == 3)
            .expect("too-many reply");
        let body = text(frame_payload(&refused.2));
        assert!(body.contains("\"code\":\"too-many-requests\""));
        let status = raw
            .iter()
            .find(|(kind, corr, _)| *kind == FrameType::Rep.code() && *corr == 4)
            .expect("status reply");
        assert!(
            check_rep(frame_payload(&status.2), false)
                .expect("status")
                .ok
        );
        let subscribe = raw
            .iter()
            .find(|(kind, corr, _)| *kind == FrameType::Rep.code() && *corr == 5)
            .expect("subscribe reply");
        assert!(
            check_rep(frame_payload(&subscribe.2), false)
                .expect("subscribe")
                .ok
        );
        assert_eq!(d.server.conn(id).map(|conn| conn.subscriptions()), Some(1));
        assert_eq!(d.server.streams().subscribers(), 1);
        assert_eq!(d.state(id), Some(State::Ready));
        assert_eq!(d.server.hub().queued(id).query, 0);
        d.server.finish(id);
        assert_clean(&d, "too many requests");

        let mut batch = snapshot_query_driver();
        let id = batch.open(Level::Observe, 1);
        batch.ready(id);
        let mut input = request(2, "snapshot_at", &snapshot_args(false));
        input.extend_from_slice(&request(3, "snapshot_at", &snapshot_args(false)));
        batch.send(id, &input);
        batch.pump(id, usize::MAX);
        let raw = raw_frames(&batch.take_out(id));
        let first = raw
            .iter()
            .find(|(kind, corr, _)| *kind == FrameType::Rep.code() && *corr == 2)
            .expect("first snapshot REP");
        assert!(
            check_rep(frame_payload(&first.2), false)
                .expect("first snapshot REP")
                .ok
        );
        let second = raw
            .iter()
            .find(|(kind, corr, _)| *kind == FrameType::Rep.code() && *corr == 3)
            .expect("second snapshot REP");
        assert!(is_error(&second.2, Code::TooManyRequests));
        assert_eq!(raw.len(), 4, "one snapshot stream and one refusal");
        batch.server.finish(id);
        assert_clean(&batch, "same-read snapshot occupancy");
    }

    #[test]
    fn conn_repeated_query_corr_in_same_read_is_bad_frame() {
        let mut d = snapshot_query_driver();
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        let mut input = request(2, "snapshot_at", &snapshot_args(false));
        input.extend_from_slice(&request(2, "snapshot_at", &snapshot_args(false)));
        d.send(id, &input);
        assert_eq!(d.close_code(id), Some(Code::BadFrame));
        d.close_out(id);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), 0));
        assert!(is_error(&raw[0].2, Code::BadFrame));
        assert_clean(&d, "same-read repeated query corr");
    }

    #[test]
    fn clean_eof_with_queued_current_delivers_block_and_end_then_closes_silently() {
        let selected = selection(1);
        let mut d = Driver::new();
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        put_current(&mut d, &selected, live_data(5, "one"));
        d.send(id, &request(2, "current", CURRENT_ARGS));
        assert!(d.server.hub().queued(id).query > 0);

        d.eof(id);
        assert_eq!(d.state(id), Some(State::Draining));
        assert!(!d.server.is_closed(id));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 3);
        assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), 2));
        assert_eq!((raw[1].0, raw[1].1), (FrameType::Block.code(), 2));
        assert_eq!((raw[2].0, raw[2].1), (FrameType::End.code(), 2));
        assert_end_ok(&raw[2].2, 1, 0, "complete");
        assert!(d.server.is_closed(id));
        assert_eq!(d.server.take_final(id), None);
        d.server.finish(id);
        assert_clean(&d, "clean EOF with queued current");
    }

    #[test]
    fn conn_current_budget_query() {
        let data = live_data(5, "one");
        let selected = selection(1);
        let need = stream_block_len(&ServerLimits::new(), &data);
        let mut d = Driver::with(query_bound_limits(need));
        let id = d.open(Level::Observe, 1);
        let blockers: Vec<ConnId> = [2, 3, 4, 5]
            .into_iter()
            .map(|uid| {
                let blocker = d.open(Level::Observe, uid);
                fill_query(&mut d, blocker, need);
                blocker
            })
            .collect();
        d.ready(id);
        put_current(&mut d, &selected, data);
        assert!(!d.server.hub().query_room(id, need));
        d.send(id, &request(2, "current", CURRENT_ARGS));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), 2));
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(frame_payload(&raw[0].2)).contains("\"detail\":{\"pool\":\"query\"}"));
        assert_eq!(d.server.hub().queued(id).query, 0);
        assert_eq!(d.server.conn(id).map(|conn| conn.subscriptions()), Some(0));
        for blocker in blockers {
            d.server.finish(blocker);
        }
        d.server.finish(id);
        assert_clean(&d, "current Query budget");
    }

    // ---- hostile runs ----

    fn payload(seed: &mut u64) -> Vec<u8> {
        match xorshift(seed) % 9 {
            0 => client_prefix(2),
            1 => req(1, "hello"),
            2 => req(2, "status"),
            3 => line(1, "hello", HELLO_ARGS),
            4 => line(5, "status", "{}"),
            5 => br#"{"corr":1,"ve"#.to_vec(),
            6 => server_prefix(2, 0).to_vec(),
            7 => req(0, "status"),
            _ => {
                let mut junk = Vec::new();
                for _ in 0..(xorshift(seed) % 20) {
                    junk.push(u8::try_from(xorshift(seed) % 256).unwrap_or(0));
                }
                junk
            }
        }
    }

    /// The counters recomputed from the live connections, and the caps.
    fn check_counters(d: &Driver, limits: &ServerLimits) {
        let mut live = 0usize;
        for level in SERVED {
            let cap = limits.get(level).expect("served");
            let mut tally = 0u32;
            let mut per_uid = [0u32; 4];
            for id in d.server.ids() {
                let Some(conn) = d.server.conn(id) else {
                    continue;
                };
                if conn.level() == level {
                    tally += 1;
                    let slot = usize::try_from(conn.peer().uid).expect("uid");
                    per_uid[slot] += 1;
                }
            }
            assert_eq!(d.server.count(level), tally);
            assert!(tally <= cap.max_connections);
            for uid in 0..4u32 {
                let held = per_uid[usize::try_from(uid).expect("uid")];
                assert_eq!(d.server.uid_count(level, uid), held);
                assert!(held <= cap.max_connections_per_uid);
            }
            live += usize::try_from(tally).expect("tally");
        }
        assert_eq!(live, d.server.conn_count());
    }

    #[test]
    fn server_hostile_2000_steps_keep_every_counter_exact() {
        let mut limits = ServerLimits::new();
        limits.observe.max_connections = 2;
        limits.observe.max_connections_per_uid = 1;
        limits.operator.max_connections_per_uid = 2;
        let mut d = Driver::with(limits);
        let mut seed = 0x2545_F491_4F6C_DD1Du64;
        let mut slots: [Option<ConnId>; 3] = [None; 3];
        for _ in 0..2_000usize {
            let slot = usize::try_from(xorshift(&mut seed) % 3).unwrap_or(0);
            if let Some(id) = slots[slot] {
                if d.server.conn(id).is_none() {
                    slots[slot] = None;
                }
            }
            match slots[slot] {
                None => {
                    let pick = usize::try_from(xorshift(&mut seed) % 4).unwrap_or(0);
                    let level = Level::ALL[pick];
                    let uid = 1 + u32::try_from(xorshift(&mut seed) % 3).unwrap_or(0);
                    let mut peer = Some(Peer {
                        uid,
                        pid: Some(7),
                        comm: None,
                        cgroup: None,
                    });
                    if xorshift(&mut seed).is_multiple_of(8) {
                        peer = None;
                    }
                    if let Accept::Accepted(id) = d.server.accept(level, peer, d.now) {
                        d.opened.push(id);
                        d.note_uid(uid);
                        slots[slot] = Some(id);
                    }
                }
                Some(id) => match xorshift(&mut seed) % 10 {
                    0..=2 => {
                        let bytes = payload(&mut seed);
                        d.send(id, &bytes);
                    }
                    3 => d.eof(id),
                    4 => {
                        let ns = xorshift(&mut seed) % (7_000 * MS);
                        for done in d.tick(ns) {
                            assert!(d.server.conn(done).is_none());
                        }
                        for open in d.server.ids() {
                            let conn = d.server.conn(open).expect("conn");
                            assert!(!conn.is_closed() || conn.has_final());
                        }
                    }
                    5 | 6 => {
                        let max = usize::try_from(xorshift(&mut seed) % 60).unwrap_or(0);
                        d.pump(id, max);
                    }
                    7 => {
                        if d.server.is_closed(id) {
                            d.close_out(id);
                        }
                    }
                    8 => {
                        if xorshift(&mut seed).is_multiple_of(4) {
                            d.server.finish(id);
                        }
                    }
                    _ => {
                        if xorshift(&mut seed).is_multiple_of(8) {
                            d.server.shutdown();
                        }
                    }
                },
            }
            check_counters(&d, &limits);
        }
        for _ in 0..3 {
            d.tick(400_000 * MS);
        }
        d.settle_all();
        assert_clean(&d, "after the run");
    }

    fn end_next(frame: &[u8]) -> Option<String> {
        let body = frame_payload(frame);
        let end = check_end(body).expect("END");
        end.next.map(|range| {
            String::from_utf8(body.get(range).expect("next range").to_vec()).expect("next UTF-8")
        })
    }

    /// The package gated an Observer connection on a captured cgroup issuer. Main's
    /// `Server::accept` consults only `max_connections` and `max_connections_per_uid`; the
    /// `cgroup_id` selector is refused by `classify` below minor 2 instead, so the package fact
    /// is kept as the reconciliation witness: no peer metadata is required to accept.
    #[test]
    fn observer_accept_requires_no_captured_cgroup_issuer() {
        let mut d = Driver::new();
        let accepted = d.server.accept(
            Level::Observer,
            Some(Peer {
                uid: 7,
                pid: Some(8),
                comm: None,
                cgroup: None,
            }),
            0,
        );
        let Accept::Accepted(id) = accepted else {
            panic!("observer without a captured issuer was refused");
        };
        assert_eq!(d.server.uid_count(Level::Observer, 7), 1);
        assert_eq!(d.server.conn(id).map(|conn| conn.peer().cgroup), Some(None));
        d.server.finish(id);
        assert_clean(&d, "observer without an issuer");
    }

    /// The package's retry pass (`server_retry_pass_*`) queued a backpressured `current` and
    /// served it on a later turn, rotating peer uids over a per-uid Query pool. Main has one
    /// per-connection and one global Query pool and answers a request in the turn it arrives
    /// (D-W49), so the surviving fact is: a `current` that does not fit the shared pool is
    /// refused with `budget {pool:"query"}`, records no pending query, and the same request
    /// serves once a blocker's bytes are released.
    #[test]
    fn dw49_a_current_refused_by_the_query_pool_serves_once_room_returns() {
        let data = live_data(5, "one");
        let selected = selection(1);
        let need = stream_block_len(&ServerLimits::new(), &data);
        let mut d = Driver::with(query_bound_limits(need));
        let fifth = d.open(Level::Observe, 1);
        d.ready(fifth);
        put_current(&mut d, &selected, data);
        let blockers = [
            d.open(Level::Observe, 1),
            d.open(Level::Observe, 1),
            d.open(Level::Observe, 1),
            d.open(Level::Observe, 1),
        ];
        for id in blockers {
            fill_query(&mut d, id, need);
        }
        assert_eq!(d.server.hub().global_pools().query, need * 4);
        assert!(!d.server.hub().query_room(fifth, 1));

        d.send(fifth, &request(2, "current", CURRENT_ARGS));
        d.pump(fifth, usize::MAX);
        let raw = raw_frames(&d.take_out(fifth));
        assert_eq!(raw.len(), 1, "a refused current sends one REP and no BLOCK");
        assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), 2));
        assert!(!check_rep(frame_payload(&raw[0].2), false).expect("REP").ok);
        assert!(text(&raw[0].2).contains("\"code\":\"budget\""));
        assert!(text(&raw[0].2).contains("\"pool\":\"query\""));
        assert_eq!(
            d.server.conn(fifth).map(|conn| conn.has_queries()),
            Some(false)
        );

        d.server.finish(blockers[0]);
        assert_eq!(d.server.hub().global_pools().query, need * 3);
        d.send(fifth, &request(3, "current", CURRENT_ARGS));
        d.pump(fifth, usize::MAX);
        let raw = raw_frames(&d.take_out(fifth));
        assert_eq!(raw.len(), 3);
        assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), 3));
        assert!(
            check_rep(frame_payload(&raw[0].2), false)
                .expect("current REP")
                .ok
        );
        assert_eq!((raw[1].0, raw[1].1), (FrameType::Block.code(), 3));
        assert_eq!((raw[2].0, raw[2].1), (FrameType::End.code(), 3));
        assert_end_ok(&raw[2].2, 1, 0, "complete");
        for id in [fifth, blockers[1], blockers[2], blockers[3]] {
            d.server.finish(id);
        }
        assert_clean(&d, "query pool refusal");
    }

    /// The package's `query_pass_*` mixed a live `current` with a series page over per-uid
    /// Query pools in one pass. Main has one per-connection and one global Query pool (D-W49,
    /// D-W53), so this keeps the part of that pass that still describes main: a series page on
    /// a connection whose own Query pool is full is refused with `too-many-requests` and
    /// releases the view it opened, leaving no cursor, no view reference and no reservation.
    #[test]
    fn dw49_a_series_page_refused_by_the_connection_pool_leaves_no_view_or_cursor() {
        let mut d = query_driver();
        install_series(&mut d);
        let view = QueryViewId::Series(SeriesViewId(11));
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        let pool = usize::try_from(d.server.limits().probe.query_queue_bytes).expect("query pool");
        fill_query(&mut d, id, pool);
        assert!(!d.server.hub().conn_query_room(id, 1));
        assert_eq!(d.server.cursor_count(), 0);

        d.send(id, &request(2, "series_batch", &series_args(None, 1)));
        d.pump(id, usize::MAX);
        // `fill_query` queues a synthetic block that is written ahead of the reply; its frame
        // length field is zero (no builder ran), so it is not a parseable frame and the reply
        // starts after exactly `pool` bytes.
        let out = d.take_out(id);
        assert!(out.len() > pool);
        let raw = raw_frames(&out[pool..]);
        assert_eq!(raw.len(), 1, "a refused page sends one REP and no BLOCK");
        assert_eq!((raw[0].0, raw[0].1), (FrameType::Rep.code(), 2));
        assert!(!check_rep(frame_payload(&raw[0].2), false).expect("REP").ok);
        assert!(text(&raw[0].2).contains("\"code\":\"too-many-requests\""));
        assert_eq!(d.server.view_references(view), 0);
        assert_eq!(d.server.cursor_count(), 0);
        assert_eq!(d.server.backend().released.borrow().as_slice(), &[view]);
        d.server.finish(id);
        assert_clean(&d, "refused series page");
    }

    fn query_limits() -> ServerLimits {
        let mut limits = ServerLimits::new();
        limits.probe.query_queue_bytes = 1_000;
        limits.probe.client_queue_bytes = 1_000;
        limits.probe.max_block_bytes = 328;
        for level in [&mut limits.observe, &mut limits.operator] {
            level.max_page_blocks = 64;
        }
        limits
    }

    #[test]
    fn series_history_stream_cap_refuses_third_queued_stream_on_one_connection() {
        let mut d = query_driver();
        install_series(&mut d);
        let id = d.open(Level::Observe, 1);
        d.ready(id);

        for corr in 3..=5 {
            d.send(id, &request(corr, "series_batch", &series_args(None, 1)));
        }

        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        let refusal = raw
            .iter()
            .find(|(kind, corr, _)| *kind == FrameType::Rep.code() && *corr == 5)
            .expect("third series REP");
        assert!(is_error(&refusal.2, Code::TooManyRequests));
        assert_eq!(raw.len(), 7, "two pages and one refusal");
        d.server.finish(id);
        assert_clean(&d, "connection history stream cap");
    }

    #[test]
    fn series_history_stream_cap_refuses_ninth_queued_stream_across_connections() {
        let mut d = query_driver();
        install_series(&mut d);
        let ids: Vec<_> = (1..=5)
            .map(|uid| {
                let id = d.open(Level::Observe, uid);
                d.ready(id);
                id
            })
            .collect();

        for (index, id) in ids[..4].iter().copied().enumerate() {
            for offset in 0..2 {
                let corr = 3 + u32::try_from(index * 2 + offset).expect("small corr");
                d.send(id, &request(corr, "series_batch", &series_args(None, 1)));
            }
        }
        d.send(ids[4], &request(3, "series_batch", &series_args(None, 1)));

        d.pump(ids[4], usize::MAX);
        let raw = raw_frames(&d.take_out(ids[4]));
        let refusal = raw
            .iter()
            .find(|(kind, corr, _)| *kind == FrameType::Rep.code() && *corr == 3)
            .expect("ninth series REP");
        assert!(is_error(&refusal.2, Code::Budget));
        assert!(text(&refusal.2).contains("\"pool\":\"query\""));
        assert_eq!(raw.len(), 1);
        for id in ids {
            d.server.finish(id);
        }
        assert_clean(&d, "probe history stream cap");
    }

    /// A driver whose catalog knows the `hot` tier at the fixture's 1 s step, so a
    /// `series_batch` request reaches the page planner instead of the `step_ms` refusal.
    fn query_driver() -> Driver {
        query_driver_with_limits(query_limits())
    }

    fn query_driver_with_limits(limits: ServerLimits) -> Driver {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        Driver {
            server: Server::new(limits, backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        }
    }

    fn query_metric(name: &str, kind: MetricKind) -> QueryColumnMeta {
        QueryColumnMeta {
            metric: name.to_string(),
            facts: MetricFacts {
                unit: MetricUnit::None,
                kind,
                scope: MetricScope::Cgroup,
                source: MetricSource::CgroupFs,
            },
            value_type: MetricValueType::U64,
        }
    }

    fn series_request() -> SeriesRequest {
        SeriesRequest {
            selection: Selection::new(
                vec![Sel::Inc(7), Sel::Inc(9)],
                vec!["m_a".to_string(), "m_b".to_string(), "m_never".to_string()],
            )
            .expect("selection"),
            from_real_ns: 0,
            to_real_ns: 4_000_000_000,
            step_ms: 1_000,
            aggs: vec![Aggregation::Last, Aggregation::Mean],
        }
    }

    fn series_view() -> SeriesView {
        SeriesView {
            id: SeriesViewId(11),
            tier: crate::query::Tier::Hot,
            step_ms: 1_000,
            subjects: vec![7, 9],
            columns: vec![
                query_metric("m_a", MetricKind::Gauge),
                query_metric("m_b", MetricKind::State),
                query_metric("m_never", MetricKind::Counter),
            ],
            first: Some(SeriesPosition(0)),
        }
    }

    fn series_groups() -> Vec<SeriesGroup> {
        vec![
            SeriesGroup {
                subject_inc: 7,
                agg: Aggregation::Last,
                first: SeriesPosition(0),
                bucket_count: 3,
            },
            SeriesGroup {
                subject_inc: 7,
                agg: Aggregation::Mean,
                first: SeriesPosition(3),
                bucket_count: 1,
            },
            SeriesGroup {
                subject_inc: 9,
                agg: Aggregation::Last,
                first: SeriesPosition(4),
                bucket_count: 1,
            },
            SeriesGroup {
                subject_inc: 9,
                agg: Aggregation::Mean,
                first: SeriesPosition(5),
                bucket_count: 1,
            },
        ]
    }

    fn history_column(meta: &QueryColumnMeta, values: Vec<u64>) -> HistoryColumn {
        HistoryColumn {
            metric: meta.metric.clone(),
            facts: meta.facts,
            value_type: meta.value_type,
            quality: vec![0; values.len()],
            values,
        }
    }

    fn history_data(
        view: &SeriesView,
        subject_inc: u64,
        agg: Aggregation,
        times: &[i64],
    ) -> HistoryBlockData {
        let permitted: Vec<&QueryColumnMeta> = view
            .columns
            .iter()
            .filter(|column| column.facts.aggregation_mask() & agg.bit() != 0)
            .collect();
        let columns = permitted
            .into_iter()
            .enumerate()
            .map(|(index, meta)| {
                history_column(
                    meta,
                    (0..times.len())
                        .map(|row| u64::try_from(row + index).expect("small"))
                        .collect(),
                )
            })
            .collect();
        HistoryBlockData {
            subject_inc,
            agg,
            buckets: times
                .iter()
                .map(|time| HistoryBucket {
                    bucket_real_ns: *time,
                    covered_ms: 1_000,
                    samples: 1,
                })
                .collect(),
            columns,
        }
    }

    fn install_series(driver: &mut Driver) {
        let source_request = series_request();
        let view = series_view();
        let backend = driver.server.backend_mut();
        backend.series_open.insert(source_request, Ok(view.clone()));
        for at in 0..=5u64 {
            let group = series_groups()
                .into_iter()
                .find(|group| group.first.0 <= at && at < group.first.0 + group.bucket_count)
                .expect("group");
            backend
                .series_group
                .insert((view.id, SeriesPosition(at)), Ok(Some(group)));
        }
        backend
            .series_group
            .insert((view.id, SeriesPosition(6)), Ok(None));
        backend.series_read.insert(
            (view.id, SeriesPosition(0), 1),
            Ok(history_data(&view, 7, Aggregation::Last, &[0])),
        );
        backend.series_read.insert(
            (view.id, SeriesPosition(0), 3),
            Ok(history_data(
                &view,
                7,
                Aggregation::Last,
                &[0, 2_000_000_000, 3_000_000_000],
            )),
        );
        backend.series_read.insert(
            (view.id, SeriesPosition(1), 1),
            Ok(history_data(&view, 7, Aggregation::Last, &[2_000_000_000])),
        );
        backend.series_read.insert(
            (view.id, SeriesPosition(2), 1),
            Ok(history_data(&view, 7, Aggregation::Last, &[3_000_000_000])),
        );
        backend.series_read.insert(
            (view.id, SeriesPosition(1), 2),
            Ok(history_data(
                &view,
                7,
                Aggregation::Last,
                &[2_000_000_000, 3_000_000_000],
            )),
        );
        backend.series_read.insert(
            (view.id, SeriesPosition(3), 1),
            Ok(history_data(&view, 7, Aggregation::Mean, &[0])),
        );
        backend.series_read.insert(
            (view.id, SeriesPosition(4), 1),
            Ok(history_data(&view, 9, Aggregation::Last, &[1_000_000_000])),
        );
        backend.series_read.insert(
            (view.id, SeriesPosition(5), 1),
            Ok(history_data(&view, 9, Aggregation::Mean, &[1_000_000_000])),
        );
    }

    fn series_args(cursor: Option<&str>, max_blocks: u32) -> String {
        let cursor = match cursor {
            Some(cursor) => format!("\"{cursor}\""),
            None => "null".to_string(),
        };
        format!(
            "{{\"selection\":{{\"entities\":[{{\"inc\":7}},{{\"inc\":9}}],\
             \"metrics\":[\"m_a\",\"m_b\",\"m_never\"]}},\
             \"from_real_ns\":0,\"to_real_ns\":4000000000,\"step_ms\":1000,\
             \"aggs\":[\"last\",\"mean\"],\"cursor\":{cursor},\"max_blocks\":{max_blocks}}}"
        )
    }

    fn fill_cursor_slots(d: &mut Driver, used: usize) {
        let identity = d.server.backend().identity();
        for index in 0..MAX_CURSOR_ENTRIES.saturating_sub(used) {
            let view = Arc::new(SeriesView {
                id: SeriesViewId(10_000 + u64::try_from(index).expect("index")),
                ..series_view()
            });
            let binding = CursorBinding {
                boot_id: identity.boot_id.clone(),
                epoch: identity.epoch,
                level: Level::Observe,
                uid: 1,
                verb: "series_batch",
                arguments: vec![u8::try_from(index % 251).expect("small")],
            };
            d.server
                .cursors
                .reserve(
                    &binding,
                    CursorTarget::Series {
                        view,
                        position: SeriesPosition(u64::try_from(index).expect("index")),
                    },
                    None,
                    d.now,
                )
                .expect("filler cursor slot");
        }
        assert_eq!(d.server.cursor_count(), MAX_CURSOR_ENTRIES);
    }

    fn clear_cursor_slots(d: &mut Driver) {
        d.now = d.now.saturating_add(CURSOR_LIFETIME_NS);
        let released = d.server.cursors.expire(d.now);
        for view in released {
            d.server.backend.release_view(view);
        }
        assert_eq!(d.server.cursor_count(), 0);
    }

    #[test]
    fn server_series_uses_the_frozen_largest_prefix_and_replays_a_pinned_view() {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        install_series(&mut d);
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "series_batch", &series_args(None, 2)));
        d.pump(id, usize::MAX);
        let out = d.take_out(id);
        let raw = raw_frames(&out);
        assert_eq!(raw.len(), 4);
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert_eq!(raw[1].0, FrameType::Block.code());
        assert_eq!(raw[2].0, FrameType::Block.code());
        assert_eq!(raw[3].0, FrameType::End.code());
        assert_eq!((raw[1].2.len(), raw[2].2.len()), (328, 280));
        let token = end_next(&raw[3].2).expect("page continuation");

        let mut dicts = StreamDicts::new();
        let first = accept_block(&mut dicts, 3, &raw[1].2);
        let second = decode_block_with(&raw[2].2, dicts.held(3)).expect("bare continuation");
        dicts.accept(3, &second).expect("bare accepts");
        assert_eq!(first.subject, Some(0));
        assert_eq!(first.header.n_rows, 1);
        assert_eq!(first.time[0].real_ns, 0);
        assert_eq!(second.subject, Some(0));
        assert_eq!(second.header.n_rows, 2);
        assert_eq!(second.time[0].real_ns, 2_000_000_000);
        assert_eq!(first.columns.len(), 3);
        assert_eq!(second.columns.len(), 3);

        let view = crate::query::QueryViewId::Series(SeriesViewId(11));
        assert_eq!(d.server.view_references(view), 1);
        d.eof(id);
        d.close_out(id);
        assert_eq!(d.server.view_references(view), 1);

        let replay = d.open(Level::Observe, 1);
        d.ready(replay);
        d.send(
            replay,
            &request(
                4,
                "procs",
                &proc_args_page(Some(&token), 256, 1, true, &["state"]),
            ),
        );
        d.pump(replay, usize::MAX);
        let mismatch = raw_frames(&d.take_out(replay));
        assert_eq!(mismatch.len(), 1);
        assert_eq!(mismatch[0].0, FrameType::Rep.code());
        assert_eq!(mismatch[0].1, 4);
        assert!(is_error(&mismatch[0].2, Code::CursorInvalid));

        d.send(
            replay,
            &request(5, "series_batch", &series_args(Some(&token), 1)),
        );
        d.pump(replay, usize::MAX);
        let out = d.take_out(replay);
        let raw = raw_frames(&out);
        assert_eq!(raw.len(), 3);
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert_eq!(raw[1].0, FrameType::Block.code());
        assert_eq!(raw[2].0, FrameType::End.code());
        assert_eq!((raw[1].2.len(), end_next(&raw[2].2).is_some()), (264, true));
        let first = accept_block(&mut dicts, 5, &raw[1].2);
        assert_eq!(first.subject, Some(0));
        assert_eq!(first.time[0].real_ns, 0);
        assert_eq!(first.columns.len(), 1);

        let replay_two = d.open(Level::Observe, 1);
        d.ready(replay_two);
        d.send(
            replay_two,
            &request(6, "series_batch", &series_args(Some(&token), 2)),
        );
        d.pump(replay_two, usize::MAX);
        let out = d.take_out(replay_two);
        let raw = raw_frames(&out);
        assert_eq!(raw.len(), 4);
        assert_eq!((raw[1].2.len(), raw[2].2.len()), (264, 240));
        assert_eq!(end_next(&raw[3].2), Some("c0000000000000003".to_string()));
    }

    #[test]
    fn series_terminal_page_succeeds_at_cursor_capacity_while_continuation_refuses() {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        install_series(&mut d);
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "series_batch", &series_args(None, 1)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        let first_token = end_next(&raw[raw.len() - 1].2).expect("first page token");
        assert_eq!(d.server.cursor_count(), 1);
        // From the first page's token two blocks fit the Query pool whole, so the second page
        // ends with a token at the one-bucket tail of the fixture, where a page is terminal.
        d.send(
            id,
            &request(4, "series_batch", &series_args(Some(&first_token), 2)),
        );
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 4);
        let token = end_next(&raw[raw.len() - 1].2).expect("second page token");
        assert_eq!(d.server.cursor_count(), 2);
        fill_cursor_slots(&mut d, 2);

        // The tail page fits the Query pool whole and ends complete, so it needs no new
        // reservation and succeeds while the cursor table is full.
        d.send(
            id,
            &request(5, "series_batch", &series_args(Some(&token), 64)),
        );
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert_eq!(raw.last().map(|frame| frame.0), Some(FrameType::End.code()));
        assert_end_ok(
            &raw.last().expect("end").2,
            u32::try_from(raw.len() - 2).expect("blocks"),
            0,
            "complete",
        );

        // One block of this token leaves a continuation, and a fresh reservation finds the
        // table full.
        d.send(
            id,
            &request(6, "series_batch", &series_args(Some(&token), 1)),
        );
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert!(text(&raw[0].2)
            .contains("\"code\":\"budget\",\"message\":\"a budget is exhausted\",\"detail\":{\"pool\":\"cursors\"}"));

        clear_cursor_slots(&mut d);
        d.server.finish(id);
        assert_clean(&d, "full cursor table");
    }

    fn snapshot_request() -> SnapshotRequest {
        SnapshotRequest {
            selection: Selection::new(vec![Sel::Inc(7)], vec!["cpu".to_string()])
                .expect("selection"),
            real_ns: -1,
            tier: TierChoice::Explicit(crate::query::Tier::Hot),
            provenance: false,
        }
    }

    fn snapshot_args(provenance: bool) -> String {
        format!(
            "{{\"selection\":{{\"entities\":[{{\"inc\":7}}],\"metrics\":[\"cpu\"]}},\
             \"real_ns\":-1,\"tier\":\"hot\",\"provenance\":{provenance}}}"
        )
    }

    fn snapshot_meta() -> SnapshotMeta {
        SnapshotMeta {
            tier: crate::query::Tier::Hot,
            bucket_real_ns: -1_000_000_000,
            step_ms: 1_000,
            covered_ms: 1_000,
            subjects: vec![SnapshotSubjectMeta {
                inc: 7,
                label_len: 2,
            }],
            columns: vec![query_metric("cpu", MetricKind::Gauge)],
        }
    }

    fn snapshot_candidate(meta: &SnapshotMeta) -> SnapshotData {
        let mut data = TickData::example(1, &[7], &["cpu"]);
        data.header.real_ns = meta.bucket_real_ns;
        data.entries[0] = Entry::Entity {
            inc: 7,
            label: "é".to_string(),
        };
        data.entries[1] = Entry::Metric {
            facts: meta.columns[0].facts,
            name: "cpu".to_string(),
        };
        data.columns[0].metric = 1;
        data.columns[0].kind = MetricKind::Gauge;
        data.columns[0].value_type = MetricValueType::U64;
        data.columns[0].values = vec![41];
        SnapshotData {
            tick: data,
            provenance: None,
        }
    }

    fn snapshot_query_driver() -> Driver {
        snapshot_query_driver_with_limits(query_limits())
    }

    fn snapshot_query_driver_with_limits(limits: ServerLimits) -> Driver {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let meta = snapshot_meta();
        let view = SnapshotView {
            id: SnapshotViewId(41),
            meta: meta.clone(),
        };
        backend
            .snapshot_open
            .insert(snapshot_request(), Ok(view.clone()));
        backend
            .snapshot_read
            .insert(view.id, Ok(snapshot_candidate(&meta)));
        Driver {
            server: Server::new(limits, backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        }
    }

    #[test]
    fn snapshot_reply_cap_refuses_before_stream_frames() {
        let mut limits = query_limits();
        limits.observe.max_reply_bytes = 32;
        let mut d = snapshot_query_driver_with_limits(limits);
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "snapshot_at", &snapshot_args(false)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        let rep = raw
            .iter()
            .find(|(kind, corr, _)| *kind == FrameType::Rep.code() && *corr == 3)
            .expect("snapshot REP");
        assert!(is_error(&rep.2, Code::Internal));
        assert_eq!(
            raw.len(),
            1,
            "an over-cap REP must not precede BLOCK and END"
        );
        assert_eq!(
            d.server
                .view_references(QueryViewId::Snapshot(SnapshotViewId(41))),
            0
        );
        d.server.finish(id);
        assert_clean(&d, "snapshot reply cap");
    }

    #[test]
    fn series_reply_cap_refuses_before_stream_frames() {
        let mut limits = query_limits();
        limits.observe.max_reply_bytes = 32;
        let mut d = query_driver_with_limits(limits);
        install_series(&mut d);
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "series_batch", &series_args(None, 1)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        let rep = raw
            .iter()
            .find(|(kind, corr, _)| *kind == FrameType::Rep.code() && *corr == 3)
            .expect("series REP");
        assert!(is_error(&rep.2, Code::Internal));
        assert_eq!(
            raw.len(),
            1,
            "an over-cap REP must not precede BLOCK and END"
        );
        assert_eq!(
            d.server
                .view_references(QueryViewId::Series(SeriesViewId(11))),
            0
        );
        assert_eq!(d.server.cursor_count(), 0);
        d.server.finish(id);
        assert_clean(&d, "series reply cap");
    }

    /// A snapshot one byte short of its exact frame is refused in the turn it arrives (D-W49),
    /// before the value is read, releasing the view it opened; once the blocker's bytes drain
    /// the same request serves and the captured multibyte source labels survive the encoding.
    #[test]
    fn snapshot_refused_by_one_missing_byte_then_pins_multibyte_source_labels() {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let source_request = snapshot_request();
        let meta = snapshot_meta();
        let view = SnapshotView {
            id: SnapshotViewId(21),
            meta: meta.clone(),
        };
        backend
            .snapshot_open
            .insert(source_request.clone(), Ok(view.clone()));
        // A poisoned read answer: if the refused request read a value, its reply would be
        // `internal` instead of the shared-pool budget below.
        backend
            .snapshot_read
            .insert(view.id, Err(QuerySourceError::NotFound));
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        let snapshot_frame =
            crate::query::snapshot_frame_len(&meta).expect("snapshot frame length");
        // Fill the shared Query pool to exactly `snapshot_frame - 1` bytes of room while the
        // connection's own pool stays empty: `classify`'s connection rule passes, so
        // `serve_snapshot` opens the view, is refused by `query_room` and releases it.
        let pool = usize::try_from(d.server.limits().probe.query_queue_bytes).expect("query pool");
        let shared = d.server.limits().queue_limits().global_query_bytes;
        let target = shared.saturating_sub(snapshot_frame.saturating_sub(1));
        let mut blockers = Vec::new();
        let mut chunks = Vec::new();
        let mut pushed = 0;
        while pushed < target {
            let len = (target - pushed).min(pool);
            let uid = u32::try_from(2 + blockers.len()).expect("uid");
            let blocker = d.open(Level::Observe, uid);
            fill_query(&mut d, blocker, len);
            blockers.push(blocker);
            chunks.push(len);
            pushed += len;
        }
        assert_eq!(pushed, target);
        assert!(d.server.hub().conn_query_room(id, snapshot_frame));
        assert!(!d.server.hub().query_room(id, snapshot_frame));
        d.send(id, &request(3, "snapshot_at", &snapshot_args(false)));
        d.pump(id, usize::MAX);
        let refused = raw_frames(&d.take_out(id));
        assert_eq!(
            refused.len(),
            1,
            "a refused snapshot sends one REP and no BLOCK"
        );
        assert!(
            !check_rep(frame_payload(&refused[0].2), false)
                .expect("REP")
                .ok
        );
        assert!(text(&refused[0].2).contains("\"code\":\"budget\""));
        assert!(text(&refused[0].2).contains("\"pool\":\"query\""));
        assert_eq!(d.server.hub().queued(id).query, 0);
        assert_eq!(
            d.server
                .view_references(QueryViewId::Snapshot(SnapshotViewId(21))),
            0
        );
        assert_eq!(
            d.server.backend().released.borrow().as_slice(),
            &[QueryViewId::Snapshot(SnapshotViewId(21))]
        );
        d.server
            .backend_mut()
            .snapshot_read
            .insert(view.id, Ok(snapshot_candidate(&meta)));
        let mut newer = snapshot_candidate(&meta);
        newer.tick.entries[0] = Entry::Entity {
            inc: 7,
            label: "à".to_string(),
        };
        d.server
            .backend_mut()
            .current
            .insert(source_request.selection.clone(), Ok(newer.tick));

        // Drain one blocker exactly; that frees the missing byte and the same request serves.
        let last = blockers.pop().expect("a blocker");
        let chunk = chunks.pop().expect("a chunk");
        assert_eq!(d.pump(last, chunk), chunk);
        d.take_out(last);
        d.send(id, &request(4, "snapshot_at", &snapshot_args(false)));
        d.pump(id, usize::MAX);
        let out = d.take_out(id);
        let raw = raw_frames(&out);
        assert_eq!(raw.len(), 3);
        assert_eq!(
            (raw[0].0, raw[1].0, raw[2].0),
            (
                FrameType::Rep.code(),
                FrameType::Block.code(),
                FrameType::End.code(),
            )
        );
        assert!(text(&raw[0].2).contains(
            "\"resolved\":{\"tier\":\"hot\",\"bucket_real_ns\":-1000000000,\"step_ms\":1000,\"covered_ms\":1000},\"provenance\":null"
        ));
        assert_eq!(raw[1].2.len(), snapshot_frame);
        let mut dicts = StreamDicts::new();
        let block = accept_block(&mut dicts, 3, &raw[1].2);
        assert_eq!(block.header.real_ns, -1_000_000_000);
        assert_eq!(block.rows.len(), 1);
        let dictionary = block.dictionary.as_ref().expect("snapshot dictionary");
        assert_eq!(dictionary.entries().len(), 2);
        assert!(matches!(
            &dictionary.entries()[0],
            Entry::Entity {
                inc: 7,
                label
            } if label == "é"
        ));
        assert_eq!(block.columns[0].values, vec![41]);
        assert_end_ok(&raw[2].2, 1, 0, "complete");
        assert_eq!(
            d.server
                .view_references(QueryViewId::Snapshot(SnapshotViewId(21))),
            0
        );
        assert_eq!(
            d.server
                .backend()
                .released
                .borrow()
                .iter()
                .filter(|view| **view == QueryViewId::Snapshot(SnapshotViewId(21)))
                .count(),
            2,
            "one release per opened view: the refused request and the served one"
        );
    }

    #[test]
    fn snapshot_provenance_budget_wins_before_block_sizing_and_value_reads() {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let metrics: Vec<String> = (0..13).map(|index| format!("m{index}")).collect();
        let selection = Selection::new(vec![Sel::Inc(1)], metrics.clone()).expect("selection");
        let source_request = SnapshotRequest {
            selection,
            real_ns: 0,
            tier: TierChoice::Explicit(crate::query::Tier::Hot),
            provenance: true,
        };
        let columns: Vec<QueryColumnMeta> = source_request
            .selection
            .metrics()
            .iter()
            .map(|metric| query_metric(metric, MetricKind::Gauge))
            .collect();
        let meta = SnapshotMeta {
            tier: crate::query::Tier::Hot,
            bucket_real_ns: 0,
            step_ms: 1_000,
            covered_ms: 1_000,
            subjects: (1..=5)
                .map(|inc| SnapshotSubjectMeta { inc, label_len: 0 })
                .collect(),
            columns,
        };
        let view = SnapshotView {
            id: SnapshotViewId(22),
            meta,
        };
        backend.snapshot_open.insert(source_request, Ok(view));
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        let metrics_json = format!(
            "[{}]",
            metrics
                .iter()
                .map(|metric| format!("\"{metric}\""))
                .collect::<Vec<_>>()
                .join(",")
        );
        let args = format!(
            "{{\"selection\":{{\"entities\":[{{\"inc\":1}}],\"metrics\":{metrics_json}}},\
             \"real_ns\":0,\"tier\":\"hot\",\"provenance\":true}}"
        );
        d.send(id, &request(3, "snapshot_at", &args));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert!(text(&raw[0].2).contains(
            "\"code\":\"budget\",\"message\":\"a budget is exhausted\",\"detail\":{\"pool\":\"provenance\"}"
        ));
        assert_eq!(
            d.server.backend().released.borrow().as_slice(),
            &[QueryViewId::Snapshot(SnapshotViewId(22))]
        );
    }

    #[test]
    fn snapshot_bucket_overflow_precedes_unknown_subject_resolution() {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let source_request = SnapshotRequest {
            selection: Selection::new(vec![Sel::Inc(u64::MAX)], vec!["cpu".to_string()])
                .expect("selection"),
            real_ns: i64::MIN,
            tier: TierChoice::Explicit(crate::query::Tier::Hot),
            provenance: false,
        };
        backend
            .snapshot_open
            .insert(source_request, Err(QuerySourceError::BucketOutOfRange));
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(
            id,
            &request(
                3,
                "snapshot_at",
                "{\"selection\":{\"entities\":[{\"inc\":18446744073709551615}],\
                 \"metrics\":[\"cpu\"]},\"real_ns\":-9223372036854775808,\
                 \"tier\":\"hot\",\"provenance\":false}",
            ),
        );
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert!(text(&raw[0].2).contains(
            "\"code\":\"bad-request\",\"message\":\"the request is malformed\",\"detail\":{\"key\":\"real_ns\"}"
        ));
    }

    #[test]
    fn catalog_refusals_precede_query_backend_resolution() {
        let mut d = Driver::with(query_limits());
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(
            id,
            &request(
                3,
                "series_batch",
                "{\"selection\":{\"entities\":[{\"inc\":7}],\"metrics\":[\"m\"]},\
                 \"from_real_ns\":0,\"to_real_ns\":1000000000,\"step_ms\":2000,\
                 \"aggs\":[\"last\"],\"cursor\":null,\"max_blocks\":1}",
            ),
        );
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert!(text(&raw[0].2).contains(
            "\"code\":\"bad-request\",\"message\":\"the request is malformed\",\"detail\":{\"key\":\"step_ms\"}"
        ));

        d.send(id, &request(4, "snapshot_at", &snapshot_args(false)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert!(text(&raw[0].2).contains("\"code\":\"not-found\""));
        d.server.finish(id);
        assert_clean(&d, "catalog refusal");
    }

    #[test]
    fn snapshot_present_zero_row_bucket_serves_an_empty_dictionary_block() {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let source_request = snapshot_request();
        let meta = SnapshotMeta {
            tier: Tier::Hot,
            bucket_real_ns: -1_000_000_000,
            step_ms: 1_000,
            covered_ms: 0,
            subjects: Vec::new(),
            columns: vec![query_metric("cpu", MetricKind::Gauge)],
        };
        let view = SnapshotView {
            id: SnapshotViewId(23),
            meta: meta.clone(),
        };
        let mut data = TickData::example(1, &[], &["cpu"]);
        data.header.real_ns = meta.bucket_real_ns;
        data.entries[0] = Entry::Metric {
            facts: meta.columns[0].facts,
            name: "cpu".to_string(),
        };
        data.columns[0].metric = 0;
        data.columns[0].kind = MetricKind::Gauge;
        data.columns[0].value_type = MetricValueType::U64;
        data.columns[0].values.clear();
        data.columns[0].quality.clear();
        backend
            .snapshot_open
            .insert(source_request, Ok(view.clone()));
        backend.snapshot_read.insert(
            view.id,
            Ok(SnapshotData {
                tick: data,
                provenance: None,
            }),
        );
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "snapshot_at", &snapshot_args(false)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(
            (raw[0].0, raw[1].0, raw[2].0),
            (
                FrameType::Rep.code(),
                FrameType::Block.code(),
                FrameType::End.code(),
            )
        );
        assert!(text(&raw[0].2).contains("\"covered_ms\":0"));
        let mut dicts = StreamDicts::new();
        let block = accept_block(&mut dicts, 3, &raw[1].2);
        assert!(block.rows.is_empty());
        assert_eq!(block.columns.len(), 1);
        assert!(block.columns[0].values.is_empty());
        assert_end_ok(&raw[2].2, 1, 0, "complete");
        d.server.finish(id);
        assert_clean(&d, "zero-row snapshot");
    }

    fn proc_args(cursor: Option<&str>) -> String {
        proc_args_page(cursor, 256, 1, true, &["cmdline"])
    }

    fn proc_args_page(
        cursor: Option<&str>,
        limit: u32,
        subject_inc: u64,
        descendants: bool,
        fields: &[&str],
    ) -> String {
        let cursor = match cursor {
            Some(cursor) => format!("\"{cursor}\""),
            None => "null".to_string(),
        };
        let fields = fields
            .iter()
            .map(|field| format!("\"{field}\""))
            .collect::<Vec<_>>()
            .join(",");
        format!(
            "{{\"subject\":{{\"inc\":{subject_inc}}},\"descendants\":{descendants},\
             \"fields\":[{fields}],\"limit\":{limit},\"cursor\":{cursor}}}"
        )
    }

    fn proc_row(pid: u32, start_ticks: u64, inc: u64) -> ProcRow {
        ProcRow {
            pid,
            start_ticks,
            inc,
            comm: None,
            ppid: None,
            state: None,
            cpu_usec: None,
            rss_bytes: None,
            io_rbytes: None,
            io_wbytes: None,
            threads: None,
            cmdline: None,
        }
    }

    fn procs_reply(raw: &[(u8, u32, Vec<u8>)]) -> Value {
        assert_eq!(raw.len(), 1);
        assert_eq!(raw[0].0, FrameType::Rep.code());
        let body = frame_payload(&raw[0].2);
        check_rep(body, false).expect("procs REP");
        crate::test_json::parse(body).expect("procs JSON")
    }

    fn procs_reply_once(backend: FixedBackend, args: &str) -> Vec<(u8, u32, Vec<u8>)> {
        let mut d = Driver {
            server: Server::new(ServerLimits::new(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "procs", args));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        d.server.finish(id);
        raw
    }

    #[test]
    fn server_procs_pages_whole_rows_at_the_reply_cap_and_replays_coverage() {
        let mut backend = FixedBackend::new();
        let source_request = ProcsRequest {
            subject_inc: 1,
            descendants: true,
            fields: vec![ProcField::Cmdline],
        };
        let view = ProcScanView {
            id: ProcProjectionId(31),
            scan_id: ProcScanId(9),
            published_mono_ns: 0,
            row_count: 60,
            scanned: 60,
            total: 61,
            complete: false,
        };
        backend.procs_open.insert(source_request, Ok(view.clone()));
        let escaped = "\\".repeat(crate::query::MAX_CMDLINE_BYTES);
        for index in 0..60u32 {
            backend.procs_read.insert(
                (view.id, index),
                Ok(Some(ProcRow {
                    pid: index + 1,
                    start_ticks: u64::from(index),
                    inc: if index < 2 { 1 } else { 2 },
                    comm: None,
                    ppid: None,
                    state: None,
                    cpu_usec: None,
                    rss_bytes: None,
                    io_rbytes: None,
                    io_wbytes: None,
                    threads: None,
                    cmdline: Some(escaped.clone()),
                })),
            );
        }
        let mut d = Driver {
            server: Server::new(ServerLimits::new(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Operator, 1);
        d.ready(id);
        d.send(id, &request(3, "procs", &proc_args(None)));
        d.pump(id, usize::MAX);
        let first = procs_reply(&raw_frames(&d.take_out(id)));
        let first_rows = first["result"]["procs"].as_array().expect("procs array");
        assert!(!first_rows.is_empty() && first_rows.len() < 60);
        assert_eq!(first["result"]["coverage"]["complete"], Value::Bool(false));
        assert_eq!(first["result"]["coverage"]["scanned"], Value::from(60));
        assert_eq!(first["result"]["coverage"]["total"], Value::from(61));
        let token = first["result"]["next"]
            .as_str()
            .expect("page continuation")
            .to_string();
        let mut pids = BTreeSet::new();
        for row in first_rows {
            pids.insert(row["pid"].as_u64().expect("pid"));
            assert_eq!(
                row["cmdline"].as_str().expect("cmdline").len(),
                crate::query::MAX_CMDLINE_BYTES
            );
        }
        let first_count = pids.len();

        d.send(id, &request(4, "procs", &proc_args(Some(&token))));
        d.pump(id, usize::MAX);
        let second = procs_reply(&raw_frames(&d.take_out(id)));
        assert_eq!(second["result"]["next"], Value::Null);
        assert_eq!(second["result"]["coverage"]["complete"], Value::Bool(false));
        for row in second["result"]["procs"].as_array().expect("procs array") {
            assert!(pids.insert(row["pid"].as_u64().expect("pid")));
        }
        assert_eq!(
            first_count + second["result"]["procs"].as_array().unwrap().len(),
            60
        );
        assert_eq!(pids.len(), 60);
    }

    #[test]
    fn procs_terminal_page_succeeds_at_cursor_capacity_while_continuation_refuses() {
        let source_request = ProcsRequest {
            subject_inc: 1,
            descendants: true,
            fields: vec![ProcField::Comm],
        };
        let view = ProcScanView {
            id: ProcProjectionId(51),
            scan_id: ProcScanId(10),
            published_mono_ns: 0,
            row_count: 3,
            scanned: 3,
            total: 3,
            complete: true,
        };
        let mut backend = FixedBackend::new();
        backend.procs_open.insert(source_request, Ok(view.clone()));
        for index in 0..3 {
            let mut row = proc_row(index + 1, u64::from(index), 1);
            row.comm = Some(format!("p{index}"));
            backend.procs_read.insert((view.id, index), Ok(Some(row)));
        }
        let mut d = Driver {
            server: Server::new(ServerLimits::new(), backend),
            now: 2 * MS,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(
            id,
            &request(3, "procs", &proc_args_page(None, 1, 1, true, &["comm"])),
        );
        d.pump(id, usize::MAX);
        let first = procs_reply(&raw_frames(&d.take_out(id)));
        let token = first["result"]["next"]
            .as_str()
            .expect("process page token")
            .to_string();
        assert_eq!(d.server.cursor_count(), 1);
        fill_cursor_slots(&mut d, 1);

        d.send(
            id,
            &request(
                4,
                "procs",
                &proc_args_page(Some(&token), 2, 1, true, &["comm"]),
            ),
        );
        d.pump(id, usize::MAX);
        let terminal = procs_reply(&raw_frames(&d.take_out(id)));
        assert_eq!(terminal["result"]["next"], Value::Null);
        assert_eq!(terminal["result"]["procs"].as_array().unwrap().len(), 2);

        d.send(
            id,
            &request(
                5,
                "procs",
                &proc_args_page(Some(&token), 1, 1, true, &["comm"]),
            ),
        );
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert!(text(&raw[0].2)
            .contains("\"code\":\"budget\",\"message\":\"a budget is exhausted\",\"detail\":{\"pool\":\"cursors\"}"));

        clear_cursor_slots(&mut d);
        d.server.finish(id);
        assert_clean(&d, "full process cursor table");
    }

    #[test]
    fn procs_filters_have_distinct_pinned_projections_and_limit_only_changes_boundary() {
        let filter_a = ProcsRequest {
            subject_inc: 1,
            descendants: true,
            fields: vec![ProcField::Comm],
        };
        let filter_b = ProcsRequest {
            subject_inc: 2,
            descendants: false,
            fields: vec![ProcField::State],
        };
        let view_a = ProcScanView {
            id: ProcProjectionId(61),
            scan_id: ProcScanId(5),
            published_mono_ns: 0,
            row_count: 3,
            scanned: 3,
            total: 4,
            complete: true,
        };
        let view_b = ProcScanView {
            id: ProcProjectionId(62),
            scan_id: ProcScanId(5),
            published_mono_ns: 0,
            row_count: 2,
            scanned: 2,
            total: 3,
            complete: false,
        };
        let newer_a = ProcScanView {
            id: ProcProjectionId(63),
            scan_id: ProcScanId(6),
            published_mono_ns: 0,
            row_count: 1,
            scanned: 1,
            total: 1,
            complete: true,
        };
        let mut backend = FixedBackend::new();
        backend
            .procs_open
            .insert(filter_a.clone(), Ok(view_a.clone()));
        backend
            .procs_open
            .insert(filter_b.clone(), Ok(view_b.clone()));
        let mut alpha = proc_row(10, 1, 1);
        alpha.comm = Some("alpha".to_string());
        let mut absent = proc_row(20, 2, 2);
        absent.comm = None;
        let mut gamma = proc_row(30, 3, 1);
        gamma.comm = Some("gamma".to_string());
        for (index, row) in [alpha, absent, gamma].into_iter().enumerate() {
            backend.procs_read.insert(
                (view_a.id, u32::try_from(index).expect("index")),
                Ok(Some(row)),
            );
        }
        let mut running = proc_row(11, 1, 1);
        running.state = Some(b'S');
        let mut sleeping = proc_row(22, 2, 2);
        sleeping.state = Some(b'Z');
        for (index, row) in [running, sleeping].into_iter().enumerate() {
            backend.procs_read.insert(
                (view_b.id, u32::try_from(index).expect("index")),
                Ok(Some(row)),
            );
        }
        let mut d = Driver {
            server: Server::new(ServerLimits::new(), backend),
            now: 2 * MS,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(
            id,
            &request(3, "procs", &proc_args_page(None, 1, 1, true, &["comm"])),
        );
        d.pump(id, usize::MAX);
        let a_first = procs_reply(&raw_frames(&d.take_out(id)));
        let a_token = a_first["result"]["next"]
            .as_str()
            .expect("filter A token")
            .to_string();
        assert_eq!(a_first["result"]["coverage"]["complete"], Value::Bool(true));

        d.send(
            id,
            &request(4, "procs", &proc_args_page(None, 1, 2, false, &["state"])),
        );
        d.pump(id, usize::MAX);
        let b_first = procs_reply(&raw_frames(&d.take_out(id)));
        let b_token = b_first["result"]["next"]
            .as_str()
            .expect("filter B token")
            .to_string();
        assert_eq!(
            b_first["result"]["coverage"]["complete"],
            Value::Bool(false)
        );
        assert_eq!(d.server.cursor_count(), 2);

        let mut newer = proc_row(99, 9, 1);
        newer.comm = Some("newer".to_string());
        d.server
            .backend_mut()
            .procs_open
            .insert(filter_a, Ok(newer_a.clone()));
        d.server
            .backend_mut()
            .procs_read
            .insert((newer_a.id, 0), Ok(Some(newer)));

        d.send(
            id,
            &request(
                5,
                "procs",
                &proc_args_page(Some(&a_token), 1, 1, true, &["comm"]),
            ),
        );
        d.pump(id, usize::MAX);
        let replay_one = raw_frames(&d.take_out(id));
        let replay_one_value = procs_reply(&replay_one);
        let replay_one_body = frame_payload(&replay_one[0].2).to_vec();
        assert_eq!(
            replay_one_value["result"]["procs"][0]["pid"].as_u64(),
            Some(20)
        );
        assert_eq!(replay_one_value["result"]["procs"][0]["comm"], Value::Null);

        d.send(
            id,
            &request(
                6,
                "procs",
                &proc_args_page(Some(&a_token), 1, 1, true, &["comm"]),
            ),
        );
        d.pump(id, usize::MAX);
        let replay_again = raw_frames(&d.take_out(id));
        assert_eq!(
            frame_payload(&replay_again[0].2),
            replay_one_body.as_slice()
        );

        d.send(
            id,
            &request(
                7,
                "procs",
                &proc_args_page(Some(&a_token), 2, 1, true, &["comm"]),
            ),
        );
        d.pump(id, usize::MAX);
        let replay_two = procs_reply(&raw_frames(&d.take_out(id)));
        assert_eq!(replay_two["result"]["procs"].as_array().unwrap().len(), 2);
        assert_eq!(replay_two["result"]["procs"][0]["pid"].as_u64(), Some(20));
        assert_eq!(replay_two["result"]["next"], Value::Null);

        d.send(
            id,
            &request(
                8,
                "procs",
                &proc_args_page(Some(&b_token), 2, 2, false, &["state"]),
            ),
        );
        d.pump(id, usize::MAX);
        let b_replay = procs_reply(&raw_frames(&d.take_out(id)));
        assert_eq!(b_replay["result"]["procs"][0]["pid"].as_u64(), Some(22));
        assert_eq!(b_replay["result"]["procs"][0]["state"].as_str(), Some("Z"));
        assert_eq!(b_replay["result"]["next"], Value::Null);

        d.send(
            id,
            &request(
                9,
                "procs",
                &proc_args_page(Some(&a_token), 1, 2, false, &["state"]),
            ),
        );
        d.pump(id, usize::MAX);
        let mismatch = raw_frames(&d.take_out(id));
        assert_eq!(mismatch.len(), 1);
        assert!(text(&mismatch[0].2)
            .contains("\"code\":\"cursor-invalid\",\"message\":\"the cursor is not valid\""));

        clear_cursor_slots(&mut d);
        d.server.finish(id);
        assert_clean(&d, "pinned process filters");
    }

    #[test]
    fn procs_open_budget_precedes_subject_lookup_and_not_found_is_within_a_scan() {
        let source_request = ProcsRequest {
            subject_inc: u64::MAX,
            descendants: true,
            fields: Vec::new(),
        };
        let mut backend = FixedBackend::new();
        backend
            .procs_open
            .insert(source_request, Err(QuerySourceError::Budget(Pool::Procs)));
        let mut d = Driver {
            server: Server::new(ServerLimits::new(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(
            id,
            &request(
                3,
                "procs",
                "{\"subject\":{\"inc\":18446744073709551615},\"descendants\":true,\
                 \"fields\":[],\"limit\":1,\"cursor\":null}",
            ),
        );
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert!(text(&raw[0].2).contains("\"pool\":\"procs\""));

        let mut backend = FixedBackend::new();
        let source_request = ProcsRequest {
            subject_inc: 2,
            descendants: true,
            fields: Vec::new(),
        };
        backend
            .procs_open
            .insert(source_request, Err(QuerySourceError::NotFound));
        let mut d = Driver {
            server: Server::new(ServerLimits::new(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(
            id,
            &request(
                3,
                "procs",
                "{\"subject\":{\"inc\":2},\"descendants\":true,\
                 \"fields\":[],\"limit\":1,\"cursor\":null}",
            ),
        );
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert!(text(&raw[0].2).contains("\"code\":\"not-found\""));
    }

    #[test]
    fn procs_metadata_and_read_failures_are_internal_before_any_partial_rep() {
        let source_request = ProcsRequest {
            subject_inc: 7,
            descendants: true,
            fields: vec![ProcField::Comm],
        };
        let args = proc_args_page(None, 1, 7, true, &["comm"]);
        let valid = ProcScanView {
            id: ProcProjectionId(71),
            scan_id: ProcScanId(20),
            published_mono_ns: 0,
            row_count: 1,
            scanned: 1,
            total: 1,
            complete: true,
        };
        for bad in [
            ProcScanView {
                row_count: 4_097,
                ..valid.clone()
            },
            ProcScanView {
                scanned: 2,
                total: 1,
                ..valid.clone()
            },
            ProcScanView {
                published_mono_ns: 1,
                ..valid.clone()
            },
        ] {
            let mut backend = FixedBackend::new();
            backend.procs_open.insert(source_request.clone(), Ok(bad));
            let raw = procs_reply_once(backend, &args);
            assert_eq!(raw.len(), 1);
            assert!(text(&raw[0].2).contains("\"code\":\"internal\""));
        }

        let mut backend = FixedBackend::new();
        backend
            .procs_open
            .insert(source_request.clone(), Ok(valid.clone()));
        backend
            .procs_read
            .insert((valid.id, 0), Err(QuerySourceError::ViewInvalid));
        let raw = procs_reply_once(backend, &args);
        assert_eq!(raw.len(), 1);
        assert!(text(&raw[0].2).contains("\"code\":\"internal\""));

        for (comm, ok) in [
            (format!("{}x", "é".repeat(22)), true),
            (format!("{}xy", "é".repeat(22)), false),
        ] {
            let mut row = proc_row(1, 1, 7);
            row.comm = Some(comm);
            let mut backend = FixedBackend::new();
            backend
                .procs_open
                .insert(source_request.clone(), Ok(valid.clone()));
            backend.procs_read.insert((valid.id, 0), Ok(Some(row)));
            let raw = procs_reply_once(backend, &args);
            if ok {
                let value = procs_reply(&raw);
                assert_eq!(
                    value["result"]["procs"][0]["comm"].as_str().unwrap().len(),
                    45
                );
            } else {
                assert_eq!(raw.len(), 1);
                assert!(text(&raw[0].2).contains("\"code\":\"internal\""));
            }
        }
    }

    #[test]
    fn series_read_budget_after_rep_preserves_the_block_prefix() {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        install_series(&mut d);
        d.server.backend_mut().series_read.insert(
            (SeriesViewId(11), SeriesPosition(1), 2),
            Err(QuerySourceError::Budget(Pool::Rows)),
        );
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "series_batch", &series_args(None, 2)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 3);
        assert_eq!(
            (raw[0].0, raw[1].0, raw[2].0),
            (
                FrameType::Rep.code(),
                FrameType::Block.code(),
                FrameType::End.code(),
            )
        );
        assert_eq!(raw[1].2.len(), 328);
        let (ok, blocks, _dropped, reason) = end_info(&raw[2].2);
        assert!(!ok);
        assert_eq!((blocks, reason), (1, None));
        assert!(text(&raw[2].2)
            .contains("\"code\":\"budget\",\"message\":\"a budget is exhausted\",\"detail\":{\"pool\":\"rows\"}"));
    }

    #[test]
    fn series_read_view_invalid_after_rep_preserves_the_queue_and_invalidates_cursors() {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        install_series(&mut d);
        d.server.backend_mut().series_read.insert(
            (SeriesViewId(11), SeriesPosition(1), 2),
            Err(QuerySourceError::ViewInvalid),
        );
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "series_batch", &series_args(None, 2)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 3);
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert_eq!(raw[1].0, FrameType::Block.code());
        assert_eq!(raw[1].2.len(), 328);
        assert_eq!(raw[2].0, FrameType::End.code());
        assert!(!check_end(frame_payload(&raw[2].2)).expect("END").ok);
        assert_eq!(d.server.cursor_count(), 0);
        assert_eq!(
            d.server
                .view_references(QueryViewId::Series(SeriesViewId(11))),
            0
        );
        assert_eq!(
            d.server.backend().released.borrow().as_slice(),
            &[QueryViewId::Series(SeriesViewId(11))]
        );
        d.server.finish(id);
        assert_clean(&d, "view invalid after REP");
    }

    #[test]
    fn reused_successor_is_not_aborted_by_an_unexposed_replay_failure() {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        install_series(&mut d);
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "series_batch", &series_args(None, 2)));
        d.pump(id, usize::MAX);
        let first = raw_frames(&d.take_out(id));
        let token = end_next(&first[3].2).expect("continuation");
        let view = QueryViewId::Series(SeriesViewId(11));
        assert_eq!(d.server.view_references(view), 1);

        d.server.backend_mut().series_read.insert(
            (SeriesViewId(11), SeriesPosition(0), 1),
            Err(QuerySourceError::Budget(Pool::Rows)),
        );
        d.send(id, &request(4, "series_batch", &series_args(None, 2)));
        d.pump(id, usize::MAX);
        let repeated = raw_frames(&d.take_out(id));
        assert_eq!(
            (repeated[0].0, repeated[1].0),
            (FrameType::Rep.code(), FrameType::End.code())
        );
        assert!(text(&repeated[1].2).contains("\"pool\":\"rows\""));
        assert_eq!(d.server.view_references(view), 1);

        let replay = d.open(Level::Observe, 1);
        d.ready(replay);
        d.send(
            replay,
            &request(5, "series_batch", &series_args(Some(&token), 1)),
        );
        d.pump(replay, usize::MAX);
        let replayed = raw_frames(&d.take_out(replay));
        assert_eq!(
            (replayed[0].0, replayed[1].0, replayed[2].0),
            (
                FrameType::Rep.code(),
                FrameType::Block.code(),
                FrameType::End.code(),
            )
        );
    }

    /// The package held a waiting snapshot and a waiting series page and released both once on
    /// close. Main refuses a page that cannot be queued in its turn (D-W49) and an exposed
    /// `next` cursor outlives its connection, so this drives both main-truth paths: the refused
    /// snapshot is released once at the refusal, and server shutdown keeps the exposed series
    /// cursor until it expires, which releases the view once.
    #[test]
    fn refused_snapshot_releases_once_and_shutdown_keeps_the_exposed_series_cursor() {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        let source_request = snapshot_request();
        let meta = snapshot_meta();
        let view = SnapshotView {
            id: SnapshotViewId(41),
            meta: meta.clone(),
        };
        backend
            .snapshot_open
            .insert(source_request, Ok(view.clone()));
        // Deliberately no `snapshot_read` answer: a read would be refused with its own code, so
        // the pool refusal below proves the refusal is judged before any value is read.
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        install_series(&mut d);

        let snapshot_view = QueryViewId::Snapshot(SnapshotViewId(41));
        let snapshot = d.open(Level::Observe, 1);
        d.ready(snapshot);
        let snapshot_frame = crate::query::snapshot_frame_len(&meta).expect("snapshot frame");
        // Four blockers fill the shared Query pool exactly; the connection's own pool stays
        // empty, so `classify`'s connection-pool step passes and `serve_snapshot` judges the
        // shared pool after `snapshot_open`.
        let pool = usize::try_from(d.server.limits().probe.query_queue_bytes).expect("query pool");
        let mut blockers = Vec::new();
        for uid in [2, 3, 4, 5] {
            let blocker = d.open(Level::Observe, uid);
            fill_query(&mut d, blocker, pool);
            blockers.push(blocker);
        }
        assert!(!d.server.hub().query_room(snapshot, snapshot_frame));
        d.send(snapshot, &request(2, "snapshot_at", &snapshot_args(false)));
        d.pump(snapshot, usize::MAX);
        let raw = raw_frames(&d.take_out(snapshot));
        assert_eq!(raw.len(), 1);
        assert!(text(&raw[0].2).contains("\"code\":\"budget\""));
        assert!(text(&raw[0].2).contains("\"pool\":\"query\""));
        assert_eq!(d.server.view_references(snapshot_view), 0);
        assert_eq!(
            d.server
                .backend()
                .released
                .borrow()
                .iter()
                .filter(|view| **view == snapshot_view)
                .count(),
            1
        );
        for blocker in blockers {
            d.server.finish(blocker);
        }

        let series = d.open(Level::Observe, 1);
        d.ready(series);
        d.send(series, &request(2, "series_batch", &series_args(None, 1)));
        d.pump(series, usize::MAX);
        let raw = raw_frames(&d.take_out(series));
        let series_view = QueryViewId::Series(SeriesViewId(11));
        end_next(&raw.last().expect("end").2).expect("series continuation");
        assert_eq!(d.server.view_references(series_view), 1);
        assert_eq!(d.server.cursor_count(), 1);
        d.server.shutdown();
        d.close_out(series);
        assert_eq!(d.server.view_references(series_view), 1);
        assert_eq!(d.server.cursor_count(), 1);
        assert_series_release_count(&d, series_view, 0);

        d.tick(CURSOR_LIFETIME_NS);
        assert_eq!(d.server.view_references(series_view), 0);
        assert_eq!(d.server.cursor_count(), 0);
        assert_series_release_count(&d, series_view, 1);
        d.server.finish(snapshot);
        d.settle_all();
        assert_clean(&d, "shutdown release");
    }

    /// The package's waiting pages (`waiting_series*`) held a view and a cursor while a page
    /// waited for Query room; main refuses such a page in the turn it arrives (D-W49). A page
    /// that *serves* with a continuation cursor holds the same cursor-table reference, so this
    /// fixture drives that path for the release tests below.
    fn paged_series_fixture() -> (Driver, ConnId, QueryViewId) {
        let mut d = query_driver();
        install_series(&mut d);
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "series_batch", &series_args(None, 1)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 3, "a served page is REP, one BLOCK then the END");
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert_eq!(raw.last().map(|frame| frame.0), Some(FrameType::End.code()));
        assert_eq!(
            raw.iter()
                .filter(|frame| frame.0 == FrameType::Block.code())
                .count(),
            1
        );
        let series_view = QueryViewId::Series(SeriesViewId(11));
        end_next(&raw.last().expect("end").2).expect("series continuation");
        assert_eq!(d.server.view_references(series_view), 1);
        assert_eq!(d.server.cursor_count(), 1);
        assert_series_release_count(&d, series_view, 0);
        (d, id, series_view)
    }

    fn assert_series_release_count(d: &Driver, series_view: QueryViewId, expected: usize) {
        assert_eq!(
            d.server
                .backend()
                .released
                .borrow()
                .iter()
                .filter(|view| **view == series_view)
                .count(),
            expected
        );
    }

    /// A served page's `next` cursor is exposed, not request-pending (D-W49): it is bound to
    /// `(boot_id, epoch, verb, args-hash)` and deliberately survives the connection that
    /// received it (another connection may replay it), so `finish` releases nothing and the
    /// view reference lives until the cursor expires, which releases it exactly once.
    #[test]
    fn finish_keeps_the_exposed_series_cursor_until_expiry() {
        let (mut d, id, series_view) = paged_series_fixture();
        d.server.finish(id);
        assert_eq!(d.server.view_references(series_view), 1);
        assert_eq!(d.server.cursor_count(), 1);
        assert_series_release_count(&d, series_view, 0);

        d.tick(CURSOR_LIFETIME_NS);
        assert_eq!(d.server.view_references(series_view), 0);
        assert_eq!(d.server.cursor_count(), 0);
        assert_series_release_count(&d, series_view, 1);
        assert_clean(&d, "finished connection");
    }

    #[test]
    fn fatal_close_out_keeps_the_exposed_series_cursor_until_expiry() {
        let (mut d, id, series_view) = paged_series_fixture();
        d.send(id, &[0, 0, 0, 0]);
        d.tick(5_000_000_001);
        assert_eq!(d.close_code(id), Some(Code::Deadline));
        assert!(d.server.conn(id).is_some_and(|conn| conn.has_final()));
        d.close_out(id);
        assert_eq!(d.server.view_references(series_view), 1);
        assert_eq!(d.server.cursor_count(), 1);
        assert_series_release_count(&d, series_view, 0);

        d.tick(CURSOR_LIFETIME_NS);
        assert_eq!(d.server.view_references(series_view), 0);
        assert_eq!(d.server.cursor_count(), 0);
        assert_series_release_count(&d, series_view, 1);
        assert_clean(&d, "fatal close");
    }

    /// One refused snapshot answered by a poisoned fixed backend: exactly one error REP whose
    /// payload says the refusal, and no BLOCK, so a caller can tell every branch apart.
    fn refused_snapshot(backend: FixedBackend, args: &str) -> Vec<(u8, u32, Vec<u8>)> {
        let mut d = Driver {
            server: Server::new(query_limits(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "snapshot_at", args));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1, "a refused snapshot answers one REP, no BLOCK");
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert!(!check_rep(frame_payload(&raw[0].2), false).expect("REP").ok);
        d.server.finish(id);
        raw
    }

    /// Each snapshot refusal keeps its own wire code: an unconfigured explicit tier is
    /// `not_found`, each source error keeps its mapping, metadata that disagrees with the
    /// request or lies outside the row bound is refused before any value is read, too many
    /// provenance cells are a `provenance` budget, a frame above the block bound is a `block`
    /// budget, and a candidate that contradicts its metadata is internal.
    #[test]
    fn snapshot_refusals_are_distinct_wire_codes() {
        let meta = snapshot_meta();
        let request = snapshot_request();
        let tier = || TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        };
        let view = |meta: SnapshotMeta, id: u64| SnapshotView {
            id: SnapshotViewId(id),
            meta,
        };

        let mut backend = FixedBackend::new();
        backend.status.tiers.push(tier());
        let raw = refused_snapshot(
            backend,
            &snapshot_args(false).replace("\"hot\"", "\"cold\""),
        );
        assert!(is_error(&raw[0].2, Code::NotFound));

        for (error, code) in [
            (QuerySourceError::DataGap, Code::DataGap),
            (QuerySourceError::BucketOutOfRange, Code::BadRequest),
            (QuerySourceError::Budget(Pool::Rows), Code::Budget),
            (QuerySourceError::ViewInvalid, Code::Internal),
        ] {
            let mut backend = FixedBackend::new();
            backend.status.tiers.push(tier());
            backend.snapshot_open.insert(request.clone(), Err(error));
            let raw = refused_snapshot(backend, &snapshot_args(false));
            assert!(is_error(&raw[0].2, code), "{error:?}");
        }

        let mut backend = FixedBackend::new();
        backend.status.tiers.push(tier());
        let mut wrong_step = meta.clone();
        wrong_step.step_ms = 500;
        backend
            .snapshot_open
            .insert(request.clone(), Ok(view(wrong_step, 41)));
        let raw = refused_snapshot(backend, &snapshot_args(false));
        assert!(is_error(&raw[0].2, Code::Internal));

        let mut backend = FixedBackend::new();
        backend.status.tiers.push(tier());
        let mut wide = meta.clone();
        wide.subjects = (0..1_025u64)
            .map(|offset| SnapshotSubjectMeta {
                inc: 7 + offset,
                label_len: 2,
            })
            .collect();
        backend
            .snapshot_open
            .insert(request.clone(), Ok(view(wide, 42)));
        let raw = refused_snapshot(backend, &snapshot_args(false));
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(&raw[0].2).contains("\"pool\":\"rows\""));

        let mut backend = FixedBackend::new();
        backend.status.tiers.push(tier());
        let mut long_label = meta.clone();
        long_label.subjects = [7, 9]
            .iter()
            .map(|inc| SnapshotSubjectMeta {
                inc: *inc,
                label_len: 256,
            })
            .collect();
        backend
            .snapshot_open
            .insert(request.clone(), Ok(view(long_label, 44)));
        let raw = refused_snapshot(backend, &snapshot_args(false));
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(&raw[0].2).contains("\"pool\":\"block\""));

        let mut backend = FixedBackend::new();
        backend.status.tiers.push(tier());
        backend
            .snapshot_open
            .insert(request.clone(), Ok(view(meta.clone(), 45)));
        backend.snapshot_read.insert(
            SnapshotViewId(45),
            Err(QuerySourceError::Budget(Pool::Rows)),
        );
        let raw = refused_snapshot(backend, &snapshot_args(false));
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(&raw[0].2).contains("\"pool\":\"rows\""));

        let mut backend = FixedBackend::new();
        backend.status.tiers.push(tier());
        backend
            .snapshot_open
            .insert(request, Ok(view(meta.clone(), 46)));
        let mut bad = snapshot_candidate(&meta);
        bad.tick.header.real_ns = 0;
        backend.snapshot_read.insert(SnapshotViewId(46), Ok(bad));
        let raw = refused_snapshot(backend, &snapshot_args(false));
        assert!(is_error(&raw[0].2, Code::Internal));
    }

    /// A `procs` request refused by the source: exactly one error REP and no BLOCK.
    fn refused_procs(backend: FixedBackend, args: &str) -> Vec<(u8, u32, Vec<u8>)> {
        let mut d = Driver {
            server: Server::new(ServerLimits::new(), backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        };
        let id = d.open(Level::Operator, 1);
        d.ready(id);
        d.send(id, &request(3, "procs", args));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1, "a refused page sends one REP, no BLOCK");
        d.server.finish(id);
        raw
    }

    fn procs_source() -> ProcsRequest {
        ProcsRequest {
            subject_inc: 1,
            descendants: true,
            fields: vec![ProcField::Cmdline],
        }
    }

    fn procs_view(id: u64, rows: u32) -> ProcScanView {
        ProcScanView {
            id: ProcProjectionId(id),
            scan_id: ProcScanId(3),
            published_mono_ns: 0,
            row_count: rows,
            scanned: rows,
            total: rows,
            complete: true,
        }
    }

    /// A row the source reports as missing inside a scan is an internal defect: the page is
    /// all-or-nothing, so the client gets one error REP and no BLOCK.
    #[test]
    fn procs_missing_row_mid_scan_is_internal_without_a_block() {
        let source = procs_source();
        let view = procs_view(41, 3);
        let mut backend = FixedBackend::new();
        backend.procs_open.insert(source, Ok(view.clone()));
        let first = (view.id, 0);
        let second = (view.id, 1);
        let row = proc_row(10, 10, 1);
        backend.procs_read.insert(first, Ok(Some(row)));
        backend.procs_read.insert(second, Ok(None));
        let raw = refused_procs(backend, &proc_args(None));
        assert!(is_error(&raw[0].2, Code::Internal));
    }

    /// A view the source no longer holds is refused from the read seam, before any row of the
    /// page is emitted.
    #[test]
    fn procs_lost_view_is_internal_without_a_block() {
        let source = procs_source();
        let view = procs_view(42, 3);
        let mut backend = FixedBackend::new();
        backend.procs_open.insert(source, Ok(view.clone()));
        let first = (view.id, 0);
        backend
            .procs_read
            .insert(first, Err(QuerySourceError::ViewInvalid));
        let raw = refused_procs(backend, &proc_args(None));
        assert!(is_error(&raw[0].2, Code::Internal));
    }

    /// The open seam keeps its own `procs` budget and `not_found`: an exhausted scan budget is
    /// a pool refusal, an unknown subject is not found.
    #[test]
    fn procs_open_budget_and_not_found_are_their_own_codes() {
        let source = procs_source();
        let mut backend = FixedBackend::new();
        let exhausted = Err(QuerySourceError::Budget(Pool::Procs));
        backend.procs_open.insert(source.clone(), exhausted);
        let raw = refused_procs(backend, &proc_args(None));
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(&raw[0].2).contains("\"pool\":\"procs\""));

        let mut backend = FixedBackend::new();
        let missing = Err(QuerySourceError::NotFound);
        backend.procs_open.insert(source, missing);
        let raw = refused_procs(backend, &proc_args(None));
        assert!(is_error(&raw[0].2, Code::NotFound));
    }

    fn tier_backend() -> FixedBackend {
        let mut backend = FixedBackend::new();
        backend.status.tiers.push(TierInfo {
            name: "hot".to_string(),
            step_ms: 1_000,
            keep_s: 3_600,
            bytes: 0,
            cap_bytes: 0,
        });
        backend
    }

    fn driver_with(limits: ServerLimits, backend: FixedBackend) -> Driver {
        Driver {
            server: Server::new(limits, backend),
            now: 0,
            out: BTreeMap::new(),
            opened: Vec::new(),
            uids: Vec::new(),
        }
    }

    fn series_driver(backend: FixedBackend) -> Driver {
        driver_with(query_limits(), backend)
    }

    /// One refused `series_batch` request: exactly one error REP and no BLOCK.
    fn refuse_series(mut d: Driver, corr: u32, args: &str) -> (Driver, Vec<(u8, u32, Vec<u8>)>) {
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(corr, "series_batch", args));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(
            raw.len(),
            1,
            "a refused series request answers one REP, no BLOCK"
        );
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert!(!check_rep(frame_payload(&raw[0].2), false).expect("REP").ok);
        d.server.finish(id);
        (d, raw)
    }

    /// The open and view-validation seams keep their own wire codes: an unknown source answer
    /// is `not_found`, an exhausted row budget is the `rows` pool, and a view that disagrees
    /// with the request (order, step or width) is internal before any block is planned. No
    /// refusal leaves a cursor or a view reference behind.
    #[test]
    fn series_open_refusals_are_distinct_wire_codes() {
        let (d, raw) = refuse_series(series_driver(tier_backend()), 3, &series_args(None, 1));
        assert!(is_error(&raw[0].2, Code::NotFound));
        assert_clean(&d, "unknown series");

        let mut d = series_driver(tier_backend());
        install_series(&mut d);
        d.server
            .backend_mut()
            .series_open
            .insert(series_request(), Err(QuerySourceError::Budget(Pool::Rows)));
        let (d, raw) = refuse_series(d, 3, &series_args(None, 1));
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(&raw[0].2).contains("\"pool\":\"rows\""));
        assert_clean(&d, "series row budget");

        let mut d = series_driver(tier_backend());
        let mut reversed = series_view();
        reversed.subjects = vec![9, 7];
        d.server
            .backend_mut()
            .series_open
            .insert(series_request(), Ok(reversed));
        let (d, raw) = refuse_series(d, 3, &series_args(None, 1));
        assert!(is_error(&raw[0].2, Code::Internal));
        assert_eq!(
            d.server.backend().released.borrow().as_slice(),
            &[QueryViewId::Series(SeriesViewId(11))]
        );
        assert_clean(&d, "series unordered view");

        let mut d = series_driver(tier_backend());
        let mut wrong_step = series_view();
        wrong_step.step_ms = 2_000;
        d.server
            .backend_mut()
            .series_open
            .insert(series_request(), Ok(wrong_step));
        let (d, raw) = refuse_series(d, 3, &series_args(None, 1));
        assert!(is_error(&raw[0].2, Code::Internal));
        assert_clean(&d, "series wrong step");

        let mut d = series_driver(tier_backend());
        let mut wide = series_view();
        wide.subjects = (0..1_025u64).collect();
        d.server
            .backend_mut()
            .series_open
            .insert(series_request(), Ok(wide));
        let (d, raw) = refuse_series(d, 3, &series_args(None, 1));
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(&raw[0].2).contains("\"pool\":\"rows\""));
        assert_clean(&d, "series wide view");
    }

    /// An unknown cursor is refused before the source is asked, so it opens no view and
    /// leaves no reservation: the answer is one `cursor_invalid` REP.
    #[test]
    fn series_unknown_cursor_opens_no_view() {
        let mut d = series_driver(tier_backend());
        install_series(&mut d);
        let (d, raw) = refuse_series(d, 3, &series_args(Some("c00000000000000ff"), 1));
        assert!(is_error(&raw[0].2, Code::CursorInvalid));
        assert_eq!(d.server.cursor_count(), 0);
        assert_eq!(
            d.server
                .view_references(QueryViewId::Series(SeriesViewId(11))),
            0
        );
        assert!(d.server.backend().released.borrow().is_empty());
        assert_clean(&d, "unknown series cursor");
    }

    /// A view with no first position is an empty page, not a refusal: the reply is one REP and
    /// a complete END with no BLOCK, and the view is released at the end of the turn.
    #[test]
    fn series_empty_view_serves_an_empty_complete_page() {
        let mut d = series_driver(tier_backend());
        install_series(&mut d);
        let mut empty = series_view();
        empty.first = None;
        d.server
            .backend_mut()
            .series_open
            .insert(series_request(), Ok(empty));
        d.server
            .backend_mut()
            .series_group
            .insert((SeriesViewId(11), SeriesPosition(0)), Ok(None));
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "series_batch", &series_args(None, 1)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 2, "an empty page is REP then END with no BLOCK");
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert_eq!(raw[1].0, FrameType::End.code());
        assert_end_ok(&raw[1].2, 0, 0, "complete");
        assert_eq!(
            d.server
                .view_references(QueryViewId::Series(SeriesViewId(11))),
            0
        );
        d.server.finish(id);
        assert_clean(&d, "empty series page");
    }

    /// An empty view that still reports a group at ordinal zero is contradictory and is
    /// refused as internal instead of being served as an empty successful page.
    #[test]
    fn series_empty_view_with_group_at_zero_is_refused() {
        let mut d = series_driver(tier_backend());
        install_series(&mut d);
        let mut empty = series_view();
        empty.first = None;
        d.server
            .backend_mut()
            .series_open
            .insert(series_request(), Ok(empty));
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "series_batch", &series_args(None, 1)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1, "a contradictory view gets one error REP");
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert!(is_error(&raw[0].2, Code::Internal));
        assert_eq!(
            d.server
                .view_references(QueryViewId::Series(SeriesViewId(11))),
            0
        );
        d.server.finish(id);
        assert_clean(&d, "empty series view with ordinal-zero group");
    }

    /// The page planner's refusals keep their own codes: a block bound too small for one
    /// bucket is the `block` pool, an exhausted row budget is the `rows` pool, and a group
    /// the source no longer holds is internal *and* invalidates the pinned view.
    #[test]
    fn series_planner_refusals_keep_their_pool_and_leave_no_view() {
        let mut limits = query_limits();
        limits.probe.max_block_bytes = 1;
        let mut d = driver_with(limits, tier_backend());
        install_series(&mut d);
        let (d, raw) = refuse_series(d, 3, &series_args(None, 1));
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(&raw[0].2).contains("\"pool\":\"block\""));
        assert_clean(&d, "series block budget");

        let mut d = series_driver(tier_backend());
        install_series(&mut d);
        d.server.backend_mut().series_group.insert(
            (SeriesViewId(11), SeriesPosition(0)),
            Err(QuerySourceError::Budget(Pool::Rows)),
        );
        let (d, raw) = refuse_series(d, 3, &series_args(None, 1));
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(&raw[0].2).contains("\"pool\":\"rows\""));
        assert_clean(&d, "series group rows");

        let mut d = series_driver(tier_backend());
        install_series(&mut d);
        d.server.backend_mut().series_group.insert(
            (SeriesViewId(11), SeriesPosition(0)),
            Err(QuerySourceError::ViewInvalid),
        );
        let (d, raw) = refuse_series(d, 3, &series_args(None, 1));
        assert!(is_error(&raw[0].2, Code::Internal));
        assert_eq!(
            d.server.backend().released.borrow().as_slice(),
            &[QueryViewId::Series(SeriesViewId(11))]
        );
        assert_eq!(d.server.cursor_count(), 0);
        assert_clean(&d, "series lost group");
    }

    /// A history block whose data contradicts its plan is refused after the REP, so the caller
    /// sees a clean error END and no BLOCK; the pinned view is released exactly once.
    #[test]
    fn series_block_disagreeing_with_its_plan_ends_with_an_error_after_the_rep() {
        let mut d = series_driver(tier_backend());
        install_series(&mut d);
        let view = series_view();
        d.server.backend_mut().series_read.insert(
            (view.id, SeriesPosition(0), 1),
            Ok(history_data(&view, 9, Aggregation::Last, &[0])),
        );
        let id = d.open(Level::Observe, 1);
        d.ready(id);
        d.send(id, &request(3, "series_batch", &series_args(None, 1)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 2, "REP then an error END, and no BLOCK");
        assert_eq!(raw[0].0, FrameType::Rep.code());
        assert_eq!(raw[1].0, FrameType::End.code());
        assert!(!check_end(frame_payload(&raw[1].2)).expect("END").ok);
        assert!(text(&raw[1].2).contains("\"code\":\"internal\""));
        assert_eq!(
            d.server
                .view_references(QueryViewId::Series(SeriesViewId(11))),
            0
        );
        assert_eq!(
            d.server.backend().released.borrow().as_slice(),
            &[QueryViewId::Series(SeriesViewId(11))]
        );
        d.server.finish(id);
        assert_clean(&d, "series block contradiction");
    }

    /// A fresh page that needs a continuation cursor while the table is full is refused with
    /// the `cursors` pool and releases the view it opened.
    #[test]
    fn series_fresh_page_with_a_full_cursor_table_releases_its_view() {
        let mut d = series_driver(tier_backend());
        install_series(&mut d);
        fill_cursor_slots(&mut d, 0);
        let (mut d, raw) = refuse_series(d, 3, &series_args(None, 1));
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(&raw[0].2).contains("\"pool\":\"cursors\""));
        assert_eq!(
            d.server
                .view_references(QueryViewId::Series(SeriesViewId(11))),
            0
        );
        assert_eq!(
            d.server.backend().released.borrow().as_slice(),
            &[QueryViewId::Series(SeriesViewId(11))]
        );
        assert_eq!(d.server.cursor_count(), MAX_CURSOR_ENTRIES);
        clear_cursor_slots(&mut d);
        assert_clean(&d, "full cursor table on a fresh page");
    }

    /// One row whose reply exceeds the connection's reply bound is an internal refusal: the
    /// page is all-or-nothing, so the probe never truncates the first row silently.
    #[test]
    fn procs_reply_above_the_bound_is_internal_without_a_block() {
        let source = procs_source();
        let view = procs_view(43, 2);
        let mut backend = FixedBackend::new();
        backend.procs_open.insert(source, Ok(view.clone()));
        let mut row = proc_row(10, 10, 1);
        row.cmdline = Some("x".repeat(300));
        backend.procs_read.insert((view.id, 0), Ok(Some(row)));
        let mut limits = ServerLimits::new();
        limits.operator.max_reply_bytes = 256;
        let mut d = driver_with(limits, backend);
        let id = d.open(Level::Operator, 1);
        d.ready(id);
        d.send(
            id,
            &request(3, "procs", &proc_args_page(None, 1, 1, true, &["cmdline"])),
        );
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(
            raw.len(),
            1,
            "an oversized first row answers one REP, no BLOCK"
        );
        assert!(is_error(&raw[0].2, Code::Internal));
        assert_eq!(d.server.view_references(QueryViewId::Procs(view.id)), 0);
        assert_eq!(
            d.server.backend().released.borrow().as_slice(),
            &[QueryViewId::Procs(view.id)]
        );
        d.server.finish(id);
        assert_clean(&d, "oversized procs reply");
    }

    /// A read seam that fails after the open releases the pinned view and reports internal; a
    /// `ViewInvalid` answer would have invalidated it instead.
    #[test]
    fn procs_read_budget_after_open_is_internal_and_releases_the_view() {
        let source = procs_source();
        let view = procs_view(44, 3);
        let mut backend = FixedBackend::new();
        backend.procs_open.insert(source, Ok(view.clone()));
        backend
            .procs_read
            .insert((view.id, 0), Err(QuerySourceError::Budget(Pool::Rows)));
        let mut d = driver_with(ServerLimits::new(), backend);
        let id = d.open(Level::Operator, 1);
        d.ready(id);
        d.send(id, &request(3, "procs", &proc_args(None)));
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(raw.len(), 1);
        assert!(is_error(&raw[0].2, Code::Internal));
        assert_eq!(d.server.view_references(QueryViewId::Procs(view.id)), 0);
        assert_eq!(
            d.server.backend().released.borrow().as_slice(),
            &[QueryViewId::Procs(view.id)]
        );
        d.server.finish(id);
        assert_clean(&d, "procs read budget");
    }

    /// A fresh `procs` page that needs a continuation cursor while the table is full is
    /// refused with the `cursors` pool and releases the view it opened.
    #[test]
    fn procs_fresh_page_with_a_full_cursor_table_releases_its_view() {
        let source = procs_source();
        let view = procs_view(45, 3);
        let mut backend = FixedBackend::new();
        backend.procs_open.insert(source, Ok(view.clone()));
        for index in 0..2u32 {
            let row = proc_row(10 + index, 10, 1);
            backend.procs_read.insert((view.id, index), Ok(Some(row)));
        }
        let mut d = driver_with(ServerLimits::new(), backend);
        fill_cursor_slots(&mut d, 0);
        let id = d.open(Level::Operator, 1);
        d.ready(id);
        d.send(
            id,
            &request(3, "procs", &proc_args_page(None, 2, 1, true, &["cmdline"])),
        );
        d.pump(id, usize::MAX);
        let raw = raw_frames(&d.take_out(id));
        assert_eq!(
            raw.len(),
            1,
            "a full cursor table answers one REP, no BLOCK"
        );
        assert!(is_error(&raw[0].2, Code::Budget));
        assert!(text(&raw[0].2).contains("\"pool\":\"cursors\""));
        assert_eq!(d.server.view_references(QueryViewId::Procs(view.id)), 0);
        assert_eq!(
            d.server.backend().released.borrow().as_slice(),
            &[QueryViewId::Procs(view.id)]
        );
        assert_eq!(d.server.cursor_count(), MAX_CURSOR_ENTRIES);
        d.server.finish(id);
        clear_cursor_slots(&mut d);
        assert_clean(&d, "full cursor table on a fresh procs page");
    }
}
