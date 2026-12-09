## Review verdict

**APPROVED** — bound to head `90b8e0e8fbb079251438e624003d3b9cde151340` (single commit `90b8e0e8f test search metadata reader disappearance contract`), delta from `d9bd342ab96d42ec0ff89bdd30228d0aeebce3b0`. This is a test-only change: `files.txt` lists exactly one path (`nyxloom/tests/test_harness_search.py`, status `M`), two insertion hunks, and no `src/` file. No review input is missing or mismatched, so there is no `BLOCKED` condition.

Binding check: `head.txt` = `90b8e0e8fbb…`; `status.txt` empty (tree equals the commit); `commits.txt` = one commit; `gate-verdict.json` is field-for-field identical to the named source receipt `/home/vscode/controller/remote-gates/rgw-tester-unified-20261209T184020-v1001/artifacts/.assay/verdict-tester-unified.json` (`commit: 90b8e0e8fbb…`, `assay_version: 12.4.2.dev1818+gd…`→ same, `outcome: PASS`, `exit_code: 0`, R0/R1 PASS, `executable 1702`/`covered 1702`, `branches_total 476`/`branches_covered 476`, `pct 100.0`, empty `missing_lines`/`missing_branch_lines`, `mode: changed_lines`, `lane: tester-unified`), and the sibling `lane-detail.log` at the run root records `tester-unified: PASS (exit 0)` with `commit: 90b8e0e8fbb079251438e624003d3b9cde151340`.

### N2 — reader-level propagation tests: **resolved (both readers)**

**Claude** — `test_harness_search.py:668-693`. After the existing `PermissionError → SearchError` assertion (`:678-679`), the test installs `disappear` over `Path.open` (`:681-687`) and asserts

```
with pytest.raises(FileNotFoundError, match="Claude candidate disappearance"):
    search._is_claude_transcript(path)          # :688-689
```

This really reaches the reader layer: `_is_claude_transcript` is `_claude_transcript_metadata(path)[0]` (`harness_search.py:813-815`), so the call goes straight through `_claude_transcript_metadata`, not through `_claude_sessions`. At the pre-N2 head the reader returned `(False, None)` for ENOENT, so this call would return `False` and the assertion would fail — the test is a genuine red-first pin, not a tautology. The discovery-level counterpart is separate and untouched: `test_claude_discovery_skips_transcripts_that_disappear_during_metadata_read` (`:725-749`) and `…_before_resolution` (`:751-…`) still prove `_claude_sessions` catches it (`harness_search.py:757-759`) and keeps the sorted-later survivor.

**Codex** — `test_codex_metadata_handles_bad_records_and_refuses_read_errors` (`:894-…`). After the existing `PermissionError → SearchError` assertion (`:908-909`), `disappear` is installed (`:911-917`) and

```
with pytest.raises(FileNotFoundError, match="Codex candidate disappearance"):
    search._codex_metadata(path)                # :918-919
```

calls the reader directly, not `_codex_sessions`. The discovery-level protections that cover the caller side remain in place and unchanged: `test_codex_discovery_skips_rollouts_that_disappear_during_metadata_read` (`:815-843`, vanished fixture sorts first) and `test_codex_discovery_does_not_dedupe_a_survivor_after_alias_disappears` (`:845-…`, real `os.link` alias, asserts the surviving alias is retained). With the reader pinned, the alias test is no longer the *only* thing that would catch a re-swallow — which is precisely what N2 asked for.

### Distinctness from the PermissionError assertions: **satisfied, and two-sided per reader**

Each test now asserts both directions against the same fixture path:

| reader | non-ENOENT direction | ENOENT direction |
|---|---|---|
| Claude | `PermissionError → SearchError` `match="could not inspect Claude Code session"` (`:678-679`, code `harness_search.py:807-808`) | `FileNotFoundError` propagates, `match="Claude candidate disappearance"` (`:688-689`, code `:805-806`) |
| Codex | `PermissionError → SearchError` `match="could not inspect Codex session"` (`:908-909`, code `:896-897`) | `FileNotFoundError` propagates, `match="Codex candidate disappearance"` (`:918-919`, code `:894-895`) |

The two directions cannot mask each other: a regression that folded ENOENT back into `SearchError` fails the new assertion; a regression that widened the swallow to all `OSError` fails the old assertion; and a clause reordering that dropped the ENOENT clause ahead of `OSError` fails the new assertion while the old one still passes — so the strictness of the order, not just the presence of both branches, is what is now pinned. The `match` strings are the fixtures' own messages and differ per client, so neither assertion can be satisfied by a `FileNotFoundError` raised anywhere else in the call under test.

### Determinism: **satisfied**

Same fixture pattern as the rest of the module: a `tmp_path` file, injection by monkeypatching `Path.open` behind a strict `candidate == path` guard, every other path forwarded to `original_open`. In both tests `original_open = Path.open` is bound *before* the first patch (Claude `:673`, Codex `:~899`), so `disappear` forwards to the real method and the `fail_open` patch is not stacked underneath it. The second `monkeypatch.setattr` on the same attribute replaces the first and both are reverted at teardown; neither test does anything after the new assertion (`:691`/`:921` are followed directly by the next `def`), so no later assertion depends on which patch is installed. No sleeps, no real deletion, no cross-test ordering dependence.

`_is_claude_transcript` gains a real consumer-side pin here: before this commit its docstring promise ("preserving read errors", `harness_search.py:814`) was only exercised for `SearchError`. It is now exercised for both error classes.

### Gate evidence: **verified**

Test-only commit, no `src/` delta, and the totals are exactly the previous head's (`1702/1702` lines, `476/476` branches, `pct 100.0`) — consistent with a change that cannot add executable source lines, and the `changed_lines` R1 mode against the gate's merge-base `7a126a58…` still covers every line this branch changed. `argv_modified: false`; the lane's `judge_provenance` INFO (assay imported from the worktree source) is the sanctioned in-repo consumer pattern and does not weaken the receipt.

---

## Remaining observations (none blocking)

**R1 — the propagation assertions live inside tests named for the opposite contract. Priority: trivial.**
`test_claude_transcript_read_error_is_indeterminate` (`:668`) and `test_codex_metadata_handles_bad_records_and_refuses_read_errors` (`:894`) now also assert propagation, so a reader who greps a test *name* to find "where is the vanish contract pinned" will not find it there.
*Trigger:* a future maintainer changing the ENOENT clause and searching for the test that covers it.
*Consequence:* a misleading signal in test-discovery, not a coverage gap — the assertion exists and runs. Cohesion is actually the better choice here (one fixture, one monkeypatch idiom, both halves of one reader contract in one place, no duplicated setup), so I would not have asked for a split. *Smallest corrective change:* if the author wants discoverability without duplicating the fixture, rename the two tests to state both contracts (e.g. `…_refuses_read_errors_and_propagates_disappearance`) or add one comment line above each new block. Optional.

**Carry-over N1 (the `except FileNotFoundError: raise` no-op idiom at `harness_search.py:333-334`, `:805-806`, `:894-895`) — now closed as a hazard.** Its only risk was that a maintainer might mistake the no-op for a handler and delete the caller's `continue`. Both readers are now mechanically pinned to propagate, so the risk is gone: any re-swallow inside a reader turns the new assertion red. The idiom stays as documentation, consistent with the two pre-existing instances.

**Carry-over N3 (Codex metadata read before the dedupe decision) — unchanged, cost only.** `harness_search.py:850-857` still reads the rollout before recording its identity; a hard-linked alias pair costs one extra bounded metadata read (stops at `codex._SNIFF_SCAN_LINES`). Correctness is unaffected; this commit does not touch it.

---

## Design critique

The commit is the right response to N2 and it is the *cheaper* of the two ways to pin the reader contract: instead of duplicating fixtures into two new tests, it extends the existing reader-error tests with the complementary assertion, so each reader now has both error classes pinned against one fixture and one monkeypatch baseline. That is the shape that makes the earlier `except FileNotFoundError: raise` clauses load-bearing rather than decorative — the documentation-only idiom now has a test behind it, which is the estate's "make it a test, not an intention" applied to an internal contract rather than a user-facing one.

The one thing I would note as a design limit rather than a defect: the caller-side and reader-side contracts are pinned in *different* tests by necessity (the caller tests must exercise `_claude_sessions`/`_codex_sessions`), so the link between them — "the reader raises, the caller continues past it" — is established by two independent tests rather than one end-to-end assertion on the pair. That is acceptable and it is what makes each half independently falsifiable; a single test asserting both halves would be the weaker construction, because a regression that moved the swallow across the boundary would only have one place to hide. Nothing in this delta changes production code, so no user-facing document is implicated and the README/DESIGN-GUIDE/CONSUMERS obligation is not triggered.

**What I could not establish by reading:** that the two new assertions are the lines that execute during the gate run (I read the 100 % changed-line/branch claim and the PASS receipt at the exact head rather than observing the run); and, as before, nothing here concerns live deletion timing behaviour, so there is no unknown left on that side of this delta.
