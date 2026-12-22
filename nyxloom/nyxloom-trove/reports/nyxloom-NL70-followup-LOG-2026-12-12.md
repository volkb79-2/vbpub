# NL-70 series follow-up log

## 2026-12-12 — review follow-ups

- Resumed the NL-70 session-family usage-report series at `af672a63e` after Pi
  Open Design review R25 on GitHub2.
- R25's medium finding was CSV compatibility: `usage_duplicate` and
  `usage_unowned` shifted profile columns. Added a test-only commit
  `02d26102b` with full Claude/Pi CSV header contracts and a boundary-only JSON
  `null` oracle.
- Ran the registered `tester-unified` gate on that test-only commit against
  base `7c5ffdfb`. It failed R0 at the new CSV header contract, as expected for
  the red-first step.
- Implemented the CSV ordering and documentation corrections, named the CMRU
  test oracle in its comment, and corrected the `assay.toml` lane description.
- Pi Open Design GitHub2 review R26 found a published-schema enum omission for
  `path_resolution_failed`, inaccurate null-field wording, a stale per-call
  description in the CLI option matrix, undocumented CSV bool spelling, and
  undocumented Reasonix usage behavior. These are corrected in this tree.
- R26 was launched without its supported `--base` argument and therefore
  rendered from fallback base `1ca9709955555b6a76ba994c51a65ead105d61c6`,
  including unrelated history. Its actionable findings are recorded as
  preliminary; R27 will use explicit base `7c5ffdfb5c55e2f7b824bfdd6c10dad59ba7fcc4`.
- R25-L2 is settled by the registered historical verdict: run
  `rgw-tester-unified-20261212T221813-v1001` evaluated commit
  `7c5ffdfb5c55e2f7b824bfdd6c10dad59ba7fcc4` against base
  `b87b7f8fa96c79c3fbcc0f69c5f6c0944653a108` and failed R0 at
  `test_mdt_base_opts_out_of_the_age_window_at_target_level`. The target-level
  pin is absent at that review base, so the unchanged oracle demonstrates that
  the base was not green; this is pre-existing provenance, not a regression in
  the NL-70 delta. Evidence: log
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261212T221813-v1001.log`;
  verdict
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261212T221813-v1001.verdict-1.json`.
- The Claude adapter now uses the same shared JSONL reader as the session usage
  projection. Added behavioral oracles cover corrupt UTF-8 bytes that would
  shift source indexes and valid non-object JSON rows.
- R26's nonblocking design notes were considered: one ordered header/row
  specification could prevent CSV drift, and a single usage-state value could
  reduce future CSV surface. The exact-header oracle already guards the current
  shape; collapsing the two public booleans changes the CSV contract and fits
  with the adjacent tool-usage follow-up work, so it remains a separate design
  change rather than being folded into NL-70.
- The bounded schema scope amendment is recorded in NL-70: only
  `src/nyxloom/schemas/session-family-usage-v1.schema.json` is added to scope,
  because the current emitter's `path_resolution_failed` issue must validate
  against the published report schema. The test validates that emitted report.

## 2026-12-13 — R27 gate evidence

- R27 ran the registered `tester-unified` gate as
  `rgw-tester-unified-20261213T025938-v1001` on host `v1001`, at commit
  `47175598f2db0869a846ced201a209f688ab9cbb` against base
  `7c5ffdfb5c55e2f7b824bfdd6c10dad59ba7fcc4`.
- The collected lane log records R0 `FAIL` / `COMMAND_FAILED` (exit 1) and
  names `test_extract_report_csv_appends_usage_columns_after_existing_columns`
  as the first failing test. Remote-gate classified the run `INCONCLUSIVE-OOM`
  because the gate slice reported `slice_oom_kill_delta=3`.
- Limit: because the run is classified `INCONCLUSIVE-OOM`, it is not usable
  evidence that the new R27 assertions pass or fail. Only that earlier first
  R0 failure is identified in the run summary; this run does not establish the
  outcome of the remaining new assertions. Evidence: log
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261213T025938-v1001.log`;
  verdict
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261213T025938-v1001.verdict-1.json`.

## 2026-12-13 — cumulative token polish

- Applied the low-risk notes from the bound Pi review of the cumulative-token
  follow-up (`2fbd1a62`, candidate head `5c63879e`; no blockers): corrected the
  cumulative-render property in the direct test's docstring, documented the
  shared no-records guard's precedence over a supplied total, stated both
  source-field arms in `_token_text`'s docstring, labelled the contradictory
  test dimensions as deliberate renderer-source-of-truth fixtures, and added a
  Hypothesis property test for the complete cumulative contract while keeping
  the direct examples.
- Reworded the legend's snapshot placeholder from `K snapshots observed` to
  `K snapshot(s) observed` in the renderer and the three documents that quote
  the sentence, so the legend does not imply every observed count is plural.
- Considered the review's enum/state-dispatch suggestion: one internal
  `CellState` enum (`NO_RECORDS` / `ALL_MISSING` / `PARTIAL` / `LATEST_OMITTED` /
  `NOT_REPORTED`) driving every count-like cell and generating the legend from
  the same states. It could make the token-state/legend coupling structural with
  unchanged strings; it is not a public-shape or output-text change. It is a
  wider cross-cell refactor, so it is deferred to separate scope. The current
  single formatter and existing output are unchanged.

## 2026-12-13 — series-final follow-ups

- Filed the deferred `CellState` refactor as NL-95, marked NL-70 fixed, and
  extracted the two usage-report legend lines into `TOKEN_LEGEND`/`OTHER_LEGEND`
  with a doc-sync assertion for the shared latest-snapshot omission marker.
  The renderer output, JSON, and schema are unchanged.

## Pending

- Resolve the route-trailer audit before adding integration commits. From base
  `7c5ffdfb5c55e2f7b824bfdd6c10dad59ba7fcc4`, the Nyxloom branch has 55 commits:
  2 with an exact recognized trailer, 3 with malformed trailers, and 50 with
  none. The controller branch has four commits and none has a trailer. The
  visible Nyxloom route files identify review runs but do not map the missing
  implementation trailers to exact caller-selected routes, so no attribution
  is inferred here. New commits still need an explicit implementation route;
  the legacy history needs an operator decision before merge.
- Run the registered Nyxloom gate on the committed series head.
- Run the final read-only Pi Open Design GitHub2 review on the exact delta from
  `7c5ffdfb5c55e2f7b824bfdd6c10dad59ba7fcc4`.
- Run the final read-only Codex2 GPT-6-Sol medium series review, bound to the
  exact integrated head.
- Record gate receipts, review follow-ups, and final commit identifiers here.

## 2026-12-13 — resumed integration close-out

- The operator selected the DeepSeek/OpenCode route for this resumed NL-70
  work, with the GitHub2 Open Design account. This route selection applies to
  the resumed work; it does not retroactively attribute the earlier 55-commit
  history whose per-invocation route records are incomplete. No missing route
  trailers were backfilled by inference.
- Synced the integration worktree with primary `main` through `97d579c`. The
  intervening main commits add only hostobs records and the controller backlog;
  they add no Nyxloom paths.
- The final code head for this continuation is `fff0c4d26288f7279a45e7f9126ea20fe4b147f8`.
  The registered `tester-unified` lane passed on v1001 as
  `rgw-20261213T093039-p2305376-tester-unified-v1001`, with explicit
  comparison base `d63912244c3fcf2faacf555c40285c1ab1e1ed95` because this lane
  declares `base_source = "request"`. The receipt binds `run-gate.commit` to
  the exact code head; R0 PASS, R1 PASS, 2597/2597 covered executable lines,
  510/510 branches, 100.0%, exit 0, OOM delta 0. Evidence:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T093039-p2305376-tester-unified-v1001.log` and
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T093039-p2305376-tester-unified-v1001.verdict-1.json`.
- The first dispatch of the same code head omitted the required request base and
  correctly returned `NOT_RUN: no-base` (not a test failure or pass), with OOM
  delta 0. It was retried using the prior integration boundary above. Evidence:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T092655-p2292814-tester-unified-v1001.log`.
- Ran `python3 exec-nyxloom.py lint` at the candidate and at primary main. Both
  returned exit 1 with identical output: five pre-existing BLG2 filename errors
  in NL-37, NL-38, NL-53, NL-54, and NL-55, plus two L14 route-validation
  warnings for P111 and P112 because the host `routes.toml` is unavailable.
  The changed NL-70 and NL-95 entries produced no BLG diagnostics. Regenerated
  the backlog index with `python3 exec-nyxloom.py backlog index`; the follow-up
  `git diff --exit-code -- nyxloom-trove/backlog/INDEX.md` returned 0, proving
  the committed index is byte-equal to generator output. The repo-wide lint
  baseline is recorded, not represented as green.
- The latest Pi Open Design GitHub2 report is saved at
  `reports/nyxloom-NL70-pi-legend-constants-followup-2026-12-13-github2.md`
  and externally at
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/nyxloom-NL70-pi-legend-constants-followup-2026-12-13-github2.md`.
  It is bound to `ab4053b3e7…` → `bb1de0c4…` and verdicts PASS WITH NOTES,
  no blockers. Its implementation notes were applied through `fff0c4d`; its
  original binding remains the earlier reviewed head. The follow-up log is
  append-only so the earlier review state remains visible.
- This is integration verification, not a release: only `tester-unified`
  R0/R1 was run; R2/R3 and release approval are not claimed.

## Remaining

- Run the requested read-only Codex2 series review at the exact prepared head.
- If it has no blockers, merge locally to the still-current primary `main`
  without pushing, then remove only the two completed task worktrees while
  retaining their branches. Preserve unrelated worktrees.
- After records are committed, prove no judged code changed after the gated
  code head with `git diff --name-only fff0c4d26288f7279a45e7f9126ea20fe4b147f8..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools` and record its empty output.

## 2026-12-13 — Sol review fixes and final R0/R1 gate

- The Codex2 GPT-6-Sol medium review of `7499ed67574bc172b13ab4b0e1930d37723530f8`
  returned PASS WITH NOTES and four findings: absent usage counted as observed,
  contradictory Codex input/cache counts clamped to zero, distinct paths with
  one member identity treated as informational duplicates, and unescaped table
  cells. The review also found no new blocker in the previously documented
  relocated-log identity limitation.
- Implemented all four findings through OpenCode with the caller-selected
  GitHub2 route. Run `nyxloom-nl70-codex-findings-fix-20261213-github2`
  committed `76182d3b105e3901fe9d8a23692a4f92941fb604` with the four code and
  behavior-test changes. A first registered gate run exposed one missed line
  and two missed branch outcomes in the new paths; R0 passed, R1 correctly
  refused the uncovered changes. No tests were run in the cockpit.
- Added test-only coverage witnesses through OpenCode GitHub2 run
  `nyxloom-nl70-r1-coverage-witnesses-20261213-github2`, commit
  `d92578e121ab34f340d6cbb7aa925ecdafc341fa`. The witnesses cover the Pi
  `totalTokens`-only usage-map branch and repeated contradictory Codex records.
- The final remote `tester-unified` gate on v1001 passed at exact code head
  `d92578e121ab34f340d6cbb7aa925ecdafc341fa`, with request base
  `d63912244c3fcf2faacf555c40285c1ab1e1ed95`: R0 PASS, R1 PASS, 2671/2671
  executable lines, 528/528 branches, 100.0%, exit 0, OOM delta 0. Run ID:
  `rgw-20261213T102917-p2435361-tester-unified-v1001`; log and verdict are
  under `/workspaces/vbpub/artifacts/release-program-20261027/logs/`.
- Fresh `origin/main` remained `9f4aa2203e71c72a37074bbdec97a328e875070f`;
  local `main` is `b92002a6a842140495256a1941200d71117589b7`. Merged local main
  into the integration branch at `b7c6e71269ea86ffc1844b8f8ec82d8355ba47d4`.
  Main's intervening delta touched hostobs only. The verification
  `git diff --name-only d92578e121ab34f340d6cbb7aa925ecdafc341fa..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`
  is empty.
- The final Codex2 Sol medium re-review, local feature merge, and cleanup of
  only the two NL-70 worktrees remain pending. No push or release was made.

## 2026-12-13 — final Sol review follow-up and R0/R1 gate

- The Codex2 GPT-6-Sol medium final review bound to `f5ee45be8a82bc2bba1d7669c0cb6395fe278929` returned `FAIL` with four blocking findings: Codex contradictory fresh input still rendered as zero in `extract-report`; mixed usage-present and usage-absent assistant calls could publish a complete token total; completed Codex exec turns without usage disappeared; and distinct-path run identity collisions and filename-only relocations could leave coverage complete. Review evidence is retained in `/home/vscode/vbpub-release-program-20261027/codex/runs/nyxloom-nl70-codex2-series-final-20261213-medium-final.last.txt`.
- Implemented the four findings through OpenCode GitHub2 run `nyxloom-nl70-review-fixes-20261213-github2`, commit `eac22bdf07d86b2eab60d6d96168efc4eb995241`. This preserves `None` in Codex extract rows, accounts for missing token dimensions on calls/turns while keeping observed-usage counts separate, retains usage-less completed exec turns and thread totals, marks filename-only relocations partial, and marks same-identity distinct-path run collisions partial. Added behavioral tests and updated the session-extract README.
- The registered `tester-unified` gate on v1001 at `eac22bdf` returned R0 PASS and R1 FAIL `UNCOVERED_BRANCHES`: 2,705/2,705 executable lines and 527/528 branch outcomes. The only uncovered branch was the false outcome of the `accounted` conditional in `_Totals.add`; all reader call sites pass assistant-call rows or completed-turn deltas. The failed run is `rgw-20261213T113703-p2550498-tester-unified-v1001`; its log and verdict are under `/workspaces/vbpub/artifacts/release-program-20261027/logs/`.
- Removed that unreachable distinction through OpenCode GitHub2 run `nyxloom-nl70-coverage-arc-20261213-github2`, commit `1c90ea5b2e1edf5c887cf8b6ca05b5ed97a28bb2`. The method now accounts for every `kind == "call"` row that reaches it; non-call rows still return before token aggregation.
- The repeat registered `tester-unified` gate passed at exact code head `1c90ea5b2e1edf5c887cf8b6ca05b5ed97a28bb2`, with request base `d63912244c3fcf2faacf555c40285c1ab1e1ed95`: R0 PASS, R1 PASS, 2,702/2,702 executable lines, 526/526 branches, 100.0%, exit 0, OOM delta 0. Run ID: `rgw-20261213T114903-p2575714-tester-unified-v1001`; log `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T114903-p2575714-tester-unified-v1001.log`; verdict `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T114903-p2575714-tester-unified-v1001.verdict-1.json`.
- Updated the series report to bind R0/R1 to `1c90ea5b`. The exact-head Codex2 Sol-medium re-review, local merge to `main`, and cleanup of only the two NL-70 worktrees remain pending. No push or release was made.

## 2026-12-13 — final report findings and R0/R1 correction

- The first final-series review invocation inherited implementer mode from the
  controller environment, so it was not accepted as the requested read-only
  Codex2 review. Its report identified three concrete gaps: incoming partial
  duplicate issues could be downgraded to informational; an existing derived
  transcript could beat an explicitly configured same-basename run file; and
  source-derived text outside the session table could inject lines or sections.
  The invocation and report remain outside the repository; the official final
  series reviews are still pending.
- Implemented those findings through OpenCode GitHub2 run
  `nyxloom-nl70-codex2-review-fixes-20261213-github2`, commit
  `8b83f92d5b16f973d114fff03ac51d2a5c6f66cb`. The change preserves incoming
  issue disposition, uses the configured run-directory candidate for a
  family-linked matching basename (recording partial relocation when paths
  differ), escapes source-derived strings at the text-render boundary, and
  adds behavioral witnesses plus README guidance.
- The first registered `tester-unified` gate on v1001 at `8b83f92` returned R0
  FAIL on `test_session_table_escapes_pipes_and_line_breaks_in_ids_and_paths`:
  the old assertion expected one rendered line containing the hostile ID,
  while the now-required escaped heading and table row correctly produce two.
  R1 passed with 2,701/2,701 executable lines and 528/528 branches. Receipt:
  `rgw-20261213T123137-p2662018-tester-unified-v1001`; log and verdict are
  under `/workspaces/vbpub/artifacts/release-program-20261027/logs/`.
- Corrected only that test selection via OpenCode GitHub2 run
  `nyxloom-nl70-table-test-fix-20261213-github2`, commit
  `5477009d38e5dd0934c420d423493e2cd5ffac3f`. The test now independently
  asserts the escaped family heading, selects the session row by its escaped
  path, and retains the row-column, hostile-value, and plain-value assertions.
- The repeat registered `tester-unified` gate passed at exact code head
  `5477009d38e5dd0934c420d423493e2cd5ffac3f`, with request base
  `d63912244c3fcf2faacf555c40285c1ab1e1ed95`: R0 PASS, R1 PASS, 2,701/2,701
  executable lines, 528/528 branches, 100.0%, exit 0, OOM delta 0. Run ID:
  `rgw-20261213T123913-p2694213-tester-unified-v1001`; log
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T123913-p2694213-tester-unified-v1001.log`;
  verdict `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T123913-p2694213-tester-unified-v1001.verdict-1.json`.
- Primary `main` advanced to `8982d03e49d39c61398e8cc6d0fc35c2fd4eede3`
  after the integration branch's last sync at `b92002a6`. The intervening
  47-path delta contains no Nyxloom source, test, or tool files. The series
  report records this; merge remains pending until the final exact-series
  reviews complete. No push, release, or cockpit test was performed.
- Final Pi Open Design GitHub2 and Codex2 GPT-6-Sol medium series reviews,
  local merge, and cleanup of only the two NL-70 task worktrees remain pending.

## 2026-12-13 — final Pi review account unavailable

- Started the exact-series Pi review on the explicitly pinned
  `deepseek-pi-github2` route in run
  `nyxloom-NL70-pi-final-2026-12-13-github2`, bound to
  `7c5ffdfb5c55e2f7b824bfdd6c10dad59ba7fcc4` →
  `26eae358ad3d710489653f0285beefb73a9779db`. The review wrapper enforced
  review mode and verified that the worktree remained at the same clean head.
- The provider returned `insufficient_balance`; account GitHub2 is blocked
  until `2026-12-14T07:17:33Z`. The run marker is `EXIT=0
  OUTCOME=USAGE-LIMIT`, followed by `REVIEW-NOT-SETTLED`; the wrapper wrote no
  report. This is not a review verdict. No Volker fallback was used after the
  user's route correction.
- The earlier Pi review remains PASS WITH NOTES. The requested Codex2 Sol
  medium exact-series review continues on the fixed candidate; local merge and
  cleanup remain pending its result.

## 2026-12-13 — Sol medium series review findings

- The final Codex2 review ran on the exact candidate
  `9ebcedf4947cfb14317dafb4057b34bd084c8d73`, with the complete series range
  `7c5ffdfb5c55e2f7b824bfdd6c10dad59ba7fcc4` → candidate. The review material
  contained 43 Nyxloom files and 679,728 bytes, excluding the 12 older Pi R15–R26
  reports. The wrapper recorded route `sol`, effort `medium`,
  `EXIT=0 OUTCOME=CODE-EXIT`, `danger-full-access`, and `--ephemeral`; the worktree
  remained clean at the same head before and after.
- Verdict: FAIL, with two blockers and one documentation note. First, Claude
  assistant records without usage set `assistant_call=False`, so a missing
  message is omitted from call counts and its token dimensions. Second, the
  text renderer leaves C0/C1 terminal controls and Unicode line/paragraph
  separators unescaped. The non-blocking note is that `nyxloom/docs/DESIGN-GUIDE.md`
  still says an existing derived run sibling outranks the configured
  `--runs-dir`, contrary to the implementation and test. Full review:
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-codex2-series-rereview-20261213-sol-medium.last.txt`.
- The review confirms prior findings 1–10 closed. Finding 11 is only partly
  closed: existing pipe/CR/LF cases pass, but terminal controls remain exposed.
  It also confirms the `5477009` table-test selector correction is sound and
  that no basename-relocation path found can publish complete coverage.
- Attempted to dispatch the fixes using the selected OpenCode GitHub2 route in
  run `nyxloom-nl70-sol-review-fixes-20261213-github2`. The provider returned
  HTTP 402 `insufficient_balance`, blocked until `2026-12-14T07:17:33Z`; the
  wrapper exited `EXIT=1` before creating a route marker or making code
  changes. The worktree remains at `9ebcedf` and clean. The operator was asked
  whether to wait for the account reset or switch implementation routes.
- The `5477009` tester-unified PASS remains the latest gate. The two blockers
  must be implemented, gated on a new exact code head, and re-checked by the
  same Sol reviewer before local merge. Pi GitHub2 is also NOT SETTLED at this
  time for the account-balance reason above; no Volker fallback was used.

## 2026-12-13 — current main and judged-code head

- The local integration branch still contains `main` through `b92002a6`; local
  `main` has moved to `361d692a06e466b909d05f72f63c13b5faa479c4`. The new delta
  since `8982d03e` touches four agctl documentation files and no Nyxloom paths.
- `git diff --name-only 5477009d38e5dd0934c420d423493e2cd5ffac3f..HEAD --
  nyxloom/src nyxloom/tests nyxloom/tools` is empty: no judged code changed
  after the latest passing gate. The worktree remains clean at the report/log
  commit until the operator chooses an available implementation route.

## 2026-12-13 — current continuation: final report refresh

- The integration code head is `5c11ea50e5084ed465f40c204c87a6d66be96000`.
  The registered exact-head `tester-unified` receipt is
  `rgw-20261213T144019-p3343750-tester-unified-v1001`, requested against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. It reports R0 PASS, R1 PASS,
  100.0%, exit 0, and OOM delta 0. Evidence: log
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.log`;
  copied verdict
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.verdict-1.json`.
- The earlier manually transcribed 2,729/2,729 and 552/552 figures are
  unsupported by the original gate artifacts. The report now uses the copied
  structured verdict totals: 2,727/2,727 executable lines, 550/550 branches,
  and 100.0%.
- The first final Pi Open Design Volker review returned code PASS on
  `846faa9a158d8355639ce1f4f9a5951cd918e441` →
  `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03`. Full report:
  `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-pi-final-2026-12-13-volker.md`.
  Its F1 gate-evidence gap is now closed by the exact-head receipt above;
  low findings F2/F3/F5 were fixed at `5c11ea50`. The F4 cell-state design
  concern remains tracked as NL-95, outside this series.
- The final code fixes at `5c11ea50` came from controller run
  `nyxloom-nl70-pi-findings-fix-luna-2026-12-13`: `.route=luna`, and `.done`
  records `EFFORT=xhigh`. The final Pi review run's `.route` is
  `deepseek-pi-volker`; its `.done` is `EXIT=0 OUTCOME=SUCCESS`. The Volker
  high follow-up review is still pending; no result is claimed for it. No
  route is inferred for older commits.
- Local `/workspaces/vbpub` main is
  `cf917aadbd585239abbfc27e5ab9152ba1077600`; this integration branch contains
  it only through `846faa9a158d8355639ce1f4f9a5951cd918e441`. The intervening
  main delta is one AGC commit (AGC-22/AGC-23), and the Nyxloom name-status diff
  is empty. Main sync, local feature merge, and cleanup of the two NL-70
  worktrees remain pending. No push or release has occurred.
- NL-93 (project extract-report tool facts from rendered events in one pass)
  and NL-95 (one closed cell-state model for usage-report token cells) remain
  follow-on backlog items outside NL-70. The previously recorded design
  critique remains: a unified cell-state model could structurally couple cell
  states and the legend, but it is a wider cross-cell refactor; the exact-header
  oracle guards the current CSV shape, while changing public booleans would
  alter that contract.
- This appended continuation supersedes the earlier `Pending` and `Remaining`
  entries as descriptions of current state. Those dated entries remain intact
  as historical records, per the append-only log contract.

## 2026-12-13 — no-usage witness, corrected receipt history, and R3 proof

- Test-only witness commit `903b2a0f4430ba4c13ba51b6a8a64355da3b20de`
  adds `test_claude_no_usage_message_ids_do_not_make_reused_uuid_ambiguous` to
  `nyxloom/tests/test_session_extract_usage_report.py`. Three assistant rows
  with distinct message IDs share one UUID; only the first has usage. The
  witness asserts three calls, one observed usage record, null total, recorded
  input total 10, two missing records, complete family status, and no
  `ambiguous_claude_usage` issue. It adds no production changes.
- The already-completed registered `nyxloom:tester-unified` gate is bound to
  that exact commit: run `rgw-20261213T152544-p4043006-tester-unified-v1001`,
  host `v1001`, requested base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`, exit 0, OOM delta 0.
  `meta.json` binds the SHA and base; `result.json` says PASS, exit 0. The
  structured verdict at
  `/home/vscode/controller/remote-gates/rgw-20261213T152544-p4043006-tester-unified-v1001/artifacts/.assay/verdict-tester-unified.json`
  reports R0 PASS and R1 PASS, 2,727/2,727 executable lines and 550/550
  branches (100.0%) as whole measured coverage, and `considered: 12` as the
  changed-line R1 judgment scope. Those quantities describe different scopes.
  No cockpit test or gate was run during this documentation-only refresh.
- **Correction to the preceding continuation's R2 sentence:** the earlier
  2,729/2,729 executable lines and 552/552 branches were supported by the
  earlier gate `rgw-20261213T141213-p2967459-tester-unified-v1001`, bound in
  `meta.json` to `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03` with the same
  requested base, and PASS/exit 0. That is a valid earlier receipt, not the
  current head's total. The `903b2a0` receipt reports 2,727/2,727 and 550/550;
  the preceding `5c11ea50` receipt reported the same current totals. The old
  “unsupported” sentence above is preserved as historical text; this entry
  corrects it without rewriting the append-only log.
- Volker follow-up disposition: the report bound to candidate
  `530062197847f29bafdca7e6e9eb9d5672febfac` returned PASS with four low
  follow-ups. R1 is addressed by the witness commit. R2 is corrected here and
  in the current-state series report. R3 is closed by the empty judged-path
  comparison below.
  The coverage wording now explicitly distinguishes whole measured line and
  branch coverage from `considered: 12`, the changed-line judgment scope.
  Volker's recheck of all four points remains pending; no re-review is claimed.
- R3 post-commit proof is recorded after the documentation commit. Command:
  `git diff --name-only 903b2a0f4430ba4c13ba51b6a8a64355da3b20de..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`.
  Output: *(empty)*. The full diff from the code head contains only
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`
  and this append-only log. This is the documentation-only delta; no judged
  source, test, or tool path changed after the gated code head.
- Local `main` remains `cf917aadbd585239abbfc27e5ab9152ba1077600`; integration
  contains it through `846faa9a158d8355639ce1f4f9a5951cd918e441`. The one
  intervening AGC commit has no Nyxloom paths. Main sync, local feature merge,
  Volker's follow-up recheck, and cleanup of the two NL-70 worktrees remain
  pending. No push or release. NL-93 and NL-95 remain outside this series.

## 2026-12-13 — Volker low-follow-up fixes and refreshed receipt

- Code head: `256ef7b6ca1a4b96523829d667b93cbc951cf3ad`
  (`docs(nyxloom): clarify NL-70 review follow-ups`). The registered
  `nyxloom:tester-unified` run `rgw-20261213T160505-p4151799-tester-unified-v1001`
  ran on host `v1001` against requested base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`: R0 PASS, R1 PASS, result PASS,
  exit 0. Whole measured coverage is 2,727/2,727 executable lines and 550/550
  branches (100.0%); changed-line judgment is separately
  `mode=changed_lines`, `considered=12`.
- Durable current gate evidence:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T160505-p4151799-tester-unified-v1001.log`
  and
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T160505-p4151799-tester-unified-v1001.verdict-1.json`.
  The wrapper log line 74 records `slice_oom_kill_delta=0`; L3 closed by
  locating and citing this already-retained wrapper log. No new artifact was
  created. `meta.json`, `result.json`, and the copied verdict under
  `/home/vscode/controller/remote-gates/rgw-20261213T160505-p4151799-tester-unified-v1001/`
  independently bind the SHA/base and PASS.
- Prior receipts are distinct and remain valid: run
  `rgw-20261213T144019-p3343750-tester-unified-v1001` at
  `5c11ea50e5084ed465f40c204c87a6d66be96000` reported 2,727/2,727 lines and
  550/550 branches; its durable `.log` and `.verdict-1.json` are in
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/`. Earlier run
  `rgw-20261213T141213-p2967459-tester-unified-v1001` at
  `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03` reported 2,729/2,729 lines and
  552/552 branches; its durable `.log` and `.verdict-1.json` are in the same
  directory. Those earlier totals do not describe the current head.
- The Volker high follow-up report
  `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-pi-followup-final-2026-12-13-volker.md`
  returned PASS with no blockers and four LOW follow-ups at candidate
  `9609837742562c5a1aa9bc945dee6c3f1b2ef528`. Its route records are
  `.route=deepseek-pi-volker`, `.mode=review`, `.done=EXIT=0 OUTCOME=SUCCESS`;
  the invocation used `deepseek-v4.1-flash-eco` at high. At code head
  `256ef7b6`, the fixes are:
  - L1: README ambiguity wording now depends on usage-bearing assistant rows,
    matching the production reader and the three-ID witness.
  - L2: NL-95 names the never-recorded `recorded_total=0` case and makes a
    change to `null` an explicit JSON-semantics compatibility decision.
  - L3: resolved by locating and citing the retained wrapper log and its line
    74 OOM delta; this did not create an artifact.
  - L4: cite the durable current `.log` and `.verdict-1.json`, and name the
    exact `5c11ea50` run ID and artifacts alongside the valid `5fa920e` receipt.
- NL-96, “Shared text-boundary sanitization for session reports,” is open in
  `backlog/NL-96-shared-text-boundary-sanitization.md` and the generated
  `backlog/INDEX.md`. It remains a separate follow-on with NL-93 and NL-95.
- The current refresh route marker is `luna`; controller route configuration
  selects `gpt-6-luna` at `xhigh` for Luna. Every refresh commit carries the
  Luna provenance trailer. The final Volker recheck, main sync, local feature
  merge, and cleanup of the two NL-70 worktrees remain pending. No push or
  release is recorded.
- The post-commit R3 command and its observed output will be appended to this
  entry after the first documentation commit.
- Post-commit R3 proof, run after the first documentation commit
  `dc50f1c28a393ca3e28ed95b9db01d49a024062a`:
  `git diff --name-only 256ef7b6ca1a4b96523829d667b93cbc951cf3ad..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`.
  Output: *(empty; exit 0)*. The full code-head-to-HEAD name-only diff at
  that point contained exactly:
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`
  and
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`.
  No judged source, test, or tool path changed after the gated code head.

## 2026-12-13 — route provenance correction

- The preceding entry's claim “Every refresh commit carries the Luna
  provenance trailer” was wrong. The inspected commit bodies for
  `dc50f1c28a393ca3e28ed95b9db01d49a024062a`,
  `d70cd6103e0c35d5ae1bab35f91f59c67dbe1ca0`, and
  `256ef7b6ca1a4b96523829d667b93cbc951cf3ad` contain no
  `Implementation-Route` trailer. No trailers are backfilled or inferred.
- The Volker low-follow-up implementation's route evidence is the saved run
  marker `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-volker-low-fixes-luna-20261213.route`
  = `luna`, with companion marker
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-volker-low-fixes-luna-20261213.done`
  = `EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`.
- The report refresh's route evidence is the saved run marker
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-report-after-volker-fixes-luna-20261213.route`
  = `luna`, with companion marker
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-report-after-volker-fixes-luna-20261213.done`
  = `EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`. These invocation
  records establish the Luna (`gpt-6-luna`) route at `xhigh`; they do not assign
  routes to older history.

## 2026-12-13 — final gate and Volker recheck preparation

- Current code head: `fdd2c6983afdfc862bc316ea68209497e9aba4f2`
  (`docs(nyxloom): clarify usage ambiguity summary`). The registered
  `nyxloom:tester-unified` run `rgw-20261213T163407-p37454-tester-unified-v1001`
  ran on host `v1001` against requested base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`: R0 PASS, R1 PASS, result PASS,
  exit 0. Whole measured coverage is 2,727/2,727 executable lines and 550/550
  branches (100.0%); changed-line judgment is separately
  `mode=changed_lines`, `considered=12`.
- Durable gate evidence is the wrapper log
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.log`
  (line 74: `slice_oom_kill_delta=0`) and structured verdict
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.verdict-1.json`.
  Controller copies of `meta.json`, `result.json`, and verdict are under
  `/home/vscode/controller/remote-gates/rgw-20261213T163407-p37454-tester-unified-v1001/`;
  metadata binds the exact SHA/base and the result is PASS/exit 0. No cockpit
  test or gate ran for this documentation-only task.
- The prior receipts remain distinct: `5c11ea50e5084ed465f40c204c87a6d66be96000`,
  run `rgw-20261213T144019-p3343750-tester-unified-v1001`, 2,727/550, and
  `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03`, run
  `rgw-20261213T141213-p2967459-tester-unified-v1001`, 2,729/552. Each has a
  retained `.log` and `.verdict-1.json` under
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/`; the 2,729/552
  figures apply only to the 5fa920e receipt.
- The final Volker recheck report
  `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-pi-final-volker-recheck-2026-12-13.md`
  returned PASS/no blockers at candidate
  `9da7b03509d8bc9f1571a0c4c44b65fb9ea472b6`, base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`; its review invocation is
  `.route=deepseek-pi-volker`, `.mode=review`, `.done=EXIT=0 OUTCOME=SUCCESS`,
  using `deepseek-v4.1-flash-eco` at high. LOW-1 is closed by the empty R3
  judged-path rerun after 9da and by the fresh code-head-to-final-docs proof
  recorded below. LOW-2 is closed by adding `9da7b035` to the inspected
  commit-body list; route comes from invocation records, not commit trailers.
  LOW-3 is closed at `fdd2c698`: the README summary now qualifies the rows as
  usage-bearing. The earlier Volker PASS/no-blocker review's L1-L4 remain
  closed at `256ef7b6`.
- Luna route evidence for the preceding implementation and report refresh is
  preserved in their saved `.route`/`.done` records: both routes are `luna`,
  with `EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`. The current
  close-out run's saved `.route` marker is `luna`; its `.done` effort record
  was not yet present when this entry was drafted, so no current-run effort is
  inferred. The commit-body inspection covers `256ef7b6`, `dc50f1c28`,
  `d70cd6103`, and `9da7b035`; none has an `Implementation-Route` trailer.
- NL-93, NL-95, and NL-96 remain separate follow-on work. Main sync, local
  feature merge, a fresh Volker recheck after this report update, and cleanup
  of the two NL-70 worktrees remain pending. No push or release.

### R3 proof after the first refresh commit

- After report/log refresh commit `cacd7f386c22cb1193919c385e1e997026df9a97`,
  from code head `fdd2c6983afdfc862bc316ea68209497e9aba4f2`, the exact judged-path
  command was run:
  `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`.
  Output: *(empty; exit 0)*.
- The full name-only command was also run:
  `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD`.
  Output:
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`
  and
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`
  (exit 0). No judged source, test, or tool path changed after the registered
  gate's code head.

## 2026-12-13 — final-head R3 proof after second documentation commit

- Code head: `fdd2c6983afdfc862bc316ea68209497e9aba4f2`. Documentation head:
  `59f6942c96bbd71bd889371ac431e3fca59fc86d`.
- After the second documentation commit, the exact judged-path command was
  rerun:
  `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`.
  Output: *(empty; exit 0)*.
- The full name-only command was also rerun:
  `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD`.
  Output:
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`
  and
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`
  (exit 0).
- Observation record: `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-closeout-luna-20261213.last.txt`.
  This note itself is also report/log-only; no source, test, or tool path
  changed. The next Volker recheck remains pending.

## 2026-12-13 — close-out route and post-0905 R3 correction

- The current close-out invocation records are
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-closeout-luna-20261213.route`
  = `luna` and
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-closeout-luna-20261213.done`
  = `EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`.
- `git show -s --format=%B 0905c491` has no
  `Implementation-Route` trailer; its only provenance trailer is
  `Co-Authored-By`.
- After `0905c49104ec72cbae11ce4fa6e7cf979fbd9eca`, the controller separately
  reran these exact comparisons in the current turn and verified their tool
  results:
  1. `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`
     — exit 0, empty output.
  2. `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD`
     — exit 0, output exactly:

     ```text
     nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
     nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md
     ```

- These are the controller's post-`0905c491` results. The close-out run's
  `.last.txt` records the comparisons after `59f6942c96bbd71bd889371ac431e3fca59fc86d`,
  not these later results.

## 2026-12-13 — NL-70 review-evidence correction

- Refreshed the current series report to code head
  `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920` and the exact registered gate
  receipt `rgw-20261213T174523-p230284-tester-unified-v1001`, against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. The structured verdict records
  R0 PASS, R1 PASS, overall PASS, exit 0, 2,727/2,727 executable lines,
  550/550 branches, `mode=changed_lines`, and `considered=12`; the last value
  counts 12 changed source files, with changed-line judgment applied within
  those files. The wrapper log line 74 records `slice_oom_kill_delta=0`.
  Durable evidence: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.log` and
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.verdict-1.json`.
- **Correction:** the earlier log entries' “R3 proof” labels meant a
  post-gate judged-path diff check, not estate R3 canary-rejection evidence.
  Those historical entries are left intact; canary-rejection R3 was not run
  for NL-70. The current report and these new entries use “post-gate
  judged-path proof” for the separate path comparison.
- The final Volker series review at candidate
  `eef666dcecdd3c228071e6c8c1c9147b007caf9e`, base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`, returned PASS/no blockers with
  seven LOW/NIT findings. Its report is
  `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-series-review-2026-12-13-volker.md`.
  The saved `.route`, `.mode`, and `.done` markers identify
  `deepseek-pi-volker`, review mode, and success; the separate caller receipt
  `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-series-review-2026-12-13-volker.invocation.txt`
  records explicit model `deepseek-v4.1-flash-eco` and thinking `high`. The
  markers themselves do not record model or thinking.
- F-1 is closed by reserving “R3” for canary rejection and naming the separate
  comparison accurately. F-2 cites the prior post-`eef666dce` observation
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-route-proof-correction2-luna-20261213.last.txt`;
  the fresh post-`cde084` proof is recorded in the next dated log entry after
  the two-file report refresh commit. F-3 corrects `considered=12` to a
  changed-source-file count. F-5 limits commit-body inspection to
  `256ef7b6`, `dc50f1c28`, `d70cd6103`, `9da7b035`, `0905c491`, `fdd2c698`,
  `d6e3c447d`, and `eef666dce`; their messages contain no
  `Implementation-Route` trailer. This is not an audit of the full 111-commit
  range, and route is taken from saved invocation records, never inferred
  from `Co-Authored-By`.
- F-4 and F-6 were resolved by README/schema-documentation test changes at
  `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`: a later first usage-bearing
  duplicate supplies metadata when the first copy has no usage, and
  `test_usage_documentation.py` derives every schema enum value and checks for
  a standalone inline-code token or quoted JSON value in the three human docs.
  That registered gate passed at `cde084cd`. F-7 was resolved by compatibility
  documentation at `8aa20441b2d521a08976bfb8f66ed4809b2f8a4a` and the NL-96
  contract update at `40fd6edac5f02516a90f6f048db6ecd2e29e90f4`: the docs
  clarify the mixed Claude record universe, invalid-UTF-8 U+FFFD presentation,
  and per-boundary policy. These are documentation/backlog clarifications;
  no behavior change is claimed.
- For the `cde084cd` README/schema-documentation test run, saved markers record
  `.route=luna` and `.done=EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`.
  The report distinguishes these caller/run records from the Volker marker
  fields and does not infer a route from a commit's `Co-Authored-By` trailer.
- Main sync, local feature merge, final Volker recheck, and cleanup of the two
  NL-70 worktrees remain pending. No tests or gate were run in this
  documentation-only refresh; the registered gate cited above was already
  run by the controller.

## 2026-12-13 — post-refresh judged-path proof

- After report/log refresh commit `74e7eabb3e2fd0159b900e6488435e2671b56a31`,
  ran the exact post-code-head comparisons below.
- Command:
  `git diff --name-only cde084cd1fa3290d9dbb25a18dda6adcd6ee6920..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`
  Output: *(empty)*. Exit code: `0`.
- Command:
  `git diff --name-only cde084cd1fa3290d9dbb25a18dda6adcd6ee6920..HEAD`
  Output:

  ```text
  docs/AGENT-INFRA-FACTS.md
  nyxloom/CHANGES.md
  nyxloom/nyxloom-trove/backlog/NL-96-shared-text-boundary-sanitization.md
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md
  ```

  Exit code: `0`. The complete diff from the code head contains only
  documentation, backlog, report, and log paths; the judged-path comparison
  above is empty.
- Self-review confirmed these are the actual command outputs from after the
  first refresh commit. This second commit contains only this appended log
  entry. No tests or gate were run for this documentation-only step.

## 2026-12-13 — final Volker recheck close-out

- The focused final Volker recheck returned PASS with no blockers at candidate
  `096e46616b09fa89e744b79759da32a37629b356`, against delta base
  `eef666dcecdd3c228071e6c8c1c9147b007caf9e`. This close-out addresses
  LOW-1, NIT-1, NIT-2, and the three non-blocking design recommendations.
- The session-family README now has one generated string-enum block with
  schema JSON Pointer locations and values. The documentation oracle renders
  that block from the schema and compares it exactly after LF normalization.
- The series report now names the verdict's changed-line coverage fields and
  scope, attributes the F-7 clarifications to their actual commits, and points
  to the existing post-gate command/output record at `LOG:648-679`. Earlier
  L1-L4 and LOW-1/2/3 closure details remain at `LOG:437-444` and `LOG:517-523`.
- `git diff --check` completed with exit 0 before this entry; it will be run
  again after the append. No tests or registered gate were run, as the
  controller runs the authoritative gate after the implementation commit.

## 2026-12-13 — diff-check completion correction

- Correction to the preceding entry: its post-append and post-commit
  `git diff --check` completed with exit 0. The future-tense sentence there was
  stale; no tests or registered gate were run.

## 2026-12-13 — final tester-unified gate receipt at close-out candidate

- The first controller invocation at code commit
  `5557870543f96ae0b88cd0259cd6d96fb5c0c976` was
  `rgw-20261213T183951-p375440-tester-unified-v1001`. It omitted `--base`
  and returned `NOT_RUN`, exit 3, reason `no-base`; the first run executed no
  tests. Its wrapper log is
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T183951-p375440-tester-unified-v1001.log`.
- The controller retried with the explicit base using:
  `CONTROLLER_REMOTE_GATE_HOSTS='v1001 r1002' scripts/controller/remote-gate.sh v1001 nyxloom tester-unified 5557870543f96ae0b88cd0259cd6d96fb5c0c976 --base 846faa9a158d8355639ce1f4f9a5951cd918e441`
- Successful run `rgw-20261213T184103-p378750-tester-unified-v1001` ran on
  host `v1001`, lane `tester-unified`, at commit
  `5557870543f96ae0b88cd0259cd6d96fb5c0c976`, against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. Overall verdict PASS, exit 0;
  R0 PASS and R1 PASS. The R1 judgment records
  `judgment.r1.mode=changed_lines`; `coverage.considered=12` (changed source
  files); `coverage.covered=2727`, `coverage.executable=2727`,
  `coverage.branches_covered=550`, `coverage.branches_total=550`, and
  `coverage.pct=100.0`; verdict `scope=S1`. These are changed-line and
  changed-branch totals, not whole-project coverage. The wrapper records
  `slice_oom_kill_delta=0`.
- Durable evidence: wrapper log
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T184103-p378750-tester-unified-v1001.log`;
  structured verdict
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T184103-p378750-tester-unified-v1001.verdict-1.json`.
- The focused Volker recheck passed at candidate
  `096e46616b09fa89e744b79759da32a37629b356` against
  `eef666dcecdd3c228071e6c8c1c9147b007caf9e`. Its findings and design
  recommendations are addressed in commits
  `82398d333f938a8806a5c02e7f464a3f67a21bf6` and
  `5557870543f96ae0b88cd0259cd6d96fb5c0c976`; a Volker recheck of this final
  close-out candidate is pending. Main sync, local feature merge, and cleanup
  remain pending.
- No tests or gates were run in this report/log update task; this entry records
  the controller's already completed gate receipt.

## 2026-12-13 — post-gate judged-path comparison at close-out head

- After report/log receipt commit `3ee3f1a41`, ran the required comparisons
  from code head `5557870543f96ae0b88cd0259cd6d96fb5c0c976`.
- Command:
  `git diff --name-only 5557870543f96ae0b88cd0259cd6d96fb5c0c976..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`
  Output: *(empty)*. Exit code: `0`.
- Command:
  `git diff --name-only 5557870543f96ae0b88cd0259cd6d96fb5c0c976..HEAD`
  Output:

  ```text
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md
  ```

  Exit code: `0`. The post-gate delta contains only the report and follow-up
  log; no `nyxloom/src`, `nyxloom/tests`, or `nyxloom/tools` paths changed.
- No tests or gates were run in this report/log update task.

## 2026-12-13 — append-only coverage scope correction

- Correction to the earlier “whole measured coverage” phrases in the entries
  headed “2026-12-13 — no-usage witness, corrected receipt history, and R3
  proof,” “2026-12-13 — Volker low-follow-up fixes and refreshed receipt,” and
  “2026-12-13 — final gate and Volker recheck preparation”: those phrases
  refer to each gate's changed-line and changed-branch totals from its own
  verdict, not whole-project coverage. The historical entries remain intact.

## 2026-12-13 — final review-fix implementation candidate

- The prior focused Volker recheck passed with no blockers at candidate
  `096e46616b09fa89e744b79759da32a37629b356`. The final-close-out Volker
  review then passed with no blockers at candidate
  `66168c3e66ddd1ce13d99578d0a0bccf95718b7e`, identifying LOW-2,
  NIT-3/NIT-4/NIT-5, and three design recommendations.
- This implementation commit follows `66168c3e` and addresses those findings.
  It has not yet received a controller gate or a subsequent Volker review; no
  later review or gate is claimed here.
- The latest completed tester-unified receipt remains bound to code head
  `5557870543f96ae0b88cd0259cd6d96fb5c0c976`, with R0/R1 PASS. The committed
  JSON excerpt is
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json`;
  the report renders its verification row from that excerpt. Coverage is the
  R1 changed-line and changed-branch judgment, not whole-project coverage.
- This update adds the enum-doc regeneration CLI and tests, its README usage
  path, the receipt-row oracle, and stable dated-heading references in the
  current report. No tests or gates were run; the controller runs the next
  tester-unified gate after this implementation commit.

## 2026-12-13 — final implementation tester-unified gate receipt

- The controller ran:
  `CONTROLLER_REMOTE_GATE_HOSTS='v1001 r1002' scripts/controller/remote-gate.sh v1001 nyxloom tester-unified 7aa1d28384864382711bf48469802c8467a8d789 --base 846faa9a158d8355639ce1f4f9a5951cd918e441`
- Successful run `rgw-20261213T194342-p542614-tester-unified-v1001` ran on
  host `v1001`, lane `tester-unified`, at commit
  `7aa1d28384864382711bf48469802c8467a8d789` against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. Overall PASS, exit 0; R0 PASS
  and R1 PASS. `judgment.r1.mode=changed_lines`; R1 coverage recorded
  `coverage.considered=13` changed source files, `coverage.covered=2820`,
  `coverage.executable=2820`, `coverage.branches_covered=584`,
  `coverage.branches_total=584`, and `coverage.pct=100.0`; verdict
  `scope=S1`. These counts describe changed lines and branches, not
  whole-project coverage. `slice_oom_kill_delta=0`.
- Wrapper log:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T194342-p542614-tester-unified-v1001.log`.
  Verdict:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T194342-p542614-tester-unified-v1001.verdict-1.json`.
  Controller artifacts directory:
  `/home/vscode/controller/remote-gates/rgw-20261213T194342-p542614-tester-unified-v1001/artifacts/`.
- The prior `5557870543f96ae0b88cd0259cd6d96fb5c0c976` gate receipt is now
  historical; its earlier log entry remains unchanged. The final implementation
  candidate follows the Volker PASS/no-blocker review at
  `66168c3e66ddd1ce13d99578d0a0bccf95718b7e`. A Volker review of this final
  implementation candidate remains pending; no later review is claimed.
- The committed receipt and marked report row now bind to this successful run.
  No tests or gates were run in this report update; this entry records the
  controller's already completed authoritative gate.

## 2026-12-13 — post-gate judged-path proof at final implementation head

- After receipt/report/log commit `aba9f47699ff481acf6808f20f44ae2a396cc3b0`,
  ran the exact comparisons from final implementation code head
  `7aa1d28384864382711bf48469802c8467a8d789`.
- Command:
  `git diff --name-only 7aa1d28384864382711bf48469802c8467a8d789..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`
  Output: *(empty)*. Exit code: `0`.
- Command:
  `git diff --name-only 7aa1d28384864382711bf48469802c8467a8d789..HEAD`
  Output:

  ```text
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json
  ```

  Exit code: `0`. The judged-path comparison is empty; the full post-gate
  delta contains only the report, receipt, and append-only log.
- No tests or gates were run for this post-gate documentation proof.

## 2026-12-13 — NL-70 final review residue implementation

- Starting from clean candidate `28a56508f0e25967aa90e07e0fed64e7056ced8d`,
  addressed the final Volker review's LOW-3, LOW-E, NIT-B/C/D/F/G/H/I/J and
  design critique. The review returned PASS with no blockers at that candidate.
- The receipt renderer and marked row now label `coverage.pct` as combined
  line+branch coverage while retaining separate exact line and branch counts.
  The committed receipt excerpt includes assay version
  `12.4.2.dev3027+g7aa1d2838`; its oracle checks the exact value and that its
  git suffix matches the first ten characters of the excerpt's commit.
- The enum-block writer now refuses text fused after the start marker before
  any write. The CLI adds a non-writing `--check` mode (0 current, 1 stale),
  with `--check` and `--write` mutually exclusive. Tests cover current/stale
  checks, unchanged README bytes, conflicting flags, and fused-start refusal.
- The session-extract README now describes the complete schema inventory,
  adopter-guide disposition summary, and fail-closed string-enum policy; its
  no-write check command appears before the inventory heading, which directly
  introduces the generated block.
- The series report now separates the latest completed gate head from the
  implementation candidate described, uses one current-status paragraph and
  one route/integration summary, corrects the evidence-retention heading, and
  maps prior review findings and recommendations to files and commits. Its
  current gate remains `rgw-20261213T194342-p542614-tester-unified-v1001` at
  `7aa1d28384864382711bf48469802c8467a8d789`; the changes in this pass await a
  controller gate and a subsequent Volker recheck. Neither is claimed here.
- The final post-receipt proof must compare `nyxloom/src`, `nyxloom/tests`,
  `nyxloom/tools`, the NL-70 series report, and the committed receipt JSON.
  An empty code-only comparison is not sufficient because the receipt-row
  test reads both report files as fixtures. The controller will record the
  exact post-gate comparison separately.
- No tests or gates were run. No push or release occurred.

## 2026-12-13 — receipt hash-suffix oracle correction

- The latest passing registered tester-unified receipt remains
  `rgw-20261213T194342-p542614-tester-unified-v1001` at code head
  `7aa1d28384864382711bf48469802c8467a8d789` (R0/R1 PASS). The committed
  receipt JSON and its generated report row remain unchanged.
- The later registered attempt
  `rgw-20261213T204135-p703656-tester-unified-v1001` targeted the report-status
  commit `619185bd049f617964ad56e7215c24e45634ee0f`. It failed R0 only at
  `test_nl70_tester_unified_receipt_row_matches_json_excerpt_exactly`; R1 passed
  with 2,841/2,841 changed lines and 590/590 branches (100.0%). The assertion
  required a 10-character hash prefix, but the valid `assay_version`
  `12.4.2.dev3031+g619185bd0` carries a 9-character unique commit prefix.
  Verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T204135-p703656-tester-unified-v1001.verdict-1.json`.
- The oracle now requires exactly one nonempty hexadecimal `+g` suffix at the
  end of `assay_version` and checks that the full receipt commit starts with
  that suffix, without prescribing its length. It retains the exact assay
  version assertion for the committed historical receipt.
- The 619 report-status clarification and this oracle/report correction are
  follow-up-only; no production code changed. This correction awaits a new
  registered tester-unified gate and Volker recheck. The series report now
  distinguishes the 619 failed attempt, the 7aa latest passing receipt, and the
  latest Volker review at `28a56508f0e25967aa90e07e0fed64e7056ced8d`.
- No tests or gates were run for this correction, as requested. The generated
  receipt JSON and marked receipt row were not edited.

## 2026-12-13 — post-receipt tester-unified gate receipt

- Successful registered run `rgw-20261213T205203-p731058-tester-unified-v1001`
  ran on host `v1001`, lane `tester-unified`, at commit
  `b2da96eb5ce1c2934811b6909ce8f25f66cd26ed` against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. Overall PASS, exit 0; R0 PASS
  and R1 PASS. Assay version: `12.4.2.dev3032+gb2da96eb5`. The R1 judgment
  used `changed_lines` mode and recorded 13 considered changed source files,
  2,841/2,841 covered/executable changed lines, 590/590 branches, and
  `pct=100.0`; scope `S1`. These counts describe the changed-line judgment,
  not whole-project coverage. `slice_oom_kill_delta=0`.
- Wrapper log:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T205203-p731058-tester-unified-v1001.log`.
  Verdict:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T205203-p731058-tester-unified-v1001.verdict-1.json`.
  Controller artifacts directory:
  `/home/vscode/controller/remote-gates/rgw-20261213T205203-p731058-tester-unified-v1001/artifacts/`.
- The committed receipt excerpt and its generated marked report row now bind to
  this successful run. The failed 619 attempt remains a historical failed
  attempt; it is not the latest run or a passing receipt. The required
  post-receipt `tester-unified` validation and final Volker recheck remain
  pending. The latest Volker review remains at
  `28a56508f0e25967aa90e07e0fed64e7056ced8d`.
- No tests or gates were run for this receipt/report refresh; the registered
  gate above was run by the controller before the refresh. No push or release
  occurred.

## 2026-12-13 — second post-receipt validation failure

- Registered run `rgw-20261213T210440-p764558-tester-unified-v1001` tested
  commit `b9a65fbee83ffa4cb41f03cdbffafb080647ea42` and failed overall (exit
  1). R0 failed only `test_nl70_tester_unified_receipt_row_matches_json_excerpt_exactly`:
  the assertion still pinned `assay_version` to the historical
  `12.4.2.dev3027+g7aa1d2838`, while the committed receipt contains
  `12.4.2.dev3032+gb2da96eb5`. R1 passed with 2,841/2,841 changed lines and
  590/590 branches (100.0%). The failed run's verdict reports
  `assay_version=12.4.2.dev3034+gb9a65fbee`.
- Verdict:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T210440-p764558-tester-unified-v1001.verdict-1.json`.
  The committed implementation receipt and marked report row remain the
  successful `rgw-20261213T205203-p731058-tester-unified-v1001` at
  `b2da96eb5ce1c2934811b6909ce8f25f66cd26ed`; the failed post-receipt
  validation does not replace that receipt.
- The stale exact assay-version assertion has been removed while retaining the
  string, single terminal hexadecimal `+g` suffix, receipt-commit-prefix, and
  exact-row checks. A corrected post-receipt validation rerun is needed, and
  the final Volker recheck remains pending. No tests or gates were run for this
  correction. No push or release occurred.

## 2026-12-13 — final post-receipt validation gate

- Successful registered run `rgw-20261213T211334-p787940-tester-unified-v1001`
  ran on host `v1001`, lane `tester-unified`, at exact code head
  `30124c0ed5c33481992003f7748f3fa5e50dfd3b` against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. Overall PASS, exit 0; R0 PASS
  and R1 PASS. The changed-line judgment recorded 2,841/2,841 covered and
  executable lines, 590/590 branches, 13 considered changed source files,
  100.0%, scope `S1`; `slice_oom_kill_delta=0`. Assay version:
  `12.4.2.dev3035+g30124c0ed`.
- Wrapper log:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T211334-p787940-tester-unified-v1001.log`.
  Verdict:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T211334-p787940-tester-unified-v1001.verdict-1.json`.
- This separate post-receipt validation tested the committed report and receipt
  fixtures and the corrected assay-version oracle. The series report's current
  row remains the implementation-gate receipt at `b2da96eb5ce1c2934811b6909ce8f25f66cd26ed`;
  this result is recorded here and does not change that row or the receipt JSON.
- After adding this entry and before committing, ran:
  `git diff --name-only 30124c0ed5c33481992003f7748f3fa5e50dfd3b -- nyxloom/src nyxloom/tests nyxloom/tools nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json`
  Output: *(empty)*. Exit code: `0`.
- Then ran:
  `git diff --name-only 30124c0ed5c33481992003f7748f3fa5e50dfd3b`
  Output:

  ```text
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  ```

  Exit code: `0`. `git diff --check` also passed.

## 2026-12-13 — merged-head tester-unified gate and final review receipt

- The final Volker implementation review returned **PASS with no blocking
  findings** at candidate 28a56508f0e25967aa90e07e0fed64e7056ced8d,
  against delta base 66168c3e66ddd1ce13d99578d0a0bccf95718b7e and full-series
  base 846faa9a158d8355639ce1f4f9a5951cd918e441. Its report is
  /workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-implementation-review-2026-12-13-volker.md;
  the saved invocation record is the adjacent
  nyxloom-NL70-final-implementation-review-2026-12-13-volker.invocation.txt.
  The review applies to its named candidate; it is not represented as a review
  of the merged integration head below. The preceding log entry records the
  follow-up implementation of its non-blocking findings and recommendations.
- Successful registered run
  rgw-20261213T212300-p812892-tester-unified-v1001 ran on host v1001,
  lane tester-unified, at exact commit
  9d320ea9611d68cd8b004affae999701a4fee2eb, against base
  846faa9a158d8355639ce1f4f9a5951cd918e441. This is the clean merge of
  current main cf917aadbd585239abbfc27e5ab9152ba1077600; that main-only
  addition is agctl/KNOWN_ISSUES_TODO_BACKLOG.md.
- Overall PASS, exit 0; R0 PASS and R1 PASS. The R1 changed_lines
  judgment recorded 2,841/2,841 changed executable lines, 590/590 branches,
  13 considered changed source files, 100.0%, scope S1. These are changed-line
  judgment totals, not whole-project coverage. Assay version:
  12.4.2.dev3038+g9d320ea96; slice_oom_kill_delta=0.
- Wrapper log:
  /workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T212300-p812892-tester-unified-v1001.log.
  Verdict:
  /workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T212300-p812892-tester-unified-v1001.verdict-1.json.
- After appending this entry, ran the exact judged-path comparison:
  git diff --name-only 9d320ea9611d68cd8b004affae999701a4fee2eb -- nyxloom/src nyxloom/tests nyxloom/tools nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json
  Output: (empty). Exit code: 0.
- Then ran the exact full-path comparison:
  git diff --name-only 9d320ea9611d68cd8b004affae999701a4fee2eb
  Output:
    nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  Exit code: 0. git diff --check passed. No tests or gates were run for this
  log-only append; no push or release occurred.

## 2026-12-13 — integrated-review residue corrections

- Starting snapshot: clean integration head
  `40dc54e50893acfbd1e8aa8da2aac1682d19e24b`. The Volker review of that
  snapshot returned PASS with no blockers and listed the non-blocking
  follow-ups recorded here. The implementation receipt/code candidate is
  `b2da96eb5ce1c2934811b6909ce8f25f66cd26ed`; the merged integration gate
  passed at `9d320ea9611d68cd8b004affae999701a4fee2eb`, including the current
  `main` sync. Fast-forwarding local `main` and worktree cleanup remained
  pending at the snapshot.
- LOW-1 status correction: the report now names the `40dc54e` snapshot, keeps
  `b2da96eb5` as the implementation receipt/code candidate, and records the
  `9d320ea` merged integration gate as PASS. The stale “corrected rerun” and
  final-review pending claims are removed; the 210440 failure remains a
  historical failure.
- LOW-3 correction: the run-619 assessor version
  `12.4.2.dev3031+g619185bd0` was not the assertion operand. The failed test
  compared committed receipt version `12.4.2.dev3027+g7aa1d2838` with required
  suffix `+g7aa1d28384`. The report now distinguishes them; run 619 remains a
  failed attempt and is not described as passing.
- LOW-2 proof-scope correction: the earlier five-path comparison was narrower
  than the suite fixture surface. For final close-out, after the final gate run
  `git diff --name-only <gate-head>` and require the sole output to be this
  append-only log. This whole-tree check supersedes the five-path proof. No
  post-change gate or whole-tree proof is claimed by this implementation pass.
- The receipt-row renderer moved to `nyxloom/tools/nl70_receipt_row.py`. The
  product test reads the committed receipt JSON but updater behavior uses only
  temporary receipt/report files; it no longer reads the repository series
  report. The committed receipt JSON and marked report row were not changed.
  `python tools/nl70_receipt_row.py --check` returned current (exit 0).
- The enum updater now accepts horizontal whitespace after its START marker
  and rewrites it canonically, while its fused-content refusal remains. The
  package README documents `--check` exit 2 and separates the inventory
  paragraph; the report names disposable `artifacts/` retention and adds
  traceability for both the `66168c3e` and `28a5650` review rounds.
- Only the six scoped files were changed. Per instruction, no tests or gates
  were run. `git diff --check` is recorded after the complete review pass.
  No push or release occurred.

## 2026-12-13 — static close-out checks

- `python tools/nl70_receipt_row.py --check` returned current, exit 0. The
  receipt JSON and marked report row remain unchanged.
- `git diff --cached --check` and `git diff --check` both passed. `ast.parse`
  parsed the three changed Python files. The staged path list is exactly the
  six files scoped for this follow-up, and the product test file has no
  repository series-report reference.
- No pytest, other tests, or gate were run, as instructed.

## 2026-12-13 — final integrated-review tester-unified gate

- Successful registered run `rgw-20261213T222848-p987385-tester-unified-v1001`
  ran on host `v1001`, lane `tester-unified`, at exact code head
  `35dfbeeb61618848ad10ba7fc95d01fcd5918f61` against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. Overall PASS, exit 0; R0 PASS
  and R1 PASS. The changed-line judgment recorded 2,846/2,846 covered and
  executable lines, 594/594 branches, 13 considered changed source files,
  100.0%, scope `S1`; `slice_oom_kill_delta=0`. Assay version:
  `12.4.2.dev3041+g35dfbeeb6`.
- Wrapper log:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T222848-p987385-tester-unified-v1001.log`.
  Verdict:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T222848-p987385-tester-unified-v1001.verdict-1.json`.
- This gate includes the integrated-review code, test, and documentation fixes.
  The product test suite no longer reads the series report. The actual report
  and receipt row were checked separately with
  `python tools/nl70_receipt_row.py --check` (exit 0) before the gate. The
  report's contents are a dated snapshot and were not changed after this gate.
- After appending this entry and before committing, ran the whole-tree proof:
  `git diff --name-only 35dfbeeb61618848ad10ba7fc95d01fcd5918f61`
  Output:

  ```text
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  ```

  Exit code: `0`. `git diff --check` passed. No tests or gates were run for
  this log-only append; no push or release occurred.

## 2026-12-13 — final NL-70 gate and post-gate proof

- The final close-out review at `458f8c1b8a6312a823d2eac9d1313d914ed49069` returned **PASS, no blockers**, with two LOW findings and four nits. Its adjacent route receipt records model `deepseek-v4.1-flash-eco`, thinking `high`, account `volker`; review report: `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-closeout-2026-12-13-volker.md`.
- Luna `xhigh` implemented those findings in `f90d39c797d246ab602adba78f5eadd083702d15`. The exact added R1 source root is `tools/nl70_receipt_row.py`, alongside the existing `src` and `tools/jsonl-metrics.py` roots; the tools tree was not broadened. The implementation added a no-override, default-path `--check` test that pins the project, receipt, and report defaults to their canonical files. It also corrected the report dispositions to preserve the intentional renderer percentage assertion, record removal of the argparse wording assertion, and point LOW-E to the Verification section below. The implementation report is `/tmp/nyxloom-nl70-review-fixes-20261213-luna.md`.
- First registered gate `rgw-20261213T231034-p1107407-tester-unified-v1001` ran on `v1001` at `f90d39c797d246ab602adba78f5eadd083702d15`, base `846faa9a158d8355639ce1f4f9a5951cd918e441`. R0 was PASS; R1 was FAIL with `UNCOVERED_LINES`; overall exit was 1. The changed-line judgment was 2,958/2,970 lines and 619/628 branches, 14 considered, 99.41634241245136%. All missing lines and branches were in `nyxloom/tools/nl70_receipt_row.py`. `slice_oom_kill_delta=0`; assay version `12.4.2.dev3043+gf90d39c79`. Wrapper log: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T231034-p1107407-tester-unified-v1001.log`; verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T231034-p1107407-tester-unified-v1001.verdict-1.json`.
- Luna `xhigh` made the test-only correction in `3f408fe3e6b61cfcd655f5fcb5d7806d9f9be942`, changing only `nyxloom/tests/test_usage_documentation.py`. The added cases cover malformed receipt shapes, invalid UTF-8 and multiline rows, valid non-object JSON, and idempotent write behavior. The implementation report maps each case to the uncovered branch: `/tmp/nyxloom-nl70-tool-coverage-fix-20261213-luna.md`.
- Final registered gate `rgw-20261213T232957-p1157650-tester-unified-v1001` ran on host `v1001`, bound to exact code head `3f408fe3e6b61cfcd655f5fcb5d7806d9f9be942`, against base `846faa9a158d8355639ce1f4f9a5951cd918e441`. Assay version was `12.4.2.dev3044+g3f408fe3e`; R0 and R1 PASS, overall PASS, exit 0. The R1 changed-line judgment was 2,970/2,970 lines and 628/628 branches, 14 considered, 100.0%, scope `S1`; `slice_oom_kill_delta=0`. Wrapper log: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T232957-p1157650-tester-unified-v1001.log`; verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T232957-p1157650-tester-unified-v1001.verdict-1.json`.
- The read-only default-path check `python tools/nl70_receipt_row.py --check` returned `nl70_receipt_row: report row is current`, exit `0`.
- The series report's `40dc54e` snapshot sentences that call the gate or post-gate proof pending remain historical statements as of that snapshot; this gate and proof entry supersede them for final close-out. The report itself was not changed.
- After appending, ran `git diff --name-only 3f408fe3e6b61cfcd655f5fcb5d7806d9f9be942`. Exact output:

  ```text
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  ```

  Exit code: `0`. The judged-file comparison from that head over `nyxloom/src`, `nyxloom/tests`, `nyxloom/tools`, `nyxloom/assay.toml`, the series report, and the tester-unified receipt was empty. `git diff --check` passed.

## 2026-12-14 — final NL-70 close-out evidence

- The immediately preceding registered `tester-unified` run,
  `rgw-20261214T000646-p1260157-tester-unified-v1001`, was bound to
  `2f41e829b47507bc418b87b1e7346d3c3c43e9e2` against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. Its structured verdict records
  overall FAIL / exit 1: R0 failed first at
  `test_tester_unified_judges_or_explains_every_top_level_tool`, while R1
  passed. The inventory assertion incorrectly claimed that all current
  top-level tools were judged. The corrected inventory contract is verified by
  the final run below. Evidence: verdict
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T000646-p1260157-tester-unified-v1001.verdict-1.json`.
- Final registered `tester-unified` gate
  `rgw-20261214T002855-p1320401-tester-unified-v1001` ran on host `v1001` at
  exact code commit `53087b96f975fe78c3b265510d5fde33fbc0e61f`, against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. The structured verdict records
  overall PASS / exit 0, R0 PASS, R1 PASS, 2,970/2,970 changed executable
  lines, 628/628 branches, 14 considered source files, and 100.0%. Assay was
  `12.4.2.dev3047+g53087b96f`; the wrapper records
  `slice_oom_kill_delta=0`. Evidence: wrapper log
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T002855-p1320401-tester-unified-v1001.log`;
  structured verdict
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T002855-p1320401-tester-unified-v1001.verdict-1.json`.
- Volker MEDIUM-1 is closed: the malformed-receipt matrix in
  `nyxloom/tests/test_usage_documentation.py:491-604` asserts each guard's
  specific `ValueError` message with an anchored match. A deleted shape guard
  therefore cannot pass because a later wrapped structural exception also has
  type `ValueError`.
- Volker LOW-1 is closed with an explicit scope statement: the committed receipt
  JSON still describes ancestor gate `b2da96eb5` with its then-declared roots,
  `src` and `tools/jsonl-metrics.py`. The current final machine-readable result
  is the structured verdict artifact above, whose judged roots are `src`,
  `tools/jsonl-metrics.py`, and `tools/nl70_receipt_row.py`. This is a close-out,
  not a release claim; the receipt and series report were not refreshed after
  the gate.
- Volker NIT-1 is closed by naming the historical series-report snapshot
  locations `:29`, `:125`, `:133`, and `:168`. Their pending text remains as
  dated snapshot content; this append-only log supersedes it for the close-out.
- Volker NIT-2 is closed: the default current-row oracle in
  `nyxloom/tests/test_usage_documentation.py:697-723` asserts exact stderr
  `nl70_receipt_row: report row is current\n`.
- Volker NIT-3 is closed using caller-owned route and completion records under
  `/home/vscode/vbpub-release-program-20261027/codex/runs/`. For each of
  `nyxloom-nl70-review-fixes-20261213-luna`,
  `nyxloom-nl70-tool-coverage-fix-20261213-luna`,
  `nyxloom-nl70-final-review-fixes-20261214-luna`, and
  `nyxloom-nl70-inventory-fix-20261214`, the `.route` record says `luna` and
  the `.done` record says `EXIT=0` and `EFFORT=xhigh`. These records, not commit
  trailers or agent self-report, establish the implementation routes.
- Design critique D is resolved by
  `nyxloom/tests/test_usage_documentation.py:607-669`: the inventory test
  requires the two exact tool roots and six exact role-based exclusions, and
  rejects broad roots, duplicate declarations, stale paths, and unaccounted
  top-level tools by asserting the exact partition. Design critique C remains a
  defensible choice to retain the readable receipt row. The row still duplicates
  receipt data; this close-out does not claim that duplication was eliminated.
- No test or gate was run for this log-only append. The code gate above was
  already run at the exact final code commit.
- Pre-commit scope proof from this worktree, relative to the exact gate commit:
  - `git diff --name-only 53087b96f975fe78c3b265510d5fde33fbc0e61f -- nyxloom/src nyxloom/tests nyxloom/tools nyxloom/assay.toml nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json` → *(empty)*, exit 0.
  - `git diff --name-only 53087b96f975fe78c3b265510d5fde33fbc0e61f` →
    `nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`, exit 0.
  - `git diff --check` → no output, exit 0.

## 2026-12-14 — Volker nits and final code-gate evidence

- The Volker final review report
  `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-review-2026-12-14-volker.md`
  returned **PASS, no blockers**, with six non-blocking nits at its reviewed
  candidate. The test-only follow-up commit is
  `687618f947ee3d4b35274f8aa75062bb9f6aca98`; the registered final gate below
  is bound to that exact code commit.
- The six nits are corrected as follows:
  1. The invalid-UTF-8 test now asserts the exact refusal
     `report is not valid UTF-8`.
  2. The valid non-object JSON CLI test asserts exact stderr
     `nl70_receipt_row: receipt JSON must contain an object\n` and retains its
     refusal and unchanged-report assertions.
  3. Tool-root inventory coverage recognizes and rejects directory aliases
     `tools`, `./tools`, `src/../tools`, and an absolute tools-directory path;
     only exact top-level tool-file root spellings are accepted. The test
     comment now says exclusion reasons are reviewer-authored prose and that
     semantic reason quality remains a review responsibility.
  4. Correction to the previous log's MEDIUM-1 closure wording: each actual
     shape guard has an anchored, guard-specific message. Missing `run_id` has
     no dedicated guard and expects the wrapper fallback
     `invalid NL-70 receipt shape: 'run_id'`.
  5. Correction to the previous report-pointer note: series-report `:168` is
     in the surrounding paragraph; the actual pending sentence is at `:170-171`.
     `:29`, `:125`, and `:133` are the other historical snapshot locations.
  6. The gate at `3f408fe3e`, previously labelled “final”, was superseded by
     test-strengthening commit `2f41e829b`. Its registered run
     `rgw-20261214T000646-p1260157-tester-unified-v1001` failed R0 in the
     inventory test. The later gates at `53087b96f` and
     `687618f947ee3d4b35274f8aa75062bb9f6aca98` passed; these are successive
     results, not contemporaneous final gates.
- Design critique disposition: guard messages remain independently asserted
  by tests rather than shared through a manifest, which could let a guard and
  its asserted contract drift together. Exclusion reasons remain reviewer-
  authored prose; their exact inventory is tested, while semantic reason
  quality remains review-owned. The receipt row remains a readable convenience
  derived from the receipt, with the receipt and gate as controls; the data
  duplication remains and is not claimed to be eliminated. The measured-tools-
  versus list-judgment gap is now guarded by the inventory test. This test's
  claim remains scoped to `tools/`; roots outside that tree are outside its
  inventory assertion.
- Final registered `tester-unified` gate
  `rgw-20261214T011001-p1437333-tester-unified-v1001` ran on host `v1001` at
  exact code commit `687618f947ee3d4b35274f8aa75062bb9f6aca98`, against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. Overall result PASS, exit 0;
  R0 PASS and R1 PASS. The R1 changed-line judgment records 2,970/2,970
  changed executable lines, 628/628 branches, 14 considered files, and
  100.0%. Assay version: `12.4.2.dev3049+g687618f94`; OOM delta: 0. The
  declared and resolved R1 roots are `src`, `tools/jsonl-metrics.py`, and
  `tools/nl70_receipt_row.py`.
- Gate evidence:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T011001-p1437333-tester-unified-v1001.log`
  and
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T011001-p1437333-tester-unified-v1001.verdict-1.json`.
  The wrapper output and structured verdict agree on run, host, commit, base,
  PASS/exit 0, R0/R1, coverage counts, considered count, percentage, assay
  version, and OOM delta.
- The committed receipt and series report remain dated snapshots; neither was
  refreshed after this gate. This follow-up records close-out evidence and is
  not a release claim. No test or gate was run for this log-only append.
- Pre-commit scope proofs from this worktree, relative to the exact code gate
  commit:
  - `git diff --name-only 687618f947ee3d4b35274f8aa75062bb9f6aca98 -- nyxloom/src nyxloom/tests nyxloom/tools nyxloom/assay.toml nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json`
    → *(empty)*, exit 0.
  - `git diff --name-only 687618f947ee3d4b35274f8aa75062bb9f6aca98` →
    `nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`,
    exit 0.
  - `git diff --check` → no output, exit 0.

## 2026-12-14 — Volker round-2 findings and final code-gate evidence

- Volker's round-2 report, `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-review-2026-12-14-volker-round2.md`, returned **PASS, no blockers**, with nine non-blocking findings (N1–N9) and a design critique. Its caller-owned records say `.route=deepseek-pi-volker`, `.mode=review`, and `.done=EXIT=0 OUTCOME=SUCCESS`; the caller launched it with model `deepseek-v4.1-flash-eco`, thinking `high`, account `volker`. The test-only follow-up is commit `20b42b7486bdc129269118d44fa695b82f0d9974`, which changes only `nyxloom/tests/test_usage_documentation.py`.
- Findings and design dispositions:
  1. **N1 closed:** the source-root helper is now a positive allowlist: one literal `src` plus only exact regular top-level `tools/*.py` files. It rejects `.`, `src/..`, `tools/..`, aliases, and absolute paths. The inventory test is explicitly named `test_tester_unified_judges_or_explains_every_top_level_python_tool`.
  2. **N2/N8 evidence corrected:** the structured verdict JSON does not contain host, run id, base, or `slice_oom_kill_delta`. It records the code commit, outcome and exit, R0/R1 claims, R1 coverage counts/percentage, and Assay version. The wrapper log exists and records the run id, host, verified commit, and host-slice counter delta; the controller run directory contains `job.log` and `lane.log`, and `job.log` records the base. The current lane log says `tester-unified` declares no `resources.memory` and is not memory-accounted for admission. Separately, `remote-gate.sh` reads the `dev.slice/dev-gates.slice` `memory.events` `oom_kill` counter before and after the run and emits `slice_oom_kill_delta=0`. This is an aggregate host gate-slice observation over the run interval, not per-lane memory consumption or resource accounting. The same qualification applies to the wrapper records for `53087b96f` and `687618f94`: each wrapper reports zero, while each lane log says the lane is not memory-accounted. None of these OOM values comes from a structured verdict JSON.
  3. **N3/N6 citation correction:** earlier line-number references in this log were as of review candidate `17626932fdbe074d3ee46475e7c82d154a04f927` and shifted with `20b42b7`. Current citations use test names: `test_nl70_receipt_row_default_paths_and_report_are_current`, `test_tester_unified_judges_or_explains_every_top_level_python_tool`, and `test_nl70_receipt_row_cli_rejects_valid_non_object_json_without_writing`.
  4. **N4 rationale corrected:** exception type alone would not distinguish a deleted shape guard, since the wrapper fallback also raises `ValueError`. The anchored guard message differs from that fallback. Missing `run_id` has no dedicated guard; its wrapper-fallback message is separately asserted.
  5. **N5/N7 closed:** valid non-object JSON is exercised under both `--check` and `--write` against a stale marked report row; both assert exact stderr, exit 2, empty stdout, and unchanged report bytes in `test_nl70_receipt_row_cli_rejects_valid_non_object_json_without_writing`. `test_nl70_tool_inventory_rejects_directory_named_python_file` confirms that a directory named `*.py` is not accepted as a tool file.
  6. **N9 and design critique:** with eight top-level Python tools and no second consumer, exclusion reasons stay test-local; no manifest or README was introduced. The test checks the exact excluded paths and nonblank reasons. Semantic reason quality remains reviewer-owned. A prescriptive stale-row CLI message was considered but not changed: no user-visible defect was demonstrated, and changing production CLI wording would be outside this test-only follow-up.
- Final registered `tester-unified` gate `rgw-20261214T014635-p1537353-tester-unified-v1001` ran on host `v1001` at exact code commit `20b42b7486bdc129269118d44fa695b82f0d9974` against base `846faa9a158d8355639ce1f4f9a5951cd918e441`. Overall PASS, exit 0; R0 PASS and R1 PASS. The R1 changed-line judgment is 2,970/2,970 changed executable lines, 628/628 branches, 14 considered files, 100.0%. Assay version: `12.4.2.dev3051+g20b42b748`.
- Evidence sources are distinct: structured verdict `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T014635-p1537353-tester-unified-v1001.verdict-1.json` confirms commit, PASS/exit 0, R0/R1, coverage figures, and Assay version; wrapper log `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T014635-p1537353-tester-unified-v1001.log` records run id, host, host-verified commit, and `slice_oom_kill_delta=0`; controller evidence is in `/home/vscode/controller/remote-gates/rgw-20261214T014635-p1537353-tester-unified-v1001/`, with `job.log` recording the base and `lane.log` recording the no-`resources.memory` admission status. The OOM delta is solely the host gate-slice aggregate described above.
- The committed receipt and series report remain dated snapshots and were not refreshed after this gate. This is close-out evidence, not a release claim. Before committing this append, the exact judged-path proof
  `git diff --name-only 20b42b7486bdc129269118d44fa695b82f0d9974 -- nyxloom/src nyxloom/tests nyxloom/tools nyxloom/assay.toml nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json`
  produced no output (empty), exit 0. The whole-tree proof
  `git diff --name-only 20b42b7486bdc129269118d44fa695b82f0d9974`
  produced only `nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`, exit 0. `git diff --check` passed with no output, exit 0. No test or gate was run for this log-only append; no push or release occurred.

## 2026-12-14 — structured verdict base-field correction

- Correction to the preceding round-2 evidence wording: the structured verdict
  does contain the resolved base at
  `judgment.resolved.base=846faa9a158d8355639ce1f4f9a5951cd918e441`. The fields
  absent from that verdict are the host, remote-gate run id, and
  `slice_oom_kill_delta`; the remote-gate wrapper log records those fields.
  This wording correction changes no gate result, coverage figure, or
  host-slice scope explanation.

## 2026-12-14 — Volker round-3 evidence and pointer corrections

- **N-C — structured verdict versus wrapper fields:** the `687618f94` section's
  statement that the wrapper and structured verdict agree on every listed field
  is too broad. The verdict
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T011001-p1437333-tester-unified-v1001.verdict-1.json`
  contains the resolved base, commit, outcome and exit code, R0/R1 claims, R1
  coverage judgment, and Assay version; it has no `host`, `run_id`, or
  `slice_oom_kill_delta` fields. The wrapper log at the same run path records
  run id, host, host-verified commit, and slice delta. The base is evidenced by
  the structured verdict's `judgment.resolved.base`.
- **N-D — source revision for the old line pins:** the former `607-669` and
  `697-723` references in the round-2 citation correction matched
  `nyxloom/tests/test_usage_documentation.py` at source revision `8e980d260`.
  The test-file changes in `687618f94` shifted those references, so they were
  stale at that revision. Current follow-up citations use test names.
- **N-E — both missing-key fallback cases:** `render_nl70_receipt_row` has no
  dedicated guard for either missing `claims` or missing `run_id`; both are
  caught by the `KeyError` wrapper and produce
  `invalid NL-70 receipt shape: '<key>'`. The malformed-shapes matrix asserts
  each exact message.
- **N-F — series-report pointer classification:** `:17-19` is the snapshot text
  saying local main fast-forward and worktree cleanup were pending. At `:28`,
  the report says canary-rejection R3 was not run; `:29` only says the refresh
  does not claim a gate for its own changes. The earlier pointer note therefore
  misclassified `:29` as pending main/worktree text.

## 2026-12-14 — Volker round-3 dispositions and final gate close-out

- The Volker round-3 review at
  `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-review-2026-12-14-volker-round3.md`
  returned **PASS, no blockers**. Its caller-owned route and mode records say
  `deepseek-pi-volker` and `review`; the route marker names the route, while
  model and effort are caller-recorded separately rather than encoded by that
  marker. The records are
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-review-20261214-volker-round3.route`,
  `.mode`, and `.done`; the now-present completion record says
  `EXIT=0 OUTCOME=SUCCESS`.
- Round-3 dispositions: N-A is fixed in the series report: the default-path
  row-freshness test reads the committed report, and a stale docs-only marked
  row can fail R0. N-G is fixed in `nyxloom/tools/nl70_receipt_row.py` and
  `nyxloom/tests/test_usage_documentation.py` with the exact stale-row diagnostic
  `nl70_receipt_row: report row is stale; run with --write to refresh` and an
  exact-stderr assertion in the CLI test. N-H is fixed by correcting the
  run-619 wrapper pointer to
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T204135-p703656-tester-unified-v1001.log`.
  N-B is closed by the post-gate whole-tree proof recorded below. N-C through
  N-F are corrected in the preceding round-3 evidence and pointer-corrections
  append.
- Final registered `tester-unified` gate:
  `rgw-20261214T024233-p1695417-tester-unified-v1001`, host `v1001`, ran at
  commit `fe3d6cc03fd610462d24536f6068efded9660042` against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. The structured verdict records
  PASS, exit 0, R0 PASS, R1 PASS, 2,973/2,973 changed executable lines,
  628/628 branches, 14 considered files, and 100.0%; Assay was
  `12.4.2.dev3059+gfe3d6cc03`. The resolved R1 roots are `src`,
  `tools/jsonl-metrics.py`, and `tools/nl70_receipt_row.py`. The structured
  verdict contains the base and judged results but no run id, host, or
  `slice_oom_kill_delta`; those run and host fields are evidenced by the
  wrapper log. Its `slice_oom_kill_delta=0` is the host gate-slice aggregate,
  not lane memory accounting. The lane log says `tester-unified` declares no
  `resources.memory` and is not memory-accounted. Evidence: structured verdict
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T024233-p1695417-tester-unified-v1001.verdict-1.json`,
  wrapper log
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T024233-p1695417-tester-unified-v1001.log`,
  and controller lane log
  `/home/vscode/controller/remote-gates/rgw-20261214T024233-p1695417-tester-unified-v1001/lane.log`.
- The gate head is the merge commit whose second parent is current main
  `ed5005b317c7c1068a587efa8089412d69eb3611`; the worktree was clean at that
  head before this append. After appending, the exact whole-tree proof
  `git diff --name-only fe3d6cc03fd610462d24536f6068efded9660042` (exit 0)
  printed only
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`.
  `git diff --check` produced no output and exited 0.
- Self-review: the review dispositions match the round-3 report and the
  corrected report, CLI source/test, and wrapper pointer in the gate tree. The
  gate facts are separated by their source artifacts, including the host-slice
  scope of the OOM delta. The route marker is not presented as a model name.
  The recorded whole-tree output is the exact sole changed path, with no
  whitespace errors. I found no discrepancy, overclaim, or unintended file
  change; no new gate result or release claim is made for this log-only append.
- No gate was run for this log-only append. No release or push occurred.

## 2026-12-14 — Volker round-4 nit corrections (N-I, N-J, N-K)

- **N-I — LOW-E report-row accuracy:** the series report now says the renderer
  moved to a standalone tool and updater behavior was tested with temporary
  receipt/report files. It also states that the product suite reads the
  committed receipt and checks the committed report row through the
  default-path test, so a docs-only row edit can fail R0. This matches
  `test_nl70_receipt_row_default_paths_and_report_are_current` and the
  temporary-file CLI tests.
- **N-J — post-gate proof status:** the design recommendation 2 row now points
  to this append-only log's whole-tree proof for gate head
  `fe3d6cc03fd610462d24536f6068efded9660042` and identifies the series report
  as a dated snapshot that makes no claim about later gates.
- **N-K — stale `--check` remedy:** the CLI now says exactly
  `nl70_receipt_row: report row is stale; re-run with --write (instead of --check)`;
  the existing exact-stderr assertion was updated. Exit 1, empty stdout, and
  unchanged report bytes remain asserted, as does the separate current-row
  oracle.
- Files changed: `nyxloom/tools/nl70_receipt_row.py`,
  `nyxloom/tests/test_usage_documentation.py`,
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`,
  and this follow-up log. The committed receipt row was not refreshed.
- No gate has yet run for this code change; no release or push occurred.

## 2026-12-14 — Volker round-4 closure and final code-gate evidence

- The Volker round-4 review returned **PASS, no blockers**. Its caller-owned
  route record says `deepseek-pi-volker`; the caller selected model
  `deepseek-v4.1-flash-eco` and thinking effort `high`. The route marker names
  the route only; it does not encode the model or effort. Review report:
  `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-review-2026-12-14-volker-round4.md`;
  caller route record:
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-review-20261214-volker-round4.route`.
- Round-4 findings N-I, N-J, and N-K are fixed in code commit
  `f53420a0c7a496a4f99b42b78b2af637b2cd2259`. N-L remains a non-blocking
  evidence limitation: the earlier run-to-commit mapping is not established.
  The review notes that the named inventory-fix run's commit is not on this
  branch and that the producer of `53087b96f` is unnamed. No mapping is added
  or inferred here.
- The final registered `tester-unified` gate was run
  `rgw-20261214T032855-p1868350-tester-unified-v1001` on host `v1001`, at code
  commit `f53420a0c7a496a4f99b42b78b2af637b2cd2259`, against base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`: R0 PASS, R1 PASS, exit 0;
  2,974/2,974 changed executable lines, 628/628 branches, 14 considered files,
  100.0%; Assay `12.4.2.dev3063+gf53420a0c`; roots `src`,
  `tools/jsonl-metrics.py`, and `tools/nl70_receipt_row.py`.
- Evidence fields are separated by source. The structured verdict records the
  commit, resolved base, PASS outcome, exit code, R0/R1 claims, coverage
  counts, percentage, and Assay version; it has no run-id, host, or
  `slice_oom_kill_delta` field. The wrapper log records run
  `rgw-20261214T032855-p1868350-tester-unified-v1001`, host `v1001`, the
  host-verified commit, and `slice_oom_kill_delta=0`. That zero is the host
  gate-slice aggregate, not per-lane memory accounting. The lane log says the
  lane declares no `resources.memory` and is not memory-accounted for admission.
  Structured verdict:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T032855-p1868350-tester-unified-v1001.verdict-1.json`;
  wrapper log:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T032855-p1868350-tester-unified-v1001.log`;
  lane log:
  `/home/vscode/controller/remote-gates/rgw-20261214T032855-p1868350-tester-unified-v1001/lane.log`.
- At the start of this append, the branch was clean at `f53420a0c7a496a4f99b42b78b2af637b2cd2259`; current main
  `2c324e6925b16e5f79fc502f13a542d15d565b1d` is an ancestor of that code
  commit. N-M is closed with this durable range proof for the previous gate
  snapshot at exact round-4 HEAD `46bdb53e719b3c1fa5bd5d95bbc900b9ca1b1c5a`:

  ```text
  $ git diff --name-only fe3d6cc03fd610462d24536f6068efded9660042..46bdb53e719b3c1fa5bd5d95bbc900b9ca1b1c5a
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  EXIT=0
  ```

- No gate is claimed for the two post-gate log-only commits. No release or push
  occurred.

## 2026-12-14 — durable final code-gate-to-HEAD range proof

Immediately after first log-only commit `12aa779cec4031e33bc533bd3f40e5a01284ef5e`,
I ran this exact range command; it prints only the append-only follow-up log
(exit status 0):

```text
$ git diff --name-only f53420a0c7a496a4f99b42b78b2af637b2cd2259..HEAD
nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
exit status: 0
```

This records the pre-commit proof for this second log-only commit. It claims no
gate for either post-gate log commit.

## 2026-12-14 — Volker round-5 wording corrections (N-P, N-Q)

- **N-P — range-proof revision clarified:** the recorded command
  `git diff --name-only f53420a0c7a496a4f99b42b78b2af637b2cd2259..HEAD`
  was run with `HEAD=12aa779cec4031e33bc533bd3f40e5a01284ef5e`. Its one-path
  output proves the range through that first log-only commit, not through the
  later `94a1af94efdbef008ebd635ec9683bc8dbead134` commit. The separate
  fixed-SHA check was:

  ```text
  $ git diff --name-only f53420a0c7a496a4f99b42b78b2af637b2cd2259 94a1af94efdbef008ebd635ec9683bc8dbead134
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  exit status: 0
  ```

  This establishes that the range through `94a1af94e` contains only the
  follow-up log. The range command above was not run at `94a1af94e`.
- **N-Q — diagnostic history clarified:** the N-G diagnostic quoted in the
  round-3 dispositions was accurate at that earlier revision. N-K supersedes
  it; the current diagnostic is exactly
  `nl70_receipt_row: report row is stale; re-run with --write (instead of --check)`.
- Self-review of the complete pending diff: it appends only these corrections
  to this log. The wording matches the recorded command revision, fixed SHAs,
  and output above. `git diff --name-only` lists only this follow-up log, and
  `git diff --check` is clean. No tests or gate were run for this log-only
  correction; the caller will run the registered project gate on the integrated
  candidate.

## 2026-12-14 — integrated merge final gate evidence

- The integrated gate candidate is merge commit
  `004f117d57c02d3741c83cdaf04a5a6816d9ff64`, with parents
  `aaaa26408902dfb78adb15766280ed8db8bc5aad` and latest main
  `06be854be6a4859ae5ce6d2b7cf894338af957f9`. The main delta since
  `554ad5e9` contains only `cmru/docs/SPEC.md` (4 insertions, 3 deletions).
- The registered `nyxloom:tester-unified` gate passed at that exact candidate:
  run `rgw-20261214T041108-p2017693-tester-unified-v1001`, host `v1001`,
  explicit base `846faa9a158d8355639ce1f4f9a5951cd918e441`. The structured
  verdict records PASS, exit 0, R0 PASS, R1 PASS, 2,974/2,974 changed
  executable lines, 628/628 branches, 14 considered files, and 100.0%;
  Assay was `12.4.2.dev3083+g004f117d5`. R1 roots are `src`,
  `tools/jsonl-metrics.py`, and `tools/nl70_receipt_row.py`.
- Gate evidence:
  - Structured verdict:
    `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T041108-p2017693-tester-unified-v1001.verdict-1.json`
  - Wrapper log:
    `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T041108-p2017693-tester-unified-v1001.log`
  - Controller lane log:
    `/home/vscode/controller/remote-gates/rgw-20261214T041108-p2017693-tester-unified-v1001/lane.log`
- Source fields are kept distinct: the structured verdict records the judged
  commit, resolved explicit base, verdict, coverage, Assay version, and R1
  roots. The wrapper log records the run id and host and reports
  `slice_oom_kill_delta=0` for the host gate-slice aggregate. This is not
  per-lane memory accounting; the lane log says the lane declares no
  `resources.memory` and is not memory-accounted.
- After writing this section and before commit, the working-tree diff from the
  fixed gate SHA (covering this pending append) was:

  ```text
  $ git diff --name-only 004f117d57c02d3741c83cdaf04a5a6816d9ff64
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  exit status: 0
  ```

  `git diff --check` exited 0 with no output.
- Self-review of the complete pending diff: it appends only this evidence
  section. The merge parents, main delta, gate fields, and artifact paths match
  their recorded sources; the OOM field is scoped to the host gate-slice
  aggregate, and lane memory accounting is reported separately. The whole-tree
  command is a working-tree diff from the fixed gate SHA, not a commit-range
  comparison. The registered gate passed at `004f117d`; this log-only append
  was made after that gate and makes no code or test change. No tests or gate
  were run for this append, and the gate was not rerun.

## 2026-12-14 — round-6 corrections N-S/N-T and final integrated gate

- **N-S — complete main sync recorded.** The first-parent chain from
  `2c324e6925b16e5f79fc502f13a542d15d565b1d` through
  `c7ff29aa329441153a3dea7daf1eea46992d70ef` is, oldest first:
  `554ad5e9d` Merge releasesrc: release the checked-out commit by default,
  retain the release branch; `06be854be` docs(cmru): the S-CLI.5a title names
  the default source, not origin/main; `e87e0c1de` Merge refresh-cmd: a project
  record's refresh hint names the orchestration root (KI-233); `808e9081a`
  Merge tester-release: release paths for tester-unified, tester-unified-go and
  tester-unified-rust; `c7ff29aa3` Merge origin/main into main: the committed
  schema-2 ISO example (debian-install-v2, outside the cmru scope).

  ```text
  $ git rev-list --parents -n1 554ad5e9d7816e48356e4ec61e3a833bb3897e40
  554ad5e9d7816e48356e4ec61e3a833bb3897e40 2c324e6925b16e5f79fc502f13a542d15d565b1d 3a6567a5e4f5601ecd48e3473526b7add3443a06
  $ git diff --stat 2c324e6925b16e5f79fc502f13a542d15d565b1d 554ad5e9d7816e48356e4ec61e3a833bb3897e40
  38 files changed, 1586 insertions(+), 325 deletions(-)
  $ git diff --stat 554ad5e9d7816e48356e4ec61e3a833bb3897e40 06be854be6a4859ae5ce6d2b7cf894338af957f9
  cmru/docs/SPEC.md | 7 ++++---
  1 file changed, 4 insertions(+), 3 deletions(-)
  $ git diff --stat 06be854be6a4859ae5ce6d2b7cf894338af957f9 c7ff29aa329441153a3dea7daf1eea46992d70ef
  42 files changed, 2069 insertions(+), 142 deletions(-)
  $ git diff --stat 2c324e6925b16e5f79fc502f13a542d15d565b1d c7ff29aa329441153a3dea7daf1eea46992d70ef
  79 files changed, 3659 insertions(+), 470 deletions(-)
  $ git diff --name-only 2c324e6925b16e5f79fc502f13a542d15d565b1d c7ff29aa329441153a3dea7daf1eea46992d70ef | rg '^nyxloom/'
  no matches (rg exit 1)
  ```

  Thus the main sync includes the 38-file CMru releasesrc merge, the later
  four-in/three-out SPEC edit, then the refresh-cmd, tester-unified release, and
  debian-install-v2 schema-2 ISO updates through `c7ff29aa3`; the complete sync
  is 79 files, 3,659 insertions and 470 deletions. The Nyxloom R0 suite passed
  on the fully merged candidate and R1 remained 2,974/2,974 changed executable
  lines, so the main sync adds no judged Nyxloom executable lines.

- **N-T — exact parentage and SPEC diff-stat evidence.**

  ```text
  $ git rev-list --parents -n1 004f117d57c02d3741c83cdaf04a5a6816d9ff64
  004f117d57c02d3741c83cdaf04a5a6816d9ff64 aaaa26408902dfb78adb15766280ed8db8bc5aad 06be854be6a4859ae5ce6d2b7cf894338af957f9
  $ git diff --stat 554ad5e9d7816e48356e4ec61e3a833bb3897e40 06be854be6a4859ae5ce6d2b7cf894338af957f9
  cmru/docs/SPEC.md | 7 ++++---
  1 file changed, 4 insertions(+), 3 deletions(-)
  ```

- **Final integrated gate — supersedes the earlier `004f117d` gate as the
  final result.** Candidate `28229727c106fb643a065a26c6d624887e9ed963` has
  parents `c7d6402aa2f916150c48254cf86a9c7922b23cfa` and latest main
  `c7ff29aa329441153a3dea7daf1eea46992d70ef`. Registered run
  `rgw-20261214T043233-p2138334-tester-unified-v1001` on host `v1001`, lane
  `nyxloom:tester-unified`, used explicit base
  `846faa9a158d8355639ce1f4f9a5951cd918e441`. The structured verdict records
  PASS, exit 0, R0 PASS, R1 PASS, 2,974/2,974 changed executable lines,
  628/628 branches, 14 considered files, and 100.0%; Assay was
  `12.4.2.dev3108+g28229727c`. R1 roots are `src`,
  `tools/jsonl-metrics.py`, and `tools/nl70_receipt_row.py`.

  Gate evidence:
  - Structured verdict:
    `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T043233-p2138334-tester-unified-v1001.verdict-1.json`
  - Wrapper log:
    `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261214T043233-p2138334-tester-unified-v1001.log`
  - Controller lane log:
    `/home/vscode/controller/remote-gates/rgw-20261214T043233-p2138334-tester-unified-v1001/lane.log`

  Source fields stay distinct: the structured verdict records the judged
  commit, resolved explicit base, verdict, coverage, Assay version, and R1
  roots. The wrapper reports `slice_oom_kill_delta=0` for the host gate-slice
  aggregate. The lane declares no `resources.memory` and is not
  memory-accounted; the wrapper aggregate is not per-lane memory accounting.

- **Precommit diff evidence:** after the append was written, the required
  fixed-SHA check produced exactly this output (exit 0):

  ```text
  $ git diff --name-only 28229727c106fb643a065a26c6d624887e9ed963
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  $ git diff --check
  exit 0; no output
  ```

- **Self-review:** the appended section is limited to N-S/N-T and the final
  gate evidence requested here. The history, diff stats, parentage, and gate
  fields match the recorded commands and artifacts; no tests or gate were
  rerun for this log-only correction. No other findings remain open in this
  append.

## 2026-12-14 — round-7 corrections N-W/N-V

- **N-W — Git path proof, not a downstream filter status.** The earlier
  `git diff --name-only ... | rg '^nyxloom/'` entry recorded `rg`'s exit 1.
  That status alone cannot prove `git diff` succeeded: a failing producer can
  also leave `rg` with no matches. The direct Git pathspec command below is the
  authoritative proof that this main-sync range has no `nyxloom/` paths:

  ```text
  $ git diff --name-only 2c324e6925b16e5f79fc502f13a542d15d565b1d c7ff29aa329441153a3dea7daf1eea46992d70ef -- nyxloom
  [no output]
  exit status: 0
  ```

- **N-V — exact merge parentage and ancestry.** The first command proves the
  remote `origin/main` tip `a1671360f1f54f421ffe708e9feec47842bda109` is a
  parent of `c7ff29aa329441153a3dea7daf1eea46992d70ef`. The second proves the
  final gate candidate `28229727c106fb643a065a26c6d624887e9ed963` has the
  branch tip and latest local main as its parents. The third directly verifies
  that the remote tip is an ancestor of that main tip.

  ```text
  $ git rev-list --parents -n1 c7ff29aa329441153a3dea7daf1eea46992d70ef
  c7ff29aa329441153a3dea7daf1eea46992d70ef 808e9081a3385dc197d536528cd779487dc55c62 a1671360f1f54f421ffe708e9feec47842bda109
  exit status: 0

  $ git rev-list --parents -n1 28229727c106fb643a065a26c6d624887e9ed963
  28229727c106fb643a065a26c6d624887e9ed963 c7d6402aa2f916150c48254cf86a9c7922b23cfa c7ff29aa329441153a3dea7daf1eea46992d70ef
  exit status: 0

  $ git merge-base --is-ancestor a1671360f1f54f421ffe708e9feec47842bda109 c7ff29aa329441153a3dea7daf1eea46992d70ef
  [no output]
  exit status: 0
  ```

- **Precommit diff evidence:** after this append, the required fixed-SHA check
  produced exactly this output (exit 0):

  ```text
  $ git diff --name-only 28229727c106fb643a065a26c6d624887e9ed963
  nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
  $ git diff --check
  exit 0; no output
  ```

- **Self-review:** this append records the producer's successful empty
  pathspec result and all three parentage/ancestry command results with their
  statuses. The claims match those outputs; it changes no code or tests and
  leaves the prior N-S/N-T section untouched. No tests or gate were run or
  rerun for this log-only correction.

## 2026-12-14 — N-X wording clarification

- **N-V — “branch tip” is time-relative.** In that entry, “branch tip” means the integration branch tip at merge time, `c7d6402aa2f916150c48254cf86a9c7922b23cfa`, not the later final-review HEAD, `f64c21e4ba9becdbc28b159df95789e3a898442c`. The recorded parent output for merge `28229727c106fb643a065a26c6d624887e9ed963` proves the distinction: its first parent is `c7d6402aa2f916150c48254cf86a9c7922b23cfa`. The later heads `a6ca462dd57f9c96df8198f06dd052cfe9ff7d0a` and `f64c21e4ba9becdbc28b159df95789e3a898442c` add only the two log-only commits.
