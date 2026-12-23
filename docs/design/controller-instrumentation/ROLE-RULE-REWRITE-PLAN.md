# Plan — rewrite `ROLE_RULE` so the SessionStart greeting points at the SKILL, not at script calls

Status: **NOT STARTED** (deliberately). This is the last piece of the operator's original bar:

> *"the agctl/controller scripts skill should be used to do anything needed / derived dynamically.
> the user should not need to know how to call scripts, all in the skill."*

## Why it was not done in the CTL-171 round

`ROLE_RULE` (`scripts/controller/hooks/ctx-hooks.py:353`) is ~20 lines of literal text, and
`test-ctx-hooks.sh` pins **~15 separate assertions** on it (lines 719–779). A rewrite is therefore a
TEXT change AND a TEST change, and it must keep every one of these green:

| pinned string | test line | why it must survive |
|---|---|---|
| `CONTROLLER RESUME` | 380, 945, 1272 | the greeting's identity; `text.startswith(...)` |
| `FIRST COMMAND is ONE tool call` | 725 | the whole point: ONE call, not a paragraph of commands |
| `scripts/controller/resume-read.sh <topic>` | 724 | the sub-controller's first read |
| `resume-read.sh main` | 723 | main's own first read |
| `DERIVED PROJECT CONTROLLER roles (from on-disk state)` | 752 | AGC-41: the DERIVED line is the ONLY role list |
| `brand-new (vbpub-brand-new)` / `main (vbpub-main)` | 754, 756 | the derived list actually names roles |
| `the file decides` | 779 | HANDOFF slice rule stated as the FILE's rule |
| `ListAgents`, `write your state file at the next boundary` | 728, 729 | the reality-check and closing lines |
| NOT `platform, core, assay, hostobs, edge, rollback` | 770 | the stale static list must never return |
| NOT `for platform and assay also` | 772 | the stale carve-out must never return |

## The change

Keep the greeting's SHAPE (CONTROLLER RESUME, FIRST COMMAND is ONE tool call, the derived list)
and replace only the *script-instruction paragraph* with a pointer at the skill:

- MAIN: instead of naming `PROGRAM-*/PRIME-main-controller.md` + the HANDOFF slices by path, say
  *"invoke the `controller-onboarding` skill; it derives your role and reads exactly these slices
  in one call"* — then keep the derived list, because a session with no carrier needs it.
- SUB-CONTROLLER: same, and `resume-read.sh <topic>` stays ONLY as the fallback named when the
  skill is unavailable (a harness without the skill installed still needs a first command).
- Delete the per-slice path enumeration (`(1) …/STATE.md (2) …/handovers/… (3) …/PROGRAM-*/PRIME-<topic>.md
  (4) PROGRAM.md sections`). That enumeration is what a successor reads INSTEAD of the skill, and
  it is now WRONG for every role with an own `PRIME.md` (CTL-167 made the role's own prime win,
  so naming `PROGRAM-*/PRIME-<topic>.md` as "the rules" misdirects — the same class as CTL-171).

## Order of work

1. Edit `ROLE_RULE` to the shape above.
2. Update `test-ctx-hooks.sh` in the SAME commit: keep every assertion in the table green; replace
   the assertions that pinned the REMOVED path enumeration with assertions that the skill is named
   AND that the stale `PROGRAM-*/PRIME-<topic>.md` instruction is GONE (a `not_contains`).
3. Prove the change: a fixture whose role HAS an own `PRIME.md` must show the greeting NOT naming
   `PROGRAM-*/PRIME-<role>.md` as the rules source.
4. `TESTER_VENV=/opt/mdt/venv bash scripts/controller/tests/run-suite.sh` — green by `^FAIL` count
   AND exit code.

## Do NOT

Do not empty `ROLE_RULE`: `test-ctx-hooks.sh:775` explicitly exists so that emptying it fails
(*"Without this, emptying ROLE_RULE entirely would pass"*). The greeting must still carry the
derived list and the file-decides rule.
