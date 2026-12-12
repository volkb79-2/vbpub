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

/// The registry as a comparison failure names it: the same text in every build tree, where
/// `REGISTRY_PATH` is an absolute build-time path.
pub const REGISTRY_FILE: &str = "fixtures/registry/error-codes.json";

/// One code of the registry, in the registry's order.
#[derive(Clone, Debug)]
pub struct Entry {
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

/// Read and structurally assert the registry. A missing, unparsable or incomplete registry is a
/// failure in every consumer, naming the file, rather than a comparison that passes on nothing.
#[must_use]
pub fn load() -> Vec<Entry> {
    let text = std::fs::read_to_string(REGISTRY_PATH)
        .unwrap_or_else(|error| panic!("read {REGISTRY_PATH}: {error}"));
    let parsed = json::parse(text.as_bytes()).unwrap_or_else(|error| {
        panic!(
            "parse {REGISTRY_PATH} at {}: {}",
            error.position, error.message
        )
    });
    let codes = parsed
        .field("codes")
        .as_array()
        .unwrap_or_else(|| panic!("{REGISTRY_PATH}: no `codes` array"));
    assert!(!codes.is_empty(), "{REGISTRY_PATH}: the list is empty");
    let entries: Vec<Entry> = codes
        .iter()
        .map(|code| Entry {
            variant: text_field(code, "variant"),
            name: text_field(code, "name"),
            message: text_field(code, "message"),
            detail: detail_keys(code),
        })
        .collect();
    assert_unique(&entries, "variant");
    assert_unique(&entries, "name");
    entries
}

fn text_field(code: &json::Json, key: &str) -> String {
    let value = code
        .get(key)
        .and_then(json::Json::as_str)
        .unwrap_or_else(|| panic!("{REGISTRY_PATH}: a code has no `{key}` string"));
    assert!(!value.is_empty(), "{REGISTRY_PATH}: `{key}` is empty");
    value.to_string()
}

fn detail_keys(code: &json::Json) -> Vec<String> {
    let keys = code
        .get("detail")
        .and_then(json::Json::as_array)
        .unwrap_or_else(|| panic!("{REGISTRY_PATH}: a code has no `detail` array"));
    keys.iter()
        .map(|key| {
            key.as_str()
                .unwrap_or_else(|| panic!("{REGISTRY_PATH}: a `detail` key is not a string"))
                .to_string()
        })
        .collect()
}

fn assert_unique(entries: &[Entry], field: &str) {
    let mut seen = BTreeSet::new();
    for entry in entries {
        let value = if field == "variant" {
            &entry.variant
        } else {
            &entry.name
        };
        assert!(
            seen.insert(value),
            "{REGISTRY_PATH}: `{value}` appears twice"
        );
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
