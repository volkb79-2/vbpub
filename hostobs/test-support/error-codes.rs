//! The registry of the closed wire error-code list (test support only).
//!
//! `fixtures/registry/error-codes.json` is the source of the list: every copy of it —
//! `Code::ALL`'s order and `Code::name`'s spellings (`crates/serve/src/codes.rs`),
//! `client::ERROR_CODES` (`crates/client/src/error.rs`), the Python fixture
//! (`python/tests/fake_probe.py`) and WIRE.md section 10 — is compared to this one file, so a
//! code added, reordered or misspelled in one copy fails one comparison that names that copy
//! and the code, instead of a pairwise pin that fails in whichever pair nobody wrote. Nothing
//! is generated from the registry: the copies are hand-written and the comparisons are what
//! keep them one list.
//!
//! Each entry also states the 1-based `position` it takes in that order, and [`load`] asserts the
//! positions are exactly `1..N` against the file's own order: a reorder that leaves the numbers
//! behind, or a renumbering that contradicts the order, fails before any copy is compared. A test
//! may hand [`check`] a registry of its own.
//!
//! A test file includes this module with `#[path = ".../test-support/error-codes.rs"]`; it reads
//! the registry beside `CARGO_MANIFEST_DIR`, so it works from any crate under `crates/` and
//! needs no build step and no repo-relative `build.rs`.

#![allow(
    dead_code,
    reason = "a consumer crate compares the copies it owns, not all of them"
)]

#[path = "json.rs"]
mod json;

use std::collections::BTreeSet;

/// The committed registry every copy of the list is compared to.
pub const REGISTRY_PATH: &str = concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../../fixtures/registry/error-codes.json"
);

/// The registry as every failure names it: the same text in every build tree, where
/// `REGISTRY_PATH` is an absolute build-time path.
pub const REGISTRY_FILE: &str = "fixtures/registry/error-codes.json";

/// The repository root as the build tree sees it, where `presented_in`'s repo-relative path
/// starts.
const REPO_ROOT: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../../");

/// One code of the registry, in the registry's order.
#[derive(Clone, Debug)]
pub struct Entry {
    /// The 1-based position the entry states for itself in WIRE.md section 10's list. The file's
    /// order and this number are asserted to agree, so a reorder that leaves the numbers behind
    /// fails instead of moving the published contract silently.
    pub position: usize,
    /// The Rust identifier of the code (`Code::UnknownMode`). It is carried so `Code::ALL` is
    /// compared as identifiers and `Code::name` as spellings: one comparison then names which
    /// of the two copies in `codes.rs` disagrees, instead of both through the same strings.
    pub variant: String,
    /// The wire spelling of the code.
    pub name: String,
    /// The code's fixed human-readable `message` (WIRE.md section 4.1, design R14).
    pub message: String,
    /// The keys of the code's `detail` object, empty for `{}` (WIRE.md section 10).
    pub detail: Vec<String>,
}

/// Read and structurally assert the committed registry. A missing, unparsable or incomplete
/// registry is a failure in every consumer, naming the file, rather than a comparison that
/// passes on nothing.
#[must_use]
pub fn load() -> Vec<Entry> {
    let text = std::fs::read_to_string(REGISTRY_PATH)
        .unwrap_or_else(|error| panic!("read {REGISTRY_PATH}: {error}"));
    check(&text, REGISTRY_FILE)
}

/// Assert `text` is a registry and return its entries in file order. `source` names it in every
/// failure, so a test can hand this its own text without the message claiming the committed file.
#[must_use]
pub fn check(text: &str, source: &str) -> Vec<Entry> {
    let parsed = json::parse(text.as_bytes())
        .unwrap_or_else(|error| panic!("parse {source} at {}: {}", error.position, error.message));
    assert_header(&parsed, source);
    let codes = parsed
        .field("codes")
        .as_array()
        .unwrap_or_else(|| panic!("{source}: no `codes` array"));
    assert!(!codes.is_empty(), "{source}: the list is empty");
    let entries: Vec<Entry> = codes
        .iter()
        .enumerate()
        .map(|(at, code)| Entry {
            position: check_entry(at, code, source),
            variant: text_field(code, "variant", at, source),
            name: text_field(code, "name", at, source),
            message: text_field(code, "message", at, source),
            detail: detail_keys(code, at, source),
        })
        .collect();
    assert_unique(&entries, "variant", source);
    assert_unique(&entries, "name", source);
    entries
}

/// The fields an entry carries, and only these: an added field would be a claim no loader reads.
const FIELDS: [&str; 5] = ["detail", "message", "name", "position", "variant"];

/// The file's header, both fields read: `version` is 1, and `presented_in` names a document and
/// its section's number and title, so moving or retitling a section cannot leave the file stale.
/// Its path is repo-relative: an absolute one is refused rather than read. The object's fields
/// are the header and `codes` exactly, so an added field is not silently ignored.
fn assert_header(parsed: &json::Json, source: &str) {
    let json::Json::Object(map) = parsed else {
        panic!("{source}: not a JSON object");
    };
    let keys: Vec<&str> = map.keys().map(String::as_str).collect();
    const HEADER_FIELDS: [&str; 3] = ["codes", "presented_in", "version"];
    assert_eq!(
        keys, HEADER_FIELDS,
        "{source}: the file has the fields {keys:?}, not {HEADER_FIELDS:?}"
    );
    let version = parsed
        .field("version")
        .as_u64()
        .unwrap_or_else(|| panic!("{source}: no `version` number"));
    assert_eq!(version, 1, "{source}: `version` is {version}, not 1");
    let presented_in = parsed
        .field("presented_in")
        .as_str()
        .unwrap_or_else(|| panic!("{source}: no `presented_in` string"));
    const SHAPE: &str = "`presented_in` is not `<path> section <n>: <title>`";
    let (path, section) = presented_in
        .rsplit_once(" section ")
        .unwrap_or_else(|| panic!("{source}: {SHAPE}"));
    assert!(
        !path.starts_with('/'),
        "{source}: `presented_in` names the absolute path {path}; its path is repo-relative"
    );
    let (number, title) = section
        .split_once(": ")
        .unwrap_or_else(|| panic!("{source}: {SHAPE}"));
    let document = format!("{REPO_ROOT}{path}");
    let text = std::fs::read_to_string(&document)
        .unwrap_or_else(|error| panic!("{source}: `presented_in` names {document}: {error}"));
    let heading = format!("## {number}. {title}");
    assert!(
        text.lines().any(|line| line.starts_with(&heading)),
        "{source}: `presented_in` names section {section}, and {document} has no `{heading}` heading"
    );
}

/// One entry's shape: exactly [`FIELDS`] (the object's keys are sorted, so the lists compare),
/// the 1-based `position` of its place in the file, and no empty field. Returns the position.
fn check_entry(at: usize, code: &json::Json, source: &str) -> usize {
    let json::Json::Object(map) = code else {
        panic!("{source}: entry {} is not an object", at + 1);
    };
    let keys: Vec<&str> = map.keys().map(String::as_str).collect();
    assert_eq!(
        keys,
        FIELDS,
        "{source}: entry {} has the fields {keys:?}, not {FIELDS:?}",
        at + 1
    );
    let position = code
        .field("position")
        .as_u64()
        .unwrap_or_else(|| panic!("{source}: entry {} has no `position` number", at + 1));
    assert_eq!(
        position,
        (at + 1) as u64,
        "{source}: entry {} states position {position}, not {}",
        at + 1,
        at + 1
    );
    usize::try_from(position).unwrap_or_else(|_| panic!("{source}: a `position` is out of range"))
}

fn text_field(code: &json::Json, key: &str, at: usize, source: &str) -> String {
    let value = code
        .get(key)
        .and_then(json::Json::as_str)
        .unwrap_or_else(|| panic!("{source}: entry {} has no `{key}` string", at + 1));
    assert!(
        !value.is_empty(),
        "{source}: entry {} has an empty `{key}`",
        at + 1
    );
    value.to_string()
}

fn detail_keys(code: &json::Json, at: usize, source: &str) -> Vec<String> {
    let keys = code
        .get("detail")
        .and_then(json::Json::as_array)
        .unwrap_or_else(|| panic!("{source}: entry {} has no `detail` array", at + 1));
    keys.iter()
        .map(|key| {
            let key = key.as_str().unwrap_or_else(|| {
                panic!(
                    "{source}: entry {} has a `detail` key that is not a string",
                    at + 1
                )
            });
            assert!(
                !key.is_empty(),
                "{source}: entry {} has an empty `detail` key",
                at + 1
            );
            key.to_string()
        })
        .collect()
}

fn assert_unique(entries: &[Entry], field: &str, source: &str) {
    let mut seen = BTreeSet::new();
    for entry in entries {
        let value = if field == "variant" {
            &entry.variant
        } else {
            &entry.name
        };
        assert!(seen.insert(value), "{source}: `{value}` appears twice");
    }
}

/// `copy`'s names are the registry's names, in order.
pub fn assert_names(copy: &str, actual: &[&str], registry: &[Entry]) {
    let expected: Vec<&str> = registry.iter().map(|entry| entry.name.as_str()).collect();
    assert_list(copy, "name", actual, &expected);
}

/// `copy`'s identifiers are the registry's identifiers, in order.
pub fn assert_variants(copy: &str, actual: &[&str], registry: &[Entry]) {
    let expected: Vec<&str> = registry
        .iter()
        .map(|entry| entry.variant.as_str())
        .collect();
    assert_list(copy, "variant", actual, &expected);
}

/// `copy`'s fixed messages are the registry's messages, in order.
pub fn assert_messages(copy: &str, actual: &[&str], registry: &[Entry]) {
    let expected: Vec<&str> = registry
        .iter()
        .map(|entry| entry.message.as_str())
        .collect();
    assert_list(copy, "message", actual, &expected);
}

/// Fail naming `copy` and the code, never "the lists differ": the counts, the first position
/// where an order or a spelling disagrees (with both sides' text), and every name one side has
/// and the other lacks.
fn assert_list(copy: &str, field: &str, actual: &[&str], expected: &[&str]) {
    if actual == expected {
        return;
    }
    let expected_len = expected.len();
    let actual_len = actual.len();
    let mut text = format!(
        "{copy} is not {REGISTRY_FILE}: the registry lists {expected_len} codes with \
         `{field}`, and {copy} lists {actual_len}"
    );
    let shared = actual_len.min(expected_len);
    if let Some(at) = (0..shared).find(|&at| actual[at] != expected[at]) {
        let (want, got) = (expected[at], actual[at]);
        text.push_str(&format!(
            "; first difference at position {at}: the registry has `{want}`, {copy} has `{got}`"
        ));
    }
    let missing: Vec<&str> = expected
        .iter()
        .copied()
        .filter(|name| !actual.contains(name))
        .collect();
    let extra: Vec<&str> = actual
        .iter()
        .copied()
        .filter(|name| !expected.contains(name))
        .collect();
    text.push_str(&format!("; in the registry only: {}", quoted(&missing)));
    text.push_str(&format!("; in {copy} only: {}", quoted(&extra)));
    panic!("{text}");
}

fn quoted(names: &[&str]) -> String {
    if names.is_empty() {
        return "(none)".to_string();
    }
    names
        .iter()
        .map(|name| format!("`{name}`"))
        .collect::<Vec<String>>()
        .join(", ")
}
