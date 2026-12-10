## Review verdict

**APPROVED** — bound to head `2c9bbd96c76beb31ed837503825bc8c41a768f2c` (single commit `2c9bbd96c fix disappearing session candidates during discovery`), delta from base `eb101e2904cb5381d08c8581f522098af57bedc6` as given in `base.txt`. No blockers found; five minor observations below.

Review inputs checked for revision binding: `base.txt` = `eb101e29…` (`base_source=explicit`); `commits.txt` = one commit; `files.txt` = the four expected files; `status.txt` empty and `uncommitted.diff` empty, and `before-state.txt` records `head=2c9bbd96c76b…`, `symhead=refs/heads/nyxloom-fix-dangling-session-link`, with `status_sha`/`diff_sha`/`untracked_sha` all equal to the empty-blob sha `e69de29…`. So the reviewed tree is exactly the reviewed commit.

### Contract item 1 — a vanished candidate is omitted, a survivor in the same directory still appears: **satisfied**

All five named boundaries are covered, each with a handler ordered *before* the `OSError` clause:

| boundary | code | behaviour |
|---|---|---|
| `_walk_files` lstat | `harness_search.py:675-677` | `continue` |
| Claude resolve after metadata read | `harness_search.py:761-762` | `continue` |
| Claude metadata `open` | `harness_search.py:801-802` | `(False, None)` → caller's `if not is_transcript: continue` (`:755-756`) |
| Codex metadata `open` | `harness_search.py:884-885` | `None` → caller's `if metadata is None … continue` (`:849-851`) |
| Pi `sniff` / `records` | `sessions.py:257-260` | `continue` |

The Claude ordering is right: metadata is read first (`:754`), so a file that dies before resolution trips `:801` and one that dies between metadata and resolution trips `:761`; the previous single `except (OSError, RuntimeError)` would have turned both into a search failure. Each handler is scoped to the candidate itself — `pi.sniff`/`pi.records` (`adapters/pi.py:361-379`, `:817-821`), `_claude_transcript_metadata` and `_codex_metadata` open only the candidate path and no side file, so `FileNotFoundError` there can only mean "this candidate vanished", not a masked internal error.

### Contract item 2 — non-`FileNotFoundError` failures stay indeterminate: **satisfied**

`FileNotFoundError` is a subclass of `OSError`, so the clause order is the whole contract, and everywhere it is placed before the `OSError` clause (`675` before `678`, `761` before `763`, `801` before `803`, `884` before `886`, `sessions.py:257` before `261`). `PermissionError` and other `OSError`s therefore still hit the unchanged raises with the same messages (`harness_search.py:678-682`, `763-767`, `803`, `886`, `sessions.py:261-264`). The pre-existing tests that pin that direction are untouched and still present: `test_walk_files_refuses_unreadable_entries_and_symlink_targets` (`test_harness_search.py:413-443`, PermissionError at lstat and at the symlink-target `stat`), Claude read and resolve PermissionError (`:663-676`, `:682-693`), Codex read PermissionError (`:857-869`), Pi strict-sniff and records PermissionError (`test_session_extract_pi_surfaces.py:404-412`, `:470-478`). No weakening.

### Contract item 3 — deterministic, behaviour-level tests: **satisfied**

The five new tests inject the race by monkeypatching the exact operation (`Path.lstat` `:447`, `Path.open` `:707`/`:797`, `Path.resolve` `:733`, `pi.sniff`/`pi.records` `test_session_extract_pi_surfaces.py:529`) and forward every other path to the real function. No sleep, no timing, no real deletion, no reliance on the outcome of a race; assertions are on whichever candidates the public discovery functions return (`_walk_files` output, `_claude_sessions`/`_codex_sessions` rows, `_list_pi_directory` node paths), not on internal call counts or private state.

### Contract item 4 — no duplicate / ordering / identity / classification regression: **satisfied, with one narrow classification gap (M2)**

- Ordering: `_scan_directory` returns `sorted(path.iterdir())` (`locate.py:322-323`), and skipping an entry only removes it from a list that other entries are appended to in walk order; Codex `found` order, Claude `_merge_claude_session`'s `indexes` (the skipped candidate never takes an index), and Pi's `sorted(nodes, key=node.path)` are all unaffected.
- Duplicates: the skipped candidate never reaches `_merge_claude_session`, so it can neither add an index entry nor raise the hard-link conflicting-ID error; `seen_paths` (Pi) and `seen_files` (Codex) never gain an entry for a candidate that was skipped before those sets are written… except the gap in M2, where a Codex entry is written *before* the read that can now fail transiently.
- Classification: `candidate_jsonl_seen` still flags vanished candidates (M4); everything else keeps its existing classification.

### Contract item 5 — gate receipt binds to the reviewed head: **verified**

`…/rgw-tester-unified-20261209T180950-v1001/artifacts/.assay/verdict-tester-unified.json`: `commit: 2c9bbd96c76beb31ed837503825bc8c41a768f2c`, `outcome: PASS`, `exit_code: 0`, `lane: tester-unified`, claims R0 `PASS` and R1 `PASS` with `branches_covered 474/474`, `covered 1686/1686`, `pct 100.0`, `missing_lines {}`, `missing_branch_lines {}`; `assay_version: 12.4.2.dev1816+g2c9bbd96c` carries the same sha. `lane-detail.log` (in the run root, not under `artifacts/.assay/`) confirms `tester-unified: PASS (exit 0)` at the same commit. The gate's `resolved.base` is `7a126a580…` (`base_resolution: merge-base`), a superset of this reviewed range, so the 100 % changed-line/branch claim covers all four files; the base difference is the gate's merge-base, not a review-binding mismatch. The lane log's one INFO — assay imported from the worktree source rather than the installed distribution — is the sanctioned in-repo consumer pattern (`AGENTS.md`, "Consuming assay from inside vbpub"), so it does not weaken the receipt. Note the limit of my scope: I can only *read* the claimed 100 % branch coverage; I cannot assert line-by-line from here that each of the five new handlers is executed, though the 9 newly reachable lines/branches leave only one plausible reading.

---

## Minor observations (none blocking)

**M1 — the readers now decide instead of raising, contradicting the recorded split. `harness_search.py:801-802`, `:884-885`; docstrings `:859`, `:809-810`, `:654`.**
*Trigger:* any caller of `_claude_transcript_metadata` / `_codex_metadata` / `_is_claude_transcript` other than the two discovery loops — today that is only `_is_claude_transcript` (test-only) and `_claude_sessions`/`_codex_sessions`.
*Consequence:* the project's own review record states the resolved F3 contract as "the readers raise and the caller decides" (`nyxloom/nyxloom-trove/reports/nyxloom-pi-review-2026-12-09-harness-series.md:44,74`), and two docstrings still assert the old direction: `_codex_metadata` "without hiding I/O failures" (`:859`) and `_is_claude_transcript` "while preserving read errors" (`:809`). A future caller that must distinguish "this is not a transcript" from "this transcript is gone" cannot, and the docstring says it can. *Smallest corrective change:* keep the readers raising — replace `:801-802` / `:884-885` with `except FileNotFoundError: raise` — and catch in the caller around the call, mirroring `_documents` (`:2447`, `:2468`). That keeps the stated contract and, for Codex, gives the caller the chance to do the M2 bookkeeping it cannot do from inside the reader.

**M2 — a vanished Codex rollout poisons `seen_files`, hiding a surviving hard-linked alias. `harness_search.py:845-849`.**
*Trigger:* a rollout set reachable at two paths with the same physical identity (hard-link duplicate tree, bind mount). Path P1 exists at `_path_identity` (so `seen_files.add(P1 identity)` at `:848`), then vanishes before `_codex_metadata`'s `open` (`:849`); the alias P2 later presents the same inode and is skipped as "already seen".
*Consequence:* a readable, existing session is silently omitted from discovery, with no diagnostic — the exact under-report the fix exists to prevent, and unreachable before this change because the read failure was fatal. *Smallest corrective change:* in the `metadata is None` branch, drop the key only when the file is genuinely gone: `if file_identity is not None and _path_identity(path) is None: seen_files.discard(file_identity)`, leaving unsupported-rollout dedupe untouched.

**M3 — four of the five new tests cannot distinguish "skip and continue" from "abort discovery". `test_harness_search.py:447`, `:707`, `:733`, `:797`.**
*Trigger:* a future regression that ends discovery on the first vanished candidate (a `return found` or `break` instead of `continue`). The fixtures are `survivor.jsonl`/`vanished.jsonl` and `rollout-survivor.jsonl`/`rollout-vanished.jsonl`; `sorted()` order puts the survivor first, so the vanished candidate is the *last* entry walked and the loop would already be over. Only `test_session_extract_pi_surfaces.py:529` (candidate.jsonl before survivor.jsonl) pins continuation after the skip.
*Consequence:* the survivor-after-vanish half of the behavioural contract — "omitted without hiding a valid survivor" — has no red path in the Claude/Codex cases. *Smallest corrective change:* rename the vanished fixtures so they sort first (`a-vanished.jsonl`, `rollout-AAA-vanished.jsonl`); no production code change.

**M4 — a vanished candidate is reported as an invalid one. `sessions.py:237-241` with the message at `:101-104`.**
*Trigger:* `extract-sessions <dir> --fmt pi` where the only `.jsonl` candidate vanishes between `_entry_mode_if_present` and `sniff`/`records`; `candidate_jsonl_seen` is set at `:237-241`, before the read that can now skip.
*Consequence:* the user sees "no valid Pi session files found under {path}; Pi files must contain a session header…" — a claim about file *content* for a file that is *absent*, and it suppresses the fall-through to configured-root project matching at `:108-121`. Refusal itself is right; only the cause is misattributed. *Smallest corrective change:* mark `candidate_jsonl_seen` after `pi.sniff` returns normally (setting it on the `False` return too, so genuine non-Pi `.jsonl` keeps its current classification) and treat the `FileNotFoundError` skip as unmarked.

**M5 — fast-mode date ranking still hard-fails on the same race. `harness_search.py:2437` (`_path_modified_utc`, `:330-338`).**
*Trigger:* a matching transcript vanishes between the `_path_identity(source) is None` guard at `:2440` and the `_path_modified_utc(source)` call in the same iteration, in `--fast` mode.
*Consequence:* the whole query becomes "session search is indeterminate; could not read file metadata…", i.e. the same disappearing-candidate failure class at a boundary this change does not reach. **This is pre-existing and outside the contracted boundaries** — I record it because it is the one remaining asymmetry, not as a defect of this diff. *Smallest corrective change* (separate work): skip the candidate there as the two neighbouring read boundaries already do (`:2447`, `:2468`).

---

## Design critique

The chosen design — a per-boundary `except FileNotFoundError: <skip>` — is the right *shape* for this codebase and I would not replace it: `locate.py` already states the same rule (`_entry_mode_if_present`, `:332-344`), the read-pass readers already re-raise `FileNotFoundError` deliberately so callers can skip (`harness_search.py:1096-1097`, `:1934-1935`, `:2016-2017`), and `_documents` already skips at the caller (`:2447`, `:2468`). Five localized clauses therefore bring discovery into line with an existing, tested convention at minimal blast radius — a better call than the alternatives.

Where it is *less* robust than the surrounding design is **who decides**. Two of the five handlers put the policy inside a reader (`_claude_transcript_metadata`, `_codex_metadata`), and a reader cannot see the caller's per-candidate bookkeeping. That is exactly why M1 (the stated read/decision split is contradicted and two docstrings now lie) and M2 (the caller must re-`stat` to repair `seen_files`, because the reader swallowed the evidence) both exist. The single change that removes both: make the readers re-raise `FileNotFoundError` (`except FileNotFoundError: raise` at `:801` and `:884`) and let `_claude_sessions`/`_codex_sessions` — which already own `seen_files` and `indexes` — decide. It costs three extra `try`/`except` clauses at the call sites and buys: one rule instead of two, docstrings that keep their promise, and per-candidate cleanup (M2) done at the layer that knows what to clean. The `_walk_files` and Pi handlers are already caller-side and need no change. If the author prefers to keep the reader-side swallow, then M1's minimum is to correct the two docstrings, since a docstring asserting a comparison the code no longer makes is the same defect class this estate treats as expensive.

Nothing in this diff touches a user-facing capability, config key, closed vocabulary or compatibility fact (`docs/DESIGN-GUIDE.md:677-777` describes no vanish policy that now disagrees with the code), so the README/DESIGN-GUIDE/CONSUMERS sync obligation is not triggered — with the caveat that the only written record of the read/decision split is a trove review report, which is precisely why M1 asks for the code to match it rather than the reverse.

**What I could not establish by reading:** whether every newly added line/branch is individually executed by the new tests (I read the gate's 100 % changed-line and branch claim rather than observing each handler's execution); and the live host behaviour of the race itself, which no static reading of these four files can settle.
