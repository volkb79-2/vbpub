## Review verdict

**APPROVED** — bound to head `d9bd342ab96d42ec0ff89bdd30228d0aeebce3b0` (single commit `d9bd342ab keep vanished candidates out of discovery state`), delta from `2c9bbd96c76beb31ed837503825bc8c41a768f2c`. All five prior observations are resolved; the original blocker contract is intact; three non-blocking notes remain.

Binding check: `head.txt` = `d9bd342ab96d…`; `commits.txt` = one commit; `files.txt` = the four expected files; `status.txt` empty (so the tree equals the commit); `gate-verdict.json` is field-for-field identical to the named source receipt (`commit`, `assay_version: 12.4.2.dev1817+gd9bd342ab`, `outcome`, claims, counts, `started`/`ended`, `judgment`), and `lane-detail.log` at `/home/vscode/controller/remote-gates/rgw-tester-unified-20261209T182741-v1001/lane-detail.log` records `tester-unified: PASS (exit 0)` at the same commit. No review input is missing or mismatched, so there is no `BLOCKED` condition.

### M1 — reader/caller ownership: **resolved**

Both readers now propagate and both callers decide: `harness_search.py:805-806` (`_claude_transcript_metadata`: `except FileNotFoundError: raise`, ahead of the `OSError` clause at `:807-808`) and `:894-895` (`_codex_metadata`, ahead of `:896-897`), caught at `harness_search.py:757-759` (Claude discovery) and `:853-856` (Codex discovery). The docstrings are truthful again: `_codex_metadata` "without hiding I/O failures" (`:867`) and `_is_claude_transcript` "while preserving read errors" (`:814`) — both were false at the previous head and are accurate now. This restores the recorded split (`nyxloom-trove/reports/nyxloom-pi-review-2026-12-09-harness-series.md:44,74`), and it is the same shape as the pre-existing readers (`:1096-1097`, `:1934-1935`, `:2016-2017`): `except FileNotFoundError: raise` then `except OSError → SearchError`. Non-`FileNotFoundError` I/O still fails loudly: `PermissionError` at the Claude read → `SearchError("could not inspect Claude Code session…")` (`test_harness_search.py:665-681`), at the Claude resolve → `SearchError("could not resolve Claude Code session…")` (`:683-699`), at the Codex read → `SearchError("could not inspect Codex session…")` (`:885-903`). No production caller of these readers exists outside the two guarded loops (`_is_claude_transcript` at `:813-815` is test-only).

### M2 — Codex alias bookkeeping: **resolved, and behaviourally pinned**

`harness_search.py:850-857`: identity lookup → dedupe check → metadata read inside `try`/`except FileNotFoundError: continue` → *then* `seen_files.add(file_identity)`. A vanished path is therefore never recorded, and a readable-but-unsupported rollout (`metadata is None`) still is, so dedupe is preserved exactly for files that were actually read. Note intentionally, the file is now opened before the dedupe decision, so a hard-linked alias pair costs one extra metadata read (bounded by `codex._SNIFF_SCAN_LINES`).

The new test is the behavioural assertion the fix needs: `test_codex_discovery_does_not_dedupe_a_survivor_after_alias_disappears` (`test_harness_search.py:836-861`) creates `rollout-a-vanished.jsonl` and a genuine hard link `rollout-z-survivor.jsonl` via `os.link` (`:848` — same `(st_dev, st_ino)` by definition, so the dedupe path is really exercised), injects `FileNotFoundError` only for the vanished path at `Path.open` (`:851-856`), and asserts `[(session_id, source)] == [("session", str(survivor))]` (`:857-861`). At the previous head this test fails (identity recorded before the fatal read → the alias is skipped → empty result), so it is a red-first pin, not a tautology. Ordering also helps: `a-vanished` sorts before `z-survivor`.

### M3 — deterministic continuation tests: **resolved**

All vanished fixtures now sort before their survivor under `_scan_directory`'s `sorted(path.iterdir())` (`locate.py:322-323`):
`a-vanished.jsonl` before `survivor.jsonl` (`test_harness_search.py:460-470`, `:720-748`, `:752-...`), `rollout-aaa-vanished.jsonl` before `rollout-survivor.jsonl` (`:811-829`), the alias pair above, and `a-vanished.jsonl` listed before `z-survivor.jsonl` in the `_documents` fixture. A regression that stopped discovery at the first vanished candidate (`break`/`return`) would now drop the survivor and fail each assertion, which is exactly what was missing before. The Pi test (`test_session_extract_pi_surfaces.py:529-553`) already had that property.

### M4 — Pi diagnosis: **resolved, and pinned through the user-facing decision**

`sessions.py:247-268`: `records = None` sentinel, `if pi.sniff(...): records = pi.records(...)`, `except FileNotFoundError: continue` *before* the marking, then `if candidate_jsonl_seen: … ` (`:262-267`), then `if records is None: continue`. So: a vanished candidate is not marked (falls through to configured-root/project lookup); a *present* `.jsonl` with a non-Pi body is still marked, preserving "no valid Pi session files found under …" (`:105-109`, pinned by the unchanged `test_pi_directory_with_jsonl_candidates_does_not_fall_back_to_project_roots` at `:318-331`); a reader failure still raises `ValueError("session lookup is indeterminate…")` first. The one place the mark is now skipped by an earlier `continue` — `physical_path in seen_paths` (`:245-246`) — is unreachable as a diagnosis regression, because `seen_paths.add` only happens after a node was appended (`:279-282`), i.e. `nodes` is non-empty and `list_agents` returns before reading the flag (`:102-103`).

`test_pi_directory_with_only_disappearing_candidate_uses_project_roots` (`test_session_extract_pi_surfaces.py:333-360`) exercises the user-facing call `sessions.list_agents(root, fmt="pi")` (`:359`), patches only `pi.sniff` (`:340-346`) and the configured roots (`:347-350`), and asserts the project fallback was reached with `project == root, recurse is True` (`:352-357`) — i.e. it asserts the *branch decision*, not an internal counter. At the previous head the flag was set before the read, so this same input raised `"no valid Pi session files found under …"` and the test fails; again red-first.

### M5 — fast-mode mtime race: **resolved at both layers**

Boundary: `_path_modified_utc` re-raises `FileNotFoundError` ahead of the `OSError → SearchError` clause (`harness_search.py:332-335`), and the sole production caller skips (`:2444-2447`, inside the `elif fast` branch of `_documents`), consistent with the two already-skipping read boundaries (`:2452-2453`, `:2471-2472`). The skip leaves `activity_by_identity` unset for that identity, so a later alias of the same file is retried and skipped again rather than producing a stale `None` activity. `_path_modified_utc` has exactly one production caller (`:2446`), so nothing else can inherit an uncaught `FileNotFoundError`.

Behavioural test: `test_documents_fast_mode_skips_transcripts_that_disappear_before_mtime` (`test_harness_search.py:1619-1655`) injects the fault *at* that boundary (`disappear(path)` wrapping the real mtime reader, `:1644-1652`), makes the counter pass non-empty so the `elif fast` branch is actually reached (`:1636-1640`), stubs `_path_modified_epoch` (`:1643`), and asserts the surviving document with its source (`:1653-1655`). The vanished session is listed first, so an abort-the-loop regression also fails. Reader-level: `test_fast_file_mtime_refuses_metadata_and_timestamp_conversion_errors` (`:372-404`) now pins both directions — `PermissionError → SearchError` (`:384-385`) and `FileNotFoundError → FileNotFoundError` (`:387-393`) — so this boundary is the one that is pinned *two-sided*.

### Original blocker contract: intact

| boundary | skip only ENOENT | other `OSError` still indeterminate |
|---|---|---|
| Pi `sniff`/`records` | `sessions.py:249-256` | `:257-261` → `ValueError`; pinned `test_session_extract_pi_surfaces.py:404-412`, `:470-478` |
| `_walk_files` lstat (and symlink target `stat`) | `harness_search.py:673-677` (also `:688-689`) | `:678-682` → `SearchError`; pinned `test_harness_search.py:413-451` |
| Claude metadata read | `:805-806` reader → caller `:757-759` | `:807-808` → `SearchError`; pinned `:665-681` |
| Claude resolve | caller `:761-762` | `:763-767` → `SearchError`; pinned `:683-699` |
| Codex metadata read | `:894-895` reader → caller `:853-856` | `:896-897` → `SearchError`; pinned `:885-903` |

Fault injection everywhere is deterministic (monkeypatch of the named operation with a strict `candidate == …` guard, real calls forwarded otherwise; no sleeps, no real deletion mid-run), and every new assertion is on returned sessions/documents/nodes rather than call counts or private state.

### Gate evidence: verified

`gate-verdict.json` binds to `d9bd342ab96d42ec0ff89bdd30228d0aeebce3b0` with `outcome: PASS`, `exit_code: 0`, claims R0 `PASS` and R1 `PASS`, `executable 1702`/`covered 1702`, `branches_total 476`/`branches_covered 476`, `pct 100.0`, empty `missing_lines`/`missing_branch_lines`, `mode: changed_lines`, `fail_under 100.0`, `require_branch: true`; `resolved.base` is the gate's merge-base `7a126a58…`, a superset of this delta, so the 100 % claim covers every changed line here. `argv_modified: false`. The lane's `judge_provenance` INFO (assay imported from the worktree source) is the sanctioned in-repo consumer pattern and does not weaken the receipt.

---

## Minor observations (nothing blocking)

**N1 — `except FileNotFoundError: raise` is a strict no-op; its only function is documentation.** `harness_search.py:333-334`, `:805-806`, `:894-895` (and the pre-existing `:1096-1097`, `:1934-1935`, `:2016-2017`).
*Trigger:* any future edit that reads the clause as a handler — e.g. deleting the caller's `continue` at `:758` or `:855` because "the reader handles it".
*Consequence:* behaviour is correct today; the risk is a silent re-swallow later. Note the Codex half is protected (see N2: the alias test fails if `_codex_metadata` swallows again), the Claude half is not. *Smallest corrective change:* none required — the idiom matches three pre-existing instances, so changing it would be the inconsistent move. If the author wants the guard to be mechanical rather than stylistic, one reader-level assertion per reader (see N2) is the durable option.

**N2 — reader→caller propagation is pinned end-to-end, but not at the reader boundary for Claude.** `test_harness_search.py:665-681` pins the Claude reader's `PermissionError → SearchError` via `_is_claude_transcript`, and `:885-903` does the same for Codex — but neither pins `FileNotFoundError` propagation there.
*Trigger:* a regression that puts the swallow back inside `_claude_transcript_metadata` (`:805-806` → `return False, None`).
*Consequence:* Claude discovery behaviour would stay correct (the candidate is still skipped and the survivor still found), so only the *contract* of M1 would silently regress; the Codex equivalent is caught by the alias test. *Smallest corrective change:* one assertion each in the existing reader-error tests — `with pytest.raises(FileNotFoundError, match=…): search._is_claude_transcript(path)` next to `:681`, and the same for `search._codex_metadata(path)` next to `:903`, both with a `Path.open` monkeypatch raising `FileNotFoundError`. Cheap, and it makes M1's split mechanical instead of prose.

**N3 — Codex metadata is now read before the dedupe decision.** `harness_search.py:850-857`.
*Trigger:* a hard-linked/duplicated rollout set reachable through two source roots.
*Consequence:* one extra bounded metadata read per alias pair (the scan stops at `codex._SNIFF_SCAN_LINES` lines) — the accepted price of not poisoning `seen_files`; correctness is unaffected and duplicates are still collapsed. No action; recorded so the cost is not mistaken for a regression later.

---

## Design critique

The follow-up completes the rule rather than adding a second one: **readers raise, callers decide**, and the decision now sits exactly where the per-candidate state lives. That is why M1 and M2 dissolve together — `seen_files` bookkeeping is only expressible at the caller, which is the argument for not swallowing inside a reader. The Pi reorder is the same principle applied to a third piece of caller state (`candidate_jsonl_seen`), and it is done with the smallest possible mechanism (a `None` sentinel plus a relocation of the existing two lines) rather than by threading a new return value through the adapter. I would not replace this design.

The one structural property worth stating plainly: `_path_modified_utc` now tolerates a vanished path only because its single caller skips it (`:2444-2447`). That is the deliberate shape of the caller-decides pattern — the tolerance is not a property of the reader — so a future second caller must add its own skip. That is an acceptable and consistent cost, but it means the `except FileNotFoundError: raise` clauses are load-bearing *documentation*; the durable version of that documentation is a test at the reader boundary (N2), which is the only thing here I would have written differently.

No new user-facing capability, config key, vocabulary or compatibility fact is introduced (the only externally visible change is that a directory whose single candidate vanished now reaches the existing project-root lookup instead of reporting it as an invalid file — a refinement of an existing race path, and `docs/` documents neither branch), so the README/DESIGN-GUIDE/CONSUMERS sync obligation is not triggered.

**What I could not establish by reading:** that each newly added line/branch is individually executed (I read the gate's 100 % changed-line and branch claim rather than observing it), and the live behaviour of the deletion races themselves. The gate receipt at the exact head is the evidence for the former; only a real concurrent deletion could settle the latter.
