# cmru: 3 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-11-24 ~05:20Z (operator, verbatim, answers to the design-review synthesis)
> how about fleetd and the little agent running on remote hosts?
> should i start sub-controllers to contact you or would you like to manage them as well ( i think we can do opus for them for the next 2 days) .
> [pasted: last summaries of the Codex sessions for assay, cmru, debian-rollback, hostobs, cmru/run-gate P7.0a: saved verbatim in .controller-state/PROGRAM-2026-11-24/CODEX-SUMMARIES-2026-11-24.md]
> `The fix is probably a capped dev container for implementers` yes we *need* efficient environemnts for agents to work!
> tls-edge questions: as recommended, rework as you see fit. coverage gate, make reasonable decision.
> cmru and cli-extended: as recommeded. also consider a cleanup/rewrite of the spec, archiving parts of backlog if that helps? btw, maybe we should move to a dynamic system like a DB which can give us views for active/past things instead of a large file to process? we dont want to reinvent the wheel, are there good little solutions or is it a bad idea to change things?
> controller tooling review: also all as recommended.
> reviews on assay/debian-rollback: so all as recommended. rather time to make things clean now before proceeding.
> all codex session are now idle/stopped, these are there latest summaries, you take over their work/topics as you see fit as well to delegate to sub controllers as you see fit. take recommendations/plan from their summaries only intop consideration, you decide how to proceed.
> your diagnosis sounds valid. make a detailed plan for everything per topic so nothing gets lost on any compactions and you can work off things in parallel. i hope you checked all the worktrees so nothing is left unknown?
> all as recommended.
> you just keep working, i increase the autocompact to 800k. parallize work
-> actions: programme .controller-state/PROGRAM-2026-11-24/PROGRAM.md (+ WORKTREES.md inventory, CODEX-SUMMARIES, per-topic PLAN/PRIME files by Opus planners); fleetd review dispatched; all 17 synthesis questions = defaults; stop-merge list in force.

## 2026-12-05T00:0xZ operator (main pane, one directive; verbatim)
Quoting my own measured finding back and extending it:
"`version_satisfies has no prerelease exclusion — so >=26,<27 admits 27.0.0-alpha…, which under
SemVer sorts below 27.0.0. That's the trap. Standard SemVer upper-bound spelling <27.0.0-0 closes it.`
this trap should be in our cmru consumer docs and adapt other places as needed in our config as well"
-> BINDING: the prerelease trap is documented in `cmru/docs/CONSUMERS.md` (+ one SPEC sentence) and
every upper-bounded OCI `constraint` in our configs adopts the `<X.0.0-0` spelling. Folded into P2
subtask 6. Measured while acting on it: `tls-edge/oci.traefik` was resolving to
`v3.8.0-windowsservercore-ltsc2025` (a Windows image) - see P2-F1 in FINDINGS.

## 2026-12-05T01:3xZ operator (main pane; version-policy spec, verbatim)
Asked whether `>=3.7.0,<3.8.0-0` picks up a stable 3.8 automatically. Answer given: within the
bound yes, across it no (3.8.0 is excluded by BOTH spellings; `-0` only removes prereleases/VARIANT
TAGS of the named bound, NOT versions above it). Operator replied with the policy that should
replace the spelling question:
"lets differentiate our use cases and decide how we can support them. manual pinning, revisiting each
lib/tool version is too tiresome. so we want some automation based on rules. a) as we control them,
own tools the latest (even unreleased version, just what we have local), b) for external things the
default we aim for is 'get latest stable with safety window of 14 days' (this might be traefik, just
get 3.8 when its in our 14 day window, no manual revisiting semver setting). then there are 'major'
things like debian or node which we might want to manually pin to a major version like 'debian 13' or
'node 26'. cmru should report on a new version being available, which are skipped. some products also
offer a 'RC' next to nightlies or 'beta', somehow we have to express what we want to allow/want in
config."
AND, pasted with it: `cmru versions check` currently FAILS on the first bad target and stops
("target 'oci.node-agent' rolling OCI tag '26-slim' is newer than the 14-day age cutoff ...") —
operator: "currently even the version check fails (maybe this should not stop here?)"
-> So FOUR policies must be expressible + one reporting requirement + one robustness change:
   A own tools: latest local, even unreleased   B external: latest STABLE, 14-day window, automatic
   C majors (debian 13, node 26): manual major pin, and REPORT newer versions it skipped
   D allow/deny RC / beta / nightly explicitly in config
   E `versions check` must not stop at the first failing target (report all)

# ---- INTELLIGENT ATTRIBUTION PASS, 2026-12-23 (CTL-163) ----
# These sections were previously TIE/keyword-free and are attributed here BY READING EACH
# SECTION'S DECISIONS, not its keyword count. One section routinely carries more than one
# project's decision, so the same verbatim text may appear in more than one project file.
# Index (tracked, not git-ignored): docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md

# 2 section(s) from the intelligent pass.

## 2026-11-24 ~07:59Z (operator answer via question dialog, cmru KI-141)
-> Equivalent survivors: a survivor justified in the triage ledger counts as dispositioned, operator-confirmed PER SURVIVOR (recommended a). KI-141 can close with the 3 KI-170 equivalents once each is confirmed.
## 2026-11-24 ~08:19Z (operator answers via question dialog)
-> host-setup dev-interactive + dev-buildkitd on dedicated dev hosts: KEEP AS IS (bounded only by dev.slice MemoryHigh; intended); P-plat-19d documents it (not the recommended option).
-> cmru declared preflight (P-core-13 D9): python3 -I -B (recommended).
