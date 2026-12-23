# Operator-log extract (CTL-163, 2026-12-23)

The old `.controller-state/operator-decisions.md` was an ESTATE-WIDE operator log from the
main-controller era, not main's own decisions.

## Attribution: COMPLETE (0 of 51 remaining)

The FIRST pass was mechanical -- each section attributed to its single most frequent project
keyword -- and left 51 of 123 sections unattributed because the log's sections are CONVERSATIONS,
not records: one operator turn routinely answers an assay question and a platform cgroup question
under one timestamp. Operator instruction 2026-12-23: *"we need a intelligent non-mechanical
analysis of the old decisions and attribute the so far 51 undecided sections. no hand-review by me,
you do it."*

The SECOND pass (2026-12-23) attributes at DECISION granularity: a section carrying three
projects' decisions appears under all three, same verbatim text. 0 of 51 remain. Verified
programmatically: every section is reachable from >=1 project file and byte-identical to the
archive copy (md5 ee2d75fe9cf48fb5793080f53e6a2cda).

**The tracked index -- status, supersession and the operator's own wording per decision -- is
`docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md`.** Read that
first; these files are the verbatim text it cites. This directory is git-ignored, so the INDEX is
what survives a `git clean`.

Project files: per-role names only. `estate.md` holds decisions that bind every role and belong in
the PROGRAM-*/ template, not in one project's DECISIONS. `vbpro.md` belongs to a different repo.

## Originals (all three md5 ee2d75fe9cf48fb5793080f53e6a2cda)
- `.controller-state/main/DECISIONS-FROZEN-ARCHIVE.md` -- the live frozen archive.
- `.controller-state/archive/operator-decisions-2026-12-23/operator-decisions.md` -- untouched.
- The state ROOT's `operator-decisions.md` was **REMOVED 2026-12-23 on operator instruction**
  ("why did you leave the old original in place? we should remove it now"). Verified first that it
  had no production reader and no test reader: `resume-read.sh` prints the frozen archive, and the
  test that mentions the path uses a fixture string, not the live file.

sections 123; unattributed 0; project files 15.
