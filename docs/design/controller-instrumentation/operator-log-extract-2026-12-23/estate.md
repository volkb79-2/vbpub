

# ---- INTELLIGENT ATTRIBUTION PASS, 2026-12-23 (CTL-163) ----
# These sections were previously TIE/keyword-free and are attributed here BY READING EACH
# SECTION'S DECISIONS, not its keyword count. One section routinely carries more than one
# project's decision, so the same verbatim text may appear in more than one project file.
# Index (tracked, not git-ignored): docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md

# 6 section(s) from the intelligent pass.

## 2026-11-18 (real clock ~12:15Z) KI-79 / release rule answer (verbatim, answer to the AskUserQuestion "KI-79 widen")
Operator: "change/remove  rule. like we agreed for any release: need R1,R3 (full branch coverage and canary) and review for no hollow tests and no issues, then release. R2 runs asyncs."
Meaning applied by the controller: the per-minor KI-79 allowlist (POSTPONEMENT_RELEASE_VERSIONS) is removed/replaced by a standing rule: every release requires R0/R1 (full branch coverage), R3 (canary) and an independent review for hollow tests/issues; R2 (mutation) runs asynchronously after the release on the latest release. No operator decision per minor any more. (KI-159 = this change.)
## 2026-11-22 (interview answers, verbatim)

> "DeepSeek for reviews; Codex Sol xhigh for design decisions, harder impl to deepseek as well. then review via our sol session."
>
> "Yes, after review and gates pass"
>
> "there is no other controller, only you and me. detailed summaries at milestones."

-> Interpretation: Codex is the sole controller. Use DeepSeek for routine reviews; use one resumable Codex Sol xhigh session for design decisions and reviews of harder DeepSeek implementations. Merge after an independent review and all declared gates pass. Send detailed updates at milestones. Programmatic Codex invocations use CODEX_SQLITE_HOME=\"$HOME/.codex/sqlite-shared\" and CODEX_HOME=\"$HOME/.codex2\".
## 2026-11-24 ~07:20Z (operator, verbatim)
> Still open for you: should the OpenAI routes' trailers drop "Codex"? yes, just write the model, same for claude/you.
> FYI controllers platform/assay/rollback are also close to 500k, might be time for your sucessor routine - let them reach a good boundry
> so now we have only untested the self-resume (`/clear` + send new successor prompt) that you would apply to yourself. but you could instruct a separate tmux/claude session to try this on itself, i have prepared a empty session `self-resume-test` you can talk to
-> TRAILER: model only on every route (OpenAI: e.g. `Co-Authored-By: GPT-6 Luna <noreply@openai.com>`; Claude: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`); T1 routes.toml carries it. Successor routine for platform/assay/rollback at their next clean boundary. Self-resume test delegated to session self-resume-test.
## 2026-11-29T07:22Z (operator, to main, verbatim)
"try sonnet first after deepseek before you resort to opus."
-> ladder: pi DeepSeek github2 -> Sonnet -> Opus (Opus very seldom). Main reading: a step above DeepSeek is per case, sub-controller asks main first.
## 2026-11-30T23:40Z operator (rollback pane, verbatim; verified by main in ~/.claude/history.jsonl, session 172665b9)
"`two python3 calls in the devcontainer` calling python itself isnt bad, we have python for a reason. the problem is running tests and application parts in the devcontainer which belong in containers. using python to help you get thigns done, analyzed, prepared, ... is not wrong. it depends on the use case.

`vm-lab sets the swap limit equal to the memory limit, so the container can't swap` - cant a VM be swapped out by the native OS just like any other process? explain how a VM differs. consider we want to run several VMs overcommitting on the existing RAM."
-> Python in the devcontainer is not a breach by itself. The ban is on tests and application/project code that belong in containers; helper, analysis and preparation Python is fine. Supersedes "No python3 in the devcontainer" in briefs. Block v2 wording and the platform command guard -> platform. VM overcommit question: rollback answers; no new main grant.
## 2026-12-09 19:5xZ — CORRECTION: reviewer routes (operator pushed back, he was right)

Operator turn, verbatim:
> "first impl does self-review. `all automated reviewer routes are dead again` no, openai github2 has credits.
> use it via pi should work. otherwise use pi opendesign volker."

DECISION DERIVED — **my "all automated reviewer routes are dead" claim was WRONG for github2.**
Root cause of my error: I probed readiness with `HOME=~/.pi-codex-<acct> pi auth check`, but pi selects the
profile with **`PI_CODING_AGENT_DIR`**, not `HOME`. A `HOME=` probe reports `credentials_not_configured` and
looks exactly like a dead route. Measured correctly at 19:5xZ:
  `PI_CODING_AGENT_DIR=~/.pi-codex-github2 pi auth check --provider openai-codex --json` -> **ready, oauth**
  `PI_CODING_AGENT_DIR=~/.pi-codex-volker  …`                                            -> invalid, invalid_state
  `CODEX_ROUTE=sol`                                                                     -> 401 token_expired
**Therefore: use `PI_ROUTE=openai-codex-github2` for reviews.** volker needs an interactive re-login; `sol` needs
`codex login`. Memory `reviewer-routes-all-expired-2026-12-09.md` CORRECTED in place.

SECOND ERROR, mine, fixed: I first launched this review with **`pi-impl.sh`** (it printed
"run mode implementer (default)"), which has a WRITABLE toolset and could have moved the head under review.
Stopped it (my own launch, wrapper pid 453782) after confirming the worktree was still clean at `0f5287e7c`;
relaunched with **`pi-review.sh --account github2`**, which says "run mode review (caller)" and enforces the
read-only tool set (`--tools read,grep,find,ls`, no shell, no writer). **Reviews must always go through
`pi-review.sh`, never `pi-impl.sh`.**
