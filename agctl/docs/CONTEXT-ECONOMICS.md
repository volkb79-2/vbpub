# agctl context economics

This document defines the first-party model used by `agctl context analyze|advise|replay`.
It corrects the earlier fixed-context sketch: a new successor starts cold, successor size and
transition cost can vary, and finite work and continuing work have different objectives.
The operator-facing commands and fields are listed in [`README.md`](../README.md); the design
reasons are in [`DESIGN-GUIDE.md`](DESIGN-GUIDE.md), and copy-ready configuration and invocations
are in [`CONSUMERS.md`](CONSUMERS.md).

## Units and priced inputs

Token counts are tokens. Prices are dollars per million tokens. A `Pricing` record carries
separate `fresh`, `cache_read`, and `output` prices. `cache_write`, when present, is its total
price, not a surcharge. A cache-write fraction is only applied to cold tokens when the scenario
explicitly gives it. No provider price is discovered or refreshed by agctl.

Default model prices ship in `agctl/src/agctl/models.defaults.toml` (`[model."<id>"]` with
`input`/`output`/`cache_read` and an optional `factor`, plus `[provider."<p>".model."<id>"]`
overrides; override in `~/.config/agctl/models.toml`). A `[[role_profile]]` names its model and
does not repeat a price; `factor` multiplies ALL rates and is applied when the effective
`pricing` dict is produced, so the model's price is what the model reports (DEC-016; the
deepseek eco entry carries `factor = 0.27`: 0.30/1.20/0.006 become 0.081/0.324/0.00162).

For live advice, the history price per token is

```
p_h = (1 - q) * p_cache_read + q * p_cold
p_cold = (1 - w) * p_fresh + w * p_cache_write
```

where `q` is the explicit or measured prefix-miss fraction and `w` is the configured share of
cold input billed as cache writes. The model does not turn an absent `q` into zero: it can infer
`q` only from rows carrying `new_tail_tokens`; otherwise the caller must configure
`history_miss_fraction`. If neither source exists, advice returns `urgency = "unavailable"`
with a reason. Static scenarios require explicit `miss_probability`, `miss_fraction`, and
`orientation_miss_fraction`; replay requires `history_miss_fraction`. A literal zero in those
fields is a caller-declared assumption, not a missing-input fallback. Missing price or headroom
fields are a load refusal naming the field.

## Productive requests have two input paths

Let `N` be the prompt on the last submitted request, `g` the net retained-prompt growth per
productive request, `e` the fresh replacement tail that does not remain in the prompt, `o` the
output tokens, and `m` the number of requests. The retained prefix is re-read from cache or
occasionally cold, while `g + e` are newly submitted cold tokens. These are separate terms:

```
history_tokens(m) = m * (N - e) + g * m * (m - 1) / 2
productive_cost(m) = p_h * history_tokens(m)
                  + m * ((g + e) * p_cold + o * p_output)
```

The first request reads `N - e` retained tokens; the next reads `N - e + g`. New growth is
charged as fresh input on every request. Replacement tail is also fresh input, but is not added
to the next request's prompt size. Output is billed separately. The signed growth observed in
events can be negative after pruning; live advice reports that approximation explicitly, while
boundary replay requires nonnegative, append-only steps.

Static `Workload` scenarios compute `q = miss_probability * miss_fraction`. Thus an explicit
`miss_probability = 0` says the scenario assumes no prefix misses; it is not an inferred cache
measurement. `miss_fraction` states how much of the retained prefix is cold on a miss.

Example: with `N = 100,000`, `g = 2,500`, `e = 500`, and three requests, history volume is
`3 * 99,500 + 2,500 * (3 * 2 / 2) = 306,000` tokens. The new cold tail is
`3 * (2,500 + 500) = 9,000` tokens. If history is all cache-read at `$0.006/M`, fresh input is
`$0.30/M`, and output is 1,700 tokens per request at `$1.20/M`, the cost is
`306,000 * .006/M + 9,000 * .30/M + 5,100 * 1.20/M = $0.010656`.

## Cold-start orientation ledger

A successor's first request is fully cold. For orientation steps with fresh chunk `f_i`, output
`o_i`, and the previously accumulated prompt `R_i = sum(f_j for j < i)`, a configured miss
fraction `q` gives:

```
expected_cold_i = f_i + q * R_i
expected_cached_i = (1 - q) * R_i
cost_i = expected_cold_i * p_cold + expected_cached_i * p_cache_read
       + o_i * p_output
```

The first chunk must be positive. The ready prompt `B` is the sum of all fresh chunks. Example:
four steps of `(20,000, 300)`, `(20,000, 300)`, `(15,000, 300)`, `(15,000, 300)`, with no
misses, produce `B = 70,000`, `70,000` total fresh tokens, `115,000` cache-read tokens and
`1,200` output tokens. At `$0.30/M`, `$0.006/M`, and `$1.20/M`, orientation costs
`$0.021 + $0.00069 + $0.00144 = $0.02313`. The reference is asserted by
`tests/context/test_model.py::test_orientation` using
`examples/context/scenarios.json`.

## Continuous renewal reference is not a finite-task optimum

For a locally fixed successor ready size `B`, productive growth `g > 0`, and reset cost
`K(N) = K0 + a*N`, resetting after `L` productive requests has average history-and-reset cost:

```
average(L) = p_h * (B + g * (L - 1) / 2) + K(B) / L + a * g
K(B) = K0 + a * B
L_continuous = sqrt(2 * K(B) / (p_h * g))
```

The integer reference checks the feasible integers around that stationary point and respects
the usable prompt limit `context_window - output_reserve`. A separate handoff request has
`a = p_h`: it reads the predecessor's current history. An embedded handoff has `a = 0`; its
attributed output and any fresh handoff tail are already in `K0`. This is a local reference for
the current profile. If future successor sizes or orientation costs vary, there is no single
global threshold; re-estimate at each boundary or replay the planned work.

For a finite task of `R` productive requests, compare finite totals and do not charge a terminal
successor that is not needed. If exactly one reset now is being compared with continuing and
both policies perform the same requests, their new-input and output terms cancel:

```
continue_cost(R) - reset_now_cost(R) = p_h * (N - B) * R - K(N)
break_even_requests = K(N) / (p_h * (N - B))  when N > B and p_h > 0
```

The exact finite forecast accounts for any later reset, the usable window and the remaining
horizon. Its infeasible form is explicit, for example
`{"feasible": false, "cost_usd": null, "reason": "..."}`. A missing input is never represented
by a zero-cost forecast. `tests/context/test_model.py::test_finite_break_even` compares the two
finite forecast totals to the one-reset identity.

## Variable successors and boundary advice

At a semantic boundary with current prompt `N`, next-unit estimate of `k` productive requests
and total growth `d`, the local delay-excess estimate is:

```
D = p_h * (k * N + d * (k - 1) / 2) + a * d - k * lambda
```

`lambda` is the local continuous-renewal reference's average history-plus-reset cost per
productive request. Positive `D` advises considering a reset at this boundary. It assumes
uniform within-unit growth and a locally fixed successor profile. It is not a guaranteed finite
saving: the two choices leave different terminal states. Near completion, use finite forecasts
or `replay` instead.

`advise` accepts a direct successor estimate `(B, K)` or a planned orientation ledger. The
planned schedule computes `B` and its full `K`; it is not reduced to `B * p_fresh`. Historical
successors are paired by role and model and require an ended predecessor, a completed handoff,
one unambiguous child and actual orientation requests. Missing pairs remain unavailable; they
are not a zero reset cost. The historical mean is a local estimate, not a confidence interval.

`replay` compares `never`, `fixed`, and `adaptive` policies with an offline hindsight lower
bound. Each boundary can name a different successor. The online policies use only earlier
observed growth and the supplied estimate for the next unit; the hindsight policy sees the
whole finite sequence. Replay performs no automatic split or mid-unit reset, and charges no
terminal handoff. Its oracle is not a deployable policy or a causal productivity experiment.
Replay input names `history_miss_fraction` explicitly, even when the fixture assumption is zero.

## Headroom is separate from economics

`context_window` and `output_reserve` define the model's usable prompt limit. Pending retained
tool output is a separate input from the last submitted prompt. Advice reports it as unavailable
with a reason when the caller does not supply it; it never silently treats unknown pending input
as measured zero. If the estimated next unit cannot fit after a fresh start, advice says to split
the unit. These are advisory observations only. Existing harness policy and its hard rejection
remain authoritative; the model cannot change a threshold or authorize an over-window request.

## Normalized event phases and costs

The observer consumes explicit normalized JSONL events or, for `advise`, the read-only Pi
and Claude Code session adapters. A `session_start` names the role, model and optional parent. Each finalized
`request` has exclusive
`fresh_input`, `cache_read`, `cache_write`, and `output` counts, `prompt_tokens`, and an optional
reported `cost_usd`. All four token counts are required, and `cache_write` is explicitly `0`
when there were no cache-write tokens; it is never inferred from an omitted field. A request's
prompt equals the three input categories and the first request of a logical successor has no
cache-read tokens.

Every event also states `is_sidechain`, and every request states `tool_calls`. Both adapters
emit them, so a consumer can keep a subagent's span out of its parent's and count tool calls
per interval without re-reading a transcript. Claude's value is the entry's own `isSidechain`
flag (absent means the main chain); Pi records no such field, so it states `false` and its
reader's docstring carries the measurement. A hand-authored event file that omits
`is_sidechain` is refused by the lifetime verb rather than read as a main chain, and an interval
whose requests omit `tool_calls` reports the literal `unknown`.

A **lifetime** is the decision record's resume-to-yield interval (§4g of
`docs/design/agctl/DECISION-2026-12-PRODUCT-SHAPE.md`): a chain's requests from a resume to a
self-yield (`handoff_complete`), a self-compaction (`in_place_compaction`) or a session end
(`session_end`). `agctl context lifetime` reports one row per interval with its four token
classes and tool-call count; see [`README.md`](../README.md) and
[`DESIGN-GUIDE.md`](DESIGN-GUIDE.md) for the grouping key and its `unknown` rule.

Every request is assigned to one phase:

| phase | meaning |
|---|---|
| `orientation` | cold successor setup, until the `ready` marker |
| `productive` | work requests after readiness |
| `handoff` | separate requests after `preparing_handoff` |

Reports show repriced model cost and separately preserve reported cost. Missing reported cost
has `observed_cost_usd: null` plus an unavailable status reason. A mixed productive response
may carry `handoff_output_tokens`; it is billed once as productive output and separately
attributed for transition accounting.

The marker vocabulary documented for harness adapters is versioned:

```
AGCTL_STATE v1 orientation_read
AGCTL_STATE v1 ready
AGCTL_STATE v1 subtask_start id=<id>
AGCTL_STATE v1 semantic_boundary id=<id> next=<id>
AGCTL_STATE v1 preparing_handoff
AGCTL_STATE v1 handoff_complete
```

`Observer` consumes normalized marker events (`type = "marker"`, `tag = ...`). For a persisted
Pi session, the adapter accepts only exact marker lines beginning with this `AGCTL_STATE v1`
prefix in **user** messages. A line beginning `AGCTL_STATE` that does not match the vocabulary
is refused with its transcript line number; assistant text is not scanned for markers. The
adapter supports session version 3, refuses other versions and requires the role as caller
input. It refuses a missing model change before the first finalized assistant message and uses
the active model. It refuses a later switch because an observer session stores one model.
Claude Code transcripts use `--claude-session PATH --role ROLE`; the adapter maps
`input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, and `output_tokens`
to the same four canonical classes. Omitted cache counters map to zero, while a missing input
or output count is refused. Claude writes **one assistant line per content block of one API
response** and repeats that response's whole usage on each line, so the adapter emits one
request per `message.id` group and places that row at the group's first line. The group's usage
is its first member with non-zero `input_tokens` — indifferent to which member carries them.
The real corpus's shape is ZERO-FIRST: the first block line is all-zero and a later block
(`tool_use`) carries the usage (measured 2026-12-17: 14,256 of 88,091 multi-member groups;
0 carry the "first line counts" shape). A group whose every member is zero usage did no work
and is not a request. Measured on a real transcript: 18,074
assistant lines against 8,860 distinct ids, a 2.04x per-line inflation. `isApiErrorMessage` and
`<synthetic>` API-error/empty placeholders are skipped before the one-model rule and never become
requests. The adapter uses the first assistant message's model, refuses mixed `sessionId` values
or later model changes inside the observed segment, and emits the same user-text markers. A
`system` entry's `compactMetadata` produces the existing `in_place_compaction` marker; its
trigger, pre/post token counts, and duration are available through `read_claude_compactions`,
not added to the canonical event schema.

A real Claude session begins **mid-life with a warm cached prefix** (measured first request
`input 2 / cache_read 26,577 / cache_creation 27,094`), which is not the `Observer`'s cold
successor after a boundary. `--start-point LINE|UUID` observes only the segment from that
entry onward (a 1-based transcript line number, or the `uuid` of one entry), and the segment
boundary is the caller's fact rather than something the adapter guesses; a whole transcript
is refused and the refusal names `--start-point`. A start point does not excuse a warm segment:
if the segment's own first request carries a cached prefix, the observer still refuses it.

Compaction measurements come from `read_claude_compactions`. One controller session measured
on 2026-12-16 gave 266,691–267,656 pre-tokens, 9,543–15,414 post-tokens and 55–130 seconds.
That is ONE session's range, not the automatic-compaction ceiling: other real transcripts on
the same host record `auto` events at 166,745 pre-tokens and at 369,399–575,168, with
`postTokens` up to 54,872 and several `precomputed: true` entries whose `durationMs` is not
the compaction's own time. Treat any single range as a sample measured per session and date;
the ceiling is a safety input to the compaction programme (AGC-44).

Use the synthetic fixtures from the agctl project directory (neither is an operator transcript):

```bash
agctl context advise --config examples/context/advice-pi.json \
  --pi-session tests/context/fixtures/pi-session-v3.jsonl --role implementer --json
agctl context advise --config examples/context/advice-pi.json \
  --claude-session tests/context/fixtures/claude-session-clean.jsonl --role implementer \
  --start-point 4 --json
```

Pi's `usage.output` maps directly to normalized output; the documented reasoning count is
already included there and is not added a second time. The four exclusive counts map as
`input` → `fresh_input`, `cacheRead` → `cache_read`, `cacheWrite` → `cache_write`, and
`output` → `output`. A cost total with `totalFromProvider: false` is a local estimate and is
absent from observed cost, never interpreted as free. A zero total is also absent. Only a
positive provider-confirmed total becomes `cost_usd`; absent cost remains
`observed_cost_usd: null` with the observer's unavailable reason, while the report's
`cost_usd` is repriced from configured assumptions.

The Claude fixture's first response is warm like a real one, so the example above names the
start point of its cold segment (line 4) instead of asserting that a whole transcript is usable.

## Dynamic compaction point: model limits, boundary spacing and the overshoot window

The threshold above is a per-profile optimum for a fixed successor profile and uniform growth.
A real session adds three facts the model must take in (operator 2026-12-26, DESIGN §12):

- **Model limit.** The usable prompt limit belongs to the model, not to the estate: the config
  carries per-model limits only (`context_window` sits on `[[role_profile]]` today; the
  direction is a per-model limit entry, everything else derived per session, any role).
- **Effective resume floor.** `B` is the ready prompt after a resume: harness base + resume
  package + the orientation reads actually performed (the `orientation` ledger), not the static
  package alone.
- **Boundary spacing.** Semantic boundaries are the feasible reset points. Their spacing in
  requests (`k`) and tokens (`d`) is estimated from historic `semantic_boundary` markers,
  favouring recent activity. A reset only happens at a boundary, not at the continuous optimum
  `x*`.

At a boundary with prompt `N` and next-unit estimate `(k, d)` the local delay-excess `D` above
compares reset-now with continuing through that unit; the overshoot decision is the same
comparison at the boundary itself. With `growth_per_call` the recent average (not the session
total):

```
finish_window      = k * growth_per_call                  # tokens to reach the next boundary
overshoot_allowed  = b + finish_window <= context_window - output_reserve
prefer_continue(b) <=> cost_continue(b, k, d, horizon) <= cost_reset_now(b, horizon)
```

`cost_continue` and `cost_reset_now` are the finite-horizon totals for the two policies that
`replay` already compares (a boundary-resetting policy and an adaptive one); the comparison
includes both `K` terms and the remaining horizon. The condition is a statement about the
chosen boundary, not a fixed token count: the session message carries `growth_per_call`, the
extrapolated `optimal_compact`, the estimate to the next boundary and whether finishing that
unit is cheaper than a stop-compaction just below the optimum. The message is a guideline;
the harness hard limit remains authoritative and the model cannot authorize an over-window
request.

## JSON contracts and limits

The emitted schemas are `compaction-batch/1` for `analyze`, `compaction-advice/1` for `advise`,
`compaction-boundary-replay/1` for `replay`, and `context-lifetime/1` for `lifetime`; each nested
analysis is `compaction-simulation/1`. Unavailable observations use `null` with a companion
status/reason, or an overall `urgency = "unavailable"` with `reason`. Infeasible forecasts name
their reason.

The engine and Pi adapter are deterministic for the same explicit files and configuration. They
have no wall clock, network access, session discovery, or state writes. `read_events` ignores
only an incomplete final JSONL line; a malformed complete line is refused with its line number.
The observer is in-memory and accumulates the explicit file; a production cursor, retention
policy and live sidecar are not part of this package.
