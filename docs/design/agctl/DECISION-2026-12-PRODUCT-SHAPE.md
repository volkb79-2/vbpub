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

**Three surfaces, not one.** The measurement above is only half of what the framework must carry,
and the existing product already has the other two (measured 2026-12-16):

| surface | what it does | does NOT do |
|---|---|---|
| **adapter** | launch, tail the session stream, send/read keys, compact, exit | hold policy |
| **guard** | intercept a tool call (pre-tool-use deny), show status, block a runaway | rewrite prompt text |
| **injector** | write a steering line INTO the conversation so the model can read it | silently change the transcript |

Role guidance is *inside the system prompt*, so a harness that has no in-process prompt
hook (pi's extension host has one; a plain CLI agent does not) cannot be steered by text an
adapter injects. **Therefore every generality that a model must READ (compaction advice,
urgency, ack requests, the boundary contract) travels as a user-role message queued into the
session, and the guard only ADDS a hard stop beside it.** This is measured, not assumed: agctl's
Pi session adapter deliberately scans markers only in **user** messages (`pi_session.py`, and
the test that pins it), because that is the one channel both a system hook and a CLI-only
harness can write to. An aid that exists only as a hook is advisory on pi and unavailable
everywhere else.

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
a construct a block list cannot express. The framework survey settles the *shape* of this: the
field converges on **data for the roster, code for the flow** (only Microsoft Agent Framework
ships a declarative workflow file, and it is a fixed action vocabulary — not a grammar).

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

**A later research pass strengthened this to a first-party citation**
(`RESEARCH-2026-12-16-FRAMEWORK-COMPARISON.md` §2): Microsoft Agent Framework ships *declarative
workflows* — "define workflow logic using YAML configuration files instead of writing programmatic
code… converting your YAML definitions into executable workflow graphs", with a fixed list of
action types — i.e. exactly this section's shape, in a vendored product. Claude Code's dynamic
workflows make the same argument from the other side: the plan lives in an executable **script**
whose "intermediate results stay in script variables instead of landing in Claude's context" — so
putting the plan in code is also what keeps orchestration OUT of the context window.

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
implement-then-separate-review — and treat the holistic/multi-stage profile as an optional
**controller-chosen** profile: a controller that judges the package warrants it selects it by
name, and the operator may override the selection per instance in `~/.config/agctl/` or in the
dispatch instruction. It is therefore **available but not default**, not a reserved word.
**No workflow shape is to be hard-coded in Python before the executor exists.**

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

**The price table is a small, operator-hand-edited file, not a feed (operator decision
2026-12-16).** Model prices do not change on the timescale of a session, and the estate runs a
short list today (deepseek-flash, luna, sol on exceptions). So:

- **SHAPE decided 2026-12-16 (operator): a per-MODEL price table, and roles REFERENCE it.**
  `[[role_profile]]` today requires role + model + effort + `history_miss_fraction` and repeats
  the three prices, so one price for one model had to be edited once per role — N homes for one
  fact, the drift class AGC-42 was filed about. The shape to implement:
  - **`[[model_price]]`** — keyed by model id alone: `fresh`, `cache_read`, `output`, optional
    `cache_write` + `write_fraction`. **This is the file the operator hand-edits, once per model.**
  - **`[[role_profile]]`** keeps what is genuinely per-role: `id`, `role`, `model` (a foreign key
    into `[[model_price]]`), `effort`, `context_window`, `output_reserve`,
    `history_miss_fraction`, optional `compact_hint_percent`. Its three price keys become a
    REFUSED-DUPLICATE: a profile that repeats a price already in the model table refuses (or is
    dropped, decided at implementation against the existing strict loader).
  This is a code change in `agctl/src/agctl/config.py` plus a tests-lane witness (a profile whose
  price disagrees with the model row must refuse rather than win silently).
- **When and how to edit:** add or edit one `[[model_price]]` per model; add one
  `[[role_profile]]` per *(role, model)* you run. Neither needs a code touch; hand-editing is a
  sanctioned operator activity, not a stopgap.
- **Two dynamic facts stay OUT of hand-edited TOML:** whether an account is ENTITLED to a model,
  and the model's default EFFORT. Both are measured facts — `scripts/controller/model-defaults.json`
  already holds them (measured 2026-11 and re-measured 2026-12-11 from the provider catalog and
  the account identity) — and neither is a price.
- **THE THREE LAYERS, restated because `~/controller/agctl.toml` is NOT the design (operator,
  2026-12-16: "we agreed on `~/.config/agctl/` as home for all live config while defaults live
  with the deployed wheel part of the product"):**

  | layer | where | owner | shipped by |
  |---|---|---|---|
  | **product defaults** | inside the wheel, e.g. `agctl/src/agctl/models.defaults.toml` (prices), `providers.defaults.toml`, `routes.defaults.toml`, `accounts.defaults.toml` | product maintainer | deployed WITH the wheel, replaced per release |
  | **live overrides** | `~/.config/agctl/` — `agctl.toml` (prices/roles/selection), `providers.toml`, `routes.toml`, `accounts.toml` | operator | never shipped, never in git |
  | legacy (transitional) | `$CONTROLLER_HOME/…` i.e. `~/controller/` | — | retired once migrated |

  - **Prices are STABLE and therefore a REPO DEFAULT, not operator-owned live config.** The
    per-model price table ships as product data and is edited by the MAINTAINER in the repo; an
    operator with a different price (or a model we do not ship) OVERRIDES it in `~/.config/agctl/`.
    This replaces the earlier "the operator hand-edits `~/controller/agctl.toml`" wording: that
    path was the CODE's behaviour, not the design.
  - **Naming: `.sample` is WRONG for these and `.defaults` is the fitting name** (operator, same
    2026-12-16). `providers.sample.toml`/`routes.sample.toml`/`accounts.sample.toml` are not
    examples to copy — the loader did not fall back to them, so calling them "sample" invited
    exactly that misreading, while the rename also makes them the layer they should be. Renamed
    to `*.defaults.toml` by AGC-45, which states their role: shipped defaults, read as the LAST
    layer with a warning naming the file, overridden per file in `~/.config/agctl/`. The rename touches `pyproject.toml`
    package-data, three `src/agctl/*.toml` files, `README.md`, `CHANGES.md`, `docs/CONSUMERS.md`,
    `docs/DESIGN-GUIDE.md`, `docs/design/agctl/DESIGN.md`, and five test files — mechanical, but it
    must land as ONE change (a half-renamed set cannot be followed from a wheel).
  - **Which file the CODE reads today:** `$CONTROLLER_HOME/agctl.toml` (`~/controller/agctl.toml`,
    `AGCTL_TOML` override) for agctl.toml, and `$CONTROLLER_HOME/{providers,routes,accounts}.toml`
    (`cli.py:275,735,752,363` via `_named_registry`, `--registry` override) for the registries.
    **`~/.config/agctl/` is not read at all** — measured 2026-12-16: no `XDG_CONFIG_HOME` reference
    in `src/agctl/`. So the migration requirement is concrete: read `~/.config/agctl/` FIRST, the
    legacy `$CONTROLLER_HOME` path SECOND with a WARNING naming the file, and load a shipped
    `*.defaults.toml` only as the LAST resort with its own WARNING saying which default was used.
    A rollout that forgot a value is then visible rather than quietly right on one cockpit.
- **Missing or unknown:** a price is never defaulted to zero. An unpriced model refuses (`fresh`/
  `cache_read`/`output` are required profile keys), and an unknown model id is reported
  `unavailable` with a reason rather than priced by a neighbouring row.

**Three cost terms the advisor MUST include, from the framework survey**
(`RESEARCH-2026-12-16-FRAMEWORK-COMPARISON.md` §3). Without them the optimum is biased in a
knowable direction:

1. **Cache invalidation at the cut.** A compaction replaces history, so the next request shares
   no prefix with the old one and pays UNCACHED input for the summary path. Publishing multipliers
   are read `0.1×`, 5-min write `1.25×`, 1-h write `2×` of base input. `Pricing.cache_read` and
   `cache_write`/`write_fraction` already exist in `model.py` — this is why they must be FILLED,
   not left absent: a profile without them silently prices every cut as if the cache survived.
2. **Masking as a MODE, not just a metric.** Dropping old tool results while keeping the prose is
   reported at roughly half the cost of summarization at equal-or-better solve rate. It requires no
   summarization call, so it is the cheapest lever the advisor can recommend and it should be a
   named compaction mode the steer can point at.
3. **The rubric must name fire AND suppress conditions.** The one published judgement-driven
   compactor (SelfCompact, arXiv 2606.23525) had to give the model a rubric — "a sub-task has
   resolved, or the trajectory is converging" to fire, "mid-derivation, or when stuck" to suppress
   — because unprompted models cannot tell when their own context is degrading. Our marker
   vocabulary (`semantic_boundary`, `preparing_handoff`) plus §4d's give-a-reason rule is the same
   mechanism; it must be *stated* as fire-conditions, not left to the model's discretion.

Prices are `USD per million tokens`, list-price, as in the sibling usage tool
(`nyxloom/src/nyxloom/session_extract/usage/usage-weights.toml`); that table is a dated
*Claude-API* list and is NOT the agctl catalog. Do not reuse it for the estate's Codex/Pi
models.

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

**THE AGENT MUST ALSO KNOW ITS HARD LIMIT — two numbers, not one (operator 2026-12-16).** Calibrating
`1.0` to the dynamic optimal extrapolated point is right, but it is NOT sufficient: an agent that
only knows "the optimum is 187k" cannot decide to spend beyond it safely. The second number is the
**maximum it may reach before something outside its control cuts it**: the provider/model context
limit AND the harness's own auto-compaction threshold (measured to fire around 95% in some
harnesses — **which harnesses, at what trigger, must be RESEARCHED per adapter, not assumed**; the
research file §3 already has the fixed-threshold table as a starting point). With both numbers the
agent can legitimately choose `2.8x` the optimum when a long derivation is worth it, PROVIDED it
forces its own self-compaction BEFORE the auto-compact fires — i.e. the operator's `2.8` case is a
permitted CHOICE, not a violation, and it is safe exactly because the ceiling is known.

So the steer carries at least: current context, growth per call, the computed optimum
(`1.0 = optimum`), AND the effective ceiling with its source (`provider-model` vs `harness-auto`).
Urgency = `(ctx - floor) / (optimal - floor)` clamped to `[0, 1]`, emitted on
`context-policy.json`'s `note_every_calls` (15) cadence and every call once urgency >= 0.75.
A `continue` declination is a MARKER, not prose:
`AGCTL_STATE v1 continue calls=<n> why=<id>` (one new vocabulary id, validated like the rest),
so the conformance suite can score advice-following and the reasons aggregate across lifetimes.

### 4e. The message is compressed data, not prose judgement

The operator rejected "boundary in ~2 subtasks, compact here": that is not actionable and
invites a guess. The steer carries the numbers the agent can act on, e.g.

```
[ctx 155k | floor 85k (harness 38k + resume 47k) | growth 1360/call | optimal compact 187k (1.0) |
 ceiling 300k provider-model (harness auto-compact unknown) | urgency 0.4]
```

Format is free to change; the requirement is that it carries **measured** values (context size,
growth per call, computed optimum, urgency) and not a verdict with no evidence behind it. The
`floor` carries the total plus its two components (§4g); the `ceiling` names its SOURCE, and says
`unknown` rather than guessing when the harness threshold has not been measured for that adapter.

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

### 4g. Lifetimes: the unit of comparison is one resume-to-yield interval

One session is not the analysable unit — a **lifetime** is: the span from a resume (initial or
successor) through productive work to a self-yield, a self-compaction or a session end. Every
`AGCTL_STATE` marker is a boundary INSIDE a lifetime; the pair `ready -> preparing_handoff`
delimits the productive part. The design consequences:

- **Record the context size AT each marker**, not only the per-request growth. `Session` holds
  `ready_context` and per-row `prompt_tokens` today; markers carry only `seq` and a productive-
  request counter. A marker's context size is therefore the prompt of the request that PRECEDED
  it, and the report must say so rather than interpolating.
- **Compare lifetimes against each other, never sessions against sessions**, because the shape is
  *task-, model- AND instruction-specific* (operator, 2026-12-16). A profile that looks wasteful
  on a mechanical package and optimal on a research package is not a contradiction; it is the
  signal that the estimator needs the task class as an input. So each lifetime is keyed by
  `(role, model, effort, template/blocks, task class)` and an advice comparison across keys is a
  comparison of DIFFERENT distributions, reported with the key, not averaged.
- **The floor is a compound baseline, not one number** (operator question answered 2026-12-16 —
  three separately reported numbers, no collapse):
  1. `harness_floor` — system prompt + tool definitions + skills, as measured by the FIRST
     request of a session with no user content;
  2. `resume_floor` — the successor/resume package actually read in (STATE / HANDOFF / PLAN),
     as `prompt(ready) - prompt(first request)`;
  3. `ready_context` — the sum the agent must carry before productive work; the existing
     `ready_context` field, reported AS a derived number so its two components are auditable.

  Rationale: collapsing them hides the one term the product can CONTROL (the resume package —
  `readback_budget_tokens` / the handoff budget in `context-policy.json`) inside two terms it
  cannot. A single baseline would make "the successor started at 96k" actionable for nobody.
  Cost is one extra numerator per session; the numbers come from data already recorded.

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

**The subject is the MODEL, not the (model, template) pair (operator decision 2026-12-16).** We
choose a model for its intelligence, cost efficiency and suitability to a role and a task; the
suite exists to validate that **our instruction set is honoured by that model**, so we can safely
advise that model be run under agctl at all. Consequences: a template failure is a TEMPLATE
defect to fix first (it is the cheaper side to change), and a green run is a statement about the
model. Features that are safe unconditionally — supplying the model its own context-size
numbers, the marker vocabulary, the tool-batching steer — are NOT what the suite gates; the suite
gates the role rules that can be disobeyed.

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

**AgentIF is the benchmark to model the suite on, and it is the evidence that IFEval's numbers do
NOT transfer** (`RESEARCH-2026-12-16-FRAMEWORK-COMPARISON.md` §4, verified from the paper): 707
human-annotated instructions from 50 real agentic apps, averaging **1,723 words and 11.9
constraints** each — the size and shape of a real role template. Its headline metrics are **CSR**
(share of constraints satisfied) and **ISR** (share of instructions with ALL constraints satisfied):
the best model reached CSR **59.8** and ISR **27.2**, and GPT-4o **dropped from 87.0 on IFEval to
58.5**. Its ISR falls to approximately zero above 6,000-word instructions. Consequences: report an
**ISR-style number** (all constraints of a template honoured) as the headline rather than a
constraint-average, keep each template well under the length where ISR collapses, and expect the
failure modes to sit in "complex constraint structures and tool specifications" — exactly the layer
this design owns.

**Capability should be enforced structurally where the harness allows it.** The survey's most
copyable structural idea is that Hermes narrows a subagent by its TOOLSET, not by prose: a child
cannot widen tools, and a leaf loses delegation/clarification/memory tools. Where our adapters can
restrict tools per role, that is a stronger guarantee than any sentence in a template — and it is
the only part of conformance that is not a model-compliance question at all.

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
- **SOLVED 2026-12-16:** urgency is a ratio `(ctx-floor)/(optimal-floor)` clamped `[0,1]`, and the
  steer also carries the effective ceiling with its source; the declination is the
  `AGCTL_STATE v1 continue` marker. The OPEN part is the per-harness auto-compaction threshold
  table (research per adapter; report `unknown` rather than a guess).
- **Conformance pilot model (2026-12-16): `deepseek-v4.1-flash-eco`** — the current implementer
  default, so its result governs what ships; luna/sol follow once the task set is proven.

## 9. Where the prior simulator research already answered this

The design above does not start from zero: `agctl/src/agctl/context/` is the adopted, reviewed
compaction-economics engine. Durable references, so a later session does not re-derive them:

- **Reviewed semantics and reference figures:** `~/controller/work/compaction-simulator-v2/REVIEW.md`
  (+ `src/compaction_sim/{model,boundary,live,cli}.py`, `tests/`, `examples/`). **Not in any
  repository** (measured 2026-12-16: `~/controller/work` is outside the vbpub checkout) — it is
  cited by `agctl/nyxloom-trove/handoffs/agctl-P02-context-economics.md` and survives only on
  this cockpit's disk. The adopted copy in `src/agctl/context/` plus
  `agctl/docs/CONTEXT-ECONOMICS.md` is the durable record; do not treat the scratch tree as one.
- **The reference arithmetic** (same handoff, "Prepared proof"): orientation `B=70,000`, cache-
  read `115,000`, output `1,200`, cost `$0.02313`; advice growth mean `2,640`, p90 `4,200`,
  successor `B=45,000`, reset `$0.01788`, threshold `171,720`; replay 20 units.
- **What already exists and what does not:** `context analyze|advise|replay|hint` are shipped and
  read-only; `advise` already accepts EITHER normalized events OR a real Pi session transcript
  (`--pi-session ... --role ...`) through `pi_session.py`, and `Session` already records
  `ready_context` and markers. **What does not exist is the live tail** (nothing follows a
  running session) and the marker-with-context-size recording (§4g). Those two are the gap,
  not the engine.
- **The marker vocabulary is code, not a proposal.** `pi_session.py` compiles the six
  `AGCTL_STATE v1` lines (and `CONTEXT-ECONOMICS.md` documents them), and it accepts them ONLY
  in **user** messages — the constraint §1 turns into a design rule.

## 6. Non-controller sessions — context economy (operator 2026-12-26; DESIGN §11)

The product goal includes non-controller sessions: they receive the `ctx` size notes but
no forced yield (measured 2026-12-25/26: two subagents ran to ~500k input; a `fork`
starts at the parent's context). The product must let them use, in combination:
**self-compaction via prose** (emit measurement/probe results as prose at a cadence so a
`nyxloom-harness extract` prose readback carries them losslessly), **self-yield** at a
sub-goal boundary (PARTIAL + exact next step → external compaction or a fresh successor
scoped to the next sub-goal), and a **forward-oriented successor prompt/handoff written
just before the old session ends** — containing exactly what the successor will NOT
otherwise have (in-flight ids, traps, operator turns, next action). Combine the mechanisms
smartly: that is the token-efficiency trick for almost-lossless resume or fresh
continuation. AGC-88; `docs/design/agctl/RESEARCH-2026-12-26-subagent-context-lifecycle.md`.
