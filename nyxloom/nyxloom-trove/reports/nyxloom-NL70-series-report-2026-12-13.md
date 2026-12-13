# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Code head: `1c90ea5b2e1edf5c887cf8b6ca05b5ed97a28bb2`
Prepared from the integration worktree after syncing local `main` through `b92002a6`; the final Codex2 review will bind its rendered material to the recorded candidate commit while R0/R1 remains bound to this code head.

## Result

The NL-70 implementation and review fixes are committed. The four findings
from the first Codex2 review were fixed in `76182d3`; the missing R1 coverage
witnesses were added in `d92578e`. A later Sol-medium review found four more
blocking issues; the OpenCode GitHub2 follow-up fixes are in `eac22bdf` and
`1c90ea5b`. The exact-head Codex2 re-review, local merge to `main`, and
task-worktree cleanup remain pending.

The report adds a content-free session-family usage view with parent, subagent,
and Codex session rows; token, cost, context-growth, compaction, model, and day
summaries; shared JSONL reading with the existing extract and metrics paths;
incremental transcript handling; and text, JSON, CSV, and Markdown output
contracts. Behavioral coverage is in the Nyxloom test suite and the registered
tester-unified gate below.

## Verification

| Check | Result | Evidence |
|---|---|---|
| Registered tester-unified R0/R1 | PASS | `rgw-20261213T114903-p2575714-tester-unified-v1001`, exact code head `1c90ea5b…`, requested base `d639122…`, 2,702/2,702 executable lines, 526/526 branches, 100.0%, exit 0, OOM delta 0 |
| Nyxloom backlog INDEX regeneration | PASS | `python3 exec-nyxloom.py backlog index`, then `git diff --exit-code -- nyxloom-trove/backlog/INDEX.md` returned 0 |
| Nyxloom repo-wide lint | BASELINE RED | Candidate and primary main produce identical output: five existing BLG2 filename errors (NL-37/38/53/54/55) and two L14 warnings (P111/P112; host `routes.toml` unavailable). No BLG diagnostics name NL-70 or NL-95. |
| Pi Open Design GitHub2 review | PASS WITH NOTES, no blockers | Bound `ab4053b3e7…` → `bb1de0c4…`; notes addressed in the code head above. Full report: `nyxloom-NL70-pi-legend-constants-followup-2026-12-13-github2.md`. |
| Codex2 GPT-6-Sol medium series review | PENDING | The first review returned PASS WITH NOTES and four findings; the follow-up review will re-check those fixes against the exact series diff. |

The gate receipt above is bound to the current code head. The follow-up
implementation commit `eac22bdf` first exposed one uncovered branch in the
accounting accumulator; `1c90ea5b` removed that unreachable distinction after
confirming every call row reaching the accumulator is an assistant call or
completed-turn delta. The gate log also contains Assay's non-fatal
`no judge_provenance recorded` warning while installing the selected
worktree's Assay source; the lane verdict remains PASS.

R2, R3, and release approval were not requested and are not claimed.

## Registered gate output

Verbatim summary from `remote-gate.sh`:

```text
lane tester-unified verdict PASS; exit_code 0
----
run record: CREATED (/home/vscode/controller/remote-gates/rgw-20261213T114903-p2575714-tester-unified-v1001)
log:      /workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T114903-p2575714-tester-unified-v1001.log
verdicts: 1 JSON file(s) copied to /workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T114903-p2575714-tester-unified-v1001.verdict-*.json
commit:   run-gate.commit=1c90ea5b2e1edf5c887cf8b6ca05b5ed97a28bb2  (checkout verified on host: 1 line(s))
verdict:  run-gate: lane 'tester-unified' verdict PASS; exit_code 0; log /tmp/run-gate/lanes/tester-unified/a0dc645c027a85acb1d75df4490d675d.log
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

The integration worktree now includes local `main` through
`b92002a6a842140495256a1941200d71117589b7`. The intervening main commits add
hostobs changes only; the three-dot diff contains no Nyxloom source, test, or
tool paths. No push has been performed. The feature merge into local `main`
will follow the final Codex2 review.

## Remaining close-out

- Complete and record the exact-head Codex2 GPT-6-Sol medium series review.
- If clear, merge locally without pushing and remove only the two NL-70 task
  worktrees, retaining their branches and preserving unrelated worktrees.
- After recording the review and merge, prove no judged code changed after
  `1c90ea5b` with:

  ```sh
  git diff --name-only 1c90ea5b2e1edf5c887cf8b6ca05b5ed97a28bb2..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools
  ```

  Record its empty output.
