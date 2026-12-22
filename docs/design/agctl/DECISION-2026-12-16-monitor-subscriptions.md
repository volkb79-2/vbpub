# DECISION — monitors become a subscription of the SESSION, and agctl supplies them batched

**Date:** 2026-12-16 · **Status:** binding · **Operator wording:** *"session should always be
started steerable … so you can accept and it continues. if possible `agctl` would notice via its
event / monitor system inform you as controller at some time so you can take a look … the idea was
agctl watches for events for a agents for a while and injects/supplies them batched to the agent for
more efficiency. so e.g. a gate/job termination or a blocked harness needing manual accept would
become such an event that reaches the controller eventually - delayed for tool call efficiency …
not 'interrupted' - gather and inform with whatever has accumulated. e.g. start bucket time from
first event, wait x minutes (configurable), then report all to requesting/subscribed agents. this
would replace or supplement the default harness monitors capability."*

## 1. What already exists (do not rebuild it)

Three pieces exist and are unused together; the missing part is the JOIN, not the mechanism.

| piece | where | state |
|---|---|---|
| **The estate aggregation + injectable header** | `agctl/src/agctl/estate.py::render_header` (:673), built to the `DESIGN.md` §8 1d spec (:170) | **IMPLEMENTED.** Deterministic by construction (fixed order, bucketed ages/context, no moving timestamp) so *"an unchanged estate prints byte-identical text, which is what lets the hook emit it only when the digest changes"*, cap 4 KB, every line bounded where it is composed |
| **The delivery path the notes already use** | `scripts/controller/hooks/ctx-hooks.py` (PostToolUse) | **PROVEN.** Context-pressure notes reach the model this way today with no polling. **It has ZERO references to the estate header** — this is the join that is missing |
| **A persistent monitored run registry** | `agctl/src/agctl/jobs.py`, `agctl job register/subscribe --follow --wait --after --on-complete` | **IMPLEMENTED.** Owned records, terminal states, a monitor that "survives the session" (`jobs.py:126`), and an ABSENT monitor is a loud error (`jobs.py:245`) |

`DESIGN.md:24` also records the gap this closes: *"monitors are not readable by agctl, so the header
prints `monitors: see prose`".* Today a controller's watches live only in prose, so they die with the
context window.

## 2. The decision

**Monitors become a property of the SESSION, published to the estate registry, and delivered as a
BATCHED DIGEST on the existing hook path.** Not a per-monitor process; not a polling verb; not an
interrupt.

1. **Subscribe, don't spawn.** A session declares what it cares about ONCE (`agctl watch add
   gate|run|lease …`), recorded against its session id in the shared registry. The session's own
   lifecycle is the monitor's lifetime: a successor re-subscribes (the handover names it), and a run
   left unwatched is a fact the estate can REPORT rather than a process that leaks.
2. **Collect in agctl; deliver in the hook.** `agctl` computes the estate view (it already does);
   the PostToolUse hook emits it. The hook must stay CHEAP — this is the hard constraint, because it
   runs on every tool call. The collector already gives the mechanism: the header is byte-identical
   while nothing changes, so delivery is `render → digest → emit only on change`, bounded at 4 KB.
3. **Batch by TIME, not per event.** One event starts a bucket; the bucket is flushed after a
   configurable quiet period (`CTX_ESTATE_BATCH_SECONDS`, default a few minutes) OR at the next tool
   call if the bucket's age exceeds it. **Never mid-turn, never as an interrupt**: the controller
   reads a digest when it is already doing something else. This is the operator's *"not interrupted —
   gather and inform with whatever has accumulated"*, and it replaces the harness's per-event
   monitor chatter for this class of event.
4. **The four triggers the operator named** (all four, as one class — "needs a look"):
   - a gate verdict that is not PASS, **including `BUDGET_EXCEEDED`**, and it must say whether the
     lane died mid-progress (0 SURVIVED / 0 FAIL ⇒ UNPROVEN, AGC-51) or failed on evidence;
   - a run that ENDED and nobody acted on it (`SUCCESS`/`UNCOMMITTED`/`YIELD`/`NO-REPORT`/`BLOCKED`)
     — this is what would have surfaced AGC-44c's 13 staged files instead of a successor
     re-dispatching from scratch;
   - a run STALLED or a tool HUNG past its threshold (`job-status.sh` already computes both);
   - a launch that is UNSTEERABLE (`.transport` = print, AGC-50) **or a tool call blocked by a
     permission/safety check** — the failure mode that killed this session's turn.
5. **A blocked call is an EVENT, recorded by the hook itself.** The PreToolUse hook sees the denied
   call; it records one line (tool, a bounded reason, no arguments — never content) and the collector
   reports it in the next digest. It cannot auto-accept; the operator asked for "notice so I can
   take a look", and a notice is what it gets. **No mechanism may auto-approve a denied call.**

## 3. Why this shape and not the alternatives

- **Not a detached watcher per session** (the shape I first reached for): it needs a delivery path
  anyway, adds a process per session, and I measured the cost of re-emitting on a fixed poll — my
  own repeating monitor reported the same FAIL every 60 s, which is noise, not signal.
- **Not a `watch` verb the controller runs**: that is polling, and a busy controller forgets — it
  fails exactly when it matters.
- **Not per-event delivery**: the operator's point is efficiency. A gate that finishes, a branch
  merged, and a lease freed in the same minute are ONE digest, not three notices.
- **Not a new transport**: the existing hook already injects bounded text on change; the missing
  piece was that nothing COMPUTED the estate for it.

## 4. What this explicitly does NOT do

- It does not auto-accept a blocked call, auto-merge a passing gate, or auto-commit an UNCOMMITTED
  run. It informs; the controller acts. *"so you can accept and it continues"* is about the
  CONTROLLER being able to act, not about agctl acting.
- It does not replace a gate's own verdict contract: `result.json`'s `verdict` stays the evidence
  (AGC-40); the digest is a pointer to it.
- It does not depend on a host: the run registry is per devcontainer, and remote state comes only
  through gate records (DESIGN 1f). A remote gate that never lands is a STALLED trigger, not an
  invented fact.

## 5. Consequences (binding)

- **A controller may rely on being told.** Today a controller must poll; after this, silence means
  "nothing changed", which is a stronger and more useful claim. **Silence must therefore be
  EARNED**: the digest must state when the collector itself failed or could not read an input, or
  "nothing changed" becomes indistinguishable from "the watcher is dead" — the exact ambiguity this
  decision exists to remove.
- **The hook's cost budget is the design constraint.** A digest that costs one `agctl estate` call
  per tool call would tax every turn. The digest path must use a cached collector result and a
  time-sliced refresh, and its cost is MEASURED before it ships, not asserted.
- **`DESIGN.md:24`'s `monitors: see prose` becomes a real line**: the estate header gains a
  MONITORS section from the registry, so a successor reads its predecessor's watches instead of
  inheriting an empty slate.

## 6. Sequencing

Follows AGC-43, which makes a PLAN readable: the digest is the same kind of mechanism (one derivation,
many readers), and building the plan reader first gives the collector its plan source.

1. `agctl watch add|list|remove` — the subscription record (session id, kind, selector, batch seconds).
2. `agctl estate --digest` — the collector: rows → the SAME `render_header` text plus the digest, no
   new format.
3. The hook reads the digest, compares with its state-dir copy, emits on change, bounded, with a
   measured per-call cost.
4. The four triggers as rows in the digest, each naming the evidence file to open.
5. The blocked-call recorder in PreToolUse, content-free, bounded.

Each step has its own witness: an unchanged estate emits NOTHING; a changed one emits ONE bounded
block; a collector failure emits a FAILED line, never silence.
