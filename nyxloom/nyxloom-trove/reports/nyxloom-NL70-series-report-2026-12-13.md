# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Prior reviewed report snapshot head: `40dc54e50893acfbd1e8aa8da2aac1682d19e24b`
(2026-12-13). The implementation receipt/code candidate is
`b2da96eb5ce1c2934811b6909ce8f25f66cd26ed`.

The committed implementation-gate receipt is
`rgw-20261213T205203-p731058-tester-unified-v1001` at candidate
`b2da96eb5ce1c2934811b6909ce8f25f66cd26ed` (R0/R1 PASS). The merged
integration gate also passed at `9d320ea9611d68cd8b004affae999701a4fee2eb`;
that integration head includes the current `main` sync.

The Volker review of snapshot `40dc54e50893acfbd1e8aa8da2aac1682d19e24b`
returned **PASS with no blocking findings** and identified non-blocking
follow-ups, recorded below. As of that snapshot, the main sync is present on
the integration branch; local fast-forward into `main` and worktree cleanup
remain pending. No push or release has occurred.

Post-receipt validation run
`rgw-20261213T210440-p764558-tester-unified-v1001` at tested commit
`b9a65fbee83ffa4cb41f03cdbffafb080647ea42` failed R0 on the stale assay-version
assertion; R1 passed at 2,841/2,841 changed lines and 590/590 branches (100.0%).
It remains a historical failure and does not replace the successful committed
receipt. The corrected post-receipt validation later passed at
`30124c0ed5c33481992003f7748f3fa5e50dfd3b`; the merged integration gate is
recorded above. Estate R3 means canary rejection; R3 was not run. This report
refresh does not claim a gate for its own changes.

## Result

NL-70 adds a content-free session-family usage view for parent, subagent, and
Codex session rows, with token, cost, context-growth, compaction, model, and day
summaries. It shares JSONL reading with the existing extract and metrics paths,
handles incremental transcripts, and provides text, JSON, CSV, and Markdown
output.

## Review and follow-up disposition

The earlier Pi Open Design Volker series review returned **PASS with no blockers
and seven LOW/NIT findings** at candidate
`eef666dcecdd3c228071e6c8c1c9147b007caf9e`, against base
`846faa9a158d8355639ce1f4f9a5951cd918e441`. Its report is
`/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-series-review-2026-12-13-volker.md`.
The saved review markers are `.route=deepseek-pi-volker`, `.mode=review`, and
`.done=EXIT=0 OUTCOME=SUCCESS`. The separate caller invocation receipt is
`/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-series-review-2026-12-13-volker.invocation.txt`;
it records explicit caller inputs `PI_MODEL=deepseek-v4.1-flash-eco` and
`PI_THINKING=high`. The markers themselves do not record model or thinking.

| Finding | Resolution |
|---|---|
| F-1 — terminology could confuse the post-gate comparison with canary rejection. | R3 is reserved for canary rejection. This report and new log entries call the separate comparison a post-gate judged-path proof. Canary-rejection R3 was not run. |
| F-2 — the latest proof was external only. | The prior post-`eef666dce` controller observation is `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-route-proof-correction2-luna-20261213.last.txt`. The fresh post-`cde084` proof is recorded in the follow-up log's “2026-12-13 — post-refresh judged-path proof” entry. |
| F-3 — `considered=12` was described as a line-scope quantity. | The structured verdict counts 12 changed source files as considered. `mode=changed_lines` applies the R1 judgment to changed lines within those files. |
| F-4 — README metadata wording omitted promotion of a usage-bearing duplicate. | At `cde084cd`, the README says that when the first copy has no usage, a later first usage-bearing copy is promoted and supplies the reported metadata. |
| F-5 — the inspected commit-body list was too broad and incomplete. | The inspection covers only `256ef7b6`, `dc50f1c28`, `d70cd6103`, `9da7b035`, `0905c491`, `fdd2c698`, `d6e3c447d`, and `eef666dce`; their messages contain no `Implementation-Route` trailer. This is not an audit of the full 111-commit range. Route comes from saved invocation records and is never inferred from `Co-Authored-By`. |
| F-6 — schema values could ship without being documented. | The updated oracle requires one marked enum block in the session-family README and compares it exactly with a deterministic rendering of every string-enum JSON Pointer and value derived from the schema. The earlier gate at `cde084cd` covered the previous membership oracle; the registered gate at `5557870543f96ae0b88cd0259cd6d96fb5c0c976` covered the stronger check. |
| F-7 — compatibility boundaries were undocumented. | The README compatibility paragraphs and schema-documentation test landed at gated commit `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`; `8aa20441b2d521a08976bfb8f66ed4809b2f8a4a` changed `docs/AGENT-INFRA-FACTS.md` and `nyxloom/CHANGES.md`; the NL-96 boundary-policy clarification landed at `40fd6edac5f02516a90f6f048db6ecd2e29e90f4`. These are documentation/backlog clarifications; no behavior change is claimed. |

F-1 through F-3 and F-5 are corrected in this report and its appended log
entry. F-4 was addressed by the README change at
`cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`. The earlier membership-based F-6
oracle also landed there; the exact schema-derived enum-block check was added
in the close-out and passed under the registered gate at
`5557870543f96ae0b88cd0259cd6d96fb5c0c976`, and the final gate at
`7aa1d28384864382711bf48469802c8467a8d789` passed the same registered suite.
F-7's README compatibility paragraphs and schema-documentation test landed at
`cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`; `8aa20441b2d521a08976bfb8f66ed4809b2f8a4a`
changed `docs/AGENT-INFRA-FACTS.md` and `nyxloom/CHANGES.md`; the NL-96
boundary-policy clarification landed at
`40fd6edac5f02516a90f6f048db6ecd2e29e90f4`. Details for the prior L1-L4 and
LOW-1/2/3 closure rounds remain in the append-only follow-up log under
“2026-12-13 — Volker low-follow-up fixes and refreshed receipt” and
“2026-12-13 — final gate and Volker recheck preparation.”

## Final-close-out review and traceability

The final-close-out Volker review at candidate
`66168c3e66ddd1ce13d99578d0a0bccf95718b7e` returned **PASS with no blockers**.
It identified LOW-2, NIT-3/NIT-4/NIT-5, and three design recommendations. Its
complete review is
`/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-closeout-review-2026-12-13-volker.md`.

| Review item | Resolution | Exact files and implementation commits |
|---|---|---|
| LOW-2 | Appended a correction naming the historical coverage wording that refers to changed-line and changed-branch totals. | `nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`; `dba0a52d8`. |
| NIT-3, NIT-4, NIT-5 | Replaced moving log references with dated headings; made mixed/non-string enums fail closed; named the receipt coverage object as `claims[1].coverage.*`. | `nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`, `src/nyxloom/session_extract/usage/enum_docs.py`, `tests/test_usage_documentation.py`; `dba0a52d8`. |
| Recommendation 1 | Committed the gate excerpt and generated its marked report row from the JSON; `7aa1d2838` refined the receipt row and its oracle. | `nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json`, `nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`, `tests/test_usage_documentation.py`; `dba0a52d8`, `7aa1d2838`. |
| Recommendation 2 | Added the schema-derived enum block generator and README regeneration command; `7aa1d2838` added the end-marker boundary guard and refusal oracle. | `src/nyxloom/session_extract/usage/enum_docs.py`, `src/nyxloom/session_extract/README.md`, `tests/test_usage_documentation.py`; `dba0a52d8`, `7aa1d2838`. |
| Recommendation 3 | Declared the package README as the complete schema inventory and bounded the adopter-doc scope. | `src/nyxloom/session_extract/README.md`, `nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`, `tests/test_usage_documentation.py`; `dba0a52d8`. |

### `28a5650` implementation-review findings and recommendations

The table preserves the finding labels from the review at
`28a56508f0e25967aa90e07e0fed64e7056ced8d`. The LOW-3 label here refers to
coverage wording; the later integrated review's LOW-3 is the run-619 disclosure.

| Review item | Resolution | Exact files and known implementation commits |
|---|---|---|
| LOW-2 | Appended the correction that historical coverage totals are changed-line and changed-branch totals, not whole-project coverage. | `nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`; `dba0a52d8`. |
| NIT-3 | Replaced moving line references with dated follow-up headings. | `nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`, `nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`; `dba0a52d8`. |
| NIT-4 | Made enum generation refuse non-array and mixed/non-string values, with behavioral coverage. | `src/nyxloom/session_extract/usage/enum_docs.py`, `tests/test_usage_documentation.py`; `dba0a52d8`. |
| NIT-5 | Identified the coverage fields as `claims[1].coverage.*`. | `nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`; `dba0a52d8`. |
| LOW-3 (coverage label) | Changed the generated row to call `pct` combined line+branch coverage. | `tests/test_usage_documentation.py`, `nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`; `b843bfc1a`. |
| LOW-E | Moved the renderer to a standalone tool and tested updater behavior with temporary receipt and report files. The product suite still reads the committed receipt and checks the committed report row through the default-path test, so a docs-only row edit can fail R0. | `tools/nl70_receipt_row.py`, `tests/test_usage_documentation.py`, this report and the follow-up log; `30124c0ed` records the earlier post-gate comparison, which this follow-up supersedes. |
| NIT-B | Added the fused-start refusal and oracle; this follow-up also accepts trailing horizontal whitespace while still refusing fused content. | `src/nyxloom/session_extract/usage/enum_docs.py`, `tests/test_usage_documentation.py`; `b843bfc1a`, plus this follow-up. |
| NIT-C | Reworded the package README to say adopter docs point to the full inventory and may summarize common codes. | `src/nyxloom/session_extract/README.md`; `b843bfc1a`. |
| NIT-D | Added `assay_version` to the committed receipt and bound it to the receipt commit. The assertion stopped pinning the exact version/prefix length at `b2da96eb5`; the receipt was refreshed for candidate `b2da96eb5` at `7528c3e18`, and `30124c0ed` corrected the follow-up oracle. | `nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json`, `tests/test_usage_documentation.py`; `b843bfc1a`, `b2da96eb5`, `7528c3e18`, `30124c0ed`. |
| NIT-F | Clarified that the committed excerpt is durable while raw historical logs and verdicts are in removable run artifacts. | `nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`; `b843bfc1a`, plus this follow-up. |
| NIT-G | Named the reviewed report snapshot and distinguished the implementation receipt/code candidate from the merged integration gate head. The report-status correction at `619185bd0` is historical; this refresh records the `40dc54e` review and `9d320ea` gate explicitly. | `nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`; `b843bfc1a`, `619185bd0`, plus this follow-up. |
| NIT-H | Reduced repeated gate and review status prose; this refresh consolidates the current snapshot facts and removes stale pending claims. | `nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`; `b843bfc1a`, plus this follow-up. |
| NIT-I | Moved the canonical-inventory paragraph so the inventory heading introduces the generated block, then separated it from the preceding paragraph. | `src/nyxloom/session_extract/README.md`; `b843bfc1a`, plus this follow-up. |
| NIT-J | Added traceability for the `66168c3e` review and this `28a5650` review while preserving the earlier table. | `nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`; `b843bfc1a`, plus this follow-up. |
| Recommendation 1 | Committed the gate excerpt and generated its report row; the optional verdict digest was not adopted. This follow-up moves rendering/check/write behavior to the standalone tool; the product suite reads only the committed receipt and tests updater behavior with temporary files. | `nyxloom/tools/nl70_receipt_row.py`, `nyxloom/tests/test_usage_documentation.py`, receipt JSON and series report; `b843bfc1a`, plus this follow-up. |
| Recommendation 2 | Added schema-derived enum rendering and README regeneration/check commands; the post-gate proof is now specified as a whole-tree comparison allowing only the append-only log. | `src/nyxloom/session_extract/usage/enum_docs.py`, `src/nyxloom/session_extract/README.md`, `tests/test_usage_documentation.py`, this report and the follow-up log; `dba0a52d8`, `7aa1d2838`, plus this follow-up. |
| Recommendation 3 and `--check` addendum | Kept the documented fail-closed enum policy and added a non-writing freshness check. | `src/nyxloom/session_extract/README.md`, `src/nyxloom/session_extract/usage/enum_docs.py`, `tests/test_usage_documentation.py`; `b843bfc1a`. |

### Integrated-review follow-up dispositions for the `40dc54e` snapshot

| Review item | Resolution in this follow-up | Exact files or evidence |
|---|---|---|
| LOW-1 | Names `40dc54e` as the prior reviewed report snapshot, `b2da96eb5` as the implementation receipt/code candidate, and the merged integration gate PASS at `9d320ea`, which includes the current `main` sync. The `40dc54e` Volker review was PASS with no blockers and found non-blocking follow-ups. Main fast-forward and worktree cleanup remained pending at that snapshot. | This report and the append-only follow-up log; gate and review details remain historical records. |
| LOW-2 | Replaces the five-path whitelist with `git diff --name-only <gate-head>` after the final gate; require the sole output to be the append-only follow-up log. The five-path proof was narrower and is superseded for final close-out. | This report and the append-only follow-up log; the command must be run after the next gate, so no new proof is claimed here. |
| LOW-3 | States that the failed run-619 assertion compared receipt version `12.4.2.dev3027+g7aa1d2838` with required suffix `+g7aa1d28384`; the assessor version `12.4.2.dev3031+g619185bd0` was separate. The historical run remains a failure. | This report's run-619 row and the appended log correction. |
| NIT-1 / NIT-2 | Separates the enum-inventory paragraph and documents `enum_docs --check` exit 2 for invalid/unreadable inputs or malformed markers. | `src/nyxloom/session_extract/README.md`. |
| NIT-3 / NIT-4 / NIT-5 | Requires one terminal `+g` hex suffix of at least seven characters with no fixed version or length; retains the intentional percentage-format assertion for renderer output and removes the argparse wording assertion, retaining behavioral checks. | `tests/test_usage_documentation.py`. |
| NIT-6 | Allows horizontal whitespace after the enum START marker before the line ending, rewrites it canonically, and still rejects fused non-whitespace content. | `src/nyxloom/session_extract/usage/enum_docs.py`, `tests/test_usage_documentation.py`. |
| NIT-7 | States that the committed receipt excerpt is durable while raw historical logs/verdicts are in gitignored, disposable `artifacts/` and may be removed. | This report's Verification table heading. |
| NIT-8 | Adds item-by-item traceability for the `28a5650` findings and recommendations while retaining the `66168c3e` table. | This report's two review traceability tables. |
| Design recommendation 1 | Moves the row renderer and report updater into `tools/nl70_receipt_row.py`; updater behavior uses temporary report/receipt files, but `test_nl70_receipt_row_default_paths_and_report_are_current` checks the committed report with default paths. A stale docs-only marked row can fail R0, so refresh the marked row before the final gate. The controller also checks the actual report with `python tools/nl70_receipt_row.py --check`. | `tools/nl70_receipt_row.py`, `tests/test_usage_documentation.py`; this report's Verification table remains unchanged. |
| Design recommendation 2 | Uses a whole-tree post-gate comparison and permits only the append-only follow-up log to differ from the gate head. | The post-gate whole-tree proof for `fe3d6cc03fd610462d24536f6068efded9660042` is recorded in the append-only follow-up log. This report is a dated snapshot and makes no claim about later gates. |

Earlier Volker review rounds remain historical: the high follow-up review at
`9609837742562c5a1aa9bc945dee6c3f1b2ef528` returned PASS with no blockers and
four LOW follow-ups, addressed at `256ef7b6`; the recheck at
`9da7b03509d8bc9f1571a0c4c44b65fb9ea472b6` returned PASS with no blockers and
three LOW findings. Its README wording follow-up was included in the later
gated code head `cde084cd`. The separate text-safety design work remains in
[NL-96](../backlog/NL-96-shared-text-boundary-sanitization.md), alongside
NL-93 and NL-95; these are follow-on backlog items, not NL-70 blockers.

## Verification

| Receipt | Result and scope | Evidence (the committed excerpt is durable; raw historical logs and verdicts live in gitignored, disposable `artifacts/` and may be removed) |
|---|---|---|
|<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW --> `rgw-20261213T205203-p731058-tester-unified-v1001` at commit `b2da96eb5ce1c2934811b6909ce8f25f66cd26ed` on `v1001`, lane `tester-unified` | `PASS`, exit `0`; base `846faa9a158d8355639ce1f4f9a5951cd918e441`; R0 `PASS` / R1 `PASS`; R1 `changed_lines`: 2,841/2,841 changed executable lines, 590/590 branches in that judgment, 100.0% combined line+branch coverage, 13 changed source files; scope `S1`; slice OOM-kill event delta `0` | `nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json`; `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T205203-p731058-tester-unified-v1001.log`; `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T205203-p731058-tester-unified-v1001.verdict-1.json`; `/home/vscode/controller/remote-gates/rgw-20261213T205203-p731058-tester-unified-v1001/artifacts/` <!-- END NL-70 TESTER-UNIFIED RECEIPT ROW -->|
| Historical failed attempt (run 210440; second historical failed validation, not a passing receipt) | `rgw-20261213T210440-p764558-tester-unified-v1001` at tested commit `b9a65fbee83ffa4cb41f03cdbffafb080647ea42`; overall `FAIL`, exit `1`; R0 failed only `test_nl70_tester_unified_receipt_row_matches_json_excerpt_exactly` because the test pinned historical `assay_version=12.4.2.dev3027+g7aa1d2838` while the committed receipt contains `12.4.2.dev3032+gb2da96eb5`; R1 `PASS`, 2,841/2,841 changed lines and 590/590 branches (100.0%); verdict `assay_version=12.4.2.dev3034+gb9a65fbee`. The b2da implementation receipt above remains the committed successful receipt. A corrected post-receipt validation later passed at `30124c0ed5c33481992003f7748f3fa5e50dfd3b`; the merged integration gate then passed at `9d320ea9611d68cd8b004affae999701a4fee2eb`. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T210440-p764558-tester-unified-v1001.verdict-1.json`. |
| Historical failed attempt (run 619; not the latest run or a passing receipt) | `rgw-20261213T204135-p703656-tester-unified-v1001` at report-status commit `619185bd049f617964ad56e7215c24e45634ee0f`; overall `FAIL`, exit `1`; R0 failed only `test_nl70_tester_unified_receipt_row_matches_json_excerpt_exactly`; R1 `PASS`, 2,841/2,841 changed lines and 590/590 branches (100.0%); the assertion compared committed receipt version `12.4.2.dev3027+g7aa1d2838` with required suffix `+g7aa1d28384`. The separate gate assessor version was `12.4.2.dev3031+g619185bd0`; it was not the compared receipt value. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T204135-p703656-tester-unified-v1001.verdict-1.json`; `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T204135-p703656-tester-unified-v1001.log`. |
| Historical gated code head `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920` | Earlier registered lane `tester-unified` run `rgw-20261213T174523-p230284-tester-unified-v1001` on host `v1001`; verdict `commit=cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`, base `846faa9a158d8355639ce1f4f9a5951cd918e441`, R0/R1 PASS and exit 0. Its `judgment.r1.mode=changed_lines`, `coverage.considered=12`, `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, `coverage.branches_total=550`, and `coverage.pct=100.0` are changed-line and changed-branch totals, not whole-project or whole-measured coverage. | Wrapper log: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.log` (field `slice_oom_kill_delta=0`); structured verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.verdict-1.json`. |
| Historical code head `fdd2c6983afdfc862bc316ea68209497e9aba4f2` | Earlier registered run `rgw-20261213T163407-p37454-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, and `coverage.branches_total=550`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.verdict-1.json`. |
| Historical code head `5c11ea50e5084ed465f40c204c87a6d66be96000` | Earlier run `rgw-20261213T144019-p3343750-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, and `coverage.branches_total=550`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.verdict-1.json`. |
| Historical code head `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03` | Earlier run `rgw-20261213T141213-p2967459-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2729`, `coverage.executable=2729`, `coverage.branches_covered=552`, and `coverage.branches_total=552`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.verdict-1.json`. |

Here `coverage.*` is shorthand for the R1 claim object's JSON path
`claims[1].coverage.*` in the committed excerpt and original verdict.
`covered`/`executable` and branch counts describe the changed-line judgment;
`pct` is combined line+branch coverage, not whole-project coverage. The
registered gate declares and reports R0/R1 only.

### Required whole-tree post-gate proof for final close-out

After the final `tester-unified` gate, run `git diff --name-only <gate-head>`.
The only permitted output is the append-only file
`nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`.
This whole-tree comparison covers every suite fixture and judged path without
maintaining a path whitelist. The earlier five-path proof was narrower than
the suite's full fixture surface; this whole-tree check supersedes it for final
close-out. Record the command and exact output in the follow-up log. No proof
for a gate run after this report refresh is claimed here.

## Route and integration status

For the Volker review at `eef666dce`, the saved markers are
`.route=deepseek-pi-volker`, `.mode=review`, and
`.done=EXIT=0 OUTCOME=SUCCESS`. They identify route, mode, and completion, but
do not record model or thinking. The separate caller invocation receipt named
above records explicit inputs `PI_MODEL=deepseek-v4.1-flash-eco` and
`PI_THINKING=high`.

For the README and schema-documentation test changes at `cde084cd`, the saved
Codex run markers are `.route=luna` and
`.done=EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`, in
`/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-review-fixes-doc-test-luna-20261213.route`
and
`/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-review-fixes-doc-test-luna-20261213.done`.
These markers establish that run's route and recorded effort. Route claims in
this report use saved invocation records, never `Co-Authored-By` trailers.

The focused Volker recheck at `096e46616b09fa89e744b79759da32a37629b356`,
the final-close-out review at `66168c3e66ddd1ce13d99578d0a0bccf95718b7e`,
and the implementation review at `28a56508f0e25967aa90e07e0fed64e7056ced8d`
are historical. The latest review and merged integration gate for this snapshot
are stated at the top. As of the snapshot, fast-forwarding local `main` and
cleaning up the two NL-70 worktrees remain pending. No push or release has
occurred.
