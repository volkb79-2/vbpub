# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Code head: `5557870543f96ae0b88cd0259cd6d96fb5c0c976`

The NL-70 implementation and its review fixes are committed through this code
head. The registered `nyxloom:tester-unified` gate passed R0 and R1 at this
exact head. Estate R3 means canary rejection; **R3 canary rejection was not
run** for this series. A separate post-gate judged-path comparison checks
whether later documentation commits changed `nyxloom/src`, `nyxloom/tests`, or
`nyxloom/tools`; that comparison is not R3 evidence. The latest Volker series
review was PASS with no blockers and seven LOW/NIT findings, all resolved in
the changes recorded below. The prior focused Volker recheck of candidate
`096e46616b09fa89e744b79759da32a37629b356` against delta base
`eef666dcecdd3c228071e6c8c1c9147b007caf9e` returned PASS with no blockers.
Its LOW-1, NIT-1, NIT-2, and three design recommendations were addressed in
commits `82398d333f938a8806a5c02e7f464a3f67a21bf6` and
`5557870543f96ae0b88cd0259cd6d96fb5c0c976`. The final-close-out candidate
`5557870543f96ae0b88cd0259cd6d96fb5c0c976` has passed the registered gate;
a Volker recheck of that candidate is pending. Main sync, local feature merge,
and cleanup of the two NL-70 worktrees remain pending. No push or release has
occurred.

## Result

NL-70 adds a content-free session-family usage view for parent, subagent, and
Codex session rows, with token, cost, context-growth, compaction, model, and day
summaries. It shares JSONL reading with the existing extract and metrics paths,
handles incremental transcripts, and provides text, JSON, CSV, and Markdown
output. The registered gate passed R0 and R1 at the code head above. The
canary-rejection R3 level was not run and is not claimed. A Volker recheck of
this final-close-out candidate remains pending.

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
LOW-1/2/3 closure rounds remain in the append-only follow-up log at
`LOG:437-444` and `LOG:517-523`.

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
| Current gated code head `5557870543f96ae0b88cd0259cd6d96fb5c0c976` | Registered lane `tester-unified` ran on host `v1001` as `rgw-20261213T184103-p378750-tester-unified-v1001`; verdict `commit=5557870543f96ae0b88cd0259cd6d96fb5c0c976`, `judgment.resolved.base=846faa9a158d8355639ce1f4f9a5951cd918e441`, `outcome=PASS`, `exit_code=0`, with R0 PASS and R1 PASS. Its R1 judgment has `judgment.r1.mode=changed_lines`; `coverage.considered=12` counts changed source files; `coverage.covered=2727` and `coverage.executable=2727` count covered and executable changed lines; `coverage.branches_covered=550` and `coverage.branches_total=550` count covered and total branches in that changed-line judgment universe; `coverage.pct=100.0`; verdict `scope=S1`. These are changed-line and changed-branch totals, not whole-project or whole-measured coverage. Wrapper log line 74 records `slice_oom_kill_delta=0`. | Wrapper log: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T184103-p378750-tester-unified-v1001.log`; structured verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T184103-p378750-tester-unified-v1001.verdict-1.json`. |
| Historical gated code head `cde084cd1fa3290d9dbb25a18dda6adcd6ee6920` | Earlier registered lane `tester-unified` run `rgw-20261213T174523-p230284-tester-unified-v1001` on host `v1001`; verdict `commit=cde084cd1fa3290d9dbb25a18dda6adcd6ee6920`, base `846faa9a158d8355639ce1f4f9a5951cd918e441`, R0/R1 PASS and exit 0. Its `judgment.r1.mode=changed_lines`, `coverage.considered=12`, `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, `coverage.branches_total=550`, and `coverage.pct=100.0` are changed-line and changed-branch totals, not whole-project or whole-measured coverage. | Wrapper log: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.log` (line 74 records `slice_oom_kill_delta=0`); structured verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T174523-p230284-tester-unified-v1001.verdict-1.json`. |
| Historical code head `fdd2c6983afdfc862bc316ea68209497e9aba4f2` | Earlier registered run `rgw-20261213T163407-p37454-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, and `coverage.branches_total=550`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.verdict-1.json`. |
| Historical code head `5c11ea50e5084ed465f40c204c87a6d66be96000` | Earlier run `rgw-20261213T144019-p3343750-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2727`, `coverage.executable=2727`, `coverage.branches_covered=550`, and `coverage.branches_total=550`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.verdict-1.json`. |
| Historical code head `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03` | Earlier run `rgw-20261213T141213-p2967459-tester-unified-v1001`, same requested base; R0/R1 PASS and exit 0. Its `mode=changed_lines` judgment reported `coverage.covered=2729`, `coverage.executable=2729`, `coverage.branches_covered=552`, and `coverage.branches_total=552`: changed-line and changed-branch totals at this historical head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.verdict-1.json`. |

The registered gate declares and reports R0/R1 only. Canary-rejection R3 was
not run. No tests or gates were run in this report-update task; the controller's
successful receipt above is bound to the code head, before these documentation
and log commits.

### Post-gate judged-path proof at the gated code head

The exact judged-path and full name-only commands and outputs recorded after
`cde084cd` are historical at `LOG:648-679`. The post-gate comparison against
code head `5557870543f96ae0b88cd0259cd6d96fb5c0c976` is recorded in the latest
dated follow-up-log entry after this report-update commit.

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
`096e46616b09fa89e744b79759da32a37629b356`. The final-close-out candidate is
`5557870543f96ae0b88cd0259cd6d96fb5c0c976`; its Volker recheck remains pending.
Main sync, local feature merge, and cleanup of the two NL-70 worktrees remain
pending. No push or release has occurred.

## Refresh self-review

This close-out corrects the coverage scope, uses verdict field names in the
receipt, attributes F-7 to the commits that contain each clarification, and
replaces the enum membership search with an exact schema-derived block check.
The report keeps canary-rejection R3 explicitly unrun and points to the
append-only log for detailed historical proof. The prior Volker recheck passed
with no blockers at candidate `096e46616b09fa89e744b79759da32a37629b356`;
the final-close-out recheck remains pending. No tests or gates were run in this
report-update task; the recorded successful gate is bound to code head
`5557870543f96ae0b88cd0259cd6d96fb5c0c976`.
