# r19 independent series review — NL‑70 “session-family usage report”

**Scope as reviewed:** base `3395b949d160874cc3c3b83586fbb26bb5f2561f` → head `3bd5a4cba713ae915854ede319f839d066537d05`.
**Read-only:** no command, script, test, gate or process was executed; nothing was modified. The run carried only `read`, `grep`, `find`, `ls`.

## §0 Review-material binding — **BOUND**

| artifact | value read |
|---|---|
| `base.txt` | `base=3395b949d160874cc3c3b83586fbb26bb5f2561f`, `base_source=explicit` — equals the requested base |
| `commits.txt` | 46 lines; newest `3bd5a4cba fix(nyxloom): preserve Claude row facts on duplicate usage`, oldest `14e977252 feat(nyxloom): add session-family usage reports` |
| `files.txt` | 32 paths (23 `M`, 9 `A`), all NL‑70 series paths, matching the 32 `diff --git` headers in `diff.txt` (first `docs/AGENT-INFRA-FACTS.md`, last `nyxloom/tools/jsonl-metrics.py`) |
| `status.txt` / `uncommitted.diff` | empty / empty — worktree clean |

Delta since the r18 head `0d7446cf8` is the single commit `3bd5a4cba`; r18‑F1, r18‑F2 and the NITs it named are what this round had to close, so I re-verified them at this head against the tree (r18's line numbers no longer apply).

---

## §1 Findings

Severity: MEDIUM changes what a report publishes or mislabels; LOW survives a green gate but states something false; NIT is polish.

### R19‑F1 — **LOW** — a row that renders only as a boundary loses its own tool names (r18‑F2 closed for copies, not for boundary-only rows)

- **Where:** `nyxloom/src/nyxloom/session_extract/stats.py:695-697` (`tools_called=… if first_rendered_row_by_marker.get(ev.marker) == row_index else []`), the map it consults is built at `:611-619` and **skips every boundary kind** (`:614`), consumed at `:1129-1132` (`tool_call_counts`), rendered at `:1547-1551` (`↳agents` tool summary) and `:1331` (CSV `tools_called`).
- **Triggering scenario:** a Claude assistant record whose `content` is a single `AskUserQuestion` `tool_use` block and no text block, with the default `ExtractConfig` (`tool_calls="none"`, `include_thinking=False`). That record's only rendered event is the `QA_PAIR` boundary (`adapters/claude_code.py:1192-1208`; `_tool_call_event` returns `None` in mode `"none"`), so `first_rendered_row_by_marker` has no entry for its marker, `None == row_index` is false, and `tools_called == []`. Result: `block.tool_call_counts` omits `AskUserQuestion`, the `↳agents` row never prints it, and the CSV `tools_called` cell is blank for a row whose source record demonstrably carries a tool call.
- **Evidence it is a change, not an oversight:** before `17fb2c442`, `tools_called=list(usage.tool_names) if usage else []` (`usage_by_marker.get(ev.marker)`) did carry `AskUserQuestion` for that one-record shape. The dedupe work moved tool attribution onto the boundary-filtered usage-owner map, which was the right map for *usage* and the wrong one for *tool facts*.
- **Impact:** a pure event fact (a tool name) disappears for one row shape under default options; token, call and status values are unaffected (`usage_duplicate is False` and tokens stay `None`/`0` exactly as documented). The new README claim overreaches by one clause: `session_extract/README.md:133-135` says “Tool names and timestamps remain row facts, so tools on repeated rows still appear in block and CSV summaries” — true for repeated rows (asserted), not true for boundary-only rows.
- **Smallest adequate correction:** keep the boundary-filtered map for *usage ownership* and add an unfiltered `first_row_by_marker.setdefault(ev.marker, row_index)` for *tool attribution* (same single-attribution-per-marker property, so a text+`tool_use` line still counts its tools once). Add to the existing `boundary_only` fixture (`tests/test_session_extract_stats.py:178-186`) one assertion: `boundary_only[0].tools_called == ["AskUserQuestion"]` and `build_blocks(boundary_only)[0].tool_call_counts == {"AskUserQuestion": 1}` — that assertion is precisely what would have caught this.

### R19‑F2 — **NIT** (doc precision inside the same commit): the facts document states the *pre-fix* timestamp rule

- **Where:** `docs/AGENT-INFRA-FACTS.md:190-192` — “call indices … are assigned only to usage rows with timezone-qualified timestamps and a valid token dimension”.
- **Evidence:** the fallback added by this same commit (`nyxloom/tools/jsonl-metrics.py:196-214, 229-231`) lets a representative row whose **own** timestamp is missing, invalid or naive receive an index, using the first timezone-qualified timestamp found among copies of its `message.id`. So “assigned only to usage rows with timezone-qualified timestamps” is false for exactly the case the fix exists for, and it is internally contradicted two sentences later (“…in which case they share that message's call index” — there is no call index to share under sentence 1). `session_extract/README.md:141-143` and `DESIGN-GUIDE.md:315-317` state the behaviour correctly; only this facts document does not.
- **Impact:** `docs/AGENT-INFRA-FACTS.md` is the document agents read to reason about `orient`/readset coverage; a reader there concludes a fully-measured message is dropped when a sibling copy is qualified, which is the opposite of what the code now does.
- **Smallest correction:** “are assigned to usage rows with a valid token dimension and a timezone-qualified timestamp **on that row or on another copy of the same `message.id`**”, and drop or narrow the following “excluded from call and tool indices” sentence so the two clauses do not overlap.

### R19‑F3 — **NIT** (oracle gap, not behaviour): contract 3's CSV half is asserted only through the block object

`tests/test_session_extract_usage_report.py:547-548` asserts `blocks[0].tool_call_counts == {"read": 1, "edit": 1}` and the rendered `read×1`/`edit×1`; nothing asserts the CSV `tools_called` cell (`stats.py:1331`) for a copy row, so “block **and CSV** summaries count `read` and `edit`” rests on one of the two surfaces. The code path is the same field (`";".join(r.tools_called)`), so this is an oracle gap rather than a defect — but it is also the assertion that would have surfaced R19‑F1 through the CSV surface, which is why I list it. One `assert "read;edit" in`-shaped line on the existing fixture closes it.

**Residual observations, no finding filed:** the narrow `session-extract` lane in `nyxloom/assay.toml` still has no receipt at this head (only `tester-unified` ran; the changed-line measurement covers the same lines, so the behaviour verdict is unaffected); and `compute_readset` still counts a repeated content-block line's identical `tool_use` twice (pre-existing, unchanged by this series, and the reason NL‑92 keeps an excluded-row contract).

---

## §2 Verified behaviours (contracts 1–7)

1. **Usage belongs to one safe `message.id`, once.** `usage_records.py:150-195`: first record per safe ID is the representative, identical repeats count as `duplicate_rows`, differing signatures become `conflicts`; unidentified rows (`message_id is None` while `assistant_call`) are emitted with every token/cost dimension withheld; yields then re-apply withholding for any `record.marker in ambiguous_markers`. Oracles: same-message duplicate → `status == "complete"`, total 10, `missing_records == 0`, only `duplicate_claude_usage` and an explicit `"ambiguous_claude_usage" not in …` (`tests/test_session_extract_usage_report.py:775-825`); conflict → `indeterminate`, total `None`, `missing_records == 1` (`:779-806` parametrisation); reused UUID with two safe IDs → withheld, `missing_records == 2`, exact detail (`:905-950`); **one safe ID paired with a missing ID under one UUID** → `{None,"A"}` is ambiguous, `missing_records == 2`, both `unidentified_claude_usage` and `ambiguous_claude_usage` present, schema-validated (`:971-1000`); **single unidentified row** → `missing_records == 1`, singular detail, and the negative “not also ambiguous”, schema-validated (`:947-970`). A reused UUID mapping to the *same* safe ID stays an informational duplicate (`:775-800`), so an ordinary repeat cannot manufacture ambiguity. `_ambiguous_markers` is derived from `len(message_ids) > 1` (`:176-181`), which is the precise discriminator.
2. **R18‑F1 closed.** `jsonl-metrics.py:200-209` builds `first_qualified_ts_by_message_id` over the *whole* buffered record set, and `:229-231` is applied only after the ambiguous-marker and all-dimensions-withheld filters, so a conflicting or withheld message can never gain an index from a sibling timestamp. Reversed-order fixture (`tests/test_session_extract_usage_report.py:845-866`, malformed copy **first**): `load_calls` → exactly one call at `idx == 0` with `ts == 2026-10-12T00:00:00+00:00Z` (the qualified copy's time) and tool indices `[(0, read), (0, edit)]`. The `Call.index`/tool-index alignment is unchanged mechanically: both `load_calls` and `iter_tool_uses_full` consume the same `_iter_indexed_claude_calls` generator.
3. **R18‑F2 closed for rendered copies.** `ClaudeDedupeStats.tool_names_by_marker` (`usage_records.py:86,147`) is populated in the same single pass, content-free (raw `block["name"]` only), and consumed for the first rendered row of each marker; fixture asserts `tool_call_counts == {"read": 1, "edit": 1}`, `"read×1"`/`"edit×1"` in `render_condensed`, the `↳agents` row rendering on `if b.n_trailing_calls or b.tool_call_counts` (`stats.py:1547`), while duplicate usage stays excluded from `sum_input`, `sum_cache_read`, `_block_cost`, `_peak_context`, `first_response`, `n_trailing_calls`, `n_checkpoints` (`n_minor_updates == 1`). The one shape this does not cover is R19‑F1.
4. **Boundary-only usage and row-level facts.** `stats.py:625-637`: a message whose rendered events are all boundary kinds has no owner row → `usage = None`, `usage_duplicate = False`, no boundary row absorbs usage; asked-for shapes assert `boundary.kind == "qa" and boundary.usage_duplicate` (copy case) and `boundary_only[0].usage_duplicate is False` with no trailing calls (`tests/test_session_extract_stats.py:142-186`). Timestamps are the row's own (`ev.timestamp`, `stats.py:639-643`) and tool names are the row's own marker (`:695-697`), which is the correct split.
5. **Docs match the code** for the facts an adopter must be able to trust: boundary-only omission **and** its consequence (`session_extract/README.md:128-137`, `DESIGN-GUIDE.md:299-303`, `CONSUMERS.md:1101-1102`); `missing_records` including the ambiguous-UUID case (`README.md:213-217`, `CONSUMERS.md:1122-1126`) — r18‑F3 closed; `usage_duplicate` in per-call JSON (`docs/CLI-REFERENCE.md:64`, `CHANGES.md:17`) with the CSV header deliberately keeping no such column (`stats.py:1306-1317`); `manual`→`Steered` vs family-report `manual` (`CONSUMERS.md:1103-1104` against `_COMPACT_LABEL` at `stats.py:1406`) — r18‑N5 closed; boundary-kind vocabulary is now one table (`_BOUNDARY_KINDS` at `:1059`, used at `:614` and `:1172`) — r18‑N2 closed.
6. **Timestamp/tool adversarial cases.** Missing, invalid and naive timestamps are all excluded from call and tool indices when no copy qualifies (`_parse_ts` raises on `tzinfo is None`; `datetime.fromisoformat` `ValueError` is caught at both sites); the shared-projection witness asserts only `(0, read)`/`(1, edit)` from the two qualified rows, i.e. the invalid-time and naive-time rows' `write`/`read` blocks are **not** indexed (`tests/test_session_extract_usage_report.py:531-540`). Conflicting and ambiguous-marker files yield `load_calls == []` on the metrics surface (`:601, :620`) while `extract-report` blanks every row, so no surface silently claims those totals. Tool names never carry inputs or transcript text (`repeat(record.tool_names)` is `block["name"]` only; `test_session_extract_usage_records.py:89-90` asserts `call.tool_names == ("read",)` and `"PRIVATE" not in repr(call)`), and no JSON/CSV/detail field embeds a tool `input`.
7. **NL‑92 (contract 6) accurate, not a claim of a fix.** `backlog/NL-92-…md:44-48` says the `value or 0` projection “can currently appear as a numeric zero in the index” and asks to “track” it; `jsonl-metrics.py:150-159` still contains `usage.input_tokens or 0 …`, and the wording does not imply the series changed it. The entry also names the bypassing raw readers and `_opencode_raw_scan`, and the INDEX row is present (`backlog/INDEX.md:55`). The only remaining undisclosed-projection fact is the one R19‑F2 is about (the facts document, not the backlog).

---

## §3 Gate receipt

`artifacts/release-program-20261027/logs/rgw-tester-unified-20261212T165053-v1001.verdict-1.json` — `outcome: PASS`, `exit_code: 0`, `lane: tester-unified`, `scope: S1`, **`commit: 3bd5a4cba713ae915854ede319f839d066537d05` (exact HEAD)**, `resolved.base: 3395b949…` (`merge-base`), R0 `PASS`, R1 `PASS` with `covered/executable = 2112/2112`, `branches_covered/total = 464/464`, `pct: 100.0`, `source_roots: ["src","tools/jsonl-metrics.py"]`, `assay_version 12.4.2.dev2352+g3bd5a4cba`. It is evidence for the head under review, unlike r18's receipt (which predated its head).

One caution about reading it: the tool-attribution branch R19‑F1 lives in is **covered** by this verdict and still publishes a wrong tool fact — a green R1 is not behaviour evidence for a column, which is why the report leans on the fixtures above rather than the percentage.

---

## §4 Design critique — is there a simpler or more robust shape?

1. **The residual index is structural, not incidental.** The series has accumulated five side tables in one function — `usage_by_marker`, `usage_by_message_id`, `message_id_by_marker`, `first_rendered_row_by_message_id`, `first_rendered_row_by_marker` — plus a `usage_duplicate` flag that six call sites must honour and one site (`tools_called`) must *not*. R19‑F1 exists because two different questions (“which rendered row owns this message's usage” and “which rendered row carries this source row's tool facts”) were answered by one map, and the map had to be boundary-filtered for the first question. The robust shape is a single generator from the one pass the code already does,

   ```
   yield (event, owning_usage_or_None, is_copy, tool_names_for_this_row)
   ```

   consumed by `build_blocks` and the counters, with the two policies (usage owner skips boundaries; tool attribution takes the marker's first rendered row of any kind) written where they are applied. That deletes the six repeated `if not row.usage_duplicate` filters and makes F1's question answerable by reading one line. I would do this with the F1 fix, before R2 — not as a pre-merge gate on this series.
2. **The reader now carries a payload for one of its three consumers.** `tool_names_by_marker` is populated for every `iter_unique_claude_messages` caller, but only `stats.py` reads it; the family report and `jsonl-metrics` pay for a dict of strings they never use, and the module's stated design is a *usage* projection. An opt-in parameter (`collect_tool_names=True` at the `extract-report` call site) would keep the reader's memory claim exact. Small, and worth doing at the same time as item 1 — not separately.
3. **The timestamp fallback is the right repair with one arbitrary choice.** `first_qualified_ts_by_message_id.setdefault(...)` takes the *first copy in source order*, not the earliest timestamp. For the intended case (a malformed row) either is a repair rather than a measurement, so this is acceptable; if a future consumer compares indices across files, `min()` over qualified copies is the deterministic choice. Worth one sentence in `AGENT-INFRA-FACTS.md` alongside the R19‑F2 correction.
4. **Unknown-versus-excluded still has no single vocabulary.** `jsonl-metrics.py` now excludes rows for three reasons (no qualified timestamp, ambiguous marker, conflict) and discloses none of them; the family report discloses all three with issue codes; `extract-report` discloses none. NL‑92 is the right home, and this review would add one line to it: the three exclusion reasons should share one counter per output so a short list of calls cannot read as a complete measurement.
5. **Unchanged and unmetered:** `jsonl-metrics.py` still reads each transcript twice for `readset`/`orient`/`boundaries` (`_iter_tool_uses_full_records` → `_iter_indexed_claude_calls`, then a second `iter_jsonl_records` pass) and materialises every normalized record; `AGENT-INFRA-FACTS.md` does not mention the second pass.
6. **What I would not change:** withholding on multi-identity markers (`len(message_ids) > 1`), the boundary-only omission, the three-surface agreement test, the fail-loud converter matrix, and the deliberate exclusion of duplicated usage from aggregates while keeping tool facts row-level.

---

## §5 What this review did not establish (by reading)

- **Frequency** of the R19‑F1 shape (an assistant message rendered solely as an `AskUserQuestion` boundary under default options) in the real corpus. The mechanism is read from adapter/reader code; a per-message rendered-event census on one real transcript would size it.
- That a *naive* later copy is never used as a fallback source: the code is unambiguous (`_parse_ts` rejects `tzinfo is None`), but no fixture exercises a naive sibling (the reversed-order fixture uses an invalid timestamp), so the branch is covered by code inspection only.
- That the generated CLI artifacts (`HARNESS-CLI-SPEC.md`, `harness-cli-surface.json`, `harness-cli-review.toml`) byte-match what the installed `cli_extended` wheel emits; I verified route/option/type/default/choice agreement with `cli_registry.py:1440-1448` and the `surface.json` case ids/`opaque_fields` only.
- The literal head as `git` sees it (no `git` in this run); binding rests on `base.txt`, `commits.txt`, `files.txt`, the empty `status.txt` and the gate receipt's `commit`.
- Whether `Path.resolve(strict=False)` raises `RuntimeError` for the shapes `_try_resolve_path` guards; the witnesses inject the exception, so the guard's necessity is inferred.

---

## §6 Handover verdict

**Blockers: none.** Every contract the series set out to hold is held at this head: Claude usage belongs to one safe `message.id`; ambiguity, conflict, unidentified rows and boundary-only messages cannot double count or silently claim a complete total; `missing_records` and its issue details are correct including the `{None, safe_id}` case; r18‑F1 is fixed with the reversed-order witness that proves it; r18‑F2 is fixed for rendered copies with a count assertion, not a membership assertion; r18‑F3 and N1…N6 are closed; the docs state the boundary-only consequence, the `usage_duplicate` JSON key and the `Steered`/`manual` difference; NL‑92 records the unknown-to-zero projection without claiming it was fixed; and the `tester-unified` receipt is PASS at this exact commit.

**Non-blockers, in the order I would spend the effort:**
1. **R19‑F1 (LOW)** — attribute tool names from an unfiltered first-row-per-marker map; one assertion on the existing boundary-only fixture. Fold into this wave or record a `D-<NNN>` decision, per “bugs are folded in, not parked”.
2. **R19‑F2 (NIT)** — one clause in `AGENT-INFRA-FACTS.md:190-192` so the facts document stops contradicting the fallback it sits next to.
3. **R19‑F3 (NIT)** — one line asserting the CSV `tools_called` cell for a copy row.
4. Optional, design-only (items 1–2 of §4 before the R2 campaign; item 4 as two lines in NL‑92).

**R2 note.** The `session-extract` lane still needs R2 for its release gate. Inspection points to name: `usage_records.py:176-181` (ambiguity predicate), `stats.py:611-619` (owner map + boundary-kind filter), `stats.py:625-637` (`owner_row is None` arm), `stats.py:1065-1088, 1119, 1149-1155` (copy filters), `stats.py:695-697` (tool-attribution gate — after the F1 fix this must be `first_row_by_marker`, and a campaign that widens it to *every* rendered row must be killed by `tool_call_counts == {"read": 1}`), and `jsonl-metrics.py:200-231` (the fallback). The fixtures that must kill those mutants are `tests/test_session_extract_usage_report.py:775-825`, `:905-1000`, `:531-540`, `:845-866` and `tests/test_session_extract_stats.py:142-186` plus, after F1, its new tool-name assertion.

**Verdict: ACCEPT** — mergeable on correctness, privacy, schema, CLI and family-status grounds; R19‑F1 is a LOW documentation/fact residual to fold in or decide explicitly, and R19‑F2/F3 are one-clause and one-assertion nits.
