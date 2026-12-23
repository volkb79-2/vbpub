# vm-lab: 1 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-12-09 ~16:0x–19:1xZ — host infra, vm-lab ownership, the goal

**Operator (verbatim, on the memory guard):** "no you had it rigt, only PSI guard, plan for paging! remove/dont set
the CLAUDE_CODE_DISABLE_BG_SHELL_PRESSURE_REAP." → Guard stays PSI-only (`full avg60 >= 10`); paging intended; the
reaper env var is NOT to be set.

**Operator (verbatim, on hosts):** "our own host is special as we run prod load, but v1001/r1002 can be used solely
for our dev /test workload" and "our host is off limits for VM work for now, so you have resort to r1002/v1001 as you
see fit to proceed."

**Operator (verbatim, on tiers):** "on the dedicated-dev host `interactive` needs no reserve if only minimal, allow
it to page out … we should have no memorylow, or only like 256M or so. dont hint hogging RAM that should be
productively used." → DONE on r1002: `DEV_INTERACTIVE_MEMORY_{MIN,LOW}=256M`, `HIGH/MAX` unpinned; verified from the
kernel as `MemoryMin/Low=256M, MemoryHigh/Max=infinity`. **v1001 still carries the old 2.5G Low / 4.5G Max pins.**

**Operator (verbatim, on vm-lab ownership):** "given our progress and decisions, is there still separate work i should
give to a vmlab agent (so far nothing has been started). or would it be actually advantageous if you owned vmlab as
well and used more agents to fan out work?" + "is not tackled yet. all yours." → **vbpub-rollback now owns vm-lab as
CONTROLLER** (plan/brief/verify/gate/merge; does not write code).

**Operator (verbatim, on the wave):** "lets define the list of features / backlog you should work through for
rollback and vm-lab. recommend a plan as controller i can make a goal for you. be sure to use our controller
state/decision/self-compaction/successor prompt..." → plan written to
`.controller-state/rollback/PLAN-2026-12-09-feature-wave.md`.

**Operator (verbatim, on the infra doc):** "i think we have a md for agents for infra. this should contain brief
hints on our intent for cow, use of vm-lab. whatever else you noticed you missed. keep it general and brief just as
hints, we dont want per-host details" → `docs/AGENT-INFRA-FACTS.md` §5 added, commit `b87cbb206`, pushed.

