# Design: one review adjudication across pi, codex and claude (A4 / AGC-10)

2026-12-14 · scope `scripts/controller` · design note, not a patch · measured by reading, no launches

**The finding (A4).** Three review entry points exist and only one of them adjudicates.

| wrapper | what it is | before/after tree compare | verdict line in the marker | report persisted by the wrapper | reads the settled class |
|---|---|---|---|---|---|
| `h-pi-review.sh` | a real wrapper: records the tree, launches in review mode, waits, compares, persists | yes (`record_tree_state`, 7 signals) | yes (`REVIEW-MODIFIED-TREE`, `REVIEW-NO-REPORT`, `REVIEW-NOT-SETTLED`, `REVIEW-BUDGET`) | yes (from the run's final assistant message) | yes (`read_run_outcome`) |
| `h-codex-review.sh` | an 19-line shim: `exec codex-impl.sh` with `CODEX_RUN_MODE=review` | **no** | **no** | yes (the AGENT writes it; `--report` + `NO-REPORT`) | no |
| `h-claude-review.sh` | a 19-line shim: `exec h-claude-job.sh` with `CLAUDE_JOB_ROLE=review` | **no** | **no** | yes (the AGENT writes it; `--report` + `NO-REPORT`) | no |

Measured: `grep -cE 'record_tree_state|TREE_|REVIEW-MODIFIED|REVIEW-NO-REPORT|REVIEW-NOT-SETTLED'`
counts 57 in `h-pi-review.sh`, **0** in `h-codex-review.sh`, **0** in `h-claude-review.sh`, 0 in
`codex-impl.sh` and 0 in `h-claude-job.sh`.

**Why this matters, and the limit of the fix.** The consumers (`job-check.sh:145`,
`ctl-status.sh:24`, `job-status.sh:351`) already read the four verdict words from the marker and
treat each as RED. So the record vocabulary is shared; what differs is that only pi's wrapper ever
WRITES the words. A Codex or Claude review that edits the tree, or settles in a non-success class,
leaves a marker whose line 1 can read `EXIT=0 OUTCOME=SUCCESS` and the consumers, having no verdict
line to find, report the run GREEN. That is A4 as filed.

Pi's approach cannot simply be copied: pi review runs with **no write tool**, so the wrapper
persists the report and the tree cannot move. Codex and Claude reviews run with **write
authority** (a role is a prompt, not a sandbox — operator 2026-12-13, AGC-10), so the report is
written by the AGENT and the tree CAN move on purpose (an easy fix under the reviewer's own
trailer, which the operator explicitly allows). A naive adoption of `REVIEW-MODIFIED-TREE` would
therefore brand every legitimate easy-fix review RED.

## Decision (proposed): split the verdict the tree comparison produces

1. **Every review wrapper records the tree before and after** — one shared helper, `record_tree_state`
   moved out of `h-pi-review.sh` into `lib.sh` so all three call the same code and the same
   `before_*` names. One definition, no second copy (the AGENTS.md rule that produced the harness
   refusals elsewhere).
2. **The comparison distinguishes WHO changed the tree, not merely that it changed.** The before-state
   record already carries HEAD, `HEAD`'s symbolic ref, `status --porcelain`, index flags, `info/exclude`
   and `diff HEAD --binary` (`h-pi-review.sh:290-345`). For Codex and Claude the wrapper additionally
   records **the reviewer's own commits**: every commit reachable from HEAD after the launch whose
   author trailer is the reviewer's route. A change under the reviewer's own trailer is an
   **ALLOWED easy fix** and is written as `REVIEW-FIXED-TREE=<n>`; a change with any other
   provenance (uncommitted edits, commits with another trailer, a branch switch) is
   `REVIEW-MODIFIED-TREE` and stays RED.
3. **The settled class is read by all three.** `read_run_outcome` (the marker's own line 1) moves to
   `lib.sh` too. A run in `NO-REPORT`, `CONTEXT-FULL`, `INCOMPLETE`, `ERROR`, `USAGE-LIMIT`,
   `EMPTY-COMPLETION*`, `TOOL-CALL-NO-TEXT` earns `REVIEW-NOT-SETTLED` for Codex and Claude, matching
   pi. A run in `SUCCESS`/`UNCOMMITTED` with a report on disk is the only clean path.
4. **The budget stop is pi-only, and stays pi-only.** Pi's `REVIEW-BUDGET` exists because pi review is
   an unbounded, tool-less reader the wrapper can starve; Codex and Claude reviews are interactive
   shells that terminate on their own. A Codex/Claude review has no budget word to write and needs none:
   the class check covers a run that never settled.

**Failure direction.** A wrapper that cannot decide provenance is `REVIEW-NOT-SETTLED`, never green.
A `REVIEW-FIXED-TREE` needs a positive trailer match; the absence of one is a modification.

## What must NOT change

- The **consumer vocabulary** (the four words) is fixed: `job-check`, `ctl-status`, `job-status`
  already read it and a new word means three edits and no gain. `REVIEW-FIXED-TREE` is an
  ADDITIONAL line the reader only needs when the tree moved under an allowed trailer; the existing
  red words are untouched.
- **`--report` for Codex and Claude stays the agent's write.** Pi persists the report because pi
  cannot; a Codex/Claude review already writes it, and moving that would invert the authority
  direction the operator chose. The wrapper only VERIFIES the report exists and is non-empty.
- **No role is enforced by narrowing tools.** The tree comparison is evidence, not a sandbox.

## Order of work (this is a design step, so the sequence is named before a patch)

1. Move `record_tree_state`, `marker_is_ours`, `read_run_outcome` into `lib.sh` unchanged; pi review
   sources them; suite witnesses still pass (they pin the func names).
2. Add the reviewer-trailer query (one `git log --format` over the range `before..HEAD`, trailer
   filter per wrapper's route) and the `REVIEW-FIXED-TREE=<n>` writer; witness both a matching
   and a non-matching trailer.
3. Wire both shims to record-compare-adjudicate after their `exec`-target job ends. The shim
   currently `exec`s; a `exec` cannot run code after the child exits, so the shim becomes a
   launcher that WAITS on a detached child and adjudicates — the same shape pi already uses in
   `set -m` (A7/A8).
4. New suite test: `test-review-adjudication.sh` — a clean review, an uncommitted edit, a
   reviewer-trailer commit (fixed and allowed), and a non-settled class, one per harness pair.
5. `job-check`, `ctl-status`, `job-status` learn `REVIEW-FIXED-TREE` as GREEN-WITH-NOTE.

## Not in scope

AGC-10's **template** work (the tracked role templates appended fail-closed, the "execute nothing"
ban removal, the series-reviewer scope paragraph) is the shared role contract, measured separately.
This note closes only A4's adjudication half and can land ahead of that.
