<!-- RECOVERY NOTE (controller, 2026-12-18T21:0xZ): the reviewer was briefed to make NO tree edits and
     return its text in the run stream. h-codex-review.sh therefore classified the run REVIEW-NO-REPORT
     (lib.sh:1978 requires a non-empty .last.txt). The TEXT WAS COMPLETE -- 47,380 chars, turn.completed
     EXIT=0 -- and this file is that text verbatim, recovered from the run stream by the controller.
     The NO-REPORT verdict is a defect of the adjudicator, filed as CTL-146. -->

<!-- CONTROLLER PUSHBACK (2026-12-18T21:05Z): see the block at the END of this file for the claims I
     re-measured against the tree. Two of them bear on the controller's own last commit and one of
     those is CONFIRMED as a live defect. Do not act on the report's recommendations before reading
     that block -- three of its starting assumptions are wrong in ways that reverse a priority. -->

# Design review — vbpub controller kit and agctl

**Reviewed revision:** `e06a37f2142d65723969ce410923a825d54b4c9c`  
**Scope:** Architecture, convergence, agent efficiency, persistence and lifecycle management.

## 1. Executive summary

The direction of `agctl` is sound. The main architectural problem is that it has acquired substantial knowledge about running agents while the controller kit continues to own many of the decisions required to run them. The result is a partially converged product with two policy implementations.

I would prioritize seven changes.

| Priority | Change | Why |
|---|---|---|
| 1 | Make `agctl` the owner of the agent lifecycle | Launch, resume, yield, completion and review should share one execution contract. |
| 2 | Introduce one resolved launch specification | Every launcher, prompt renderer and result checker should consume the same resolved route, identity, role and policy. |
| 3 | Make estate monitoring incremental and role-aware | Agents should receive changes relevant to their work without repeatedly reading historical results. |
| 4 | Give every role access to the same context lifecycle | Compacting, yielding and starting a successor should be common operations with harness-specific implementations. |
| 5 | Replace append-only working state with structured current state | A successor needs the current situation, outstanding obligations and decisions that still apply. |
| 6 | Make handover publication transactional and restart execution recoverable | The existing single-call interface is good, but interruption can still leave partially applied or ambiguous state. |
| 7 | Turn the doctrine manifest into an executable instruction registry | Rules should be selected, rendered and recorded once, with mechanical enforcement where supported. |

**The overarching recommendation is to stop developing cross-harness policy independently in the shell kit.** Existing reliable shell execution mechanisms can remain behind an adapter boundary. New shared behavior belongs in the Python product.

---

## 2. The product as it is

I see four responsibilities within one product.

- **Agent lifecycle management** — starting, observing, continuing, yielding, compacting and replacing agents.
- **Work coordination** — packages, worktrees, gates, reviews, dependencies and scheduling intent.
- **Agent orientation** — supplying the task, applicable doctrine, current facts and predecessor knowledge.
- **Harness integration** — translating those operations into Pi, Claude Code and Codex mechanisms.

This broadly agrees with the original `agctl` design. That document explicitly assigns controller identity, handover, run registry, harness launch and resume to `agctl`. It also establishes a boundary with fleetd, hostobs and nyxloom. Those boundaries remain sensible. (`docs/design/agctl/DESIGN.md:5-18`)

Today the seams fall in different places.

- `ctl` dispatches operations into shell and Python files.
- `agctl` resolves routes, evaluates decisions and reads estate state.
- The harness wrappers launch processes and independently resolve important aspects of their policy.
- Hooks and extensions implement context management and agent-facing notifications.
- Multiple files carry current state, historical evidence and instructions.

For example, `agctl run` currently determines a run mode and prints the decision. The actual launch remains another invocation of a controller wrapper. (`agctl/src/agctl/cli.py:407-443`)

This intermediate architecture was reasonable during migration. It becomes increasingly expensive as both sides acquire capabilities.

### Recommended product boundary

```mermaid
flowchart TD
    A["Agents and operators"] --> B["agctl CLI"]
    B --> C["Policy and lifecycle services"]
    C --> D["Configuration and instruction registry"]
    C --> E["Run, session and work state"]
    C --> F["Harness adapters"]
    F --> G["Pi"]
    F --> H["Claude Code"]
    F --> I["Codex"]
    C --> J["Existing gate and worktree tools"]
    E --> K["Estate views and batched events"]
```

The Python application should own the common policy. Harness adapters should provide native integration and report observations back to it.

---

## 3. Findings by area

### 3.1 Harness adapters

#### Finding A1 — The existing duplication is smaller in some places and deeper in others than the file listing suggests

`codex-impl.sh`, `pi-impl.sh`, `codex-review.sh` and `pi-review.sh` are compatibility symlinks to the corresponding `h-*` files. They are already inexpensive aliases.

Several meaningful abstractions also exist.

- Run-name ownership and stale-record retirement are shared through `lib.sh`. (`scripts/controller/lib.sh:641-891`)
- Cross-harness role resolution is shared. (`scripts/controller/lib.sh:1206-1389`)
- Claude and Codex reviews call the same adjudicator. (`scripts/controller/h-claude-review.sh:69-78`, `scripts/controller/h-codex-review.sh:101-110`)

These are good convergence steps.

The remaining duplication is primarily **policy duplication**.

| Behavior | Evidence | Assessment |
|---|---|---|
| Role-to-prompt selection | `h-codex-job.sh:104-115`, `h-pi-job.sh:877-884`, `h-claude-job.sh:109-114` | One shared decision |
| Yield-policy configuration and validation | `h-codex-job.sh:119-148`, `h-pi-job.sh:907-970` | Genuine duplication, including divergent treatment of explicitly empty overrides |
| Route, account and model resolution | `h-codex-job.sh:282-315`, `h-codex-window.sh:125-139`, `route-resolve.sh:81-179` | Common identity resolution plus harness-specific translation |
| Completion classification | `h-codex-job.sh:212-218`, `h-pi-job.sh:1827-1883`, `h-claude-job.sh:258-292` | Shared concepts with substantially different current definitions |
| Review adjudication | `lib.sh:1908`, `h-pi-review.sh:765-826` | Partially shared, with legitimate differences in reviewer authority |
| Trailer mapping | `lib.sh:1162-1204`, `job-check.sh:123-200`, `implementer-prompt-rules.md:3-29` | A substantially consolidated mapping with residual duplicate instructions and selection logic |

The completion classifiers illustrate the cost of the current arrangement. Codex reports `CODE-EXIT` or `NO-REPORT`. Pi distinguishes stream settlement, context exhaustion, empty completion, incomplete execution and report presence. Claude uses its own tree and report classification.

These distinctions matter to a controller regardless of which harness produced the outcome.

#### Finding A2 — Separate native observations from shared adjudication

Different harnesses genuinely require different implementations.

- Pi has print and RPC transports, and its context extension can intervene during execution.
- Claude has a machine stream, hooks and pane-driven restart operations.
- Codex has its own event vocabulary, profile/session handling and continuation behavior.

The harness-specific stream parsers belong in the adapters. Whether the resulting run satisfies its contract belongs in shared adjudication.

I would implement an interface along these lines.

```python
class HarnessAdapter(Protocol):
    def capabilities(self) -> HarnessCapabilities: ...
    def prepare(self, spec: LaunchSpec) -> PreparedLaunch: ...
    def start(self, launch: PreparedLaunch) -> ProcessHandle: ...
    def observe(self, run: RunHandle) -> Iterable[RunEvent]: ...
    def inspect_session(self, session: SessionRef) -> SessionFacts: ...
    def resume(self, request: ResumeRequest) -> ResumeResult: ...
    def compact(self, request: CompactRequest) -> CompactResult: ...
    def deliver(self, message: SessionMessage) -> DeliveryResult: ...
```

An adapter may implement an operation using a shell helper, RPC, an in-process extension or another native mechanism.

The common layer owns:

- Role and applicable authority.
- Context strategy and budgets.
- Prompt composition.
- Run identity and record ownership.
- Retry and continuation policy.
- Report validation and Git evidence.
- Review adjudication.
- Terminal outcome.

An adapter supplies facts such as `process_exit`, `turn_settled`, `stop_reason`, `session_ref`, `final_text_present` and context observations. Unknown facts remain explicitly unknown.

This allows one completion classifier to distinguish a successful task, a settled process with incomplete work, a valid yield and an indeterminate failure.

#### Finding A3 — The capability registry should drive dispatch

`ctl` maintains a capability display alongside its executable dispatch arms. A test compares the two because the table has previously drifted. (`scripts/controller/ctl:143-215`, `276-285`)

Meanwhile, `agctl` has a provider-dialect capability table admitting Pi and Claude but no Codex pair. (`agctl/src/agctl/capability.py:38-49`)

There is an important distinction within capabilities.

- Protocol compatibility.
- Implemented adapter operations.
- Availability for a particular model and account.
- Verified support for a particular transport and role.

Currently `route-resolve.sh` reads the route and provider registries through two CLI invocations, reconstructs the relationship in Python snippets, takes the first listed harness, and refuses every relaunch executor except Pi. (`scripts/controller/route-resolve.sh:81-137`)

That is precisely the translation `agctl` should own.

**Proposal:** One capability registry derived from registered adapters, with an explicit distinction between declared protocol support and verified operational support. Generate the CLI capability display from that registry. Keep runtime preflight for facts that require native interrogation.

Avoid a giant declarative table describing pane keystrokes or protocol parsing. Those belong in executable adapters.

#### Finding A4 — Resolve once, execute the resolved specification

The existing provider, account and route model is worth retaining. `agctl` already validates its registries and separates route choice from availability observations. (`agctl/src/agctl/providers.py:68-99`, `routes.py:65-82`, `selection.py:271-397`)

Build on that with an immutable `LaunchSpec` containing:

```yaml
schema: agctl-launch/1
run_id: ...
package_id: ...
role: implementer
harness: pi
provider: ...
account: ...
model: ...
effort: ...
transport: rpc
worktree: ...
base_sha: ...
context_policy: ...
instruction_bundle: ...
authority: ...
expected_trailer: ...
```

Record credential references, prompt digests and configuration provenance without recording secret values.

The launcher, retry logic, prompt renderer and final adjudicator all consume this specification. Resume reads the original specification and applies explicitly permitted changes.

The existing strict cached-resume versus cold-resume distinction already provides a good foundation. (`agctl/src/agctl/resume.py:122-249`)

---

### 3.2 Prompts and instructions

#### Finding P1 — Markdown is an appropriate instruction format

Agents understand Markdown. Human reviewers can read it, version it and discuss individual rules. I would keep Markdown for the authoritative prose.

The problem is how the documents are assembled.

The current tree actually has a promising solution in `doctrine-manifest.yaml`. It identifies which text is appended automatically and which text the controller supplies manually. (`scripts/controller/doctrine-manifest.yaml:24-69`, `108-129`)

However, executable selection still resides in the wrappers. The manifest even lists only Pi for the series-review and yield blocks, while the Codex wrapper also selects them. (`scripts/controller/doctrine-manifest.yaml:52-69`, `scripts/controller/h-codex-job.sh:104-148`)

The manifest should become the input to instruction selection.

#### Finding P2 — Role, workflow, authority and context strategy are different dimensions

`rules.md` requires controllers to paste a block and then paste a Pi-specific exception that overrides portions of that block. (`scripts/controller/rules.md:3-18`)

That puts conflict resolution into the agent's prompt.

Similarly, the common implementer paragraph contains Pi's namespace details and a complete model-to-trailer table. (`scripts/controller/implementer-prompt-rules.md:1-29`) Claude's wrapper then performs literal trailer substitution even though the shared document already includes a Claude row. (`scripts/controller/h-claude-job.sh:162-180`)

These instructions should be composed from smaller authoritative rules.

For example:

```yaml
id: commit-provenance
version: 3
applies_to:
  authority: repository-write
parameters:
  - expected_trailer
fragment: instructions/commit-provenance.md
verification: commit-trailer
```

The corresponding Markdown fragment can simply tell the agent which exact trailer to use, populated from its resolved launch specification.

I recommend these dimensions for instruction selection.

| Dimension | Examples |
|---|---|
| Role | Controller, implementer, reviewer |
| Review scope | Package, series, release |
| Authority | Read-only, repository-write |
| Lifecycle | Interactive, spawned, successor |
| Workflow | Registered gate, implementation series |
| Harness capabilities | RPC, native compaction, context enforcement |

A series reviewer should inherit the common reviewer rules plus the series scope. The shared renderer selects the applicable rules and rejects inconsistent combinations.

Record the instruction IDs, versions, parameters and rendered prompt digest in the run record. This is especially important when resuming an old session after doctrine changes.

#### Finding P3 — Give each rule one owner, with enforcement attached where possible

I would establish the following ownership.

| Rule | Owner |
|---|---|
| Commit provenance | Model identity and launch specification |
| Self-review and finalization | Common implementation workflow |
| Review scope and edit authority | Review contract |
| Gate evidence | Gate and evidence contract |
| Signal safety | Execution boundary and universally applicable instruction |
| Yield thresholds | Resolved context policy |
| Batching | Common agent instruction and batched tool interfaces |

`AGENTS.md` should continue to express estate policy. Derived prompt instructions should be generated or reference the canonical rules.

The five named instruction files are reasonable migration inputs. Their eventual number is a secondary question. The important unit is an independently identifiable rule.

---

### 3.3 Missing capabilities for efficient agent work

The current product is further along here than the review question initially suggests.

`agctl estate` already collects Git, runs, gate results, slots, peers, handover age, phase and monitors into one view. It has structured JSON output, a compact header and a bounded digest. (`agctl/src/agctl/estate.py:239-268`, `1092-1200`)

`agctl job` already supports registered jobs, event histories and cursor-based following. (`agctl/src/agctl/jobs.py:113-223`, `271-331`)

`agctl state` provides a closed phase vocabulary and explicit session claims. (`agctl/src/agctl/state.py:85-137`)

I would build on these rather than introduce parallel mechanisms.

#### Ranked gaps

| Rank | Capability | Current gap | Proposed operation |
|---|---|---|---|
| 1 | Relevant orientation | Estate facts, handover and role state are collected separately | `agctl ready --session self` |
| 2 | Incremental estate events | Digest changes are detected by comparing rendered text | `agctl events --after CURSOR` |
| 3 | Stable work identity | Package relationships partly depend on names and prose | Typed `package_id` propagated through launches and gates |
| 4 | Lifecycle recovery | Compaction, resume and successor mechanisms differ by harness | Common session lifecycle commands |
| 5 | Presence and readiness | Phase claims, process ownership and handover age describe different facts | Joined session presence view |
| 6 | Scheduling intent | Phase and next-action claims exist, but resource needs and dependencies lack a common submission contract | `agctl intent submit` |
| 7 | Budget management | Context economics and individual context guards exist | Resolved per-run and per-package budgets |

#### Finding M1 — The estate digest needs a notion of relevance and change

The digest currently iterates the gate results and includes every non-PASS result. It also examines every known run for selected conditions. (`agctl/src/agctl/estate.py:995-1060`)

Rendering truncates the resulting list at a bounded output size. (`agctl/src/agctl/estate.py:1063-1078`)

I executed the source-backed `agctl estate --digest` from the reviewed checkout. It succeeded and printed:

> DIGEST 2608: need a look

The displayed portion consisted of historical gate records and ended with the truncation marker.

This is strong practical evidence of the next problem to solve. Batching thousands of historical findings into a limited window makes relevant new events difficult to discover.

The hook currently caches the collector output per session and emits it when the whole rendered string changes. (`scripts/controller/hooks/ctx-hooks.py:782-829`)

That is coarse change detection. It does not provide item-level acknowledgement or a resumable event cursor.

**Proposal:** Give each relevant event a stable identity, subject, sequence and state. Introduce cursor-based delivery across all event sources. A role subscribes to packages, runs, gate events and peers. Provide a global view on demand.

Retain a deterministic compact header. The accompanying digest should contain newly changed or outstanding actionable events, with a count of the remainder.

#### Finding M2 — Avoid making every agent collect the whole estate

The collector is invoked synchronously by the hook with a 20-second timeout. (`scripts/controller/hooks/ctx-hooks.py:281`, `753-773`)

My read-only probe took more than ten seconds, although it completed within the permitted 20-second window.

A collector of this cost is appropriate for explicit orientation and potentially expensive when repeated across many active sessions.

I recommend a **shared local event index**.

- Collect each source once per freshness interval.
- Publish a consistent snapshot with source timestamps.
- Incrementally update changed records.
- Let every hook and CLI reader query that same snapshot.
- Expose stale or unavailable sources explicitly.

A daemon could eventually provide scheduling and delivery, but a bounded shared cache refreshed under a lock is a sufficient first implementation. Measure the benefits before introducing a permanent service.

#### Finding M3 — Make work identity a fact recorded at creation

`runs.py` derives package keys by stripping timestamps and yield suffixes. It explicitly acknowledges that topic matching against `STATE.md` is unverified prose. (`agctl/src/agctl/runs.py:255-289`)

This is appropriate for legacy discovery.

New package creation should assign an immutable work ID. Propagate it into every worktree association, run, review, gate request, handover and successor record.

That single decision would simplify much of estate reconciliation and enable an agent to ask:

```text
agctl ready --package AGC-123 --since <cursor>
```

The result should contain current ownership, dependencies, relevant recent events, pending evidence and the next actionable step.

#### Finding M4 — Close the loop from intention to schedule

`agctl state` deliberately treats phase and next action as agent claims. That distinction should remain. (`agctl/src/agctl/state.py:117-127`)

Extend this into a typed work-intent mechanism.

An agent declares the work it is ready to undertake, dependencies, the required resource class and expected evidence. The controller approves or claims it through the scheduler.

This would remove substantial prose-based coordination without giving `agctl` responsibility for host scheduling already owned elsewhere.

---

### 3.4 Persistence mechanism

#### Finding S1 — Working state and historical memory need different lifecycles

There is a small but important correction to the persistence model described in the brief.

The implemented `ctl compact` appends the new STATE section after existing content and rotates a prefix of older sections. HANDOFF implements prepending of the new resume block. (`scripts/controller/ctl-compact.py:876-884`, `929-982`)

The resume reader takes STATE from the beginning of the file when it overflows its effective cap. (`scripts/controller/resume-read.sh:206-234`, `376-377`)

Consequently, a newly appended STATE section can sit beyond the bytes served to the successor, particularly where the effective cap is smaller than the rotation target.

This illustrates a fundamental weakness of using one historical document as current state.

I would use four logical collections.

| Collection | Format | Lifecycle |
|---|---|---|
| Current working state | Schema-validated YAML | Replace or update by stable ID |
| Session and task events | JSON Lines | Append, index and archive |
| Handover | Immutable Markdown bundle with JSON manifest | Publish generations |
| Binding product knowledge | Tracked Markdown with decision metadata | Review, commit, supersede |

YAML remains suitable for a plan because agents and people both edit it. Each item must have a stable ID and validated fields.

STATE should represent a current projection containing outstanding problems, active obligations, relevant evidence and unresolved questions. Updating a fact supersedes its previous version.

The historical event stream retains the previous versions.

#### Finding S2 — The byte-cap arithmetic is honest about a real constraint, but it couples unrelated content

I reproduced the current cap calculation from the committed configuration.

| Read shape | STATE | HANDOFF | Total content allowance |
|---|---:|---:|---:|
| Main | — | 3,000 B | 16,700 B |
| Topic without decisions | 15,000 B | 3,000 B | 28,000 B |
| Topic with decisions | 13,125 B | 2,625 B | 27,998 B |

Sources: `scripts/controller/.env.controller:391-428`, `scripts/controller/resume-read.sh:117-126`, `373-375`.

The proportional fit is mathematically straightforward. Semantically, it is unsuitable as the final policy. Adding a binding decision reduces the amount of working state available. Enlarging a handover allowance steals space from every other allocated slice.

There is also a duplicated implementation despite the recent geometry consolidation. Bash computes actual read caps, while Python reproduces the formula for reporting. (`scripts/controller/resume-read.sh:117-126`, `scripts/controller/ctl-compact.py:393-455`)

Moreover, Python's reporter reads its defaults path directly, while the reader uses the layered controller configuration. (`scripts/controller/ctl-compact.py:1655-1667`, `scripts/controller/resume-read.sh:63-67`)

**Proposal:** One bounded renderer owns what the successor reads and the report of what it omitted. Use priority-based allocation.

1. Reserve space for identity, objective and outstanding actions.
2. Include binding decisions and unresolved blockers as complete records.
3. Include current work and evidence summaries.
4. Allocate remaining space to useful historical context.
5. Emit stable references to omitted material.

Calculate the final output size, including headings, explanations and references. Keep the existing single-output constraint of approximately 30,000 characters, with a conservative byte-based bound.

Storage may exceed that bound. The bounded projection is the constrained object.

#### Finding S3 — The new extra-handover accommodation exposes the limitation of adding more file caps

The newest commit adds `RESUME_READ_CAP_BLOCK_EXTRA=1100`.

The configuration commentary describes a second call returning the omitted tail. However, the actual `emit()` implementation adds the extra tail to the ordinary read when requested. (`scripts/controller/.env.controller:407-414`, `scripts/controller/resume-read.sh:229-232`)

For a fully allocated topic read, the content allowance then reaches 29,100 bytes, before headers and truncation markers. The established design reserves approximately 1,700 additional bytes for formatting. (`scripts/controller/resume-read.sh:76-83`)

I verified this arithmetic. I did not construct a maximal end-to-end live read.

The useful feature here is targeted expansion. I would implement that directly:

```text
agctl handover read --generation 42 --section omitted
```

The primary read remains bounded. A successor can batch targeted supplementary reads alongside its other independent orientation work.

#### Finding S4 — Make omissions addressable

Archives are intentionally excluded from the ordinary resume path. That is sensible.

An archive pointer is useful only when the successor can identify what knowledge it needs. A generic pointer to a large historical file requires further investigation.

Every archived structured entry should retain an ID and a direct lookup operation. The primary projection should report omitted records by ID, subject and reason.

This lets an agent ask for several specific archived facts in one call.

---

### 3.5 Prune, archive and canonical documentation

#### Finding R1 — Explicit disposition is the right principle

The existing decision classifier is conservative. Explicit retirement metadata permits retirement. A referenced tracked path produces `FOLD-CANDIDATE`. Everything else remains `KEEP`. (`scripts/controller/ctl-decisions.py:275-290`)

That is a good starting point.

However, whether a pathname is tracked cannot establish whether the same knowledge has been preserved there. The code appropriately treats this as a candidate for judgment.

The persistence move command also performs useful validation before applying caller-selected moves. (`scripts/controller/ctl-persistence.py:222-286`)

I would retain explicit disposition while making its structural basis stronger.

#### Finding R2 — Make pruning mechanical through lifecycle state

Use a rule model such as:

| Record type | Removal from active projection permitted when |
|---|---|
| Active task | It reaches a terminal disposition and no active dependency requires further action |
| Observation | A newer observation supersedes it |
| Open problem | It is resolved, explicitly deferred or transferred to a tracked backlog item |
| Binding decision | It is revoked, superseded or promoted to a canonical tracked document |
| Handover | Its successor generation has been published and acknowledged |

For durable promotion, record:

```yaml
decision_id: D-042
disposition: promoted
canonical_path: agctl/docs/DESIGN-GUIDE.md
canonical_section: ...
commit: ...
```

The tool verifies that the commit and destination exist. The controller or reviewer confirms substantive preservation.

Once that disposition exists, archiving becomes mechanical.

#### Finding R3 — Retire general-purpose text surgery as a normal workflow

`ctl state prune` currently resolves textual sections and may remove them outright or replace them with pointers. Its preview hash is a useful safeguard, but a pointer's content remains caller-supplied. (`scripts/controller/ctl-state-prune.py:223-291`, `306-319`)

`ctl persistence --move` identifies plan blocks using top-level regular-expression boundaries. (`scripts/controller/ctl-persistence.py:94-146`)

This is useful maintenance tooling for legacy documents. Its increasing sophistication indicates the limits of the underlying representation.

In the target design, normal updating, supersession, promotion and archival are typed lifecycle operations. Generic prune remains a migration or repair tool.

The repository/working-state boundary must remain explicit. `.controller-state/` and its archives are working memory. Backups provide useful recovery, and durable product knowledge belongs in reviewed repository documents. The current design already recognizes this distinction. (`scripts/controller/docs/STATE-VS-WORK.md:15-42`, `AGENTS.md:1275`)

---

### 3.6 Handover before compaction

#### Finding H1 — Preparing the handover at maximum information is the right design

The single section-delimited STDIN payload is well chosen. It preserves multiline prose and avoids the failure window between multiple agent tool calls. (`scripts/controller/ctl-compact.py:687-752`)

I would preserve that interaction.

The handover could be substantially more efficient if the agent supplied only the facts requiring its judgment.

Today the controller is responsible for coordinating handover prose, guidance, a resume prompt and STATE. This creates opportunities to restate the same information.

Generate everything mechanically available:

- Original task and work ID.
- Current worktree and exact head.
- Active runs and gate results.
- Outstanding dependencies.
- Last consumed event cursor.
- Existing subscriptions.
- Current route, role and context policy.

Ask the predecessor to supply:

- What it was trying to achieve.
- Decisions and reasoning that are still relevant.
- Half-understood findings or incomplete work.
- The next few concrete actions.
- Questions that require an operator decision.

#### Finding H2 — Give the successor a consistent read order

I recommend the following order.

1. Identity, original objective and applicable instructions.
2. The predecessor's intended first action.
3. Current plan, blockers and binding decisions.
4. Live reconciliation against runs, heads, gates and sessions.
5. Supplemental reasoning and evidence references.
6. Targeted history when required.

The current hooks already recognize that the successor should read its own role's handover, with explicit recovery behavior when a handover or readback is missing. (`scripts/controller/hooks/ctx-hooks.py:1413-1469`, `2092-2141`)

Retain these protections through a common ready/prime operation.

The generated resume prompt can be extremely short once the recovery entry point is reliable.

#### Finding H3 — All roles need a common context lifecycle

The current mechanisms differ materially.

- Claude has a controller pressure ladder and a special compaction verb.
- Pi controllers can trigger compaction from `agent_end`.
- Pi implementers receive an enforced yield policy with context-window reserve.
- Codex implementers receive the rendered yield instruction.
- Review modes omit the implementer yield mechanism.

Sources: `scripts/controller/hooks/ctx-hooks.py:677-694`, `2113-2127`, `scripts/controller/pi-ctl/core.mjs:2044`, `2300-2306`, `scripts/controller/pi-ctx-extension.js:71-139`, `scripts/controller/h-codex-job.sh:116-149`.

Most importantly, `ctl compact` itself is Claude-specific. Its default helper is `h-claude-compact.sh`, and its preflight explicitly restricts the target to a Claude pane. (`scripts/controller/ctl-compact.py:68-75`, `655-675`)

Uniformity should mean a common context lifecycle with an appropriate strategy for each role and harness:

- `compact-in-place`
- `yield-to-successor`
- `resume-existing`
- `replace-with-fresh-session`

An interactive controller may prefer in-place compaction. A spawned implementer may prefer a successor. A reviewer may benefit considerably from resuming the warm session.

Use a shared policy function to decide when to advise, request or enforce a boundary. Native hooks and extensions implement the applicable intervention.

The documented decision to disable unsolicited automatic compaction increases the importance of this work. (`agctl/docs/HARNESSES.md:69-116`) I did not independently verify the live settings of every running harness.

---

### 3.7 Atomic compaction

#### Finding T1 — The current implementation achieves single-call submission and individual atomic file replacement

It does several important things well.

- Validates input and write destinations before applying changes.
- Checks the pane and helper.
- Plans handover and STATE updates before writing.
- Uses atomic rename for individual files.
- Distinguishes helper launch, restart confirmation and prompt submission in its receipt.

Sources: `scripts/controller/ctl-compact.py:1321-1432`, `1454-1485`, `765-782`, `1558-1576`.

These are worthwhile safeguards.

The implementation itself explicitly acknowledges that the state-directory claim is not a transaction and that a kill between two file renames can leave partial state. (`scripts/controller/ctl-compact.py:1275-1284`)

#### Finding T2 — Several interruption windows remain

| Interruption point | Possible state |
|---|---|
| After HANDOFF write | New handover generation exists while STATE is old |
| During STATE archive/live-file replacement | Archive and active STATE describe different generations |
| After writing files but before helper launch | Complete handover exists with no compaction in progress |
| After `Popen` | Helper exists, but its eventual result is unknown |
| After native compaction, before prompt delivery | Session has compacted and awaits priming |
| After prompt submission, before acknowledgement | Delivery may have happened but completion is uncertain |

These follow directly from the ordered writes and detached launch. (`scripts/controller/ctl-compact.py:1477-1555`, `h-claude-compact.sh:101-104`, `145-152`)

There is a further ownership concern. The state-directory claim ends before the helper starts, and the helper receives paths to guidance and prompt files that it reads later. A subsequent operation can therefore change those files while an earlier request is outstanding. (`scripts/controller/ctl-compact.py:1439-1445`, `1533-1552`, `scripts/controller/h-claude-compact.sh:78-84`, `150`)

The existing per-pane lock serializes typing. It does not bind mutable prompt content to the earlier request.

#### Finding T3 — Treat atomic publication and external execution as different guarantees

I would implement compaction as a recoverable operation with an immutable generation.

```text
REQUESTED
    → PREPARED
    → PUBLISHED
    → COMPACT_REQUESTED
    → COMPACT_CONFIRMED
    → PRIMING_DELIVERED
    → ACKNOWLEDGED
```

Failures with indeterminate external effects remain explicitly indeterminate until reconciled.

A practical filesystem implementation is enough.

1. Create a staging generation containing the complete handover, state snapshot, manifest and rendered prompt.
2. Validate every element.
3. Publish the immutable generation and atomically update a `CURRENT` pointer.
4. Record the pending restart request.
5. Let the detached executor consume only that generation.
6. Bind the compaction and priming receipts to the operation, session and generation.
7. Make repeated submissions of the same request return or resume the existing operation.

Readers consult only published generations.

An executor restart can safely discover a published but unexecuted operation. An ambiguous native command requires reconciliation before it can be repeated.

This is stronger than attempting to make external tmux or harness actions part of a filesystem transaction. The state publication can be atomic. Native execution should be recoverable and observable.

The Claude helper's existing receipt check is valuable and should be carried forward. (`scripts/controller/h-claude-compact.sh:89-99`)

---

### 3.8 The `agctl` boundary

#### Finding G1 — `agctl` is helping, but its original migration boundary has lasted too long

The approved design already says cross-cutting logic belongs in `agctl`, with Bash retained as an execution shim. (`docs/design/agctl/DESIGN.md:14-18`)

It also describes an authoritative run registry and an actual `agctl run` launch operation. (`docs/design/agctl/DESIGN.md:28-40`)

The current CLI instead provides several decisions that another tool must separately turn into actions.

I would retain the distinction between planning and execution, while unifying their implementation.

For example:

```text
agctl run --route R --package P --worktree W --prompt P --plan-only
agctl run --route R --package P --worktree W --prompt P --detach
```

Both calls use the same resolver. The first returns the prepared specification. The second executes it.

The same applies to review, resume, relaunch and compact.

#### Finding G2 — Configuration needs one resolver and several appropriate schemas

The shell kit has a substantial layered configuration parser. (`scripts/controller/lib.sh:393-442`)

`agctl` also has a typed configuration resolver. (`agctl/src/agctl/config.py:271-369`, `553-613`)

Then `estate.py` implements an additional narrow reader for controller timeout settings, which does not use all the host-file selection behavior of the shell parser. (`agctl/src/agctl/estate.py:901-930`)

This is unnecessary duplication.

Use one configuration service that returns typed, resolved values with provenance. Preserve established precedence and compatibility for old configuration files.

Separate schemas remain useful for:

- Providers and accounts.
- Routes.
- Role and context policy.
- Site and host configuration.
- Instruction definitions.

These can live in separately maintained files without creating multiple owners for the same key.

Shell adapters consume the resolved environment or arguments. JavaScript extensions receive the relevant resolved policy projection.

#### Finding G3 — The CLI should express the distinction between queries and commands

My proposed end state is:

| Current surface | Target owner |
|---|---|
| `ctl job`, `ctl review`, `agctl run`, `agctl review` | `agctl` lifecycle commands |
| `ctl start`, `ctl resume`, `ctl restart`, `ctl relaunch` | `agctl session` operations |
| `ctl compact`, `resume-read.sh` | `agctl` handover and context services |
| `ctl persistence`, `ctl state prune`, `ctl decisions` | `agctl` knowledge lifecycle |
| `job-check.sh`, `job-status.sh`, `ctl-status.sh` | Common evidence and status readers |
| `ctl accounts`, models, `route-resolve.sh` | `agctl` registries and adapter preflight |
| Pane typing and native RPC | Harness execution adapters |
| Remote gate execution | Existing supported gate workflow |

Existing entry points can remain as compatibility aliases during migration.

Preserve the read-only contract of queries. `estate`, `status`, `inspect`, `select` and explicit plan operations should continue to leave execution state untouched.

The estate hook should call the same application service that backs the public CLI. Its existing subprocess integration and bounded failure reporting are useful in the interim. (`scripts/controller/hooks/ctx-hooks.py:736-773`)

I did not reproduce a CLI-surface failure in this revision. The source-backed digest completed successfully. Compatibility failures in other installed versions remain unverified.

---

## 4. Target design and migration path

I would make this convergence a sequence of independently verifiable ownership transfers.

### Step 1 — Shared configuration and resolved launch specification

**Deliverable:** One Python resolver producing a typed launch specification from current configuration, route, role and work identity.

The existing launchers consume it. Preserve native execution and output behavior.

**Verification:** For a matrix of existing routes, roles and overrides, compare the effective model, account, effort, transport and context policy with the actual child invocation.

### Step 2 — Instruction composition

Turn the doctrine manifest into the selection input and introduce a common renderer.

Resolve trailer text and context-policy parameters once. Record the resulting instruction bundle in each run.

**Verification:** Every supported role and harness receives the intended rules exactly once. Unknown parameters and incompatible authority selections are refused.

### Step 3 — Common run records and adjudication

Introduce an authoritative run record and normalized event interface.

The adapters continue producing native streams. A common classifier applies the role's completion and review contract. Existing readers receive generated compatibility records during the transition.

**Verification:** Replay recorded streams and corresponding Git/report evidence through each adapter. Cover absent reports, incomplete turns, context exhaustion, review modification, usage limits and unknown state.

### Step 4 — Incremental estate collection

Introduce stable package IDs and a shared local snapshot/event index.

Connect the existing job registry and watch subscriptions to incremental delivery. Add role-specific orientation.

**Verification:** Two subscribers with distinct cursors receive the appropriate events. Historical failures cannot displace new relevant events from a bounded digest.

### Step 5 — Structured current state

Import existing plans, STATE sections and decisions into versioned records. Preserve the original material.

Provide generated Markdown views and a common bounded renderer.

**Verification:** Imported decisions and active obligations remain individually discoverable. Test the final serialized read against the actual 30,000-character constraint, including supplementary expansion, markers and Unicode.

### Step 6 — Recoverable handover publication

Introduce immutable generations and the lifecycle described in finding T3.

Initially connect the existing Claude compaction helper as an adapter. Then connect Pi and other supported harness mechanisms.

**Verification:** Inject interruption after each publication and execution boundary. Recovery selects one coherent generation, never silently repeats an uncertain external action, and identifies the operation's actual state.

### Step 7 — Uniform context lifecycle and adapter execution

Provide compact, yield and successor operations for every supported role and harness, respecting native capabilities.

Start retiring shell code whose policy has moved to the common layer.

**Verification:** Exercise a common lifecycle matrix with recorded or fake harness interfaces, followed by bounded live acceptance of the native operations.

### Gate economy

These steps should use the existing registered controller and agctl lanes. Keep the controller suite's 90-minute budget unchanged. (`scripts/controller/run-gate.toml:9-17`)

The newest commit's test-discovery witness addresses a genuine problem with unwired tests. (`scripts/controller/tests/test-suite-coverage.sh:35-55`) As the shared Python contract grows, natural parametrized adapter tests should replace duplicated policy assertions.

In particular, I would avoid elaborate parity tests between two surviving implementations of a policy once an ownership transfer is complete. Delete the obsolete implementation.

Gate evidence must remain bound to the exact judged revision. Where transfer across commits is allowed, establish that the advanced revision leaves the actual graded inputs unchanged.

---

## 5. What NOT to change

Several mechanisms are load-bearing and deserve preservation.

### Run ownership by kernel lock

The run-name ownership design handles reuse, wrapper death, inherited descriptors and stale-record retirement. This is mature infrastructure with a sound fundamental contract. (`scripts/controller/lib.sh:641-891`)

Move its ownership carefully if necessary. Preserve its semantics.

### Strict session and account identity

Account, model, route and effort are distinct facts. Cached resume must retain the required identity and explicitly report unavailable or indeterminate state. (`docs/design/agctl/DESIGN.md:35-37`, `agctl/src/agctl/resume.py:122-249`)

### Explicit unknown and unreadable states

The estate view already differentiates unavailable source information, unknown heads and absence of matching gate results. (`agctl/src/agctl/estate.py:365-405`)

That discipline is central to mechanical agent support.

### Native harness mechanisms

Keep the native RPC, hook, stream-parsing and tmux implementations where they are appropriate. The uniform interface should expose their capabilities and limitations.

### Evidence binding and child exit status

Preserve the independent evidence checks for gate results. The remote gate workflow explicitly checks pinned verdicts and checkout binding. (`scripts/controller/remote-gate.sh:1070-1133`)

Maintain the prohibition on signalling unowned processes and pattern kills.

### Single-call handover submission

The section-delimited STDIN interface is an effective agent-facing format. Preserve its simplicity while strengthening the publication and recovery implementation behind it.

### Advisory storage targets and bounded orientation

The operator's decision to allow state to be preserved even when it exceeds a target is correct. Keep that freedom and enforce the output budget at the read projection.

### Markdown as the human knowledge format

Design rationale, task reasoning and decisions benefit from readable prose in version control. Structure the fields that software needs to query.

---

## 6. Open questions for the operator

These are genuine product choices requiring operator direction.

1. **Should `agctl` become the sole public agent-control CLI?**  
   My recommendation is yes, with `ctl` retained as a compatibility entry point while consumers migrate.

2. **How uniform should the context strategy be across roles?**  
   I recommend making both in-place compaction and yield-to-successor available to every supported role, with role-specific defaults and explicit harness capabilities.

3. **What scheduling autonomy should an agent receive?**  
   Should it only declare intent, claim preapproved work, or autonomously launch dependent work within an assigned budget? Typed intent and dependency records support all three policies.

4. **How should active binding decisions be promoted to repository documentation?**  
   Should the controller approve promotion itself, or should promotion of estate-wide policy require explicit operator disposition?

5. **How much event infrastructure is desirable?**  
   I recommend starting with a shared local incremental index. A persistent `agctld` service becomes justified when independent event delivery, scheduling or execution recovery requires it.

6. **Which budgets are hard contractual limits?**  
   Context-window safety, monetary spend, elapsed time and package-level expenditure have different consequences. The operator should decide which trigger advice, controlled yield or refusal to undertake further work.

---

## Review evidence and account

- Inspected the checked-out revision `e06a37f2142d65723969ce410923a825d54b4c9c`, including the latest merge delta and the broader controller and agctl architecture.
- Executed the source-backed `agctl estate --digest` as a read-only probe. Exit status **0**, with 2,608 digest items and truncated output.
- Independently calculated the configured resume-read budgets and verified the effective STATE and HANDOFF allocations.
- Ran `git diff --check HEAD^1..HEAD`. Exit status **0**.
- Checked Git status before and after the review. The checkout remained clean at the same revision.
- No tests, gates, agent launches, package installations or process-control experiments were performed.
- No files were modified. All design findings were deliberately left for implementation after review.

The central design decision is already present in the approved agctl architecture. Completing its ownership transfer would provide substantially more benefit than continuing to improve the separate wrapper implementations.
---

# CONTROLLER PUSHBACK — every claim below was RE-MEASURED against `e06a37f21`, not accepted

Written 2026-12-18T21:05Z by the controller that dispatched this review. The operator asked for the
report *and* for pushback. Nothing here is a rejection of the report's direction — its shape is right
— but four particulars change the order of work, and one is a defect in my own most recent commit.

## CONFIRMED, and it is a defect I introduced: S1 (STATE append vs head read)

**The claim:** `ctl-compact.py:876-884` appends the new STATE section; `resume-read.sh` reads STATE
from the HEAD; therefore a new section can sit beyond what a successor is served.

**Measured — both halves are exact.**
- `ctl-compact.py:934` literally: `merged = current.rstrip("\n") + "\n\n" + section.rstrip("\n") + "\n"`
  — **append at the END.**
- `resume-read.sh:378` calls `whole_file "$base/STATE.md" "STATE" "$CAP_STATE"` with the default
  `mode=head`, and `emit()` prints `head -c "$cap"`.
- **Live proof in my own file:** `/workspaces/vbpub/.controller-state/agctl/STATE.md` was 14732 B
  against an **effective** cap of 13125 B, and my newest section sat at **line 142 of 159** — i.e.
  BEYOND the served head. The reader printed
  `omitted below: "## 2026-12-18T20:57Z — COMPACT AT A CLEAN BOUNDARY..."`.
- **The cause is a cap mismatch, and it is the sharper form of the finding:** rotation targets the
  **DECLARED** cap (`read_caps_cache["state"]` = 15000) while the reader applies the **EFFECTIVE**
  one (13125, because a 4000 B DECISIONS slice shares the 28000 B budget). So there is a **1,875 B
  window** in which rotation does not fire and the newest section is nevertheless unreachable.

**This is worse than the report says**, because the report describes it as a possibility. It was live,
in the controller's state, at the moment I filed it — and I had already paid for it once this session,
rewriting a 20:57Z section whose cause I misdiagnosed as "368 B over cap" when the real mechanism was
"the section I just wrote landed at the bottom". Priorities: **this outranks any of the reviewer's
seven steps.** Recommendation adopted: STATE rotation must test the EFFECTIVE cap, and the new section
must be PREPENDED (or the reader must read the TAIL) so "newest" and "served" are the same region.

## CONFIRMED, and it is MY commit that introduced it: S3 (the opt-in tail)

**The claim:** `RESUME_READ_CAP_BLOCK_EXTRA` adds its tail to the ordinary read when requested, so a
fully allocated topic read can reach 29,100 B and, with the ~1,700 B of formatting the design
reserves, breach the ~30,000-character inline limit.

**Measured — the arithmetic is right and the safety argument is incomplete.** The plain-topic caps sum
to **32,000 B unscaled**, which `fit_caps` already scales to 28,000; the EXTRA adds **1,100** *after*
`fit_caps`, giving **29,100** content bytes, and headers push it toward 30,000.
**But the reviewer's stated doubt is the correct doubt:** I did not construct the maximal live read
either. What I *can* measure is what happened on real roles:

```
ciu        default= 25575  opt-in= 26691  delta= 1116
agctl      default= 26236  opt-in= 26236  delta=    0
platform   default= 14383  opt-in= 14383  delta=    0
```

So the opt-in is bounded and small in practice, but **nothing guards it**: `test-resume-read.sh:573`
asserts `TOTAL <= 28500` and the real-read assertions at `:637`/`:641` run **without** the opt-in flag.
**A knob that can add 1,100 B to a read has no assertion that the resulting read still fits.** That is
a gap I created, and it is the same class the operator named: *"probably also not force hard limits,
rather give targets, some overshoot is cheaper than shave iterations"* — but a target with no
measurement is not a target, it is a hope. **Fix: one assertion that runs the widest role WITH
`RESUME_READ_BLOCK_EXTRA=1` and holds it to the same bound.** Cheap, and it closes the hole.

## REFUTED IN PART: the report's premise that `ctl compact` is Claude-specific (H3)

**The claim:** `ctl compact` "itself is Claude-specific"; its default helper is `h-claude-compact.sh`
and its preflight restricts the target to a Claude pane (`ctl-compact.py:68-75`, `655-675`).

**Measured:** the FILE GEOMETRY half is harness-agnostic and already shared — `append_state_section`,
the handover insertion, the rotation, and the receipt are all applied by `ctl compact` before any
helper is named. What is Claude-specific is the **RESTART + PRIME** half. **So the finding is right and
its framing is wrong**, and the difference changes the work: making the context lifecycle uniform is
**not** "port a Claude verb to three harnesses", it is "split an already-general publication step from
a harness-specific execution step" — which is exactly the report's own T2/T3 recommendation. Those two
findings should be merged; as written they look like double the work.

## REFUTED: the caps are described as "unsuitable as the final policy" without the constraint that binds them (S2)

**The claim:** proportional scaling is "semantically unsuitable as the final policy", and adding a
decision reduces working state.

**Measured:** the coupling is not policy, it is **arithmetic forced by a tool limit.**
`test-resume-read.sh:573` pins `TOTAL <= 28500` against the Bash tool's ~30,000-character inline limit;
`.env.controller:403-412` records this and why "raise the handover cap" is not one line (3000→5000
scales STATE 13125→~10800 and makes the overflow worse). The reviewer *did* find the right remedy
("storage may exceed that bound; the bounded projection is the constrained object") and it is the one
the operator's 2026-12-18 decision already adopts. **So the finding is correct and its recommendation
is already the plan** — what is missing is the mechanical prioritisation (identity → decisions →
blockers → work → history), which is genuinely new and worth doing.

## THE ONE PLACE I DISAGREE WITH THE DIRECTION

Step 1 proposes "one Python resolver producing a typed launch specification". **Before that lands,
CTL-147 must be fixed**, because a resolver that faithfully resolves today's registry would faithfully
resolve `github2` to **whichever provider it happened to read first** — the ambiguity is in the DATA,
not in the resolver. `providers.defaults.toml` defines account `github2` **twice** (openai-codex at
`:32-33`, opendesign at `:49-52`), and `codex-impl.sh:309-310` silently picks the opendesign one for
the route string `deepseek-github2`. A single resolver over an ambiguous registry does not remove the
ambiguity; it centralises it. **A registry that refuses a bare id owned by two providers is the
prerequisite, not a detail of the migration.** Measured evidence: the operator's subscription sat at
90%/98% while my probe of "the github2 account" returned `insufficient_balance` — and the truly
decisive comparison is that `--probe luna` (same account, `~/.codex2`) returned **ok** at 21:03Z.

## WHAT I ADOPT, IN ORDER (each separately landable, none a bulk redesign)

1. **STATE rotation vs the reader's cap** (S1/CONFIRMED, live) — rotation tests the EFFECTIVE cap;
   newest section must be the served region. Small, testable, and it repairs a real data-loss path.
2. **An assertion for the opt-in read** (S3) — one test, widest role, `BLOCK_EXTRA=1`, same bound.
3. **CTL-147** — provider-qualified account ids, refusal on an ambiguous bare id, and a probe whose
   receipt names provider + account + model.
4. **CTL-146** — the adjudicator asks the adapter where its final text lives; a complete review must
   not exit 6.
5. Then the report's Steps 1-3 as it orders them, with step 1 gated on 3.

The report's §5 "What NOT to change" is, in my judgement, entirely correct and should be treated as
binding constraints on any migration: kernel-lock run ownership, strict account identity, explicit
unknown states, native harness mechanisms, evidence binding, single-call handover submission,
advisory caps, and Markdown for human knowledge. Its six open questions are genuine operator calls and
I am not answering them on the operator's behalf.
