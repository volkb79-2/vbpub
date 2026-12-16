# RESEARCH 2026-12-16 — what comparable agent frameworks do, and what that changes here

Operator question: *"what are competitors, open source solutions? how does e.g. hermes agent do things,
anything remarkable and comparable to our ideas and plan?"* This is the answer, plus the corrections it
forces on `DECISION-2026-12-PRODUCT-SHAPE.md`.

Evidence tags: **[M]** measured number from a primary source · **[P]** practitioner/docs claim ·
**[V]** verified by fetching the source during this session (2026-12-16) · **[U]** reported by a
research pass but NOT independently fetched here — treat as unverified until re-checked.

## 1. Hermes — the closest published shape, and it is NOT a workflow-DSL product

`NousResearch/hermes-agent`, MIT. **[V]** repo description "The agent that grows with you", 273.2k
stars; it is a self-improving agent with a terminal interface, tools, skills, scheduling and
messaging integrations. **[V]** It has *no* workflow-definition file: no TOML/YAML workflow graph.
Control flow is the agent loop + a `delegate_task` tool + a SQLite "Kanban" task board.

What is worth copying — and it validates three of our decisions:

| Hermes behaviour | Our equivalent | Verdict |
|---|---|---|
| `delegate_task` spawns a child with **isolated context and a FRESH conversation**, only the final summary entering the parent | fresh implementer/reviewer runs with a report back | **same shape, independently arrived at** [P] |
| The child's system prompt carries "nothing task-specific" so sibling children share a prompt-cache prefix | our reproducibility/composition of blocks has the same lever available | **copy the reason**: it is a cost argument, not an aesthetic one [P] |
| System prompt assembled in ordered tiers — **stable** (identity, tool guidance) → **context** (project files) → **volatile** (skills, memory, runtime hints) — explicitly ordered for prefix caching | our "blocks composed in order" | **strong validation**, and it says ORDER is a contract for cost, not just for readability [P] |
| Role capability by **toolsets, not prompt text** (children cannot widen them; a leaf loses delegation tools) | we select rules by role prose | **a gap in our design**: capability should be enforced structurally where the harness allows it [P] |
| Compaction is **dual-layer**: gateway hygiene at a fixed 85% of window, in-loop compressor at 50% (floored 75% for <512K), per-model overrides, next summary prepared ahead at −12% | advice-only, no kill threshold | **confirms our position**: even the most aggressive published system treats compaction as a threshold safety net, not an optimum [P] |
| The cut is **aligned BACKWARD to a tool-call/result group boundary** and orphan tool pairs are repaired | "atomic self-compact at a semantic boundary" | **the mechanism we lack**: alignment, not just intent [P] |
| Summary from a fixed 8-section template (Goal / Constraints / Progress / Decisions / Files / Next / Critical) and **iteratively updated**, not regenerated | our handover blocks | **copy the "update, don't regenerate" rule** — it is also what `ctl compact` effectively does [P] |
| Published head-to-head: its summary+search recovery scored **78.9% recall @ 55K retained** vs a competitor's **75.5% @ 115K**; compaction cost **$0.061 / 36.9 s** vs **$0.007 / 1.4 s**; ±3.3 pt noise floor | — | **[M] but vendor-run**: cite as vendor evidence, not neutral [U] |

What it does NOT have, and neither does anyone else: **no live per-turn cost advice**. Its closest
surface is `/context` plus compression telemetry (`trigger_source`, `tokens_reclaimed`,
`items_dropped`). Our advisor is therefore not a copy of anything published — which raises the bar on
proving it rather than lowering it.

## 2. How control flow is expressed across the field — our §3 revision is CORRECTED by this

| Framework | Control flow | Declarative file? |
|---|---|---|
| LangGraph | graph **built in code** (`StateGraph`); `langgraph.json` is deployment metadata only | **no** [P] |
| CrewAI | `@start/@listen/@router` **decorators in code**; YAML/JSON holds agents+tasks, not flow | **partial** [P] |
| AutoGen | `DiGraphBuilder` fluent **code** | **no** [P] |
| OpenAI Agents SDK | **code** + LLM-decided routing (`handoffs`, `as_tool`) | **no** [P] |
| Google ADK | workflow agents in code **plus** `root_agent.yaml` agent config | **yes (agent config only)** [P] |
| Semantic Kernel Agents | code orchestration classes | **no** [P] |
| **Microsoft Agent Framework** | **YAML → executable workflow graph**, action types predefined | **YES — the clean match** [V] |
| **Claude Code dynamic workflows** | **a JavaScript script** the runtime executes; the script decides what runs next; intermediates live in **script variables**, not the model's context | **no file format, but a FILE** [V] |

**[V]** The Microsoft page says it in one sentence: "Declarative workflows allow you to define workflow
logic using YAML configuration files instead of writing programmatic code… converting your YAML
definitions into executable workflow graphs", with a fixed list of **action types**. That is *exactly*
our §3 shape (executor in code, instance as config, fixed step vocabulary) — so our revision is now
supported by a first-party vendored product, not only by "nobody else does it".

**[V]** Claude Code's own docs say the same thing from the other side: "A dynamic workflow is a
JavaScript script that orchestrates many subagents"; "The script" decides what runs next; and the
comparison table states it explicitly — *who decides what runs next: the script*, *where intermediate
results live: script variables*, versus subagents/skills where the model decides and results live in
the context window. **This is the industry's clearest statement that putting the plan in executable
code is the way to keep orchestration out of the context** — it is the argument our §3 should carry.

Consequence for §8's open item "whether composition is pure data or data + a small grammar": the field
converges on **data for the roster, code for the flow**. Keep pure-data blocks; do not grow a grammar.

## 3. Who compacts, on what trigger — and the honest answer about "semantic boundary"

| System | Trigger | Kind |
|---|---|---|
| Claude Code | model context limit; `auto` tuned per model (~367K on a 1M-native model) | fixed threshold, vendor-tuned [P] |
| Anthropic Messages API | `compact_20260112`, default **150,000 input tokens** | fixed, settable [P] |
| Hermes | 50% in-loop + 85% gateway, per-model overrides | fixed fraction [P] |
| OpenHands | **event COUNT** (`max_context_length` events), rolling condenser | count-based [P]; vendor claim **54% vs 53%** SWE-bench Verified, "up to 2x per-turn API cost reduction" [U] |
| Cline | approaches the window limit; numeric default **not published** | fixed, value unstated [P] |
| Aider | no compaction: a **repo map** ranked to a token budget (`--map-tokens`, default 1k) | budget [P] |
| **SelfCompact (research)** | **model judgement** via a compaction tool + "a lightweight rubric specifying when to fire (a sub-task has resolved, or the trajectory is converging) and when to suppress (mid-derivation, or when stuck)" | judgement [V: arXiv 2606.23525, "Self-Compacting Language Model Agents", Li/Zhang/Jurayj/Wang/Jin/Farajtabar/Nalisnick/Khashabi] |

**[V]** SelfCompact's abstract reports "18.1 points on math and 5-9 points on agentic search at
30-70% lower per-question cost", and that unprompted models cannot reliably tell when their own
context is rotting. **This is the strongest external support for the operator's design**: judgement
works only when it is given a RUBRIC and suppression conditions — which is precisely what our marker
vocabulary (`semantic_boundary`, `preparing_handoff`) plus "give a reason to continue" encodes. It also
warns us: **a rubric that says "compact when it feels right" degrades**; ours must name the conditions.

Nobody computes an optimal interval analytically. **[U]** The nearest is a cost decomposition where
cache reads are "78% of the uncompacted bill" and compaction cuts cache-read cost 80%
($0.427 → $0.087/task, arXiv 2609.26779), and a lower-bound-only theory (arXiv 2608.01326). Our
`boundary.py` replay (fixed vs adaptive vs never-reset vs clairvoyant) is a stronger instrument than
anything published here — **but it is only as good as the inputs**, which is why the price table and
the live feed are the critical path (§4b/§4g of the decision).

Two **[U]** findings that should change how we ADVISE, not whether we do:
- Compaction is **cache-invalidating**: the next request shares no prefix with the old history, so the
  "cheap" summary request is only cheap while the cache is warm. Our cost model must include this
  term or it will systematically prefer compacting too often. (Claude Code's own cache docs state the
  multipliers: read 0.1×, 5-min write 1.25×, 1-h write 2× — **[P]**.)
- **Masking can beat summarizing**: observation masking "halves cost… while matching, and sometimes
  slightly exceeding, the solve rate of LLM summarization" (arXiv 2508.21433). We should offer
  "drop old tool results, keep the prose" as a compaction MODE, since it is the cheapest lever and
  needs no summarisation call at all.

## 4. Conformance benchmarks — what to cite for §5

| Benchmark | What it measures | Headline | Source |
|---|---|---|---|
| IFEval | 541 prompts, 25 verifiable constraint types | GPT-4 strict **76.89%** / **83.57%** | arXiv 2311.07911 |
| **AgentIF** | **707 human-annotated instructions from 50 real agentic apps**, avg **1,723 words** (max 15,630), **11.9 constraints** each; CSR = constraints satisfied, ISR = instructions fully satisfied | best model **o1-mini CSR 59.8, ISR 27.2**; GPT-4o **drops 87.0 → 58.5** from IFEval to AgentIF; ISR ≈0 above 6,000 words | **[V]** arXiv 2505.16944 |
| tau-bench | tool-agent interaction, `pass^k` | gpt-4o retail **pass^1 61.2%**, **pass^5 38.8%** [U] | arXiv 2406.12045 |
| AgentBench | 8 environments | GPT-4 overall **4.01** vs API-model avg **2.32** [U] | arXiv 2308.03688 |
| MAST | 14 failure modes, 3 categories, κ 0.88, 1,642 traces | **41%–86.7%** failure rates across 7 SOTA systems [U] | arXiv 2503.13657 |

**AgentIF is the benchmark our §5 conformance suite should be modelled on** and it is the answer to
"how do we know a model honours our template": its instructions average 1,723 words with 11.9
constraints — i.e. the size and shape of a real role template — and the measured collapse from IFEval
proves short-constraint benchmarks do NOT predict long-template compliance. Its failure modes
concentrate in "complex constraint structures and tool specifications", which is the layer a
role-template system owns, so an ISR-style metric (all constraints satisfied) is the right headline
number, reported per template, with `pass^k` over repeats.

## 5. What this changes in the decision document

1. **§1 gains nothing and loses nothing**: adapters stay; but §1's new guard/injector table is
   corroborated (Hermes' toolset restriction is the structural analogue of a guard).
2. **§3 is upgraded from "nobody does YAML control flow" to "Microsoft Agent Framework does exactly
   this, with a fixed action vocabulary"** — the stronger, citable claim.
3. **§4 gains three requirements**: include cache invalidation; offer masking as a compaction mode;
   and the rubric must name fire AND suppress conditions (SelfCompact).
4. **§5 is re-anchored on AgentIF's CSR/ISR** rather than IFEval alone, because the measured drop
   (87.0 → 58.5) is precisely the failure our templates risk.
5. **Capability by toolsets, not prose** becomes a design note: where a harness can restrict tools per
   role, that is a stronger guarantee than any sentence in a template.

## 6. What is still unverified here (do not cite without re-checking)

`[U]` items: Hermes' compaction scorecards and 50%/85% figures; OpenHands' 54%/53% and cost claims;
CliffCompaction (arXiv 2609.26779); Context Compaction Theory (2608.01326); TokenPilot (2606.17016);
LCM (2605.04050); the masking paper's per-config numbers (2508.21433); the 1M-context threshold study
(2610.31778); the "what compaction loses" study (2611.39334); CompAct-Bench (2611.25673); the
superlinear-token-growth claim (2611.05306); tau-bench/AgentBench/MAST figures. The previous research
document (`RESEARCH-2026-12-WORKFLOW-MODELS.md`) cited several of these as measured; where they overlap,
this tag is the honest one.
