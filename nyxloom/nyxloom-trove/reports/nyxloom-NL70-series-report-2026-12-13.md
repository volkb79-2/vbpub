# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Code head: `256ef7b6ca1a4b96523829d667b93cbc951cf3ad`

The NL-70 implementation and its review fixes are committed at this code head.
This refresh records the exact-head registered gate, the prior Volker review
and resolution of its four low follow-ups. Volker's final recheck of those
resolutions is still pending. Main sync, local feature merge, and cleanup of
the two NL-70 worktrees also remain pending. No push or release has occurred.

## Result

NL-70 adds a content-free session-family usage view for parent, subagent, and
Codex session rows, with token, cost, context-growth, compaction, model, and day
summaries. It shares JSONL reading with the existing extract and metrics paths,
handles incremental transcripts, and provides text, JSON, CSV, and Markdown
output. The registered `nyxloom:tester-unified` gate passed at the code head
below.

## Review and follow-up disposition

The Pi Open Design Volker high follow-up review returned **PASS with no
blockers and four LOW follow-ups** at candidate
`9609837742562c5a1aa9bc945dee6c3f1b2ef528`. Its final report is
`/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-pi-followup-final-2026-12-13-volker.md`.
The review run records `.route=deepseek-pi-volker`, `.mode=review`, and
`.done=EXIT=0 OUTCOME=SUCCESS`; its invocation used
`deepseek-v4.1-flash-eco` at high. The code and documentation fixes below are
at `256ef7b6`; the final Volker recheck has not run and is not claimed.

| Review item | Resolution at the code head |
|---|---|
| L1 — README ambiguity wording included assistant rows without usage. | The README now limits ambiguity to usage-bearing assistant rows, matching the production reader and the three-ID witness. |
| L2 — NL-95 did not cover the never-recorded `recorded_total=0` case and prohibited a JSON change. | NL-95 now names the never-recorded case and treats changing the value to `null` as an explicit JSON-semantics compatibility decision. |
| L3 — the `slice_oom_kill_delta=0` claim lacked a retained artifact citation. | Closed by locating and citing the already-retained wrapper log at `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T160505-p4151799-tester-unified-v1001.log:74`. It records `slice_oom_kill_delta=0`. No new artifact was created. |
| L4 — current and prior receipt citations were not directly checkable from the report. | This report cites the durable current `.log` and `.verdict-1.json`, and names the exact `5c11ea50` run and its artifacts alongside the earlier `5fa920e` receipt. |

The separate text-safety design critique is filed as open
[NL-96](../backlog/NL-96-shared-text-boundary-sanitization.md) and appears in
the generated `backlog/INDEX.md`. It remains a follow-on alongside NL-93
(project report tool facts from rendered events in one pass) and NL-95 (one
closed cell-state model for usage-report cells). None is implemented by this
close-out refresh.

## Verification

| Receipt | Result and scope | Durable evidence |
|---|---|---|
| Current code head `256ef7b6ca1a4b96523829d667b93cbc951cf3ad` | Registered `nyxloom:tester-unified` on host `v1001`, run `rgw-20261213T160505-p4151799-tester-unified-v1001`, requested base `846faa9a158d8355639ce1f4f9a5951cd918e441`; R0 PASS, R1 PASS, result PASS, exit 0. Whole measured coverage is 2,727/2,727 executable lines and 550/550 branches (100.0%). Separately, changed-line judgment is `mode=changed_lines`, `considered=12`. | Wrapper log: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T160505-p4151799-tester-unified-v1001.log` (line 74 records OOM delta 0); structured verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T160505-p4151799-tester-unified-v1001.verdict-1.json`. `meta.json`, `result.json`, and the copied verdict under `/home/vscode/controller/remote-gates/rgw-20261213T160505-p4151799-tester-unified-v1001/` independently bind the SHA/base and PASS. |
| Prior code head `5c11ea50e5084ed465f40c204c87a6d66be96000` | Run `rgw-20261213T144019-p3343750-tester-unified-v1001`, same requested base; R0/R1 PASS, exit 0, 2,727/2,727 lines and 550/550 branches. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.verdict-1.json`. |
| Earlier code head `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03` | Run `rgw-20261213T141213-p2967459-tester-unified-v1001`, same requested base; R0/R1 PASS, exit 0, 2,729/2,729 lines and 552/552 branches. These totals belong to that earlier receipt, not the current head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.verdict-1.json`. |

The whole measured line and branch totals are distinct from `considered: 12`,
which is the changed-line R1 judgment scope. The current gate's R0/R1 result
is bound to the code head above; no tests or gate were run for this
documentation-only refresh.

## Route and integration status

The Volker low-follow-up implementation is attributed to the saved invocation
record `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-volker-low-fixes-luna-20261213.route`
(`luna`) and its companion `.done`
`/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-volker-low-fixes-luna-20261213.done`
(`EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`). This report refresh is
attributed to `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-report-after-volker-fixes-luna-20261213.route`
(`luna`) and its companion `.done`
`/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-report-after-volker-fixes-luna-20261213.done`
(`EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`). These saved invocation
records establish the Luna (`gpt-6-luna`) route at `xhigh`; route is not
established by commit trailers. The inspected commit bodies for `256ef7b6`,
`dc50f1c28a393ca3e28ed95b9db01d49a024062a`, and
`d70cd6103e0c35d5ae1bab35f91f59c67dbe1ca0` contain no `Implementation-Route`
trailer. No route is assigned here to older history.
The Volker review route and effort are recorded above.

Main sync, local feature merge, the final Volker recheck, and cleanup of the
two NL-70 worktrees remain pending. No push or release has occurred.

## Refresh self-review

The current receipt is bound to the code head, while the two prior receipts
are explicitly tied to their own commits. Whole measured coverage is kept
separate from the changed-line judgment count. L1-L4 are recorded with their
resolutions, including that L3 uses an existing retained wrapper log. NL-96
is listed separately with NL-93 and NL-95. The final Volker recheck and main
sync, merge, and cleanup remain pending. The post-commit R3 name-only proof is
recorded in the append-only follow-up log after it is run. Only this report
and that log are in scope for the refresh.

## Post-commit R3 path proof

After the first documentation commit `dc50f1c28a393ca3e28ed95b9db01d49a024062a`,
the exact judged-path comparison was run:

```text
git diff --name-only 256ef7b6ca1a4b96523829d667b93cbc951cf3ad..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools
```

Output: *(empty; exit 0)*. The full code-head-to-HEAD name-only diff at that
point contained exactly:

```text
nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md
nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md
```

The append-only log records the same command and output. No judged source,
test, or tool path changed after the registered gate's code head.
