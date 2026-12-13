# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Code head: `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`

The NL-70 implementation and its review fixes are committed through this code
head. The registered `nyxloom:tester-unified` gate passed R0 and R1 at this
exact head. Estate R3 means canary rejection; **R3 canary rejection was not
run** for this series. A separate post-gate judged-path comparison checks
whether later documentation commits changed `nyxloom/src`, `nyxloom/tests`, or
`nyxloom/tools`; that comparison is not R3 evidence. The latest Volker series
review was PASS with no blockers and seven LOW/NIT findings, all resolved in
the changes recorded below. A fresh Volker recheck is pending. Main sync, local
feature merge, and cleanup of the two NL-70 worktrees also remain pending. No
push or release has occurred.

## Result

NL-70 adds a content-free session-family usage view for parent, subagent, and
Codex session rows, with token, cost, context-growth, compaction, model, and day
summaries. It shares JSONL reading with the existing extract and metrics paths,
handles incremental transcripts, and provides text, JSON, CSV, and Markdown
output. The registered gate passed R0 and R1 at the code head above. The
canary-rejection R3 level was not run and is not claimed.

## Review and follow-up disposition

The final Pi Open Design Volker series review returned **PASS with no blockers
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
| F-2 — the latest proof was external only. | The prior post-`eef666dce` controller observation is `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-route-proof-correction2-luna-20261213.last.txt`. The fresh post-`cde084` proof is recorded in the dated follow-up-log entry appended after the first refresh commit. |
| F-3 — `considered=12` was described as a line-scope quantity. | The structured verdict counts 12 changed source files as considered. `mode=changed_lines` applies the R1 judgment to changed lines within those files. |
| F-4 — README metadata wording omitted promotion of a usage-bearing duplicate. | At `cde084cd`, the README says that when the first copy has no usage, a later first usage-bearing copy is promoted and supplies the reported metadata. |
| F-5 — the inspected commit-body list was too broad and incomplete. | The inspection covers only `256ef7b6`, `dc50f1c28`, `d70cd6103`, `9da7b035`, `0905c491`, `fdd2c698`, `d6e3c447d`, and `eef666dce`; their messages contain no `Implementation-Route` trailer. This is not an audit of the full 111-commit range. Route comes from saved invocation records and is never inferred from `Co-Authored-By`. |
| F-6 — schema values could ship without being documented. | `test_usage_documentation.py` now derives every schema enum value and checks for a standalone inline-code token or quoted JSON value in the three human docs. The registered gate passed at `cde084cd`. |
| F-7 — compatibility boundaries were undocumented. | The docs now state the mixed Claude record-universe difference and that malformed UTF-8 can render U+FFFD where invalid bytes were previously dropped. NL-96 clarifies the distinct table and terminal boundary policies. These are documentation/backlog clarifications; no behavior change is claimed. |

F-1 through F-3 and F-5 are corrected in this report and its appended log
entry. F-4 and F-6 were addressed by the README and schema-documentation test
changes at `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`; F-7 was addressed by
compatibility documentation at `8aa20441b2d521a08976bfb8f66ed4809b2f8a4a`
and the NL-96 contract update at
`40fd6edac5f02516a90f6f048db6ecd2e29e90f4`. The next Volker recheck is
pending.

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
| Current code head `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920` | Registered `nyxloom:tester-unified` on host `v1001`, run `rgw-20261213T174523-p230284-tester-unified-v1001`, requested base `846faa9a158d8355639ce1f4f9a5951cd918e441`; R0 PASS, R1 PASS, overall PASS, exit 0. Whole measured coverage is 2,727/2,727 executable lines and 550/550 branches (100.0%). The verdict says `mode=changed_lines`, `considered=12`: 12 changed source files were considered, and changed-line judgment applies within those files. | Wrapper log: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.log` (line 74 records `slice_oom_kill_delta=0`); structured verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.verdict-1.json`. The verdict binds the exact commit and requested base. |
| Historical code head `fdd2c6983afdfc862bc316ea68209497e9aba4f2` | Earlier registered run `rgw-20261213T163407-p37454-tester-unified-v1001`, same requested base; R0/R1 PASS, exit 0, 2,727/2,727 lines and 550/550 branches. This receipt predates the current code head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.verdict-1.json`. |
| Historical code head `5c11ea50e5084ed465f40c204c87a6d66be96000` | Earlier run `rgw-20261213T144019-p3343750-tester-unified-v1001`, same requested base; R0/R1 PASS, exit 0, 2,727/2,727 lines and 550/550 branches. These figures describe only that earlier receipt. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.verdict-1.json`. |
| Historical code head `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03` | Earlier run `rgw-20261213T141213-p2967459-tester-unified-v1001`, same requested base; R0/R1 PASS, exit 0, 2,729/2,729 lines and 552/552 branches. These figures describe only that earlier receipt. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.verdict-1.json`. |

The measured coverage totals are distinct from `considered=12`, which counts
changed source files; `mode=changed_lines` applies the R1 judgment to changed
lines within those files. The registered gate declares and reports R0/R1 only.
Canary-rejection R3 was not run. This documentation-only report/log refresh ran
no tests or gate in the cockpit; it relies on the controller's registered gate
at the code head above.

### Final-head post-gate judged-path proof

- The in-repo comparison recorded after documentation commit
  `cacd7f386c22cb1193919c385e1e997026df9a97` used code head
  `fdd2c6983afdfc862bc316ea68209497e9aba4f2`. Its command
  `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`
  returned empty output (exit 0). The full name-only comparison listed only
  this report and the follow-up log (exit 0), as recorded in that dated log
  entry.
- After documentation commit `59f6942c96bbd71bd889371ac431e3fca59fc86d`,
  the same comparisons were rerun with the same results. The controller
  observation is
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-closeout-luna-20261213.last.txt`;
  the in-repo proof after `cacd7f386` was not rerun at that point.
- Separately, after `0905c49104ec72cbae11ce4fa6e7cf979fbd9eca`, the
  controller's judged-path comparison returned empty output (exit 0), and its
  full name-only comparison listed only the report and follow-up log (exit 0).
  This controller result is separate from the preceding `.last.txt` record.
- The prior post-`eef666dce` controller observation is retained at
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-route-proof-correction2-luna-20261213.last.txt`;
  it records empty judged paths (exit 0) and only the report/log paths in the
  full name-only comparison (exit 0).
- The fresh post-`cde084` comparison is recorded in the dated follow-up-log
  entry appended after this report refresh. It uses the two exact commands
  shown there, including the full post-code-head name-only diff.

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

Main sync, local feature merge, the final Volker recheck after this report
refresh, and cleanup of the two NL-70 worktrees remain pending. No push or
release has occurred.

## Refresh self-review

The refresh corrects the review-evidence terminology, changed-file unit for
`considered=12`, receipt binding, review findings, and route-evidence
distinction. The current report leaves canary-rejection R3 explicitly unrun
and keeps the separate judged-path comparison accurately named. Historical
receipts remain distinct, and the append-only log retains every prior entry.
The separate Volker recheck, main sync, local feature merge, and two-worktree
cleanup remain pending. No tests or gate were run for this documentation-only
refresh.
