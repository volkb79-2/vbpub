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

## AGC-19 — cross-harness send/read: MOSTLY SOLVED, one gap left

**MEASURED 2026-12-24, and the plan item was STALE.** The generic half is FIXED: `ctl pane` is a
harness-neutral send/read contract over the tmux pane every harness runs in (`send`, `send-text`,
`read`, `wait-idle`, `exists`), and `ctl steer` routes through it for EVERY harness — its own
comment says *"EVERY harness, because the mechanism is the PANE, not the harness (AGC-19)"*.
Verified live: `ctl pane read %3` returned a running `claude --resume …` command line, so a claude
pane is readable through the same verb as a pi one.

**The remaining gap is narrower than the item claimed:** `ctl send` (queue one peer message into a
pi INBOX) is still pi-only, because the inbox is a pi extension mechanism. That is an ENVELOPE
feature (durable queue + claim + completion record), not the send/read capability itself.

**Why it still matters.** A claude `main` can STEER a pi pane and read it, but cannot send it a
CLAIMABLE message that survives the recipient being busy — so coordination that needs a durable
queue still falls back to the operator relaying text.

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
