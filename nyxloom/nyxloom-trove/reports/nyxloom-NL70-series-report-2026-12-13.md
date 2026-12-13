# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Code head: `fdd2c6983afdfc862bc316ea68209497e9aba4f2`

The NL-70 implementation and its review fixes are committed through this code
head. This final state refresh records the exact-head registered gate, the
Volker PASS/no-blocker result at candidate `9da7b035`, and closure of all three
LOW findings from that recheck. R3 evidence is recorded at three points: the
append-only follow-up log records the comparison from this code head through
documentation commit `cacd7f386`; the exact same comparison was rerun after the
second documentation commit `59f6942c` and is recorded in the controller
close-out run's `.last.txt`. Separately, the controller reran both comparisons
after documentation commit `0905c491` in the current turn. At all three points,
the judged-path diff was empty and the full name-only diff was limited to this
report and the follow-up log. The post-`0905c491` results are the controller's
rerun, not results from `.last.txt`. A further Volker recheck after this report
update is pending. Main sync, local feature merge, and cleanup of the two NL-70
worktrees also remain pending. No push or release has occurred.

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
`9609837742562c5a1aa9bc945dee6c3f1b2ef528`. Its report is
`/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-pi-followup-final-2026-12-13-volker.md`.
The saved review records identify `.route=deepseek-pi-volker`, `.mode=review`,
and `.done=EXIT=0 OUTCOME=SUCCESS`; the invocation used
`deepseek-v4.1-flash-eco` at high. Its four low follow-ups were addressed at
`256ef7b6`.

The subsequent Volker recheck returned **PASS with no blockers and three LOW
findings** at candidate `9da7b03509d8bc9f1571a0c4c44b65fb9ea472b6`, base
`846faa9a158d8355639ce1f4f9a5951cd918e441`. Its report is
`/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-pi-final-volker-recheck-2026-12-13.md`;
the invocation records state `.route=deepseek-pi-volker`, `.mode=review`, and
`.done=EXIT=0 OUTCOME=SUCCESS`, with model `deepseek-v4.1-flash-eco` and
thinking `high`. The three LOW findings are resolved as follows:

| Volker finding | Resolution recorded at this close-out |
|---|---|
| LOW-1 — R3 proof was not recorded against the latest candidate. | The judged-path comparison was rerun after `9da7b035` and was empty; its full code-head-to-candidate name-only diff contained only this report and the append-only log. The in-repo proof through `cacd7f3`, the `.last.txt` rerun after `59f6942`, and the separately rerun controller proof after `0905c491` are distinguished under “Final-head R3 proof” below. |
| LOW-2 — inspected commit-body list omitted `9da7b035`. | The route evidence below includes `9da7b035` in the checked bodies. The evidence says route provenance comes from saved invocation records, not commit trailers. |
| LOW-3 — the README summary omitted “usage-bearing.” | At code head `fdd2c698`, `nyxloom/src/nyxloom/session_extract/README.md` qualifies the summary as “usage-bearing assistant rows,” consistent with the production logic and the normative rule below it. |

The earlier four findings L1–L4 remain resolved at `256ef7b6`: the usage-bearing
ambiguity rule, the NL-95 `recorded_total == 0` compatibility question, the
retained OOM wrapper-log citation, and exact citations for the current and prior
receipts. The separate text-safety design critique is open
[NL-96](../backlog/NL-96-shared-text-boundary-sanitization.md) alongside NL-93
and NL-95. These are separate follow-on work, not blockers for NL-70.

## Verification

| Receipt | Result and scope | Durable evidence |
|---|---|---|
| Current code head `fdd2c6983afdfc862bc316ea68209497e9aba4f2` | Registered `nyxloom:tester-unified` on host `v1001`, run `rgw-20261213T163407-p37454-tester-unified-v1001`, requested base `846faa9a158d8355639ce1f4f9a5951cd918e441`; R0 PASS, R1 PASS, result PASS, exit 0. Whole measured coverage is 2,727/2,727 executable lines and 550/550 branches (100.0%). Separately, changed-line judgment is `mode=changed_lines`, `considered=12`. | Wrapper log: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.log` (line 74 records `slice_oom_kill_delta=0`); structured verdict: `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T163407-p37454-tester-unified-v1001.verdict-1.json`. Controller copies of `meta.json`, `result.json`, and the verdict are under `/home/vscode/controller/remote-gates/rgw-20261213T163407-p37454-tester-unified-v1001/`; metadata binds the SHA/base and result is PASS/exit 0. |
| Prior code head `5c11ea50e5084ed465f40c204c87a6d66be96000` | Run `rgw-20261213T144019-p3343750-tester-unified-v1001`, same requested base; R0/R1 PASS, exit 0, 2,727/2,727 lines and 550/550 branches. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T144019-p3343750-tester-unified-v1001.verdict-1.json`. |
| Earlier code head `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03` | Run `rgw-20261213T141213-p2967459-tester-unified-v1001`, same requested base; R0/R1 PASS, exit 0, 2,729/2,729 lines and 552/552 branches. These totals belong to that earlier receipt, not the current head. | `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.log` and `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T141213-p2967459-tester-unified-v1001.verdict-1.json`. |

The whole measured line and branch totals are distinct from `considered: 12`,
which is the changed-line R1 judgment scope. The current gate's R0/R1 result is
bound to the code head above. This documentation-only close-out ran no tests or
gate in the cockpit.

### Final-head R3 proof

- The in-repo proof was run after documentation commit
  `cacd7f386c22cb1193919c385e1e997026df9a97`, from code head
  `fdd2c6983afdfc862bc316ea68209497e9aba4f2`. Its judged-path command was
  `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`;
  output was empty (exit 0). The full command
  `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD`
  listed only `nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md`
  and `nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`
  (exit 0), as recorded in that dated log entry.
- After the second documentation commit
  `59f6942c96bbd71bd889371ac431e3fca59fc86d`, the exact same code-head-to-HEAD
  judged-path and full name-only comparisons were rerun with the same results.
  The controller close-out observation record is
  `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-closeout-luna-20261213.last.txt`;
  it records empty judged paths (exit 0) and the same two report/log paths in
  the full name-only diff (exit 0). The in-repo proof at `cacd7f386` was not run
  after `59f6942`.
- Separately, the controller reran both comparisons after documentation commit
  `0905c49104ec72cbae11ce4fa6e7cf979fbd9eca` in the current turn. The judged-path
  command `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools`
  returned exit 0 with empty output. The full command
  `git diff --name-only fdd2c6983afdfc862bc316ea68209497e9aba4f2..HEAD`
  returned exit 0 with exactly these paths:
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-followup-LOG-2026-12-12.md` and
  `nyxloom/nyxloom-trove/reports/nyxloom-NL70-series-report-2026-12-13.md`.
  This post-`0905c491` controller result is separate from the earlier
  `.last.txt` observation after `59f6942`.

## Route and integration status

The Volker low-follow-up implementation is attributed to the saved invocation
record
`/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-volker-low-fixes-luna-20261213.route`
(`luna`) and its companion `.done`
`/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-volker-low-fixes-luna-20261213.done`
(`EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`). The preceding report
refresh is attributed to
`/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-report-after-volker-fixes-luna-20261213.route`
(`luna`) and its companion `.done`
`/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-report-after-volker-fixes-luna-20261213.done`
(`EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`). The current close-out
run's saved `.route` marker is
`/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-closeout-luna-20261213.route`
(`luna`) and its companion `.done`
`/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-final-closeout-luna-20261213.done`
(`EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0 EFFORT=xhigh`). These invocation
records establish the close-out route as Luna (`gpt-6-luna`) at `xhigh`; route
provenance comes from the invocation records, not commit trailers. Commit
`0905c49104ec72cbae11ce4fa6e7cf979fbd9eca` has no `Implementation-Route`
trailer; its only provenance trailer is `Co-Authored-By`.

The inspected commit bodies for `256ef7b6ca1a4b96523829d667b93cbc951cf3ad`,
`dc50f1c28a393ca3e28ed95b9db01d49a024062a`,
`d70cd6103e0c35d5ae1bab35f91f59c67dbe1ca0`, and
`9da7b03509d8bc9f1571a0c4c44b65fb9ea472b6`, and
`0905c49104ec72cbae11ce4fa6e7cf979fbd9eca` contain no `Implementation-Route`
trailer. No route is assigned here to older history.

Main sync, local feature merge, a Volker recheck after this report update, and
cleanup of the two NL-70 worktrees remain pending. No push or release has
occurred.

## Refresh self-review

The report distinguishes the exact current gate from both prior receipts and
keeps whole measured coverage separate from `considered: 12`. It records the
Volker PASS/no-blocker result and closes LOW-1/2/3 with evidence, while keeping
NL-93, NL-95, and NL-96 as separate follow-ons. Route provenance is tied to
saved invocation records; no commit trailer is used to infer a route. The
append-only log preserves historical entries and records the distinct R3
proofs. The current close-out route and effort come from its `.route`/`.done`
records even though commit `0905c491` has no `Implementation-Route` trailer.
Only this report and that log are in scope. No tests or gate were run for this
documentation-only refresh.
