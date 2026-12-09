VERDICT: APPROVED

# Independent review — Nyxloom harness record/document fix round (`16d929051b` → `dc1789189d`)

## Revision binding

- **Delta base:** `16d929051b69ba0e9fc1a3af658803ee4ec95140` (`base.txt`: `base=16d92905…`, `base_source=explicit`).
- **Head:** `dc1789189d70d21879113c7676a094240d0aa6c4` — one commit, `docs(nyxloom): preserve review evidence and receipts` (`commits.txt`).
- **Worktree state:** `status.txt` empty and `uncommitted.diff` empty → the tree I read *is* the bound head, nothing uncommitted.
- **Full-series base:** `7a126a580fabadd1569853f9526e09687cd665bb`.
- **Changed files** (`files.txt`, 5): `nyxloom/docs/CONSUMERS.md` (M), `nyxloom/nyxloom-trove/backlog/NL-84-…md` (M), `nyxloom/nyxloom-trove/reports/nyxloom-harness-followup-2026-12-09-LOG.md` (M), `…/nyxloom-pi-review-2026-12-09-harness-follow-up.md` (A), `…/nyxloom-pi-review-2026-12-09-harness-series.md` (A). Records and prose only — no executable source, no test, no schema, no config.

**Gate evidence for this exact head (verified independently, not taken on trust).**
`artifacts/release-program-20261027/logs/rgw-tester-unified-20261209T173523-v1001.verdict-1.json`: `commit: dc1789189d70d21879113c7676a094240d0aa6c4` (exactly the bound head), `outcome: PASS`, `exit_code: 0`, R0 `PASS`, R1 `PASS` at `fail_under 100.0`, `mode changed_lines`, `1673/1673` executable lines and `474/474` branches, no missing/unclassified lines or branches, `judgment.resolved.base = 7a126a58…` with `base_resolution: merge-base`. Its `.log` sibling also exists and its header reads `requested=dc1789189d70…`, host checkout verified at that commit, `lane exited rc=0`. The doc-only delta changes no executable line, so the head keeps the series' 1673/474 shape — consistent, not a coverage regression.

**All four receipts the log now cites were checked field-by-field** (they exist on disk; my first `find` missed them only because of ignore rules — `read` resolves them):
| receipt | `commit` | outcome | coverage |
|---|---|---|---|
| `…T164117` | `8aefd1e604…` | PASS | 1662/1662, 472/472, base `7a126a58` |
| `…T170331` | `d3490c5d7…` | FAIL / `COMMAND_FAILED`, R0 FAIL, R1 PASS | 1673/1673 |
| `…T171003` | `6528d734d…` | PASS | 1673/1673, 474/474 |
| `…T171428` | `417d07453…` | PASS | 1673/1673, 474/474 |
| `…T171924` | `16d929051b…` | PASS | 1673/1673, 474/474 |

Commit subjects used below come from the prior run's rendered `commits.txt` (`…-16d929.review/commits.txt`: `16d929051 docs(nyxloom): record final pre-review gate`, `417d07453 docs(nyxloom): record review follow-up gate`, `6528d734d test(nyxloom): align search mock…`, `d3490c5d7 fix(nyxloom): close series review follow-ups`) — read, not taken from git (this run has no git).

---

## Findings

**None blocking.** One minor wording residue below; everything else the four fixes asked for is present, correct, and independently checkable from in-repo artifacts.

**R1 — minor (the one new clause misstates a gate's own commit). `nyxloom-trove/reports/nyxloom-harness-followup-2026-12-09-LOG.md:77-81`.**
The bullet reads “The gate immediately before the pre-review evidence-log update at `417d07453542386e47a132cbfb33380c1740a7f9` passed … Receipt: …`T171428`…”. But `417d07453` *is* the evidence-log update (`docs(nyxloom): record review follow-up gate`), and the receipt cited in the same bullet records `commit: 417d074535…` — the gate judged that commit; it did not run “immediately before” it. Failure mechanism: two accurate statements were fused into one clause — “the gate *of* `417d07453`” and “immediately before the pre-review head (`16d92905`)” — leaving an ordering claim the receipt contradicts. Consequence: a reader reconstructing which tree each gate covered gets `417d07453` both as “not yet gated” and as “the gated commit”; no fact is missing, only the relation is wrong, so nothing downstream (merge, release note, post-merge gate) is at risk. Narrowest fix — one phrase: “The gate of `417d07453` (`docs(nyxloom): record review follow-up gate`), the last gate before the pre-review head, passed …” (drop “immediately before the pre-review evidence-log update at” and attach the sha to the gate). Cheap and cosmetic; it can land with the merge.

**Observations, deliberately not findings.**
- *The reviewed head's own receipt is again not in the log.* `dc1789189d` was gated at `…T173523` *after* the log was written (17:35–17:38), so the record's gate bullets still stop at `16d92905` (`LOG.md:83-87`). This is the same shape F1 closed for the previous head, but structurally unavoidable for a commit that postdates its own log, and the pending line (`:97-99`) names merge/post-merge verification as outstanding. Narrow follow-through (not a defect): when the merge entry is written, cite `rgw-tester-unified-20261209T173523-v1001` for `dc1789189d` beside the merge gate.
- *A rationale in the prior report was slightly overstated.* The prior F4 justified quoting NL-84's `type` by “every sibling backlog entry keeps them”. Verified: two siblings are bare — `NL-85-…md:8` `type: feature` and `NL-88-…md:7` `type: bugfix` (both written by the same backlog writer in this series). The fix itself is still right, on the stronger grounds that the full-series base quoted every NL-84 scalar and the backlog's dominant form is quoted; only the reported reason was too absolute.

---

## Disposition of F1–F4

| # | Requested fix | Disposition | Evidence at `dc1789189d` |
|---|---|---|---|
| **F1** | Log names the `16d929051b` head receipt (`T171924`); `417d07453` no longer described as the final gate | **RESOLVED (one minor residue, R1)** | `LOG.md:83-87` adds the `16d929051b` bullet with the `T171924` receipt; the receipt exists and binds exactly that commit (PASS, R0/R1, 1673/474). `417d07453` is no longer called the final gate; it is now named as a gate in its own right (`:77-81`) — but the attached ordering clause is wrong by one step (R1). The F1 requirement — a future reader can bind the pre-review head to a receipt from the in-repo record without the out-of-repo verdict file or a dispatch prompt — is met. |
| **F2** | Both reviews preserved under `nyxloom/nyxloom-trove/reports/`; log cites the committed paths | **RESOLVED** | Both files exist at the cited paths: `…/nyxloom-pi-review-2026-12-09-harness-series.md` (95 lines, full prior series review through its verdict) and `…/nyxloom-pi-review-2026-12-09-harness-follow-up.md` (72 lines, the report bound in this prompt). `LOG.md:64-65` cites the series report and `:92-93` the follow-up report; no `/tmp` citation remains in the log (`grep` over `nyxloom/`: the only `/tmp/nyxloom-pi-volker-review…` hit is inside the committed report body quoting the old defect, which is provenance, not a live citation — the same pattern the project already uses for `/tmp/nyxloom-cov.json` paths in dozens of reports). |
| **F3** | `CONSUMERS.md` paragraph rewrapped, caveat intact | **RESOLVED** | `CONSUMERS.md:559-563` now reads “…only some selected stores. Search words are / case-insensitive and punctuation-delimited, so a hyphenated term contributes / each component word.” — one continuously wrapped sentence, no orphan clause. The caveat survives verbatim: “The other names still need validation (Claude/Codex: NL-88; OpenCode: NL-86)” (`:550-551`), single occurrence (`grep "still need validation"`: one hit in `docs/CONSUMERS.md`, plus the intended parallel disclosures in `README.md:169` and `docs/USAGE.md:269`). The surviving line is 82 columns, which is inside this file's normal habit (it carries many 81–89-column prose lines, and the pre-edit line was 81) — not a defect. |
| **F4** | NL-84's `type: "feature"` quoted consistently; only content change vs the full-series base | **RESOLVED** | `NL-84-…md:7` is now `type: "feature"`. Against the full-series base hunk (`…-8aefd1e.review/diff.txt:13671-13686`, i.e. `7a126a58 → 8aefd1e6`), the base header was `title:`/`type: "enhancement"`/`severity/component/provenance/filed_date` all quoted; the head now reproduces every one of those exactly, with the single change `enhancement → feature`. The value change is schema-forced (`src/nyxloom/schemas/backlog-entry.schema.json:41-45`, enum `["feature","bugfix"]`). Body and `Updates` text are byte-identical to the shared checkout's un-merged copy (read both in full). Verdict: `type` is the only content change, quoting is consistent, and the schema is satisfied. |

**F5 (prior nit, explicitly non-blocking):** unchanged and correctly out of scope — the delta touches no `src/`, so `session_extract/sessions.py` is untouched (`files.txt`) and F5's message-quality note (`sessions.py:112-117`) neither worsened nor improved. The new edits do not change its status; it remains a disclosed scope note for the next M2-shaped change, nothing more.

**Pending-work text:** `LOG.md:97-99` — “Pi OpenDesign Volker verification of these record/document fixes, final Codex2 GPT-6-Sol medium series review, local merge, and post-merge verification” — is accurate: this run is the verification it names; the head is an unmerged branch commit (`records/…` all under the worktree branch, base still `16d92905`); nothing in it claims work that already happened, and it no longer carries the stale “final tester-unified verdict” phrasing. It is silent on the delta head's own gate (`T173523`), which is the observation above, not an inaccuracy.

---

## Design critique (brief, given the narrow scope)

The gate record is prose bullets, one per commit, and R1 is exactly the class of defect prose invites: a bullet can attach the right receipt to the wrong tree and nothing fails. A single table — `commit | subject | receipt (timestamp) | outcome | coverage` — would make F1/R1 structurally impossible and would have made this whole round unnecessary (the missing head bullet would be an empty cell, not a missing paragraph). It also fits what this log already does well everywhere else (absolute receipt paths, per-run verdict JSON named beside the log); the prose adds only what a table cannot hold, namely *how* each failure was read. Two things I would not change: the two committed review reports are worth keeping verbatim rather than distilled (their findings are the rationale for the next reader), and the log's honesty about the unmet NL-81 rank oracle is better than a tidy record.

---

## Not verified

- **Git objects themselves.** No `git` in this run: the base/head binding comes from `base.txt`, `commits.txt` and the gate receipt's `commit`/`judgment.resolved.base`; the four follow-up commit subjects and the NL-84 base hunk come from the *prior* runs' rendered `diff.txt`/`commits.txt`. Nothing here contradicts those renders, but I did not read `.git`. A `git log --oneline 16d92905..dc1789189` plus `git show dc1789189 --stat` would settle it trivially.
- **Verbatim preservation of the two committed reports.** The follow-up report in the tree is character-for-character the artifact this prompt binds as “prior follow-up report” (I read the same path for both), and the series report reads as a complete report with its verdict; but pi-review.sh's saved output from the earlier runs is not in their `.review/` directories (only `base/commits/diff/files/status/prompt/uncommitted` are), so I cannot prove the committed copies are byte-identical to what those reviewers emitted. The paths and content are consistent with them, and nothing in either document is self-contradictory.

---

## Verdict

**VERDICT: APPROVED**

All four requested fixes are applied at the bound head `dc1789189d`, and each is verified against primary artifacts rather than the log's own claims: the pre-review head's receipt (`T171924` → `commit 16d929051b…`, PASS, 1673/474) is now in the in-repo record; both review reports are committed at the paths the log cites, so the delta's justification is no longer one reboot away from being unfindable; the consumer paragraph is cleanly rewrapped with its NL-88/NL-86 caveat intact and singly present; and NL-84 now carries `type: "feature"` with the full-series base showing `type` as its only content change. The head's own gate receipt (`T173523`, `commit dc1789189d70…`, R0/R1 PASS, 1673/1673 and 474/474, resolved base `7a126a58`) is bound to exactly this tree with a clean worktree, and the delta is records-only, so it moves no executable line and cannot regress the gate.

The one remaining item, R1, is a single misordered clause in `LOG.md:77-81` — all of its facts are present and all four receipts are correct — so it does not hold the merge: fix the phrase (“the gate *of* `417d07453`, the last gate before the pre-review head”) and add `T173523` for `dc1789189d` when the merge entry is written. Neither is a product, behavioural, or evidence defect.
