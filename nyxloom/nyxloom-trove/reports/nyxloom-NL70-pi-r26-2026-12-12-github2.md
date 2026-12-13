# Review R26 — NL-70 session-family usage reports (R25 follow-up verification)

**Binding / scope.** The rendered material's `base.txt` is `1ca9709955555b6a76ba994c51a65ead105d61c6` (`base_source=origin/main-fallback`), and `commits.txt` therefore includes ~130 commits older than the NL‑70 base (`7c5ffdfb5c55…`, the oldest NL‑70 line, then `ab2820e5d feat(nyxloom): add session-family usage reports`). The hostobs/M5, ciu and `scripts/controller/pi-ctl-launch.sh` sections of `diff.txt` are pre-NL‑70 noise and are not reviewed. The NL‑70 target is the `nyxloom/` + root-`docs/AGENT-INFRA-FACTS.md` delta from `7c5ffdfb5` to HEAD `02d26102b`, plus the dirty tree (`status.txt`: 8 modified nyxloom paths, 2 untracked reports).

**Read-only.** No command, test, gate or program was executed; every fact below is read from the tree and the rendered diff. Where a fact cannot be established by reading, it is stated as unknown with what would settle it.

---

## Direct answers

### 1. Is R25‑M1 closed? **YES — code, tests and docs now agree.**

`src/nyxloom/session_extract/stats.py:1381-1385` builds the header as `headers(base 24 + Pi) + profile_headers + usage_headers`, and `:1404-1410` builds each row as `values(base+Pi) + profile_values + usage_values`, so the two booleans are the **last two columns for every source kind**, including Claude/Codex/OpenCode (where `profile_*_words` are always present, `PROFILES` non-empty) and Pi (where `pi_usage_*`/`pi_cost_*` precede them). No existing column moves relative to the released base layout.

The oracle is exactly what R25 asked for — `tests/test_cli_extract.py:691-733` asserts full header **equality**, not `startswith`/`DictReader`:
- Claude: `base_headers + profile_headers + usage_headers` (`:707`), plus row-arity and `csv_rows[1][-2:] == ["False","False"]` (`:708-709`);
- Pi: `base_headers + ["pi_usage_input","pi_usage_output","pi_cost_total"] + profile_headers + usage_headers` (`:728-730`), plus row-arity and trailing cells (`:731-733`).

The 24 `base_headers` are a literal frozen copy of the pre-existing columns, so any future column addition or insertion goes red. `_pi_dimension_keys` (`stats.py:406-417`) yields exactly `["input","output"]` / `["total"]` for the fixture's `usage {input:7, output:2}` / `cost {total:0.125}`, so the Pi expectation is correct, not aspirational. Other CSV readers in the suite (`test_session_extract_stats.py:211,247,473`, `test_session_extract_usage_report.py:605,718`, `test_session_extract_pi_surfaces.py:793`, `test_session_extract_stats_{codex,opencode}.py`) use `DictReader`/`startswith` and are unaffected by the move.

### 2. Does documentation state placement accurately? **YES at the three sites that state it; one wording is imprecise (see F2).**

- `src/nyxloom/session_extract/README.md:157-160` — "Every CSV report appends these two fixed columns after all previously existing columns, including Pi usage/cost and profile columns, so existing column positions stay stable." True.
- `docs/CLI-REFERENCE.md:64` — "CSV preserves existing columns in place and appends the two usage booleans after Pi usage/cost and profile columns." True.
- `CHANGES.md:31-33` — "Its CSV appends two fixed columns … after all previously existing fields in every report kind, preserving their column positions." True in substance; "report kind" is the wrong noun (CSV is a *format*, not a kind) → F2.
- `docs/CONSUMERS.md:1103-1105` and `docs/DESIGN-GUIDE.md:298-313` state no placement, so neither can be false; the module README + CLI-REFERENCE + CHANGES carry the compatibility fact, which is the right division.

The R25 wording is gone from every live document (the only remaining occurrences of "inserted before optional Pi/profile columns" are in the archived review reports, where they belong). No false certification remains.

### 3. Does L1 name the literal‑key oracle? **YES.**

`cmru.toml:209-212` now ends: "… The test in `tests/test_versions_image_pins.py` also pins this literal target-level key." That path resolves from the `nyxloom/` project dir, and the oracle is real: `tests/test_versions_image_pins.py:133-138` (`test_mdt_base_opts_out_of_the_age_window_at_target_level`) reads raw TOML via `_target` (`:53-57`, `document["versions"]["targets"]["oci.mdt-base"]`) and asserts `target["age_window_days"] == 0` — a missing key raises `KeyError`, so the assertion pins *presence*, not just value. The second, indirect oracle (`_assert_mdt_base_pin`, `:81`, reached through `test_nyxloomd_base_uses_the_mdt_base_record_digest` at `:141-147`) also requires it. The comment names the file but not the test, and does not mention the second oracle; that is within what R25 prescribed, so L1 is closed.

### 4. Other R25/R24 follow-ups the delta claims to close — recheck at this tree

| Item | State |
|---|---|
| **R25 M1** (CSV placement false in 2 docs, contradicted by the third) | **CLOSED** — code, full-header oracle, three docs aligned (above). Residual wording → F2. |
| **R25 L1** (CMRU comment names the oracle) | **CLOSED** — `cmru.toml:209-212`; oracle verified. |
| **R25 NIT 1** (`USAGE_STATE=duplicate` notation) | **CLOSED in the sites the round touched** — `README.md:154-156`, `CONSUMERS.md:1103-1104`, `CHANGES.md:30-31`, `CLI-REFERENCE.md:64` all say a `USAGE_STATE` **column** with cell `duplicate`/`unowned`, matching `stats.py:1426,1435`. |
| **R25 NIT 2** (`n_unowned_rows` comment said "messages") | **CLOSED** — `stats.py:294-295` now "Rendered rows whose source message has usage but no boundary row to own it". |
| **R25 NIT 3** (null clause named only one cause) | **PARTLY CLOSED, leaked a new inaccuracy** — `CHANGES.md:26-28` now names the unknown-dimension cause but overreaches for `sum_cost_usd` and for `first_response_timestamp` (F2). |
| **R25 NIT 4** (no JSON-level null oracle) | **CLOSED** — `tests/test_cli_extract.py:666-688` asserts `n_trailing_calls == 0`, `first_response_input_tokens is None`, `sum_input_tokens is None` on a rendered block; in the `session-extract` lane's argv (`assay.toml:118`). |
| **R25 NIT 5** (`assay.toml` exclusivity claim) | **CLOSED** — `assay.toml:84-86` now separates changed-line scope from "the broader lane covers the complete CLI" (true: `tester-unified` `source_roots=["src","tools/jsonl-metrics.py"]`, `assay.toml:65-76`). |
| **R24 L1/L2/L3, M1, NIT1/2/3/4** (already closed at `af672a63e`) | **Still closed at this tree**; the uncommitted edits touch only the CSV/null/`USAGE_STATE`/comment text they were about. `per API call` is gone from live text; NL‑94 remains filed and disclosed. |
| **R25 L2** (CMRU base-greenness provenance) | **DROPPED — see F4.** The follow-up LOG does not mention it, resolve it, or carry it into the release record. |

---

## Findings

### F1 — **MEDIUM** (contract defect of this change): the published usage-report schema rejects one of the report's own issue codes

- Emitter: `src/nyxloom/session_extract/usage_report.py:500-503` appends `code="path_resolution_failed"` (disposition `indeterminate`) whenever `Path.resolve` fails for a member/run path (`_try_resolve_path`, `:487-495`).
- It is part of the public vocabulary: documented at `src/nyxloom/session_extract/README.md:306`, asserted emitted at `tests/test_session_extract_usage_report.py:1729`.
- The closed enum at `src/nyxloom/schemas/session-family-usage-v1.schema.json:48-64` **does not contain it**.
- `README.md:323` states "The schema closes the issue-code, disposition, session-role, compaction-status, and context-point-kind enums for consumers". For this code that statement is false.

Impact: a consumer that validates `extract-usage --json` with the shipped schema (the documented contract — `CONSUMERS.md:1126-1129` points adopters at it) **rejects a legitimate report**: a symlink loop / unresolvable path in a Claude project store or `--runs-dir` produces exactly this issue. It is the same shape as the estate's "a check's message states a stronger conclusion than its comparison" class, in the consumer-facing direction.

Why no test catches it: the schema test (`tests/test_session_extract_usage_report.py:190-217`) validates a report whose `family.issues` is `[]` and only negative-tests a synthetic unknown code; the path-resolution test (`:1700-1729`) asserts the code but never runs the validator. So the gate stays green while the drift is live.

Smallest adequate fix: add `"path_resolution_failed"` to the enum, and make the drift unable to recur — either validate the `:1729` report with the same validator, or add a both-directions check (every emitted literal ∈ enum; every enum value reachable) so a future issue code cannot ship outside its own schema.

### F2 — **LOW** (documentation accuracy; new in this fix round): the rewritten `null` clause is false for two block fields

`CHANGES.md:25-28` now reads:

> `report-sheet --json` block fields **`first_response_*` fields** are `null` when no counted first response exists or its dimension is unknown; `sum_*` fields are `null` when there are no counted trailing rows or any counted trailing row has an unknown dimension.

three problems, all verifiable in `stats.py`:
1. duplicated "fields … fields" (`:25-26`);
2. `first_response_*` overreaches: `first_response_timestamp` is `str` and is `""`, never `null` (`stats.py:272`, set at `:1146`);
3. `sum_*` overreaches for `sum_cost_usd`: it is `_block_cost(current)` — computed over **all counted block rows**, not trailing ones, and unconditionally `None` for any block containing a Pi row (`stats.py:283,1108-1122,1225`). So a non-Pi block with a known trigger/first-response cost and zero trailing rows reports **non-null**, and a Pi block with counted trailing rows and known Pi cost reports **null** — both the opposite of the sentence.

Impact: `CHANGES.md` is the one place an adopter reads the JSON compatibility fact; a consumer coding `if sum_cost_usd is None: block was empty` gets a wrong answer. Fix: name the four trailing token sums explicitly, and state `sum_cost_usd`'s own rule (block-wide; always `null` for Pi because its currency is unverified — the code comment at `:283` already says this).

Related, same sentence: "after all previously existing fields **in every report kind**" (`CHANGES.md:31-33`) — "report kind" should be "source kind"/"session kind"; CSV exists for one format only. Cosmetic but it is the compatibility sentence, so it should be exact.

### F3 — **LOW** (doc inconsistency left behind by R25‑NIT1): the option matrix still calls `extract-report` rows per-call

`docs/CLI-REFERENCE.md:871`: "Output shape (default report-sheet): compact operator overview, **readable per-call rows, or CSV per-call data** for spreadsheet/import use." The command emits one row per **rendered event** (several rows can share one API call; a tool-only call can yield none) — the corrected wording at `CLI-REFERENCE.md:64`, `cli.py:1672-1674`, `cli_registry.py:1433` and `README.md:118`. R25‑NIT1 removed the literal "per API call" but the same claim survives in the generated option matrix, which is the table an adopter reads for placement/effect. One two-word edit ("per rendered event") closes it. NIT‑class: it does not contradict a number, but it is the same sentence class as R25‑M1.

### F4 — **LOW** (process/provenance): R25‑L2 was silently dropped, and the reviewed tree has no passing gate

- `reports/nyxloom-NL70-followup-LOG-2026-12-12.md:5-19` records R25‑M1, the test-only commit, the failed R0, the fixes and the controller-branch work — and says nothing about **R25‑L2**, which asked whether the review base (`7c5ffdfb5`, which per the diff has **no** target-level `age_window_days`) could ever have been green at `tests/test_versions_image_pins.py:81,133-138`, since those oracles are unchanged by the delta. It remains open and is neither resolved nor carried into the release record. **What settles it:** a gate/R0 verdict bound to `7c5ffdfb5`, or `git log -S 'age_window_days' -- nyxloom/cmru.toml` plus the introduction commit of the oracle file. I cannot run either.
- The LOG itself says the gate was run only on the **red-first** commit `02d26102b` ("It failed R0 at the new CSV header contract, as expected") and that the fix is uncommitted. `status.txt` confirms the fix and `reports/nyxloom-NL70-pi-r25-…md` and the LOG are **untracked**. So the exact tree under review is bound to no passing gate receipt, and HEAD is a known-red commit. This is a release/merge prerequisite, not a code defect: commit the fix and gate the committed head.
- The LOG's paragraph on the controller branch ("ephemeral reviews could resume or auto-continue … wrapper oracles … suite pending") describes work not present in this worktree's diff; a series log that mixes two branches' work cannot be verified from this delta. Unknown: whether that controller work is committed elsewhere.

### F5 — **NIT**: CSV boolean cells are `True`/`False`, and that spelling is undocumented

`stats.py:1409` writes the Python bools directly, so the CSV cells are `True`/`False` (the new oracle pins `["False","False"]`, `test_cli_extract.py:709,733`). The docs call them "boolean columns"/"booleans" without stating the cell spelling (`README.md:154-160`, `CLI-REFERENCE.md:64`, `CHANGES.md:31-33`). Given that M1 was about out-of-repo positional/text readers, one clause ("cells are `True`/`False`") removes the remaining guess.

### F6 — **NIT**: the output vocabulary advertises `reasonix`/`codex-exec`, but no adopter doc says what `extract-usage` does with a Reasonix primary

`session-family-usage-v1.schema.json:28-40` allows `client`/`source_format` `reasonix` (and `codex-exec`). A Reasonix family resolves (`locate.py:754-784` uses `detect`; Reasonix is an adapter) and then `iter_usage_records` raises `ValueError: unsupported usage source format: 'reasonix'` (`usage_records.py:750`), producing a session row with unknown totals plus `unsupported_session_source` (`usage_report.py:600-607`). That behaviour is honest and covered by the schema, but `docs/CONSUMERS.md:1085-1095` lists only Claude/Pi/Codex/codex-exec as supported sources and says nothing about the Reasonix primary. One sentence closes the "every closed-vocabulary value a consumer can see is documented" gap.

---

## Beyond the questions

- **The fix's shape is right, but the header and the row are still two independent constructions.** `stats.py:1371-1410` now expresses one ordering three times (header list, `values` list, then `+ profile_values + usage_values`) plus an early `values` list that mirrors the header. The test is the only thing keeping them in step. A single ordered `(name, value_of_row)` spec per report kind would make header/row drift structurally impossible and would make a future appended column a one-line change. I would not spend a wave on it; I would do it the next time this function is touched.
- **The stronger alternative R25 offered still holds:** `usage_duplicate`/`usage_unowned` are mutually exclusive by construction and consulted at ~16 sites (`stats.py:677,728-729,1098-1125,1159,1196-1204,1218-1219,1383,1409,1435`). One `usage_state: Literal["owned","duplicate","unowned"]` with a `counted` property would delete `usage_is_unattributed` and make the CSV **one** column, halving the compatibility surface that produced M1 in the first place. The chosen fix (move to the true end) is the cheaper correct one and I would land it as is; the collapse belongs with NL‑93/NL‑94 in a later wave, not here.
- **A new reader introduced an index-alignment hazard, disclosed but underrated.** `usage_records.iter_usage_records` decodes with `errors="replace"` (`:235-249`), while the Claude adapter's `_load_records` decodes with `errors="ignore"` (`adapters/claude_code.py:776-782`). A corrupt byte that makes `_load_records` accept a line but the shared reader skip it shifts `filtered_position` for **every subsequent record**, so `source_seq`/`marker`-derived tool attribution and uuid-less markers after that point land on the wrong rows. Before this delta `_claude_code_raw_scan` used `errors="ignore"` and matched the adapter. NL‑92 records the difference, but at severity "low"; the consequence (silent misattribution of tool names to other rows, not just a missing count) reads closer to medium. Minimum ask: a corrupt-byte fixture asserting that `tool_names_by_source_seq` keys still line up with `Event.seq`, or align both readers to one policy.
- **`cli_registry.py:37` now imports `session_extract.usage_report` at module import** to read `DEFAULT_USAGE_REPORT_EVERY`, while the kit's convention in this module is lazy handler imports (`cli.py`'s module docstring). Not a bug (the module's top-level imports are light), but it puts report code on the `--help` path and makes the default's single source (`usage_report.py:29`) reachable from two import roots.
- **Privacy re-verified as claimed.** The new usage surface retains only scalars, safe IDs, timestamps and counts; issue `path`/`detail` carry paths, counts and `type(exc).__name__` (`usage_report.py:471-486,510-524,560-585`). `extract-usage` prints `source_path` and thread IDs, and `CONSUMERS.md:1087-1090` discloses exactly that; `CLI-REFERENCE.md:65`'s "content-free" is about transcript content and holds. The new CSV columns are booleans.
- **`--runs-dir` invents no default** (`None` → resolve only linked paths) and the empty value is refused (`cli_registry.py:70-75`, test at `usage_report` suite `:376-385`), which matches the estate's config rule. `--every 25` is a documented CLI default (`CLI-REFERENCE.md:421`, `usage_report.py:29`), not a hidden fallback.

---

## Unknowns

1. **Whether the reviewed (uncommitted) tree passes its registered gate.** No receipt exists for it; the LOG reports only the deliberate R0 failure at `02d26102b`. Everything I can read says the new oracle and the new code agree, and that every added `stats.py` line is unconditionally executed by any CSV render (no new branch), which is what the narrow lane's 100 % changed-line/branch floor needs — but that is inference, not a verdict. **What settles it:** a `tester-unified`/`session-extract` verdict bound to the committed fix head.
2. **Whether `02d26102b` is truly test-only** (the LOG's claim) — the per-commit file list is not in the rendered material.
3. **R25‑L2's base-greenness question** (above) — needs a base-bound verdict or `git log -S`.

---

## Verdict

**ACCEPT WITH FIXES — the R25 follow‑ups the delta claims are closed are genuinely closed, and no finding blocks the registered gate on the reviewed tree; one MEDIUM contract defect must be fixed before release.**

Evidence for the accept: M1 is fixed at the source, pinned by a full-header equality oracle for both Claude and Pi, and stated truthfully in the three documents that state it; L1 names the literal-key oracle that actually exists; R25's NITs 1, 2, 4, 5 are closed. The design decision taken (append after every pre-existing column) is the cheaper and strictly safer of the two R25 offered, and it is the one that keeps the docs true as written.

Before the tree leaves the series, in this order:
1. **F1 (MEDIUM)** — add `path_resolution_failed` to the schema enum and make the emitter/enum coupling testable in both directions; this is a one-line schema fix plus one assertion, and right now the tool's own JSON can fail the tool's own published schema.
2. **F2 (LOW)** — correct the `CHANGES.md` null clause (drop `first_response_timestamp` from the blanket, state `sum_cost_usd`'s block-wide/Pi rule) and the duplicated "fields", plus the "in every report kind" noun.
3. **F4 (LOW/process)** — commit the fix, run the registered gate on that commit, record the receipt; carry R25‑L2 into the release record or settle it with a base-bound verdict; commit the R25 report and the follow-up LOG.
4. **F3, F5, F6 (NIT)** — the per-call wording in the option matrix, the `True`/`False` cell spelling, and the Reasonix/codex-exec sentence in the adopter docs.

The residual design recommendation (one `usage_state` column, and a single ordered header/row spec) is worth filing rather than doing inside this already-long series.
