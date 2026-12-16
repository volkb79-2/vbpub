# Review and integration proposal: adaptive successor economics

> **Provenance (added 2026-12-16):** this is the reviewed candidate's own `REVIEW.md`, salvaged VERBATIM
> from `~/controller/work/compaction-simulator-v2/` (a scratch tree in NO git repository) before that
> tree is retired. Its engine was ADOPTED into `src/agctl/context/` (model/boundary/live, with the
> candidate's `webui.py`, `ui.html` and distribution identity deliberately dropped), and its equations
> live in `docs/CONTEXT-ECONOMICS.md`. Read the sections below that the shipped doc does NOT cover —
> "Proposed phase event contract" and "Improve the handoff contract" — those are still design input
> for the live adapter and the handover brief, not history.

**Status:** standalone integration candidate 0.2.0, not a vbpub patch. Public main inspected 2026-12-06; local controller state, raw Pi telemetry, actual installed `cli-extended`, registered gates and private worktrees were not accessible. Numerical examples are synthetic. Do not treat this report or the code as production-approved.

## Finding: optimize a renewal process, not a fixed threshold

A fresh successor starts cold by project contract. Its baseline prompt, original goal, handoff and selected rereads differ by work unit; neither B (ready-state prompt size) nor K (total transition cost) is fixed. Each orientation request bills its fresh input, already cached prefix, output and optional cache writes separately. B and K are measured at the ready marker, and compared with prior paired predecessor/successor transitions or a proposed orientation schedule. The prediction is not a universal 70k default. Current work, next semantic boundary and expected work of the successor are distinct.

Use the analytical renewal optimum only as a **local reference**, with current estimates of g (net retained prompt growth per productive model request), p (expected retained-history price per token), B and K. For a successor with fixed B and K and positive g,p, the continuous optimum is L=sqrt(2K/(pg)), N=B+gL. For a separate handoff request, K(N)=K0+aN; evaluate K(B) in the formula and include a*g in the average per-request cost. If B and K vary, the stationary reference is not a globally optimal adaptive policy. When a fixed cycle length is assumed and B,K are independent of policy, substituting their expectations gives a useful baseline. If successor size depends on work state or current context, local re-estimation and replay are necessary.

At a semantic boundary with current last-submitted prompt N, next unit estimated k productive requests and total prompt growth d, compare the cost of deferring the reset against its stationary reference. Let lambda be minimum average retained-history plus reset cost per productive request (omit ordinary new-input/output costs only if equal). The delay-excess approximation is

    D = p*[k*N + d*(k-1)/2] + a*d - k*lambda

Positive D suggests yielding at the current semantic boundary rather than waiting until after that unit. Derivation: charge the k history rereads, incremental handoff cost a*d, and subtract the average cost of doing k equivalent requests in the future renewal process. It assumes uniformly distributed within-unit growth and a locally fixed successor profile. It is not a guaranteed finite-horizon saving; the two choices leave different terminal states. If the task is nearly finished, compare finite completion instead, with no unnecessary terminal successor. Replay includes a hindsight lower bound for finite task sequences. For continuous controllers, use local renewal as the ordinary advisory; implementers/reviewers can have finite assignments.

Safety is separate: current submitted prompt + estimated pending tokens + plausible next-unit growth + transition/output reserve must fit the effective harness window. Pending tokens already included in next growth should not be counted twice. The code uses conservative maximum of pending and next-unit growth for that purpose. A p90 per-request delta times k is a heuristic planning allowance, not a statistical guarantee on a k-request sum. Hard window and existing yield enforcement stay independent. If the predicted next unit does not fit even in a fresh successor, split it rather than repeatedly restarting. If information is missing, report unavailable, not zero; urgent headroom warnings remain possible without a calibrated economic model.

## What the repository already has

Read-only public references (main, not a pinned commit):

- [CONTEXT-ECONOMICS.md](https://github.com/volkb79-2/vbpub/blob/main/agctl/docs/CONTEXT-ECONOMICS.md), sections 1–3: existing gauge and usage mapping; old one-reset formula and fixed illustrative handoff.
- [BRIEF-TEMPLATE.md §9](https://github.com/volkb79-2/vbpub/blob/main/scripts/controller/BRIEF-TEMPLATE.md): checkable subtasks, priming list, original brief carried forward, successor chain, existing readback and yield protocol. This is a strong foundation. Its empirical priming experiment indicates why measuring orientation per subtask matters, not just first-edit time.
- [implementer-yield-block.md](https://github.com/volkb79-2/vbpub/blob/main/scripts/controller/implementer-yield-block.md): structured eight-section brief, tailored next-subtask read list, byte cap, secret prohibition, final YIELD line. Preserve these safety properties. The requirement for worktree evidence and size verification currently involves tools; there is not yet a strictly output-only handoff contract.
- [implementer-successor-block.md](https://github.com/volkb79-2/vbpub/blob/main/scripts/controller/implementer-successor-block.md): **an existing ready marker already exists**. It uses a shell echo/date command when ready, and a final READY summary with readback status. Keep compatibility, but prefer a native text event parsed at assistant-message completion instead of a measurement-only command.
- [pi-live.py](https://github.com/volkb79-2/vbpub/blob/main/scripts/controller/pi-live.py): existing incremental event-stream reader and atomic live JSON, with explicit distinction between last nonzero token count and zero streaming/error reports. Extend it, do not create a second polling daemon that rereads entire JSONL files on every call.
- [pi-ctx-extension.js](https://github.com/volkb79-2/vbpub/blob/main/scripts/controller/pi-ctx-extension.js): existing tool-result annotation and hard-yield enforcement. Add compact economic advice to this same channel; no extra inference request. Keep in-place compaction and overflow handling separate.
- [context-policy.json](https://github.com/volkb79-2/vbpub/blob/main/scripts/controller/context-policy.json) and [AGENTS.md](https://github.com/volkb79-2/vbpub/blob/main/AGENTS.md): policy already centralizes wording and thresholds, but publicly rendered defaults are currently 220k/252k while AGENTS.md and the economics mapping still mention 120k/250k. Verify against the checked-out revision and resolve documentation drift. Never silently turn a model-derived optimum into a hard limit.

## Proposed phase event contract

Agent-facing markers should be short standalone lines in normal assistant output; no tool call merely to mark a phase. Example proposed syntax, not existing repository syntax:

    AGCTL_STATE orientation_read
    AGCTL_STATE ready
    AGCTL_STATE subtask_start id=S4
    AGCTL_STATE semantic_boundary id=S4 next=S5
    AGCTL_STATE preparing_handoff
    AGCTL_STATE handoff_complete

The harness owns run ID, model, role, timestamp, sequence, branch/generation identity, actual usage counters and context measurement; agents do not estimate the actual bill. A marker takes effect after the finalized request that emitted it, before the next request. The adapter may extract `next_requests`/`next_growth_tokens` as optional *estimates* with provenance; absence is valid. `ready` is self-reported readiness, not proof of correct readback. Record verified readback status separately and avoid treating mismatch/rejected successors as successful resets. Existing `E021-READY`, `READY`, `YIELD` and `.done` remain authoritative for legacy lifecycle compatibility; introduce versioned tags alongside them rather than breaking parsing. A ready marker must not require a separate turn. Ensure a final YIELD/DONE line stays last; `handoff_complete` may instead be synthesized by the wrapper when the persisted brief passes validation. A completed work unit, not an arbitrary number of tool calls, is the semantic boundary.

Normalize only finalized canonical assistant usage once (including any billed failure separately if needed). Never parse a matching marker from a tool result, untrusted file, quoted prompt, streaming text delta or reasoning block. Associate with real session identity and monotonically ordered request IDs. Track parallel tool batches as one model request, not one charge per tool. Map provider usage explicitly; do not assume `totalTokens` means submitted prompt size. Keep input/cache-read/cache-write exclusive, output separate; retain the exact reported cost and a separately repriced estimate. A new logical successor is expected to have zero initial cache read; flag contradiction rather than silently manipulating the data. A resume is not a fresh successor. For branch changes, in-place compactions, model/effort changes, retry/error records and pruning, segment or invalidate the calibration window; do not turn a negative context jump into ordinary positive growth. Capture actual pending retained tool results before computing safety advice if available.

Code in `live.py` accepts a normalized JSONL subset (see README). It rejects duplicates and out-of-order per-session sequences, reports missing observations, handles a partial last line, and invalidates a generation on in-place compaction. It does NOT parse Pi raw records, authenticate tags, infer readback success, implement durable cursors, or monitor a live process itself. Those responsibilities belong to the existing adapter and wrapper. Keep event data free of raw tool output, prompts and credentials. Use the existing atomic sidecar and exact run identification; timestamp + last request ID in each advice publication prevents stale advice from being mistaken for current data. Store enough summary data for diagnosis; avoid indefinite in-memory full-event accumulation in production.

## Improve the handoff contract, not just the formula

Keep original goal, intent, stretch goal, scope and nonnegotiable constraints as an immutable canonical brief referenced by the chain. Retain the current eight sections; enhance rather than duplicate them:

- Position: completed subtask IDs and evidence; in-progress state; remaining tasks and dependencies; next safe checkpoint.
- Worktree: expected revision, actual working-tree state, uncommitted changes and which evidence is already known. Do not force an unnecessary commit solely to yield. Existing integrity checks still apply.
- Key facts/tool results/decisions: preserve newly discovered facts, working solutions, pitfalls, rejected approaches and the minimal reproduction commands. Distinguish authoritative durable facts from assumptions. Don't reproduce raw logs.
- Next actions: tailored, ordered `read list` with paths, line ranges or symbols, purpose, freshness and required vs on-demand status. Include the first concrete action after readiness; estimate approximate read sizes from actual file slices if the wrapper can do it cheaply. Read only what is needed for the next coherent unit; carry the rest as pointers. Don't blindly read the old session transcript.
- Open questions/risks: uncertain state and next-unit scope, expected cost of rereading, what would make a successor need to stop or split a subtask.

For output-only preparation, prefer one final structured response generated from knowledge already in context; wrapper persists and validates the brief, counts bytes, checks secrets and captures read-only worktree metadata itself if authorized. It is reasonable to keep existing agent tool-based writing until the wrapper contract is reviewed. Do not drop mandatory safety/evidence checks merely to save calls. **No extra tool calls does not necessarily mean no extra API request:** if the brief is generated during an otherwise required final response, charge only incremental billable output; if a separate final API request is needed, charge its old context reads plus fresh tail and output. `live.py` supports both estimates and distinguishes all-handoff request usage from attributable handoff output in mixed productive requests. Exact attribution of mixed billable reasoning may be unavailable; flag that rather than assign arbitrary tokens. Existing eight-heading and byte limits concern the brief, not total successor context. Do not use 6k brief tokens or 70k illustrative orientation as a universal cap.

## Suggested repository changes, staged

| Priority | Target | Change | Acceptance |
|---|---|---|---|
| P0 | agctl/docs/CONTEXT-ECONOMICS.md | Correct simulation growth on both paths; define distinct finite and continuous objectives, variable successor B/K, cold-start ledger, phase costs and semantic-boundary rule. | Reproduce arithmetic; explicitly label assumptions and unverified measurements. |
| P0 | scripts/controller/context-policy.json + AGENTS.md | Reconcile stale defaults and distinguish informational, economic advisory and hard safety policy. | One authoritative source of policy values; no dynamic override of hard limits. |
| P1 | BRIEF-TEMPLATE.md, implementer-yield-block.md, implementer-successor-block.md | Add goal/stretch/task IDs, phase markers, optional next-unit estimate, read-list precision and output-only preparation path. Keep existing final-line/validation contracts. | No extra measurement-only tools; valid legacy and new successor handoffs; mismatch still blocks editing. |
| P1 | pi-live.py + Pi usage adapter | Normalize completed request usage, stable sequence and session lineage, phase spans, context prompt vs pending, exact costs. Incremental cursor, atomic publish. | Fixtures for duplicates, truncated lines, streaming zero, errors, parallel calls, resume, compaction, readback mismatch, missing usage, stale snapshot. |
| P2 | agctl core and cli.py | Adopt pure model, `Observer`, advice and replay adapter via existing `CliRegistry`; keep read-only advisory. Role/model/harness/effort profiles. | Registered CLI JSON contract, versioned schema, stable errors and deterministic batch results. |
| P2 | pi-ctx-extension.js and hooks/ctx-hooks.py | Read current validated snapshot, render concise advice at escalation or meaningful change, deduplicate within a parallel tool batch; keep hard backstop unchanged. | No added model requests, missing/stale advice falls back to existing behavior, actual safety unaffected. |
| P3 | experiment / registered gates | Shadow mode first; compare on matched work by model/role/effort and next-subtask type. | Cost per validated subtask, completion, defects, rework, orientation/handoff burden, forced yields and headroom violations. Only then change operational defaults. |

Do not remove the existing chain cap/no-progress safeguards without evidence. It is sensible for finite implementer packages; ongoing controllers have different lifecycle expectations. Reviewer profiles should preserve warm evidence for review follow-up where useful; do not apply implementer rules to reviews blindly. Treat fresh successor and in-place compaction as separate actions, and treat ordinary warm resume as another option when appropriate.

### Example concise advisory, not a command

    [context] 185k submitted; ~127k prompt headroom before pending input.
    Recent growth 2.64k/request (p90 4.2k, n=30). Estimated successor 45k.
    Economic reference ~172k; next unit +60k estimated. At a checkable boundary,
    prefer a fresh successor; if close to finishing the entire assignment, finish.
    Do not abandon an edit or skip verification. Actual hard-window policy unchanged.

Production should normally compress this into one or two lines, with full numeric evidence in the sidecar or read-only CLI output. Do not provide new notes every tool call if urgency and evidence are unchanged. Apply configurable hysteresis/cadence after shadow calibration; version 0.2 leaves that to the wrapper. A marker is not a force-yield trigger.

## Code review of version 0.1 and new version 0.2

This is a self-review of generated code plus standalone numerical checks, not independent review or a registered repository gate. Findings:

| Severity | Finding | Disposition |
|---|---|---|
| High, design | Fixed ready-state and fixed orientation schedule per scenario; no observed phases or semantic stopping. | New normalized observer, explicit variable successor estimates, paired historical B/K, boundary replay. Retain static model as useful special case. |
| High, design | Reset request cost could be mistaken for output-only preparation; no phase accounting. | Explicit embedded vs separate request modes, observed handoff-only/mixed output attribution. |
| Medium | Static model rejected a valid zero-new-input orientation request. | Fixed; first cold prompt still positive. |
| Medium | Invalid interval in `forecast()` raised before entering its error-to-infeasible block. | Fixed, regression test. |
| Medium | `productive_cost()` accepted an invalid start context through direct API. | Fixed, regression test. |
| Medium | Explicit handoff output could exceed configured output reserve without rejection. | Conservative validation added. Actual provider context output may differ from billable reasoning; adapter must provide correct reserve. |
| Medium | No live growth or risk from pending retained tool results. | Recent signed growth, empirical p90, optional pending prompt input, separately reported unknowns. Not a hard safety gate. |
| Medium | Zero-growth recurring forecast didn't reflect a potentially beneficial single reset from larger current context. | For finite forecast, reset only if its break-even is passed; standalone threshold action remains continuous. |
| Medium, remaining | Historical estimates pool matched role/model only, not task class, harness, reasoning level or pricing epoch. Handoff cost treated locally constant when learned from paired transitions. | Disclosed; extend calibration after data collection. Do not assume means are confidence intervals. |
| Medium, remaining | Observer stores full normalized history; CLI reads a snapshot. | Integrate cursor/rolling summaries with pi-live; not a new polling process. |
| Medium, remaining | Phase markers do not by themselves prove readiness, correct readback or exactly attributable mixed output. | Adapter must filter invalid/rejected transitions and ensure canonical usage/event mapping. |
| Medium, remaining | Replay assumes equal productive steps across policies, stationary warm-prefix cost and exogenous candidate reset plans. | Hindsight oracle is exact only within this simplified model; replay is not a causal productivity experiment. Live thresholds are advisory. |
| Medium, remaining | Actual `cli-extended` package absent; browser is static simulator UI only. | Adapter registration supplied; test through installed library and registered gate before adoption. New modes exposed via Python/CLI, not browser. |

### Verification

The standalone suite exercises old formulas, ledger pricing, cold-start and exclusive usage counts, partial JSONL and duplicates, marker progression, sample sufficiency, independent headroom warning, pending context, two handoff modes, variable planned/measured orientation, cache-loss identifiability, integer optimum vs enumeration, boundary replay and exhaustive enumeration of all policies for eight units. Run it outside vbpub with `PYTHONPATH=src python -m unittest discover -s tests -v`. No repository gates or test suites were run. The actual live Pi adapter is intentionally not implemented because no local raw session fixture or installed runtime is available. The next best engineering step is adapter + phase telemetry in shadow mode, before changing the yield policy.
