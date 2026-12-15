# Unit 7 prep — B3 readback-selection, measured counterfactual plan

2026-12-14 · `nyxloom/session-extract` (selector) + `scripts/controller/hooks/ctx-hooks.py` (caller)

**The finding (B3, from `REVIEW-2026-12-14-foldin.md` §B3).** "the first-live footer confirms
151 protected operator turns consuming 29,463 of 29,487 estimated content tokens and only 2 of
2,019 assistant prose records retained, while `layout.py:40` gives operator turns priority over
the prose tail."

**Measured 2026-12-14 (this session, three readbacks of the SAME session):**

| readback | budget | protected turns | prose kept / dropped |
|---|---|---|---|
| `f3ed8304-…-11.md` | 30000 | 7,990 | 338 / 465 (34,521 tok) |
| `f3ed8304-…-12.md` | 30000 | 1,366 | 194 / 0 |
| `f3ed8304-…-13.md` | 30000 | 0 | 98 / 0 |

So `b0e61dd5-…-1.md`'s starvation is **not** the selector being universally wrong — it is the
selector reacting correctly to a session whose protected operator turns alone exceed the
budget. The three cases above are the SAME code deciding three different allocations.

**What is actually wrong (and what is not).**
- NOT wrong: `select.py:285-305` keeps operator turns unconditionally, and `:297-305` records
  `budget_overrun_tokens` when the protected class exceeds the budget. That is a designed,
  disclosed limit.
- Wrong-ish: the caller (`ctx-hooks.py:1542-1545`) hard-codes `READBACK_BUDGET_TOKENS=30000` and
  `READBACK_TAIL_PROSE_TOKENS=10000` as **Python literals in the hook** while `.env.controller`
  declares neither key. That is the same "default in code, documented as a host setting" defect
  `tests/test-config-centralized.sh` exists to catch (F2/F4 in `REVIEW-TOOLING-UNIFICATION`).
  A session whose turns need more room has no config knob; the operator must edit code.
- Wrong-ish: when protected turns consume the budget, the prose tail gets **zero** and the readback
  carries NO recent prose at all, while `layout.py:30-40` promises "the most recent prose … plus
  the delta". The promise and the allocation disagree, with no disclosure SPECIFIC to the tail
  (the footer's `overrun_tokens` is about the protected class, not about the lost tail).

**The counterfactual that decides B3 (run BEFORE changing anything).** Re-extract
`b0e61dd5`'s transcript twice:
1. `--preset readback --budget-tokens 30000` (today) → counts;
2. `--preset readback --budget-tokens 30000 --tail-prose-tokens 10000` **reserved-first**: does
   reserving the tail (so protected turns get `budget - tail`) change what a successor can act on?
   The measurement is a human read of both outputs, not a byte count: a primer with 10 k of the
   newest prose and 20 k of operator turns vs 29.5 k of operator turns and no prose.

**If the counterfactual supports reserving the tail**, the change is one of:
- (a) reserve `tail` from `budget` inside `readback_select` when `content_limit_tokens` is set
  (the layout already computes the tail first and passes the remainder) — check `layout.py`'s
  call order before choosing this, because the tail may already be spent;
- (b) make both numbers config keys in `.env.controller` (`CTX_READBACK_BUDGET_TOKENS`,
  `CTX_READBACK_TAIL_PROSE_TOKENS`), read by `env_int`, with the literals deleted — a config
  fix with no selector change, and the MINIMAL safe half.

> **OUTCOME (2026-12-15).** (b) LANDED in `80c76ff4d`, but NOT as this note proposed: the two
> budgets went to **`context-policy.json`'s `controller` block**, not `.env.controller`.
> Claude Code invokes `ctx-hooks.py` directly (`settings.json` names the script path) and the
> hook never calls `controller_load_config`, so an `.env.controller` key would never reach it --
> dead config, and the centralisation test would have failed it as such.
> **(a) IS UNAVAILABLE, not deferred:** the installed nyxloom 0.13.0 lists no
> `--tail-prose-tokens`, so there is no tail to reserve and the counterfactual in the form
> this note proposes cannot be run. The counterfactual that WAS run is
> `UNIT7-B3-COUNTERFACTUAL-2026-12-14.md`; it moves the finding from the selector to the
> budget NUMBER (30000 -> 0 prose blocks; 50000, the tool's own default -> 107).

**(b) is safe alone and should land first**: it removes two literals the centralisation test
should have caught, and gives the operator the knob the docs already promise. **(a) is the
behaviour change and needs the counterfactual above, on `b0e61dd5`'s own transcript, before a
byte of selector code moves.**

**Not in this note's scope:** AGC-16's live pressure verb (a separate nyxloom-harness item).
