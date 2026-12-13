# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Code head: `903b2a0f4430ba4c13ba51b6a8a64355da3b20de`
Prepared from the integration worktree, which contains local `main` through `846faa9a158d8355639ce1f4f9a5951cd918e441`. Local `main` is `cf917aadbd585239abbfc27e5ab9152ba1077600`; its one-commit delta is AGC-22/AGC-23 and has no Nyxloom paths. The exact-head R0/R1 receipt below is bound to this code head. The Pi Open Design Volker high follow-up report returned PASS on candidate `530062197847f29bafdca7e6e9eb9d5672febfac` with four low follow-ups; recheck of all four against the current code and documentation remains pending. Main sync, local feature merge, and cleanup of the two NL-70 worktrees also remain pending. No push or release has occurred.

## Result

The NL-70 implementation and review fixes are committed. The four findings
from the first Codex2 review were fixed in `76182d3`; the missing R1 coverage
witnesses were added in `d92578e`. A later Sol-medium review found four more
blocking issues; the OpenCode GitHub2 follow-up fixes are in `eac22bdf` and
`1c90ea5b`. Three further findings around duplicate disposition, configured
run-source precedence, and escaping all text-rendered source values were fixed
in `8b83f92`. The Sol-medium blockers (Claude absent-usage call accounting and
terminal controls) and its stale run-source note were fixed in `b46988ba`; the
two gate failures from outdated parser/escape assertions were corrected in
`7b7e88d9` and `5fa920e9`. The first full-series Pi Volker review passed the
code review but required an exact-head gate receipt in this report (F1) and
identified low-severity items. The surrogate, observation-flag, and
marker-documentation fixes are in `5c11ea50`; test-only commit
`903b2a0f4430ba4c13ba51b6a8a64355da3b20de` adds the three-row Claude no-usage
marker witness requested as R1 by the latest Volker follow-up. The registered
exact-head gate passes. The prior Volker follow-up returned PASS on candidate
`530062197847f29bafdca7e6e9eb9d5672febfac` with four low follow-ups; R1 is now
covered, the R2/R3 and coverage-wording corrections are recorded below, and
the Volker recheck remains pending. The F1 evidence gap is closed by the
exact-head receipt below; F2/F3/F5 were fixed at `5c11ea50`. Main sync, local
merge, and NL-70 worktree cleanup remain pending. NL-93 and NL-95 remain
separate follow-on backlog items outside this series.

The report adds a content-free session-family usage view with parent, subagent,
and Codex session rows; token, cost, context-growth, compaction, model, and day
summaries; shared JSONL reading with the existing extract and metrics paths;
incremental transcript handling; and text, JSON, CSV, and Markdown output
contracts. Behavioral coverage is in the Nyxloom test suite and the registered
tester-unified gate below.

## Verification

| Check | Result | Evidence |
|---|---|---|
| Registered tester-unified R0/R1 | PASS | `rgw-20261213T152544-p4043006-tester-unified-v1001` on host `v1001`, exact code head `903b2a0f4430ba4c13ba51b6a8a64355da3b20de`, requested base `846faa9a158d8355639ce1f4f9a5951cd918e441`, exit 0, OOM delta 0. `meta.json` binds the head and base; `result.json` says PASS, exit 0. Structured verdict: 2,727/2,727 executable lines, 550/550 branches, 100.0% whole measured coverage; `considered: 12` is the changed-line R1 judgment scope, not those whole-coverage totals. |
| Nyxloom backlog INDEX regeneration (historical) | PASS | At the resumed integration close-out, `python3 exec-nyxloom.py backlog index` followed by `git diff --exit-code -- nyxloom-trove/backlog/INDEX.md` returned 0. |
| Nyxloom repo-wide lint (historical baseline) | BASELINE RED | At the resumed integration close-out candidate and primary main produced identical output: five existing BLG2 filename errors (NL-37/38/53/54/55) and two L14 warnings (P111/P112; host `routes.toml` unavailable). No BLG diagnostics named NL-70 or NL-95. |
| Pi Open Design GitHub2 legend follow-up (historical) | PASS WITH NOTES, no blockers | Bound `ab4053b3e7…` → `bb1de0c4…`; notes were addressed in later code. Full report: `nyxloom-NL70-pi-legend-constants-followup-2026-12-13-github2.md`. |
| Pi Open Design GitHub2 final series attempt (historical) | NOT SETTLED on that attempt | Run `nyxloom-NL70-pi-final-2026-12-13-github2` ended `USAGE-LIMIT` (`insufficient_balance`) without a report. A subsequent Volker final review completed; this earlier attempt is not the current review state. |
| Pi Open Design Volker first final series review | CODE PASS; follow-up items | Bound `846faa9a158d8355639ce1f4f9a5951cd918e441` → `5fa920e99071a0c043eb2c0ec2f9af55fd79bc03`. F1's gate-evidence gap is now closed by the exact-head receipt above; low findings F2/F3/F5 were fixed at `5c11ea50`. F4's broader cell-state design concern remains NL-95. Full report: `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-pi-final-2026-12-13-volker.md`. |
| Pi Open Design Volker high follow-up review | PASS WITH FOUR LOW FOLLOW-UPS; RECHECK PENDING | Report bound to candidate `530062197847f29bafdca7e6e9eb9d5672febfac`: R1 requested a three-ID no-usage witness (added at `903b2a0`); R2 corrected the 2729/552 receipt attribution; R3's post-document-commit judged-path comparison is empty and recorded; the coverage wording now separates whole measured coverage from `considered: 12`. Volker recheck of all four remains pending. Full report: `/workspaces/vbpub/artifacts/release-program-20261027/pi/reports/nyxloom-NL70-pi-followup-2026-12-13-volker.md`. |
| Codex2 GPT-6-Sol medium series review (historical) | FAIL at its reviewed candidate; findings fixed later | Candidate `9ebcedf4…`, run `nyxloom-nl70-codex2-series-rereview-20261213-sol-medium`; it found Claude absent-usage call accounting, raw terminal controls, and a stale `DESIGN-GUIDE.md` statement. The code and documentation findings were fixed in later commits listed below. Full report: `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-codex2-series-rereview-20261213-sol-medium.last.txt`. |

Historical gate sequence: the `8b83f92` attempt returned R0 FAIL on the
existing table test's count of escaped-ID lines, while R1 passed at
2,701/2,701 executable lines and 528/528 branches. The assertion was corrected
in test-only commit `5477009`, whose gate passed R0 and R1. The current exact-head
gate at `903b2a0` passes R0 and R1. Its structured verdict reports 2,727/2,727
executable lines and 550/550 branches (100.0%) as whole measured coverage;
`considered: 12` is the changed-line R1 judgment scope. The preceding gate at
`5fa920e` is also supported: `rgw-20261213T141213-p2967459-tester-unified-v1001`
bound to that commit reports 2,729/2,729 executable lines and 552/552 branches
(100.0%). The later `5c11ea50` gate also reported 2,727/550. Thus the earlier
2729/552 figures were valid for their earlier receipt, not the current head.
Earlier, `eac22bdf` exposed one unreachable branch in the accounting
accumulator; `1c90ea5b` removed that distinction after confirming every call
row reaching it is an assistant call or completed-turn delta. The current gate
log records Assay's non-fatal `no judge_provenance recorded` warning while
installing the selected worktree's Assay source; the lane verdict remains PASS.

R1 is addressed at the current code head. R2 is corrected in the appended log
entry below. R3 was checked after the documentation commit with the exact
judged-path command recorded in that entry; its output was empty, and the full
code-head-to-HEAD diff contains only this report and the follow-up log. The
Volker recheck of all four low follow-ups and release approval are not claimed.

## Registered gate output

Receipt summary from the completed registered `tester-unified` run:

```text
tester-unified: PASS (exit 0)
----
run record: /home/vscode/controller/remote-gates/rgw-20261213T152544-p4043006-tester-unified-v1001
host: v1001; requested base: 846faa9a158d8355639ce1f4f9a5951cd918e441
commit:   run-gate.commit=903b2a0f4430ba4c13ba51b6a8a64355da3b20de
verdict:  run-gate: lane 'tester-unified' verdict PASS; exit_code 0
```

`meta.json` binds SHA `903b2a0f4430ba4c13ba51b6a8a64355da3b20de` and base `846faa9a158d8355639ce1f4f9a5951cd918e441`; `result.json` records PASS and exit 0. Structured verdict artifact: `/home/vscode/controller/remote-gates/rgw-20261213T152544-p4043006-tester-unified-v1001/artifacts/.assay/verdict-tester-unified.json`. It records R0 PASS and R1 PASS, whole measured coverage of 2,727/2,727 executable lines and 550/550 branches (100.0%), plus `considered: 12` for the changed-line R1 judgment scope.

## Route and integration notes

The operator selected DeepSeek/OpenCode with the GitHub2 Open Design account
for resumed implementation work. That decision applies to the resumed work;
it does not retroactively attribute earlier commits whose individual route
records are incomplete. No route trailers are inferred or backfilled.

The resumed implementation and coverage work used the caller-selected OpenCode
route `opendesign_github2/deepseek-v4.1-flash-eco`, through runs
`nyxloom-nl70-codex-findings-fix-20261213-github2` and
`nyxloom-nl70-r1-coverage-witnesses-20261213-github2`. This route applies to
those resumed commits only; no route is inferred for older commits.

The later Sol-review fixes used the same explicit OpenCode GitHub2 route in
`nyxloom-nl70-review-fixes-20261213-github2` (`eac22bdf`) and
`nyxloom-nl70-coverage-arc-20261213-github2` (`1c90ea5b`). The second run
removed the sole uncovered branch from the first follow-up gate. No route is
inferred for older commits.

The final review-finding fixes used `nyxloom-nl70-codex2-review-fixes-20261213-github2`
(`8b83f92`) and the gate-test correction used
`nyxloom-nl70-table-test-fix-20261213-github2` (`5477009`), both on the same
explicit OpenCode GitHub2 route. The test-only commit changed no production
code. No route is inferred for older commits.

The earlier final Pi review attempt was pinned to GitHub2 in run
`nyxloom-NL70-pi-final-2026-12-13-github2`; it ended on a usage limit and wrote
no report. A subsequent final Volker review did run and returned a code PASS,
with F1 and low-severity follow-up items. Its `.route` record is
`deepseek-pi-volker` and its `.done` record is `EXIT=0 OUTCOME=SUCCESS`. The
high Volker follow-up remains pending; no result for that follow-up is inferred.

The final fixes for Volker's low findings are at `5c11ea50`. Controller run
`nyxloom-nl70-pi-findings-fix-luna-2026-12-13` records `.route=luna`; its
`.done` record says `EFFORT=xhigh`. No route is inferred for older commits.

This documentation refresh was launched as run
`nyxloom-nl70-report-refresh-luna-20261213`; its controller `.route` marker is
`luna`. The route table maps Luna to `gpt-6-luna` at `xhigh`, which is the
provenance route used for this refresh commit. This does not assign a route to
any earlier commit.

The integration branch contains local `main` through
`846faa9a158d8355639ce1f4f9a5951cd918e441`; current local `main` is
`cf917aadbd585239abbfc27e5ab9152ba1077600`. The intervening delta is one AGC
commit covering AGC-22/AGC-23, and
`git diff --name-status 846faa9a158d8355639ce1f4f9a5951cd918e441..cf917aadbd585239abbfc27e5ab9152ba1077600 -- nyxloom`
is empty. Syncing the integration branch with current `main`, the local feature
merge, and cleanup of the two NL-70 worktrees remain pending. No push or release
has occurred.

## Design critique and follow-on backlog

The review discussion considered a single ordered header/row specification to
reduce CSV drift and a single usage-state value to reduce the public CSV
surface. The exact-header oracle now guards the current shape; changing the
public booleans would change that contract and remains separate work. The
broader `CellState` model could make count-cell states and their legend
structurally agree, but it is a wider cross-cell refactor and remains tracked
as NL-95. NL-93, project extraction of report tool facts from rendered events
in one pass, is also a follow-on. Both backlog items remain outside NL-70 and
are not blockers for this series.

## Remaining close-out

- Obtain Volker's recheck of all four low follow-ups on the current code and
  documentation state; the earlier PASS was bound to candidate `530062197…`.
- Sync this integration branch with current local `main`, then complete the
  local feature merge and clean up only the two NL-70 worktrees. No push or
  release is part of the recorded state.

## Refresh self-review

The full report and appended log entry were reviewed together. The report binds
to code head `903b2a0`; the two gate receipts are distinguished by commit, and
the 2727/550 whole-coverage totals are kept separate from `considered: 12`, the
changed-line judgment scope. The earlier append-only log entry was left intact
and corrected in a new dated entry. Review fixed a stale R3 status phrase that
still described the proof as required, and removed unverified admission
weight/slot details from the gate summary. The current state records R1/R2/R3
and coverage wording accurately, keeps Volker's recheck and integration steps
open, and records the post-commit judged-path comparison. Only this report and
the append-only follow-up log changed. `git diff --check` passes; no tests or
gate were run for this documentation-only refresh.
