# NL-70 session-family usage report — series close-out

Date: 2026-12-13

Code head: `fff0c4d26288f7279a45e7f9126ea20fe4b147f8`
Prepared from the integration worktree after merging primary `main` through `97d579c`; the independent review receipt will bind the exact final record commit.

## Result

The NL-70 implementation and final review-note fixes are complete. This report
is prepared for the requested Codex2 series review; local merge and worktree
cleanup remain pending that review.

The report adds a content-free session-family usage view with parent, subagent,
and Codex session rows; token, cost, context-growth, compaction, model, and day
summaries; shared JSONL reading with the existing extract and metrics paths;
incremental transcript handling; and text, JSON, CSV, and Markdown output
contracts. Behavioral coverage is in the Nyxloom test suite and the registered
tester-unified gate below.

## Verification

| Check | Result | Evidence |
|---|---|---|
| Registered tester-unified R0/R1 | PASS | `rgw-20261213T093039-p2305376-tester-unified-v1001`, exact code head `fff0c4d…`, requested base `d639122…`, 2,597/2,597 executable lines, 510/510 branches, 100.0%, exit 0, OOM delta 0 |
| Nyxloom backlog INDEX regeneration | PASS | `python3 exec-nyxloom.py backlog index`, then `git diff --exit-code -- nyxloom-trove/backlog/INDEX.md` returned 0 |
| Nyxloom repo-wide lint | BASELINE RED | Candidate and primary main produce identical output: five existing BLG2 filename errors (NL-37/38/53/54/55) and two L14 warnings (P111/P112; host `routes.toml` unavailable). No BLG diagnostics name NL-70 or NL-95. |
| Pi Open Design GitHub2 review | PASS WITH NOTES, no blockers | Bound `ab4053b3e7…` → `bb1de0c4…`; notes addressed in the code head above. Full report: `nyxloom-NL70-pi-legend-constants-followup-2026-12-13-github2.md`. |
| Codex2 GPT-6-Sol medium series review | PENDING | The prepared candidate is the integration head named above. |

The first tester-unified dispatch omitted the lane's required request base and
returned `NOT_RUN: no-base`; it is not counted as test evidence. The successful
retry passed `--base d63912244c3fcf2faacf555c40285c1ab1e1ed95`, the same
integration boundary used by the preceding receipt. The successful gate log
also contains Assay's non-fatal `no judge_provenance recorded` warning while
installing the selected worktree's Assay source; the lane verdict remains PASS.

R2, R3, and release approval were not requested and are not claimed.

## Registered gate output

Verbatim summary from `remote-gate.sh`:

```text
lane tester-unified verdict PASS; exit_code 0
----
run record: CREATED (/home/vscode/controller/remote-gates/rgw-20261213T093039-p2305376-tester-unified-v1001)
log:      /workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T093039-p2305376-tester-unified-v1001.log
verdicts: 1 JSON file(s) copied to /workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-20261213T093039-p2305376-tester-unified-v1001.verdict-*.json
commit:   run-gate.commit=fff0c4d26288f7279a45e7f9126ea20fe4b147f8  (checkout verified on host: 1 line(s))
verdict:  run-gate: lane 'tester-unified' verdict PASS; exit_code 0; log /tmp/run-gate/lanes/tester-unified/30c5fcd33325c06e6d39d5f1fc44426b.log
admission: weight=4096MiB slots=1/8 slice_oom_kill_delta=0
```

## Route and integration notes

The operator selected DeepSeek/OpenCode with the GitHub2 Open Design account
for resumed implementation work. That decision applies to the resumed work;
it does not retroactively attribute earlier commits whose individual route
records are incomplete. No route trailers are inferred or backfilled.

The integration worktree includes primary `main` through `97d579c`. The intervening main commits
touched hostobs and controller backlog records only and added no Nyxloom paths. No push has
been performed. The final merge will be local after the Codex2 review.

## Remaining close-out

- Complete and record the exact-head Codex2 GPT-6-Sol medium series review.
- If clear, merge locally without pushing and remove only the two NL-70 task
  worktrees, retaining their branches and preserving unrelated worktrees.
- Prove no judged code changed after `fff0c4d` with the recorded
  `git diff --name-only fff0c4d26288f7279a45e7f9126ea20fe4b147f8..HEAD -- nyxloom/src nyxloom/tests nyxloom/tools` check.
