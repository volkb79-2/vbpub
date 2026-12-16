# RESEARCH 2026-12 — agentic workflow models, and what the evidence supports

Commissioned by the operator 2026-12-16 ("research if other workflow models are common with agent
based development, what proved to work well. i want to prevent hardcoding a workflow in our
framework"). Feeds `DECISION-2026-12-PRODUCT-SHAPE.md` §3, §2 and §5.

**Evidence is tagged.** `[M]` measured in a paper or a published dataset, `[P]` practitioner
opinion or vendor doc, `[T]` tooling/format exists but its efficacy is untested.

## 1. Which workflow SHAPES actually work

- **[M] Fixed pipelines beat autonomous multi-agent for code repair.** Agentless (plan → localise
  → repair → validate, with no model-chosen actions) scored **32.0% SWE-bench Lite at $0.70/issue**
  against SWE-agent's **23.0% at $1.62** (521k tokens) — the authors' explicit argument that
  autonomy is not required. `arxiv.org/abs/2407.01489`
- **[M] Topology dominates model choice.** Across 10 projects × 10 topologies, changing the
  topology moved scores **>30 points** and doubled wall-clock; structured pipelines were fastest
  AND best; "heavy managerial oversight degrades performance". `arxiv.org/abs/2607.27877`
- **[M] "Multi-agent" is mostly marketing.** Of 443 open-source LangGraph systems, **67.3% are
  fixed workflows or a single agent**, and **40.7% of architectural claims overstate** agent
  multiplicity. `arxiv.org/abs/2612.05071`
- **[M] Fan-out is expensive and situational.** Anthropic's multi-agent system beat single-agent
  Opus by 90.2% on research, but used **~15× the tokens**; token use alone explained 80% of the
  performance variance, and they note most *coding* tasks have few parallelisable parts.
  `anthropic.com/engineering/multi-agent-research-system`
- **[M] Role-based pipelines work for greenfield generation.** MetaGPT's SOP encoding: 85.9%
  HumanEval pass@1, 3.75/4 executability, 0.83 human revisions vs ChatDev's 2.25.
  `arxiv.org/abs/2308.00352`
- **[P] Counter-position:** Cognition argues parallel agents make incompatible implicit decisions;
  recommend single-threaded linear agents, subagents for questions not code.
  `cognition.com/blog/dont-build-multi-agents`

## 2. Review and verification — the part we lean on hardest

- **[M] Self-review is weak; execution-grounded verification is the exception.** GPT-4's
  own-feedback repair: **10.8% APPS / 49.6% HumanEval**; with human feedback APPS rose 33.3%→52.6%.
  `arxiv.org/abs/2306.09896`. Intrinsic self-correction *degrades* performance (GPT-4 GSM8K
  95.5→89.0 over two rounds). `arxiv.org/abs/2310.01798`. Only **execution-verified** regeneration
  reliably gains (+6..26 pts HumanEval), while uncertainty-based self-correction *reduced*
  accuracy in 5 of 6 configs. `arxiv.org/abs/2608.14659`
- **[M] A separate critic improves precision.** CriticGPT critiques were preferred over human
  critiques **62.8%** of the time and caught more inserted bugs. `arxiv.org/abs/2407.00215`
- **[M] An unscoped reviewer produces mostly noise.** CodeRabbit: 31,073 comments / 10,191 PRs —
  **36.4% accepted, 56.3% rejected**, mostly false positives or out-of-scope.
  `arxiv.org/abs/2607.03316`. Google's resolver targets a deliberate **50% precision** budget, not
  "find everything". `research.google/blog/resolving-code-review-comments-with-ml/`
- **[M] Review agents miss most defects:** strongest systems detect ~**one third** of known
  defects (CR-Bench-v2). `arxiv.org/abs/2611.02566`
- **[M] More agent review is not better review:** 1.02M PRs — agent-involved review sped up
  decisions but "efficiency gains do not translate into better review quality".
  `arxiv.org/abs/2607.13196`
- **[M] LLM judgement on code is unreliable:** **20–47.6% of correct implementations were judged
  wrong** under a plain prompt, *worse* as prompt complexity rose. `arxiv.org/abs/2508.12358`
- **[M] Determinism caveat:** identical prompts at temperature 0 gave inconsistent review verdicts
  across 5 repeats. `arxiv.org/abs/2502.20747`
- **Gap:** no head-to-head randomised study of fresh-context reviewer vs self-review on the same
  task; and no measurement at all of "verify the fix" as its own round. Our own practice of a
  separate review round rests on cross-paper analogy, not direct evidence.

## 3. How workflows should be REPRESENTED — this is the finding that changed our plan

- **[T+M] Code for control flow, markdown for knowledge, YAML only for declarative rosters.**
  LangGraph (graph/state/edges, as code), Temporal (code, determinism as the price), CrewAI
  (`Flow` subclass with `@start/@listen/@router` = code, while `agents.yaml`/`tasks.yaml` hold
  ONLY the roster), AutoGen "conversation programming", DSPy compiled pipelines — all code.
  Meanwhile Agent Skills, `AGENTS.md` (>60k projects), CLAUDE.md, Spec Kit and BMAD are
  **markdown**. `docs.langchain.com/oss/python/langgraph/overview` ·
  `docs.crewai.com/en/concepts/flows` · `docs.temporal.io/workflows` · `agents.md/` ·
  `agentskills.io/`
- **[M] The dependency-free lesson:** Agentless wins with **no framework at all** — a fixed
  prompt chain — which is why a bespoke graph DSL is not required to get a good pipeline.
- **[P] Heavy abstractions cost control:** "a low floor but often a low ceiling", obscuring
  prompts/tools/intermediate state. `langchain.com/blog/how-to-think-about-agent-frameworks`
- **Gap:** no controlled comparison of code vs YAML vs markdown for workflow representation — the
  split above is practitioner consensus, not a measured result.

## 4. Prompt/template composition

- **[M] Context rot is real:** recall degrades as tokens grow; guidance is sectioned minimal
  context, "right altitude", canonical examples over edge-case lists.
  `anthropic.com/engineering/effective-context-engineering-for-ai-agents`
- **[T] Template blocks classified by role/intent/stage exist as a tooling category** (1,108 real
  prompts, SUS 73 in an 11-person study). `arxiv.org/abs/2509.17096`
- **[M] Prompt complexity is its own maintenance burden:** prompt-layer structural metrics
  predicted maintenance activity across 118 components from 18 repos.
  `arxiv.org/abs/2607.01903`
- **[M] Drift/rot is measurable and testable:** tests generated from requirements, run daily
  against 35 agents, cut authoring ~2 days → <30 min and reported 99% reliability after
  auto-repair. `arxiv.org/abs/2605.15665`
- **[M] Rules-as-code keeps prose and behaviour in sync:** accepted review feedback compiled into
  a versioned rule file (5→18 rules), **0% recurrence** of ruled-against error classes over 11
  sessions. `arxiv.org/abs/2607.13091`
- **[M] Format sensitivity:** meaning-preserving format changes swung accuracy by up to **76
  points**. `arxiv.org/abs/2310.11324`
- **[M] Older prompt techniques can hurt newer models** — zero-shot often wins; must re-test per
  model. `arxiv.org/abs/2411.02093`
- **Gap:** no study of "blocks selected by role + task type" vs one monolithic role prompt.

## 5. Conformance / acceptance testing — concrete guidance for our §5

- **[M] IFEval:** 25 *verifiable* constraint types checked programmatically — the model for
  mechanical scoring. `arxiv.org/abs/2311.07911`
- **[M] Reliability, not one-shot capability: use pass^k.** tau-bench: GPT-4o retail **pass^1
  61.2% but pass^8 < 25%**. A single green run proves almost nothing.
  `arxiv.org/abs/2406.12045`
- **[M] Tool-use conformance: BFCL** scores AST structure, executable results, and
  **irrelevance detection** (must decline to call when nothing fits).
  `gorilla.cs.berkeley.edu/blogs/8_berkeley_function_calling_leaderboard.html`
- **[M] Held-out tests catch gaming:** SpecBench — the visible/held-out gap grows **28 points per
  tenfold code size**, with a demonstrated exploit that memorised test inputs.
  `arxiv.org/abs/2605.21384`. EvilGenie detects reward hacking via held-out tests, judges and
  **test-file-edit detection**, observing explicit hacking by Codex and Claude Code.
  `arxiv.org/abs/2511.21654`
- **[T] Harness that does this job:** UK AISI **Inspect** — datasets/agents/tools/scorers, sandboxes,
  external agents. `inspect.aisi.org.uk/`. CI gating with a pass-rate threshold: promptfoo.
  `promptfoo.dev/docs/integrations/ci-cd/`
- **[P] Eval discipline:** pytest-style assertions per scenario, judge calibrated against 25–50
  human labels, precision/recall tracked separately, thresholds are product decisions.
  `hamel.dev/blog/posts/evals/`
- **[M] Failure taxonomy to assert against:** MAST — 14 failure modes in 3 categories (system
  design, inter-agent misalignment, task verification), κ=0.88. `arxiv.org/abs/2503.13657`
- **[M] Benchmark hygiene first:** SWE-bench Verified exists because 38.3% of samples had
  underspecified issues and 61.1% potentially unfair tests; 68.3% were filtered.
  `openai.com/index/introducing-swe-bench-verified/`

## 6. Synthesis — what to build toward

1. **Fixed, structured pipelines over autonomous swarms**, with a generic executor rather than a
   bespoke graph per workflow.
2. **Verification must EXECUTE.** A reviewer that only reads code is ~1/3 effective and
   self-review is near-useless without external signal. Our review lane running the suites is the
   single highest-value property we already have.
3. **Scope the reviewer narrowly.** An unscoped reviewer's majority output is false positives.
4. **Score reliability with pass^k and held-out tasks, never one green run.**
5. **Prompt blocks over monolithic prompts**, and re-test every technique per model.

## 7. Where the evidence is thin (state this, do not paper over it)

- Fresh-context reviewer vs self-review, head-to-head on the same task: **no study**.
- "Verify the fix" as a distinct round: **unmeasured**.
- Carve-then-merge package pipelines: **no field data**.
- Prompt blocks by role+task type vs monolith: **no controlled evidence**.
- Code vs YAML vs markdown workflow representation: **practitioner opinion only**.
- Human-in-the-loop gate value: asserted by every vendor, **measured by none**.
- DORA's AI findings **flipped direction** between 2024 and 2025, which is itself an argument
  against hard-coding any causal workflow claim.
