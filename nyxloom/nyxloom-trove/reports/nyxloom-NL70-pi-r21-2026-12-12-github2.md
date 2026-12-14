# r21 fix-verification / series review — NL‑70 “session-family usage report”

**Scope as reviewed:** base `3395b949d160874cc3c3b83586fbb26bb5f2561f` → exact HEAD `478392e018f8de5f94a3ffd6a7797af56b3e36e1`.
**Read-only:** no command, script, test, gate or process was executed; nothing was modified. This run carried only `read`, `grep`, `find`, `ls`.

## §0 Review-material binding

| artifact | value read |
|---|---|
| `base.txt` | `base=3395b949…`, `base_source=explicit` — equals the requested base |
| `commits.txt` | 47 lines; newest `478392e01 fix(nyxloom): deduplicate repeated tool row facts`, oldest `14e977252 feat(nyxloom): add session-family usage reports`. Delta since the r20 head `99e1cee68` is the single commit `478392e01` |
| `files.txt` / `diff.txt` | 32 paths (23 `M`, 9 `A`); the r21 delta touches `usage_records.py`, `stats.py`, `tests/test_session_extract_usage_report.py`, `tests/test_session_extract_stats.py`, and the four docs carrying the tool-fact rule |
| `status.txt` / `uncommitted.diff` | both empty — worktree clean |
| gate | `rgw-tester-unified-20261212T173908-v1001.verdict-1.json`: `outcome: PASS`, `exit_code: 0`, **`commit: 478392e018f8…` (exact HEAD)**, `resolved.base: 3395b949…` (`merge-base`), R0 `PASS`, R1 `PASS` `covered/executable 2149/2149`, `branches 472/472`, `pct 100.0`, `files_missing_coverage: []`, `argv_modified: false`, `assay_version 12.4.2.dev2354+g478392e01`; the log confirms `remote-gate: bound run-gate.commit=478392e01… (host checkout verified at this commit)` |

---

## §1 Previous findings — verification at this head

### R20‑F1 (LOW: repeated same-marker rows double-counted tools) — **CLOSED**

The chosen fix is a **content signature** at the accumulation site, not a per-record ordinal: `usage_records.py:138` adds `seen_tool_rows: set[tuple[str, str | None, tuple[str, ...]]]`, and `:152-169` accumulates only when `(record.marker, record.message_id, record.tool_names)` is new, into a **per-source-sequence** bucket (`tool_names_by_source_seq`) rather than a per-marker one.

Every half of the requested behaviour is now readable and oracled:

- **Identical physical repeat counts once.** `tests/test_session_extract_usage_report.py:632-670`: one record `uuid="same-source-row"` with `[text, tool_use read, tool_use read]`, then `repeated = json.loads(json.dumps(call))` (same `uuid`, same `message.id`, same names) appended after a user record. Assertions: `len(source_rows) == 2` (`:658`), `source_rows[0].usage_duplicate is False` / `[1] is True` (`:659-660`), `source_rows[0].tools_called == ["read", "read"]` (`:661`), `source_rows[1].tools_called == []` (`:662`), `blocks[0].tool_call_counts == {"read": 2}` (`:665`), and per-row CSV `["read;read", ""]` (`:670`). This is exactly the r20 scenario (`read×2` next to one call) and it is gone: the second occurrence has its own `source_seq` (the reader numbers every conversation record, `usage_records.py:455-461`) and the dedupe never writes into it.
- **Two `read` blocks inside one row still count twice** — same fixture's `["read","read"]`, which a name-dedupe inside the list would have broken.
- **Distinct marker copies keep their own occurrences** — `:549` still `tool_call_counts == {"read": 1, "edit": 1}` and the per-row CSV cells (`read` / `edit`); the new key includes `marker`, so copies are untouched.
- **Different message identities sharing one UUID stay distinguishable** — key includes `message_id`, so the used-UUID rows land on their own sequences (and are still withheld from usage via `ambiguous_markers`).
- **Duplicate usage is still counted once** — the accumulation is orthogonal to `messages`/`signatures`; `:549-548` block assertions (`sum_input_tokens == 0`, `peak_context_size == 20`, `n_trailing_calls == 0`) are unchanged in the sibling fixture at the same head.
- **No tool input or transcript text enters the report** — `claude_usage_record` builds `tool_names` from `block["name"]` only (`usage_records.py:283-289`); `tools_called` is names; CSV joins names (`stats.py:1348`); the private inputs `/tmp/private-a|b` in the new fixture never reach an assertion surface.

### R20‑F2 (NIT: `AskUserQuestion` attached to a preceding prose block) — **CLOSED in behaviour**

`stats.py:611-618` adds `first_question_row_by_source_seq` (first `QA_PAIR` row per source sequence), and `:650-664` splits the record's names: the first row gets every name **except** `AskUserQuestion` when a question row rendered (`:656-660`), and the question row gets exactly the `AskUserQuestion` occurrences (`:661-664`).

- Mixed prose+question fixture: `tests/test_session_extract_stats.py:191-211` — `prose_row.tools_called == []` (`:208`), `question_row.tools_called == ["AskUserQuestion"]` (`:209`), and the block that owns it: `mixed_blocks[-1].tool_call_counts == {"AskUserQuestion": 1}` (`:211`). The QA row is a boundary kind, so it starts the next block — the tool fact now sits in its own block, as r20 asked.
- Boundary-only question row still keeps the fact without usage: `:183-189` (`kind == "qa"`, `usage_duplicate is False`, `tools_called == ["AskUserQuestion"]`, block counts). Usage is still not assigned — the marker's message has no non-boundary rendered row, so `stats.py:628-631` yields `usage = None`.
- **Other tools on the same row are not dropped** — true by reading (the `name != "AskUserQuestion"` filter keeps `read`/`edit`/… on the prose row, `:656-660`), but see **R21‑F1**: there is no fixture for that combination.

---

## §2 Requirement 3 — `source_seq` alignment and the opt-in

- **Alignment holds by construction and by fixture.** The adapter numbers events from `_load_records`' filtered list (`claude_code.py:776-789`, `indexed = list(enumerate(all_records))`, `parse_record(rec, abs_i, …)` at `:1490`), which skips blank lines, invalid JSON, non-`_CONVERSATION_TYPES` metadata, and keeps sidechain records in the numbering. `iter_usage_records` uses the *same predicate* (`claude_code.is_conversation_record`, `usage_records.py:451-456`), skips the same blank/malformed lines, and increments `filtered_position` **before** the `None` check, so a record that yields no `UsageRecord` still consumes its position. Witness: `tests/test_session_extract_usage_report.py:704-731` (`file-history-snapshot` metadata before an assistant row and a `compact_boundary` ⇒ usage markers `["line0","line1"]`, `compact.marker == "line1"`), and the tool-attribution fixtures at `:487-…`/`:632-670` each put a metadata record **and** a user record before the calls while still asserting the right row's tool cell.
- **Opt-in keeps the payload out of the other consumers.** `collect_tool_names` defaults `False` (`usage_records.py:124`); the only `True` call site is `stats.py:595-597`. The family report (`usage_report.py:577`) and `jsonl-metrics.py:224` call without it, and neither module references `tool_names_by_source_seq` (grep: only `stats.py` and the tests). `test_session_extract_usage_report.py:673-685` also pins the `source_seq is not None` guard.

---

## §3 r19 re-checks at this head

- **Unfiltered boundary attribution** — the tool map at `stats.py:615` has *no* `_BOUNDARY_KINDS` continue (that filter `:619-623` now guards only `first_rendered_row_by_message_id`), so a boundary-only row owns its tool fact. `stats.py:186-189` still asserts it. The r19 error class is now readable at a glance, because the two policies sit on adjacent lines with different filters.
- **Per-row CSV assertions** — `render_detailed_csv` cells asserted per marker (`test…:555-556` region: `claude-tool-copy` → `read`, `claude-last-copy` → `edit`), plus the new duplicate-row cells (`:670`). CSV reads the same field (`stats.py:1348`), so the three surfaces agree.
- **Timestamp fallback statement** — `docs/AGENT-INFRA-FACTS.md:190-199` still states the qualified-copy fallback, that the *first qualified copy's* timestamp is used even when the representative is unusable, that conflicting/unidentified rows are omitted, and that readset/orientation/boundaries report no excluded-row count. It matches `jsonl-metrics.py:209-217` and `:229-239` (withheld rows `continue` **before** the fallback). No contradictory clause exists in the file.
- **Family-report identity and `missing_records`** — untouched by this commit (`usage_report.py:577` still calls the two-argument form; `iter_unique_claude_messages` gained only a keyword-defaulted parameter). Contracts and oracles unchanged: identical repeats informational + `complete`, conflicting signature `indeterminate` + `missing_records 1`, reused UUID withheld with the exact detail, `{None, safe_id}` → `missing_records 2`.
- **Conflict/ambiguous filtering before the timestamp fallback** — `jsonl-metrics.py`'s `_iter_indexed_claude_calls`: `if usage.marker in dedupe_stats.ambiguous_markers: continue`, then `if all(dimension is None): continue`, and only then `timestamp = first_qualified_ts_by_message_id.get(usage.message_id)`. Withheld rows can never acquire an index.
- **Stable call/tool indices** — `_iter_tool_uses_full_records` keys tool blocks on `index_by_message_id` built from the *same* generator as `load_calls`, so per-copy tool blocks share the message's single index (`tests…:579-581`, `:591-595`); `Call.index` alignment is structural, not asserted-by-accident.

---

## §4 Findings at this head

Severity: MEDIUM changes what a report publishes; LOW survives a green gate but states something false for a reachable input; NIT is polish or process. **Nothing here affects usage totals, family status, `missing_records`, the schema, the CLI surface, or privacy.** No blocker.

### R21‑F1 — **LOW (oracle gap, not current output)** — the “other tools on the same row are not dropped” half of R20‑F2 has no fixture, so the branch can be deleted without a red test

- **Where:** `stats.py:656-660` (the `name != "AskUserQuestion" or not has_rendered_question` filter) and `:650-654`; fixtures at `tests/test_session_extract_stats.py:191-211`.
- **Why it matters:** the mixed fixture's record is `[text, tool_use AskUserQuestion]` only, so `prose_row.tools_called == []` holds under *two* different implementations — the correct one, and the wrong one that drops the whole first-row extend whenever a question row rendered. Concretely: change `:656-657` to `if first_row_by_source_seq.get(ev.seq) == row_index and not has_rendered_question:` and every existing assertion stays green (boundary-only row still gets `["AskUserQuestion"]` from `:661-664`; copies never have a question). Nothing in the suite would notice.
- **Triggering scenario for the behaviour that would be lost:** one assistant record `content: [{"type":"text","text":"Before I answer…"}, {"type":"tool_use","name":"read","…"}, {"type":"tool_use","name":"AskUserQuestion","…"}]`, default `ExtractConfig`. Under the hypothetical mutant the row publishes only `AskUserQuestion`, the `read` occurrence disappears from the CSV cell, from `block.tool_call_counts`, and from the `↳agents` summary — a silent under-report of tools, which is the same class r19 fixed.
- **Smallest adequate correction:** extend the mixed fixture with a non-question `tool_use` block and assert three things: `prose_row.tools_called == ["read"]`, `question_row.tools_called == ["AskUserQuestion"]`, and the two CSV cells (`"read"` / `"AskUserQuestion"`). This also supplies the CSV-placement assertion the review ask names; the block assertion already covers “its block”.
- **Impact/priority:** no current false output — this is a regression hole in the region R2 has to judge, so it belongs in the same wave as the fix it protects (one fixture, no code change).

### R21‑F2 — **NIT** — the dedupe key ignores the one parse-time input that decides whether a copy renders at all

- **Where:** `usage_records.py:164-166` (key `(marker, message_id, tool_names)`) vs `claude_code.py:1091-1092` (`if rec.get("isSidechain") and state.has_primary_thread: return []`).
- **Triggering scenario:** a transcript with a primary thread that contains two byte-identical assistant lines sharing `uuid="U"` (same `message.id`, same tool names), where the **first** occurrence carries `isSidechain: true` and the second does not. Occurrence 1 renders no event (dropped by the adapter), occurrence 2 renders the row — but the names were recorded against occurrence 1's sequence and occurrence 2 is deduped out, so the rendered row publishes `tools_called == []` and the block loses the tool.
- **Why it is bounded:** both occurrences must be byte-identical except for `isSidechain`; with default `ExtractConfig` the adapter is otherwise content-deterministic (no intent-pairing or mode-dependent rendering under `tool_calls="none"`, `include_thinking=False`, `config.py:76,261`). No usage, total, status or privacy effect; the `read×2` defect R20‑F1 named is fixed.
- **If ever touched:** either add a render-relevant term to the key, or attribute names to the record's *rendered* sequence — `stats.py` already computes `first_row_by_source_seq`, so a marker-level fallback (“names recorded for this marker on a sequence that rendered”) is a two-line change. Not worth doing for this shape alone; it disappears entirely under §5's item 2.

### R21‑F3 — **NIT (process)** — the recommended design follow-up is still unfiled

r20's §4 items 1–2 (one-pass `(event, usage_or_None, is_copy, tool_names)` projection, and the now-shipped `collect_tool_names` opt-in) live only in that review's prose. `nyxloom-trove/backlog/` gained `NL-92` this series, but NL‑92's contract is *coverage disclosure* (malformed rows, excluded-row counts) — it does not name the projection, and no `D-<NNN>` mentions it. AGENTS.md (“Persist reusable work in the repository”) is the rule being bent here. Suggested filing text, one line each: *“`_build_call_rows_claude_code` still re-derives row facts from per-record maps (`first_row_by_source_seq`, `first_question_row_by_source_seq`) that exist because the usage reader cannot know which rendered row owns a tool. Annotate rendered events with their source record's tool facts (the adapter already tags `TOOL_CALL` with `meta["tool"]`), then project once: `(event, usage, is_duplicate, tool_names)`.”*

### Residual observations (no finding filed; unchanged since base unless noted)

- **Unknown-versus-zero on boundary-only rows** (carried from r19/r20): a boundary-only question row publishes `usage_duplicate False` with token fields `0`, so `extract-report` prints `0` rather than blank for tokens that were never assigned. Consistent with every other boundary row; `README.md:128-136` / `DESIGN-GUIDE.md` say “absent from aggregates”, which is a weaker statement than “enters as zero”.
- **The attribution now depends on two readers agreeing** (`_load_records` vs `iter_jsonl_records` + `filtered_position`). I verified the predicates are identical for blank lines, invalid JSON, non-conversation metadata, and user records, and that `errors="ignore"` vs `errors="replace"` cannot change the *count* (both substitutions still parse as valid JSON string content). The one divergence is a valid **non-object** JSON line: `_load_records` calls `is_conversation_record(obj)` → `.get` on a list raises `AttributeError` (a crash, not a silent misnumbering), while the shared reader skips and reports it. `_load_records` is unchanged in this range and this crash pre-dates NL‑70; note it because a future catch-and-continue at the adapter would convert a crash into a silent misalignment.
- **The pre-existing naive/aware `elapsed` subtraction** (`stats.py:641-644`, diff context line) is untouched and still not oracled for an assistant row; r20's note stands unchanged.

---

## §5 Design critique — is the source-sequence + signature projection an adequate small fix, and does the one-pass projection stay a follow-up?

1. **The fix as shipped is adequate, and better than the per-ordinal key r20 suggested.** r20 proposed `(marker, record ordinal)`; the shipped key is `(marker, message identity, name sequence)`. That is *smaller* and it is the rule the docs now state, so the code and the sentence a reader checks are the same object. It needs no new keying primitive, no change to the certified usage-ownership region (`stats.py:625-639` untouched), and it preserves the two behaviours that must not collapse (repeated blocks inside one row; distinct copies). The one weakness is F2 above: the key is *content* while row ownership is *rendered events*, and the two coins coincide only because identical content renders identically under the default config.

2. **R20‑F2 is the place where the design should change rather than keep growing, and the simpler alternative is available today at the adapter.** The consumer currently hard-codes the tool vocabulary (`"AskUserQuestion"` at `stats.py:653,659,663`) and reconstructs “which row of the record owns the tool” with a **second** first-row map (`first_question_row_by_source_seq`, `:614,618`) plus a two-branch name shuffle (`:656-664`). But the row that owns the tool is not a fact about names — it is the row the adapter *emitted for that block*: `claude_code.py:1200-1208` emits `QA_PAIR` for exactly the `AskUserQuestion` blocks, and `_tool_call_event` already annotates `TOOL_CALL` with `meta["tool"]` (`:1000`). Tagging `QA_PAIR` with `meta["tool"] = "AskUserQuestion"` and letting `stats` take rendered tool names from event meta (falling back to the reader's per-record names only for records whose calls render nothing) would delete one map, one consumer-side tool-name literal, the name shuffle, and the whole “move the name before/after the boundary” question — replaced by “the row says which tool it is”. It also removes F2's failure mode, because ownership becomes the rendered occurrence.
   **It changes no observable output**, so it must not be done now: it would rewrite the region this gate certified at 100% and re-open the R2 mutant set for nothing.

3. **Verdict on the follow-up: yes, keep it a follow-up — and merge it with item 2.** The one-pass projection (`(event, usage_or_None, is_copy, tool_names_for_this_row)`) still deletes six repeated `if not row.usage_duplicate` filters (`stats.py:1065-1088, 1119, 1149-1155`) and states each policy once. But “tool names for *this row*” is only knowable in the adapter (item 2), so the projection and the annotation are one contract, not two; filing them separately would produce an item that cannot be implemented as scoped. Do it before the next feature that touches `_build_call_rows_claude_code`, when the verdict has to be re-earned anyway. Meanwhile the shipped assertions (`tools_called == ["AskUserQuestion"]` on the boundary-only row, `{"AskUserQuestion": 1}` in its block, `{"read","read"}` once) are the durable guard against a “cleanup” that unifies the two maps — which is the failure class R19‑F1/R20‑F1 both came from.

4. **What I would not change:** the content-signature dedupe, withholding on `len(message_ids) > 1`, the boundary-only omission, per-copy tool occurrence as a row fact, the three-surface agreement (row → CSV → block), and the family report's “indeterminate + disclose, never silently numeric” posture.

---

## §6 Verified behaviours

1. **Usage ownership unchanged by this commit:** `stats.py:625-639` logic identical (message-id owner, `usage_duplicate = owner_row != row_index`, boundary-only → `None`, ambiguous markers → marker fallback); the sibling fixture still asserts `sum_input_tokens == 0`, `sum_cache_read_tokens == 0`, `peak_context_size == 20`, `n_trailing_calls == 0`, `n_checkpoints == 0`, `n_minor_updates == 1` at this head.
2. **Repeated same-marker rows:** names counted once, on the first occurrence's row; second occurrence `[]`; repeated blocks inside the row kept (`["read","read"]`); CSV `"read;read"` / `""`.
3. **Distinct copies:** `{"read": 1, "edit": 1}` and per-row CSV cells preserved — the key includes `marker`.
4. **Boundary rows:** tool fact retained (`tools_called == ["AskUserQuestion"]`, block counts `{...: 1}`), usage still absent from that row and from aggregates.
5. **Mixed prose+question rows:** question tool moved to the QA row and its block; `first_question_row_by_source_seq` is only consulted when the record actually carries the name (`has_rendered_question`, `:652-654`), so an unformattable question prompt leaves the name on the ordinary row instead of dropping it.
6. **`collect_tool_names` opt-in:** `stats.py:595-597` only; `usage_report.py:577` and `jsonl-metrics.py:224` pass no flag; no other reader of the map exists.
7. **`source_seq` alignment:** both sides filter with `claude_code.is_conversation_record`, count the position for every conversation record (including ones that yield no record), and skip blank/invalid lines identically; the metadata/user-record fixtures assert the resulting row placement.
8. **`jsonl-metrics` contracts intact:** index dedupe, qualified-timestamp fallback, ambiguous/conflicting omission *before* the fallback, tool indices keyed on `index_by_message_id`, and per-copy tool blocks sharing one index.
9. **Family report contracts intact:** `missing_records`, identical-repeat informational issue, conflicting-signature `indeterminate`, reused-UUID disclosure, unknown-dimension handling — all unchanged code, fixtures still present, schema validated in the malformed-line witness.
10. **Privacy:** `tool_names` from `block["name"]` only; no tool input or transcript text enters `tools_called`, the CSV cell, the block counts, or the usage projection; the new fixture's private input paths never appear in an assertion surface.
11. **Docs in sync with the new rule:** `session_extract/README.md:133-137` (“A repeated row with the same marker, message identity, and tool-name sequence contributes its tool names once; repeated tool blocks within one row remain separate occurrences. An `AskUserQuestion` tool name stays on that row's Q&A boundary even when the row also has prose”), `docs/DESIGN-GUIDE.md:307-314`, `docs/CONSUMERS.md:1103-1105`, `CHANGES.md:11-20` — all four say the same thing, and it is what `usage_records.py:164` + `stats.py:650-664` do. No stale “per marker” wording remains anywhere in `nyxloom/`.
12. **Gate receipt:** R0+R1 PASS at the exact HEAD, 100% changed-line and branch coverage, `files_missing_coverage: []`, no argv modification; the `assay: no judge_provenance recorded … imported from …/assay/src` line is the documented in-repo internal-consumer path (AGENTS.md), not a verdict doubt. **Caveat as in r19/r20: a green R1 is not behaviour evidence** — the tool-attribution branches R21‑F1 lives in are inside this 100% measurement and can still be deleted without a red test.

---

## §7 What this review did not establish (by reading)

- The literal head as `git` sees it (no `git` in this run); binding rests on `base.txt`, `commits.txt`, `files.txt`, the empty `status.txt`/`uncommitted.diff`, and the receipt's `commit` plus the log's verified-checkout line.
- Reachability of **R21‑F2** in the real corpus (a repeated `uuid` whose copies differ only in `isSidechain`); a `uuid`-frequency census over `~/.claude/projects/**/*.jsonl` with a per-copy `isSidechain`/`message.content` comparison would settle it.
- Whether the `AttributeError` path in `_load_records` (valid non-object JSON line) occurs in a real transcript; a scan for lines that parse to a non-object would settle it.
- That the generated CLI artifacts (`HARNESS-CLI-SPEC.md`, `harness-cli-surface.json`, `harness-cli-review.toml`) byte-match installed `cli_extended`; unchanged by this commit (no CLI surface change), and no receipt for the narrow `session-extract` lane exists at this head — only `tester-unified` ran. The changed-line measurement covers the same lines, so the behaviour verdict stands, but that lane should not be cited as evidence.

---

## §8 Handover verdict

**Blockers: none.** R20‑F1 is closed where it had to be closed (per-source-sequence accumulation plus a content dedupe), with a fixture that fails under the old per-marker accumulator and under a name-level dedupe, and that pins the “two `read` blocks in one row” case plus the CSV cells. R20‑F2 is closed in behaviour (question tool on the QA row and in its own block) while keeping the boundary-only tool fact and its usage-ownership separation. The r19 fixes are intact: unfiltered boundary attribution, per-row CSV assertions, and the timestamp-fallback statement in `AGENT-INFRA-FACTS.md`. Alignment, the opt-in, `jsonl-metrics` ordering, family identity/`missing_records`, and privacy all re-verified.

**Non-blockers, in the order I would spend the effort:**
1. **R21‑F1 (LOW, same wave — one fixture)** — add a non-question `tool_use` to the mixed prose+question record and assert `prose_row == ["read"]`, `question_row == ["AskUserQuestion"]`, and the two CSV cells. Without it, the branch that keeps other tools on the row is deletable with a green suite.
2. **R21‑F2 (NIT)** — note the `isSidechain` blind spot in the dedupe key; fold the correction into item 3 rather than patch it now.
3. **R21‑F3 (NIT, process)** — file the follow-up as **one** backlog item (adapter-side tool annotation on rendered events **plus** the one-pass event/usage/tool projection), since the projection cannot be scoped without the annotation. Do it before the next feature that touches `_build_call_rows_claude_code`.
4. Residual, unchanged: boundary-only rows publish `0` not blank; the pre-existing naive/aware `elapsed` subtraction; the `_load_records` non-object crash — file the latter two where they belong (extract-report robustness / adapter hardening), not in this series.

**R2 note (updated for this head).** The `session-extract` lane still needs R2 for its release gate. Inspection points worth naming: `usage_records.py:152-169` (the dedupe — a mutant that removes `seen_tool_rows` must die at `test_session_extract_usage_report.py:632-670`, and a mutant that name-dedupes inside a row must die at `:661`); `:157` (a mutant dropping the `source_seq is not None` guard must die at `:673-685`); `:153` (a mutant ignoring the opt-in flag must die at `:685`); `stats.py:611-618` (both first-row maps); `:650-664` (the question split — **R21‑F1 is the hole in the kill set**); `:625-639` (`owner_row is None` arm); `:1065-1088, 1119, 1149-1155` (copy filters); `jsonl-metrics.py:200-240` (fallback order). Killing fixtures: `tests/test_session_extract_usage_report.py:487-670, 673-685, 775-825, 905-1000` and `tests/test_session_extract_stats.py:140-211`.

**Verdict: ACCEPT** — mergeable on correctness, privacy, schema, CLI and family-status grounds; R20‑F1 and R20‑F2 are verified closed at `478392e01`, the r19 fixes remain intact, and the gate binds R0+R1 PASS to this exact head. R21‑F1 is a one-fixture oracle gap in the region R2 must judge; R21‑F2 and R21‑F3 are recorded follow-ups rather than this wave's work.
