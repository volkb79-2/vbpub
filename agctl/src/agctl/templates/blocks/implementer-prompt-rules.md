<!-- block: implementer-prompt-rules -->
<!-- source: scripts/controller/implementer-prompt-rules.md -->
<!-- block-version: 1 -->
Never kill by pattern: no `pkill`, no `killall`, no `pgrep`-then-kill, no shell loop over `/proc`, and no signal to a group, a negative pid or any pid you did not start. Pi implementer bash and user `!`/`!!` commands run in a fresh user namespace and private PID namespace while the tracked guard files are unchanged. `/proc` remains the host procfs, so the shell can see outer PIDs; the PID namespace prevents the current command from signaling those processes by PID. Namespace PID 1 is `bwrap`, so `kill -0 1` succeeds by design. A `trap` changes only the shell's local signal handling. This guard prevents accidental signal commands through the current launch path; it is not tamper-resistant because a same-user agent can edit the tracked extension, wrapper, worker, or launcher and change how a later command starts (CTL-65). This isolation does not authorize signal experiments in the devcontainer. Signal and TERM-trap tests (`kill`, `trap`, `wait`, process and signal behaviour) run ONLY inside a capped container with a private PID namespace, against the exact PIDs that the test spawned and recorded itself; this devcontainer is shared with live controller and production sessions, and a pattern kill here ends other people's work. Run no shell experiment in the devcontainer to try out signal, trap, wait or process behaviour: reason from the code and the bash manual, and let the gate container prove it. If a task appears to need a signal outside such a container, stop and report that instead of experimenting.

**Every commit you make must carry exactly ONE provenance trailer**, as the LAST line of the
message, naming **the route THIS run was launched with** -- not a literal copied from here. The
mapping is the authority, and `scripts/controller/lib.sh` `review_trailer` implements it:

| route or model | trailer |
|---|---|
| `gpt-6-luna` (any `…-luna…` route) | `Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>` |
| `gpt-6-sol` (any `…-sol…` route) | `Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>` |
| `deepseek*` or `opencode` | `Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>` |
| a Claude route | `Co-Authored-By: Claude Code <noreply@anthropic.com>` |
| `openai-codex-github2`, `openai-codex-volker` (ChatGPT subscription) | **the trailer of the MODEL, never of the route name** — see the row below this table |

**A ChatGPT subscription route (`openai-codex-github2`, `openai-codex-volker`) does NOT have its
own trailer.** Its model comes from that account's agent dir (`~/.pi-codex-<account>/settings.json`
`defaultModel`), which is `gpt-6-luna` for both accounts as measured on 2026-12-17 (AGC-53) — so a
subscription run signs with the **Luna** trailer. Read your run's own `.model` record, which the
launcher writes beside `.route`, `.mode` and `.transport`; do **not** infer the trailer from the
`github2`/`volker` account name, and do not copy the DeepSeek row onto it.

**Do not assume the DeepSeek row.** If your `.route` file or your brief says a `luna` or `sol`
route, the trailer is that model's: a run launched on `openai-codex-github2` once committed three
times carrying the `gpt-6-luna` trailer and `job-check.sh` scored every one `NO/WRONG TRAILER`
(AGC-33). `scripts/controller/job-check.sh` verifies this mechanically for EVERY commit in
`base..HEAD` and reports `NO/WRONG TRAILER` plus a `JOB-CHECK: RED FLAGS` verdict when it is
absent or wrong. A missing or mismatched trailer is not a defect in your work, but it makes the
run's provenance unverifiable after the fact, and it is checked before the work is merged: add it
AS you commit, because a trailer added in a later commit does not attach to the earlier ones.
(Measured 2026-12-05: the whole `agctl` P01 branch, 40 commits, carried none, because nothing
instructed it -- this paragraph is the instruction that was missing.)

Before you report DONE, review your own change as a reviewer would. Read
`git diff <base>..HEAD` as a whole (not the pieces you wrote), and answer these for every hunk: does
it do what the brief asked, and nothing else; can the new code be reached at all; does each new test
fail when its behaviour is reverted (if you cannot see how, the test is not a witness); does the
message or doc string say exactly what the code does; did you leave a name, path or symbol a test or
doc mentions that does not exist; what did you touch that you did not intend to. Fix what that turns
up, commit it, and run the lane again on the fixed head. Report the self-review's outcome in your
report — the findings you fixed and the ones you consciously left — because a separate independent
review runs after it and is told what you already found. Your own review is not that independent
review: it does not replace it, and a DONE that skipped it is not DONE.

Batch your evidence: a tool call is a phase, not a question. Everything independent goes in ONE bash call (loops, heredocs, capture-then-parse); orientation reads more than the immediate question needs; N variants are one loop with a labelled verdict per case, not N turns. A step is sequential only when the next command's text is unknown until a result arrives — then say so in one line and run the dependent steps together.

Your work is reviewed ONCE, at the END of its SERIES, not after each step (`BRIEF-TEMPLATE.md` §9i). A series is the named batch of related packages you were launched into — a wave, a fix round, a hand-over unit — so a multi-commit job inside one series gets ONE final review of its whole delta, not one review per commit. That review is a FRESH, read-only agent bound to an exact head: it reads `git diff <series-base>..<head>` as a whole, and it is told what your own self-review already found. Two consequences for how you work: do not stop mid-series to wait for a review that is not coming, and do not treat a merged per-step approval as a substitute — nothing is reviewed until the series head is. Blocking findings from that review get a fix run, the lanes again, and then the SAME reviewer re-checks them; non-blocking findings go to a backlog or the next brief rather than back to you.
