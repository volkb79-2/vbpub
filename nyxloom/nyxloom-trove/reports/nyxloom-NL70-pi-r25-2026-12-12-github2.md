# Pi Open Design review R25 — NL‑70 session‑family usage reports (follow‑up verification)

**Binding.** `base.txt` = `7c5ffdfb5c55e2f7b824bfdd6c10dad59ba7fcc4` (`base_source=explicit`); `commits.txt` = 54 `sha subject` lines, newest `af672a63e fix(nyxloom): retain explicit CMRU target age pin`, oldest `ab2820e5d feat(nyxloom): add session-family usage reports`; `status.txt` empty and no `uncommitted.diff`, so the rendered tree is clean at the stated head; `before-state.txt` records `head=af672a63e126c44d373ff5f9da0a4ed46f66736e` on `refs/heads/nyxloom-20261211_134740-nl70-usage`. `files.txt` = 43 paths and `diff.txt` carries exactly 43 `diff --git` sections — **the diff and touched-file list are complete and mutually consistent**, and every cited line below matches the worktree.

**Receipt.** The brief names `rgw-tester-unified-20261212T204239-v1001.verdict-1.json`; no file with that literal name exists, but the run directory of that name (`~controller/remote-gates/rgw-tester-unified-20261212T204239-v1001`) carries the same evidence and **binds this head**: `meta.json` → `sha af672a63e126…`, `base 7c5ffdfb5c55…`, `lane tester-unified`, `project_dir nyxloom`; `result.json` → `PASS`, exit 0; `artifacts/.assay/verdict-tester-unified.json` → `commit af672a63e126c44d373ff5f9da0a4ed46f66736e`, `resolved.base 7c5ffdfb…` (via `--request-base`), `R0 PASS`, `R1 PASS` (`pct 100.0`, `covered/executable 2261`, `branches 480/480`, `missing_lines {}`, `missing_branch_lines {}`, `files_missing_coverage []`, `considered 8`, `source_roots ["src","tools/jsonl-metrics.py"]`), `assay_version 12.4.2.dev2551+gaf672a63e`. The receipt binds head and base; R2 is pending by the estate rule and no receipt for the `session-extract` lane (rigor R0–R3) exists in this material.

Read-only run: no command, script, test, gate or program executed; nothing staged, committed or reverted.

Scope honoured: this round rechecks R24's L1/L2/L3/M1/NIT1–6 at `af672a63e`, including the two commits that landed after the R24 head (`bce1e76c8`, `af672a63e`).

---

## Blocking findings

**None.** Every R24 follow‑up has an implementation at this head except one wording correction that was applied but is factually wrong (M1 below, which is a documentation compatibility claim, not a code defect).

---

## Findings

### M1 — MEDIUM (regression introduced by this follow‑up): both the changelog and the module README now state a CSV column‑position fact that is false, and that contradicts `CLI-REFERENCE.md`

`CHANGES.md:30-32` ("Its CSV adds two fixed columns: **appended after existing fields for non‑Pi reports** and before optional Pi/profile fields for Pi reports"), `src/nyxloom/session_extract/README.md:157-159` ("The two fixed CSV columns are **appended after existing columns for non‑Pi reports** and inserted before optional Pi/profile columns for Pi reports, so positional CSV readers must account for them"), versus the code at `src/nyxloom/session_extract/stats.py:1371-1382`:

```python
headers = [..., "compact_duration_ms", "usage_duplicate", "usage_unowned"]
if pi_rows:
    headers.extend(f"pi_usage_{key}" ...)
    headers.extend(f"pi_cost_{key}" ...)
w.writerow(headers + [f"profile_{p}_words" for p in profile_names])   # ALWAYS appended
```

`profile_names = sorted(PROFILES)` (`stats.py:1362`) and `PROFILES` is a static non-empty dict (`config.py:453`), so the `profile_*_words` columns are present in **every** CSV, not only Pi reports, and they are written *after* the two new columns. Therefore the two new columns are inserted before the profile columns **in every report kind**, and every existing `profile_*_words` column moves right by two positions in every report kind.

Reachable behaviour: `nyxloom-harness extract-report SESSION --type csv` on an ordinary Claude/Codex/OpenCode session. An in‑repo/out‑of‑repo positional reader written against the base header maps index 24 → `profile_operator-review_words`; at this head index 24 → `usage_duplicate` (`True`/`False`) and index 26 → `profile_operator-review_words`. The docs supply exactly the reassurance — "appended after existing fields for non‑Pi reports" — that makes such a reader break silently, and `docs/CLI-REFERENCE.md:64` says the *opposite* placement ("CSV includes both boolean columns before optional Pi/profile columns"). Two of the three adopter docs cannot both be true; one is false; and no test can go red on either claim (no assertion pins the CSV header list — the existing checks are `startswith("marker,timestamp")` and a `DictReader` field name).

Impact: a false compatibility certification in the three documents a consumer reads, on the one command whose CSV the docs explicitly warn positional readers about; R24‑NIT5's prescribed wording encoded an analysis error and the fix round copied it into two documents.

Smallest adequate correction: delete "appended after existing fields for non‑Pi reports and" from both sentences and say the two columns are inserted before the (always present) `profile_*_words` columns and the (Pi‑only) `pi_*` columns, so every existing `profile_*_words` position shifts by two in all report kinds; align `CLI-REFERENCE.md:64` by dropping "optional" for the profile columns. Alternatively (cheaper and strictly better for positional readers) move the two columns after the `profile_*_words` columns in `render_detailed_csv` — then README/CHANGES are true as written and no existing column moves in any report kind, at the cost of one flipped sentence in `CLI-REFERENCE.md`. In either case add one oracle asserting the full header tuple (`tests/test_cli_extract.py` or `tests/test_session_extract_stats.py`) so the claim and the code cannot drift again.

### L1 — LOW: the restored CMRU pin's comment does not name the oracle that makes the declaration non‑redundant (so the same red gate can be produced again)

`nyxloom/cmru.toml:208-215`:

```toml
# This estate's own devcontainer image. CMRU's `internal = true` defaults to a
# zero-day window, but keep the target-level zero explicit: this rolling input
# must not acquire an age gate if that default changes.
[versions.targets."oci.mdt-base"]
mode = "single"
constraint = "*"
age_window_days = 0
```

The comment answers the "why is it here despite `internal = true`" question (a future default change must not age‑gate the rolling base), which is the R24‑L3 question, and the resolved block is coherent (`cmru.toml:223-227`: `age_window_days = 0` with `age_cutoff` equal to `resolved_at`). What it does **not** say is that a shipped oracle asserts the *literal presence* of the declaration, which is what made the R24 follow‑up fail R0 — `tests/test_versions_image_pins.py:133-138` (`test_mdt_base_opts_out_of_the_age_window_at_target_level`: `assert target["age_window_days"] == 0`, `assert "age_window_days" not in target["oci"]`, reading raw TOML) and `:81` inside `_assert_mdt_base_pin` (`assert target["age_window_days"] == target["resolved"]["age_window_days"] == 0`, reached through `test_nyxloomd_base_uses_the_mdt_base_record_digest` at `:141-147`).

Reachable consequence: `cmru/docs/UPGRADING-8.0.md` documents that "`internal = true` replaces hand-written `age_window_days = 0` … the declaration is now **redundant**". A maintainer (or the next review) who reads cmru's own upgrade note, or this comment, and deletes the line as housekeeping gets a red `tester-unified` R0 in *nyxloom's* suite, at a distance, from a non-nyxloom config edit — which is precisely the sequence that just cost this series a gate run.

Smallest adequate correction: one clause in the comment naming the oracle ("`tests/test_versions_image_pins.py` pins the literal target-level declaration"), so the coupling is visible at the site that invites its deletion.

### L2 — LOW (provenance inconsistency in the delta's own premise; unknown at this head)

Read-only facts that cannot all be true together: the pin is a **net addition** relative to the review base (`diff.txt` hunk `@@ -206,11 +206,13 @@`: base has no `age_window_days` in the `oci.mdt-base` target table), while the two oracles that require the literal key (`tests/test_versions_image_pins.py:81,136`) are **unchanged by this delta** (the file is not in `files.txt` and has no `diff --git` section) — so those oracles are base‑tracked and the base tree would fail them. The R24 controller note asserts the gate failed R0 at exactly `test_mdt_base_opts_out_of_the_age_window_at_target_level` when the line was removed, which is consistent with the oracle, but then the base (pre‑line) must already have been red at those two tests.

Impact: none on the head, which is green (`R0 PASS`), but the delta's stated premise ("L3 was a redundant no‑op line that we removed; removal broke a pre‑existing test") and the base's greenness cannot both hold, which matters for how the release record describes this change. **What would settle it:** a `tester-unified` (or any R0) verdict bound to `7c5ffdfb…`, or `git log -S 'age_window_days' -- nyxloom/cmru.toml` plus the introduction commit of `tests/test_versions_image_pins.py` — neither is available read-only here.

---

## Recheck of R24's findings at `af672a63e`

| R24 item | verdict at this head |
|---|---|
| **L1** — block JSON `0 → null` undisclosed | **CLOSED.** `CHANGES.md:26-29` states it and teaches the consequence ("`report-sheet --json` block fields `first_response_*` and `sum_*` are `null` when the block has no counted response or trailing rows; JSON consumers must accept `null` in those fields and distinguish it from a measured zero"). Code agrees (`stats.py:1094-1100` `_sum_recorded` returns `None` for an empty counted set; `stats.py:1163-1190` `first_response_*` `else None`; `cli.py:1706-1709` `dataclasses.asdict(b)`). Block‑level oracles exist (`tests/test_session_extract_stats.py:199`, `tests/test_session_extract_usage_report.py:593`). Residuals: NIT‑3 (narrowness) and NIT‑4 (no JSON‑level oracle) below. |
| **L2** — `assay.toml` contradicted tester‑unified's branch receipt | **CLOSED.** `assay.toml:76-86` no longer contains the "unlike tester-unified … D-064-L2" comparison; it now states the lane's own fact. The receipt's `--cov-branch`, `branches 480/480`, `require_branch: true` are no longer contradicted anywhere. Residual overstatement: NIT‑5. |
| **L3** — explicit `age_window_days = 0` on an `internal = true` target | **CLOSED as a question, open as a comment.** The oracle does require the pin (verified above: raw‑TOML assertions at `tests/test_versions_image_pins.py:81,136`), the comment now explains why the explicit zero remains even though `internal = true` currently defaults to zero, and the resolved record is coherent (zero-day cutoff). New: L1/L2 above. |
| **M1** — a Claude message whose usage exists but renders no event is silently absent | **CLOSED AS AN ACCEPTABLE NON‑BLOCKING FOLLOW‑UP.** `backlog/NL-94-claude-tool-only-usage-is-omitted-from-extract-report.md` is filed (open, `bugfix`, medium, provenance "Pi Open Design GitHub2 review R24 of NL-70"), `backlog/INDEX.md:57` records it consistently, and its Problem/naming of the class matches the code at head (`stats.py:633` rows come from `events`; `:644-651` flags are per rendered row; `:1219` counts rows). The disclosure is in both adopter surfaces: `session_extract/README.md:167-172` ("Claude messages with recorded usage but no rendered event (for example, a tool-only assistant message while tool-call rows are disabled) are also absent from `extract-report`; `extract-usage` counts them. NL-94 tracks this gap") and `CHANGES.md:20-23`. It does **not** overstate `usage_unowned`: NL‑94 says explicitly "The existing unowned counter covers only messages that produced a row", and the legend's "unowned = usage present only on boundary rows" (`stats.py:1557`) matches the code (`usage_unowned` is set only when the message has no rendered non‑boundary owner, `stats.py:643-648`). It stays non‑blocking: the class predates this delta, it is now disclosed at the surface and in the changelog, and the real fix (building Claude rows from the usage ledger) is the structural change that belongs in its own wave. |
| **NIT 1** — "per API call" in generated sites | **CLOSED.** No occurrence remains in live text (only in the archived R22/R24 reports): `cli_registry.py:1430` ("one… row per rendered event"… `extract-report` summary), `docs/HARNESS-CLI-SPEC.md:19` (regenerated), `cli.py:1669-1677` (handler docstring: "one row per rendered event", "csv writes the detailed rendered-event rows"), `session_extract/README.md:117`, `:1516-1517`, `docs/CONSUMERS.md:1045-1046`, `docs/DESIGN-GUIDE.md:729-730`. |
| **NIT 2** — CHANGES asymmetric about the two JSON booleans | **CLOSED.** `CHANGES.md:28-29` ("Per-call JSON rows expose both `usage_duplicate` and `usage_unowned`"). |
| **NIT 3** — `duplicate_claude_usage` missing from CONSUMERS' vocabulary | **CLOSED.** `docs/CONSUMERS.md` now lists it separately: "duplicate-source codes, and the informational usage-row code `duplicate_claude_usage`", matching `session_extract/README.md:275-278` (a collapsed usage row after signature comparison) and the schema enum (`schemas/session-family-usage-v1.schema.json:49`). |
| **NIT 4** — "unambiguous identity" conflated two conditions | **CLOSED.** `session_extract/README.md:136-140`: "remain row facts when the source marker identifies one record, **even if it has no safe `message.id`**; they are withheld when a marker maps to several message IDs". Matches `stats.py:611-620` (`message_id_by_marker` only for single‑ID, non‑ambiguous markers), `:640-655`, and the oracles (`tests/test_session_extract_stats.py:195-196` keeps model/effort on the no‑owner row, `:270-283` withholds for an ambiguous marker). |
| **NIT 5** — CSV compatibility wording described only one layout | **NOT CLOSED — see M1.** The prescribed wording was applied verbatim to `CHANGES.md:30-32` and `session_extract/README.md:157-159`, and it is false: the profile columns are always present and always follow the new columns, so they move in every report kind, not only Pi reports. |
| **NIT 6** — condensed table separator is narrower than the table | **Assessed, not a finding.** `stats.py:1456` `_TABLE_WIDTH = 124` versus the header at `stats.py:1566-1567` (127 characters) and the footer at `:1643-1650`. Purely cosmetic: this is human‑readable text with no consumer parsing it, the header/data lines are not truncated, and no documented contract mentions the rule width. Still cosmetic, still not affecting the output contract — noted and dropped. |

---

## Further findings

### NIT 1 — `USAGE_STATE=duplicate` is a notation the report never prints

`session_extract/README.md:154-156` and `docs/CONSUMERS.md:1103-1104` say `report-detailed` "exposes them as `USAGE_STATE=duplicate` or `USAGE_STATE=unowned`". The code emits a **column** named `USAGE_STATE` whose cell is `duplicate`/`unowned`/empty (`stats.py:1420-1421` headers, `:1431` values). A reader grepping the documented literal finds nothing, and the shape is a table column, not a `key=value` pair. Smallest correction: "shows a `USAGE_STATE` column with the value `duplicate` or `unowned`" (one site, mirrored). (`CHANGES.md:29-30` already uses the accurate "expose duplicate and unowned usage states as `USAGE_STATE`".)

### NIT 2 — the block counter's own comment says "messages", the field and every renderer count rows

`stats.py:294` reads "Source messages with usage but no rendered non‑boundary row to own it", while the field name is `n_unowned_rows` (`stats.py:292-295`), the increment is per rendered row (`stats.py:1219`), the footer prints "unowned **rows** excluded: N" (`stats.py:1650`), and the legend says "usage present only on boundary rows" (`stats.py:1557`). Today one message cannot produce two boundary rows, so the two readings coincide; a future boundary-producing event would make "messages" overstate. Smallest correction: "Rendered rows whose source message has usage but no non‑boundary row to own it." (mirrors the `n_duplicate_rows` comment at `:293`).

### NIT 3 — the new `null` clause describes only one of `_sum_recorded`'s two null causes

`CHANGES.md:26-28` says the `sum_*` fields are `null` "when the block has no counted response or trailing rows". `_sum_recorded` (`stats.py:1094-1100`) also returns `None` when a *counted* trailing row's dimension is unknown (pre‑existing), so a consumer could read the clause as "null only means empty" and mis‑report a block whose calls are present but token‑unknown. Smallest correction: append "or when a counted trailing row's dimension is unknown".

### NIT 4 — the block‑JSON `null` contract still has no oracle at the JSON boundary

Only unit‑level `Block` assertions pin the values (`tests/test_session_extract_stats.py:199`, `tests/test_session_extract_usage_report.py:593`); `test_extract_report_json_output` (`tests/test_cli_extract.py:654-661`) asserts only "a non‑empty list". The compatibility fact is about what `dataclasses.asdict` publishes, so deleting the clause in CHANGES or a later `Block` field rename goes unnoticed. Smallest correction: one assertion on a rendered block's JSON keys (`first_response_input_tokens is None`, `sum_input_tokens is None`) in the existing CLI JSON test.

### NIT 5 — `assay.toml:85-86` still claims exclusivity that the receipt's own lane contradicts less strongly than before

"`this lane's changed-line judge is the only thing gating the new session_extract code`". `tester-unified` declares `source_roots = ["src", "tools/jsonl-metrics.py"]` (`assay.toml:67`) with `fail_under 100.0` and `--cov-branch`, so it gates the whole of `src/nyxloom/session_extract` too; what is unique to the narrow lane is the changed‑line judgment and the R2 mutation targeting on `src/nyxloom/session_extract` (`assay.toml:175`). The sentence is defensible only if "changed-line" scopes "the only thing". Smallest correction: "…and this lane's changed-source scope is what adds R2 mutation targeting for that package". (Low priority: it is a TOML comment, and it no longer contradicts a receipt.)

---

## Regression recheck across the whole NL‑70 delta at this head

- **Privacy.** No leak reachable. `UsageRecord` remains scalar usage + safe IDs + timestamps + content‑free fields; `usage_report.py` never reads tool text (the only string fields it emits are issue codes/paths/`type(exc).__name__`/counts, `usage_report.py:470-486,640-680`), and `render_usage_report` never prints transcript content. The new block columns are counts. `docs/AGENT-INFRA-FACTS.md:190-199` is claim‑accurate against `tools/jsonl-metrics.py:196-235` (index uses the first timezone‑qualified copy's timestamp; a copy with an unusable timestamp contributes no index only when no other copy of the same ID has one; conflicting/unidentified rows are omitted; readset/orientation/boundary report no excluded‑row count).
- **Schema shape.** `session-family-usage-v1.schema.json` closes the issue‑code, disposition, role, compaction‑status and context‑point enums; top‑level `required` and `additionalProperties: false` match the emitter (`usage_report.py:1018-1070`), the `session` required list matches `SessionAccumulator.to_dict` (`usage_report.py:246-272`) key‑for‑key, and `compaction.trigger` is a nullable string rather than a closed enum, which is what lets Claude's preserved trigger strings through. The private `_source_order` sorting key is popped before publication (`usage_report.py:1011-1012`), so `additionalProperties: false` is not violated. A test validates the emitted report against the schema (`tests/test_session_extract_usage_report.py:1063-…`).
- **Message identity.** Unchanged and consistent: usage is keyed on a safe `message.id` (`stats.py:603-620`); a marker that maps to several IDs withholds (`:611-618`, `:638-639`); a marker that identifies one record keeps the facts even with no safe ID — and the shared reader replaces that record with an all‑unknown projection (`usage_records.py:177-182`), which is why "no safe ID ⇒ blank token fields" is true at both surfaces rather than a documented withholding of values the code publishes.
- **Event/tool attribution.** Unchanged mechanism: `tool_names_by_source_seq` keyed on `(marker, message_id, is_sidechain, tool_names)` with `is_sidechain=bool(...)` (`usage_records.py:160-175`), the `AskUserQuestion` split at `stats.py:661-676`, `tool_counts` deliberately unfiltered by the duplicate flag (`:1156-1160`). CHANGES' "identical tool-name sequences count once; repeated tool blocks within one row remain separate occurrences" matches `usage_records.py:160-175` + `tests/test_session_extract_stats.py:270-320`.
- **Index alignment.** `_iter_indexed_claude_calls` is the single index producer for both `load_calls` and `_iter_tool_uses_full_records`; membership in `index_by_message_id` is what filters tool records, so a tool block from a copy with a malformed timestamp still lands on the message's unique call (`tools/jsonl-metrics.py:196-235`).
- **Known vs unknown.** One‑directional and unchanged: `0`/`—`/`null` mean not counted or not recorded; explicit source zeros survive as zeros (`usage_records` record values, `_Totals.from_record` at `usage_report.py:113-126`); withheld rows increment `missing_records` (`usage_report.py:96-101`, witnessed by `tests/test_session_extract_usage_report.py:986-987,1022,1061,1161,1228,1287`).
- **Aggregate totals.** Duplicate/unowned rows no longer move unique totals (`stats.py:1094-1101,1103-1127,1159,1196-1204,1207-1212`); `_block_cost`/`_peak_context` skip copies; condensed totals aggregate every block, suppressed or not (accumulation precedes the `continue` at `:1611-1613`); compaction‑cluster merges transfer both counters (`:1272-1276,1290-1291,1307-1308`) without double counting because the predecessor is popped (`:1347-1351`) — witnessed at `tests/test_session_extract_stats.py:699-729`.
- **Error handling.** `cmd_extract_report` converts `NotImplementedError`/`OSError`/`sqlite3.Error`/`ValueError` to `error: …` + exit 1 (`cli.py:1690-1692`, oracle `tests/test_cli_extract.py:625-641`); `cmd_extract_usage` converts `LocateError`/`OSError`/`RuntimeError`/`ValueError` and relies on `usage_report`/`locate` to turn `sqlite3.Error` into `unreadable_*` issues (`usage_report.py:591-601,851-909`, `locate.py:1215-1221`) — no reachable escape found, though the asymmetry with `cmd_extract_report`'s explicit `sqlite3.Error` is worth remembering if a new reader is added.

---

## Design critique

1. **Keep M1 non‑blocking, but land NL‑94 as the ledger projection, not as a fourth counter.** A "no‑row omission count" bolted onto the event‑only row builder would create a second disclosure vocabulary beside `usage_unowned`, and the two would then both need documentation, tests and renderers. Building Claude rows from the usage ledger and rendering events *within* them — emitting the Pi‑style `api_call` row (which the Pi builder already does at `stats.py:508-521`) — closes NL‑94, makes `usage_unowned` unnecessary (a boundary message gets its own row instead of a flagged boundary row), makes `extract-report` and `extract-usage` agree call‑for‑call, and lets "calls = unique responses" be literally true. Consequence to accept: `first_response_*`, `n_trailing_calls`, block boundaries and the condensed view all key on *rendered* rows, so this changes the shape in the region this gate certified at 100 % — hence its own wave, as R24 said.
2. **The three usage states should still be one structural field, and this round produced new evidence for it.** `usage_duplicate`/`usage_unowned` are consulted at ~16 sites (`stats.py:198-200,635-651,677,728-729,1094-1101,1103-1127,1159,1196-1204,1215-1219,1377,1395,1431`) and each consumer re‑derives "is this row counted?". One `usage_state: Literal["owned","duplicate","unowned"]` with a `counted` property would (a) delete `usage_is_unattributed`, (b) give every renderer one value to switch on, and (c) turn the CSV's two boolean columns into **one** `usage_state` column — which halves the compatibility surface and removes the entire positional‑shift class behind M1 above, because one added column is still a shift but the doc can state one rule instead of two incompatible ones. Consequences: the per‑call JSON shape changes (`usage_duplicate`/`usage_unowned` disappear), the tests asserting two booleans change, and a mixed state becomes representable (it is currently prevented only by construction).
3. **If the event‑only row contract is kept, state the placement rule once and test it.** The CSV ordering is the one place where this delta's documentation actually certifies something false. Whether the columns move to the true end or the docs change, a header‑tuple assertion is the only mechanism that can go red; prose in three documents cannot.
4. **Disclosure discipline held.** R24's rule — any state that produces a blank also gets a counter, in the footer *and* in JSON — was implemented for duplicates and unowned rows and is now honoured for the no‑row class by disclosure + backlog rather than a silent omission. That is the right shape for the remaining gap: the counter stayed at the level where the consequence appears (rows), and the omission that has no row is named in prose and tracked.
5. **The CMru pin is an example of the estate's "hidden coupling" hazard, not of redundancy.** The declaration `internal = true` makes the effective value identical (`cmru.toml:215` vs `:221-227`), but a shipped oracle pins the literal key, so the line is load‑bearing for R0 while cmru's own upgrade note calls it redundant. Two cheap durable fixes: name the oracle in the comment (L1), and file the reverse‑direction question in nyxloom's backlog ("either drop the oracle or drop the declaration — but not both silently"), because right now the safest reading of this file is the one neither document states.

---

## Unknowns (what would settle them)

- **Whether the review base `7c5ffdfb…` was green at the two mdt‑base age oracles** (L2) — a verdict bound to that commit, or `git log -S 'age_window_days' -- nyxloom/cmru.toml` together with the introduction commit of `tests/test_versions_image_pins.py`.
- **The `session-extract` lane's own R1/R2 state** — it declares `rigor = ["R0","R1","R2","R3"]`, and nothing in this material binds a verdict for it; R2 remains pending for `tester-unified` by the estate rule.
- **Whether anything outside this repo parses `extract-report` CSV by column position** (M1's real exposure) — every in‑repo reader uses `csv.DictReader`, but the base header had `profile_*_words` last, and the docs' reassurance is aimed precisely at out‑of‑repo positional readers.
- **M1's frequency in real transcripts** (unchanged from R24) — `extract-report --json` call count versus `extract-usage` `assistant_calls` on the same session.

---

## Recommendation

**ACCEPT WITH ONE NON‑BLOCKING MEDIUM FINDING.**

Every R24 blocker and follow‑up has a real implementation at `af672a63e`: the block‑JSON `null` contract is stated in the changelog, the false tester‑unified comparison is gone from `assay.toml`, the CMRU target pin is restored with a comment that explains why the explicit zero survives `internal = true`'s current default (and the two oracles that require it are unchanged and green at head), the `per API call` wording is fixed in all live sites, both boolean names appear in CHANGES, `duplicate_claude_usage` is enumerated correctly, the identity sentence now distinguishes one‑record markers from multi‑message markers, and the no‑event Claude usage class is filed (NL‑94), disclosed in README and CHANGES, and does not overstate what `usage_unowned` counts. No regression I can reach in privacy, schema shape, message identity, tool/event attribution, index alignment, known‑vs‑zero semantics, aggregate totals or error handling; the supplied receipt binds `R0 PASS`/`R1 PASS` (100 % changed-line and branch) to this exact head.

Carry into the release record: **M1** (the CSV column‑position claim is false in two documents and contradicts the third — fix the docs, or move the two columns to the true end, and add a header‑tuple oracle) first, because it is a compatibility fact a candidate adopter can act on before the release note; then **L1** (name the oracle in the restored CMRU comment); then the NITs (the `USAGE_STATE=` notation, the "messages" comment, the `null` clause's second cause, a JSON‑level `null` oracle) and **L2** as a release‑record note or a base‑bound probe. `NL-94` (M1's design sibling) should land as the ledger‑row projection in its own wave, and the `usage_state` collapse remains the cheaper change that would have prevented this round's documentation defect from being expressible at all.
