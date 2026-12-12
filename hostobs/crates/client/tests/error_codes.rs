//! The client's copy of WIRE §10 is the list the server actually sends.
//!
//! Three copies of the closed vocabulary exist: `hostobs_serve::codes::Code::ALL` (what the
//! server answers), `hostobs_client::ERROR_CODES` (what a consumer switches on) and the list in
//! `docs/WIRE.md` §10. They drifted once — this range added `data-gap` to the first and not to
//! the second, so a consumer could not classify a code a real server sends. This test is the
//! comparison that keeps the two Rust copies one list; the document copy is prose and is
//! checked by `python/tests/test_docs_contract.py`'s vocabulary rule instead.

use hostobs_client::ERROR_CODES;
use hostobs_serve::codes::Code;

#[path = "../../../test-support/error-codes.rs"]
mod registry;

#[test]
fn the_clients_closed_list_is_the_registry_in_order() {
    registry::assert_names("`ERROR_CODES`", &ERROR_CODES, &registry::load());
}

#[test]
fn the_clients_closed_list_is_the_servers() {
    let server: Vec<&str> = Code::ALL.iter().map(|code| code.name()).collect();
    assert_eq!(
        ERROR_CODES.to_vec(),
        server,
        "ERROR_CODES is not `Code::ALL` in order"
    );
}

#[test]
fn every_code_in_the_clients_list_round_trips_through_the_server() {
    for name in ERROR_CODES {
        assert!(
            Code::from_name(name).is_some(),
            "{name} is not in the server's closed list"
        );
    }
}
