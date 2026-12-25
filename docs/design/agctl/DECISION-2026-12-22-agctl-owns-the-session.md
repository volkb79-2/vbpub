# DECISION 2026-12-22 — agctl places and supervises the session: `resolve` is a HANDLE, not a tuple

Status: **ACCEPTED by the operator 2026-12-22** (three answers to a direct interview; the controller's
questions and the operator's words are quoted VERBATIM below, because they are the authority and a
paraphrase is not). EXTENDS `DECISION-2026-12-PRODUCT-SHAPE.md` §1 (the adapter surface) and SUPERSEDES
the narrower assumption that `agctl` is a resolver that only prints a tuple.

## 0. The one-line shape

**A controller asks `agctl` for a HANDLE TO A RUNNING, STEERABLE AGENT.** `agctl` chooses
harness × provider × account × model × effort, ensures a session exists for it, and hands back the
means to steer it. `resolve` still EXISTS as the pure form (compute the tuple, launch nothing), but it
is now the INNER call behind placement, not the whole product.

This is what makes agctl the mechanism the operator wants it to be: *"we want agctl in the loop anyway
for mechanical monitoring the sessions (e.g. command approval,...)"*. A tool that only prints an argv
cannot monitor anything.

## 1. The three decisions, and their trade-offs as they were put

### 1a. Placement is an OPTIONAL path a controller may take (DECIDED: yes, with `resolve` retained)

The question put to the operator was whether `agctl` should ever LAUNCH the harness, since that
collapses two layers; the operator chose the handle path and gave the reason above.

**What the handle path BUYS:**
- **One selection brain.** The controller stops re-deriving "which account, which model, which
  harness"; today that knowledge is spread over route strings, three shell lookup tables and an
  untracked host file (CTL-149's finding).
- **Allowance-aware placement is possible at all.** Choosing between `opendesign github2` and
  `opendesign volker` requires reading live provider state, which a launcher cannot do cheaply and
  which `agctl limits` already does. The operator's requirement — *"a controller would know it wants a
  impl agent knowing e.g. `opendesign github2` was exhausted it would place it on `opendesign volker`"*
  — is unsatisfiable without this.
- **Mechanical monitoring becomes possible**: command approval, tool-call guards, context advice, and
  the two `AGC-82`/`AGC-83` needs (route-change without losing work; a prepare-only compaction that
  hands the prompt back) all require a process `agctl` owns or observes. The product-shape decision's
  **guard** and **injector** surfaces are exactly this, and they only work in the loop.
- **The Bash tree can actually retire.** `DEC-008` says agctl eventually replaces all bash; a resolver
  can never replace a launcher, so the handle path is the prerequisite for that retirement.

**What it COSTS, stated so it is chosen knowingly:**
- **A new failure surface in the hot path.** Today a launch can only fail in the shell; afterwards it
  can fail in `agctl`'s process management, which is a strictly larger thing to test. Every refusal
  that the wrappers currently make (bad route, unseeded credential, pane busy) must survive the move
  with an equivalent witness.
- **Lifetime coupling.** If `agctl` starts it, the question "what happens to the agent when `agctl`
  is not around / is restarted / is upgraded mid-run" is now live. `AGC-82` already says the harness
  restart's effect on in-flight agents is UNPROVEN; a handle path inherits that question and must not
  silently assume a detachment answer.
- **Two entry points to keep honest.** Keeping `resolve` beside the handle path risks drift — the very
  defect `CTL-149` and the three byte-identical launcher pairs already exhibit. **The guard against
  that is structural: placement must CALL `resolve` internally, and a test must assert that the
  handle's chosen tuple equals `resolve`'s output for the same request.** Two implementations of one
  selection rule are forbidden; one implementation with two surfaces is required.
- **The existing test suite's subject changes.** Wrappers are tested by asserting argv and files
  written; a handle path is tested by asserting a process appears, is steerable, and can be asked about
  itself. That is a heavier acceptance harness, and the controller suite's 90 m budget does not move.

### 1b. An explicitly named-but-impossible request REFUSES; a non-default PREFERENCE is HONOURED (DECIDED)

Operator, verbatim: *"when specifically named and impossible (like exhausted) do return a error. but
suppose controller wants a openai sol review, this would deviate from agctl default selection but honor
the steering."*

So the rule is **two-sided, and the two halves must not be confused**:

| the request | the answer |
|---|---|
| names something explicitly (harness/account/model/an effort) that **cannot** be served | **ERROR / refusal**, naming both the ask and the obstacle |
| names something explicitly that **can** be served, though it is not the default choice | **HONOURED**, not overridden, not silently "corrected" to the default |
| states only a PREFERENCE / soft hint | the selector may substitute, and MUST say what it did and why |

**Why this is the right boundary and not pedantry:** an explicit name is the caller's intent, and
`selection.py` already holds that an explicit pin *"is audited identity, so it is honoured … never
swapped for another route"*. Silently substituting `volker` for a requested `github2` would make the
audit trail a lie, and the controller would place a reviewer on an account it never chose. Conversely,
treating an unavailable default as an error would make the tool refuse the common case. **The
distinction to encode is NAMED vs HINTED**, not available vs unavailable.
**Witness:** an exhausted named account → exit 2 naming the account and the obstacle; an available
non-default named route (e.g. an `openai` sol review) → the agent starts ON THAT ROUTE; a bare hint
with one candidate exhausted → the chosen route is reported WITH the substitution stated.

### 1c. This comes EARLY, ahead of the remaining CTL-149 subtasks (DECIDED)

Operator: *"move it forward to get this feature early."* So the handle path is **not** queued behind
CTL-149's T4 and the docs work. The ordering that follows:

1. **CTL-149 T1–T3 are already landed** (registry vocabularies, consumers, tests) — they are the
   selection brain the handle path calls, so this ordering is consistent rather than a reversal.
2. **The handle path becomes the next substantial unit**, and **T4 is reframed**: the launchers no
   longer need a "one declaration consumed by Bash" if Bash is not the launcher any more. **T4
   shrinks** to the wrappers that must KEEP working while the handle path grows; a full Bash rewrite
   can wait for the handle path to make it unnecessary. This is a real saving and it comes from the
   operator's ordering, not from a skip.
3. `AGC-82(b)` (the allowance-aware route supervisor) and `AGC-83` (prepare-only compaction) fold
   INTO the handle path rather than following it: placement is where "the route is exhausted, move or
   refuse" is answered, and a prepare-only mode is what a handle path must offer when the harness has
   to change.

## 2. The two defaults this establishes

- **The harness must be pluggable, independent of provider/account/model** (operator, verbatim):
   *"the harness should be pluggable, independant of provider/account/model used."* So the handle is
   requested by CAPABILITY (role, and optionally a provider/account/model PREFERENCE), and the harness
  is a placement decision, never part of the identity. `codex` is a harness and offers the least
  functionality, so it is the last choice when a route can run elsewhere.
- **On `opendesign`, `deepseek` (eco) is the DEFAULT/preferred model** because it is offered at special
  rates (operator, verbatim): *"on opendesign deepseek (eco) is offered at special rates so deepseek is
  the default/preferred model at this provider."* A default that is chosen for price must be
  DECLARED as such — it is a policy, not an accident of the registry's ordering.

## 3. What this does NOT decide

- **Whether `agctl` CREATES the harness configuration dirs.** The operator's stated direction is that
  agctl should eventually work from a single default harness install and *help set up* the per-provider
  config dirs (pi needs `PI_CODING_AGENT_DIR` per account). That is a capability, not part of this
  decision, and it needs its own ticket. **Current bound, stated so it is not assumed:** agctl today
  ASSUMES a harness exists and is pre-configured with logged-in accounts; it reads `auth_home`/`key_var`
  and reports readiness, and never creates credentials.
- **Reuse-versus-create of a pane.** "start the tmux (or reuses given pane)" is the operator's shape;
  the refusal semantics when a given pane is BUSY are a design detail of the handle path, not settled here.
- **How the handle is represented** (a pid + runs-dir + transport, or an opaque id) — an implementation
  choice.

## 4. Why it matters beyond convenience

`CTL-152` measured that `pi-run-ctl state` reports `status: "done"` for a run that is ALIVE and
unreachable, and `AGC-82` measured that nobody can say which holdings survive a harness restart. **Both
are symptoms of the same absence: no component owns the session.** A tool that hands out a handle is a
tool that can answer "is this still alive, and may I trust the answer" — and the supervisor that
`AGC-82(b)` asks for can only exist once something owns what it supervises.

## Appendix (added 2026-12-25, recovered from the old agctl controller state)

- **Tuple + naming rule provenance:** the earlier 2026-12-05 AGC-6 interview answers — the
  `(harness, provider/account, model, effort)` tuple, adapters for harnesses, `xxx.sample.toml`
  committed / `xxx.toml` gitignored, OpenRouter is a provider, resume with cache read, cold fallback
  explicit — are recorded verbatim in `.controller-state/rollback/OPERATOR-ANSWERS-2026-12-05.md`
  (another role's state file; not a live write target for this decision). `DECISION-account-vocabulary.md`
  carries the 2026-12-18 provider/account/harness vocabulary.
- **`agctl` never creates harness credential dirs**; the future capability that helps set up the
  per-provider config dirs from one default harness install is its own ticket (see §3).
