# Independent review — Nyxloom harness series (`7a126a580f` → `8aefd1e604`)

**Revision binding.** Base `7a126a580fabadd1569853f9526e09687cd665bb` (from `base.txt`, `base_source=explicit`); head `8aefd1e604ad7b0c1004e15702a55e57edc73865` (17 commits, `commits.txt`). `status.txt` and `uncommitted.diff` are both empty, so the reviewed tree is the bound head with nothing uncommitted.

**Gate evidence (verified, not taken on trust).** `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261209T164117-v1001.verdict-1.json`: `outcome: PASS`, `commit: 8aefd1e604ad…` (exactly the reviewed head), `lane: tester-unified`, `exit_code: 0`, R0 `PASS` and R1 `PASS` with `fail_under 100.0`, `mode changed_lines`, `1662/1662` executable lines and `472/472` branches, no missing/unclassified lines or branches. Note that this is a plain `pytest tests -n auto` run whose declared argv includes no ripgrep install, so the gate cannot exercise the `rg` paths the series added (see Unverified).

---

## Findings

**No blocking defect found.** Everything below is non-blocking, in descending order of what a future reader would trip on.

**M1 — minor (internal doc, false about the shipped behaviour). `harness_search.py:2499-2500` and `:2504-2507`.**
`search_sessions`'s own docstring still states the *previous* contract: "``fast`` opts into raw ripgrep token matching for ASCII Codex/Claude queries; it skips transcript JSON parsing" — the shipped `--fast` decodes and tokenizes every candidate record and JSON-parses candidates inspected for the self-filter (`harness_search.py:1243-1350`), exactly as the five adopter-facing documents now say. The same docstring also states the current-session rule as "the newest transcript modified in the previous five minutes that contains this search command is treated as current", omitting the ambiguity rule the code now implements (`:2642-2657`: one → exclude, several → exclude none and report). Failure mechanism: a reader (or a future agent) programming against the API contract implements the abandoned model. Consequence: stale contract at the exact head where six sibling documents were corrected. Narrowest fix: replace those five lines with the same two sentences used in `README.md:165-174`, and add the ambiguity clause.

**M2 — minor (adopter-facing message claims more than the code compared). `sessions.py:114-133` (fallback) with `:151-155` (message).**
The F8 half that was fixed is real: a supplied directory that holds `.jsonl` candidates but no valid Pi header now raises "no valid Pi session files found under …" instead of falling through (`sessions.py:117-125`, pinned by `test_pi_directory_with_jsonl_candidates_does_not_fall_back_to_project_roots`). The residual: a supplied directory with **no** `.jsonl` at all — including an *empty Pi store root* — still falls through to recorded-cwd matching, and when that finds nothing it reports `no Pi sessions for project directory <path>; searched ~/.pi/…`. The path was never examined as a project directory; the search that ran was a different one. Consequence is a misleading diagnosis only (no false result in practice — a session whose recorded cwd equals an empty store root is near-impossible), so not blocking. Narrowest fix: only fall through when the directory is not one of `_pi_sessions_roots()`, and emit a second message for that case.

**M3 — minor (test-seam default disables a real guard). `cli.py:2052`.**
`if not searched_clients and (skipped_stores or searched_clients is not None):` — for a real `SearchResults`, `searched_clients` defaults to `()`, so `searched_clients is not None` is always true and the `skipped_stores` disjunct is dead. For any other return (the test seam returns a plain `list`, e.g. `test_cmd_search_without_a_progress_renderer_keeps_search_options`), `getattr(..., None)` yields `None` and the "nothing was searchable → exit 1" guard is silently skipped. This is the estate's "absence for emptiness" shape in miniature, and it is new in this series. Production is unaffected today because there is exactly one producer. Narrowest fix: read the attributes off `SearchResults` (or default to `()`), and drop the unreachable disjunct.

**M4 — minor (evidence/traceability). `nyxloom-trove/reports/nyxloom-harness-followup-2026-12-09-LOG.md:52-53`.**
The work log still says "Pending: final `tester-unified` verdict, independent review, merge commit, and post-merge verification", and its gate record stops at the *first* implementation gate (`234d9ca6`). Ten of the seventeen commits under review — including both review-fix rounds and the head itself — have no entry, and no in-repo line cites the passing receipt for `8aefd1e60`. A later reader cannot tell from the record that this head was gated. This is F10, unchanged.

**M5 — minor (documentation hygiene). `docs/CONSUMERS.md:549-551` and `:564-566`.**
The sentence "Only `CLAUDE_CODE_SESSION_ID` is confirmed by the controller integration; … still need validation (NL-88 / NL-86)" appears twice, nearly verbatim, inside one paragraph — two edits in the same series landed the same disclosure. One of the two should go; the paragraph is also long enough that the duplication is visible at normal reading width.

**M6 — minor (record hygiene / unexplained collateral edit). `nyxloom-trove/backlog/NL-84-….md`.**
An entry unrelated to this work was rewritten by the backlog writer: quoted scalars became bare, the title was folded, and `type: "enhancement"` became `type: feature`. The type change is *forced* (the schema enum is `["feature","bugfix"]`, `schemas/backlog-entry.schema.json:41-45`), so this is normalization rather than a wrong decision — but it is an unrequested semantic edit to someone else's open entry with no note, and the series' log does not mention it. Either revert NL-84 from this series or record the normalization so its owner is not surprised.

**M7 — minor (observations, no fix claimed).** 
(a) `_RIPGREP_MAX_WORKERS = 4` (`harness_search.py:60`) is a fixed worker ceiling chosen in code; the count is derived from `os.process_cpu_count()` but never from host pressure, so on a contended host the search still starts four interpreters. Acceptable for a CLI, worth a sentence in DESIGN-GUIDE next to the existing pool paragraph (`DESIGN-GUIDE.md:704-713`), which also does not mention the `spawn` start method the code now requires.
(b) The live multi-process path is unreachable from any gate: `_search_process_worker_count()` returns `1` unless `__main__` is the guarded console script (`:1423-1447`), which never holds under pytest, so `ProcessPoolExecutor` is exercised only through `RecordingExecutor` fakes. The picklability and the `runpy` re-import of `__main__` under `spawn` are reasoned and unit-pinned, but not run.

---

## Prior-finding disposition

| Prior | Status | Reason (verified at `8aefd1e604`) |
|---|---|---|
| **D1** stale "can hide a neighboring session"/`--include-current` wording | **RESOLVED** | `DESIGN-GUIDE.md:758-766`, `USAGE.md:265-268`, `README.md:170-174`, `CONSUMERS.md:551-558`, `CLI-REFERENCE.md:342-343` all state "only when exactly one recent transcript …; several → none excluded and the ambiguity is reported". Code: `harness_search.py:2642-2657`, `cli.py:2043-2048`; pinned by `test_search_cli_reports_ambiguous_current_session_fallback`. |
| **D2** summary line claimed to state NL-48 | **RESOLVED** | `DESIGN-GUIDE.md:772-773` now says roll-up "remains tracked by NL-48 and is not included in the summary line"; NL-80 `closed_reason` matches; `test_search_cli_routes_…` asserts `"NL-48" not in output`. |
| **D3** "the 2,000-record cap bounds scan work" in six places | **RESOLVED** | Every place now says the cap limits *ranking contribution* and stores are still scanned: `README.md:163-166`, `USAGE.md:253-255`, `CONSUMERS.md:536-539`, `CLI-REFERENCE.md:342`, `DESIGN-GUIDE.md:747-750`, `CHANGES.md:66-67`, `decisions.md` D-024 implementation note. |
| **F3** vanish-during-read became a client-level failure | **RESOLVED** | Policy moved to the caller: `_documents` catches `FileNotFoundError` for the activity read (`:2438-2439`) and the whole fallback read (`:2459-2460`). Readers still re-raise deliberately (`:1087-1088`, `:1925-1926`, `:2007-2008`), which is now a stated contract. Read-pass races are tested in both branches (`test_documents_skips_only_transcript_that_disappears_during_fallback_read`, `…_during_activity_read`). |
| **F4** Pi follow counts skips nobody renders; priming inflated them | **OPEN (priming half fixed)** | `pi.prime_stream_state` (`pi.py:748-768`) now parses into a throwaway `PiStreamState` and transfers only `calls`, so no double count. But live records still accumulate into `PiStreamState.report` (`follow.py:388`, `402-403`, `467-468`) and nothing renders it; the only disclosure is the `message_events` docstring (`pi.py:633-643`), not CLI-REFERENCE/CONSUMERS. |
| **F6** BM25 length/tf units mixed across clients | **RESOLVED** | OpenCode now counts one record per *message* key with all its parts in one payload (`:2069-2140`), and `record_counts` counts messages; unit stated in `DESIGN-GUIDE.md:751-753` and `CONSUMERS.md:536-538`. Pinned by `test_opencode_counts_messages_once…`, `…distinct_records…`. |
| **F7** `--fast` described as "raw ripgrep tokens" | **RESOLVED except M1** | `CLI-REFERENCE.md:346,662`, `cli_registry.py:1224,1226`, `USAGE.md:271-274`, `README.md:177-183`, `decisions.md` D-021 all corrected; only the `search_sessions` docstring (`:2499-2500`) is stale (M1). |
| **F8** Pi store vs project-dir message | **PARTIAL** | Invalid-`.jsonl` directory no longer falls through (`sessions.py:117-125`, test pinned). Empty directory / empty store root still falls through and is mislabelled (M2). |
| **F9** dead `_entry_mode` | **RESOLVED** | Removed; `_entry_mode_if_present` (`locate.py:335-352`) has production callers in every scanner plus `sessions.py`. |
| **F10** work log lacks the final verdict | **OPEN** | `…LOG.md:52-53` unchanged; no entry for the follow-up rounds or the head's receipt (M4). |
| **F11** `_list_pi_directory` aborted when a directory vanished between stat and scan | **RESOLVED** | `_scan_directory(directory, missing_ok=True)` (`sessions.py:212`), directory-stat `FileNotFoundError` → `continue` (`:190-196`); replaced the old `missing_ok=False` inconsistency. |
| **F12** prime re-reads and fully re-parses the prefix | **OPEN (by design)** | Unchanged and now documented as a startup-only read (`pi.py:751`); still pays a full parse (events discarded) on a large prefix. |
| **F13** `extract-report --json` forks shape by format | **OPEN / DEFERRED** | Still array for Claude/Codex/OpenCode, `{"blocks", "pi_call_ledger"}` for Pi (`cli.py:1525-1535`, pinned by a test). Now documented in `CLI-REFERENCE.md:64`; decision deliberately not taken. |
| **F14** no-store exit 1 names no roots | **OPEN** | `cli.py:2038-2054` still prints `searched stores: none; skipped stores: none` plus one error line; the roots examined are not named. Cosmetic, but the skipped path does name reasons. |
| **F15** self-call filter applies in *every* session | **RESOLVED as disclosure** | Behaviour unchanged by intent; now stated plainly in `README.md:172-174`, `CONSUMERS.md:553-556`, `DESIGN-GUIDE.md:767-769`, `USAGE.md:260-264`, `CLI-REFERENCE.md:344`. |
| **F16** false pyproject dependency rationale | **RESOLVED** | `pyproject.toml:15-18` now names `cli_extended.parser.UsageError` and `cli_extended.review.check_cli_surface`. |
| **Design 1** drop the mtime heuristic | **NOT ADOPTED — DEFERRED** | Decision recorded as `decisions.md` D-024 with the residual false-negative documented in five places; the ambiguity branch replaces a silent guess. Defensible as a decision, not as an oversight. |
| **Design 2** make the pool safe by construction | **RESOLVED, different route** | `mp_context=multiprocessing.get_context("spawn")` (`:1681-1684`) plus the count scan on the calling thread; `test_ripgrep_…` pins `executor_creations == [(2, "spawn")]` and `test_documents_runs_process_pool_capable_count_scan_on_calling_thread` pins thread placement. Spawn is stronger than sequencing the passes. |
| **Design 3** second full read on `rg`-less hosts | **OPEN** | `_ripgrep_record_counts`'s fallback (`:2158-2165`) still counts lines separately from `_filtered_jsonl_counts`/`_jsonl_content`. Pure cost on the path the gate host uses. |
| **Design 4** three repeated assembly blocks in `_documents` | **OPEN** | `:2404-2475` still repeats the field set per client branch. |
| **Design 5** share one walked-entries helper | **PARTIAL** | Policies now agree; `_list_pi_directory` still keeps its own pending stack. |
| **Design 6** name the OpenCode extra pass / why `--fast` refuses it | **PARTIAL** | `DESIGN-GUIDE.md:713` names the raw candidate check; `:718-720` still refuses OpenCode without stating that this two-pass design is the reason. |

---

## Design critique

The central choices are right, and two of them are better than what I recommended last round.

**Current-session exclusion (D-024) is the weakest design in the series, and it is now correctly bounded by a decision rather than a silent heuristic.** The rule "exclude only when exactly one recent transcript contains this invocation" is deterministic, reports its own gap, and prefers a false positive over a false negative — which is the right direction for this estate. What remains is the *architecture*: an exported ID is authoritative, a filesystem mtime is a guess, and the guess is still file-level for two clients and unavailable for a third. The discourage-the-guess design would be: identify from `CLAUDE_CODE_SESSION_ID` only (already verified), print one honest line when it is absent ("current session: not identified; export CLAUDE_CODE_SESSION_ID or pass --include-current"), and delete `_current_session_heuristic_seconds`, `modified_epoch`, `track_modified_epoch`, the per-file `stat` in `_documents`, the ambiguity counter and clause, two tests and four documentation paragraphs. That removes a false-negative class the decision itself records, at the cost of self-matches when no ID is exported — visible, harmless, and not what NL-80 was about. Since the series already wrote the honest decision and NL-86/NL-88 for the gaps, I would not block on this; I would file it as the next step rather than a defect.

**Process-pool safety is now correct by construction.** `spawn` plus "count candidates on the calling thread" removes the fork-with-a-live-worker hazard without giving up the concurrency the log measured (29 s → 24 s). The `__main__` guard that keeps the parallel path away from embedded callers (`_search_process_worker_count`) is the right idea — a worker starting up re-imports the caller's module — and it is the reason the pool cannot be exercised in the gate; that tradeoff is stated in DESIGN-GUIDE and should stay.

**The vanish policy is now consistent and singular.** One rule ("a candidate that no longer exists is not a candidate; any other inspection failure is indeterminate") is applied in `locate`, `sessions`, and `harness_search`, with the readers raising and the caller deciding. That is the correct split and it is what made F3, F9, F11 disappear together.

**Two simpler things remain on the table, both cheap and both cost-only:** returning the line total already computed by `_filtered_jsonl_counts`/`_jsonl_content` would delete one complete pass on `rg`-less hosts; and collapsing the three `_documents` assembly branches into one helper is where a future edit will otherwise update two of three.

**The documentation governance worked this round.** `docs/HARNESS-CLI-SPEC.md`, `harness-cli-surface.json` and `harness-cli-review.toml` are now validated by `check_cli_surface` for *both* executables in the gate (`tests/cli_surface/test_review_cases.py:80-93`), so a surface/catalog/spec drift fails a run instead of being remembered. That is the "make it a test" rule actually satisfied.

---

## Unverified (and what would settle each)

- **Live ripgrep argv, still the prior `U2`.** `_ripgrep_record_counts` sends `--count --regexp ^ --null --with-filename` and parses `path\0count\n`; `--fast` relies on one whole record per emitted line. The gate runs plain pytest with no `rg`, so `test_ripgrep_*` against fake `Process` objects is the only check. Settle with one live run on an `rg`-host printing `Counting <client> transcript records (N files)` with a non-zero `record_count`, or a line in `…LOG.md` naming the `rg` binary and version used for the 24 s measurement. The failure mode if the frame were `path:count` is a loud `SearchError`, not a silent wrong count.
- **The real multi-process pool under `spawn`** (`rg` present, `__main__` the installed console script, >512 candidates): no gate reaches it (M7b). Settle with one live `--progress quiet` run of a large Claude query on an `rg` host and a `Counting … with 4 workers` progress line, or by asserting the worker count on a spawned child.
- **Real OpenCode row/tool-call shape and the `OPENCODE_SESSION_ID` contract** — unchanged, owned by NL-86, and now disclosed as fixture-only in two documents.
- **`CODEX_SESSION_ID` / `CODEX_THREAD_ID`** — unchanged, now tracked by NL-88 with the verified/unverified split named in four documents.

---

## Verdict

**VERDICT: APPROVED**

All three prior blocking documentation findings (D1, D2, D3) and every prior code finding except the follow-report and empty-directory residuals are genuinely fixed at `8aefd1e604`, with behavioural tests that fail for the old behaviour (the vanished-read paths, OpenCode's one-record-per-message unit and row-order independence, the `spawn` pool, the Pi traversal races, the ambiguity clause). The gate receipt is exactly this head and shows R0/R1 PASS at 100% changed-line and branch coverage. What remains is non-blocking: one internal docstring that still describes the predated `--fast`/current-session contract (M1), a misleading empty-directory message (M2), a dead disjunct plus a test-seam default that can mask "nothing was searchable" (M3), a stale work log (M4), a duplicated disclosure sentence (M5), an unexplained normalization of NL-84 (M6), and cost/robustness notes (M7). M1-M6 are each a one-line-to-one-paragraph fix and should land with the merge, not after it.
