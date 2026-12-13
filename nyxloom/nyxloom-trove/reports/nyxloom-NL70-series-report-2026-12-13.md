# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Latest completed tester-unified gate code head:
`5557870543f96ae0b88cd0259cd6d96fb5c0c976`

That receipt is the latest completed registered `nyxloom:tester-unified` gate
and records R0/R1 PASS. Estate R3 means canary rejection; **R3 canary rejection
was not run** for this series. A separate post-gate judged-path comparison is
not R3 evidence. The prior focused Volker recheck of candidate
`096e46616b09fa89e744b79759da32a37629b356` against delta base
`eef666dcecdd3c228071e6c8c1c9147b007caf9e` returned PASS with no blockers.
The subsequent final-close-out review of candidate
`66168c3e66ddd1ce13d99578d0a0bccf95718b7e` also returned PASS with no blockers
and identified LOW-2, NIT-3/NIT-4/NIT-5, and three design recommendations. This
implementation commit follows `66168c3e`; it addresses those items and is
awaiting a new controller gate and Volker review. No gate or review is claimed
for this implementation commit. Main sync, local feature merge, and
cleanup of the two NL-70 worktrees remain pending. No push or release has
occurred.

## Result

NL-70 adds a content-free session-family usage view for parent, subagent, and
Codex session rows, with token, cost, context-growth, compaction, model, and day
summaries. It shares JSONL reading with the existing extract and metrics paths,
handles incremental transcripts, and provides text, JSON, CSV, and Markdown
output. The latest completed gate passed R0 and R1 at code head
`5557870543f96ae0b88cd0259cd6d96fb5c0c976`, before this implementation
commit. The canary-rejection R3 level was not run and is not claimed. This
implementation commit awaits its controller gate and Volker review.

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
| F-6 — schema values could ship without being documented. | The updated oracle requires one marked enum block in the session-family README and compares it exactly with a deterministic rendering of every string-enum JSON Pointer and value derived from the schema. The earlier gate at `cde084cd` covered the previous membership oracle; the final registered gate at `5557870543f96ae0b88cd0259cd6d96fb5c0c976` covered the stronger check. |
| F-7 — compatibility boundaries were undocumented. | The README compatibility paragraphs and schema-documentation test landed at gated commit `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`; `8aa20441b2d521a08976bfb8f66ed4809b2f8a4a` changed `docs/AGENT-INFRA-FACTS.md` and `nyxloom/CHANGES.md`; the NL-96 boundary-policy clarification landed at `40fd6edac5f02516a90f6f048db6ecd2e29e90f4`. These are documentation/backlog clarifications; no behavior change is claimed. |

F-1 through F-3 and F-5 are corrected in this report and its appended log
entry. F-4 was addressed by the README change at
`cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`. The earlier membership-based F-6
oracle also landed there; the exact schema-derived enum-block check was added
in the close-out and passed under the registered gate at
`5557870543f96ae0b88cd0259cd6d96fb5c0c976`.
F-7's README compatibility paragraphs and schema-documentation test landed at
`cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`; `8aa20441b2d521a08976bfb8f66ed4809b2f8a4a`
changed `docs/AGENT-INFRA-FACTS.md` and `nyxloom/CHANGES.md`; the NL-96
boundary-policy clarification landed at
`40fd6edac5f02516a90f6f048db6ecd2e29e90f4`. Details for the prior L1-L4 and
LOW-1/2/3 closure rounds remain in the append-only follow-up log under
“2026-12-13 — Volker low-follow-up fixes and refreshed receipt” and
“2026-12-13 — final gate and Volker recheck preparation.”

## Final-close-out review and implementation follow-up

The final-close-out Volker review at candidate
`66168c3e66ddd1ce13d99578d0a0bccf95718b7e` returned **PASS with no blockers**.
It identified LOW-2, NIT-3/NIT-4/NIT-5, and three design recommendations; its
complete review is
`/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-final-closeout-review-2026-12-13-volker.md`.
This implementation update follows that reviewed candidate and addresses each
item. The implementation candidate in this update has not yet received a
controller gate or a subsequent Volker review.

The package README is the canonical complete inventory of the schema's string
enums. `docs/CONSUMERS.md` points readers to that README for usage issue-code
meanings; the schema oracle intentionally checks this single inventory and
does not search for duplicate vocabulary in adopter guides.

The fixes add an enum-block regeneration CLI, fail closed on mixed enum values,
and bind the report's latest completed gate row to a committed JSON excerpt.
They also replace moving log line references with dated section headings. This
task did not run tests or a gate.

Earlier Volker review rounds remain historical: the high follow-up review at
`9609837742562c5a1aa9bc945dee6c3f1b2ef528` returned PASS with no blockers and
four LOW follow-ups, addressed at `256ef7b6`; the recheck at
`9da7b03509d8bc9f1571a0c4c44b65fb9ea472b6` returned PASS with no blockers and
three LOW findings. Its README wording follow-up was included in the later
gated code head `cde084cd`. The separate text-safety design work remains in
[NL-96](../backlog/NL-96-shared-text-boundary-sanitization.md), alongside
NL-93 and NL-95; these are follow-on backlog items, not NL-70 blockers.

## Verification

| Receipt | Result and scope | Durable evidence |
|---|---|---|
|<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW --> `rgw-20261213T184103-p378750-tester-unified-v1001` at commit `5557870543f96ae0b88cd0259cd6d96fb5c0c976` on `v1001`, lane `tester-unified` | `PASS`, exit `0`; base `846faa9a158d8355639ce1f4f9a5951cd918e441`; R0 `PASS` / R1 `PASS`; R1 `changed_lines`: 2,727/2,727 changed executable lines, 550/550 branches in that judgment, 100.0% of changed executable lines, 12 changed source files; scope `S1`; slice OOM-kill event delta `0` | `nyxloom/nyxloom-trove/reports/nyxloom-NL70-tester-unified-receipt-2026-12-13.json`; `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T184103-p378750-tester-unified-v1001.log`; `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T184103-p378750-tester-unified-v1001.verdict-1.json`; `/home/vscode/controller/remote-gates/rgw-20261213T184103-p378750-tester-unified-v1001/artifacts/` <!-- END NL-70 TESTER-UNIFIED RECEIPT ROW -->|
| Historical gated code head `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920` | Earlier registered lane `tester-unified` run `rgw-20261213T174523-p230284-tester-unified-v1001` on host `v1001`; verdict `commit=cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`, base `846faa9a158d8355639ce1f4f9a5951cd918e441`, R0/R1 PASS and exit 0. Its `judgment.r1.mode=changed_lines`, `coverage.considered=12`, `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, `coverage.branches_total=550`, and `coverage.pct=100.0` are changed-line and changed-branch totals, not whole-project or whole-measured coverage. | Wrapper log: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.log` (field `slice_oom_kill_delta=0`); structured verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.verdict-1.json`. |
| Historical code head `fdd2c6983afdfc862bc316ea68209497e9aba4f2` | Earlier registered run `rgw-20261213T163407-p37454-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, and `coverage.branches_total=550`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.verdict-1.json`. |
| Historical code head `5c11ea50e5084ed465f40c204c87a6d66be96000` | Earlier run `rgw-20261213T144019-p3343750-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, and `coverage.branches_total=550`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.verdict-1.json`. |
| Historical code head `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03` | Earlier run `rgw-20261213T141213-p2967459-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2729`, `coverage.executable=2729`, `coverage.branches_covered=552`, and `coverage.branches_total=552`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.verdict-1.json`. |

Here `coverage.*` is shorthand for the R1 claim object's JSON path
`claims[1].coverage.*` in the committed excerpt and original verdict. These are
changed-line and changed-branch totals, not whole-project coverage. The
registered gate declares and reports R0/R1 only. Canary-rejection R3 was not
run. The receipt above is the latest completed gate at code head
`5557870543f96ae0b88cd0259cd6d96fb5c0c976`; the newer implementation commit
in this update is awaiting its controller gate. No tests or gates were run in
this implementation task.

### Post-gate judged-path proof at the gated code head

The exact judged-path and full name-only commands and outputs recorded after
`cde084cd` are in the follow-up log's “2026-12-13 — post-refresh judged-path
proof” entry. The later comparison from code head
`5557870543f96ae0b88cd0259cd6d96fb5c0c976` to prior close-out candidate
`66168c3e66ddd1ce13d99578d0a0bccf95718b7e` is in the “2026-12-13 — post-gate
judged-path comparison at close-out head” entry. Both comparisons predate this
implementation update and say nothing about its judged-path delta.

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
`66168c3e66ddd1ce13d99578d0a0bccf95718b7e`. The implementation candidate in
this update follows `66168c3e` and awaits a new gate and Volker review. The
latest completed tester-unified receipt remains bound to
`5557870543f96ae0b88cd0259cd6d96fb5c0c976`. Main sync, local feature merge,
and cleanup of the two NL-70 worktrees remain pending. No push or release has
occurred.

## Refresh self-review

This implementation update addresses the findings and recommendations from
the PASS/no-blocker review at `66168c3e66ddd1ce13d99578d0a0bccf95718b7e`.
The durable receipt is bound to the earlier code head
`5557870543f96ae0b88cd0259cd6d96fb5c0c976`; the new implementation candidate
is awaiting the controller gate and a subsequent Volker review. No tests or
gates were run for this update.
