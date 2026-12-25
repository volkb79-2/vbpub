# ── STATE front-matter (written by ctl; do not edit) ───────────────
# state-order: ascending          # newest section is the LAST one in the file
# state-seq: 0                    # highest seq assigned so far
# state-layout: log               # log | flat | standing+log
# ────────────────────────────────────────────────────────────────────

# Controller role: {{PROJECT}}

## What this role is for
Describe the work this controller exists to advance. Replace this prompt with the role's purpose.

## Scope
Name the project, repositories, directories, and decisions this controller owns. State what is outside its scope.

## First boundary
Name the first coherent result this controller should reach, and the evidence that will show it is complete.

## Handover numbering
The first handover heading is `## RESUME HERE #1 (<UTC stamp>, {{PROJECT}})`; increment the number for each later block. `resume-read.sh` selects the highest-numbered `## RESUME HERE #N` block from HANDOFF.md.
