//! The production backend: answers from the turn's immutable published tick only.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};

use hostobs_kernel::fs::{Fs, RealFs};
use hostobs_kernel::resource_limits as slice;
use hostobs_kernel::Bounds;
use hostobs_model::identity::CgroupKey;
use hostobs_proto::dict::Entry;
use hostobs_proto::frame::{Column, Row};

use hostobs_serve::backend::{
    AnnotateArgs, AnnotateCtxKey, AnnotateKind, AnnotateOutcome, AnnotateRefusal, AnnotateReply,
    Backend, BackendError, EventCtxKeyView, EventItem, EventKindView, EventOutcomeView,
    EventPeerView, EventWindow, EventsArgs, Identity, PageRefusal, SpanEnd, SpanItem, SpanWindow,
    SpansArgs, StatusInfo, TickData, TickInfo,
};
use hostobs_serve::conn::{CgroupKey as PeerCgroupKey, Peer};
use hostobs_serve::hub::ConnId;
use hostobs_serve::resource_limits::{
    CpuFacts, CpuMaxFacts, Fact, LimitsArgs, LimitsFacts, LimitsRefusal, MemoryFacts, PsiDomain,
    PsiFacts, PsiWindow, SliceRow,
};
use hostobs_serve::selection::{Sel, Selection};
use hostobs_store::annotate::{AnnotateError, Annotator, Caller, EventRequest, EventSink};
use hostobs_store::error::StoreError;
use hostobs_store::events::{
    CtxKey, Event, EventCgroupKey, EventKind, EventPeer, EventRing, Outcome,
};
use hostobs_store::store::Store;
use hostobs_store::tier::{AppendOutcome, Evicted, TierNote};

use crate::sampler::{Published, Tick};
use crate::systemd::{Resolution, ResolvedUnit, UnitResolver};

/// The production backend over one immutable sampler publication.
pub struct ProbeBackend {
    identity: Identity,
    published: Arc<Published>,
    tick: Arc<Tick>,
    now_ns: u64,
    store: Store,
    annotator: Annotator,
    append_clock: Box<dyn Fn() -> u64 + Send + Sync>,
    append_failed: bool,
    eviction_failed: bool,
    host_facts: HostFacts,
    limits_resolutions: Mutex<LimitsResolutions>,
}

impl ProbeBackend {
    /// Start on the published seq-0 state.
    #[must_use]
    pub fn new(
        identity: Identity,
        published: Arc<Published>,
        store: Store,
        annotator: Annotator,
        host_facts: HostFacts,
        append_clock: impl Fn() -> u64 + Send + Sync + 'static,
    ) -> ProbeBackend {
        let tick = published.load();
        ProbeBackend {
            identity,
            published,
            tick,
            now_ns: 0,
            store,
            annotator,
            host_facts,
            limits_resolutions: Mutex::new(LimitsResolutions::default()),
            append_clock: Box::new(append_clock),
            append_failed: false,
            eviction_failed: false,
        }
    }

    /// Load this turn's tick and set its clock; true when the sequence advanced.
    pub fn begin_turn(&mut self, now_ns: u64) -> bool {
        let tick = self.published.load();
        let fresh = tick.seq() > self.tick.seq();
        self.tick = tick;
        self.now_ns = now_ns;
        fresh
    }
}

struct TimedEventSink<'a> {
    store: &'a mut Store,
    clock: &'a (dyn Fn() -> u64 + Send + Sync),
    append_failed: &'a mut bool,
    eviction_failed: &'a mut bool,
}

impl EventSink for TimedEventSink<'_> {
    fn record_event(
        &mut self,
        event: &Event,
        payload: &[u8],
        real_ns: i64,
    ) -> Result<AppendOutcome, StoreError> {
        let started = (self.clock)();
        let result = self.store.record_event(event, payload, real_ns);
        let elapsed_ns = (self.clock)().saturating_sub(started);
        if let Some(line) =
            append_failure_line(self.append_failed, result.as_ref().err(), elapsed_ns)
        {
            eprintln!("{line}");
        }
        if let Ok(outcome) = &result {
            if let Some(line) =
                eviction_failure_line(self.eviction_failed, failed_eviction_note(&outcome.evicted))
            {
                eprintln!("{line}");
            }
            if let Some(line) = seal_stall_line(outcome.sealed.as_deref(), elapsed_ns) {
                eprintln!("{line}");
            }
        }
        result
    }
}

fn append_failure_line(
    append_failed: &mut bool,
    error: Option<&StoreError>,
    elapsed_ns: u64,
) -> Option<String> {
    let elapsed_ms = elapsed_ns / 1_000_000;
    match (error, *append_failed) {
        (Some(error), false) => {
            *append_failed = true;
            Some(format!(
                "hostobs-probe: events append started failing: {error} after {elapsed_ms} ms"
            ))
        }
        (Some(_), true) => None,
        (None, true) => {
            *append_failed = false;
            Some(format!(
                "hostobs-probe: events append succeeded again after {elapsed_ms} ms"
            ))
        }
        (None, false) => None,
    }
}

fn failed_eviction_note(evicted: &Evicted) -> Option<&TierNote> {
    evicted
        .notes
        .iter()
        .find(|note| note.reason.contains("could not be removed"))
}

fn eviction_failure_line(eviction_failed: &mut bool, note: Option<&TierNote>) -> Option<String> {
    match (note, *eviction_failed) {
        (Some(note), false) => {
            *eviction_failed = true;
            Some(format!(
                "hostobs-probe: events eviction started failing: {}",
                note.reason
            ))
        }
        (Some(_), true) => None,
        (None, true) => {
            *eviction_failed = false;
            Some(String::from(
                "hostobs-probe: events eviction succeeded again",
            ))
        }
        (None, false) => None,
    }
}

fn inferred_end_failure_line(failed: usize) -> Option<String> {
    (failed > 0).then(|| {
        format!("hostobs-probe: could not store {failed} inferred event end(s) on connection close")
    })
}

fn seal_failure_line(error: Option<StoreError>) -> Option<String> {
    error.map(|error| {
        format!(
            "hostobs-probe: could not seal the store on stop: {error}; the records written since the last seal stay in an unsealed segment"
        )
    })
}

fn event_peer(peer: &Peer) -> EventPeer {
    let comm = peer.comm.as_ref().and_then(|comm| {
        (!comm.is_empty()
            && comm.len() <= 15
            && !comm
                .chars()
                .any(|character| character <= '\u{1f}' || character == '\u{7f}'))
        .then(|| comm.clone())
    });
    let cgroup = peer.cgroup.and_then(|key: PeerCgroupKey| {
        (key.dev != 0 && key.inode != 0).then_some(EventCgroupKey {
            dev: key.dev,
            inode: key.inode,
        })
    });
    EventPeer {
        pid: peer.pid.filter(|pid| *pid != 0),
        comm,
        cgroup,
    }
}

fn event_request(args: &AnnotateArgs) -> EventRequest {
    let kind = match args.kind {
        AnnotateKind::Begin => EventKind::Begin,
        AnnotateKind::End => EventKind::End,
        AnnotateKind::Point => EventKind::Point,
    };
    let outcome = args.outcome.map(|outcome| match outcome {
        AnnotateOutcome::Ok => Outcome::Ok,
        AnnotateOutcome::Fail => Outcome::Fail,
        AnnotateOutcome::Error => Outcome::Error,
        AnnotateOutcome::Skipped => Outcome::Skipped,
        AnnotateOutcome::Cancelled => Outcome::Cancelled,
        AnnotateOutcome::Timeout => Outcome::Timeout,
        AnnotateOutcome::Abandoned => Outcome::Abandoned,
    });
    let ctx = args
        .ctx
        .iter()
        .map(|(key, value)| {
            let key = match key {
                AnnotateCtxKey::Run => CtxKey::Run,
                AnnotateCtxKey::Lane => CtxKey::Lane,
                AnnotateCtxKey::Candidate => CtxKey::Candidate,
                AnnotateCtxKey::Txn => CtxKey::Txn,
                AnnotateCtxKey::Session => CtxKey::Session,
            };
            (key, value.clone())
        })
        .collect();
    EventRequest {
        kind,
        name: args.name.clone(),
        key: args.key.clone(),
        ctx,
        outcome,
        code: args.code.clone(),
        attrs: args.attrs.clone(),
        idempotency: args.idempotency.clone(),
    }
}

fn annotate_refusal(error: AnnotateError) -> AnnotateRefusal {
    match error {
        AnnotateError::RateLimited { retry_after_ms } => {
            AnnotateRefusal::RateLimited { retry_after_ms }
        }
        AnnotateError::Budget => AnnotateRefusal::Budget,
        AnnotateError::SpanUnknown => AnnotateRefusal::SpanUnknown,
        AnnotateError::Internal => AnnotateRefusal::Internal,
    }
}

hostobs_serve::unavailable_query_backend!(
    ProbeBackend,
    hostobs_serve::codes::Pool::Rows,
    hostobs_serve::codes::Pool::Procs
);

/// The cgroup mount systemd's absolute `ControlGroup` paths are relative to (WIRE §4.13).
///
/// `ControlGroup` is by definition the path below the cgroup mount, so the slice facts are
/// read at `CGROUP_MOUNT<ControlGroup>` and nowhere else: `probe.cgroup_root` is the *sampler's*
/// subtree root (PROBE-PROCESS.md §(g) lets it be a subtree or a fixture tree), and re-rooting
/// systemd's absolute paths under it makes a healthy slice answer `unsupported` for six files
/// that exist.
pub const CGROUP_MOUNT: &str = "/sys/fs/cgroup";

/// The host-fact seams `resource-limits/1` reads through.
///
/// Its production value is systemd's own client, the real cgroup tree and the configured
/// fragment roots; an integration test substitutes a canned [`UnitResolver`] and an in-memory
/// [`Fs`], so no test needs the host's systemd or its cgroup tree.
pub struct HostFacts {
    /// The unit resolver (systemd's own client in production).
    pub resolver: Box<dyn UnitResolver + Send>,
    /// The filesystem the slice files are read through (the real tree, or a fixture).
    pub fs: Box<dyn Fs + Send>,
    /// The authored systemd fragment roots from the required configuration list.
    pub authored_fragment_roots: Vec<PathBuf>,
}

impl HostFacts {
    /// A backend with no host-fact reader: every `resource-limits` request is refused
    /// `internal`, the same answer the serve crate's inherited body gives.
    ///
    /// This exists for a test or a build that has no resolver; it states the refusal
    /// explicitly instead of answering an invented fact set.
    #[must_use]
    pub fn refusing() -> HostFacts {
        HostFacts {
            resolver: Box::new(RefusingResolver),
            fs: Box::new(RealFs::new()),
            authored_fragment_roots: Vec::new(),
        }
    }
}

struct RefusingResolver;

impl UnitResolver for RefusingResolver {
    fn show(&self, _unit: &str) -> Result<Resolution, LimitsRefusal> {
        Err(LimitsRefusal::Internal)
    }
}

/// The resolutions one published tick has already paid for (`D-HOB126-1`, HOB-126).
///
/// The owning tick is compared by sequence, never by wall-clock time: a lookup under the
/// same sequence reuses the answer the bounded resolver gave, and a lookup under a new
/// sequence starts an empty cache. Refusals are kept like successes, so a retry loop naming
/// one unit cannot multiply the `systemctl show` children either. The map is capped at
/// [`MAX_CACHED_UNITS`]: past it an answer is paid for and returned, but not kept.
#[derive(Default)]
struct LimitsResolutions {
    tick: u64,
    units: BTreeMap<String, Result<ResolvedUnit, LimitsRefusal>>,
}

/// The most distinct unit names one published tick's cache keeps (`D-HOB126-1`).
///
/// WIRE §4.13 bounds one name at `MAX_UNIT_BYTES` (256 B, `crates/serve/src/resource_limits.rs`)
/// and the observer level admits `max_connections` 128 (`crates/serve/src/limits.rs`); one hot
/// name per live observer is the distinct-name set this cache exists for, so 128 × 256 B plus
/// the entry overhead stays near 40 KiB — a fraction of the observer level's 320 KiB control
/// queue. A walk past this cap is churn, and churn is HOB-133's meter, not something this map
/// should grow for.
pub const MAX_CACHED_UNITS: usize = 128;

impl LimitsResolutions {
    /// The answer kept for `unit` while `tick` still owns this cache.
    fn get(&self, tick: u64, unit: &str) -> Option<Result<ResolvedUnit, LimitsRefusal>> {
        if self.tick != tick {
            return None;
        }
        self.units.get(unit).cloned()
    }

    /// Keep `resolution` for the rest of `tick`; a newer tick starts an empty cache.
    ///
    /// A full cache stops caching: the answer still goes to the caller, it is just not kept,
    /// so the map cannot grow with the number of distinct names in a tick. Nothing is evicted
    /// to make room, so a name this tick already answered from the cache keeps that answer.
    fn store(&mut self, tick: u64, unit: &str, resolution: Result<ResolvedUnit, LimitsRefusal>) {
        if self.tick != tick {
            self.units.clear();
            self.tick = tick;
        }
        if !self.units.contains_key(unit) && self.units.len() >= MAX_CACHED_UNITS {
            return;
        }
        self.units.insert(unit.to_owned(), resolution);
    }
}

fn lock_limits(cache: &Mutex<LimitsResolutions>) -> MutexGuard<'_, LimitsResolutions> {
    // The guarded value is a map of plain values, never half-written; a poisoned lock is
    // recovered the same way `Published` recovers its one pointer.
    cache.lock().unwrap_or_else(PoisonError::into_inner)
}

/// Resolve one unit for this published tick, asking the bounded resolver once.
fn resolution_for(
    host_facts: &HostFacts,
    cache: &Mutex<LimitsResolutions>,
    tick: u64,
    unit: &str,
) -> Result<ResolvedUnit, LimitsRefusal> {
    if let Some(resolution) = lock_limits(cache).get(tick, unit) {
        return resolution;
    }
    let resolved = host_facts.resolver.show(unit).and_then(|resolution| {
        crate::systemd::resolve(&resolution, &host_facts.authored_fragment_roots)
    });
    lock_limits(cache).store(tick, unit, resolved.clone());
    resolved
}

/// The answer to one `resource-limits/1` request for a cache that has not answered for this
/// unit yet: resolve the unit, then read the facts of the slices that enclose it (WIRE §4.13).
///
/// The unit is resolved before any cgroup file is read, and a chain that cannot be
/// established is the resolver's own [`LimitsRefusal`] — never a guessed fact set. This entry
/// point exists for `bins/probe/tests/resource_limits.rs`, which drives the refusals through
/// a canned resolver; the serving path answers through `limits_facts_cached`. Both go through
/// `resolution_for`, so there is one resolution path, and this call keeps its own throwaway
/// cache: it can neither see nor change a backend's tick cache.
///
/// # Errors
///
/// [`LimitsRefusal::UnitUnresolvable`], [`LimitsRefusal::UnitNotLoaded`],
/// [`LimitsRefusal::UnitNotRunning`], [`LimitsRefusal::CgroupPathNotAbsolute`] or
/// [`LimitsRefusal::Internal`].
pub fn limits_facts(host_facts: &HostFacts, unit: &str) -> Result<LimitsFacts, LimitsRefusal> {
    // Sequence 0 is the published state before the first tick; a fresh map has no answer for
    // any name, so this is the answer a tick's first request gets.
    let cache = Mutex::new(LimitsResolutions::default());
    limits_facts_cached(host_facts, &cache, 0, unit)
}

/// One request's fact set: the slice reads happen for every request, cached or not.
fn answer_with(host_facts: &HostFacts, unit: &str, resolved: &ResolvedUnit) -> LimitsFacts {
    LimitsFacts {
        unit: unit.to_owned(),
        control_group: resolved.control_group.clone(),
        slices: slice_rows(host_facts, &resolved.control_group),
    }
}

/// The resolution of `unit` for this tick, reused while the tick lasts.
fn limits_facts_cached(
    host_facts: &HostFacts,
    cache: &Mutex<LimitsResolutions>,
    tick: u64,
    unit: &str,
) -> Result<LimitsFacts, LimitsRefusal> {
    let resolved = resolution_for(host_facts, cache, tick, unit)?;
    Ok(answer_with(host_facts, unit, &resolved))
}

fn slice_rows(host_facts: &HostFacts, control_group: &str) -> Vec<SliceRow> {
    slice::slice_ancestors(control_group)
        .into_iter()
        .map(|ancestor| {
            let facts = slice::read_slice(
                host_facts.fs.as_ref(),
                Path::new(CGROUP_MOUNT),
                &ancestor.control_group,
                Bounds::POLICY,
            );
            SliceRow {
                unit: ancestor.unit,
                control_group: ancestor.control_group,
                memory: MemoryFacts {
                    current: limits_fact(facts.memory.current),
                    max: limits_fact(facts.memory.max),
                    high: limits_fact(facts.memory.high),
                },
                cpu: CpuFacts {
                    max: CpuMaxFacts {
                        quota: limits_fact(facts.cpu_max.quota),
                        period: limits_fact(facts.cpu_max.period),
                    },
                },
                psi: PsiFacts {
                    cpu: limits_domain(facts.psi.cpu),
                    memory: limits_domain(facts.psi.memory),
                },
            }
        })
        .collect()
}

/// One kernel leaf as the wire's leaf: the state vocabulary is the kernel's, so this
/// copies variant for variant and invents nothing.
fn limits_fact(leaf: slice::Fact) -> Fact {
    match leaf.state {
        slice::FactState::Value => match leaf.value {
            slice::FactValue::U64(value) => Fact::u64(value),
            slice::FactValue::F64(value) => Fact::f64(value),
            slice::FactValue::Max => Fact::max(),
            // A `value` state without a value cannot arise; `unknown` keeps it a state.
            slice::FactValue::Null => Fact::unknown(),
        },
        slice::FactState::Unsupported => Fact::unsupported(),
        slice::FactState::NotImplemented => Fact::not_implemented(),
        slice::FactState::Unknown => Fact::unknown(),
    }
}

fn limits_domain(domain: slice::PsiDomain) -> PsiDomain {
    PsiDomain {
        some: limits_window(domain.some),
        full: limits_window(domain.full),
    }
}

fn limits_window(window: slice::PsiWindow) -> PsiWindow {
    PsiWindow {
        avg10: limits_fact(window.avg10),
        avg60: limits_fact(window.avg60),
        avg300: limits_fact(window.avg300),
    }
}

impl Backend for ProbeBackend {
    fn resource_limits(&self, args: &LimitsArgs) -> Result<LimitsFacts, LimitsRefusal> {
        limits_facts_cached(
            &self.host_facts,
            &self.limits_resolutions,
            self.tick.seq(),
            &args.unit,
        )
    }

    fn identity(&self) -> Identity {
        self.identity.clone()
    }

    fn status(&self) -> StatusInfo {
        let header = &self.tick.data().header;
        StatusInfo {
            started_real_ns: self.published.started_real_ns(),
            uptime_ms: self.now_ns.saturating_sub(self.published.started_mono_ns()) / 1_000_000,
            tick: TickInfo {
                seq: header.seq,
                last_mono_ns: header.mono_end_ns,
                scan_ms: self.tick.scan_ms(),
            },
            clients: Vec::new(),
            dropped_blocks: 0,
            tiers: Vec::new(),
        }
    }

    fn current(&self, selection: &Selection, max_rows: u32) -> Result<TickData, BackendError> {
        if self.tick.seq() == 0 {
            return Err(BackendError::Unavailable);
        }
        let data = self.tick.data();
        let limit = usize::try_from(max_rows).unwrap_or(usize::MAX);
        let scan_required = selection
            .entities()
            .iter()
            .any(|selector| matches!(selector, Sel::Prefix(_) | Sel::All));
        let mut resolved = BTreeSet::new();
        for selector in selection.entities() {
            let row_index = match selector {
                Sel::Inc(inc) => self.tick.row_for_inc(*inc),
                Sel::CgroupId { dev, inode } => CgroupKey::new(*dev, *inode)
                    .ok()
                    .and_then(|key| self.tick.row_for_key(key)),
                Sel::Path(path) => self.tick.row_for_label(path),
                Sel::Prefix(_) | Sel::All => None,
            };
            if let Some(row_index) = row_index {
                resolved.insert(row_index);
                if resolved.len() > limit {
                    return Err(BackendError::TooManyRows);
                }
            }
        }
        if scan_required {
            for (row_index, row) in data.rows.iter().enumerate() {
                let Some(Entry::Entity { label, .. }) = data.entries.get(row.ent as usize) else {
                    continue;
                };
                if selection
                    .entities()
                    .iter()
                    .any(|selector| matches_scan_selector(selector, label))
                    && resolved.insert(row_index)
                    && resolved.len() > limit
                {
                    return Err(BackendError::TooManyRows);
                }
            }
        }
        let resolved: Vec<(usize, u32)> = resolved
            .into_iter()
            .filter_map(|row_index| {
                data.rows
                    .get(row_index)
                    .map(|row| (row_index, row.t_off_us))
            })
            .collect();

        let entity_count = u32::try_from(resolved.len()).unwrap_or(u32::MAX);
        let mut entries =
            Vec::with_capacity(resolved.len().saturating_add(selection.metrics().len()));
        let mut rows = Vec::with_capacity(resolved.len());
        for (index, (row_index, t_off_us)) in resolved.iter().copied().enumerate() {
            let ent = u32::try_from(index).unwrap_or(u32::MAX);
            let original = data.rows.get(row_index).map_or(u32::MAX, |row| row.ent);
            if let Some(entity @ Entry::Entity { .. }) = data.entries.get(original as usize) {
                entries.push(entity.clone());
            }
            rows.push(Row { ent, t_off_us });
        }

        let mut columns = Vec::new();
        for name in selection.metrics() {
            let Some((metric_entry, column)) = self.tick.metric_column(name) else {
                continue;
            };
            let Some(Entry::Metric { facts, .. }) = data.entries.get(metric_entry as usize) else {
                continue;
            };
            entries.push(Entry::Metric {
                facts: *facts,
                name: name.clone(),
            });
            let metric =
                entity_count.saturating_add(u32::try_from(columns.len()).unwrap_or(u32::MAX));
            let values = resolved
                .iter()
                .map(|(row, _)| column.values.get(*row).copied().unwrap_or(0))
                .collect();
            let quality = resolved
                .iter()
                .map(|(row, _)| {
                    column
                        .quality
                        .get(*row)
                        .copied()
                        .unwrap_or(hostobs_model::quality::Quality::Absent.code())
                })
                .collect();
            columns.push(Column {
                metric,
                value_type: column.value_type,
                kind: column.kind,
                values,
                quality,
            });
        }
        Ok(TickData {
            header: data.header.clone(),
            entries,
            rows,
            columns,
        })
    }

    fn annotate(
        &mut self,
        conn: ConnId,
        peer: &Peer,
        args: &AnnotateArgs,
    ) -> Result<AnnotateReply, AnnotateRefusal> {
        let real_ns = real_at(&self.published, self.now_ns).ok_or(AnnotateRefusal::Internal)?;
        let request = event_request(args);
        let mut sink = TimedEventSink {
            store: &mut self.store,
            clock: self.append_clock.as_ref(),
            append_failed: &mut self.append_failed,
            eviction_failed: &mut self.eviction_failed,
        };
        let caller = Caller {
            conn: u64::from(conn.0),
            uid: peer.uid,
            peer: event_peer(peer),
        };
        self.annotator
            .annotate(&mut sink, caller, &request, self.now_ns, real_ns)
            .map(|reply| AnnotateReply {
                t_mono_ns: reply.t_mono_ns,
                span: reply.span,
            })
            .map_err(annotate_refusal)
    }

    fn events(&mut self, args: &EventsArgs) -> Result<EventWindow, PageRefusal> {
        let ring = self.store.events().ring();
        let retained = ranked_events(ring, args.cursor.as_deref(), args.limit, |event| {
            event.real_ns >= args.from_real_ns
                && event.real_ns < args.to_real_ns
                && (args.names.is_empty() || args.names.iter().any(|name| name == &event.name))
        })?;
        let items = retained
            .into_iter()
            .map(|((_, ordinal), event)| event_item_view(ordinal, event))
            .collect::<Result<Vec<_>, _>>()?;
        Ok(EventWindow {
            items,
            oldest_real_ns: ring.oldest_real_ns(),
            displaced: ring.displaced(),
            started_real_ns: self.published.started_real_ns(),
        })
    }

    fn spans(&mut self, args: &SpansArgs) -> Result<SpanWindow, PageRefusal> {
        let ring = self.store.events().ring();
        let window = spans_from_ring(ring, args)?;
        Ok(SpanWindow {
            items: window.items,
            oldest_real_ns: ring.oldest_real_ns(),
            displaced: ring.displaced(),
            started_real_ns: self.published.started_real_ns(),
        })
    }

    fn connection_closed(&mut self, conn: ConnId) {
        let Some(real_ns) = real_at(&self.published, self.now_ns) else {
            let failed = self.annotator.forget_connection(u64::from(conn.0));
            if let Some(line) = inferred_end_failure_line(failed) {
                eprintln!("{line}");
            }
            return;
        };
        let mut sink = TimedEventSink {
            store: &mut self.store,
            clock: self.append_clock.as_ref(),
            append_failed: &mut self.append_failed,
            eviction_failed: &mut self.eviction_failed,
        };
        let failed =
            self.annotator
                .connection_closed(&mut sink, u64::from(conn.0), self.now_ns, real_ns);
        if let Some(line) = inferred_end_failure_line(failed) {
            eprintln!("{line}");
        }
    }

    /// The stop path finished every connection: seal the store, so the records this process
    /// wrote (the inferred ends of the last turn included) reach a sealed segment.
    fn stopped(&mut self) {
        if let Some(line) = seal_failure_line(self.store.seal_all().err()) {
            eprintln!("{line}");
        }
    }
}

struct SpanSelection {
    items: Vec<SpanItem>,
}

fn spans_from_ring(ring: &EventRing, args: &SpansArgs) -> Result<SpanSelection, PageRefusal> {
    spans_from_events(
        args,
        ring.displaced(),
        || ring.with_ordinals(),
        #[cfg(test)]
        &mut 0,
    )
}

fn spans_from_events<'a, I>(
    args: &SpansArgs,
    displaced: u64,
    mut with_ordinals: impl FnMut() -> I,
    #[cfg(test)] materialized: &mut usize,
) -> Result<SpanSelection, PageRefusal>
where
    I: Iterator<Item = (u64, &'a Event)>,
{
    let retained = ranked_events_from_iter(
        &mut with_ordinals,
        displaced,
        args.cursor.as_deref(),
        args.limit,
        |event| {
            event.kind == EventKind::Begin
                && event.real_ns >= args.from_real_ns
                && event.real_ns < args.to_real_ns
                && (args.names.is_empty() || args.names.iter().any(|name| name == &event.name))
                && args.ctx.iter().all(|(key, value)| {
                    let store_key = match key {
                        EventCtxKeyView::Run => CtxKey::Run,
                        EventCtxKeyView::Lane => CtxKey::Lane,
                        EventCtxKeyView::Candidate => CtxKey::Candidate,
                        EventCtxKeyView::Txn => CtxKey::Txn,
                        EventCtxKeyView::Session => CtxKey::Session,
                    };
                    event.ctx.get(&store_key) == Some(value)
                })
        },
    )?;
    let selected_spans = retained
        .iter()
        .map(|(_, begin)| begin.span)
        .collect::<BTreeSet<_>>();
    let matching_ends = matching_span_ends(with_ordinals(), &selected_spans);
    let mut items = Vec::with_capacity(retained.len());
    for ((_, ordinal), begin) in retained {
        let end = matching_ends.get(&begin.span).copied();
        let begin_view = event_item_view(ordinal, begin)?;
        let (end, duration_ns) = if let Some((end_ordinal, event)) = end {
            let event = event_item_view(end_ordinal, event)?;
            let duration_ns = span_duration_ns(begin.real_ns, event.real_ns);
            (
                Some(SpanEnd {
                    t_mono_ns: event.t_mono_ns,
                    real_ns: event.real_ns,
                    outcome: event.outcome.ok_or(PageRefusal::Internal)?,
                    code: event.code,
                    attrs: event.attrs,
                    inferred: event.inferred,
                }),
                duration_ns,
            )
        } else {
            (None, None)
        };
        #[cfg(test)]
        {
            *materialized += 1;
        }
        items.push(SpanItem {
            ordinal,
            span: begin.span,
            name: begin_view.name,
            key: begin_view.key,
            issuer: begin_view.issuer,
            peer: begin_view.peer,
            ctx: begin_view.ctx,
            attrs: begin_view.attrs,
            t_mono_ns: begin_view.t_mono_ns,
            real_ns: begin.real_ns,
            end,
            duration_ns,
        });
    }
    Ok(SpanSelection { items })
}

type RankedEvent<'a> = ((u64, u64), &'a Event);

fn matching_span_ends<'a>(
    events: impl Iterator<Item = (u64, &'a Event)>,
    selected_spans: &BTreeSet<u64>,
) -> BTreeMap<u64, (u64, &'a Event)> {
    let mut matching = BTreeMap::new();
    for (ordinal, event) in events {
        if event.kind == EventKind::End && selected_spans.contains(&event.span) {
            matching.entry(event.span).or_insert((ordinal, event));
        }
    }
    matching
}

fn ranked_events<'a>(
    ring: &'a EventRing,
    cursor: Option<&str>,
    limit: u32,
    include: impl Fn(&Event) -> bool,
) -> Result<Vec<RankedEvent<'a>>, PageRefusal> {
    ranked_events_from_iter(
        &mut || ring.with_ordinals(),
        ring.displaced(),
        cursor,
        limit,
        include,
    )
}

fn ranked_events_from_iter<'a, I>(
    with_ordinals: &mut impl FnMut() -> I,
    displaced: u64,
    cursor: Option<&str>,
    limit: u32,
    include: impl Fn(&Event) -> bool,
) -> Result<Vec<RankedEvent<'a>>, PageRefusal>
where
    I: Iterator<Item = (u64, &'a Event)>,
{
    let cursor_ordinal = cursor
        .map(|cursor| {
            cursor
                .rsplit(':')
                .next()
                .and_then(|ordinal| ordinal.parse::<u64>().ok())
                .ok_or(PageRefusal::CursorInvalid)
        })
        .transpose()?;
    if cursor_ordinal.is_some_and(|ordinal| ordinal < displaced) {
        return Err(PageRefusal::CursorInvalid);
    }
    let cursor_key = if let Some(ordinal) = cursor_ordinal {
        let event = with_ordinals()
            .find_map(|(found, event)| (found == ordinal).then_some(event))
            .ok_or(PageRefusal::CursorInvalid)?;
        Some((
            u64::try_from(event.t_mono_ns).map_err(|_| PageRefusal::Internal)?,
            ordinal,
        ))
    } else {
        None
    };
    let count = usize::try_from(limit)
        .unwrap_or(usize::MAX)
        .saturating_add(1);
    let mut retained: Vec<RankedEvent<'a>> = Vec::with_capacity(count);
    for (ordinal, event) in with_ordinals() {
        if !include(event) {
            continue;
        }
        let key = (
            u64::try_from(event.t_mono_ns).map_err(|_| PageRefusal::Internal)?,
            ordinal,
        );
        if cursor_key.is_some_and(|cursor| key < cursor) {
            continue;
        }
        let position = retained
            .binary_search_by_key(&key, |(held_key, _): &((u64, u64), &Event)| *held_key)
            .unwrap_or_else(|position| position);
        if position < count {
            retained.insert(position, (key, event));
            if retained.len() > count {
                retained.pop();
            }
        }
    }
    Ok(retained)
}

fn event_item_view(ordinal: u64, event: &Event) -> Result<EventItem, PageRefusal> {
    let kind = match event.kind {
        EventKind::Begin => EventKindView::Begin,
        EventKind::End => EventKindView::End,
        EventKind::Point => EventKindView::Point,
    };
    let outcome = event.outcome.map(|outcome| match outcome {
        Outcome::Ok => EventOutcomeView::Ok,
        Outcome::Fail => EventOutcomeView::Fail,
        Outcome::Error => EventOutcomeView::Error,
        Outcome::Skipped => EventOutcomeView::Skipped,
        Outcome::Cancelled => EventOutcomeView::Cancelled,
        Outcome::Timeout => EventOutcomeView::Timeout,
        Outcome::Abandoned => EventOutcomeView::Abandoned,
    });
    let ctx = event
        .ctx
        .iter()
        .map(|(key, value)| {
            let key = match key {
                CtxKey::Run => EventCtxKeyView::Run,
                CtxKey::Lane => EventCtxKeyView::Lane,
                CtxKey::Candidate => EventCtxKeyView::Candidate,
                CtxKey::Txn => EventCtxKeyView::Txn,
                CtxKey::Session => EventCtxKeyView::Session,
            };
            (key, value.clone())
        })
        .collect();
    let peer = event
        .peer
        .as_ref()
        .map_or_else(EventPeerView::default, |peer| EventPeerView {
            pid: peer.pid.filter(|pid| *pid != 0),
            comm: peer.comm.clone(),
            cgroup: peer
                .cgroup
                .and_then(|key| (key.dev != 0 || key.inode != 0).then_some((key.dev, key.inode))),
        });
    let t_mono_ns = u64::try_from(event.t_mono_ns).map_err(|_| PageRefusal::Internal)?;
    Ok(EventItem {
        ordinal,
        kind,
        name: event.name.clone(),
        key: event.key.clone(),
        ctx,
        outcome,
        code: event.code.clone(),
        attrs: event.attrs.clone(),
        t_mono_ns,
        real_ns: event.real_ns,
        issuer: event.issuer.clone(),
        peer,
        span: (event.kind != EventKind::Point).then_some(event.span),
        inferred: event.inferred,
    })
}

fn real_at(published: &Published, now_ns: u64) -> Option<i64> {
    let elapsed = now_ns.checked_sub(published.started_mono_ns())?;
    let elapsed = i64::try_from(elapsed).ok()?;
    published.started_real_ns().checked_add(elapsed)
}

fn span_duration_ns(begin_real_ns: i64, end_real_ns: i64) -> Option<u64> {
    end_real_ns
        .checked_sub(begin_real_ns)
        .and_then(|duration| u64::try_from(duration).ok())
}

fn seal_stall_line(sealed: Option<&str>, elapsed_ns: u64) -> Option<String> {
    sealed.map(|name| {
        let elapsed_ms = elapsed_ns / 1_000_000;
        format!(
            "hostobs-probe: events segment {name} sealed, the append stalled the server turn {elapsed_ms} ms"
        )
    })
}

fn matches_scan_selector(selector: &Sel, label: &str) -> bool {
    match selector {
        Sel::Inc(_) | Sel::CgroupId { .. } | Sel::Path(_) => false,
        Sel::Prefix(prefix) => label.as_bytes().starts_with(prefix.as_bytes()),
        Sel::All => true,
    }
}

impl hostobs_serve::backend::Turn for ProbeBackend {
    fn begin_turn(&mut self, now_ns: u64) -> bool {
        ProbeBackend::begin_turn(self, now_ns)
    }
}

#[cfg(test)]
mod tests {
    use super::{
        append_failure_line, eviction_failure_line, failed_eviction_note,
        inferred_end_failure_line, real_at, seal_failure_line, seal_stall_line, span_duration_ns,
        spans_from_events,
    };
    use crate::sampler::Published;
    use hostobs_store::error::StoreError;
    use hostobs_store::events::{Event, EventKind, Outcome};
    use hostobs_store::tier::{Evicted, TierNote};
    use std::cell::Cell;

    #[test]
    fn real_time_is_startup_wall_time_plus_checked_monotonic_elapsed() {
        let published = Published::new(100, 1_000);
        assert_eq!(real_at(&published, 250), Some(1_150));
        assert_eq!(real_at(&published, 99), None);
        assert_eq!(real_at(&Published::new(0, i64::MAX), 1), None);
    }

    #[test]
    fn a_negative_span_duration_is_none_and_does_not_panic() {
        assert_eq!(span_duration_ns(20, 10), None);
        assert_eq!(span_duration_ns(10, 20), Some(10));
    }

    #[test]
    fn spans_boundary_uses_two_bounded_passes_and_materializes_only_the_page_and_lookahead() {
        let mut events = Vec::new();
        for span in 1..=128 {
            let mut begin = Event::new(EventKind::Begin, "span.test", None, "uid:1", 1, None)
                .expect("valid begin");
            begin.span = span;
            begin.real_ns = 10 + i64::try_from(span).expect("span fits");
            events.push(begin);
            let mut end = Event::new(
                EventKind::End,
                "span.test",
                None,
                "uid:1",
                1,
                Some(Outcome::Ok),
            )
            .expect("valid end");
            end.span = span;
            end.real_ns = 20 + i64::try_from(span).expect("span fits");
            events.push(end);
        }
        let passes = Cell::new(0);
        let visits = Cell::new(0);
        let materialized = &mut 0;
        let selected = spans_from_events(
            &hostobs_serve::args::SpansArgs {
                from_real_ns: 0,
                to_real_ns: 1_000,
                names: Vec::new(),
                ctx: Default::default(),
                limit: 1,
                cursor: None,
            },
            0,
            || {
                passes.set(passes.get() + 1);
                events.iter().enumerate().map(|(index, event)| {
                    visits.set(visits.get() + 1);
                    (u64::try_from(index).expect("ordinal fits"), event)
                })
            },
            materialized,
        )
        .expect("bounded span page");
        assert_eq!(
            passes.get(),
            2,
            "one begin selection pass and one end-map pass"
        );
        assert_eq!(visits.get(), events.len() * 2);
        assert!(
            visits.get() <= events.len() * 2,
            "two ring passes are the bound"
        );
        assert_eq!(*materialized, 2);
        assert_eq!(selected.items.len(), 2);
    }

    #[test]
    fn the_segment_seal_line_exists_only_for_a_sealed_append() {
        assert_eq!(seal_stall_line(None, 25_000_000), None);
        assert_eq!(
            seal_stall_line(Some("events-1-2.seg"), 25_000_000),
            Some(String::from(
                "hostobs-probe: events segment events-1-2.seg sealed, the append stalled the server turn 25 ms"
            ))
        );
    }

    #[test]
    fn append_failure_episode_logs_only_the_start_and_recovery() {
        let error = StoreError::Io {
            op: "append",
            os_code: None,
            message: String::from("injected failure"),
        };
        let mut failed = false;
        assert!(append_failure_line(&mut failed, Some(&error), 7_000_000)
            .is_some_and(|line| line.contains("append started failing")));
        assert_eq!(
            append_failure_line(&mut failed, Some(&error), 8_000_000),
            None
        );
        assert!(append_failure_line(&mut failed, None, 9_000_000)
            .is_some_and(|line| line.contains("append succeeded again")));
        assert_eq!(append_failure_line(&mut failed, None, 10_000_000), None);
        assert!(!failed);
    }

    #[test]
    fn eviction_failure_episode_logs_only_the_start_and_recovery() {
        let note = TierNote {
            name: String::from("events-0-0.seg"),
            reason: String::from("segment could not be removed (symlink)"),
        };
        let evicted = Evicted {
            notes: vec![note],
            ..Evicted::default()
        };
        let mut failed = false;
        assert!(
            eviction_failure_line(&mut failed, failed_eviction_note(&evicted))
                .is_some_and(|line| line.contains("eviction started failing"))
        );
        assert_eq!(
            eviction_failure_line(&mut failed, failed_eviction_note(&evicted)),
            None
        );
        assert!(eviction_failure_line(&mut failed, None)
            .is_some_and(|line| line.contains("eviction succeeded again")));
        assert_eq!(eviction_failure_line(&mut failed, None), None);
        assert!(!failed);
    }

    #[test]
    fn inferred_end_failures_log_once_per_close_only_when_any_end_was_lost() {
        assert_eq!(inferred_end_failure_line(0), None);
        assert_eq!(
            inferred_end_failure_line(2),
            Some(String::from(
                "hostobs-probe: could not store 2 inferred event end(s) on connection close"
            ))
        );
    }

    #[test]
    fn a_failed_seal_on_stop_logs_one_line_naming_what_stays_unsealed() {
        assert_eq!(seal_failure_line(None), None);
        let error = StoreError::Io {
            op: "seal",
            os_code: None,
            message: String::from("injected failure"),
        };
        let line = seal_failure_line(Some(error)).expect("a refused seal is a line");
        assert!(
            line.starts_with("hostobs-probe: could not seal the store on stop: "),
            "{line}"
        );
        assert!(
            line.contains("the records written since the last seal stay in an unsealed segment"),
            "{line}"
        );
    }
}
