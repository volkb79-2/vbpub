# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Implementation candidate (registered tester-unified PASS; the latest Volker review predates it):
`b2da96eb5ce1c2934811b6909ce8f25f66cd26ed`

Committed implementation-gate receipt; this report is a status snapshot before
the separate post-receipt validation:
`rgw-20261213T205203-p731058-tester-unified-v1001` at implementation candidate
`b2da96eb5ce1c2934811b6909ce8f25f66cd26ed` (R0/R1 PASS).

Latest completed Volker review remains PASS with no blockers at candidate
`28a56508f0e25967aa90e07e0fed64e7056ced8d`; a final recheck of the current
receipt/report state is pending.

Historical failed attempt `rgw-20261213T204135-p703656-tester-unified-v1001`
ran at report-status commit `619185bd049f617964ad56e7215c24e45634ee0f`.
R0 failed only `test_nl70_tester_unified_receipt_row_matches_json_excerpt_exactly`
on the now-corrected fixed-length hash assertion; R1 passed at 100.0% changed-line
and branch coverage (2,841/2,841 lines and 590/590 branches). It remains a
historical failed attempt, not the latest run or a passing receipt.

Status snapshot as of 2026-12-13: implementation candidate
`b2da96eb5ce1c2934811b6909ce8f25f66cd26ed` passed registered
`tester-unified` at R0 and R1. Post-receipt validation run
`rgw-20261213T210440-p764558-tester-unified-v1001` at tested commit
`b9a65fbee83ffa4cb41f03cdbffafb080647ea42` failed R0 only because the receipt-row
test still pinned the historical assay version; R1 passed at 2,841/2,841 changed
lines and 590/590 branches (100.0%). The verdict reported
`assay_version=12.4.2.dev3034+gb9a65fbee`. The committed implementation receipt
remains the successful `b2da96eb5ce1c2934811b6909ce8f25f66cd26ed` run above; a
corrected post-receipt validation rerun and final Volker recheck remain pending.
This follow-up changes the test oracle and status evidence; no production code
changed. Estate R3 means canary rejection; R3 canary rejection was not run. No
tests or gates were run for this report update.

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

Earlier Volker review rounds remain historical: the high follow-up review at
`9609837742562c5a1aa9bc945dee6c3f1b2ef528` returned PASS with no blockers and
four LOW follow-ups, addressed at `256ef7b6`; the recheck at
`9da7b03509d8bc9f1571a0c4c44b65fb9ea472b6` returned PASS with no blockers and
three LOW findings. Its README wording follow-up was included in the later
gated code head `cde084cd`. The separate text-safety design work remains in
[NL-96](../backlog/NL-96-shared-text-boundary-sanitization.md), alongside
NL-93 and NL-95; these are follow-on backlog items, not NL-70 blockers.

## Verification

| Receipt | Result and scope | Evidence (current excerpt committed; historical raw logs/verdicts remain run-scoped under artifacts) |
|---|---|---|
|<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW --> `rgw-20261213T205203-p731058-tester-unified-v1001` at commit `b2da96eb5ce1c2934811b6909ce8f25f66cd26ed` on `v1001`, lane `tester-unified` | `PASS`, exit `0`; base `846faa9a158d8355639ce1f4f9a5951cd918e441`; R0 `PASS` / R1 `PASS`; R1 `changed_lines`: 2,841/2,841 changed executable lines, 590/590 branches in that judgment, 100.0% combined line+branch coverage, 13 changed source files; scope `S1`; slice OOM-kill event delta `0` | `nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json`; `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T205203-p731058-tester-unified-v1001.log`; `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T205203-p731058-tester-unified-v1001.verdict-1.json`; `/home/vscode/controller/remote-gates/rgw-20261213T205203-p731058-tester-unified-v1001/artifacts/` <!-- END NL-70 TESTER-UNIFIED RECEIPT ROW -->|
| Historical failed attempt (run 210440; second historical failed validation, not a passing receipt) | `rgw-20261213T210440-p764558-tester-unified-v1001` at tested commit `b9a65fbee83ffa4cb41f03cdbffafb080647ea42`; overall `FAIL`, exit `1`; R0 failed only `test_nl70_tester_unified_receipt_row_matches_json_excerpt_exactly` because the test pinned historical `assay_version=12.4.2.dev3027+g7aa1d2838` while the committed receipt contains `12.4.2.dev3032+gb2da96eb5`; R1 `PASS`, 2,841/2,841 changed lines and 590/590 branches (100.0%); verdict `assay_version=12.4.2.dev3034+gb9a65fbee`. The b2da implementation receipt above remains the committed successful receipt; the corrected post-receipt validation needs a rerun. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T210440-p764558-tester-unified-v1001.verdict-1.json`. |
| Historical failed attempt (run 619; not the latest run or a passing receipt) | `rgw-20261213T204135-p703656-tester-unified-v1001` at report-status commit `619185bd049f617964ad56e7215c24e45634ee0f`; overall `FAIL`, exit `1`; R0 failed only `test_nl70_tester_unified_receipt_row_matches_json_excerpt_exactly`; R1 `PASS`, 2,841/2,841 changed lines and 590/590 branches (100.0%); `assay_version=12.4.2.dev3031+g619185bd0`. The R0 cause was the test's fixed 10-character hash assumption, while this valid suffix has 9 characters. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T204135-p703656-tester-unified-v1001.verdict-1.json`; `/workspaces/vbpub/artifacts/release-program-20261213T204135-p703656-tester-unified-v1001.log`. |
| Historical gated code head `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920` | Earlier registered lane `tester-unified` run `rgw-20261213T174523-p230284-tester-unified-v1001` on host `v1001`; verdict `commit=cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`, base `846faa9a158d8355639ce1f4f9a5951cd918e441`, R0/R1 PASS and exit 0. Its `judgment.r1.mode=changed_lines`, `coverage.considered=12`, `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, `coverage.branches_total=550`, and `coverage.pct=100.0` are changed-line and changed-branch totals, not whole-project or whole-measured coverage. | Wrapper log: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.log` (field `slice_oom_kill_delta=0`); structured verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.verdict-1.json`. |
| Historical code head `fdd2c6983afdfc862bc316ea68209497e9aba4f2` | Earlier registered run `rgw-20261213T163407-p37454-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, and `coverage.branches_total=550`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.verdict-1.json`. |
| Historical code head `5c11ea50e5084ed465f40c204c87a6d66be96000` | Earlier run `rgw-20261213T144019-p3343750-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, and `coverage.branches_total=550`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.verdict-1.json`. |
| Historical code head `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03` | Earlier run `rgw-20261213T141213-p2967459-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2729`, `coverage.executable=2729`, `coverage.branches_covered=552`, and `coverage.branches_total=552`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.verdict-1.json`. |

Here `coverage.*` is shorthand for the R1 claim object's JSON path
`claims[1].coverage.*` in the committed excerpt and original verdict.
`covered`/`executable` and branch counts describe the changed-line judgment;
`pct` is combined line+branch coverage, not whole-project coverage. The
registered gate declares and reports R0/R1 only.

### Required post-gate path proof for this lane

The existing post-gate proof at `7aa1d28384864382711bf48469802c8467a8d789`
compares only `nyxloom/src`, `nyxloom/tests`, and `nyxloom/tools`. That
code-only comparison is insufficient now because
`test_nl70_tester_unified_receipt_row_matches_json_excerpt_exactly` reads the
series report and receipt excerpt as fixtures. After the controller runs the
final post-receipt `tester-unified` gate, its proof must compare those judged
paths plus both fixture paths:
`nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md` and
`nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json`.
The controller will append the exact command outputs to the follow-up log and
confirm all five paths remain unchanged afterward. No post-receipt proof for
the current implementation candidate
`b843bfc1a138125076b751be6e1278371571e561` is claimed here.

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

The prior focused Volker recheck returned PASS with no blockers at candidate
`096e46616b09fa89e744b79759da32a37629b356`. The final-close-out review then
returned PASS with no blockers at candidate
`66168c3e66ddd1ce13d99578d0a0bccf95718b7e`. The latest completed Volker review
remains PASS with no blockers at candidate
`28a56508f0e25967aa90e07e0fed64e7056ced8d`. Implementation candidate
`b2da96eb5ce1c2934811b6909ce8f25f66cd26ed` passed the registered gate recorded
above; that gate preceded this receipt/report refresh. The historical registered
attempt at report-status commit `619185bd049f617964ad56e7215c24e45634ee0f`
failed R0 on the now-corrected fixed-length receipt hash assertion and passed
R1. The committed implementation-gate receipt above remains
`rgw-20261213T205203-p731058-tester-unified-v1001` at
`b2da96eb5ce1c2934811b6909ce8f25f66cd26ed` (R0/R1 PASS). The post-receipt
`tester-unified` validation failed at
`rgw-20261213T210440-p764558-tester-unified-v1001` on the stale exact
assay-version assertion; the corrected rerun and final Volker recheck remain
pending as of this report snapshot. Main sync, local feature merge, and cleanup
of the two NL-70 worktrees remain pending. No push or release has occurred.
