//! The verb table of WIRE.md section 4.3 as `const` data: one row per verb with its level
//! mask, its reply shape, the level mask this package serves and whether it is reserved (4.13).
//!
//! A verb that is reserved (M5/M6) or known but not served yet answers `unknown-verb` and is
//! absent from `hello.verbs`; `forbidden` is still judged from the full table (design R11), so
//! the table carries every verb, served or not. The block levels are binary-only and mode
//! detection answers `binary-required` before a JSON line is parsed. P5b-2d serves `current`,
//! `subscribe` and `unsubscribe` at observe and operator.

use crate::backend::Caps;
use crate::limits::Level;

/// How a verb answers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Shape {
    /// One REP.
    Json,
    /// REP, BLOCK frames, END. These verbs exist only at binary-only levels.
    Block,
}

/// One row of the verb table.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Verb {
    /// The verb's name.
    pub name: &'static str,
    /// The levels that know the verb, as a mask of [`Level::bit`].
    pub levels: u8,
    /// The reply shape.
    pub shape: Shape,
    /// Whether this package serves it.
    pub served: u8,
    /// The optional backend source its answer needs ([`Caps::NONE`] = always answerable).
    pub needs: Caps,
    /// Whether the verb is reserved by an M5/M6 package (WIRE.md section 4.13).
    pub reserved: bool,
}

impl Verb {
    /// Whether `level` knows the verb.
    #[must_use]
    pub const fn at(&self, level: Level) -> bool {
        self.levels & level.bit() != 0
    }

    /// Whether this build serves the verb at `level`.
    #[must_use]
    pub const fn served_at(&self, level: Level) -> bool {
        self.served & level.bit() != 0
    }
}

const OBSERVE: u8 = Level::Observe.bit();
const OPERATOR: u8 = Level::Operator.bit();
const OBSERVER: u8 = Level::Observer.bit();
const CONTROL: u8 = Level::Control.bit();
const TELEMETRY: u8 = OBSERVE | OPERATOR;
const EVERY: u8 = TELEMETRY | OBSERVER | CONTROL;

const fn row(
    name: &'static str,
    levels: u8,
    shape: Shape,
    served: u8,
    needs: Caps,
    reserved: bool,
) -> Verb {
    Verb {
        name,
        levels,
        shape,
        served,
        needs,
        reserved,
    }
}

/// The number of rows of [`VERBS`].
pub const VERB_COUNT: usize = 25;

/// Event names registered by WIRE.md §4.12; grammar-valid unregistered names remain accepted.
pub const REGISTERED_EVENT_NAMES: [&str; 10] = [
    "run",
    "lane",
    "candidate",
    "candidate.prep",
    "candidate.build",
    "candidate.run",
    "txn",
    "txn.step",
    "thrashguard.freeze",
    "thrashguard.thaw",
];

/// The verb table (WIRE.md section 4.3, in the table's order).
pub static VERBS: [Verb; VERB_COUNT] = [
    row("hello", EVERY, Shape::Json, EVERY, Caps::NONE, false),
    row(
        "status",
        TELEMETRY | CONTROL,
        Shape::Json,
        TELEMETRY | CONTROL,
        Caps::NONE,
        false,
    ),
    row(
        "current",
        TELEMETRY,
        Shape::Block,
        TELEMETRY,
        Caps::NONE,
        false,
    ),
    row(
        "subscribe",
        TELEMETRY,
        Shape::Block,
        TELEMETRY,
        Caps::NONE,
        false,
    ),
    row(
        "unsubscribe",
        TELEMETRY,
        Shape::Json,
        TELEMETRY,
        Caps::NONE,
        false,
    ),
    row(
        "snapshot_at",
        TELEMETRY,
        Shape::Block,
        TELEMETRY,
        Caps::HISTORY,
        false,
    ),
    row(
        "series_batch",
        TELEMETRY,
        Shape::Block,
        TELEMETRY,
        Caps::HISTORY,
        false,
    ),
    row(
        "events",
        TELEMETRY | CONTROL,
        Shape::Json,
        TELEMETRY,
        Caps::NONE,
        false,
    ),
    row(
        "spans",
        TELEMETRY | CONTROL,
        Shape::Json,
        TELEMETRY,
        Caps::NONE,
        false,
    ),
    row(
        "procs",
        TELEMETRY,
        Shape::Json,
        TELEMETRY,
        Caps::PROCS,
        false,
    ),
    row(
        "annotate",
        OBSERVER | CONTROL,
        Shape::Json,
        OBSERVER,
        Caps::NONE,
        false,
    ),
    row("export", OPERATOR, Shape::Block, 0, Caps::NONE, true),
    row(
        "resource-limits",
        OBSERVER,
        Shape::Json,
        OBSERVER,
        Caps::NONE,
        false,
    ),
    row("window-open", OBSERVER, Shape::Json, 0, Caps::NONE, true),
    row("window-close", OBSERVER, Shape::Json, 0, Caps::NONE, true),
    row("version", CONTROL, Shape::Json, 0, Caps::NONE, true),
    row("host", CONTROL, Shape::Json, 0, Caps::NONE, true),
    row("session.start", CONTROL, Shape::Json, 0, Caps::NONE, true),
    row("session.stop", CONTROL, Shape::Json, 0, Caps::NONE, true),
    row("session.status", CONTROL, Shape::Json, 0, Caps::NONE, true),
    row("session.watch", CONTROL, Shape::Json, 0, Caps::NONE, true),
    row("session.list", CONTROL, Shape::Json, 0, Caps::NONE, true),
    row("session.spans", CONTROL, Shape::Json, 0, Caps::NONE, true),
    row("gc", CONTROL, Shape::Json, 0, Caps::NONE, true),
    row("reload", CONTROL, Shape::Json, 0, Caps::NONE, true),
];

/// The row named `name` (the verb's bytes between its quotes), if the table has one.
#[must_use]
pub fn find(name: &[u8]) -> Option<&'static Verb> {
    VERBS.iter().find(|verb| verb.name.as_bytes() == name)
}

/// Whether this build answers `verb` at `level` for a backend declaring `caps`: known at
/// the level, served by this package at it, not reserved, and every capability its answer
/// needs is in the backend's set. [`served_at`] and `classify`'s step 9 both read this one
/// decision, so `hello.verbs` and the dispatch answer cannot disagree.
#[must_use]
pub fn serves(verb: &Verb, level: Level, caps: Caps) -> bool {
    verb.served_at(level) && !verb.reserved && verb.at(level) && caps.has(verb.needs)
}

/// The verbs served at `level` by a backend declaring `caps` now (`hello.verbs`).
#[must_use]
pub fn served_at(level: Level, caps: Caps) -> Vec<&'static str> {
    let mut names = Vec::new();
    for verb in &VERBS {
        if serves(verb, level, caps) {
            names.push(verb.name);
        }
    }
    names
}

#[cfg(test)]
mod tests {
    use super::{find, served_at, serves, Shape, REGISTERED_EVENT_NAMES, VERBS, VERB_COUNT};
    use crate::backend::Caps;
    use crate::limits::Level;

    const EVENT_NAMES_FIXTURE: &str = include_str!("../../../fixtures/wire/event-names.json");

    const OBS: u8 = Level::Observe.bit();
    const OPR: u8 = Level::Operator.bit();
    const OBR: u8 = Level::Observer.bit();
    const CTL: u8 = Level::Control.bit();
    const TEL: u8 = OBS | OPR;
    const ALL: u8 = TEL | OBR | CTL;

    fn in_charset(byte: u8) -> bool {
        matches!(byte, b'a'..=b'z' | b'_' | b'.' | b'-')
    }

    #[test]
    fn all_25_rows_are_pinned_independently_of_the_static_array() {
        let expected: [(&str, u8, Shape, u8, Caps, bool); 25] = [
            ("hello", ALL, Shape::Json, ALL, Caps::NONE, false),
            (
                "status",
                TEL | CTL,
                Shape::Json,
                TEL | CTL,
                Caps::NONE,
                false,
            ),
            ("current", TEL, Shape::Block, TEL, Caps::NONE, false),
            ("subscribe", TEL, Shape::Block, TEL, Caps::NONE, false),
            ("unsubscribe", TEL, Shape::Json, TEL, Caps::NONE, false),
            ("snapshot_at", TEL, Shape::Block, TEL, Caps::HISTORY, false),
            ("series_batch", TEL, Shape::Block, TEL, Caps::HISTORY, false),
            ("events", TEL | CTL, Shape::Json, TEL, Caps::NONE, false),
            ("spans", TEL | CTL, Shape::Json, TEL, Caps::NONE, false),
            ("procs", TEL, Shape::Json, TEL, Caps::PROCS, false),
            ("annotate", OBR | CTL, Shape::Json, OBR, Caps::NONE, false),
            ("export", OPR, Shape::Block, 0, Caps::NONE, true),
            ("resource-limits", OBR, Shape::Json, OBR, Caps::NONE, false),
            ("window-open", OBR, Shape::Json, 0, Caps::NONE, true),
            ("window-close", OBR, Shape::Json, 0, Caps::NONE, true),
            ("version", CTL, Shape::Json, 0, Caps::NONE, true),
            ("host", CTL, Shape::Json, 0, Caps::NONE, true),
            ("session.start", CTL, Shape::Json, 0, Caps::NONE, true),
            ("session.stop", CTL, Shape::Json, 0, Caps::NONE, true),
            ("session.status", CTL, Shape::Json, 0, Caps::NONE, true),
            ("session.watch", CTL, Shape::Json, 0, Caps::NONE, true),
            ("session.list", CTL, Shape::Json, 0, Caps::NONE, true),
            ("session.spans", CTL, Shape::Json, 0, Caps::NONE, true),
            ("gc", CTL, Shape::Json, 0, Caps::NONE, true),
            ("reload", CTL, Shape::Json, 0, Caps::NONE, true),
        ];
        assert_eq!(VERBS.len(), expected.len());
        let rows = VERBS.iter().zip(expected.iter());
        for (verb, &(name, levels, shape, served, needs, reserved)) in rows {
            assert_eq!(verb.name, name);
            assert_eq!(verb.levels, levels, "{name}");
            assert_eq!(verb.shape, shape, "{name}");
            assert_eq!(verb.served, served, "{name}");
            assert_eq!(verb.needs, needs, "{name}");
            assert_eq!(verb.reserved, reserved, "{name}");
        }
    }

    #[test]
    fn the_table_has_unique_names_in_the_documented_charset() {
        assert_eq!(VERBS.len(), VERB_COUNT);
        for (index, verb) in VERBS.iter().enumerate() {
            let name = verb.name;
            assert!(name.len() <= 64 && !name.is_empty());
            assert!(name.bytes().all(in_charset));
            assert!(VERBS[..index].iter().all(|other| other.name != name));
            assert_ne!(verb.levels, 0);
            assert_eq!(verb.levels & !15, 0);
        }
    }

    #[test]
    fn find_is_exact_over_bytes() {
        assert_eq!(find(b"hello").map(|v| v.name), Some("hello"));
        let watch = find(b"session.watch").map(|v| v.name);
        assert_eq!(watch, Some("session.watch"));
        assert!(find(b"Hello").is_none());
        assert!(find(b"hello ").is_none());
        assert!(find(b"").is_none());
        assert!(find(&[0xFF, 0xFE]).is_none());
    }

    #[test]
    fn the_level_masks_follow_section_4_3() {
        let hello = find(b"hello").expect("hello");
        assert!(Level::ALL.iter().all(|level| hello.at(*level)));
        let status = find(b"status").expect("status");
        assert!(status.at(Level::Observe));
        assert!(status.at(Level::Operator));
        assert!(status.at(Level::Control));
        assert!(!status.at(Level::Observer));
        let annotate = find(b"annotate").expect("annotate");
        assert!(annotate.at(Level::Observer));
        assert!(annotate.at(Level::Control));
        assert!(!annotate.at(Level::Observe));
        assert!(!annotate.at(Level::Operator));
        let export = find(b"export").expect("export");
        assert!(export.at(Level::Operator));
        assert!(!export.at(Level::Observe));
        let procs = find(b"procs").expect("procs");
        assert!(!procs.at(Level::Control));
        assert!(!procs.at(Level::Observer));
        let gc = find(b"gc").expect("gc");
        assert!(gc.at(Level::Control));
        assert!(!gc.at(Level::Observer));
    }

    #[test]
    fn the_shapes_and_flags_follow_the_table() {
        let blocks = [
            "current",
            "subscribe",
            "snapshot_at",
            "series_batch",
            "export",
        ];
        for verb in &VERBS {
            let expect = if blocks.contains(&verb.name) {
                Shape::Block
            } else {
                Shape::Json
            };
            assert_eq!(verb.shape, expect, "{}", verb.name);
            let served = matches!(
                verb.name,
                "hello"
                    | "status"
                    | "current"
                    | "subscribe"
                    | "unsubscribe"
                    | "annotate"
                    | "events"
                    | "spans"
                    | "snapshot_at"
                    | "series_batch"
                    | "procs"
                    | "resource-limits"
            );
            assert_eq!(verb.served != 0, served, "{}", verb.name);
            assert!(!(verb.served != 0 && verb.reserved));
        }
        let reserved = VERBS.iter().filter(|verb| verb.reserved).count();
        assert_eq!(reserved, 13);
    }

    #[test]
    fn served_at_lists_the_p5b_verbs_events_and_spans_where_known() {
        let served = [
            "hello",
            "status",
            "current",
            "subscribe",
            "unsubscribe",
            "snapshot_at",
            "series_batch",
            "events",
            "spans",
            "procs",
        ];
        assert_eq!(served_at(Level::Observe, Caps::ALL), served);
        assert_eq!(served_at(Level::Operator, Caps::ALL), served);
        assert_eq!(
            served_at(Level::Observer, Caps::ALL),
            ["hello", "annotate", "resource-limits"]
        );
        assert_eq!(served_at(Level::Control, Caps::ALL), ["hello", "status"]);
    }

    #[test]
    fn every_row_needs_exactly_the_capability_its_answer_reads() {
        // Kills a row that needs a source it does not read (it would disappear from
        // `hello.verbs` on a capable backend) and a row that reads one it does not name
        // (it would be advertised and then refused on a source-less backend).
        let needs = |name: &str| find(name.as_bytes()).expect("row").needs;
        for name in ["snapshot_at", "series_batch"] {
            assert_eq!(needs(name), Caps::HISTORY, "{name}");
            assert!(!Caps::NONE.has(needs(name)));
            assert!(!Caps::PROCS.has(needs(name)));
        }
        assert_eq!(needs("procs"), Caps::PROCS);
        assert!(!Caps::HISTORY.has(needs("procs")));
        for name in [
            "hello",
            "status",
            "current",
            "subscribe",
            "unsubscribe",
            "events",
            "spans",
            "annotate",
            "resource-limits",
        ] {
            assert_eq!(needs(name), Caps::NONE, "{name}");
            assert!(Caps::NONE.has(needs(name)));
        }
    }

    #[test]
    fn a_source_less_backend_advertises_neither_history_nor_process_verbs() {
        // Kills a static `served_at` that ignores the capability argument: with
        // `Caps::NONE` the three query verbs must be absent from every level's list.
        let expected = [
            "hello",
            "status",
            "current",
            "subscribe",
            "unsubscribe",
            "events",
            "spans",
        ];
        assert_eq!(served_at(Level::Observe, Caps::NONE), expected);
        assert_eq!(served_at(Level::Operator, Caps::NONE), expected);
        assert_eq!(
            served_at(Level::Observer, Caps::NONE),
            ["hello", "annotate", "resource-limits"]
        );
        assert_eq!(served_at(Level::Control, Caps::NONE), ["hello", "status"]);
    }

    #[test]
    fn a_history_capability_adds_only_the_two_history_verbs() {
        let history = served_at(Level::Observe, Caps::HISTORY);
        assert!(history.contains(&"snapshot_at"));
        assert!(history.contains(&"series_batch"));
        assert!(!history.contains(&"procs"), "procs needs its own reader");
        let mut expected: Vec<&str> = served_at(Level::Observe, Caps::NONE);
        expected.extend(["snapshot_at", "series_batch"]);
        // The table order is fixed: the history rows sit between `unsubscribe` and `events`.
        expected.sort_by_key(|name| {
            VERBS
                .iter()
                .position(|verb| verb.name == *name)
                .unwrap_or(usize::MAX)
        });
        assert_eq!(history, expected);
    }

    #[test]
    fn a_process_capability_adds_only_procs() {
        let procs = served_at(Level::Observe, Caps::PROCS);
        assert!(procs.contains(&"procs"));
        assert!(!procs.contains(&"snapshot_at"));
        assert!(!procs.contains(&"series_batch"));
        let mut expected: Vec<&str> = served_at(Level::Observe, Caps::NONE);
        expected.push("procs");
        expected.sort_by_key(|name| {
            VERBS
                .iter()
                .position(|verb| verb.name == *name)
                .unwrap_or(usize::MAX)
        });
        assert_eq!(procs, expected);
    }

    #[test]
    fn the_level_rule_beats_the_capability_rule_at_a_wrong_level() {
        // A capability can only remove a verb from a level that knows it; it never adds
        // one there. `events` and `spans` are known at control but this package serves
        // them only at telemetry, so even `Caps::ALL` leaves them out at control.
        for caps in [Caps::NONE, Caps::HISTORY, Caps::PROCS, Caps::ALL] {
            let control = served_at(Level::Control, caps);
            assert!(!control.contains(&"events"), "{caps:?}");
            assert!(!control.contains(&"spans"), "{caps:?}");
            assert!(!control.contains(&"annotate"), "{caps:?}");
            assert!(!control.contains(&"snapshot_at"), "{caps:?}");
            assert!(!control.contains(&"procs"), "{caps:?}");
        }
        // And a capability adds nothing to a level whose mask does not know the verb.
        let observer = served_at(Level::Observer, Caps::ALL);
        assert!(!observer.contains(&"procs"));
        assert!(!observer.contains(&"snapshot_at"));
        assert!(!observer.contains(&"series_batch"));
    }

    #[test]
    fn serves_is_the_one_decision_both_lists_and_dispatch_read() {
        // Every advertised verb is `serves`-true at its level and every omitted one is
        // `serves`-false; the dispatch test in `classify` reads the same function.
        for level in Level::ALL {
            for caps in [Caps::NONE, Caps::HISTORY, Caps::PROCS, Caps::ALL] {
                let advertised = served_at(level, caps);
                for verb in &VERBS {
                    assert_eq!(
                        advertised.contains(&verb.name),
                        serves(verb, level, caps),
                        "{level:?} {caps:?} {}",
                        verb.name
                    );
                }
            }
        }
    }

    #[test]
    fn events_and_spans_are_observe_operator_only() {
        let events = find(b"events").expect("events row");
        assert_eq!(events.served, TEL);
        assert!(events.served_at(Level::Observe));
        assert!(events.served_at(Level::Operator));
        assert!(!events.served_at(Level::Observer));
        assert!(!events.served_at(Level::Control));
        let spans = find(b"spans").expect("spans row");
        assert_eq!(spans.served, TEL);
        assert!(spans.served_at(Level::Observe));
        assert!(spans.served_at(Level::Operator));
        assert!(!spans.served_at(Level::Observer));
        assert!(!spans.served_at(Level::Control));
    }

    #[test]
    fn registered_event_names_match_the_wire_fixture() {
        let entries = REGISTERED_EVENT_NAMES
            .iter()
            .map(|name| format!("\"{name}\""))
            .collect::<Vec<_>>()
            .join(",");
        assert_eq!(EVENT_NAMES_FIXTURE.trim(), format!("[{entries}]"));
    }
}
