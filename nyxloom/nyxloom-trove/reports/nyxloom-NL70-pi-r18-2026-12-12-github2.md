# r18 independent review — NL‑70 “session-family usage report”

**Scope as reviewed:** base `3395b949d160874cc3c3b83586fbb26bb5f2561f`, head `0d7446cf8609aadb5473292522bda71f8ea6ac2c` (`before-state.txt`: `head=0d7446cf8609…`, `symhead=refs/heads/nyxloom-20261211_134740-nl70-usage`, `status_sha=untracked_sha=diff_sha=e69de29bb2d1d64…` = the empty blob, `recorded_utc=2026-12-12T16:15:20Z`). Read-only: no command, script, test, gate or process was executed, nothing was modified; the launch carried only `read`, `grep`, `find`, `ls`.

---

## §0 Contract 1 — review-material binding: **BOUND, no BLOCKED condition**

| artifact | value read |
|---|---|
| `base.txt` | `base=3395b949d160874cc3c3b83586fbb26bb5f2561f`, `base_source=origin/main-fallback` — equals the requested base |
| `commits.txt` | 41 lines; newest `0d7446cf8 docs(nyxloom): archive NL-70 review rounds`, oldest `14e977252 feat(nyxloom): add session-family usage reports`; the range begins at the declared base |
| `files.txt` | 32 paths (26 `M`, 6 `A`), all NL‑70 series paths; matches the frontmatter `scope.touch` exactly, no path in the prompt is missing and no extra path appears |
| `diff.txt` | 8,628 lines, 32 `diff --git` headers at 1, 21, 58, 79, 108, 132, 241, 349, 406, 427, 604, 1164, 1176, 1220, 1367, 1545, 1724, 1789, 1850, 2104, 2311, 2335, 2362, 2969, 3693, 4961, 5048, 5067, 5152, 5240, 5626, 8386 — one per changed file, last hunk (`tools/jsonl-metrics.py`) completes, not truncated |
| `status.txt` / `uncommitted.diff` | empty / empty |

One difference from r15–r17 worth naming rather than assuming: `base_source` is now `origin/main-fallback`, not `explicit`. The **value** still equals the requested base, and the gate receipt independently records `resolved.base = 3395b949…` with `base_resolution = "merge-base"`, so two sources agree on the same base SHA. Directions that can be *same* SHA but different intent are: (a) the operator's declared base and (b) the merge-base of the branch with `origin/main` — they coincide here. The literal head appears in `before-state.txt` (not in `commits.txt`, which prints 9-character abbreviations); a renderer assertion `HEAD == base…head` before writing `diff.txt` is still the one launcher-side hardening worth having.

---

## §1 Contract 2–5 — r17 findings recheck at this head

**R17‑F1 (reused-UUID condition also matched an ordinary same‑message duplicate) — CLOSED, and the fix is the precise discriminator r17 asked for.**
`usage_records.py:156-160` keeps the first record per safe `message.id`; `:166-181` now derives

```
stats.ambiguous_markers.update(
    marker for marker, message_ids in stats.message_ids_by_marker.items()
    if len(message_ids) > 1
)
```

`message_ids_by_marker` is populated per *call* record (`:145-146`) with `record.message_id or None`, so `{None, "A"}` and `{"A","B"}` are ambiguous (withheld, `:180-184`) while `{"A"}` (same UUID, same message id, identical repeat) and `{None}` (a lone missing ID) are not. `seen_markers` is gone (repo-wide grep: no hit). The documented meaning is now exact (`session_extract/README.md:281-283` “rows map to multiple message identities”, `DESIGN-GUIDE.md:301-304`, `CONSUMERS.md:1122-1124`).
Oracles: `tests/test_session_extract_usage_report.py:759-795` (same UUID + same `message.id` → `status == "complete"`, `input_tokens.total == 10`, `missing_records == 0`, only `duplicate_claude_usage`, and an explicit `"ambiguous_claude_usage" not in …`); `:871-908` (two message IDs on one marker → `indeterminate`, `missing_records == 2`, exact `ambiguous_claude_usage` detail, schema-validated); `:581-599` (same marker → `stats` rows blank **and** `metrics.load_calls == []`). Family, `extract-report` and `jsonl-metrics` now agree because all three consume `ClaudeDedupeStats.ambiguous_markers` (`stats.py:627`, `jsonl-metrics.py:219`). *Residual (oracle, not behaviour):* no fixture exercises a lone missing ID (`missing_records == 1`, singular detail) or the documented `None`+safe‑ID case; both exist in code and in docs — see R18‑N3.

**R17‑F2 (a boundary row could own usage) — CLOSED.**
Owner selection (`stats.py:611-616`) skips `OPERATOR_TEXT`, `QA_PAIR`, `LIFECYCLE_MARKER`; a message whose rendered events are boundary‑only gets no map entry, so `:630-634` leaves `usage = None` and **does not** set the copy flag. `first_response` skips flagged rows (`:1115-1121`). Oracle `tests/test_session_extract_stats.py:142-186`: the AskUserQuestion-first fixture asserts `boundary.kind == "qa" and boundary.usage_duplicate`, `response.usage_duplicate is False`, `response.input_tokens == 12`, `blocks[0].first_response_input_tokens == 12`, `n_trailing_calls == 0`; the boundary-only file asserts one `qa` row with `usage_duplicate is False`.
**Contract 3 second half — the boundary-only omission is acceptable and honestly stated.** `session_extract/README.md:128-131` (“Boundary-only messages have no row to own their usage, so no boundary row absorbs it”) and `DESIGN-GUIDE.md:299-301` say it; the alternatives (attribute to the trigger row, or mark the family indeterminate) would both be worse — the first publishes usage on a row whose own invariant is “never carries usage”, the second makes a rare, structurally explainable shape look like a defect. One wording gap: the README does not say the *consequence* (that message's tokens are then absent from `First response`/`sum`/`footer` while the totals still read numeric) — R18‑N1.

**R17‑F3 (counters still counted copies) — CLOSED.**
`stats.py:1126-1129` filters `current`/`trailing` for `not r.usage_duplicate` into `n_trailing_calls`, `n_checkpoints`, `n_minor_updates`; `tool_call_counts` is the only count left unfiltered (see R18‑F2). Oracle `tests/test_session_extract_usage_report.py:524-554` asserts `n_trailing_calls == 0`, `n_checkpoints == 0`, `n_minor_updates == 1`, `"↳agents" not in render_condensed(blocks)`, `footer.split()[3] == "12"` on the text/tool/text shape, plus direct `_sum_recorded == 12`, `_block_cost == 0.25`, `_peak_context == 20` over `[counted, duplicate]`. That is a behavioural count assertion, not a coverage-only witness.

**R17‑F4 (positive attribution path unoracled; UUID scheme manufactured collisions) — CLOSED, and the fixture is the real corpus shape.**
`_claude_call` now derives the row UUID from a counter (`tests/test_session_extract_usage_report.py:35,55`), so identity no longer depends on `timestamp+model`. The attribution fixture is `[text (representative)] / [tool_use copy] / [text+tool_use copy]` with one shared `message.id`, exactly the shape the plan document records; the positive “a copy owns the usage” path is the new AskUserQuestion test above (the representative's only event is a boundary, so the text row owns `usage_by_message_id[message_id]`). The branch not covered is a representative record that emits *no* event at all (a generic tool-use-only first line) — same owner-map logic, different branch; noted as a residual, not a defect.

**R17‑F5 (DESIGN-GUIDE had the “what”, not the “why”) — CLOSED, adequately.**
`DESIGN-GUIDE.md:289-308` now states: usage belongs to a safe `message.id`, so `extract-report` “attributes it once to the first rendered non-boundary row and marks later rows as copies, not missing usage; if no non-boundary event renders, no boundary row owns that usage”; and “A reused row UUID withholds usage when its rows map to different message IDs (including a missing ID alongside a safe ID), because that marker no longer identifies one message; repeats that map to the same safe ID remain ordinary message duplicates”. That is the *why* in two sentences, exactly as recommended (a copy is not evidence of absence; the marker is no longer an identity). The rejected alternative (attribute to the representative row) is implied by “first rendered non-boundary row”, not spelled out — acceptable.

---

## §2 Contract 6 — series-wide recheck at `0d7446c`

| item | status |
|---|---|
| r11 H‑1 (two-pass index ⇒ false `complete`) | closed: one pass, buffer-then-resolve, no `claude_usage_index_mismatch` anywhere |
| r12 N‑1 conflicts withheld in every aggregate | closed: `_Totals.add` counts a withheld record as `missing` (`usage_report.py:96-119`); `_token_dimension` nulls only on `missing > 0` |
| r12 N‑2 disclosure survives an I/O abort | closed: `conflicting_ids`/`ambiguous_markers` complete before the yields, error re-raised after (`usage_records.py:172-190`) |
| r12 N‑3 first-row metadata, source order | closed (`_claude_usage_signature` excludes metadata; `replace()` keeps it) |
| r12 N‑4…N‑9 | closed: memory claim per surface (README/DESIGN-GUIDE/CHANGES); `missing_records` cause; costs not counted as zeros; rejected two-pass rationale; partial-read record count in both error branches (`usage_report.py:591-608`); “read once” wording |
| r13 F‑1/F‑2/F‑3/F‑6/F‑7 | closed: singular/plural + first one-based physical line; query-row arm per session; `_try_resolve_path` is the single resolver; live-transcript `partial` documented as expected |
| r15 F‑1 (invented `0.0s`), F‑2 (Pi int overflow), F‑H (converter matrix) | closed: label clause conditional (`stats.py:1415-1420` region, oracle `tests/test_session_extract_stats.py:682-687`); `_pi_cost_map` validates through `_cost` first and keeps ints (`usage_records.py:339-352` + oracle `tests/test_session_extract_pi_surfaces.py:941-952`); matrix classifies by behaviour with `else: raise AssertionError` |
| privacy | **no finding.** Records/issues/JSON/rendered text carry counts, markers, message ids, tool *names* and paths only; the malformed paths discard the exception object; read-error details are `type: message` (positions and paths, no row content). Negative assertions (`"PRIVATE …" not in repr/rendered`) cover the new paths. |
| schema / closed vocabulary | **no finding.** `session-family-usage-v1.schema.json` is additive-only; `ambiguous_claude_usage` is already in the enum (`:49`); `trigger` stays a nullable free string; reports validate in the witnesses (`tests/…:186-213`, `:871-908`). |
| family status precedence | **no finding.** `indeterminate > partial > complete`, informational never downgrades (`usage_report.py:999-1003`), `complete` witness at `tests/…:759-795`. |
| adapter boundaries | **no finding.** `DetectionError.ambiguous` distinct; ambiguous linked run → `unsupported_run_log` partial without prescribing `--format`; `_fallback_marker` shared by full and streaming Codex readers (`adapters/codex.py:710-728`). |
| shared-reader API compatibility | **no finding.** `iter_jsonl_records`/`iter_usage_records` keep their positional signature, callbacks are keyword-only `None`-defaulted; every pre-existing caller is unchanged. |
| CLI grammar + generated surface docs | **no finding.** `extract-usage` registers 5 options + positional (`cli_registry.py:1440-1448`), `--every` (`_positive_int`) and `--runs-dir` (`_nonempty_path`) refuse before resolution, `CLI-REFERENCE.md`, `HARNESS-CLI-SPEC.md`, `harness-cli-surface.json`, `harness-cli-review.toml` agree line for line, `USAGE.md`/`README.md` list the verb. |
| report docs | one nit (R18‑N1, R18‑N4); README/CONSUMERS/DESIGN-GUIDE/CHANGES/CLI-REFERENCE are otherwise accurate against code. |
| test quality | behavioural throughout (counts, aggregate output, negative assertions); gaps only where R18‑F1/F2 and R18‑N3 point. |

---

## §3 Findings

Severity: MEDIUM changes what a report publishes or mislabels; LOW survives a green gate but states something false; NIT is polish.

### R18‑F1 — **LOW** (doc claim not implemented for one row order; a real call is silently dropped)
- **Where:** `nyxloom/tools/jsonl-metrics.py:196-229` (`_iter_indexed_claude_calls`), `:162-191` (`_iter_tool_uses_full_records`); claim at `docs/AGENT-INFRA-FACTS.md:190-197`.
- **Evidence:** the doc says “Tool uses from those rows are omitted **unless another copy of the same `message.id` has a timezone-qualified timestamp**, in which case they share that message's call index.” The index is built only from what `iter_unique_claude_messages` yields, and that helper yields **only the first record per `message.id`** (`nyxloom/src/nyxloom/session_extract/usage_records.py:156-160`); `jsonl-metrics.py:221-226` then skips that record when its own timestamp is unusable. So the guarantee holds only when the qualified-timestamp copy precedes the malformed one — which is exactly the fixture order (`tests/test_session_extract_usage_report.py:493-497` sets `repeated["timestamp"] = "not-a-timestamp"` on the **second** copy). Reverse the two lines and the message has no call index at all: `_iter_tool_uses_full_records` filters on `usage.message_id not in index_by_message_id` (`:176-181`), so both copies' tool blocks are dropped, and `load_calls` loses a call whose usage is fully recorded and timestamped elsewhere.
- **Impact:** the facts document agents read to reason about `orient`/`readset` states a remedy the code does not provide, and `curve`/`simulate`/cost totals under-count one call per affected message — the silent-shrink shape whose excluded-row count NL‑92 exists to add. Reachability needs a Claude line with an unusable `timestamp` that is also the first content-block row of its message; the recorded corpus shape (one line per content block, ~1.9× duplication on 5,000+ requestIds, `docs/plan-usage-analysis-2026-10-28.md:33-36`) makes “which copy is first” arbitrary.
- **Smallest adequate correction:** while `_iter_indexed_claude_calls` already holds all `usage_records` in memory, build `first_qualified_ts_by_message_id` from them and use it when the representative's timestamp is unusable (`timestamp = _parse_ts(usage.timestamp) or map.get(usage.message_id)`). Tool indices then follow automatically. Add one fixture with the malformed copy **first** asserting `len(load_calls) == 1` and that both copies' tool blocks keep index 0.

### R18‑F2 — **LOW** (copies now lose `tools_called`; real tool calls disappear from the tool summary and the tools column)
- **Where:** `nyxloom/src/nyxloom/session_extract/stats.py:683` (`tools_called=list(usage.tool_names) if usage else []`), `:681-682` (`model`/`effort`), consumed at `:1126-1129` (block `tool_call_counts`), `:1328` (CSV column `tools_called`), `:1547-1551` (`↳agents` `top_tools` summary).
- **Evidence:** for a copy row `usage` is `None` by construction (`:637`), so `tools_called` is `[]` — and the *owner* row's tool names come from the representative record only (`usage_by_message_id` = the first record for the message). In the series' own fixture the representative line is the text-only line, so `repeated`'s `read` and `last`'s `edit` tool blocks are attributed to **no row**: `build_blocks` yields `tool_call_counts == {}`, and since `n_trailing_calls == 0` the `↳agents` row that prints the tool summary is not rendered at all (`tests/test_session_extract_usage_report.py:544`). The AskUserQuestion boundary row loses `AskUserQuestion` the same way. Before this series each rendered row carried its own record's tools, so these tool calls were listed (once per copy).
- **Impact:** `extract-report` — the operator overview — silently loses agent tool work for the transcripts the series set out to account for honestly; on the measured corpus (text / tool_use / text+tool_use) the only evidence of the tool calls vanishes, which reads as “no tools ran”. `report-detailed`/CSV show a blank `tools_called` cell for a row whose source record has `tool_use` blocks. Tool names are an *event* fact, not usage, so “a copy carries no usage” does not justify blanking them; the docs only promise blank *usage* fields (`session_extract/README.md:131-135`).
- **Smallest adequate correction:** carry each row's own tool names independently of the usage decision — e.g. add `tool_names_by_marker` to `ClaudeDedupeStats` (content-free, populated in the same single pass) and use it for `tools_called`, leaving token/cost blanking and the aggregation exclusion as they are. Keep `model`/`effort` blanking (defensible, and the family reader's documented first-row metadata rule covers it). Extend the existing text/tool/text fixture to assert `blocks[0].tool_call_counts` contains the copy rows' tools.

### R18‑F3 — **NIT** (doc accuracy): the README's `missing_records` sentence omits the ambiguous case that CONSUMERS and the code both have
- **Where:** `nyxloom/src/nyxloom/session_extract/README.md:213-214` vs `nyxloom/docs/CONSUMERS.md:1122-1124` and `usage_report.py:96-119`.
- **Evidence:** README: “Rows withheld because their Claude ID is unidentified or conflicted also increment `missing_records`”. CONSUMERS: “… unidentified or conflicted, **or their row UUID is ambiguous**, also count in `missing_records`”. Code counts every withheld record as `missing`, and the ambiguous witness pins `missing_records == 2` (`tests/…:860-899`). So the README under-describes its own surface in the one place a consumer is told how to read `missing_records`.
- **Impact:** a developer-facing document (the package README) tells a reader that an ambiguous UUID leaves `missing_records` alone, contradicting the consumer guide and the report.
- **Smallest correction:** one clause: “Rows withheld because their Claude ID is unidentified or conflicted, or their row UUID maps to multiple message identities, also increment `missing_records`.”

### R18‑N1 — NIT: the boundary-only omission is stated but its consequence is not
`session_extract/README.md:130-131` says no boundary row absorbs a boundary-only message's usage; it does not say that the tokens are therefore absent from the block's `First response`/`sum_*` columns and footer while those totals still read numeric. One clause (“…so that message's tokens are absent from the block and session aggregates”) makes the omission unmissable. **Also** `DESIGN-GUIDE.md:299-301` carries the rule but not this consequence.

### R18‑N2 — NIT (maintainability, one concept in two forms): boundary kinds are declared twice
`stats.py:613-616` filters owner candidacy by `EventKind.OPERATOR_TEXT/QA_PAIR/LIFECYCLE_MARKER` while `build_blocks` uses the string set `_BOUNDARY_KINDS = {"operator","qa","lifecycle"}` (`:1056`, applied at `:1172`). A future fourth boundary kind added to one table silently re-opens R17‑F2 in the other. The loop already has `_event_kind_str(ev, checkpoint_threshold)` available; deriving candidacy from it (`if kind in _BOUNDARY_KINDS: continue`) makes one table the source of truth.

### R18‑N3 — NIT (oracle gap, not behaviour): no witness for the lone missing ID, nor for `None` + safe ID
`tests/test_session_extract_usage_report.py:830-868` covers **two** unsafe IDs (plural detail, `missing_records == 2`). Neither a single unsafe-ID row (singular detail, and the negative “not also ambiguous” claim) nor the documented `{None,"A"}` marker reuse is exercised, although the code and `DESIGN-GUIDE.md:301-302` both assert them. Two one-line fixtures close it.

### R18‑N4 — NIT (compatibility/undocumented shape): `usage_duplicate` now appears in `extract-report`'s per-row JSON
`extract-report` prints `dataclasses.asdict(row)` for `report-detailed`/CSV JSON (`src/nyxloom/cli.py:1719`), so the new `CallRow.usage_duplicate` key is published. That is additive and harmless for consumers reading fields, but nothing documents it, and the CSV header list is fixed (`stats.py:1306-1315`) so the two JSON/CSV shapes now differ by one key. Either document the key in `CLI-REFERENCE.md`'s `extract-report` row or drop it from `asdict` output.

### R18‑N5 — NIT (presentation, one value two labels): `manual` renders as `Steered` in `extract-report`, `manual` in `extract-usage`
`stats.py:1403` (`_COMPACT_LABEL = {"auto": "Auto", "manual": "Steered"}`) vs the family report's raw `trigger` and the documented vocabulary (`CONSUMERS.md:1089-1093`, “the known common values are `auto` and `manual`”). NL‑70 asked for “auto/steered”; both satisfy it, but a reader comparing the two reports sees two names for one closed value. One clause in `CONSUMERS.md` (“`manual` is rendered as `Steered` in `extract-report`”) is enough.

### R18‑N6 — NIT (pre-existing, adjacent): `jsonl-metrics.load_calls` still turns unknown dimensions into measured zeros
`tools/jsonl-metrics.py:152-157` (`usage.input_tokens or 0`, …) now copies a projection that distinguishes `None` from `0`, so a call admitted because *one* dimension is valid reports the others as `0`. This predates the series and NL‑92's coverage contract would fix it; worth naming so the next closer does not think the shared projection already settled it.

---

## §4 Design critique — is there a simpler or more robust shape? (Contract 8)

1. **Message-versus-event accounting: right model, four side tables, one duplicated truth.** The behaviour is now correct and the policy is stated, but it is realised as four lookups computed per call to `build_call_rows` (`usage_by_message_id`, `message_id_by_marker`, `first_rendered_row_by_message_id`, and a per-row `usage_duplicate` flag that must be honoured at six call sites — `_sum_recorded`, `_block_cost`, `_peak_context`, `first_response`, three counters, and now `tools_called` must *not* honour it). Every r17 finding except F1/F5 is a site that forgot the flag. A single helper `yield (event, owning_usage_or_None, is_copy)` from one pass, consumed by `build_blocks` and the counters, would make “a copy is not a call, not a token, not an aggregate” a property of the row rather than a rule repeated per column, and it would delete the boundary-kind duplication in R18‑N2 at the same time (the helper knows what it excluded and why). I would do this before R2, not before this merge.
2. **Single-pass identity policy is sound and should stay.** A two-pass index can mark an id consumed and then discard a later conflicting copy (the documented rejection in `DESIGN-GUIDE.md:292-298`); buffering content-free records and ordered event references closes that race at O(normalized rows). The precision fix in R17‑F1 shows the whole policy now reduces to one predicate over `message_ids_by_marker` — that set is the exact discriminator, so nothing else should be consulted for identity (i.e. `stats.py:599-605`'s extra `None not in message_ids` and `marker not in ambiguous_markers` guards are now redundant; harmless, but they invite a third opinion later).
3. **`jsonl-metrics.py` now reads each transcript twice for `readset`/`orient`/`boundaries`** (`_iter_tool_uses_full_records` calls `_iter_indexed_claude_calls`, then re-reads via `iter_jsonl_records`), and still materialises every usage record. The family report's O(n) buffer is justified in the docs; this second full pass over multi-MB files is not mentioned anywhere, and a bounded spool (or yielding `(call_idx, tool blocks)` from the index pass) would halve the IO with no semantic change. `AGENT-INFRA-FACTS.md` is the right place for the note if the pass stays.
4. **R18‑F1/F2 both come from the same design choice:** “the representative record owns everything about the message” — usage (correct), and, by accident, tools and the indexed timestamp (incorrect). The robust rule is “usage belongs to the message; tools and timestamps belong to the row”. Stating that in `DESIGN-GUIDE.md:299-304` would have made both findings visible before implementation.
5. **What I would *not* change:** withholding on multi-identity markers (R17‑F1's precise predicate), the rejected alternatives for boundary-only messages, the family/`extract-report`/`jsonl-metrics` three-surface agreement test, and the fail-loud converter matrix.

---

## §5 What this review did not establish (by reading)

- That a real Claude message records its AskUserQuestion `tool_use` before its text block, or that a real line lacks a usable timestamp as the *first* block of its message. R18‑F1/F2 mechanisms are read from the adapter/reader code plus the recording shape in `docs/plan-usage-analysis-2026-10-28.md:33-36`; frequency needs one real-transcript pass (block order per message, and a `uuid`/`message.id`/timestamp-frequency scan).
- That the generated CLI artifacts (`HARNESS-CLI-SPEC.md`, `harness-cli-surface.json`, `harness-cli-review.toml` `reviewed_signature`s) byte-match what the installed `cli_extended` wheel emits; I verified route/option/type/default/choice/refusal agreement with `cli_registry.py` and `CLI-REFERENCE.md` only.
- The literal head as `git` sees it (no `git` in this run); binding rests on `base.txt`, `commits.txt`, `before-state.txt` and the gate receipt's `run-gate.commit`.
- That `Path.resolve(strict=False)` raises `RuntimeError` for the shapes `_try_resolve_path` guards; the witness injects the exception, so the guard's necessity is inferred, not observed.

---

## §6 Gate receipt (Contract 7) and handover verdict

**Receipt verified:** `artifacts/release-program-20261027/logs/rgw-tester-unified-20261212T160922-v1001.verdict-1.json` — `outcome: PASS`, `exit_code: 0`, `lane: tester-unified`, `scope: S1`, `commit: 17fb2c4424b0423fe5cae4633d74f1dfc1170bd0`, `resolved.base: 3395b949d160874cc3c3b83586fbb26bb5f2561f` (`merge-base`), R0 `PASS` and R1 `PASS` with `covered/executable = 2092/2092`, `branches_covered/total = 454/454`, `pct: 100.0`, `source_roots: ["src", "tools/jsonl-metrics.py"]`, `env_declared PYTHONPATH=src`, `assay_version 12.4.2.dev2350+g17fb2c442`; the log corroborates (`tester-unified: PASS (exit 0)`, `run-gate: bound run-gate.commit=17fb2c4424b0423fe5cae4633d74f1dfc1170bd0 (host checkout verified at this commit)`, ended 16:12:01Z). It is for the code head **before** docs-only archive commit `0d7446c`, which touches no judged path, and it is **not** used as behaviour evidence anywhere above — every claim is read from source, schema, docs or tests at this head.

**One process gap, not a behaviour gap:** the narrow `session-extract` lane in `nyxloom/assay.toml` (whose judged source scope is exactly this package, and whose `require_branch = true` comment says its judge is the branch gate) has **no receipt at this head**; only `tester-unified` ran. Its changed-line measurement covers the same lines repo-wide, so this does not weaken the behaviour verdict, but the narrower lane's own R0/R1 and its R2 remain outstanding before this package is release-ready.

**Blockers: none.** No finding prevents merge on correctness, privacy, schema, CLI or family-status grounds; R17‑F1…F5 are closed with behavioural witnesses, and the three series contracts (shared reader, three-surface agreement, report/docs in sync) still hold at this head.

**Non-blockers, in the order I would spend the effort:**
1. **R18‑F2 (LOW, new in `17fb2c4`)** — copies lose `tools_called`; the `↳agents` tool summary and the tools column drop real tool calls on the measured transcript shape. One mapping plus one assertion.
2. **R18‑F1 (LOW, new in the same range)** — the facts-document guarantee holds only for one row order; a fully measured, timestamped call can be omitted from `load_calls`. Fall back to the first qualified-timestamp copy, and add the reversed-order fixture.
3. **R18‑F3, R18‑N1 (NIT docs)** — two clauses: ambiguous rows count in `missing_records`; boundary-only tokens are absent from aggregates.
4. **R18‑N2, R18‑N3, R18‑N4, R18‑N5, R18‑N6 (NIT)** — one-table boundary kinds, two small fixtures, one documented JSON key, one label clause, one named pre-existing zero-folding.
5. Optional, design-only: the single `(event, owner_usage, is_copy)` pass and splitting `render_usage_report` out of `usage_report.py` (~1,260 lines holding reader policy, resolution, aggregation, status ladder and renderer).

**R2 note.** The `session-extract` lane needs R2 for its release gate; name **R18‑F1** (indexed-representative timestamp), **R18‑F2** (`if usage else []` on `tools_called`), the R17‑F1 predicate (`len(message_ids) > 1` at `usage_records.py:173-177`), the owner-kind filter (`stats.py:613-616`) and the three `not r.usage_duplicate` filters as inspection points: a campaign that re-widens the ambiguity predicate must be killed by `tests/test_session_extract_usage_report.py:759-795`, and one that drops the owner filter or the copy filters must be killed by `tests/test_session_extract_stats.py:142-186` and `tests/test_session_extract_usage_report.py:524-554` (and, after R18‑F1/F2, by their new fixtures).

**Handover verdict: acceptable to merge.** The round does what it set out to do at the object level that mattered: usage belongs to the message, so it is attributed once to the first rendered non-boundary row, copies are excluded rather than made unknown, counters and aggregates honour the same flag, a reused UUID is withheld only when it genuinely stops identifying one message, and every one of those rules is now in the three adopter documents as well as the design guide. What remains is one design choice applied to two facts it should not own (tools and the indexed timestamp — R18‑F1/F2), a handful of one-clause documentation gaps, and two small oracle gaps. None changes a number `extract-usage` publishes today; R18‑F1/F2 change what `extract-report` and `jsonl-metrics` show, and under this estate's “bugs are folded in, not parked” rule they belong in this wave or an explicit decision, not a silent carry-forward.

**Blockers: none. Non-blockers: R18‑F1 (LOW), R18‑F2 (LOW), R18‑F3 / R18‑N1…N6 (NIT).**
