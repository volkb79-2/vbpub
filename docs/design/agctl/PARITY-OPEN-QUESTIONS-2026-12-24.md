# Parity open questions (agctl) — 2026-12-24

Two `agctl` plan items are PARITY gaps rather than ordinary work, and each needs a design ruling
before it can be implemented. Recorded here — in the project's canonical docs, not only controller
state — because they change what the product IS: the operator's goal makes harness parity a
first-class requirement, and these are the two places the estate still violates it.

## AGC-36 — `PI_CTL_NAME` and its family are misnamed for a cross-harness contract

**The defect.** The controller contract is shared: `CTL_STATE_ROOT`, `CTL_SESSION_DIR`,
`CTL_EXTRACT_BIN` and friends are read by BOTH harnesses. But a dozen variables are prefixed
`PI_CTL_*`, which reads as "pi's namespace" while naming something claude also honours.

**Why it matters now.** The goal says the rules a role runs under come from ONE content source and
that no code path may depend on which harness ran the previous session. A variable NAME that says
"pi" invites exactly the per-harness divergence the goal forbids — a future claude-only feature
would reasonably grow a `CC_CTL_*` twin, and the two would drift.

**Recommendation (needs the operator).** One `<HARNESS>_CTL_*` family per harness for
genuinely harness-specific knobs, plus a shared `CTL_*` core for the contract both execute.
Explicitly NOT a blanket rename of pi's names to neutral ones: every existing launch line, every
`/proc/<pid>/environ` check and every recorded profile names them, so a blanket rename breaks
working launches to fix a naming complaint. The rename should ride with a compatibility alias
(each `PI_CTL_X` honoured while a `CTL_X` twin exists), and be done per-variable, not in one sweep.

## AGC-19 — cross-harness send/read is pi-only

**The defect.** A pi controller can message a peer (and be messaged) through the `ctl` send/read
path. A claude controller cannot. So "which controller can coordinate" is decided by the harness,
which is the asymmetry the operator's goal explicitly forbids: *"it should not matter if i resume a
controller with pi or claude"*.

**Why it is the more substantive of the two.** Naming (AGC-36) is cosmetic until someone adds a
twin; AGC-19 is a FUNCTIONAL divergence today. Its practical cost: a claude `main` cannot hand a
unit to a pi role through the recorded path, and a pi role cannot report back to a claude peer, so
cross-harness coordination falls back to the operator relaying text.

**Recommendation (needs the operator).** Make send/read a property of the SESSION, not of the
harness: one inbound queue + one outbound record per session id, addressed the same way whichever
executor owns the pane. Delivery is then a harness capability (how the text reaches the pane: tmux
send-keys is available to both; pi's extension bridge is pi-only), and the RECORD of intent, claim
and completion is harness-neutral. That keeps the "one contract" shape and degrades honestly: a
harness with no bridge can still queue, and the reader shows what is pending.

## Status

Both are `planned` in `.controller-state/agctl/plan.yaml`; neither is implemented. No suite has
gated either, and nothing here was decided unilaterally — each carries the reasoning and the
alternative it was chosen over, so the operator can reverse it with a single sentence.
