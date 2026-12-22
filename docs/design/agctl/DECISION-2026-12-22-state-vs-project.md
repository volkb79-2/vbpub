# DECISION 2026-12-22 — controller state is the CONVERSATION; the project's docs are the PROJECT

Status: **ACCEPTED by the operator 2026-12-22** (verbatim below). Binding on every controller, at
every boundary. Extends `DECISION-decisions-vs-state-20261214.md`: that one says decisions outlive
state; this one says a decision is not recorded until it is in the REPO.

## The operator's words

> "be sure to not only write our dicussion results to controller state, this should probably go to
> projects cannonical docs. - controller state is only our conversation, we did make decisions that
> belong in the project . and this distinction and instruction should become part of the controller
> instruction/template/steering"

## The distinction

| | `.controller-state/` | the project's canonical docs |
|---|---|---|
| **is** | OUR CONVERSATION — STATE, DECISIONS, HANDOFF, operator-decisions, plan.yaml | THE PROJECT — `docs/design/<project>/DECISION-*.md`, `CHANGES.md`, backlog, `AGENTS.md`, `README`, `docs/` |
| **audience** | the NEXT CONTROLLER of this role | any maintainer, reviewer or successor, forever |
| **lifespan** | git-ignored; a `git clean` or a lost volume removes it | versioned with the code it governs |
| **holds** | what this session did, where it got to, and the routing table that keeps it consistent | what the product IS, how it works, what a future maintainer must honour |

**The difference is AUDIENCE, not durability.** It is tempting to file the distinction under "state
rotates, decisions do not" — but `DECISIONS.md` is *itself* under `.controller-state/` and is
git-ignored. A rule that lives only there is durable right up until the volume is lost, and it is
invisible to the repo the whole time.

## The test to apply

> **Would a maintainer who never met this controller need this?**

- **Yes** → it is project material, and it is **NOT DONE until it is committed**. Publish it first
  (decision record, backlog entry, `CHANGES.md`, or the doc that binds the behaviour), then let state
  quote the path and the commit sha.
- **No** — it is only "what this session did and where it got to" → it is state, and it belongs in
  `.controller-state/`.

## Why it keeps being missed, and the failure it causes

`DECISIONS.md` feels like the safest place in the system: it does not rotate, it is read by every
successor, and the skill's own procedure tells a controller to put binding rules there. So a
controller finishes a productive conversation, writes the decision into `DECISIONS.md`, and believes
it is recorded. It is not. Measured instances in one day (2026-12-22):

- a product decision (placement as a handle path; the refusal rule; price-based model defaults) existed
  ONLY in controller state until the operator said this. It was a decision that changed what `agctl`
  *is*, and no one outside this session could read it.
- a run-mechanics finding (`do_wait`, `SID == PID`) sat in state as "notes"; it was only when it was
  moved into the owning tool's backlog that it became a fact someone else could act on.
- a defect (the `--move` pointer stub) was visible in one role's own STATE.md for weeks-style
  accumulation without ever being filed, because the symptom looked like the controller's own tidiness
  problem rather than a defect in the verb.

**The common shape:** the controller can SEE the thing, so it feels recorded. Everyone else cannot see
`.controller-state/`, so it is not.

## How to practise it

1. **Publish at the moment of decision, not at the boundary.** A boundary is when memory is thin and
   compaction is near; publishing then is when the copy is most likely to be rushed or dropped.
2. **One canonical home per fact**, chosen by who owns it: the tool's own backlog for a defect in that
   tool, `docs/design/<project>/` for a decision about the product, `AGENTS.md`/`docs/` for a rule
   that binds code. Never a second copy "for safety" — a duplicate drifts and readers cannot tell
   which is authoritative.
3. **State references, never restates.** A STATE section may summarise a decision and MUST carry the
   path; it must never be the only copy. If a successor can find it nowhere in the repo, the handover
   has lost it.
4. **The boundary check is mechanical, not memory:** before writing a handover, list the decisions it
   claims and confirm each has a repo path. A claim without one is a decision not yet made, only had.
