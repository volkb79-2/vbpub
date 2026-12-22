# Finding: an orchestration edit can land while the bootstrap doc and graph disagree

**Status:** OPEN — filed, not fixed. One proposed fix, with the evidence that picks it.
**Filed:** 2026-12-13 by the vbpub-cmru sub-controller (session `1b51f133`).
**Measured at:** `main` = `7269aff34` (live), plus the historical commits named below.
**Scope note:** this is an estate-observability defect that cmru's own scope triggers. The fix
belongs to whichever owner holds the lane wiring (see §5). It is filed here because cmru's
gate lane is where it was proven unable to see the drift.

## 1. The defect in one paragraph

`docs/BOOTSTRAP-FROM-ZERO.md` carries a fenced `project-order` block that must agree with the
dependency graph in `cmru.orchestration.toml`. `estate-lint` owns the test that compares them
(`estate-lint/tests/test_estate_dependency_levels.py::test_the_bootstrap_doc_order_agrees_with_the_graph`).
But **`estate-lint` has no `cmru.toml` and is absent from the dependency graph**, and **neither
`cmru`'s gate lane nor any other lane runs estate-lint as part of judging an orchestration
change**. So a commit can edit `cmru.orchestration.toml`, register a project, and leave the doc
stale — and every gate that runs over it can still pass, because the only test that would
notice lives in a lane nobody invoked.

## 2. What actually happened (measured, not remembered)

`c36bc5a6e` ("feat(tester-unified): register the image release on tester-base", KI-204) added
`tester-unified` to `cmru.orchestration.toml`'s graph and to that file's own LEVELS comment, and
did **not** update `docs/BOOTSTRAP-FROM-ZERO.md`.

| commit | doc levels vs graph | guard test present? | consequence |
|---|---|---|---|
| `c36bc5a6e` | **graph gained `tester-unified`; doc did not** | yes (1) | MAIN WAS RED from this commit |
| `82ee8f0e6` ("estate: the bootstrap table learns `tester-unified` (c36bc5a6e left it out)") | agrees | yes | fixed it — 2h19m later, by a SEPARATE session |
| `a0ff0acb6` | agrees | yes | no drift |

The guard test existed at the drift commit, so this is **not** "nobody wrote a test". The test
was right and would have failed. It was never run over the change that broke it.

Current state is **green**: `estate-lint` at `main` = `7269aff34` runs 18 tests, all passing.

## 3. The decisive detail: this was cmru's own scope

`c36bc5a6e` touched `cmru.orchestration.toml`, `tester-unified/*`, and nothing else — the
orchestration file and the tester-unified image are exactly the scope `vbpub-cmru` owns. The
change was gated; the gate passed; the doc went stale anyway. So the gap is not "some other
project changed something I don't watch". It is: **the lane that judges an orchestration change
does not include the one test that validates the orchestration file against its published view.**

`82ee8f0e6`'s own commit message states the failure mode in the same terms ("estate-lint's
`test_the_bootstrap_doc_order_agrees_with_the_graph` fails on `main`"), and records that the
out-of-date assertion fired. That session fixed the doc. It did not close the hole in the lane.

## 4. Why the two wrong fixes are wrong

- **"Regenerate the doc."** That was done (`82ee8f0e6`) and it recovered main, but the next
  orchestration edit re-opens the hole. The measurement above is two commits apart, with the
  guard present and passing at both ends.
- **"Add a test."** The test exists, is exact (`doc == _graph_levels(report)`, not a heuristic),
  and **predates both commits** — it is in `c36bc5a6e`, `a0ff0acb6` and `82ee8f0e6` alike. Adding
  another copy of a test that already correct would not have run where the drift was made either.

## 5. The proposed fix: make the lane trigger, not the test, the subject

Any commit that changes `cmru.orchestration.toml` (or any project's `cmru.toml`, since both feed
the graph) must be judged by the estate-lint lane in the same gate run. Concretely, one of:

1. **Preferred — a trigger on the cmru gate lane.** `cmru/run-gate.toml` gains a step that runs
   `estate-lint`'s tests when the change touches an orchestration or `cmru.toml` file. This is the
   smallest change with the widest coverage: cmru is the project every orchestration edit
   already gates through.
2. **Alternative — register `estate-lint` as a graph project.** Give it a `cmru.toml` and a level,
   so it participates in the estate's own gate prerequisites and cannot be edited around.
   This is larger and changes the release order, so it is the slower option.

Prefer (1) unless there is a reason estate-lint must be a graph participant in its own right.

**Whoever takes this should confirm what "run estate-lint" means concretely on a gate host** —
its lane needs `PYTHONPATH={worktree}/cmru/src:{worktree}/libraries/worktree/src` and
`/opt/tester-venv/bin/python3` (see `estate-lint/run-gate.toml`), and it is budgeted at 10m.
A cmru gate that adds a 10m lane to every run is expensive; a trigger that adds it **only** when
an orchestration file is in the diff is not. That conditional is the point of the fix.

## 6. How to verify the fix is real

Plant the drift and watch a gate catch it. Add a harmless project to
`cmru.orchestration.toml`'s graph **without** the doc, run the cmru gate lane, and require it to
FAIL on `test_the_bootstrap_doc_order_agrees_with_the_graph`. A gate that passes is proof the
trigger is still missing — which is exactly how the original gap survived.
