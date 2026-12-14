# r22 series review — NL‑70 session-family usage report

Series `nyxloom-20261211_134740-nl70-usage` · base `3395b949d160874cc3c3b83586fbb26bb5f2561f` · code head `43f43d50646ed5c36ba6c65618199ea5d0c93885` · read-only; no command, script or test was run.

---

## §0 Review-material binding

| artifact | value read |
|---|---|
| `base.txt` | `base=3395b949…`, `base_source=explicit` |
| `before-state.txt` | `head=43f43d50646ed5c36ba6c65618199ea5d0c93885`, `symhead=refs/heads/nyxloom-20261211_134740-nl70-usage`, `status_sha`/`untracked_sha`/`diff_sha` = `e69de29b…`, `recorded_utc=2026-12-12T18:06:23Z` |
| `status.txt` / `uncommitted.diff` | empty / empty — the tree is clean at the stated head |
| `commits.txt` | 49 `sha subject` lines, newest `43f43d506`, oldest `14e977252 feat(nyxloom): add session-family usage reports` |
| `files.txt` | 34 paths, all under the NL‑70 series (`usage_records.py` A, `usage_report.py` A, the schema A, NL‑92/NL‑93 A, r15/r16/r17 reports A, `stats.py`, `adapters/codex.py`, `cli.py`, `cli_registry.py`, `tools/jsonl-metrics.py`, the doc set, the test set) |
| `diff.txt` | read in full for every code hunk (the reports/docs portion skimmed) |

**No `gate.txt`/receipt is present in this run's material, and the r17 report's receipt binds `750ceaa`, not this head.** Therefore the R0/R1/R2/R3 state of `43f43d5` is **unknown to me**; four code commits (`17fb2c442`, `3bd5a4cba`, `99e1cee68`, `478392e01`, `43f43d506`) landed after the last receipt I can see, and the lanes judge 100 % line/branch on `src/nyxloom/session_extract` plus the exact-file `tools/jsonl-metrics.py` root. What would establish it: a run-gate/assay verdict keyed on `run-gate.commit == 43f43d50646e`.

---

## §1 The three r21 follow-ups — all closed

**R21‑F1 (prose + `read` + `AskUserQuestion`, CSV cells). CLOSED.** `tests/test_session_extract_stats.py:191-221` builds one assistant record with `text`, `tool_use read`, `tool_use AskUserQuestion` (input carries only a path sentinel). Assertions: prose row `tools_called == ["read"]` (`:211`), Q&A row `== ["AskUserQuestion"]` (`:212`), block counts split across the two blocks (`:214-215`), and both CSV cells `["read", "AskUserQuestion"]` (`:221`). The behaviour is the intended one: `stats.py:650-664` sends non-`AskUserQuestion` names to the record's first rendered row and `AskUserQuestion` to the first `QA_PAIR` row, once.

**R21‑F2 (discarded sidechain row consuming the dedupe key). CLOSED.** `usage_records.py:165-168` now keys the tool row on `(marker, message_id, is_sidechain, tool_names)`; `stats.py:596-598` requests the collection; the regression fixture `tests/test_session_extract_stats.py:224-254` puts a `isSidechain: true` copy *first*, the primary copy second, and asserts one rendered row whose `tools_called == ["read"]`. The key is a set-membership test, so the outcome is order-independent (primary-first yields `[read]` on the primary row and a names entry on a sequence with no rendered row). Two caveats survive as R22‑F4 and R22‑N1 below; neither reopens F2.

**R21‑F3 (adapter annotations + one-pass projection). CLOSED.** `backlog/NL-93-project-extract-report-tool-facts-from-rendered-events.md` is filed, its problem statement names the exact coupling this review also found (`first_row_by_source_seq`, the hard-coded `AskUserQuestion` split in the report layer, the `isSidechain` edge), its Wanted section asks for adapter-annotated `TOOL_CALL`/`QA_PAIR` metadata plus one projection, and its Close‑when covers the shapes I would otherwise have demanded as tests. `INDEX.md:56` is updated.

---

## §2 Series-wide recheck at `43f43d5` — what is correct

| item | verdict |
|---|---|
| **Tool-name attribution across source sequence and rendered events** | Sound in mechanism. `ev.seq` is the record's index in `_load_records` (`adapters/claude_code.py:1404,1424`, passed as `abs_i`), and `source_seq` is `filtered_position` over the same `is_conversation_record` filter (`usage_records.py:666-672`); both count only conversation records, so a `file-history-snapshot`/`mode` line cannot shift them. The `line{i}` fallbacks agree for both readers, witnessed by `tests/test_session_extract_usage_report.py:705-731`. `first_row_by_source_seq`/`first_question_row_by_source_seq` are built over the *sliced* event list, so `--since` cannot misattribute. |
| **Repeated blocks / rows / copies** | Correct and counted separately by design: names inside one record are kept as duplicates (`stats.py:657-659`, witness `["read","read"]` → `{"read": 2}`); a physical repeat of one record (same marker) contributes names once (`usage_records.py:165-173`, witness `test_session_extract_usage_report.py:632-671`); a second row of the same message id with a distinct marker keeps its own names while its token cells are blanked (`usage_duplicate`, `stats.py:631-641`). `jsonl-metrics` indexes tool blocks from every copy onto the one call index (deliberate, documented). |
| **Usage ownership (family report)** | One observation per safe `message.id`; conflicts, unidentified ids and uuid-ambiguous markers withheld and disclosed as `missing_records`, with `total: null` (not zero). Costs are deliberately *not* nulled but carry `calls_reporting_usd`, documented (`session_extract/README.md:231-234`). Cumulative Codex snapshots are converted to per-turn deltas with negative/decreasing dimensions left unknown (`usage_report.py:366-396`). |
| **CSV/block consistency (tokens)** | Consistent: `_sum_recorded`/`_block_cost`/`_peak_context`/`first_response_*` all skip `usage_duplicate` (`stats.py:1079-1106, 1135-1177`), so the CSV blanks match the block exclusions. Copy counts no longer inflate `n_trailing_calls`/`n_checkpoints`/`n_minor_updates` (r17‑F3 closed). |
| **Deduplication of linked sources** | `duplicate_member`/`duplicate_run` are skipped, emitted as *informational*, and excluded from status (`usage_report.py:738-742, 749-756, 820-926`), so a repeated source does not downgrade an otherwise complete family. |
| **Privacy** | `UsageRecord` carries only scalars, safe ids, `message.id`, timestamps and `tool_names` (`usage_records.py:318-323, 355`) — never `block["input"]`, text, or `description`. The family report ignores `tool_names` entirely; diagnostics carry `type(exc).__name__`, the exception text, counts and one-based positions (`usage_report.py:509-546`). Meta `description`/private paths do not reach the report (witness `tests/test_session_extract_usage_report.py:1144-1170`). The CSV/JSON exposure that does exist (`tools_called`, `text_preview`) is `extract-report`'s pre-existing row contract. |
| **Compatibility** | Additive: no new CSV column; `usage_duplicate` is a new per-call JSON field only on the row-JSON path; schema is packaged (`pyproject.toml:95 nyxloom = ["schemas/*.json"]`) and validates emitted reports *and* rejects out-of-enum codes (`test_session_extract_usage_report.py:190-249`). CLI surface, review cases and spec are regenerated together (`docs/harness-cli-surface.json:10406`, `docs/harness-cli-review.toml:4088-4254`). `--runs-dir` invents no default: absent → the missing-run issue stands (`usage_report.py:686-712`), explicitly empty → refused. |
| **Three-document rule** | README table entry + USAGE.md link, DESIGN-GUIDE rationale (attribution rule, `usage_duplicate`, the rejected two-pass index at `DESIGN-GUIDE.md:289-316`), CONSUMERS worked text (`:1102-1107`), CHANGES under Changed/Added, README of the package and CLI-REFERENCE/HARNESS-CLI-SPEC all updated in the same range. |
| **r17 findings** | R17‑F1 closed tighter than recommended (`usage_records.py:200-204` uses `len(ids) > 1`, which subsumes `None in ids` and leaves an ordinary identical duplicate informational); R17‑F2 closed as recommended (owner restricted to non-boundary rendered rows, `stats.py:631-641`); R17‑F3 closed; R17‑F4 covered by the boundary-copy fixture (`test_session_extract_stats.py:140-179` — the owner is a later row than the representative); R17‑F5 closed by the new DESIGN-GUIDE paragraph. |

---

## §3 Findings

### R22‑F1 — **MEDIUM** — a message whose usage no row may own is rendered as a *measured zero*, so `extract-report` and `extract-usage` now disagree about the same source row

`nyxloom/src/nyxloom/session_extract/stats.py:631-643` (ownership), `:672-700` (the `… if usage is not None else 0` cells), `:527-529` (the module's own rule for that `0`), `:1079-1106` (aggregates skip copies); `usage_report.py:577` + `usage_records.py:133-217` (the family path, which counts the same record); docs claim `README.md:128-133`, `CHANGES.md:16-18`.

**Evidence.** `stats.py:635-638`: if a safe `message.id` rendered **only** boundary events, `owner_row is None` → `usage = None`, `usage_duplicate = False`. Every token cell then takes the `else 0` arm, whose stated meaning is `stats.py:527-529` "zero here means this source row did not make a model call, not missing usage". The family reader has no rendering notion and counts that record as an assistant call with its real tokens.

A series-introduced tone change, and R17‑F2's own recommendation is why it exists: **before** this range the same row rendered from the raw record (`diff`: `- usage.get("input_tokens", 0) or 0` was applied to `raw_by_marker[ev.marker]`), so the QA row showed the real tokens and agreed with the family report. Now the row shows `0`, `usage_duplicate: false`, and the block sums omit it.

**Reachable scenario.** A Claude assistant message whose content is a single `AskUserQuestion` `tool_use` block and no prose (common when Claude asks before acting; the adapter emits a `QA_PAIR` per question and, at the default `tool_calls="none"`, no other event — `adapters/claude_code.py:1200-1208`). The same shape is reached by `isCompactSummary` assistant records, which render only as `[compact summary]` lifecycle rows; I could not establish from reading whether real compact-summary records carry `usage`, so treat that instance as **unknown-until-a-corpus-check**.

**Impact.** `nyxloom-harness extract-report <log> --type report-detailed --json` reports `input_tokens: 0, usage_duplicate: false` for a call whose tokens are known; `nyxloom-harness extract-usage <family> --json` counts it. The two surfaces the series exists to unify disagree, and a consumer filtering on `usage_duplicate` (the flag's whole purpose) reads a blank as a measured one. The aggregates being silent *is* documented ("absent from block/session aggregates"), but the row cell claiming `0` is not — and it is the estate's "absence for emptiness" shape.

**Smallest adequate correction.** Make the state three-valued instead of two: when `owner_row is None` for a message that *did* record usage, leave the token cells `None` (the CSV `""` path already exists at `stats.py:1347-1348`) **and** set a row flag (e.g. `usage_unowned: True` or `usage_duplicate`'s sibling) so the JSON marks it; the aggregate rules do not change. If parity with the family report is preferred instead, let the boundary row own its own message's usage and rely on the already-documented rule that a block's trigger row is never summed. The `_totals`-equivalent (`_sum_recorded`) already treats a `None` as unknown, so the block totals would become honestly unknown rather than silently short. Filed under NL‑93's close-when bullet "boundary-only questions" would also be acceptable; it should not ship a release as a silent `0`.

### R22‑F2 — **LOW** — a block whose only response rows are copies claims "no response" and renders `calls 0 / in 0`

`stats.py:1135-1163` (`first_response_index` skips copies, `first_response_*` fall back to `0`, `has_response=False`), `:1166` (`total_calls += (1 if b.has_response else 0) + n_trailing_calls`), `stats.py:1555-1563` (the trigger row prints `(1 if b.has_response else 0)` and `_display_count(...)`), `:1585-1591` (the footer).

**Scenario.** One `message.id` renders as two rows (distinct markers), and a boundary row sits between them — the operator types a prompt while the same assistant message is re-emitted (duplicate rows are documented as *non-adjacent* in `docs/plan-usage-analysis-2026-10-28.md`, and the series explicitly does not measure adjacency). The owner is in block *k*; the copy landing in block *k+1* is `usage_duplicate`, so `first_response_index is None`, `has_response` becomes `False`, and the condensed report prints a trigger row with `calls 0 / in 0` — for an ask that did get an answer (counted one block earlier). `first_response_input_tokens` is `0`, not blank, so the same false-zero shape as F1.

**Smallest adequate correction.** Track "this block contains only copies" and print blanks (or keep the copy's `0`-free `None`) plus a footer that does not drop the call; the r17‑F2 remedy gave the skip but not the honest placeholder.

### R22‑F3 — **LOW (test-oracle gap, not a defect)** — the copy-owns-usage path and the reverse sidechain order have no direct witness

`tests/test_session_extract_stats.py:224-254` (sidechain copy first only), `tests/test_session_extract_usage_report.py:487-539` (representative row rendered in every fixture); `iter_unique_claude_messages` is never called with `collect_tool_names=True` in a test that asserts the map itself.

The two semantic cases a future refactor could silently break while staying green: (a) primary row *first*, then the discarded sidechain copy — the reverse of the shipped fixture; (b) a message whose dedicated tool-only row renders nothing while a *later* row of the same `message_id` renders and must own the usage. (b) is partly covered by the boundary fixture (`test_session_extract_stats.py:140-179`), which is why this is only a gap. Cheap strengthener: `pytest.mark.parametrize` the sidechain fixture over both orders, and add one direct `iter_unique_claude_messages(..., collect_tool_names=True)` assertion that `tool_names_by_source_seq` holds names only for the rendered sequence.

### R22‑F4 — **NIT** — the dedupe key's sidechain predicate is narrower than the adapter's

`usage_records.py:329` (`is_sidechain=record.get("isSidechain") is True`) vs `adapters/claude_code.py:1091` (`if rec.get("isSidechain") and state.has_primary_thread: return []`).

A transcript with a truthy non-boolean `isSidechain` (a third-party exporter, a hand-normalized fixture) records `is_sidechain: False`, so the key agrees with the *primary* identity while the row is still discarded — i.e. the R21‑F2 shape returns. Cheap fix: `is_sidechain=bool(record.get("isSidechain"))`, keeping one predicate for "would the adapter render this row". Not reachable from Claude's own writer, which emits booleans.

### R22‑F5 — **LOW (design; correctly deferred, but the coupling deserves a comment now)** — tool attribution depends on two independent readers agreeing on the record universe, and they differ on malformed input

`usage_records.py:666-672` (`source_seq`) vs `adapters/claude_code.py:776-789` (`_load_records`); `stats.py:595-598`; `tools/jsonl-metrics.py:150-195`; `adapters/codex.py:710-723` (`_fallback_marker`).

The sequence contract is real and currently holds, but only by coincidence of two implementations: `_load_records` reads with `errors="ignore"` and `iter_jsonl_records` with `errors="replace"`, and — the material divergence — a line whose JSON is a *valid non-object* (`null`, `[]`, `"x"`) makes `_load_records` raise `AttributeError` out of `claude_code.parse` (uncaught: `cmd_extract_report` catches only `NotImplementedError`/`ValueError`, `cli.py:1687-1690`) while the usage reader skips it and would happily report a `malformed_source_record` count. Nothing in either file states that the two numbers must be equal, and the only thing standing between them is that both happen to skip the same lines. This is exactly the class NL‑93 exists to remove (one pass carrying event, usage, copy status and tool names). The deferral is correct; recommend that **now** (a) a one-line comment at `usage_records.py:666` names the adapter index it mirrors, and (b) NL‑92's scope explicitly list the Claude `_load_records` non-object divergence so it is not rediscovered as a crash.

### R22‑F6 — **NIT** — `tools/jsonl-metrics.py` now re-reads each transcript 2–3 times and drops a real call whose representative has no recognized dimension

`tools/jsonl-metrics.py:157-195` (index built by `_iter_indexed_claude_calls`, then the file is re-read for tool blocks; `iter_tool_uses` + `load_calls` means two builds of the index), `:229-230` (`all(... is None)` → skip). For multi‑MB transcripts that is 3 parses where the pre-series code did one; and a call whose representative `usage` object carries only, say, `output_tokens_details` is assigned no index at all, so its tool blocks vanish too. Both are steady-state consequences of the deferred one-pass projection and are inside NL‑92's stated "intentional row exclusions" bullet — listed so the backlog item's scope is not read as narrower than it is.

### R22‑N1 — **NIT** — renderer docstrings and a CHANGES line no longer match the shipped behaviour

`stats.py:1311` ("One line per real API call") and `:1368` ("one-row-per-call report") now describe output that contains one line per *source row*, copies included as blank-usage rows; `CHANGES.md:16-17` is wrapped mid-word ("`Boundary-` / `only message usage…`"). Also worth noting: `build_usage_report(every=25)` (`usage_report.py:687`) repeats the registry's `--every` default (`cli_registry.py:1445`) — two sources for one default, harmless today but the same drift shape the estate's config rule names for scripts.

### R22‑N2 — **NIT** — the in-repo review trail stops at r17

`nyxloom-trove/reports/` gained r15, r16, r17 only, although the three follow-ups this review verifies were produced by r18–r21. A future reader can recover *why* the sidechain key exists only from the commit subjects. Not a correctness issue; if the archive is meant to be the durable record, the last rounds should land with it.

---

## §4 Is a simpler or more robust design materially better?

**Adapters annotating rendered events (NL‑93) is the right deferred design, and it is the stronger option — not because the current attribution is wrong, but because it removes three couplings at once.** Today the report layer must (1) re-derive a record index the adapter already knows, (2) special-case `AskUserQuestion` by *name*, and (3) ask a second reader what tool names a source row had, because the events carry `meta["tool"]` only in `--tool-calls` modes. NL‑93's shape — annotate `TOOL_CALL`/`QA_PAIR` with their owning tool, then project one row carrying event + usage + duplicate status + names — makes the `first_row_by_source_seq`/`first_question_row_by_source_seq` maps and the name check unnecessary, and makes R22‑F1/F2 expressible as one three-valued status instead of scattered `0` fallbacks. Consequences to record when NL‑93 runs: `stats.py` loses `_BOUNDARY_KINDS`-aware ownership special-casing; `jsonl-metrics.py` can share the projection rather than rebuild the index; `usage_report.py` (~1,260 lines, owning reader policy, reconciliation, aggregation, ordering, status ladder, schema shape *and* a renderer) is the natural place to split the renderer out, so hand-built-dict tests can pin the JSON contract. Nothing in the current implementation needs to be redesigned to accept this series; the deferral is correct and the backlog item captures the work precisely.

**The family-report dedupe (one pass, `iter_unique_claude_messages`) is the simpler design of the two surfaces and should stay the reference**: it needs no rendering knowledge, it withholds rather than zeroes, and it is the surface whose numbers the docs make promises about. The interesting observation from this review is that `extract-report`'s problems are all *rendering-derived* — which is exactly NL‑93's remit.

---

## §5 Verdict

**ACCEPT WITH NON-BLOCKING FOLLOW-UPS.**

The three r21 follow-ups are closed with behavioural oracles (**R21‑F1, R21‑F2, R21‑F3**), the r17 findings are closed or closed as recommended, the privacy contract holds (tool names only, no inputs, no text, no source paths beyond the documented `source_path`), the schema/CLI surface/docs move together, and the deduplication rules are consistent across row, CSV, block and family surfaces for every shape I can reach by reading.

Non-blocking follow-ups to carry into the release record (file them; do not ship a release note that says these shapes are fully accounted):

1. **R22‑F1 (MEDIUM)** — distinguish "no owning row" from a measured zero in `extract-report` rows (blank/flag instead of `0`); it is the only place where the two surfaces now disagree about one source row.
2. **R22‑F2 (LOW)** — a block of copies must not claim `has_response: false` / `0` tokens.
3. **R22‑F3 (LOW)** — two missing oracles (reverse sidechain order; a direct `tool_names_by_source_seq` assertion).
4. **R22‑F4 (NIT)** — align `is_sidechain` with the adapter's truthiness predicate.
5. **R22‑F5/F6 (NIT)** — add the coupling comment and widen NL‑92's scope with the Claude `_load_records` non-object divergence and the `jsonl-metrics` multi-pass/`all(... is None)` exclusion; NL‑93 already owns the structural fix.
6. **R22‑N1/N2 (NIT)** — renderer docstrings, the CHANGES wrap, the duplicated `--every` default, and archiving the r18–r21 rounds.

**Unknowns I could not establish by reading, and what would:** (a) the gate state of `43f43d50646e` — a run-gate/assay verdict keyed on that commit; (b) whether real `isCompactSummary` assistant records carry `usage` (an instance of R22‑F1) — one corpus scan over a compacted transcript; (c) whether non-adjacent duplicate rows occur in the measured corpus — the same scan, which is also what would raise F2 from latent to demonstrated.
