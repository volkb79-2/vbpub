# r17 independent review — NL‑70 “session-family usage report”

Series `nyxloom-20261211_134740-nl70-usage` · `input_revision: 750ceaa3717696d8c8b429a9cf20769a3f4f1cf3` · read-only; no command, script, test or process was run.

---

## §0 Review-material binding — **BOUND**

| artifact | value read |
|---|---|
| `base.txt` | `base=3395b949d160874cc3c3b83586fbb26bb5f2561f`, `base_source=explicit` |
| `head.txt` | `head=750ceaa3717696d8c8b429a9cf20769a3f4f1cf3`, `symhead=refs/heads/nyxloom-20261211_134740-nl70-usage` |
| `before-state.txt` | same head **and** symhead; `status_sha`/`untracked_sha`/`diff_sha` = `e69de29b…`; `recorded_utc=2026-12-12T15:40:48Z` |
| `status.txt` / `uncommitted.diff` | empty / empty — no uncommitted change at review start |
| `commits.txt` | head commit `750ceaa test(nyxloom): keep Claude row UUIDs distinct`; prior `1a143e5 fix(nyxloom): preserve Claude duplicate usage totals`; range starts at the declared base |
| `files.txt` | 30 paths, all readable in the worktree; every entry is in `diff.txt`, whose last hunk (`tools/jsonl-metrics.py`) completes — not truncated |
| `gate.txt` | `run=rgw-tester-unified-20261212T153831-v1001`, `code_head` = `run-gate.commit` = `750ceaa3717…`, `base=3395b949…`, R0/R1 PASS, 2062/2062 lines, 452/452 branches |

The receipt **binds to the stated head** (contract item 8). It is not used as behaviour evidence anywhere below; every claim is read from source, schema, docs or tests at this head.

---

## §1 r16 findings — all four closed, with two residual caveats that become R17 findings

**R16‑F1 (duplicate rows made aggregate totals unknown). Closed.** Usage is now attached to the **first rendered event** for a safe `message.id`, and later rendered rows are explicitly flagged:
* `stats.py:598-616` builds `usage_records`, `usage_by_marker`, `usage_by_message_id` and `message_id_by_marker` (from `claude_dedupe.message_ids_by_marker`, excluding ambiguous/multi-id/None-bearing markers), then pre-computes `first_rendered_row_by_message_id` over the same event stream.
* `stats.py:621-629`: an event whose marker belongs to a message takes `usage_by_message_id[message_id]` when it is the message's first rendered row; otherwise `usage_duplicate = True` and `usage = None`.
* `stats.py:1049-1056` `_sum_recorded(rows, field_name)` skips `usage_duplicate` rows; `:1057-1075` `_block_cost`/`_peak_context` do the same. `usage_duplicate` is documented as *not* evidence of missing usage (`:194-196`).
* Witness: `tests/test_session_extract_usage_report.py:483-549` — the real corpus shape `text (representative) / tool_use (unrendered copy) / text+tool_use (rendered copy)`: first row `input_tokens == 12`, every later row `None` **and** `usage_duplicate`, `blocks[0].first_response_input_tokens == 12`, `sum_input_tokens == 0`, `sum_cache_read_tokens == 0`, `peak_context_size == 20`, footer `in` column `12`, and direct unit checks `_sum_recorded([counted, duplicate]) == 12`, `_block_cost == 0.25`, `_peak_context == 20`.
* Genuine unknowns are preserved: conflicts (`:754-782`), unidentified ids (`:819-857`) and uuid-ambiguous rows (`:599`, `:860-899`) still yield blank dimensions and `missing_records`.

**R16‑F2 (agent-infra timestamp disclosure). Closed, verbatim as recommended.** `docs/AGENT-INFRA-FACTS.md:194-198`: “Missing, invalid, and naive timestamps are excluded from call and tool indices. Tool uses from those rows are omitted **unless another copy of the same `message.id` has a timezone-qualified timestamp, in which case they share that message's call index**. Readset, orientation, and boundary outputs do not currently report an excluded-row count.” Matches `tools/jsonl-metrics.py:158-190` and the witness at `test_…:493-497` (`(0,"tool-first")` **and** `(0,"tool-repeated")` for a copy with `timestamp="not-a-timestamp"`).

**R16‑F3 (reused row UUIDs). Closed on all three surfaces.** `usage_records.py:147-150` records the marker→message-id set and flags repeated markers; `:180-184` withholds any record whose marker is ambiguous; `usage_report.py:649-659` emits the new **indeterminate** `ambiguous_claude_usage` issue (singular/plural arms); `stats.py:621-623` blanks both rows; `tools/jsonl-metrics.py:217-218` omits them. Schema accepts the code (`session-family-usage-v1.schema.json:49`). Witness `test_…:860-899`: `status == "indeterminate"`, `assistant_calls == 2` retained, `input_tokens == {"total": null, "recorded_total": 0, "missing_records": 2}`, exact issue detail, `jsonschema.Draft202012Validator(...).validate(report)`; cross-surface agreement asserted at `test_…:581-599` (`ambiguous_rows` blank, `metrics.load_calls == []`). Documentation updated at `session_extract/README.md:131-133, 243, 271-279`, `CONSUMERS.md:1122-1124, 1133-1140`, `CHANGES.md:31-33`.

**R16‑F4 (dead dedupe state). Closed.** `unknown_markers` and `duplicate_markers` are gone from `ClaudeDedupeStats` (`usage_records.py:78-86`, five fields). The replacement `message_ids_by_marker` has exactly one consumer (`stats.py:604-609`). Every retained field has a consumer and an oracle: `duplicate_rows` → informational `duplicate_claude_usage` (`test_…:785-807`, `status == "complete"`), `conflicting_ids` → parametrized conflict witness (`:754-782`), `unidentified_rows` → `:819-857`, `ambiguous_markers` → `:860-899` plus `jsonl-metrics`.

The two caveats that survive this closure are reported below as **R17‑F1** (the ambiguous condition now also matches an ordinary identical duplicate) and **R17‑F4** (the positive attribution path has no oracle).

---

## §2 Series-wide recheck at `750ceaa` — no regressions

| item | status |
|---|---|
| r11 H‑1 (duplicate id dropped without comparison → false `complete`) | closed: single pass, buffer-then-resolve (`usage_records.py:121-190`); no index/second pass; no `claude_usage_index_mismatch` anywhere |
| r12 N‑1 conflicts withheld in every aggregate | closed: `_Totals.add` (`usage_report.py:96-119`) counts withheld records as `missing`; `_token_dimension` (`:66-71`) nulls only on `missing > 0` |
| r12 N‑2 conflict/ambiguity disclosure survives an I/O abort | closed: `conflicting_ids` and `ambiguous_markers` are complete before the yields, error re-raised after (`usage_records.py:172-190`) |
| r12 N‑3 first-row metadata + order | closed (`_claude_usage_signature` excludes metadata; `test_…:785-807` asserts `models == ["model-a"]`, `efforts == ["high"]`) |
| r12 N‑4…N‑9 | closed (memory/one-pass rationale `DESIGN-GUIDE.md:289-298`; record count in both error branches `usage_report.py:591-608`; costs not zeroed) |
| r13 F‑1/F‑2/F‑3/F‑6/F‑7 | closed; singular/plural and query-row arms witnessed (`test_…:1057-1059, 1098-1099, 1307-1316`); one guarded resolver (`_try_resolve_path`, `:486-502`) |
| r14 r15 r16 follow-ups | closed (Pi duration `stats.py:1364-1372` + oracle `test_session_extract_stats.py:635-641`; Pi cost overflow `test_session_extract_pi_surfaces.py:941-952`; Pi cross-surface tokens `test_…:1442-1505`) |
| privacy | no change: new state is marker + message id + sets, no content; `_unknown_claude_usage` still blanks dimensions; content-free witnesses unchanged |
| schema / closed vocabularies | additive only: `ambiguous_claude_usage` added to the issue enum (`schema:49`) and documented; report still validates |
| family status precedence | unchanged: `indeterminate > partial > complete`, informational excluded (`usage_report.py:999-1003`) |
| shared-reader behaviour | `iter_usage_records`/`iter_jsonl_records` signatures unchanged; ambiguity withholding is internal to the shared dedupe helper |
| adapter boundaries | unchanged (`DetectionError.ambiguous`, shared Codex fallback markers) |
| CLI grammar | unchanged; `extract-usage` registration, refusals and `HARNESS-CLI-SPEC.md`/`harness-cli-surface.json` entries still agree |
| documentation sync | README/`session_extract/README`/CONSUMERS/CHANGES updated; the *why* gap is **R17‑F5** |

---

## §3 Findings

### R17‑F1 — **LOW** — the “reused UUID” condition also matches an ordinary identical duplicate, turning a benign row into an indeterminate, usage-withholding one

`nyxloom/src/nyxloom/session_extract/usage_records.py:132, 147-150, 166-168, 180-184`; `nyxloom/src/nyxloom/session_extract/usage_report.py:649-659`; `nyxloom/tools/jsonl-metrics.py:217-218`; claims at `nyxloom/src/nyxloom/session_extract/README.md:131-133, 277-279` and `nyxloom/docs/CONSUMERS.md:1122-1124`.

**Evidence.** `ambiguous_markers` is populated whenever the *same marker* recurs among call records (`:147-149`). Two very different inputs satisfy that test:

1. one UUID reused across two **different** message ids — the case the review asked for; and
2. one UUID on two rows of the **same** message id (a repeated write of the same row). Here `message_ids_by_marker[X] == {"A"}`, the second row is already collapsed by the message-id path (`stats.duplicate_rows += 1`, `:166`), signatures are identical, and the family surface's own contract treats this as *informational* (`duplicate_claude_usage`, `status == "complete"`, `test_…:785-801`).

But `:180-184` withholds every record whose marker is ambiguous, so input (2) is also blanked, and `usage_report.py:649-659` emits an **indeterminate** `ambiguous_claude_usage` alongside the informational `duplicate_claude_usage` for the same row pair. `jsonl-metrics.py:217-218` then drops that message's call index entirely (and with it the message's tool blocks, `:173-190`). The documented meaning is false for input (2): README `:277-279` says the marker is “reused across assistant rows; usage for those rows is unknown because the events cannot be associated with one message ID” — here they *can* be associated, and the copies are identical.

This is the estate's **superset refusal** shape: the alarming status is reachable from an ordinary, legitimate state.

**Impact.** An ordinary duplicated row (a retried/rewritten write reusing its UUID) makes the whole family `indeterminate`, blanks a call whose usage is known, and hides that call's tool blocks from `jsonl-metrics` readset/orientation. Two contradictory issues describe one row pair. Reachability is not proven for the measured corpus (the 2026‑10‑28 measurement records one line per content block with distinct `uuid`s, `docs/plan-usage-analysis-2026-10-28.md:33-36`), so this is a latent false positive rather than a demonstrated one — it becomes MEDIUM the moment any transcript repeats a row UUID.

**Smallest adequate correction.** Derive the set from what already distinguishes the cases, after the loop: `stats.ambiguous_markers = {marker for marker, ids in message_ids_by_marker.items() if len(ids) > 1 or None in ids}`, and delete `seen_markers`. That is behaviour-identical for input (1) (the existing family and stats witnesses still pass) and leaves input (2) as the informational duplicate it already is through the message-id path. Add the one-line negative witness: same UUID, same `message.id`, identical usage → `status == "complete"`, `usage_records_observed == 1`, no `ambiguous_claude_usage`.

### R17‑F2 — **LOW** — the attribution owner can be a boundary row, whose usage no block aggregate counts

`nyxloom/src/nyxloom/session_extract/stats.py:611-616` (owner selection), `:302-309` (`_event_kind_str`), `:1046` (`_BOUNDARY_KINDS`), `:1145-1147` (boundary starts a block), `:1113-1122` (trigger tokens never reach `first_response_*`/`sum_*`); stated invariant at `:234-243`.

**Evidence.** The owner is “the first rendered event for the message” with no kind filter (`:611-616`). Boundary kinds are `operator`, `qa`, `lifecycle` (`:1046`), and `build_blocks` makes every boundary row the **trigger** of a block — so its own token fields are never summed (`:1105-1106, 1113-1122`). An assistant record's AskUserQuestion block emits a `QA_PAIR` event carrying the record's uuid, unconditionally (`adapters/claude_code.py:1200-1208`), so a message whose AskUserQuestion block is written before its text block (or which has no text block) has a `kind="qa"` row as its first rendered event. That row becomes the owner, receives the message's usage, and the later rendered text row is flagged `usage_duplicate` — so the message's usage reaches no aggregate: `sum_*` becomes `0`, and if the flagged row is the block's first response, `first_response_input_tokens` becomes `None` and the footer becomes `—`.

The block docstring still asserts the opposite invariant: “the boundary row itself … NEVER carries usage in any of the three formats” (`:234-243`), justified by 0 of 706 real rows in one replay. The new attribution rule can violate it.

**Impact.** A real API call's tokens silently vanish from `extract-report` aggregates for that shape (and the stated invariant no longer holds). Reachability is low — it needs a message whose first recorded content block is the AskUserQuestion `tool_use` (block order is not established by reading) — but the mechanism is proven from the adapter, and it is the same “usage counted nowhere” failure R16‑F1 was about.

**Smallest adequate correction.** Restrict owner selection to rendered events whose kind is not in `_BOUNDARY_KINDS` (the threshold is already in scope at `stats.py:594`), and when a message has only boundary-kind rendered events, leave it out of the map entirely so nothing is flagged duplicate and its usage is never silently absorbed by a trigger. Also let `first_response` skip flagged rows (`first_response = next((r for r in rest if not r.usage_duplicate), rest[0] if rest else None)`) so a copy can never blank the first-response columns. Witness: an assistant record with an AskUserQuestion block followed by a text block, asserting the text row carries the tokens and no row is flagged.

### R17‑F3 — **LOW** — the “calls” count still counts duplicate rows, the very rows the new flag declares not to be calls

`nyxloom/src/nyxloom/session_extract/stats.py:1127-1129` (`n_trailing_calls=len(trailing)`, `n_checkpoints`, `n_minor_updates`), `:1486` (`total_calls`), `:1518-1527` (rendered `calls` column), docstring at `:274` (“calls in this block AFTER the first response”) and `:194-196` (“This transcript row repeats a message…”).

**Evidence.** `usage_duplicate` is honoured by `_sum_recorded`, `_block_cost` and `_peak_context` but not by the counters: `n_trailing_calls = len(trailing)` includes every flagged copy, and the footer adds `(1 if b.has_response else 0) + b.n_trailing_calls`. In the new fixture (one message with three rendered rows, one of them a copy) the block reports 2 calls for 1 API call. `n_checkpoints`/`n_minor_updates` likewise count the duplicate prose row, so the `cp`/`minor` columns and their totals inflate. The fixture asserts the token column (`footer.split()[3] == "12"`, `test_…:540-545`) but never the call column, so this passes silently.

**Impact.** The condensed report's `calls`/`cp`/`minor` columns and the footer call total still over-count on the transcripts the series set out to account for honestly: a text block after a tool_use adds a phantom call per message. Usage numbers are now right; the counts beside them are not, and they sit in the same row.

**Smallest adequate correction.** Count only rows that are not copies: `n_trailing_calls=sum(1 for r in trailing if not r.usage_duplicate)`, and the same filter for `n_checkpoints`/`n_minor_updates`. The `↳agents` row's own `if b.n_trailing_calls:` guard then correctly hides a line that only repeats copies. Extend the existing fixture to assert the rendered `calls` cell (or `Block.n_trailing_calls == 1`).

### R17‑F4 — **LOW** — the central new behaviour (usage follows a *copy* when the representative row renders nothing) has no oracle, and the fixture UUID scheme can manufacture the ambiguous condition

`nyxloom/tests/test_session_extract_usage_report.py:51-56` (default `uuid` = `f"call-{ts[-9:-1]}-{model}"`), `:483-549` (the only attribution fixture); no test calls `iter_unique_claude_messages` directly; `test_session_extract_stats.py:19-24` gives every synthetic record a unique `message.id`, so the stats module never exercises shared ids.

**Evidence.** In the new fixture the representative row (`first`) *is* rendered, so the exercised path is `usage_duplicate = first_rendered_row != row_index` with `True` for later copies (line 533). The complementary positive path — a copy row owning `usage_by_message_id[message_id]` because the representative transcript row emitted no event — is implemented (`stats.py:625-627`) but never asserted, although it is precisely the real-corpus shape (thinking-first messages whose text block lands on a non-representative line). A refactor that built `message_id_by_marker` from emitted records only would keep the whole suite green while silently reinstating R16‑F1 for those transcripts. Separately, the fixture's `uuid` derives from `timestamp + model`, so two calls sharing both fields *and* no explicit `uuid` collide into the reused-UUID condition (R17‑F1) with no visible reason; the current suite avoids it only because every multi-call fixture overrides `uuid`.

**Impact.** Branch coverage is complete (both outcomes of the comparison execute) while the semantic case the fix exists for is unverified — the “coverage, not an oracle” failure the series has already paid for once. The UUID scheme makes a future test's meaning depend on an unrelated field.

**Smallest adequate correction.** Add one fixture shaped `[tool_use only] , [text]` with a shared safe `message.id`: assert the text row is **not** flagged, carries the representative usage, and that `usage_duplicate` is `False` for it; add the boundary-owner fixture from R17‑F2. Replace the derived default UUID with a counter (as `_SYNTHETIC_MESSAGE_IDS` already does for ids) so identity is explicit in every fixture.

### R17‑F5 — **NIT** — the two policies decided in this round exist only as “what”, not “why”

`nyxloom/docs/DESIGN-GUIDE.md:289-308` (session-family Claude paragraph) contains no mention of first-rendered-row attribution, of the `usage_duplicate` distinction, or of why a reused row UUID withholds usage instead of trusting the message id.

**Evidence.** README (`session_extract/README.md:128-133, 243-249, 271-279`), CONSUMERS (`:1122-1124`) and CHANGES (`:31-33`) state the behaviour; the DESIGN-GUIDE — the document whose job is the rejected alternatives and the reasoning — still explains only message-id collapse, signature conflicts and the rejected two-pass index. The newly decided trade-off (attribute once, to the first *rendered* row, instead of to the representative row or to every row) and the new indeterminate code are therefore re-litigable.

**Impact.** The next agent must re-derive why `extract-report` blanks copies while the family report counts one observation, and why uuid reuse is treated like a conflict. The estate's three-document rule names exactly this failure mode for a new closed vocabulary value.

**Smallest adequate correction.** Two sentences in the DESIGN-GUIDE paragraph: usage belongs to a message, so it is attributed once to the first rendered row and later copies are marked excluded rather than unknown (a copy is not evidence of absence); and a reused row UUID withholds usage because it cannot be associated with a single message id, unlike a message-id conflict.

---

## §4 Categories with no findings

* **Privacy / content-free guarantees** — the new state is markers, message ids and sets; no text, tool input, summary or malformed-line content is retained; the existing content-free witnesses are unchanged and still pass by reading.
* **Schema compatibility** — purely additive enum value, validated by the new witness; no field, type or required-set change; `usage-report-v1` untouched.
* **Family status precedence** — `indeterminate > partial > complete`, informational issues never downgrade; the ambiguity witness pins the downgrade path.
* **Shared-reader compatibility** — `iter_usage_records`/`iter_jsonl_records` signatures and defaults unchanged; `iter_unique_claude_messages` is internal and its new behaviour is additive (withdrawal, not deletion).
* **Adapter boundaries** — unchanged in this round; `AskUserQuestion` QA emission is the pre-existing adapter contract R17‑F2 relies on.
* **CLI grammar and generated surface docs** — `extract-usage` registration, option types/defaults/refusals, `CLI-REFERENCE.md`, `HARNESS-CLI-SPEC.md`, `harness-cli-surface.json` and `USAGE.md` remain in agreement.
* **r16‑F2 disclosure accuracy** — the corrected sentence matches `jsonl-metrics.py` exactly, including the retention exception and the absent excluded-row count.

---

## §5 Design critique

1. **Message-level accounting is now the right model, but it is expressed through four side tables.** The fix works by keeping `usage_by_message_id`, `message_id_by_marker`, `first_rendered_row_by_message_id` and a per-row flag, all recomputed per call to `build_call_rows`. A single pass over paired sequences — `(event, owning_usage_or_None, is_copy)` yielded from one helper — would let `build_blocks` and the renderer consume one truth instead of four lookups, and would remove the kind-of-owner question (R17‑F2) in the same place where the flag is produced. That is a simplification, not a demand.
2. **The renderer treats four aggregates differently.** Tokens, cost and peak honour the flag (three call sites); calls, checkpoints and minor updates do not (R17‑F3). One `_counted(rows)` predicate used by all six would make “a copy is not a call” a property of the row rather than a decision repeated per column.
3. **Single-pass identity policy is sound; the ambiguity predicate is too coarse.** The one-pass buffer is justified in the DESIGN-GUIDE (a two-pass index can consume an id and then discard a later conflict), and the `message.id` key is the only identity stable across content-block copies. What is missing is the *precision* of the ambiguous condition — the id set already computed is the exact discriminator (R17‑F1).
4. **Renderer/module shape is unchanged and still acceptable.** `stats.py` grew to ≈1,570 lines, `usage_report.py` ≈1,330, `usage_records.py` ≈720. The lowest-cost split remains the pure renderer block in `usage_report.py` (`_number`/`_duration`/`_session_cost_text`/`render_usage_report`, `:1059-1329`), and the family-resolution logic (`--runs-dir`, relocation, issues) is the part most likely to grow again; aggregation should stay with the ledger.
5. **Is in-repo corpus evidence enough?** Yes for the policy (dedupe one observation per safe `message.id`, attribute once) — the plan document's measurement (5,000+ requestIds over 2–24 lines, identical usage, ~1.9× overcount) is in-repo, dated, and the docs cite it. It is *not* enough for the ordering premise (which content block lands on the first line), which the fix silently depends on and which no in-repo document or fixture records — that is the substance of R17‑F4. The smallest durable remedy is the two fixtures above plus one sentence in `docs/plan-usage-analysis-2026-10-28.md` naming the observed block order, not a new campaign.

---

## §6 What this review did **not** establish (by reading)

* Whether a real Claude message can record its AskUserQuestion `tool_use` block **before** its first text block — the R17‑F2 mechanism is proven from `adapters/claude_code.py:1200-1208`; its frequency is unknown. What would settle it: one real transcript with an AskUserQuestion turn, inspected for block order per line.
* Whether any real transcript repeats a row `uuid` on two rows of the same message (R17‑F1 reachability). What would settle it: a frequency count of repeated `uuid` values in a real Claude corpus, which the plan document does not record.
* The operator-visible output of `extract-report` on a real transcript (no execution permitted here). The findings are derived from code plus the recorded corpus shape.
* That `docs/harness-cli-surface.json`, `harness-cli-review.toml` and `HARNESS-CLI-SPEC.md` are byte-identical to what the installed `cli_extended` wheel generates; only agreement of route, option names, types, defaults and choices was read.
* The literal head as git sees it (no `git`); binding rests on `head.txt`/`before-state.txt` agreement, the matching commit subject in `commits.txt`, and the gate receipt's `run-gate.commit`.

---

## §7 Handover verdict, blockers and non-blockers

**Verdict: acceptable to merge.** The round does what it set out to do: R16‑F1's aggregate loss is fixed at the right object with an explicit row state and three skipping aggregates, witnessed by a text/tool/text fixture that asserts block sums, footer and helper behaviour; R16‑F2's disclosure is now exact; R16‑F3's reused-UUID policy is withheld, disclosed as indeterminate, schema-valid, documented and cross-surface consistent with a strong witness; R16‑F4's dead state is gone and replaced by one field with one consumer. Privacy, schema compatibility, status precedence, shared-reader API and CLI grammar survive unchanged. What remains is the *precision* of the new rules (R17‑F1, R17‑F2), one counter that did not get the new flag (R17‑F3), and the oracles that would have caught all three (R17‑F4), plus one rationale gap (R17‑F5).

**Recommended order for the next wave**

1. **R17‑F1** (LOW→MEDIUM on evidence) — derive `ambiguous_markers` from `message_ids_by_marker` (`len>1 or None in ids`); add the same-id duplicate negative witness. This is the only finding whose fix changes a user-visible status for an ordinary input.
2. **R17‑F2** (LOW) — owner selection excludes boundary kinds; `first_response` skips flagged rows; witness with an AskUserQuestion-first message.
3. **R17‑F3** (LOW) — count only non-copy rows for `n_trailing_calls`/`n_checkpoints`/`n_minor_updates`/`total_calls`; assert the rendered `calls` cell.
4. **R17‑F4** (LOW) — the two missing fixtures and the counter-based default `uuid`; cheapest of the four and it protects 1–3.
5. **R17‑F5** (NIT) — two DESIGN-GUIDE sentences.
6. Optional, design-only: one `(event, owner_usage, is_copy)` helper; renderer split of `usage_report.py`.

**R2 note.** The `session-extract` lane needs R2 for its release gate. Name **R17‑F1** (marker derivation), **R17‑F2** (owner kind filter), **R17‑F3** (counter filters) and the `usage_duplicate` skipping in `_sum_recorded`/`_block_cost`/`_peak_context` as the inspection points: a campaign that removes the skip or the owner map must be killed by the fixtures added under R17‑F4, and a campaign that re-widens `ambiguous_markers` must be killed by the R17‑F1 negative witness.

**Blockers: none. Non-blockers: R17‑F1 (LOW), R17‑F2 (LOW), R17‑F3 (LOW), R17‑F4 (LOW), R17‑F5 (NIT).**
