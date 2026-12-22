# Unit 7 / B3 — the counterfactual, MEASURED on `b0e61dd5`'s own transcript

2026-12-14 · `scripts/controller` · decides whether a selector change is warranted

## What was measured, and with what

`nyxloom-harness 0.13.0` (the INSTALLED tool) on the transcript the finding cites:

```
/home/vscode/.claude/projects/-workspaces-vbpub/b0e61dd5-277f-4dab-98bf-6ed674342244.jsonl
142,024,952 bytes
```

Five extractions, `--preset readback --budget-tokens N --no-color`, block-classified
(block = the extractor's `---` separated paragraph). "prose" = a block that is neither an
`OPERATOR:` turn, an INTERVIEW answer, a header, nor a tool/effect line.

| budget | bytes | blocks | operator turns | prose blocks | `estimated_content_tokens` | `protected_content_tokens` | `overrun_tokens` |
|---|---|---|---|---|---|---|
| 30,000 (the hook's today) | 123,158 | 156 | 105 | **0** | 29,705 | 29,705 | 217 |
| 40,000 | 159,401 | 265 | 105 | 52 | 39,487 | 29,705 | 0 |
| 50,000 (0.13.0's own readback default) | 198,965 | 394 | 105 | 107 | 49,488 | 29,705 | 0 |
| 60,000 | 240,673 | 519 | 105 | 182 | 59,488 | 29,705 | 0 |
| 120,000 | 478,437 | 937 | 105 | 448 | 119,488 | 29,705 | 0 |

The two token counters are DIFFERENT facts and the distinction decides the reading:
`protected_content_tokens=29705` is the protected class's cost measured BEFORE any
allocation -- constant across every budget, because the transcript does not change.
`estimated_content_tokens` is what the document actually carries, and it is the one
that moves. At 30,000 the two are EQUAL (29,705 = 29,705): the protected class consumed
the whole allowance, and the 217-token overrun is the honest disclosure that it did not
even fit.

**The shape is a CLIFF, not a slope.** At 30,000 exactly zero prose blocks survive.
At 40,000 -- only 10,000 more -- 52 survive. The allocation is binary at the boundary:
either the protected class fits and prose gets the remainder, or it does not fit and
prose gets nothing at all. There is no gradient where prose is "a bit thin"; it is
either present or absent.

**The shape is a CLIFF, not a slope.** At 30,000 the protected class (105 operator turns and
the interview answers that ride with them) is the WHOLE document -- 29,705 tokens against a
29,705-token allowance -- and it overruns by 217, so the prose count is exactly ZERO.
At 40,000 -- only 10,000 more -- 52 prose blocks survive. The allocation is binary at the
boundary: either the protected class fits and prose gets the remainder, or it does not fit and
prose gets nothing.

## What this says about B3, and what it does NOT say

**The finding is REAL and is the mechanism it names.** `select.readback_select` keeps every
operator turn unconditionally and records `overrun_tokens` rather than dropping one; when the
protected class alone exceeds the budget, the remaining allowance for prose is zero. The
finding's own figures ("29,463 of 29,487 estimated content tokens") are the SAME shape: content
count nearly equal to budget, `overrun_tokens` positive, no prose. Reproduced here from the
transcript rather than from the delivered file.

**It is NOT a selector defect.** The selector does precisely what its documented contract says.
The damage is done by the **budget number**, and the number is wrong in two independent ways:

1. **It is a literal in the hook while the docs call it a host setting.** Fixed in `80c76ff4d`:
   the two budgets now derive from `context-policy.json`'s `controller` block, so changing them
   is a config edit, not a code edit. (The prep note proposed `.env.controller`; that file never
   reaches the hook -- Claude Code invokes the script directly and it never calls
   `controller_load_config` -- so that would have been dead config. See the commit message.)
2. **30,000 is BELOW the tool's own default for the same preset.** `0.13.0`'s `readback` preset
   documents `--budget-tokens 50000`; the hook overrides it downward to 30,000 and thereby
   lands *under* the protected class of any long controller session. The 30000 figure is not
   a considered bound -- nothing in the tree justifies it -- and it is the one number that
   decides whether a successor gets any recent prose at all.

## The behaviour change (a) is NOT available on this tool

The prep note's option (a) -- reserve the prose tail, so protected turns get
`budget - tail` -- cannot be exercised here: **the installed 0.13.0 lists no
`--tail-prose-tokens` option**, which `docs/CONFIGURATION.md` already records ("the 0.13.0
does not; otherwise it is left out and named in the record's `dropped` list"). There is no
tail knob to reserve. Option (a) is therefore not a candidate change for this tree today; it
would be a change to a newer nyxloom release, tested against a tool that has the option.

## The decision

**Raise the budget; do not touch the selector.** The release-worthiness test is what a
successor can act on, and the evidence says the same session goes from *no recent prose at all*
to *107 prose blocks* for 20,000 more tokens. That is the cheapest available fix and it needs
no selector code to move.

The operator decision required is the NUMBER, not the mechanism: the readback budget is now a
config key (`context-policy.json` -> `controller.readback_budget_tokens`), currently 30000
because that is what shipped. Changing it is a one-line reviewable change with a measured
justification. Candidates, in the order this measurement supports:

- **50,000** -- the installed tool's own default for this preset; the value a reader would
  expect if the hook did not override it. Measured: 107 prose blocks, no overrun.
- **a value computed from the session**, not a constant -- the real bound is "protected class
  fits", and only the extractor knows that size. That is a nyxloom-side request, not a
  controller change, and is NOT proposed here.

**Left explicitly undone:** no selector edit, no `layout.py` edit, no change to the
`readback` preset. Those belong to the tree whose code they are, and the measured evidence
says they are not where the loss comes from.

## Reproduce

```
T=/home/vscode/.claude/projects/-workspaces-vbpub/b0e61dd5-277f-4dab-98bf-6ed674342244.jsonl
for b in 30000 40000 50000 60000 120000; do
  nyxloom-harness extract "$T" --preset readback --budget-tokens "$b" --no-color > "/tmp/b3-$b.md"
done
```
