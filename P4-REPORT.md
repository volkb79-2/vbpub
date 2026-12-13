# P4 report — the two hostobs coverage lanes now declare the same source roots

Base `d87f0be08` on `main`. Five work commits plus the commit that adds this report; every
commit carries the one required trailer. No lane ran in the cockpit.

## Diff summary (`git diff --stat d87f0be08..HEAD` before the report commit)

```
 hostobs/CHANGES.md                 |   7 ++
 hostobs/README.md                  |   9 +-
 hostobs/assay.toml                 |  13 ++-
 hostobs/docs/CONSUMERS.md          |   7 +-
 hostobs/docs/DESIGN-GUIDE.md       |  11 ++
 hostobs/run-gate.toml              |   9 +-
 hostobs/tools/check-assay-roots.py | 208 +++++++++++++++++++++++++++++++++++++
 7 files changed, 250 insertions(+), 14 deletions(-)
```

Commits:

```
9d528af27 P4: declare `bins/probe/src` in the assay-r2 source roots
8aa4720ce P4: check-assay-roots.py refuses a two-lane root mismatch
889eb581d P4: DESIGN-GUIDE states why the two lanes' root lists are equal
968565ade P4: CHANGES records the assay-r2 root parity fix
7859f5b6a P4 self-review: sync the lane comments and adopter docs with the widened R2 surface
```

## The items

1. **Root added** (`9d528af27`, one line). `bins/probe/src` is appended to
   `[lanes.assay-r2.judge].source_roots`; both lanes now declare the same eight entries, in the
   same order. No entry was reordered, renamed or merged, and `mode`, `fail_under`,
   `base_source`, budgets, isolation lists and `judge.targets` are untouched.

2. **The check** (`8aa4720ce`). `hostobs/tools/check-assay-roots.py` (stdlib only, `python3 -I`
   safe) reads `hostobs/assay.toml` with `tomllib` and:
   - compares `assay-r1` and `assay-r2` `source_roots` **in both directions**, emitting
     `assay-r2: source root 'X' is missing; assay-r1 declares it ...` and the symmetric
     `assay-r1: ...; assay-r2 declares it ...`;
   - checks every `judge.targets` entry of every `mode = "whole_target"` lane against that
     lane's roots, refusing a target under no root;
   - passes silently with exit 0; drift is exit 1, an unreadable declaration exit 2.

   It runs in the `lint` lane (`hostobs/run-gate.toml`) immediately after
   `python3 -I tools/check-lints-mutation.py .`, as both
   `python3 -I tools/check-assay-roots.py` and `python3 -I tools/check-assay-roots.py --self-test`.

   **Mutations the assertions kill** (applied by `--self-test` to a deep copy of the parsed
   declaration, each asserting the exact refusal text):
   - `assay-r2` root set: delete `bins/probe/src` from `assay-r2` → kills the r1→r2 direction
     (the real drift this package fixes);
   - `assay-r1` root set: delete `crates/model/src` from `assay-r1` → kills the r2→r1 direction,
     so a one-way comparison cannot pass as an equality;
   - target containment: append `crates/eval/src/lib.rs` to `assay-r1` `judge.targets` → kills
     the target-under-root assertion (HOB-130's `ERROR/BAD_LANE_CONFIG` mode).

   Order is deliberately not compared: it does not change which files a root covers. That is
   stated in the script docstring.

3. **Why** (`889eb581d`, wording refined in `7859f5b6a`). `hostobs/docs/DESIGN-GUIDE.md` gains
   one paragraph in "Gates and coverage": the two root lists are declared equal on purpose,
   the equality and target containment are tested by `tools/check-assay-roots.py` in `lint`
   with `--self-test`, and a difference would make the two halves of a release verdict describe
   different trees (coverage no mutation reaches, or mutants no coverage target judges).

4. **CHANGES** (`968565ade`). One `Fixed (P-4)` entry states the seven-vs-eight root fact, the
   added root, and the check.

The fifth commit is the self-review fix described below.

## Self-test and witness output

Baseline and self-test are silent (the lint lane's silent-success convention):

```
$ cd hostobs && python3 -I tools/check-assay-roots.py ; echo $?
0
$ cd hostobs && python3 -I tools/check-assay-roots.py --self-test ; echo $?
0
```

A real-file witness was made in `/tmp`, each case a copy of `tools/check-assay-roots.py` beside a
mutated copy of `assay.toml`:

```
== drop-r2 ==           # bins/probe/src removed from assay-r2
check-assay-roots: assay-r2: source root 'bins/probe/src' is missing; assay-r1 declares it (the two lanes must judge the same roots)
EXIT=1
== drop-r1 ==           # crates/model/src removed from assay-r1 (first line shown; the five model targets follow)
check-assay-roots: assay-r1: source root 'crates/model/src' is missing; assay-r2 declares it (the two lanes must judge the same roots)
EXIT=1
== stray-target ==      # crates/eval/src/lib.rs appended to assay-r1 targets
check-assay-roots: assay-r1: judge.targets entry 'crates/eval/src/lib.rs' is not under any declared source root
EXIT=1
```

The script was also run from `/tmp` by absolute path (exit 0 both modes), so it does not depend
on the caller's cwd. `hostobs/assay.toml` and `hostobs/run-gate.toml` both parse with
`tomllib` after the edits.

## Self-review (the whole `d87f0be08..HEAD` diff)

Findings fixed in `7859f5b6a`:

- The `assay.toml` R2 header and its `source_roots` bullet still said the lane judged seven
  crates / seven crate roots. They now name the same eight roots `assay-r1` judges.
- README's two R2 summaries ("seven crates", "the seven judged crates") and CONSUMERS' two
  ("seven crate `src` roots", the explicit root list without `bins/probe/src`) are the user-facing
  descriptions of exactly the surface this package widened; they are synced.
- DESIGN-GUIDE said `--self-test` re-proved "both refusals" while it actually proves three
  assertions; the sentence now says "every refusal" and names the three mutations.
- The lint-lane comment said the self-test re-proves "on every gate"; it runs in `lint`, so it
  now says "in every `lint` run".

Consciously left:

- `run-gate.toml`'s `[lanes.assay-r2]` comment still says "six judged crates" and its
  `description` says "five judged crates". Both predate this package and are already owned by
  HOB-98(b); the brief forbids touching the backlog, and fixing unrelated stale counts here would
  widen a one-line package.
- `judge.targets` count and target list were not changed; only containment is checked.
- Duplicate roots are not treated as drift (a duplicate does not change which files are covered).

## What I did not verify

- No gate lane ran: `lint`, `selftest`, `conformance`, `assay-r1` and `estate-lint/suite` are the
  controller's serial v1001 evidence against the committed head.
- No cargo or Rust compile probe; this package touches no `.rs` file.
- The script ran under the cockpit's CPython 3.14.10, not the gate image's Debian CPython 3.13.5.
  It uses only `tomllib` (3.11+) and other stdlib modules, but the execution environment itself
  is unverified here.
- `assay` itself was not run, so the widened `assay-r2` lane load and a non-empty `bins/probe/src`
  mutant set are not measured.
- The new steps were run in isolation, not as part of the full `lint` argv (which runs
  `cargo fmt`, `clippy`, `doc`, `deny`, `check-lints.sh` and the mutation lint).
- The backlog was not edited (per the brief), so any HOB entry/closure for this subject remains
  the controller's.
