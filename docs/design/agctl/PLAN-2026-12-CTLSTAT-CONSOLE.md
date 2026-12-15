# PLAN — the ctlstat console (AGC-25's remaining consumer)

**Operator direction, verbatim (2026-12-15):**
> "AGC-25 — what 'console half' meant: **yes we should have it**, extend to tmux info if
> avail (use of tmux is optional)."

**State of the ground it stands on (measured 2026-12-15, do not re-derive):**

- `agctl state emit|show|list` EXISTS (`2b4480a69`, DEC-007/DEC-008). `list` enumerates every
  session's last claim, newest first, with `compacts_cheaply`/`awaits_human` per row.
  This is the primitive the console was blocked on.
- `ctlstat` itself is a **REQUIREMENTS document with no executable**
  (`docs/design/ctlstat/REQUIREMENTS.md`, §15.1). Its `Progress` column derives from files and
  git, never from the session, so it cannot distinguish "working quietly" from "waiting for a
  human".
- **`agctl` is not installed in the cockpit** (`command -v agctl` exits 1). A console that
  shells out to `agctl` will not work live until the wheel lands. **This plan is therefore
  sequenced AFTER the wheel** — the console is the wheel's first real consumer, which is a
  good reason to do them in that order.
- tmux usage in this estate is **optional**, so tmux absence must never be an error.

## 1. What the console answers

One command, one screen, for the operator's two actual questions:

1. **Is this session at a point where compaction is cheap?**
2. **Is it waiting on a human?**

Plus what a controller needs to triage: which project, what phase, when it last claimed state,
and whether it is alive.

## 2. Where it lives — and the constraint that decides it

The natural home is `ctl-status.sh` (the snapshot an operator already reads), but that is the
**exact trap DEC-008 recorded**: `agctl` is not installed, so a snapshot shelling out to it
would break the surface it was meant to improve. Two candidate homes:

- **A (recommended): a new `agctl` verb, `agctl console`** (or `state console`). Reads the
  state claims, the tmux pane map when available, and the run registry; prints a table and
  a `--json` form. It becomes available the moment the wheel installs, and `ctl-status.sh`
  can later call it — in that direction, a missing binary degrades to "no console" rather
  than a broken snapshot.
- **B: `ctl-status.sh` grows the column directly.** Cannot ship until agctl is installed
  anyway, and puts the logic in a snapshot script that has no tests of its own.

**Recommendation: A**, because it is the wheel's first consumer and keeps the console
testable at the CLI boundary (the same rule that made `test_cli_restart_preflight.py`
necessary when `restart-due`/`preflight` bodies had never been executed).

## 3. The columns

| column | source | when absent |
|---|---|---|
| `session` | state claim | a row per claim; no claim = no row |
| `project` | the claim's directory / role | blank |
| `phase` | the closed STATE vocabulary | `UNKNOWN` if unreadable, never blank |
| `at` | the claim's stamp | `at=unknown` (the text form already does this) |
| `compact?` | `compacts_cheaply` | `unknown` |
| `awaits-human?` | `awaits_human` | `unknown` |
| `next` | the claim's `next="…"` | omitted |
| `pane` | tmux, WHEN AVAILABLE | omitted, never `ERROR` |
| `alive` | a per-pane liveness read | omitted |

**Two hard rules carried from the existing verb:** a claim with no stamp sorts LAST, not first
(an older writer's claim is not evidence of being the most recent); and an unreadable directory
renders `UNKNOWN`, never "no session has spoken" — `Path.glob` swallows `OSError`, which is
how that defect got in the first time.

## 4. tmux enrichment, the optional half

- Read the pane map ONCE (`tmux list-panes -a -F …`), and treat a nonzero exit or an absent
  `tmux` binary as **"not available"**, not as an error. `command -v tmux` first.
- Match a claim to a pane by `PI_CTL_NAME` / window name; a claim with no matching pane
  simply has no pane column filled.
- **Never signal a pane.** This is a read-only console; `kill-pane` and friends are out.
- The pane map is a *corroboration*, not the source of truth: the estate's rule is that a
  STATE line is a CLAIM, and ctlstat scores effects. So the console may show
  "claimed READY-FOR-COMPACT, pane shows a running turn" as a visible disagreement rather
  than resolving it silently.

## 5. Witnesses required before DONE

The same absence-for-emptiness discipline the state verbs already carry:

1. an unreadable state directory → `UNKNOWN`, not an empty table;
2. an ABSENT state directory → "no session has claimed a state" (a real answer);
3. a claim with no `at` sorts last and prints `at=unknown`;
4. **tmux absent → every pane column omitted, exit 0** (the optional-tmux rule);
5. tmux present but the pane dead → the row says so, and nothing signals anything;
6. `--json` carries exactly the text-form facts plus the pane fields when present.

## 6. Explicitly NOT in this plan

- No new `phase` value: the vocabulary is CLOSED (DEC-007) and a new phase is a docs change.
- No writing: the console reads. `state emit` remains the only writer.
- No daemon and no polling loop: see `PLAN-2026-12-PRODUCT.md` §6 for the push condition.
