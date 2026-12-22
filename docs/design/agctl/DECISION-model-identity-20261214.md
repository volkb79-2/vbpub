# CTL-122, measured in the lab: `ANTHROPIC_MODEL` works on the Open Design route

Agent: vbpub-agctl · 2026-12-14 · Lab: `scripts/controller/lab.sh` container `agctl-lab1` (name unchanged,
credentials copied read-only, the cockpit's own settings file never touched).

## What the backlog predicted, and what the measurement says

CTL-122 assumed the Open Design route resolves models through the `ANTHROPIC_DEFAULT_<TIER>_MODEL` aliases, and that
deleting them risks sending a literal Anthropic tier id to the gateway (a 404 the launcher's base-URL check exists to
prevent). Four headless cases, one settings file each, all with the tier aliases deleted:

| case | model set by | exit | replied | answered model |
|---|---|---|---|---|
| `tier+real` (control) | `ANTHROPIC_DEFAULT_SONNET_MODEL=<real id>` + `--model sonnet` | 0 | yes | `deepseek-v4.1-flash-eco` |
| `anthropic-model` | `ANTHROPIC_MODEL=<real id>`, no `--model`, no tier vars | 0 | yes | `deepseek-v4.1-flash-eco` |
| `anthropic-model+argv` | `ANTHROPIC_MODEL=<real id>` + `--model <real id>` | 0 | yes | `deepseek-v4.1-flash-eco` |
| `none` | nothing | 1 | no ("There's an issue with the selected model (claude-sonnet-5-5)") | — |

**Measured:** `ANTHROPIC_MODEL` pinning the REAL id works on the Open Design route — it is honoured with or without an
explicit `--model`, and the route answers for the real id (`modelUsage."deepseek-v4.1-flash-eco"`). With nothing
pinned the CLI falls back to an Anthropic tier id (`claude-sonnet-5-5`) and fails on its own, which is exactly the
failure mode CTL-122 predicted, and it is loud (exit 1), not silent.

**The CLI flags the id it does not know.** Every case that answered (including the alias control) logged to stderr:
`[claude-code:unrecognized_model] {"model":"deepseek-v4.1-flash-eco","query_source":"sdk"}`. So the cost model of
that id is unknown to the harness, and it assumes `contextWindow: 1000000` for it — the `[1m]` the operator saw in
the footer. **This is the real finding: deleting the aliases does NOT remove the 1M assumption, because the guess
belongs to the harness's model table, not to the alias.**

## Consequences for the decision (DEC-002, DEC-006)

1. **Delete the aliases: yes, and pin `ANTHROPIC_MODEL`.** That is the only shape under which the session's
   printed id and the id the route answers for are the same one.
2. **Do NOT expect the footer to stop saying `[1m]`.** The window stays a guess until the harness knows the model.
   An explicit `autoCompactWindow` (the setting that already exists) overrides the guess for the COMPACTION
   calculation, so the correct fix is ONE tracked, derived number — not a tier relabel, and not "wait for the CLI".
3. **The launcher must refuse an unpinned model by name.** With nothing set the CLI invented `claude-sonnet-5-5`;
   a refusal at launch is cheaper than an auth-shaped error three seconds later.
4. **The shipped-vs-live drift (`200000` vs `300000`) must be reconciled in the same change** — it is DEC-006, and a
   shipped default that disagrees with the operand in force is worse than no default.

## CORRECTION (same day, after implementing): two of the four cases above were contaminated

The table above was measured with the probe inheriting this cockpit's environment. That environment
has the settings file's `env` block applied to every Bash call, so it carried the alias trio — and,
after the first probe ran, claude PERSISTED the resolved model into the lab's
`~/.claude/settings.json` top-level `model`, which made the next "no model anywhere" case answer for
the real id. The two conclusions that survive are the ones re-measured with a CLEAN environment and
the COCKPIT's own user-settings shape (`model: sonnet`):

- **`ANTHROPIC_MODEL=<real id>` outranks the user settings' `model: sonnet`** — a session with the
  aliases deleted and the pin present answers for `deepseek-v4.1-flash-eco` (exit 0).
- **Deleting the aliases ALONE fails loudly** — exit 1 on `claude-sonnet-5-5`, exactly the
  half-applied state, so the launcher refuses an unpinned session instead of reporting it later.
- `deepseek-v4-pro` and `deepseek-v4-flash` ARE served ids (measured directly); they stop being
  reachable through `--model opus|haiku` and are named in the refusal instead.

Implementation: `4657ee26f` (launcher refuses a tier word and an unpinned session; shipped
settings pin `ANTHROPIC_MODEL` and set `autoCompactWindow` 300000 — the route budget 328000 is the
ceiling, so the trigger sits below it; `scripts/test_docs_in_sync.py` guards the shape and the
shipped-vs-documented number, both failing on the pre-change file).

## Residual, still open

The interactive pane measurement (does the FOOTER print the real id once the alias is gone?) is NOT in this record:
the lab launch needs the folder-trust dialog answered before the footer exists, and the probe was cut for context.
The headless evidence above already settles the decision (the id is resolved from `ANTHROPIC_MODEL`); the footer line
is display confirmation for the same change, and it is queued as the first check when CTL-122 is implemented.
