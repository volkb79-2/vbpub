# DECISION 2026-12 — agctl product shape: adapters, composed templates, live context advice

Status: **ACCEPTED by the operator 2026-12-16**, interview recorded in
`.controller-state/agctl/STATE.md` q100. Supersedes nothing; it extends
`PLAN-2026-12-PRODUCT.md`.

## 0. The one-line shape

The bash script tree is **kept but no longer CALLED**. `agctl` becomes a clean Python product:
**harness adapters** over shared logic, **workflow definitions as shipped-and-overridable
config**, **prompt templates composed from blocks**, and **live context advice** steering agents
toward good compaction points. Nothing here hard-codes a workflow.

## 1. Harness adapters

Each harness (pi, claude, codex, opencode) is an **adapter** behind one abstract interface; the
logic that decides *what* to do lives once, above them.

Adapter surface (deliberately small — everything else is shared logic):

| operation | why it is harness-specific |
|---|---|
| `launch(argv, env) -> process` | each harness has its own CLI, argv shape and auth |
| `tail_events() -> canonical events` | each writes a different session stream |
| `send(keys) / read()` | pane or pty mechanics differ |
| `compact()`, `exit()` | the exit verb and the compact command are the harness's own |

Everything above — role resolution, run records, receipt/adjudication, limits, advice — is shared
and harness-agnostic. **Rule:** an adapter may not contain policy. If a decision needs the
harness's internals to make, that is a signal the shared layer is missing a canonical event, not
a licence to branch on harness name.

## 2. Prompt templates are COMPOSED, not authored per role

Today `h-pi-job.sh:874-876` selects a rules file by an `if` chain on role, and a trailer example
is string-substituted per wrapper. That is a **hard-coded workflow** in code. Replace with:

- **Blocks** — small, independently tested fragments: the role paragraph, the provenance-trailer
  sentence, the yield block, the review contract, subtask-boundary rules, the tool-batching
  steer, the compaction-advice protocol.
- **Templates** — an ORDERED selection of blocks plus required variables, identified by
  `(role, workflow)`.
- **Selection** — role hint from the caller, workflow from config. The two select a template;
  nothing else does.

This is what makes an implementer receive "the overall goal with subtasks" and a controller
receive "the workflow definition", using the same machinery.

**Both representations were on the table; block-composition wins on testability.** A monolithic
template per `(role, workflow)` duplicates the shared paragraphs and drifts them silently —
exactly the AGC-33 defect (a hard-coded literal diverged from the mapping that knew better).
Blocks make one shared paragraph appear once and be tested once. A real templating engine
(Jinja-style) was rejected: it lets templates become *logic* that no test can pin, and adds a
dependency for conditionals a block list already expresses.

**Open question (not decided):** whether the composition is pure-data (ordered block ids + vars)
or data plus a tiny declarative grammar. Start pure-data; revisit only if a real template needs
a construct a block list cannot express.

**One research finding constrains the BLOCKS themselves:** a meaning-preserving change of prompt
FORMAT swung accuracy by up to **76 points** on one model, and older prompting techniques were
found to *hurt* newer models. Two consequences we should build in rather than discover:
blocks must be versioned and a template must be able to pin the block versions it was validated
with; and a block change is a conformance-suite trigger (§5), not a cosmetic edit.

## 3. Workflows: a generic EXECUTOR, with steps as config (research revised this)

The research (`RESEARCH-2026-12-WORKFLOW-MODELS.md` §3) found that **every practitioner-grade
framework defines control flow in CODE** — LangGraph (graph/state/edges), Temporal, CrewAI's
`Flow` (`@start/@listen/@router`) — while **YAML survives only for declarative rosters**
(`agents.yaml`/`tasks.yaml`), and knowledge/instruction lives in **markdown**. A bespoke YAML
workflow DSL would be the one thing nobody in the field does at the control-flow level.

So this section is **revised**, and the revision is the point of having done the research:

- The framework ships a **generic workflow EXECUTOR**: a small, tested Python engine that
  understands a fixed vocabulary of step kinds and their sequencing. **That executor is the code.**
- A workflow is a **declarative INSTANCE** of that vocabulary — a list of ordered steps with
  parameters — in **TOML**, shipped as defaults beside the product, overridable in
  `~/.config/agctl/`. This is "code for control flow, config for the roster", the split the
  evidence actually supports: the engine is never hard-coded to one workflow, and an operator
  cannot invent semantics the engine does not already implement.
- A site may define its own instance; it **cannot** define new step kinds without a release. That
  boundary is the deliberate answer to "prevent hardcoding a workflow": hardcoding is eliminated,
  and workflow *invention* is made a product decision rather than a config accident.

**Deliberately not decided yet: WHICH workflows to ship.** The research gives the shapes worth
shipping, but two of them are **thin on evidence** (§7 there: fresh-context reviewer vs
self-review has no head-to-head study; "verify the fix" as its own round is unmeasured). So ship
the two our practice actually uses and can defend — implement-with-self-review, and
implement-then-separate-review — and treat the holistic/multi-stage profile as a NAME RESERVED
FOR LATER, not an implemented workflow. **No workflow shape is to be hard-coded in Python before
the executor exists.**

## 4. Live context advice — the monitor, the model, the contract

### 4a. The feed: BOTH sources, reconciled

An adapter tails the harness session stream as **ground truth** for context growth; the agent
self-reports phase markers as a **hint** that refines the labels. Neither alone is enough:
tailing works today and cannot be lied to, but cannot name "orientation vs productive" reliably;
self-reporting names phases well but depends on the agent obeying prose — exactly the failure
AGC-33 just demonstrated. Reconciliation rule: **measured facts (context size, growth per call,
call count) always come from the stream; phase labels prefer the self-report and fall back to the
stream's inference.**

### 4b. The cost model must be per-model

Advice is computed in **dollars-equivalent**, not raw tokens, so "is it cheaper to compact now or
carry on" is a real question. `agctl/src/agctl/context/model.py` already holds a provider-neutral
`Pricing` (fresh / cache_read / output / cache_write + write_fraction) and `boundary.py` already
replays fixed vs adaptive vs never-reset vs clairvoyant policies. **What is missing is a pricing
table for every model we run, and the wiring to a live feed.** Without per-model pricing the
advisor cannot answer the question it exists to answer.

### 4c. Confidence gate, and why it matters

**No advice is emitted before there is enough signal.** Operator's floor: **>= 30 tool calls OR
reaching ~150k context, whichever comes first** — before a high-confidence extrapolation of the
optimal compaction point is possible. Before that, the honest output is no recommendation at all.
(These two numbers are config; the *existence* of a floor is the decision.)

### 4d. Advisory only — never a kill threshold

There is **no hard kill**. The advisor steers; the agent may continue and **must give a reason**
(continue + prognosis: how much longer, and why the extra context is worth it). That reason is
config-visible, default on. Urgency escalates as the session passes the optimum: the steer also
motivates a **longer handoff brief**, so that a later compaction loses nothing the successor
could have used.

### 4e. The message is compressed data, not prose judgement

The operator rejected "boundary in ~2 subtasks, compact here": that is not actionable and
invites a guess. The steer carries the numbers the agent can act on, e.g.

```
[ctx 155k | growth 1360/call | optimal compact 187k | urgency 0.4]
```

Format is free to change; the requirement is that it carries **measured** values (context size,
growth per call, computed optimum, urgency) and not a verdict with no evidence behind it.

### 4f. Required markers (the measurement surface)

The advisor needs, per session, these distinguishable points: the **context floor** the harness
imposes (system prompt + tools + skills), the **resume package floor** (STATE / HANDOFF / PLAN
read in), the moment the agent **starts orientation**, the moment it is **ready to implement**,
acknowledgement of a compaction-urgency notice, and the agent's **reason + prognosis** when it
declines. `live.py` already names `orientation`, `productive`, `handoff` phases and markers
`orientation_read`, `ready`, `subtask_start`, `semantic_boundary`, `preparing_handoff`,
`handoff_complete`, `session_end`, `in_place_compaction`. **Mapping these onto a real harness
stream is the next unit of work, and is to be done by measuring a real session, not by
assuming.**

## 5. Model conformance ("does the model obey our instructions?") — accepted as design

A **seldom/manually run acceptance suite** that qualifies a model (or a template change) before
we rely on it. Shape:

- Give the model the real instructions for a role, plus a task that forces the behaviours we
  depend on: tool calls, subtask boundaries, self-review, self-yield, acknowledging compaction
  urgency, batching tool calls.
- **Role-specific task sets** — an implementer task is not a reviewer task.
- **Mechanical** scoring where possible (did it call tools? did it yield at a boundary? did it
  acknowledge or give a reason?); a **agent-judged** layer where it is not.
- Secondary use: a **efficiency benchmark** — how well a model completes the task set.

This exists because a template framework is only as good as the model's willingness to follow
it. It is the answer to "how do we know our instructions still work after a model or prompt
change", and it is explicitly **not** a per-run check. Design accepted now; delivery is a
separate, larger unit.

**Three requirements the research added** (`RESEARCH-2026-12-WORKFLOW-MODELS.md` §5), each of
which changes what a green result MEANS:

1. **Score reliability, not one-shot capability: pass^k.** tau-bench measured GPT-4o at **pass^1
   61.2% but pass^8 < 25%**. A single successful run of the conformance suite proves almost
   nothing, so the suite must repeat a task k times and report consistency. This is the difference
   between "the model can obey our template" and "the model reliably obeys it".
2. **Held-out tasks.** SpecBench measured the visible-vs-held-out gap growing **28 points per
   tenfold** task size. Held-out tasks are what distinguish conformance from memorisation.
3. **Assert against a failure taxonomy.** MAST's 14 failure modes (system design, inter-agent
   misalignment, task verification) give the suite a checklist rather than an ad-hoc set; each
   role's task set should name which modes it exercises.

Mechanical scoring follows IFEval's model: constraints that a program can verify, so the suite
does not depend on an LLM judge for its core claims.

## 6. Overarching, role-independent features

These belong to the framework, not to a role: **self-yield** at a boundary, **atomic
self-compact at a SEMANTIC boundary** (never mid-edit), **tool batching** steered by the
instructions, and **compaction advice** driven by the live monitor. A role chooses *which* of
these are enabled and with what thresholds; it never re-implements them.

## 7. Consequences for the migration order

1. **Measure a real session** and map the harness stream onto the existing marker vocabulary
   (§4f). No advice work before that; the vocabulary is guessed at today.
2. **Per-model pricing table** (§4b) — otherwise the cost comparison is tokens, not money.
3. **Extract the shared layer** out of bash into Python while the bash still works, so the two
   can be compared. Retire bash calls only after the Python path passes the same suites.
4. **Blocks+composition** (§2) can proceed independently and is the cheapest of these; it also
   removes a class of defect already measured (drifted literal vs mapping).
5. **Workflow TOML** (§3) waits for the workflow research, then ships a small set of profiles.
6. **Conformance suite** (§5) last — it needs the templates and roles settled to have something
   to test.

## 8. What is deliberately NOT decided

- Which workflows ship, and their names (§3).
- The exact composition data format (§2, Open question).
- Whether the conformance suite is one harness-agnostic task set or per-harness (§5).
- The config key names for the confidence floor, urgency curve and continue-with-reason.
- How urgency maps to a number (0-1? budget multiples?) — needs the cost model first.
