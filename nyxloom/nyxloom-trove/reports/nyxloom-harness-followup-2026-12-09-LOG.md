# Nyxloom harness follow-up — work log

Date: 2026-12-09
Worktree: `/workspaces/vbpub/.worktrees/nyxloom-fix-dangling-session-link`
Branch: `nyxloom-fix-dangling-session-link`

## Objective

Fix the indeterminate Claude session lookup caused by dangling aliases, complete
the selected NL-79/NL-80/NL-81 P0 search work, and finish the delegated Pi
session-extract surfaces (NL-75). Add behavioral tests, run the registered
`tester-unified` gate, then review and integrate the resulting commits.

## Actions

- Confirmed the feature worktree is based on `180dc0046a9853a0d2800e09345e403a8def755a`; the shared main checkout was clean and at the same commit.
- Read Nyxloom's implementation standing rules, gate facts, operational doctrine, and merge procedure.
- Inspected both NL-80 and NL-81 backlog entries and the harness search plan. Implemented the P0 record-counting/BM25 scope; field weighting, subagent family roll-up, and `--explain` remain later backlog work.
- Added tests for dangling direct/subagent aliases, Pi follow/lossless/list/report surfaces, current-session exclusion, invocation/result filtering, partial store search, distinct-record counts, BM25 ranking, and CLI footer behavior.
- Static checks so far: `git diff --check` and `python3 -m py_compile` on changed Python modules passed. No test suite has been run in the cockpit.

## Gate and integration record

### Red-first gate

- Tests-only commit `5b791f02378063b129a065af7ba6ff21d11f9fca` was judged on
  `v1001` by `tester-unified` and failed as `FAIL/COMMAND_FAILED` with 34
  failing tests in the tests-first tree. Its first behavioral failure was
  OpenCode counting `qcow` twice in one message record (`3` instead of `2`).
  The remaining failures exercised the not-yet-implemented search and Pi
  surfaces; some of the new orchestration tests also patched the
  `_probe_store` seam before it existed. The final implementation gate must
  pass all of these. Gate receipt:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261209T103110-v1001.log`;
  verdict JSON is beside it.

### Real-store acceptance measurement

- `nyxloom-harness search debian rollback --client claude --word-match all`
  exited 0 and matched 910 sessions. The first run took 29 s; after scanning
  record counts and query candidates concurrently, a second run with
  `--progress quiet` took 24 s (the plan budget is 25 s).
- The named session `30cb3a5f-61a6-42f1-8f1c-07b095dc7506` ranked 22nd with
  subagent transcripts included and 3rd when result rows under `subagents/`
  are omitted from the captured output. Two newer root sessions scored ahead
  of it on the current store. The plan's rank-1-or-2 oracle is not met; NL-81
  stays open pending field/family ranking work. No transcript content was
  printed or copied into this report.

### Follow-up review and gate

- The complete series through `8aefd1e604ad7b0c1004e15702a55e57edc73865`
  passed `tester-unified` on `v1001`: R0 and R1 passed, with 1662/1662
  changed executable lines and 472/472 changed branches covered. Receipt:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261209T164117-v1001.log`;
  verdict JSON is beside it.
- Pi OpenDesign Volker reviewed the exact series from base
  `7a126a580fabadd1569853f9526e09687cd665bb` through that head. The review
  approved the series and identified six minor follow-ups; this revision fixes
  the stale search contract, empty Pi-store diagnosis, CLI guard, duplicate
  disclosure, and traceability. NL-84 keeps only the schema-required
  `type: feature` normalization; its unrelated formatting changes were
  reverted.
- Full-series review report:
  `nyxloom-trove/reports/nyxloom-pi-review-2026-12-09-harness-series.md`.
- The first gate of the review follow-up (`d3490c5d758885821607a56e972864883f03348a`)
  passed R1 at 100% but failed R0 because the progress-context test still
  returned a plain list instead of the `SearchResults` type now consumed by
  the CLI. The test double was corrected in the next commit. Receipt:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261209T170331-v1001.log`;
  verdict JSON is beside it.
- After that correction, `6528d734dc069862b8212fe027ac56bc5fe990a7` passed
  `tester-unified` on `v1001`: R0 and R1 passed, with 1673/1673 changed
  executable lines and 474/474 changed branches covered. Receipt:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261209T171003-v1001.log`;
  verdict JSON is beside it.
- The gate of `417d07453542386e47a132cbfb33380c1740a7f9`
  (`docs(nyxloom): record review follow-up gate`), the last gate before the
  pre-review head, passed `tester-unified` on `v1001` with R0 and R1 passing and
  1673/1673 executable lines and 474/474 branches covered. Receipt:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261209T171428-v1001.log`;
  verdict JSON is beside it.
- The pre-review head `16d929051b69ba0e9fc1a3af658803ee4ec95140` also passed
  `tester-unified` on `v1001` with R0 and R1 passing and 1673/1673 executable
  lines and 474/474 branches covered. Receipt:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261209T171924-v1001.log`;
  verdict JSON is beside it.
- Pi OpenDesign Volker reviewed the post-review delta through that head and
  approved it with four minor record/document fixes to carry into the merge:
  add the exact-head receipt, keep the review reports in-repo, rewrap the
  consumer paragraph, and quote NL-84's schema-valid type value. This revision
  applies those fixes. Follow-up review report:
  `nyxloom-trove/reports/nyxloom-pi-review-2026-12-09-harness-follow-up.md`.
- Compared with the full-series base, NL-84's only content change remains
  `type: "feature"`, required by the backlog schema.
- Pi OpenDesign Volker verified the record/document fixes through `dc178918` and
  approved them, with one final correction to the gate ordering phrase above.
  Verification report:
  `nyxloom-trove/reports/nyxloom-pi-review-2026-12-09-harness-record-fix-verification.md`.
- Add the `dc178918` receipt (`T173523`) to the final merge entry.

Pending: final Codex2 GPT-6-Sol medium series review, local merge, and
post-merge verification.

### First implementation gate

- Commit `234d9ca6e942446e7d9f93a724c8142444019244` was judged on `v1001` by
  `tester-unified`; the run exited 1 with three failing assertions:
  `test_documents_uses_ripgrep_counts_for_supported_transcripts` still expected
  no mtime metadata, the partial-search test mock did not accept the new
  positional roots argument, and the Pi unreadable-file regex omitted the
  absolute path. These are test expectation defects; they are corrected in the
  following test-fix commit. Gate receipt:
  `/workspaces/vbpub/artifacts/release-program-20261027/logs/rgw-tester-unified-20261209T105627-v1001.log`;
  verdict JSON is beside it.
