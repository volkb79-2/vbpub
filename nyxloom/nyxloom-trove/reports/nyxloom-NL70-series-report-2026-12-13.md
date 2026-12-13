# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Code head: `5477009d38e5dd0934c420d423493e2cd5ffac3f`
Prepared from the integration worktree, last synchronized with `main` at `b92002a6`; `main` has since advanced to `361d692a`. Its intervening changes contain no Nyxloom source, test, or tool paths. Final reviews will bind to the committed series report candidate while R0/R1 remains bound to this code head.

## Result

The NL-70 implementation and review fixes are committed. The four findings
from the first Codex2 review were fixed in `76182d3`; the missing R1 coverage
witnesses were added in `d92578e`. A later Sol-medium review found four more
blocking issues; the OpenCode GitHub2 follow-up fixes are in `eac22bdf` and
`1c90ea5b`. Three further findings around duplicate disposition, configured
run-source precedence, and escaping all text-rendered source values were fixed
in `8b83f92`. The first gate exposed an outdated assertion that counted the
escaped family heading as a table row; `5477009` fixes that test assertion.
The final Pi attempt is recorded below as NOT SETTLED because the requested
GitHub2 Open Design account had no balance. The exact-head Codex2 Sol-medium
review found two blockers and one documentation note. Their implementation is
waiting on the GitHub2 balance or the operator's route choice; merge and
worktree cleanup remain pending.

The report adds a content-free session-family usage view with parent, subagent,
and Codex session rows; token, cost, context-growth, compaction, model, and day
summaries; shared JSONL reading with the existing extract and metrics paths;
incremental transcript handling; and text, JSON, CSV, and Markdown output
contracts. Behavioral coverage is in the Nyxloom test suite and the registered
tester-unified gate below.

## Verification

| Check | Result | Evidence |
|---|---|---|
| Registered tester-unified R0/R1 | PASS | `rgw-20261213T123913-p2694213-tester-unified-v1001`, exact code head `5477009d…`, requested base `d639122…`, 2,701/2,701 executable lines, 528/528 branches, 100.0%, exit 0, OOM delta 0 |
| Nyxloom backlog INDEX regeneration | PASS | `python3 exec-nyxloom.py backlog index`, then `git diff --exit-code -- nyxloom-trove/backlog/INDEX.md` returned 0 |
| Nyxloom repo-wide lint | BASELINE RED | Candidate and primary main produce identical output: five existing BLG2 filename errors (NL-37/38/53/54/55) and two L14 warnings (P111/P112; host `routes.toml` unavailable). No BLG diagnostics name NL-70 or NL-95. |
| Pi Open Design GitHub2 review | PASS WITH NOTES, no blockers | Bound `ab4053b3e7…` → `bb1de0c4…`; notes addressed in the code head above. Full report: `nyxloom-NL70-pi-legend-constants-followup-2026-12-13-github2.md`. |
| Pi Open Design GitHub2 final series review | NOT SETTLED | Run `nyxloom-NL70-pi-final-2026-12-13-github2` ended `USAGE-LIMIT` (`insufficient_balance`, blocked until 2026-12-14T07:17:33Z); no review report was written. No Volker fallback was used. |
| Codex2 GPT-6-Sol medium series review | FAIL | Exact candidate `9ebcedf4…`, run `nyxloom-nl70-codex2-series-rereview-20261213-sol-medium`; two blockers (Claude absent-usage call accounting, raw terminal controls) and one stale `DESIGN-GUIDE.md` statement. Full report: `/workspaces/vbpub/artifacts/release-program-20261027/codex/runs/nyxloom-nl70-codex2-series-rereview-20261213-sol-medium.last.txt`. |

The gate receipt above is bound to the current code head. The `8b83f92`
attempt returned R0 FAIL on the existing table test's count of escaped-ID
lines, while R1 passed at 2,701/2,701 executable lines and 528/528 branches.
The assertion was corrected in the test-only commit `5477009`, and the repeat
gate passed both R0 and R1. Earlier, `eac22bdf` exposed one unreachable branch
in the accounting accumulator; `1c90ea5b` removed that distinction after
confirming every call row reaching it is an assistant call or completed-turn
delta. The latest gate log records Assay's non-fatal `no judge_provenance
recorded` warning while installing the selected worktree's Assay source; the
lane verdict remains PASS.

R2, R3, and release approval were not requested and are not claimed.

## Registered gate output

Verbatim summary from `remote-gate.sh`:

```text
lane tester-unified verdict PASS; exit_code 0
----
run record: CREATED (/home/vscode/controller/remote-gates/rgw-20261213T123913-p2694213-tester-unified-v1001)
log:      /workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T123913-p2694213-tester-unified-v1001.log
verdicts: 1 JSON file(s) copied to /workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T123913-p2694213-tester-unified-v1001.verdict-*.json
commit:   run-gate.commit=5477009d38e5dd0934c420d423493e2cd5ffac3f  (checkout verified on host: 1 line(s))
verdict:  run-gate: lane 'tester-unified' verdict PASS; exit_code 0; log /tmp/run-gate/lanes/tester-unified/81d82f48f269bf330b7c5310dffcfdb7.log
admission: weight=4096MiB slots=1/8 slice_oom_kill_delta=0
```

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

The requested final Pi review was pinned to `github2` in run
`nyxloom-NL70-pi-final-2026-12-13-github2`. Its recorded route is
`deepseek-pi-github2`; the account returned `insufficient_balance` and is
blocked until `2026-12-14T07:17:33Z`. The wrapper recorded `USAGE-LIMIT`,
`REVIEW-NOT-SETTLED`, and saved no report. The user had directed future runs to
GitHub2, so no Volker fallback was attempted. The earlier Pi review remains
PASS WITH NOTES; this final exact-series review is not complete.

The integration worktree includes local `main` through
`b92002a6a842140495256a1941200d71117589b7`; current `main` is
`361d692a06e466b909d05f72f63c13b5faa479c4`. The intervening delta contains no
Nyxloom source, test, or tool paths. No push has been performed. The feature
merge into current local `main` will follow the final series reviews.

## Remaining close-out

- Fix the two blockers and the `DESIGN-GUIDE.md` precedence note, run the
  registered `tester-unified` gate on the exact new code head, then have the
  same Sol reviewer re-check the blockers.
- The final Pi review is NOT SETTLED on the requested GitHub2 account because
  its balance is exhausted until `2026-12-14T07:17:33Z`; no Volker fallback was
  used.
- OpenCode GitHub2 also returned `insufficient_balance` before making code
  changes; route choice is awaiting the operator.
- If clear, merge locally without pushing and remove only the two NL-70 task
  worktrees, retaining their branches and preserving unrelated worktrees.
- After the final implementation gate, use its exact code SHA for the
  no-code-changed-after-gate proof, then record its empty output:

  ```sh
  git diff --name-only <final-code-head>..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools
  ```

  Record its empty output.
- The latest passing code gate remains `5477009`; the newly found blockers
  require implementation and a fresh gate before integration.
- The current integration head has no Nyxloom source, test, or tool changes
  after `5477009`; `git diff --name-only 5477009..HEAD -- nyxloom/src
  nyxloom/tests nyxloom/tools` returned empty.
- Bind both final reviews to the exact full-series delta from
  `7c5ffdfb5c55e2f7b824bfdd6c10dad59ba7fcc4`.
