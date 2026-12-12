//! The adopter documents' request examples are requests the shipped classifier accepts.
//!
//! The estate rule for a capability is not "the example was written": it is "the example parses
//! with the shipped loader". The three documents a consumer reads first (`README.md`,
//! `docs/DESIGN-GUIDE.md`, `docs/CONSUMERS.md`) were already checked for their TOML by
//! `python/tests/test_docs_contract.py`; this test is the same rule for the **wire requests**
//! they tell a consumer to send, judged by `hostobs_serve::classify` — the function the server
//! itself runs.
//!
//! # The extraction rule (narrow, and stated here because it is the one judgement call)
//!
//! Only **fenced code blocks** are read, and only line by line:
//!
//! 1. every `\"` escape collapses to `"` on that line, so a Python `sendall(b"...")` example
//!    (whose request is spelled inside a bytes literal) yields the same text as a bare JSON
//!    line;
//! 2. a line containing `{"verb"` after that collapse carries exactly one request example: the
//!    text from that occurrence to the **last** `}` on the line.
//!
//! Every example is classified as an **observer-level JSON request in the ready phase**, because
//! that is the only level the three adopter documents show request examples for (WIRE §4.13
//! serves `resource-limits` at `observer`, and §4.3 puts no other verb there).
//!
//! An example that is refused is a document defect: either the example is wrong (the `corr`
//! this test was written for) or it is deliberately shown as a refusal, in which case it must
//! be listed in [`REFUSED_ON_PURPOSE`] with its reason — and then this test requires it to
//! actually be refused, so a stale entry cannot rot.

use std::path::Path;

use hostobs_serve::classify::{classify, Mode, Phase, Prefix, Query};
use hostobs_serve::limits::Level;

/// The three documents that face an adopter, relative to the project root (`hostobs/`).
///
/// They are this project's own documents: `../../docs/CONSUMERS.md` resolved one level above
/// the repository root (outside the checkout), and the shorter `../docs/CONSUMERS.md` would
/// have read the monorepo root's copy of that name — a different project's document.
const DOCUMENTS: [&str; 3] = ["README.md", "docs/DESIGN-GUIDE.md", "docs/CONSUMERS.md"];

/// Examples a document shows *in order to be refused*, each with the reason it is shown that
/// way. Empty: every request example in the three documents today is one a consumer is told to
/// send, and therefore must be accepted.
const REFUSED_ON_PURPOSE: [(&str, &str); 0] = [];

/// The project root (`hostobs/`), from the crate this test belongs to.
fn project_root() -> std::path::PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")
}

/// The request examples of one document, by the rule in this file's module documentation.
fn request_examples(text: &str) -> Vec<String> {
    let mut examples = Vec::new();
    let mut fenced = false;
    for line in text.lines() {
        if line.trim_start().starts_with("```") {
            fenced = !fenced;
            continue;
        }
        if !fenced {
            continue;
        }
        let unescaped = line.replace("\\\"", "\"");
        let Some(start) = unescaped.find("{\"verb\"") else {
            continue;
        };
        let Some(end) = unescaped.rfind('}') else {
            continue;
        };
        if end > start {
            examples.push(unescaped[start..=end].to_string());
        }
    }
    examples
}

/// One observer-level JSON request line, in the ready phase.
fn observer_request(payload: &[u8]) -> Query<'_> {
    Query {
        frame_type: hostobs_proto::frame::FrameType::Req,
        corr: 0,
        mode: Mode::Json,
        phase: Phase::Ready,
        level: Level::Observer,
        prefix: Prefix { major: 1, minor: 0 },
        payload,
    }
}

#[test]
fn every_request_example_in_the_adopter_documents_is_accepted() {
    let root = project_root();
    let mut found = 0_usize;
    for document in DOCUMENTS {
        let text = std::fs::read_to_string(root.join(document)).expect(document);
        for example in request_examples(&text) {
            found += 1;
            if let Some((_, reason)) = REFUSED_ON_PURPOSE
                .iter()
                .find(|(refused, _)| refused == &example)
            {
                assert!(
                    classify(&observer_request(example.as_bytes())).is_err(),
                    "{reason}"
                );
                continue;
            }
            let dispatch =
                classify(&observer_request(example.as_bytes())).unwrap_or_else(|refusal| {
                    panic!(
                        "{document}: {example} is refused: {} {:?}",
                        refusal.code.name(),
                        refusal.detail
                    )
                });
            assert_ne!(dispatch.corr, 0, "{document}: {example}");
        }
    }
    // An extractor that silently matches nothing would pass vacuously; the documents must keep
    // showing at least one request a consumer can paste.
    assert!(found > 0, "no request example was extracted");
}
