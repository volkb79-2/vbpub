//! The client's copy of WIRE §10 is the registry's list.
//!
//! `ERROR_CODES` is what a consumer switches on. `fixtures/registry/error-codes.json` is the one
//! list it is compared to — the same file `Code::ALL`'s order and `Code::name`'s spellings
//! (`crates/serve/tests/error_codes.rs`), the Python fixture and WIRE §10 are compared to by
//! their own tests. Nothing here compares one copy to another: a pairwise pin stays green while
//! both copies drift together, which is how this list drifted before.

#[path = "../../../test-support/error-codes.rs"]
mod registry;

use hostobs_client::ERROR_CODES;

#[test]
fn the_clients_closed_list_is_the_registry_in_order() {
    registry::assert_names("`ERROR_CODES`", ERROR_CODES, &registry::load());
}
