# Adding a wire error code

WIRE §10's closed list has one source: `fixtures/registry/error-codes.json`. Four copies are
compared to it — `Code::ALL`'s order and `Code::name`'s spellings, `Code::message`, the client's
`ERROR_CODES`, the Python fixture, and §10's own list and `detail` paragraph — and each has one
test that fails when it disagrees. Adding a code is a change to the registry **and** every copy in
one commit; the comparisons that fail if you miss one are in the table below.

## 1. The registry: the source

`fixtures/registry/error-codes.json`, at the code's published position in §10's order (the list is
ordered, never sorted):

```json
{"variant": "ExampleCode", "name": "example-code", "message": "the example code", "detail": []}
```

- `variant` — the Rust identifier, `Code::ExampleCode`.
- `name` — the wire spelling: lower case and hyphens, unique in the list.
- `message` — the code's fixed `message` (WIRE §4.1): one ASCII line of at most 256 bytes, distinct
  from every other code's.
- `detail` — the keys of the code's `detail` object, `[]` for `{}`. A non-empty list obliges the
  same key in §10's `detail` paragraph (step 5).

Nothing is generated from this file, and nothing may be: the copies are written by hand and the
comparisons are what keep them one list. Do not add a length or a count anywhere — the lists are
slices and their lengths are compared to this file.

## 2. `crates/serve/src/codes.rs`

- the enum variant, at the same position, with its one-line doc comment;
- an arm in `Code::name()` spelling the `name`;
- an arm in `Code::message()` holding the `message`;
- an entry in `Code::ALL` at the same position;
- an arm in `Code::fatal()` only if WIRE §5.4 makes the code connection-fatal; §5.4 owns that
  list, not this registry.

## 3. `crates/client/src/error.rs`

- an entry in `ERROR_CODES` at the same position, and in `FATAL_CODES` if the code is fatal.

## 4. `python/tests/fake_probe.py`

- an entry in `ERROR_CODES` at the same position.

## 5. `docs/WIRE.md` §10

- the code in the list, at its position (membership **and** order are compared);
- if it carries a `detail` key, that key in §10's `detail` paragraph;
- the minor attribution sentence stays as §9.1 says: a code for an existing capability keeps that
  verb's minor, and a code for a new verb belongs to the minor that adds the verb.

## What fails if you miss one

Every message states the counts, the first position whose order or spelling disagrees (with both
sides' text), and every name one side has and the other lacks, so it names the copy and the code —
never merely "the lists differ".

| forgotten | failing test | names |
|---|---|---|
| an `ALL` entry or the variant | `the_enum_list_is_the_registry_in_order` (`crates/serve/tests/error_codes.rs`) | `Code::ALL` |
| the `name()` arm | `the_wire_spellings_are_the_registry_in_order` (same file) | `Code::name` |
| the `message()` arm | `the_fixed_messages_are_the_registrys` (same file) | `Code::message` |
| the client's `ERROR_CODES` | `the_clients_closed_list_is_the_registry_in_order` (`crates/client/tests/error_codes.rs`) | `ERROR_CODES` |
| the Python fixture | `test_the_python_fixture_is_the_registrys_list` (`python/tests/test_closed_vocabularies.py`) | `fake_probe.ERROR_CODES` |
| the §10 list | `test_the_wire_list_is_the_registry_in_order` (same file) | `WIRE section 10` |
| the §10 `detail` key | `test_the_detail_keys_are_the_registrys` (same file) | the code and both texts |

## The gate

Run the registered lanes on the committed head — `selftest` covers the Rust comparisons,
`conformance` covers this suite — through `scripts/controller/gate-run.sh` or
`scripts/controller/remote-gate.sh`, as the README's "Gates" section says. A green `tools/dev` run
is not gate evidence.
