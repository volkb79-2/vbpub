# agctl — context economics and the existing gauge machinery (mapping before building)

Written 2026-12-05 for the operator's directive: *"deliver the controller-run
functionality, also the injection of context size so the agent knows at all how
beneficial compaction would be"*, and *"a simple cost model/optimizer/analyzer
that reports what an optimal compaction would be for model based on the
observed usage pattern ... no hard / pre-defined limit."*

**Purpose of this file.** Before `agctl` builds anything, record what already
exists so the work is integration, not re-invention (the operator's own
instruction: *"it is already working as bash script for pi impl as part of our
controller scripts — maybe you need to have agent do some mapping what we
actually have"*). It also states the cost model with numbers measured from a
real session rather than guessed.

## 1. What already exists (measured 2026-12-05)

| Piece | Path | What it does today |
|---|---|---|
| Context signal for **headless** pi implementers | `pi-ctx-extension.js` (8.1 KB) + `pi-impl.sh` | Appends a `[context]` note to the agent's own **tool results**, so the agent learns its context size without spending a call and no controller watches the session. At the hard limit, or after a compaction, only the calls needed to write the priming brief run. |
| Thresholds and note wording | `context-policy.json` (1.9 KB) | `soft_tokens 120000`, `hard_tokens 250000`, `step_tokens 20000`, `window_reserve_tokens 40000`, `hard_grace_calls 8`, `hard_max_blocked 8`, plus the exact note texts. `E021_SOFT` / `E021_HARD` override the two thresholds. |
| Session gauge (a file a controller can read) | `pi-live.py` | Writes `<run>.live` JSON with `latest_total_tokens` (last non-zero context figure), `latest_total_tokens_last_report`, and run liveness. |
| Context signal for an **interactive** controller (this role) | `hooks/ctx-hooks.py` + `context-policy.json` | `PostToolUse`/`PreToolUse` hooks deliver a note every 50k tokens; 200k INFORM, 250k URGE, **300k FORCED** (5-call grace, then only handover writes are allowed). |
| Compaction/restart machinery | `compact-resume.sh`, `clear-resume.sh`, `resume-lib.sh`, `resume-read.sh` | Pane restart with `/compact` then a typed resume prompt; `resume-read.sh` prints the role's state-file slices. |
| Cost **accounting** (not prediction) | `pi`'s `usage-totals.js`, per-message `usage` in every session record | Input/output/cacheRead/cacheWrite tokens and a `cost` object per call. This is the raw feed for the model below. |

**Consequences for the build.** (a) The *injection* mechanism (a note appended to
tool results, no spent call) already exists and is proven for both headless and
interactive roles; `agctl` should reuse `context-policy.json`'s shape, not invent a
second vocabulary. (b) What does **not** exist anywhere is (i) a way for a
controller to query *its own* fill on demand (this role reads 43 % from the
harness footer, not from an `agctl` verb), (ii) growth-rate statistics, and
(iii) the benefit/cost calculus of compacting *now* versus later. (c) The
thresholds are absolute token counts; the operator asked for no hard predefined
limit, so any `agctl` output must be an **advisory value** ("compaction is worth
X now"), never a gate.

## 2. The numbers, measured from this very session

From `~/.pi/agent/sessions/2026-12-05T11-39-10-912Z_vbpub-vbpub-agctl.jsonl`
(389 usage-bearing records, one interactive controller session on
`deepseek-v4.1-flash-eco`):

| Quantity | Measured |
|---|---|
| Input tokens (fresh reads) | 593,904 |
| **Cache-read tokens** | **58,580,096** |
| Output tokens | 472,024 |
| Cache-read share of all read volume | **99.00 %** |
| Output share of total tokens | 0.79 % |
| Output per call | median 397, p90 3,138, max 18,542 |
| Context fill, first → last call | 27,348 → 284,914 tokens |
| **Per-call context creep** | median **+608**, mean +303, max +15,910 |

**The single most important consequence:** 99.0 % of read volume is cache-read.
Fresh input was 1.0 %. Any cost model that prices "re-reading context" without
distinguishing cache-read from fresh input is wrong by two orders of magnitude
here. The operator's own remark (*"we usually hit like 99-99 % cache hit due to
small writes"*) is confirmed by measurement, not assumed.

## 3. The cost model

Notation, all token counts from session records, prices per million tokens
(exact figures for `deepseek-v4.1-flash`: `$0.30` input, `$1.20` output,
`$0.006` cache-read — the operator supplied these):

```
P_in = 0.30 / 1e6      fresh input
P_cr = 0.006 / 1e6     cache read
P_out = 1.20 / 1e6     output

C_turn(n) = P_in·freshIn(n) + P_cr·cacheRead(n) + P_out·out(n)
          = P_in·(N−cacheRead) + P_cr·cacheRead + P_out·out
          ≈ P_in·ε + P_cr·N + P_out·out        when cacheRead ≈ N (here ~99 %)
```

With `N` = current context fill, `n` = calls remaining, `c` = median creep per call:

```
Cost of CONTINUING for n more calls
  C_cont(n) = Σ_{i=1..n} [ P_in·ε + P_cr·(N + i·c) + P_out·out ]
            = n·(P_in·ε + P_out·out) + P_cr·( n·N + c·n(n+1)/2 )
```

```
Cost of COMPACTING NOW, then n calls at fill N'
  C_comp(n) = C_compact_call + P_in·H + P_cr·n·N' + n·(P_out·out) + P_in·ε·n
  where H = handoff/successor tokens written, and the next session READS H as
            FRESH input (no warm cache in a new session) — the operator's key
            point: "the followup read in the next session — straight up like
            70k probably which is real read and no cache read."
```

The break-even the operator asked for falls out directly. Compaction pays when

```
C_cont(n) > C_comp(n)
⟺ P_cr·c·n(n+1)/2  >  C_compact_call + P_in·H + P_cr·n·(N'−N)
```

Ignoring the small `P_out·out` terms (they are equal on both sides), and with
`ΔN = N − N'` (the context actually saved):

```
n* ≈ ( 2·(C_compact_call + P_in·H) / P_cr − ... ) / (c + ΔN)     [solve the quadratic]
```

Practical reading with the measured numbers: `P_cr` is **50× cheaper** than
`P_in` (0.30/0.006). So `H` fresh tokens cost as much as **50·H** cache-read
tokens: with `H ≈ 70k` that is ≈3.5 M cache-read-equivalent tokens.

The break-even is short and it is *favourable*, which is the opposite of my
first guess. With `N = 280k`, `N' = 60k`, creep `c ≈ 600` (the creep term cancels
because both sides pay it):

```
n* = P_in·H / (P_cr·(N−N')) = 50·70k / 220k ≈ 16 calls
```

Checked by direct simulation at those constants:

| calls remaining | continue | compact now | winner |
|---|---|---|---|
| 10 | $0.01700 | $0.02460 | continuing (by $0.0076) |
| 50 | $0.08859 | $0.03900 | **compaction** (by $0.0496) |
| 100 | $0.18618 | $0.05700 | **compaction** (by $0.1292) |

So compaction pays from **~16 calls** onward at a high fill. This is the number
`agctl context --advice` should report as a verdict, together with the
unmeasured terms below — `C_compact_call` can only push the break-even later,
never earlier. The earlier claim in this file that compaction is "usually not
worth it on token price" was wrong, and it was wrong in the direction that would
have made the tool advise against the cheaper option.

**Therefore the decision is not a token-price decision.** What compaction buys is
(a) headroom against the window, (b) insurance against a *cache miss* (a cold
prompt resends the whole context as fresh input: at `N = 280k` that is
`P_in·280k ≈ $0.084` versus `P_cr·280k ≈ $0.0017` — a **50×** penalty for one
miss), and (c) an escape from attention degradation. The token arithmetic above
already favours compaction from ~16 calls out, so (a)-(c) are upside on top. A defensible `agctl` report is therefore **two numbers**,
never one:

```
value_of_compaction_now = triple(
    token_delta   : C_cont(n) − C_comp(n)                 (often NEGATIVE — say so),
    window_margin : (window − N) / c                      (calls of headroom at current creep),
    cache_risk    : P_in·N − P_cr·N                       (what one cold prompt costs extra),
)
```

## 4. What `agctl` should expose (the smallest useful verbs)

1. **`agctl context`** — my own fill, model, effort, context window, creep rate
   (median of the last k deltas), and **calls-of-headroom at current creep**. This
   directly answers the operator's *43 %* observation and makes it queryable
   on demand instead of read from a footer.
2. **`agctl context --stats`** — per-run token statistics: the table in §2, from
   the session records, including the cache-read share and the output share. This
   is what makes cost visible; without it "reasoning-heavy" runs are invisible.
3. **`agctl context --advice <model>`** — the §3 triple for the current session,
   priced with that model's numbers, stating plainly when compaction is **not**
   worth it in token terms.
4. Reuse **`context-policy.json`** as the vocabulary (fill, soft, hard, step,
   window, reserve). No second threshold format, no hard gate: `agctl` advises,
   the harness thresholds still enforce.

## 5. Open questions the build must settle (do not guess)

1. **Interactive-role self-query.** The hooks know the fill (they read the
   transcript). An `agctl context` verb run *by the agent itself* has no hook
   context: it must re-derive the fill from the session JSONL (the same file the
   hook reads) or from `pi-live.py`'s gauge for headless runs. Which source is
   authoritative per run kind must be decided and recorded.
2. **Window per model.** The fill is absolute; the fraction needs the model's
   window. `pi` RPC `get_available_thinking_levels` proved there is per-model
   metadata available; the window figure's authoritative source is unmeasured.
3. **`C_compact_call`.** The cost of the compaction call itself must be measured
   (one real compaction, its `usage` record), not estimated — it is the largest
   term in `C_comp` and the term I have no measurement for.
4. **Handoff size `H`.** The operator estimates ~70k; it enters the formula
   linearly, so an error here moves the break-even proportionally (70k → 140k
   moves ~16 calls → ~32). Measure it: `H` is the successor brief plus the next
   session's first read, and both are countable.
5. **Cache-miss probability.** `cache_risk` needs a probability, not just a
   price. Until measured (expiry, tool changes, model switches), report it as
   "what a cold prompt would cost", never as an expected value.

## 6. Method note

Every figure in §2 came from one command over one session file, and the same
command works on any session. The operator asked for a prompt to obtain a
second opinion on the calculation; the honest ask is **"check this formula's
break-even against a simulation over the recorded sessions"**, because the
formula above is algebra on measured constants and its weak point is the
assumption `cacheRead ≈ N`, not the arithmetic.
