# r16 independent review — NL‑70 “session-family usage report”

Series: `nyxloom-20261211_134740-nl70-usage` · `input_revision: 78a9a7976ad5b81efe980077451bee855357751b` · read-only, no commands/gates/tests run.

---

## §0 Review-material binding — **BOUND**

| artifact | value read |
|---|---|
| `base.txt` | `base=3395b949d160874cc3c3b83586fbb26bb5f2561f`, `base_source=explicit` |
| `head.txt` | `head=78a9a7976ad5b81efe980077451bee855357751b`, `symhead=refs/heads/nyxloom-20261211_134740-nl70-usage` |
| `commits.txt` | newest commit `78a9a7976 Fix usage dedupe gate regressions`; range begins at the declared base |
| `files.txt` / `diff.txt` | 27 paths; 7,389-line diff; 27 `diff --git` headers; last hunk (`tools/jsonl-metrics.py`) completes — not truncated |
| `before-state.txt` / `status.txt` | same head **and** symhead; `status_sha`/`untracked_sha`/`diff_sha` all `e69de29b…`; `uncommitted.diff` empty; captured `2026-12-12T14:55:09Z` |

Every changed path is readable in the worktree `/workspaces/vbpub/.worktrees/nyxloom-20261211_134740-nl70-usage`, and the tree is clean at review start. No `BLOCKED` condition. Residual (minor, launcher-side): `before-state.txt` records `index_sha` for a tree whose content is the head, but nothing asserts `HEAD == head.txt` before `diff.txt` is rendered; a renderer assertion would make a future tree-only mismatch impossible.

The implementer's gate (`rgw-tester-unified-20261212T143717-v1001`, R0/R1 PASS, 2017/2017 lines, 440/440 branches, bound by `run-gate.commit`) is **not** used as behaviour evidence anywhere below. Every claim is read from source, schema, docs, or tests at this head.

---

## §1 r15 follow-up contract — all six items closed

**R15‑F1 (absent Pi compaction duration rendered as `0.0s`).** Closed. `stats.py:1364-1372` appends the duration clause only when `compact_duration_ms is not None`; `_build_call_rows_pi` forwards `usage_record.compact_duration_ms` (`stats.py:553-561`) and no Pi `UsageRecord` sets it (`usage_records.py:370-449`). Witness: `test_session_extract_stats.py:635-641` asserts the exact label `[Auto, LLM-Endpoint, 500,000→10,000 tok]` and `"0.0s" not in …`. Docs no longer claim Pi records a duration (`CHANGES.md:32-35` — “available duration; missing source duration stays absent”).

**R15‑F2 (`_pi_cost_map` int shortcut bypassing `_cost`).** Closed. `usage_records.py:339-352` validates every value through `_cost` **first** (overflow/inf/nan/negative/bool → skipped) and only then stores the original `int` so ordinary ints stay exact. Witness `test_session_extract_pi_surfaces.py:941-952`: `cost.total = 10**10000` dropped, `cost.input = 7` kept with `type(...) is int`, `_cost(10**10000) is None`.

**R15‑F3 (duplicate Claude `message.id` inflation).** Inflation is gone on the family surface (`iter_unique_claude_messages`, `usage_records.py:121-190`) and on `jsonl-metrics.py` (`_iter_indexed_claude_calls`, `tools/jsonl-metrics.py:193-228`, one index per id, conflicting/unidentified omitted and disclosed). On `extract-report` the row count no longer carries usage — but that correction introduced a new aggregate defect; see **R16‑F1**.

**R15‑F4 (Pi trigger normalization vs docs).** Closed and now exactly worded: `docs/CONSUMERS.md:1089-1093` “Claude's other valid trigger strings are preserved. Pi maps only `threshold` and `manual`; other Pi reasons and invalid or missing source values produce `null`.” Code agrees (`usage_records.py:355-362`, `_trigger` at `:220-221`, `stats.py:1344-1348`), and both the unknown-reason and invalid-shape branches are witnessed (`test_session_extract_usage_records.py:200-209`, `test_session_extract_stats.py:107-110`).

**R15‑F5 (NL‑92 wording).** Closed. `backlog/NL-92-…md:19` now reads “invalid JSON is skipped, while valid non-object JSON raises when the reader attaches `_id`”, and the named readers are listed with the entry as the baseline (`:19`, `:44`). Verified against `stats.py:878-897` (`data["_id"] = msg_id` on a non-dict → `TypeError`).

**R15‑F6 (no cross-surface Pi witness).** Closed, and stronger than requested: `test_session_extract_usage_report.py:1442-1505` drives one Pi file through both `stats.build_call_rows(fmt="pi")` and `build_usage_report()`, then compares all five overlapping token dimensions dimension-by-dimension (`recorded_total == sum(row.pi_usage[k])`, `missing_records == count of None`, `total` unknown when any is missing) with deliberately partial/invalid inputs (`cacheWrite: -1`, `cost.input: -0.1`, `cacheRead: "bad"`), plus component/trigger agreement and a content-leak check.

---

## §2 Rechecks across the full series — no regressions

| item | status at `78a9a79` |
|---|---|
| r11 H‑1 (duplicate id dropped without comparison → false `complete`) | still closed by construction: single pass, buffer-then-resolve (`usage_records.py:121-190`), no index/second pass; no `claude_usage_index_mismatch` anywhere |
| r12 N‑1 conflicts withheld in **every** aggregate | closed: `_Totals.add` (`usage_report.py:96-119`) counts a withheld record as `missing` in session, `by_model` and `by_day` alike; totals only null when `missing > 0` (`:66-71`) |
| r12 N‑2 conflict disclosure survives an I/O abort | closed: `stats.conflicting_ids`/`unknown_markers` are set after the `except` and before the yields (`usage_records.py:172-190`); error re-raised only after every buffered event is emitted |
| r12 N‑3 first-row metadata + event order | closed: `_claude_usage_signature` (`:89-101`) excludes metadata; `test_…:749-779` asserts `models == ["model-a"]`, `efforts == ["high"]` |
| r12 N‑4 memory claim | closed and now stated per surface (`session_extract/README.md:223-234`, `docs/DESIGN-GUIDE.md` “Session-family usage”, `CHANGES.md:22-24`) |
| r12 N‑5 `missing_records` cause / N‑9 costs not counted as zero | closed (`docs/CONSUMERS.md:1084-1094`, `usage_report.py:645-660`) |
| r12 N‑6 rejected two-pass rationale | closed and recorded, including the removed issue code (`docs/DESIGN-GUIDE.md:283-291`) |
| r12 N‑7 partial-read record count | closed: both error branches carry the normalized-record count (`usage_report.py:591-608`) |
| r12 N‑8 “read once” wording | closed (single-pass wording in three docs) |
| r13 F‑1/F‑2 malformed detail + numeric total beside skips | closed; singular/plural and first-line/query-row arms witnessed (`test_…:1057-1059`, `:1098-1099`, `:1307-1316`) |
| r13 F‑3 OpenCode rows disclosed per session | closed (`usage_report.py:623-638`, witness `test_…:1290-1320`) |
| r13 F‑4 / NL‑92 tracked | closed as a tracked class limit; entry honest about not closing it |
| r13 F‑6 `--runs-dir` path identity | closed (`_try_resolve_path` used once, `usage_report.py:486-502`) |
| r13 F‑7 live transcript `partial` | closed as an expected state in all three docs |
| r14 “singular malformed detail” | closed (`_malformed_source_detail`, `usage_report.py:509-520`) |
| r15 F‑H CLI adoption converter checks | closed with behaviour assertions and an `else: raise AssertionError` (`test_cli_adoption.py:481-511`) |
| **r15 §4.6 one guarded path resolver** | closed: every `.resolve(` in `usage_report.py` is inside `_try_resolve_path` (`:488`); witness `test_…:1411-1439` raises `RuntimeError` deterministically and asserts `path_resolution_failed` + `indeterminate` |
| family-status precedence | closed: `indeterminate` > `partial` > `complete`, informational issues excluded (`usage_report.py:999-1003`), documented (`README.md:221-222`) with `status == "complete"` witnesses (`test_…:1872`) |
| schema / closed vocabulary | closed: new `session-family-usage-v1.schema.json` validates emitted reports **and rejects** an out-of-enum issue code and a bad context-point kind (`test_…:186-213`, `:216-244`, `:783-822`) |
| privacy | closed: no transcript text in records, issue details, JSON or rendered output; witnessed at `test_…:354-365`, `:1442-1505`, `test_session_extract_usage_records.py:96-99` |
| adapter boundaries | closed: `DetectionError.ambiguous` (`adapters/__init__.py:17-22`), ambiguous linked-run → partial issue (`test_…:2583+`), `_fallback_marker` shared by full and streaming Codex readers (`adapters/codex.py:710-728`) |
| CLI grammar | closed: `extract-usage` registered with 5 options (`cli_registry.py:1440-1448`); `--every 0`, `--every not-an-integer`, `--runs-dir ""` rejected in parsing before session resolution (`test_…:387-411`, `:372-380`) |
| duplicate accounting, remaining gap | **new finding** below |
| branch/coverage test quality | mostly behavioural; the one real gap is in **R16‑F1** (the covered branch has no aggregate oracle) |

---

## §3 Findings

### R16‑F1 — **MEDIUM** — `extract-report`: repeated Claude content-block rows are labelled *unknown*, so block sums and the session footer collapse to `—` on real transcripts

`nyxloom/src/nyxloom/session_extract/stats.py:591-605`, `:621-650`, `:1025-1027`, `:1103-1106`, `:1460-1476`; test oracle gap in `nyxloom/tests/test_session_extract_usage_report.py:513-517`.

**Evidence.** `usage_by_marker` is built from `iter_unique_claude_messages(...)` (`stats.py:591-596`), which emits **only the first record per `message.id`**; every later copy's marker is only a member of `claude_dedupe.duplicate_markers`. Each event row is then looked up by **its own record uuid** (`stats.py:598-605`) and, when that uuid is a duplicate, all seven dimensions plus `model`, `effort` and `tools_called` are replaced with `None`/`[]` (`:621-650`). `_sum_recorded` (`:1025-1027`) returns `None` when *any* contributing value is `None`, so `sum_*` (`:1103-1106`) becomes `None` and the footer/`↳agents` row (`:1460-1476`) renders `—` via `_display_count`.

Claude writes **one line per content block** and repeats identical usage on each line (measured: “5,000+ requestIds appear on 2-24 lines… usage identical across all lines… summing lines would overcount by ~1.9×”, `docs/plan-usage-analysis-2026-10-28.md:33-36`). With `tool_calls="none"` and `include_thinking=False` as defaults (`config.py:76`, `:261`), a message's *rendered* block is routinely **not** on its first (representative) line:

* text → tool_use → text (a routine agentic response): line 1 is the representative and renders; line 3 renders too but is a duplicate → its row is all-`None` and lands in `trailing`, so **the block's `↳agents` sums and the whole session footer become `—`**;
* thinking-first messages (thinking hidden, text second): the only rendered row is the duplicate, so that call's token/model cells are blank as well.

Before this series the same rows carried their own line's usage (base `_claude_code_raw_scan` → `raw_by_marker[marker]`, diff `2009-2101`), i.e. numeric-but-overcounted. The series replaced overcount with a state that `_sum_recorded`'s own docstring defines as “only when every contributing value **was recorded**” — but the value *was* recorded; it is merely already attributed. This is the estate's “absence for emptiness” shape, and the docs disclose only the row consequence (`session_extract/README.md:128-133`), never the aggregate one.

**Impact.** `extract-report` (the command whose report-sheet is the operator overview) loses its headline `in / cache_w / cache_r / out` columns on transcripts with a text block after a tool block — the pre-existing inflation is replaced by a loss of the number, and JSON consumers now receive `null` where they previously received integers. The suite does not catch it: the duplicate fixtures put the rendered text block on the representative line (`test_…:507-517`), and no test ever calls `build_blocks`/`render_condensed` on a duplicate-id fixture.

**Smallest adequate correction.** Make “duplicate copy” a *distinct* accounted state rather than “unknown”: keep a marker→`message_id` map for all copies, attribute the message's single usage to the **first rendered row** of that message (whatever line it came from), and mark every later row of the same message as `usage_duplicate=True`; `_sum_recorded`, `_block_cost` and `_peak_context` then skip flagged rows instead of propagating `None`, while genuine absence (no usage record at all) keeps propagating `None`. Add one oracle: a fixture shaped like the real corpus (`text / tool_use / text`, shared `message.id`) must assert numeric `sum_*` and footer, a numeric first row, and a flagged duplicate row. Before release, run the report once against a real Claude transcript — the plan document already deferred that verification (“Existing `extract-report` is event-based… verify it does not double count”, `:35`).

### R16‑F2 — **LOW** — `docs/AGENT-INFRA-FACTS.md` claims tool uses of unqualified-timestamp rows are omitted; the code deliberately keeps them

`docs/AGENT-INFRA-FACTS.md:190-195` vs `nyxloom/tools/jsonl-metrics.py:158-190`.

**Evidence.** The fact block says: “Missing, invalid, and naive timestamps are excluded from both call and tool indices. Their tool uses are also omitted from readset, orientation, and boundary measurements”. But `_iter_tool_uses_full_records` indexes tool blocks by **membership of `message_id` in the call index** and explicitly keeps blocks from a copy whose own timestamp is malformed: comment at `jsonl-metrics.py:179-181` (“Keep tool blocks from repeated copies even if that copy has a malformed timestamp”). Witness `test_session_extract_usage_report.py:493-495` asserts exactly that — `(0, "tool-first", "read")` **and** `(0, "tool-repeated", "edit")` for a copy with `timestamp = "not-a-timestamp"`.

**Impact.** This is a facts document agents use to reason about `orient`/readset coverage; as written, an agent would conclude that a repeated copy's reads are dropped when they are in fact counted (which is the *correct* behaviour and the reason the retention clause exists). The two adjacent sentences contradict each other in practice, and the estate's doc rule makes this a defect rather than a nit.

**Smallest adequate correction.** One clause: “…excluded from call and tool indices; their tool uses are omitted **unless another copy of the same `message.id` has a timezone-qualified timestamp, in which case they join that message's index**”. The next sentence about shared indices can then be trimmed to avoid the duplication.

### R16‑F3 — **NIT** — uuid-ambiguous Claude usage: three surfaces, two answers, and no disclosure on the family one

`nyxloom/src/nyxloom/session_extract/usage_records.py:84-86`, `:143-147`, `:160-169`; `nyxloom/tools/jsonl-metrics.py:217-218`; `nyxloom/src/nyxloom/session_extract/usage_report.py:639-656`; claim at `src/nyxloom/session_extract/README.md:241`.

**Evidence.** Two records sharing a `uuid` but carrying different safe `message.id`s put that marker in `ambiguous_markers`. `jsonl-metrics.py` then yields **zero** calls for them (`if usage.marker in dedupe_stats.ambiguous_markers: continue`, tested at `test_…:549-563`: `load_calls == []`). `extract-report` blanks both rows (`stats.py:603-606` includes `ambiguous_markers` in `duplicate_usage`). The family surface neither withholds nor discloses: `iter_unique_claude_messages` emits both records in full (they have distinct ids and identical signatures), so `build_usage_report` reports **two calls with full usage**, and `_read_source`'s issue block (`usage_report.py:639-667`) covers `unidentified_rows`, `duplicate_rows` and `conflicting_ids` — `ambiguous_markers` is never reported.

**Impact.** Small (it needs a rewritten/concatenated transcript), but it is precisely the divergence the README's “Conflicts and missing IDs remain unknown on all three surfaces” (`:241`) invites a reader to rule out, and it is the one ambiguous branch with no family-surface oracle — only `jsonl-metrics.py` is asserted.

**Smallest adequate correction.** Cheapest honest option: treat a uuid-collision like a conflict on the family surface (withhold usage for those markers and add a `ambiguous_claude_usage` indeterminate issue), which makes all three surfaces agree; or, if double-counting is intended, add one sentence to `session_extract/README.md` and one family-surface assertion so the difference is a decision rather than an omission.

### R16‑F4 — **NIT** — dead public field `ClaudeDedupeStats.unknown_markers`

`nyxloom/src/nyxloom/session_extract/usage_records.py:84`, `:155`, `:176`.

**Evidence.** The field is populated in two places and read **nowhere** in the repository (repo-wide `grep unknown_markers`: only the definition and the two updates). Withholding on both consumers is done structurally instead: `_unknown_claude_usage` blanking the dimensions (`:104-118`) and `jsonl-metrics.py`'s all-`None` token check (`:219-220`). Because it is a new field on a new public-ish dataclass, the next reader will assume it drives something.

**Impact.** Dead state attractor: a future patch that “fixes” a withholding bug is as likely to consult this set (empty for the conflict case, since conflicts are recorded under `unknown_markers` only *after* the loop, at `:176`) as the mechanisms that actually work.

**Smallest adequate correction.** Either delete the field, or make one consumer read it (e.g. `jsonl-metrics.py` skip members as well) and assert that.

---

## §4 Categories with no findings

* **Privacy / content-free guarantees** — no transcript, tool, summary or malformed-line text reaches records, issue details, JSON or rendering; the malformed paths discard the exception object entirely (`usage_records.py:192-213`, `usage_report.py:609-638`).
* **Schema and closed vocabularies** — `session-family-usage-v1` validates the emitted object and rejects values outside its enums; the issue-code/status/role/compaction vocabularies match the docs' tables.
* **Family status ladder** — precedence `indeterminate > partial > complete`, informational untouched, and the “repeated sources do not mark a report partial” claim has a `complete` witness.
* **Shared-reader API compatibility** — `iter_usage_records` / `iter_jsonl_records` keep their signatures and defaults, and the new `on_malformed_row` keyword is optional; every existing caller still type-checks against the unchanged modules.
* **Adapter boundaries** — detection ambiguity is preserved as a distinct state (`DetectionError.ambiguous`), compile-time adapter table unchanged, Codex fallback markers shared by the full and streaming readers.
* **CLI grammar and docs grammar** — the new verb, options, choices, defaults and refusals agree with `CLI-REFERENCE.md` line for line; `--every`/`--runs-dir` refusals fire in parsing before any resolution.
* **r15 §4.2/§4.5 renderer concerns (as re-checked)** — the excluded-row count is now stated as absent rather than implied present (`AGENT-INFRA-FACTS.md:194-195`), and path resolution is single-sourced.

---

## §5 Design critique, and simpler/more robust alternatives

1. **The duplicate rule is applied at the wrong object (the basis of R16‑F1).** Claude usage belongs to a *message*; `extract-report`'s rows are *events*. The series kept event-shaped rows and encoded “already counted” as `None`, which is the one value the renderer reserves for “unrecorded”. A single `usage_duplicate` flag plus first-rendered-row attribution is strictly simpler than the current `duplicate_markers ∪ ambiguous_markers` test repeated in seven keyword expressions, and it removes both the aggregate collapse and the per-row metadata blanking. The `else 0` fallback (`stats.py:622-650`) then disappears too, because “no record” and “not this row's record” stop sharing a sentinel.

2. **Three readers, three duplicate policies (R16‑F3).** `jsonl-metrics.py` excludes, `extract-report` blanks, the family report counts. A single helper `claude_usage_scope(record) -> ("count" | "duplicate" | "conflict" | "ambiguous" | "unidentified")` consumed by all three would put one decision in one place and make the surface agreement testable in one parity test. As it stands, agreement is asserted for conflicts and missing ids only.

3. **`extract-usage` now buffers all normalized records twice per source** (`_iter_indexed_claude_calls` materialises `usage_records`, then `_iter_tool_uses_full_records` builds a second index and re-reads). For the family report the O(n) content-free buffer is documented and justified (one pass beats the stale-index race); for `jsonl-metrics.py orient`, which previously streamed, the same memory profile is now assumed without a documented bound. A bounded spool (or a `--stream` path that only needs the index, not the full re-read) would keep `orient` cheap on the largest transcripts. Worth a note in `AGENT-INFRA-FACTS.md` next to the exclusion list rather than a change now.

4. **Module shape.** `usage_report.py` is now ~1,330 lines holding three jobs: aggregation (`_Totals`, `_read_call_records`), linked-run resolution/relocation, and rendering (plus `_Session.to_dict` as a fourth). The split that would cost least is `usage_report/render.py` (≈270 lines, the `_number`/`_duration`/`_session_cost_text`/`render_usage_report` block at `:1059-1329`); the resolution logic is the part most likely to grow again (`--runs-dir` semantics), so keeping it separate from aggregation is the better long-term cut. This is a recommendation, not a defect: nothing in the current file is unreachable or duplicated.

5. **Corpus evidence for identity policy.** The `message.id`-over-`requestId` choice is documented as a deviation with a rationale (`session_extract/README.md:234-239`), but the plan document's own warning that `extract-report` “is event-based… verify it does not double count” is still unanswered by measurement. One real-transcript run (before/after) would settle both R16‑F1's reachability and the identity policy in the same pass.

---

## §6 What this review did **not** establish (by reading)

* The rendered-report behaviour on a **real** Claude transcript: no git, no test, no execution. R16‑F1's mechanism is read from code plus the recorded corpus shape, not observed on a file; the frequency statement (“routine shape”) rests on `docs/plan-usage-analysis-2026-10-28.md:33-36`.
* That `Path.resolve(strict=False)` raises `RuntimeError` for the shapes `usage_report.py` cares about — the deterministic witness *injects* the exception, so the guard's necessity is inferred from symlink-loop semantics, not observed.
* Byte-for-byte agreement of `docs/HARNESS-CLI-SPEC.md`, `docs/harness-cli-surface.json` and `docs/harness-cli-review.toml` with what the installed `cli_extended` wheel emits; I verified only that `extract-usage`'s five options/defaults/choices agree between `cli_registry.py`, `CLI-REFERENCE.md` and `harness-cli-surface.json`'s entries.
* The literal head SHA as git sees it (no `git` available); binding rests on the recorded `head.txt`/`before-state.txt` agreement plus the matching commit subject in `commits.txt`.

---

## §7 Blockers / non-blockers and handover verdict

**Blockers: none.** No finding prevents merge on correctness, privacy, schema or CLI grounds, and every r15 follow-up is closed with a behavioural witness.

**Non-blocking, to fold into the next wave (recommended order):**

1. **R16‑F1** (MEDIUM) — first-rendered-row attribution + `usage_duplicate` exclusion + one aggregate oracle; verify once against a real transcript. This is in code the series already rewrote, so the estate's “bugs are folded in, not parked” applies.
2. **R16‑F2** (LOW) — the one-clause correction in `docs/AGENT-INFRA-FACTS.md`; cheapest of the four and the doc agents actually read.
3. **R16‑F3** (NIT) — pick one policy for uuid-ambiguity (preferably withhold + issue so all three surfaces agree) and assert it on the family surface.
4. **R16‑F4** (NIT) — delete or consume `unknown_markers`.
5. Optional, design-only: renderer split (`usage_report/render.py`) and a documented memory note for `jsonl-metrics.py orient`.

**R2 note.** The `session-extract` lane needs an R2 campaign for its release gate; name **R16‑F1** (aggregate attribution), **R16‑F2** (doc-only, not a survivor) and the `duplicate_usage` union at `stats.py:603-606` as the intended survivors/inspection points, so a campaign that removes the union or the `None` propagation is expected to be killed by the new oracle.

**Handover verdict: acceptable to merge.** The series is coherent, its public contract (schema, CLI grammar, closed vocabularies, docs in all three adopter documents) is in sync at this head, the four r15 risks I was asked to adjudicate are closed with witnesses, and the remaining defects are one MEDIUM in the exact function the series touched plus three cheap polish items. The single risk I would not hand over silently is R16‑F1: merging as-is ships an `extract-report` whose headline totals read `—` on the very transcripts the series set out to account for honestly.

**Blockers: none. Non-blockers: R16‑F1 (MEDIUM), R16‑F2 (LOW), R16‑F3 (NIT), R16‑F4 (NIT).**
