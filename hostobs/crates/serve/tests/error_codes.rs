//! The server's copy of WIRE §10 is the registry's list.
//!
//! `Code::ALL` orders the codes and `Code::name` spells them; `fixtures/registry/error-codes.json`
//! holds the one list both are compared to, so an added, reordered or misspelled code fails here
//! naming the position and both sides' text, and the same file is what the client, the Python
//! fixture and WIRE §10 are compared to by their own tests.

#[path = "../../../test-support/error-codes.rs"]
mod registry;

use hostobs_serve::codes::Code;

#[test]
fn the_enum_list_is_the_registry_in_order() {
    let identifiers: Vec<String> = Code::ALL.iter().map(|code| format!("{code:?}")).collect();
    let identifiers: Vec<&str> = identifiers.iter().map(String::as_str).collect();
    registry::assert_variants("`Code::ALL`", &identifiers, &registry::load());
}

#[test]
fn the_wire_spellings_are_the_registry_in_order() {
    let names: Vec<&str> = Code::ALL.iter().map(|code| code.name()).collect();
    registry::assert_names("`Code::name`", &names, &registry::load());
}

#[test]
fn the_fixed_messages_are_the_registrys() {
    let messages: Vec<&str> = Code::ALL.iter().map(|code| code.message()).collect();
    registry::assert_messages("`Code::message`", &messages, &registry::load());
}

/// A registry of two codes whose stated positions are the reverse of their file order.
const TWO_CODES: &str = r#"{"version": 1, "presented_in": "docs/WIRE.md section 10: Wire error codes", "codes": [
    {"position": 2, "variant": "UnknownMode", "name": "unknown-mode", "message": "one", "detail": []},
    {"position": 1, "variant": "Idle", "name": "idle", "message": "two", "detail": []}
]}"#;

#[test]
#[should_panic(expected = "entry 1 states position 2, not 1")]
fn a_position_that_contradicts_the_file_order_is_rejected() {
    let _ = registry::check(TWO_CODES, "the test's registry");
}

#[test]
#[should_panic(
    expected = r#"the test's registry: entry 1 has the fields ["detail", "message", "name", "note", "position", "variant"], not ["detail", "message", "name", "position", "variant"]"#
)]
fn an_entry_with_an_extra_field_is_rejected() {
    let entry = ONE_CODE.replace(
        "\"variant\"",
        "\"note\": \"no loader reads this\", \"variant\"",
    );
    let text = registry_text(1, &entry);
    let _ = registry::check(&text, "the test's registry");
}

/// One entry with a non-empty `detail` key, for the header and `detail` cases.
const ONE_CODE: &str =
    r#"{"position": 1, "variant": "Idle", "name": "idle", "message": "two", "detail": ["key"]}"#;

/// A registry text of `version` and one or more entries, with the committed header's shape.
fn registry_text(version: u8, codes: &str) -> String {
    format!(
        r#"{{"version": {version}, "presented_in": "docs/WIRE.md section 10: Wire error codes", "codes": [{codes}]}}"#
    )
}

#[test]
#[should_panic(expected = "`version` is 2, not 1")]
fn a_version_that_is_not_one_is_rejected() {
    let text = registry_text(2, ONE_CODE);
    let _ = registry::check(&text, "the test's registry");
}

#[test]
#[should_panic(expected = "`presented_in` names section 99")]
fn presented_in_must_name_a_section_the_document_has() {
    let text = registry_text(1, ONE_CODE).replace("section 10", "section 99");
    let _ = registry::check(&text, "the test's registry");
}

#[test]
#[should_panic(
    expected = "the test's registry: `presented_in` names the absolute path /tmp/WIRE.md"
)]
fn presented_in_must_be_repo_relative() {
    let text = registry_text(1, ONE_CODE).replace("docs/WIRE.md", "/tmp/WIRE.md");
    let _ = registry::check(&text, "the test's registry");
}

#[test]
#[should_panic(expected = "`presented_in` names section 10: Wire error code spellings")]
fn presented_in_must_name_the_sections_title() {
    let text = registry_text(1, ONE_CODE);
    let text = text.replace(": Wire error codes", ": Wire error code spellings");
    let _ = registry::check(&text, "the test's registry");
}

#[test]
#[should_panic(
    expected = r#"the test's registry: the file has the fields ["codes", "note", "presented_in", "version"], not ["codes", "presented_in", "version"]"#
)]
fn a_header_with_an_extra_field_is_rejected() {
    let text = registry_text(1, ONE_CODE).replace(
        "\"version\": 1",
        "\"version\": 1, \"note\": \"no loader reads this\"",
    );
    let _ = registry::check(&text, "the test's registry");
}

#[test]
#[should_panic(expected = "entry 1 has an empty `detail` key")]
fn an_empty_detail_key_is_rejected() {
    let text = registry_text(1, &ONE_CODE.replace("\"key\"", "\"\""));
    let _ = registry::check(&text, "the test's registry");
}
