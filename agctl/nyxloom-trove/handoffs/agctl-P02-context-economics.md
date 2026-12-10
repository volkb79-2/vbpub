---
schema_version: 1
id: agctl-P02-context-economics
project: agctl
title: "First-party compaction-economics engine and read-only context verbs"
tier: implement-2
input_revision: "76a6567cf7916747937cd26805a1f31c63335b25"
source: {kind: decision, ref: ".controller-state/agctl/STATE.md 2026-12-09 (simulator adoption C1-C3)"}
stack: none
depends_on: []
session: fresh
scope:
  touch:
    - "src/agctl/context/__init__.py"
    - "src/agctl/context/model.py"
    - "src/agctl/context/boundary.py"
    - "src/agctl/context/live.py"
    - "src/agctl/context/verbs.py"
    - "src/agctl/config.py"
    - "src/agctl/cli.py"
    - "tests/context/test_model.py"
    - "tests/context/test_boundary.py"
    - "tests/context/test_live.py"
    - "tests/context/test_verbs.py"
    - "tests/context/test_config_context.py"
    - "tests/conftest.py"
    - "examples/context/"
    - "README.md"
    - "docs/DESIGN-GUIDE.md"
    - "docs/CONSUMERS.md"
    - "docs/CONTEXT-ECONOMICS.md"
    - "CHANGES.md"
    - "nyxloom-trove/handoffs/agctl-P02-context-economics.md"
  forbid:
    - "scripts/controller/"
    - "src/agctl/estate.py"
    - "src/agctl/runs.py"
    - "src/agctl/sources.py"
    - "src/agctl/bounded.py"
    - "src/agctl/gitstate.py"
    - "run-gate.toml"
    - "pyproject.toml"
    - "cmru.toml"
    - ".controller-state/"
oracles:
  - id: O1
    observable: "The adopted engine reproduces the reviewed candidate's examples and reference values; each missing input is explicitly unavailable with a reason, never zero or an empty forecast; infeasible forecasts carry a reason."
    negative: "A missing price, growth or headroom input is folded into zero, an empty list or an omitted key; a scenario missing a required field produces a number instead of a refusal naming the field."
    gate: tests
  - id: O2
    observable: "agctl.toml accepts strict [context] and [[role_profile]] data; each value is checked at load, errors exit 2 and name file/table/key, unknown keys or tables, duplicate ids, non-positive numbers and invalid enums refuse, absent [context] uses the documented defaults, and AGCTL_TOML selects the file."
    negative: "An unknown key is ignored, a duplicate id silently wins, malformed input becomes a default, or a configuration refusal exits 1."
    gate: tests
  - id: O3
    observable: "agctl context analyze|advise|replay use explicit input paths, are read-only and deterministic at fixed inputs, and emit the documented JSON schemas."
    negative: "A verb discovers a live session or checkout, writes a state file, opens a network connection, changes output with wall time, or emits an undocumented schema."
    gate: tests
  - id: O4
    observable: "README.md states WHAT ships, docs/DESIGN-GUIDE.md explains WHY, docs/CONSUMERS.md gives paste-ready adoption, and docs/CONTEXT-ECONOMICS.md works through the corrected equations and arithmetic; each names the others where relevant."
    negative: "A verb or key is undocumented, a stated threshold/default is absent from committed config, or a worked formula does not reproduce."
    gate: tests
gates: [tests]
escalate_if:
  - "a named contract cannot be met as specified"
  - "scope requires a forbidden file"
  - "a required oracle needs a live provider, network response or behavior outside the registered tests lane"
  - "a source behavior contradicts a locked decision and cannot be resolved inside the allowed files"
---

# agctl-P02 — first-party compaction economics and read-only context verbs

Contract class `2d` (constrained implementation). Product decisions C1-C3 are closed: first-party ownership in `src/agctl/context/`, strict `[context]` and `[[role_profile]]` configuration, and documentation of `AGCTL_STATE v1`. The Pi session adapter and controller extension are later packages. Do not add a web UI or distribution identity.

## Context to read first

1. `../nyxloom/reference/AUTHORING.md` — handoff packet and oracle requirements.
2. `~/controller/work/compaction-simulator-v2/REVIEW.md` — reviewed semantics and reference figures; then its `src/compaction_sim/model.py`, `boundary.py`, `live.py`, `cli.py`, `tests/`, and `examples/` for the worked behavior.
3. `../docs/design/agctl/DESIGN.md` §§2, 4a, 5, 8 item 1d — agctl ownership, config environment and current CLI contract.
4. `src/agctl/config.py` and `src/agctl/cli.py` — current config resolution, `ConfigError`, identity and `CliRegistry`/`VerbSpec` integration.
5. `src/agctl/capability.py` — the closed effort vocabulary for role-profile validation.
6. `tests/conftest.py` and `tests/test_provider_route_cli.py` — package test setup and agctl CLI invocation pattern.
7. `README.md`, `docs/DESIGN-GUIDE.md`, `docs/CONSUMERS.md`, and `CHANGES.md` — existing consumer and release-document voice.
8. `../AGENTS.md` — worktree, cockpit/gate, provenance and self-review rules; do not infer a local test command from the source tree.

## Implementation packet (normative)

### Interfaces and grammar

- Library owner: `src/agctl/context/`.
- `Pricing(fresh, cache_read, output, cache_write=None, write_fraction=None)` accepts finite nonnegative dollars per million tokens. If `cache_write` is priced, `write_fraction` is required; a positive `write_fraction` without `cache_write` refuses.
- `Workload(growth, output_tokens, miss_probability, miss_fraction, extra_fresh_tokens=0)` requires explicit miss inputs; all counts are nonnegative integers and fractions are in `[0, 1]`.
- `Scenario` requires explicit `orientation_miss_fraction`, costs, usable-window facts and horizon. `scenario_from_dict(dict) -> Scenario` rejects missing or unknown constructor fields by name.
- Model calls: `orientation_ledger(Scenario)`, `productive_cost(Scenario, start, calls)`, `reset_cost(Scenario, old_context)`, `cycle(Scenario, interval)`, `optimize(Scenario)`, `forecast(Scenario, interval | None, reset_now=False)`, and `analyze(Scenario)`.
- Live calls: `read_events(path) -> Observer`, `Observer.ingest(event)`, `Observer.report(session_id, Pricing)`, and `advise(Observer, session_id, config)`. Each request event requires explicit `fresh_input`, `cache_read`, `cache_write` (including zero), `output`, and `prompt_tokens`; the caller provides normalized JSONL and no raw session parser is in scope. Direct library advice config requires three sample counts; CLI calls derive them from `[context]` defaults or values.
- Replay call: `replay(dict) -> dict`; config requires `history_miss_fraction` and 1–500 explicit work units.
- Config owns `ContextSettings(min_growth_samples=5, recent_requests=30, min_reset_samples=3)` and zero or more `RoleProfile` records. Profile required keys: `id`, `role`, `model`, `effort`, `context_window`, `output_reserve`, `fresh`, `cache_read`, `output`, `history_miss_fraction`; optional `cache_write` requires `write_fraction`, and positive `write_fraction` requires `cache_write`.
- CLI: `agctl context analyze --scenario FILE [--interval N ...]`, `advise --config FILE --events FILE --session ID [--profile ID]`, and `replay --config FILE`. `--json` emits respectively `compaction-batch/1`, `compaction-advice/1`, and `compaction-boundary-replay/1`; each nested analyze result is `compaction-simulation/1`.

Valid required-input example: `examples/context/scenarios.json` declares both workload miss fractions and `orientation_miss_fraction`; `examples/context/replay.json` declares `history_miss_fraction`. Invalid examples: remove `orientation_miss_fraction` (refuse naming it), or omit `[context].recent_requests` while setting it to zero (refuse the key as a non-positive integer).

### Required flow

1. Read only caller-named scenario, advice, event or replay files. `advise` may load agctl's selected `agctl.toml` through the existing `AGCTL_TOML` resolver for sample settings and a profile explicitly named by `--profile`.
2. Validate every required assumption before pricing or forecasting. Missing facts become an explicit `unavailable`/`unknown` value and reason, or a load refusal that names the field. Never substitute zero.
3. Build the first-party model and use the registered `CliRegistry`/`VerbSpec`; do not add another CLI framework or another entry point.
4. Return deterministic JSON or human output. No timestamps, session discovery, checkout discovery, network, writes, locks or subprocesses.
5. Keep advice advisory. It must not change hard harness limits or turn an economic estimate into a gate.

### Topology, bounds and provenance

All input paths are supplied on argv except the existing optional agctl config selected by `AGCTL_TOML` / `$CONTROLLER_HOME/agctl.toml`. No Pi session file or checkout is auto-discovered. `context_window` and `output_reserve` come from explicit scenario/advice facts or an explicitly selected role profile; they are not hard policy. `[context]` values are sample counts, not token thresholds. Replay caps explicit work units at 500. No new dependency, package identity or subprocess is allowed.

| Fact | Source | Missing/bad behavior |
|---|---|---|
| fresh/cache-read/output prices and miss assumptions | scenario/advice JSON or explicit profile | refuse required fields or report cache economics unavailable with reason |
| growth and current prompt | explicit scenario or normalized events | unavailable with reason until enough observations exist |
| successor size and reset cost | explicit successor plan or complete paired history | unavailable with reason; never zero-cost fallback |
| headroom | explicit context window/reserve and optional pending input | unknown pending input carries a reason; infeasible forecast carries a reason |
| sample-count defaults | committed `CONTEXT_DEFAULTS` in `src/agctl/config.py` | absent `[context]` yields 5/30/3; bad values refuse exit 2 |

### Decision table

| State | Result | Side effect |
|---|---|---|
| valid explicit analysis inputs | finite/recurring analyses and forecasts | none |
| required config/input field absent or malformed | refusal with field/table and exit 2 | none |
| insufficient/unidentifiable observations | `unavailable` plus reason | none |
| requested forecast cannot fit usable window | `feasible: false`, null cost, reason | none |
| economics indicates a boundary | advisory urgency and reason | no gate, handoff or policy change |

### Prepared proof, reference values and traceability

The reviewed candidate's `REVIEW.md` and fixtures are the reference artifact. Required figures include orientation `B=70,000`, cache-read tokens `115,000`, output `1,200`, cost `$0.02313`; advice growth mean `2,640`, p90 `4,200`, successor `B=45,000`, reset cost `$0.01788`, and threshold `171,720`; replay has 20 units, never-reset is infeasible, and hindsight cost is no greater than adaptive, which is below fixed.

| Work | Owner | Oracle/proof | Controlled wrong version |
|---|---|---|---|
| Model, boundary replay, live observation/advice | context library | O1; `tests/context/test_model.py`, `test_boundary.py`, `test_live.py`; fixtures in `examples/context/` | omit miss inputs or return zero/empty forecast for unknown/infeasible inputs |
| Strict config | `src/agctl/config.py` | O2; `tests/context/test_config_context.py` | ignore an unknown key, accept duplicate profile ids or default a malformed value |
| Read-only verbs | `src/agctl/context/verbs.py`, `src/agctl/cli.py` | O3; `tests/context/test_verbs.py` | discover a session, write state, add time/network dependence or change a schema |
| Consumer/design/equation docs | README and docs | O4; tests named above assert examples, while docs lines are reported in DONE | alter a worked term/default or omit a cross-link |

Tests must be behavioral witnesses: show that reverting the asserted behavior makes the test fail. Never decide a verdict by elapsed time, fixed sleeps, a loop count or a deadline; wait on real synchronization, and prefer a deterministic extracted step. A timeout is only a generous hang failsafe, never an oracle. Tests run only through agctl's registered `tests` lane in `tester-unified`; the controller runs that lane, and the implementer does not run pytest or project test commands in the devcontainer.

### Degrees of freedom

Private helper names and equivalent local decomposition are open. Public fields, explicit missing-input behavior, schemas, exit code 2 for config refusal, read-only effects, model equations, limits and docs meanings are fixed. Product questions are already decided; do not reopen them.

## Work

1. Freeze `input_revision` to the exact dispatch base; read the review and the listed existing agctl integration points.
2. Adopt the reviewed model, boundary and live code into `src/agctl/context/` as agctl-owned modules. Do not carry `webui.py`, `ui.html`, the candidate `pyproject.toml`, distribution identity, or dependencies. Ensure missing prices/growth/headroom/miss assumptions are named or explicitly unavailable; infeasible forecasts carry reasons.
3. Extend `agctl.toml` strict loading with `[context]` and `[[role_profile]]`; validate every key/value at load, duplicate ids and effort enum, with `ConfigError.exit_code == 2`. Preserve `AGCTL_TOML` behavior and existing runs settings.
4. Register the three read-only verbs on agctl's current cli-extended registry. Require explicit paths/session id; profile use is explicit. Preserve deterministic JSON schemas and human output; never inspect a live process, checkout, network or filesystem beyond the named inputs/config.
5. Add reference examples and behavioral tests under the allowed paths. Include the reviewed numerical cases and negative witnesses for missing assumptions, malformed config, infeasible forecasts, deterministic output and profile mismatch.
6. Write WHAT in README, WHY in DESIGN-GUIDE, paste-ready adoption in CONSUMERS, full corrected arithmetic in CONTEXT-ECONOMICS, and the feature in CHANGES. Cross-link all four context docs. Document `AGCTL_STATE v1` markers `orientation_read`, `ready`, `subtask_start id=...`, `semantic_boundary id=... next=...`, `preparing_handoff`, and `handoff_complete`; do not parse raw markers in this package.
7. Run allowed static checks only, inspect the complete `git diff <base>..HEAD` as a reviewer, fix anything found and commit the package with exactly one provenance trailer as the final commit-message line. Leave the worktree clean. The final report lists per-oracle test names and documentation lines. The independent review and authoritative lane remain controller-owned.

## Oracles

The machine-readable oracle definitions are in frontmatter O1–O4. Each is proved by the table above and the tests named there. Documentation evidence required in the final report:

- O1: `docs/CONTEXT-ECONOMICS.md` equations and examples, plus `tests/context/test_model.py::test_orientation`, `test_missing_price_growth_and_headroom_inputs_are_refused_by_name`, `tests/context/test_live.py::test_explicit_and_historical_variable_orientation`, `test_missing_cache_write_count_is_not_assumed_zero`, `test_missing_cache_write_price_is_not_assumed_zero`, and `tests/context/test_boundary.py::test_reference_replay`.
- O2: `tests/context/test_config_context.py`; consumer field/default/error contract in `docs/CONSUMERS.md` §8.
- O3: `tests/context/test_verbs.py`; commands/schemas in README's Context economics section and `docs/CONSUMERS.md` §8.
- O4: README Context economics section (WHAT), `docs/DESIGN-GUIDE.md` “Context economics uses explicit cold starts and finite boundaries” (WHY), `docs/CONSUMERS.md` §8 (adoption), and `docs/CONTEXT-ECONOMICS.md` (equations); each cross-links the others.

## Scope / forbid

Frontmatter `scope.touch` is exhaustive for this package. In particular do not touch controller injection files, the harness adapter, hard context policy, release metadata, gate declarations or unrelated estate readers.

## BLOCKED rule

Stop and report `BLOCKED` only when one of the `escalate_if` triggers is observed. State the exact file/contract and the concrete contradiction or missing external fact; include the command or source line that demonstrates it. Do not use BLOCKED for ordinary implementation work, a fixable failing test, or a preference question. Ask the controller to resolve the named blocker and do no dependent edits until it is resolved.
