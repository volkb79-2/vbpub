# rollback: 17 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-11-14 (later turns, verbatim)
> `A PreCompact hook prints the KEEP prompt` - doesnt the KEEP/DROP prompt need to come from the model before `/compact` is called so it can be used? do we even need this KEEP/DROP prompt steering if we apply readback reading?
> `Pressure ladder.` - adding this info would be no extra tool call, correct? this is important! to determine good boundries we would need to analyze previous sessions, when a semantic boundry was actually reached and compaction could have happened. incentise to reach a semantic boundry and stop at 200k onward seems fine, readback should probably suffice at 10k tokens. if we have several compactions, a later readback should not duplicate any previous readback read!
> `Subagent handoff.` depends, controller decision. if cache is warm, context is still reasonable sized, and having full access to existing session context is really valueble for continueation (e.g. review (n+1) after fixes were applied), a compaction would probably be a bad call.
> `Codex and opencode test.` yes, also include pi. update the config to use both opendesign accounts also for pi.
> `Controller option.` (b) seems good. the alternaive would probably be that the controller session is not run in claude code interactively but ... ? and then we use our own TUI to pass messages between claude session and user? then claude could self-terminate just like a subagent or steered harness?
> `Hook logging.` yes. can you also add/print time and current context size to the claude code output after each written message (if it costs no extra roundtrip!).
> add pi as harness to use, favor it over codex/opencode via opendesign for now, gather some experience with it. as the opendesign route works now again (through github2), use it parallel to luna.
> `research reports that Anthropic subscription use in third-party harnesses is blocked` explain
> `lose Claude Code's native Monitor, subagent UI and permission handling.` isnt there a claude "sdk" version that we could use to run the controller and attach ourself to control it?
> `The statusline ... no context cost` yes that works. i was thinking that when i scroll in claude, i will see at what message/summary what time and context was, currently i dont have that information.
> `At the next compaction I read it and settle` - should i "just" run `/compact` or wait for/use a KEEP prompt you give me?
-> actions: hooks installed (.controller-state/hooks/ctx.py: PostToolUse pressure note, Stop systemMessage scrollback marker, PreCompact probe READ-ORDER-PROBE-7, SessionStart[compact] read order, statusLine) wired in .claude/settings.local.json; ~/.pi/agent/models.json (both accounts); pi finding: `pi -p --mode json` needs stdin </dev/null or it hangs; readback-8.md built (marker 11ba109b-f82e-4bdb-9170-b701aa57d36d); plan CTX-STEER-1 + PI-ROUTE.

## 2026-11-24 (operator, verbatim)
> we can proceed with work. i changed you to opus. i have not started other sub controllers yet. get oriented only now on the changes that have happened and be ready to answer if any of them contact you.
> for the next 8h we have usage to burn with opendesign via the volker account, this should be used heavily with max thinking effort. we should have harness `pi` configured by now as well usable. we moved from `ai.env` to `.env.ai` for the open design credenetials to be used.
> work on debian-rollback continues in parallel in a codex session not under your control. other areas will get back to your control.
> temporary new rule: design/review via opus, changes are directly allowed. impl next 8h via deeepseek volker max, there might be a limit of max parallel sessions,otherwise use sonnet.
-> DRAIN LIFTED. Controller model = Opus 5.5 (autocompact window 800k). Next 8 h: implementation on Open Design volker (deepseek) at max reasoning effort, harnesses codex-impl.sh (CODEX_ROUTE=deepseek-volker) or pi (pi-impl.sh PI_ROUTE=deepseek-pi-volker); credentials from ~/.env.ai (not ai.env); fallback when the parallel-session limit hits: Sonnet subagents. Design and review: Opus. "changes are directly allowed" (interpretation to confirm: the controller may edit directly). debian-rollback: NOT mine (separate Codex session); its handover stays for reference only.

## 2026-11-25 21:xxZ (operator)
- vbpub-rollback is the one active rollback session; the old vbpub-debian-rollback session (pane %4) was ended by main.
- NO TIME BUDGETS that constrain a run: things take as long as they take, as long as they make progress. Watch progress/stalls instead of capping wall time (per-candidate budget_per_candidate, LANE_TIMEOUT and similar caps are not a reason to stop a progressing run). Split R2 into parts that run concurrently across the 3 hosts (v1001, r1002, controller gates slice): about 3x3 single-threaded runs.
- Freeze: thrashguard (TG-1) is the important missing piece; it does not exist yet. mdt-cockpit does not own freeze; it may only offer to deploy thrashguard as a service.
- cmru R2 baseline check refusing a merge HEAD: keep only if there is a sound reason; otherwise it should accept it.
- Load: v1001 uses ~1 core, r1002 ~1-2 (4 cores each, memory PSI 0): place more work in parallel.

## 2026-11-29T06:53Z (operator, given in the rollback pane, relayed by vbpub-rollback; not heard by main)
- M1: unattended installer ISO (btrfs root + rollback + swap + debian-install-v2 from a repo template), tested in VMs, for a new physical KVM host; UEFI only. Plan .controller-state/rollback/PLAN-2026-11-29-install.md. rollback owns vm-lab; GO for step 1.
- TrueNAS: operator asked rollback to ask main for ownership of scripts/truenas. Main: granted to rollback.
- ISOs follow a selectable branch (beta accepted by operator). Main: only installer/rollback candidates go to origin/beta, main pushes, same commit later to main; not yet created.
- Lease (main): r1002, one ISO build or TCG guest at a time, capped; window confirmed before first start.

## 2026-11-29T17:18Z operator (rollback pane, verbatim as relayed by vbpub-rollback; file rollback/reports/handover-to-main-agent-context-20261129.md)
"... afaik we aimed at giving a overall goal with smaller subtasks and a agent can decide how much he can efficicently can do in its own session or should rather write successor prompt for fast orientation/continuation in a fresh session. analyze what happened"
"... dont our controller guidance have the infroamtion for you how to write the prompt with smaller subtasks, instruct a agent to perform self-yield for fresh session-resume? ... you and main controller need to revise notes so that in the future agents work efficiently [...]" / "`93% of its output was reasoning` was it useful? we could also recude the reasoning seeting from max to high for deepseek." / "inform the main controller about the deficiency, `agctl` might also be used? the agent needs to get regular information on its context size." / "hand this over to main"
-> main: interim rule .controller-state/pi-implementer-rule-20261129.md (yield block v3, no turn cap, high thinking, stall-only TERM); platform package for committed guidance, context-size push, default high.

## 2026-11-29T18:1xZ operator (rollback pane, verbatim as relayed by vbpub-rollback; file rollback/reports/handover-to-main-monitoring-20261129.md)
"why do we give a turn cap? isnt the instruction for the review clear and doesnt it take as long as it takes?  if it stop early we dont get a needd result?"
"`controllers no longer monitor agent sessions` that should not be a hard rule, we need to make sure new sessions start off as intended and can start their work. then e.g. check in every 50 tool calls or so? this might need support through extensions / agctl ? we want smart thingsd but as mechanical as possible"
-> binding, replaces the 17:38Z derived "no controller monitoring": start check (~25 calls) + check about every 50 calls, counts only; no turn cap in review briefs, wrapper budget is a runaway guard. Rule items 5 and 7 updated (previous text .v1). Platform owns the mechanical digest and the review report-now signal.

## 2026-11-29T18:3xZ operator (rollback pane, verbatim as relayed by vbpub-rollback)
"`Questions stay narrow` yes but you should encourage to report anything deemed important outside the line of questioning as well. we dont want to lose possibly free advice."
"`A running agent can't be steered` you could start a agent inside a new tux session instead of supplying the prompt non-interactively on console?"
-> every review brief carries rollback/prompts/review-block-beyond-questions.md (rule item 7). Steering: platform 3B, per-run steer file delivered by a pi extension (rollback's recommendation, main agrees; interactive tmux sessions would need completion/report/gauge handling rebuilt).

## 2026-11-29T18:4xZ operator (rollback pane, verbatim as relayed by vbpub-rollback)
"lets go with rpc" (answer to: steer file read by an extension / pi RPC mode / interactive pi in tmux)
-> binding: pi implementers and reviewers move to pi --mode rpc (steer, abort, compact); supersedes the steer-file item. Spec rollback/reports/handover-to-main-pi-rpc-20261129.md. Main's order: CTL-88 merge, then platform items 1+2, then 3B starting with the RPC driver; -p stays as fallback until real packages ran on RPC.

## 2026-11-30T00:44Z operator (rollback pane, verbatim; verified in rollback transcript 172665b9, human turn 00:44:15Z)
"`Their briefs forbid running anything beyond git, grep, cat and sed, so our test run on a remote host is the first time the code executes.` does that make sense? should a implementer be allowed to work also iteratively and run things? developing only theoretically without runnning things seems very error prone. shouldnt we give the implementer access to the VM container it could create on this host or r1002/v1001? afterwards the implenenter should check its own work.
also Drop the per-step reviews.
instead we need a final review for a series, our test requriements stand. lets use sonnet for the final review. apply this and also send to main controller."
-> binding estate-wide: rule items 8-10 (previous text .v3). Replaces main's per-change pi review with one Sonnet review per series; every merged change stays covered by an independent review. Remote hosts only (11-27 no load on this host stands). Tooling for ad-hoc commands -> platform 3B; VM guests by lease from main until a standing way exists.

## 2026-11-30T19:14Z operator (rollback pane, verbatim; verified by main in ~/.claude/history.jsonl, session 172665b9, typed prompt)
"`One behaviour change to check: if the credentials file next to your output ISO holds a fixed root password, a rebuild to the same output path will be refused. Save the password, then move or delete that file, or pick another output path.` no, dont make things complicated. just override and document bahaviour.

single VM operation on this host is ok. it should just run her in of of our deprioritzed slices like `dev-background` or `dev-gates`. proceed"
-> DR B1: no refusal; override and document. -> One VM at a time on the devcontainer host is allowed, in dev-background or dev-gates (narrows the 11-27 "no further load on this host" rule for exactly this). "proceed" covers rollback's pending run (launched 19:15Z).

## 2026-11-30T20:53Z operator (rollback pane, verbatim; verified by main in ~/.claude/history.jsonl, session 172665b9)
"modify the prompt to encourage agents to output status marker in their regular output like \"ready to implement\". also group several commands in a tool to make `One call at a time` more efficient.

`Today's agent also spent about 14 calls in a manual because it may not try the tool itself` why is that? lets change that .

`Rules broken: 14 of 51 runs ran Python in the devcontainer, which their standard rules forbid.` consider revise the rules to better explain how it should do things instead. e.g. explain the briefly the infra available. missing information might be a reason things go wrong. 

dont do (5), rest as you see fit."
-> .controller-state/impl-run-and-selfcheck-block.md is v2 since 20:56Z (infra explained, to-do-X-use-Y table, tool probes allowed with limits, batched calls, STATUS markers); v1 backup rollback/proposals/. Applies to every new implementer brief in all topics. Not wanted: a medium-thinking trial. Repo side -> platform.

## 2026-11-30T23:02Z operator (rollback pane, verbatim; verified by main in ~/.claude/history.jsonl, session 172665b9)
"`Installer image: it may not be built on this host, because your permission here covers a single VM only. I may build it on the test host r1002 under a lease, with throwaway credentials.` explain why we need more than one VM. how to intended process looks like. our concern is only the hot set of RAM needed, otherwise we can allow more than one VM on this host. e.g. a idle VM which can mostly be paged out would be fine."
-> Supersedes the "single VM" reading of 19:14Z: the limit on this host is hot (resident) RAM, not the VM count. Main's derived conditions (23:1xZ, main's reading, operator may override): the ISO build may run here in a capped container; resident cap bounded, memory+swap may be larger so it can page; start/stop PSI conditions unchanged; build and VMs serial until the hot set is measured.

## 2026-12-04T05:5xZ operator (rollback pane %11, four answers to my L2/VM questions; verbatim)
1. cloud-init with NO seed attached: "Exit quietly + console line" — cloud-init records that no datasource was found, exits
   0, and prints one line on the console/serial so a missing stick can be told from a slow boot. Nothing else may run
   without a seed.
2. One CIDATA stick carrying dr-install.conf AND user-data/meta-data, live ISO's cloud-init included: "bootcmd guard in the
   example" — the worked example's user-data starts with a guard that exits unless this is the installed system (the live
   session must never run it); proven by a test.
3. Root's password: "1 but i do not understand ` The example seed still gives you an unloseable copy (e.g. writing the shown
   password to /root/... at first boot) so a lost console scroll does not lock you out.`" — so: the generator stays the
   ONLY producer of root's password; the seed does NOT set it. The (unclear) copy idea is explained in the reply; it is
   optional and not part of the L2 code.
4. VM lease for the L1 geometry run: "Yes, after L2+L4 merge" — no guest before L2 and L4 are merged; one longer VM run
   then covers the geometry, the signed Secure Boot chain and the first boot. (Leases are the operator's call under the
   takeover; this is the grant.)

## 2026-12-04T2x:xxZ operator (rollback pane, three decisions; verbatim)
1. Implementation keeps its SELF-REVIEW step ("keep the self-review step for impl"); REVIEWS move to Codex
   **luna**, effort xhigh or max depending on difficulty, with
   `export CODEX_SQLITE_HOME="$HOME/.codex/sqlite-shared" CODEX_HOME="$HOME/.codex2"`.
   (codex-review.sh already sets CODEX_ROUTE=sol + ~/.codex by default — the controller overrides CODEX_ROUTE=luna and
   leaves CODEX_HOME alone, since codex-impl.sh's luna branch resolves $HOME/.codex2 itself.)
2. The `debian` account: "our install should adhere to the debian cloud image defaults (like we installed v1001/r1002),
   if the cloud init scripts (debian-install-v2) do things otherwise later, that is their decision." → SHIPPED VALUES
   STAY as Debian's own defaults; DR-183 is RESOLVED AS "adhere to Debian's defaults", no `sudo: false` override, and
   any later divergence belongs to v2's own config, not to this image. The earlier "open question" framing in the
   installer comment/README/DR-183 must be reworded to that decision (still no claim about which account the sudo rule
   names until a boot shows it — v1001/r1002 are the reference).
3. (carried forward from the 12-04 interview, re-pasted by the operator so it is not lost) first-boot root password:
   "a new root password is generated and shown on each boot until the first root login ok"; the API-key build option
   "does not apply to us / debian rollback".

## 2026-12-05 (controller record, no operator input) — L2 shipped to main, L4 started
- L2 (cloud-init first boot from one CIDATA NoCloud seed) MERGED to main as `cc4358f19` (`--no-ff`, branch head
  `64875c6e2`), after four review rounds (r4 codex luna = `MERGE`, all five items CLOSED, no defects beyond scope)
  and my own `offline` PASS on the reviewed head. Main's merged subtree verified byte-identical to the branch
  (`git rev-parse HEAD:scripts/debian-rollback` both = `152472155c894233…`). Not pushed (standing rule).
- DR-183 is `parked` under the operator's 2026-12-04 decision (adhere to Debian cloud-image defaults; no `sudo: false`;
  v2 may diverge). The only open fact is which ACCOUNT `/etc/sudoers.d/90-cloud-init-users` names, revived by the
  sequenced guest run. No operator decision outstanding.
- L4 (Secure Boot, signed chain in the INSTALLED system) started 01:40Z on the new main; worktree
  `.worktrees/rollback-l4`, branch `debian-rollback-l4-20261205`, base `cc4358f19`.

## 2026-12-05 17:2xZ — vbpub-rollback: the installer must work with no network; test both cases

Operator, verbatim: "our rollback installer shoudl allow installation also when no DHCP/network is available (the
vanilla debian does also work) or is this a hard requirement of cloud-init? otherwise you can connect the VM to
our internal docker network the devcontainer is part of. optimally both cases are supported and tested."

Derived decisions:
- **The installer must install with NO network.** Measured blocker: it cannot — `debootstrap` pulls the whole
  base from a live mirror (`poc/install-btrfs.sh:41`, `:395`). Filed **DR-194**. This is not a cloud-init question.
- **Both cases must be tested:** a boot with no DHCP server reaching a console, and a boot with a lease working.
- **Preferred harness direction:** connect guests to the devcontainer's Docker network rather than QEMU SLIRP
  user-mode, so DHCP is deterministic and guests can reach the estate. Filed as the harness half of **DR-193**.

## 2026-12-09 19:3xZ — GOAL SET + three plan answers (vbpub-rollback)

Operator turns, verbatim:

> "DR-194 (offline install) defer to tier 2"

> "ZFS acceptance needs a ROOT_PASSWORD channel - you do it. you have all tools you need to interact with
> a VM. use e.g. some state file next to the VM."

> "v1001's interactive pins (MemoryLow=2.5G, MemoryMax=4.5G) still need the same unpin r1002 got. apply it"

> "Goal set: Get the debian-rollback physical-install deliverable ACCEPTED — all three images (btrfs, ZFS,
> combined) install and boot on a real installed disk, with and without a DHCP answer — and close the
> vm-lab guest-host defects that stand between us and proving it. Work from r1002/v1001 only. Every merge
> gated on the exact head and independently reviewed. Stop line: PSI full avg60 ≥ 10."

DECISIONS DERIVED:
1. **THE GOAL IS SET** — PLAN-2026-12-09-feature-wave.md is now authoritative: Tier 0 then the Tier 1
   acceptance matrix (1.1 btrfs+DHCP, 1.2 btrfs+NO-DHCP, 1.3 ZFS with ROOT_PASSWORD, 1.4 combined
   seed→ZFS / seedless→btrfs, 1.5 DR-97). No merge without an exact-head gate AND an independent review.
2. **DR-194 deferred to Tier 2.** Not in this wave. The acceptance matrix proves the deliverable; offline
   install changes the installer's shape.
3. **ZFS ROOT_PASSWORD is MINE to provide**, delivered through a **state file next to the VM** (the
   config medium), not through the repo, not printed. I interact with the VM directly; the operator does
   not hand me a value. It must never be committed, never printed.
4. **v1001 interactive unpin APPLIED.** Real defect was NOT MemoryHigh/Max (those already rendered
   infinity by the dedicated-dev block) — it was `DEV_INTERACTIVE_MEMORY_LOW=2.5G` (a hoarding floor)
   against r1002's 256M, and `DEV_INTERACTIVE_MEMORY_MIN` empty (which `min_of()` defaults to 512M and
   then REFUSED against LOW=256M). Both pinned to 256M like r1002. Verified from the kernel:
   interactive MemoryMin=Low=256M, MemoryHigh=Max=infinity; background MemoryMax=7190765568 kept.
   Backup `/etc/mdt/host-setup.env.pre-interactive-unpin-20261209` on v1001.
   NOTE: v1001's `MemoryMax=4.5G` in my earlier STATE text was WRONG — no such ceiling existed; do not
   repeat it.

# ---- INTELLIGENT ATTRIBUTION PASS, 2026-12-23 (CTL-163) ----
# These sections were previously TIE/keyword-free and are attributed here BY READING EACH
# SECTION'S DECISIONS, not its keyword count. One section routinely carries more than one
# project's decision, so the same verbatim text may appear in more than one project file.
# Index (tracked, not git-ignored): docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md

# 3 section(s) from the intelligent pass.

## 2026-11-30T23:40Z operator (rollback pane, verbatim; verified by main in ~/.claude/history.jsonl, session 172665b9)
"`two python3 calls in the devcontainer` calling python itself isnt bad, we have python for a reason. the problem is running tests and application parts in the devcontainer which belong in containers. using python to help you get thigns done, analyzed, prepared, ... is not wrong. it depends on the use case.

`vm-lab sets the swap limit equal to the memory limit, so the container can't swap` - cant a VM be swapped out by the native OS just like any other process? explain how a VM differs. consider we want to run several VMs overcommitting on the existing RAM."
-> Python in the devcontainer is not a breach by itself. The ban is on tests and application/project code that belong in containers; helper, analysis and preparation Python is fine. Supersedes "No python3 in the devcontainer" in briefs. Block v2 wording and the platform command guard -> platform. VM overcommit question: rollback answers; no new main grant.
## 2026-12-04T04:2xZ operator (rollback pane, verbatim; main controller unavailable, rollback TAKES OVER independently)
"main controller is not available. you take over independant of main, responsible to advance debian rollback.

next goal is creat the image for physical installation , with secure boot support and support to have `debian-install-v2` run - where do we need to add support to create our desired swap partiions at the end of the disk?

get oriented and interview me."
-> Interview answers (recorded whole in rollback/PLAN-2026-12-04-layout.md §0, questions verbatim in the pane log):
  1. minimal root: "how about our installer creates a minimal root partition e.g. 10GB (just like the debian cloud image we install on our netcup VMs), then there is lots of remaining space on the disk. the later running `debian-install-v2` could then follow the existing path ext4 partition (create new partitions in the end, grow the root partiion), but all depending on the configuration given to `debian-install-v2`"
  2. root size from dr-install.conf ROOT_GIB, default 10.
  3. swap partitions created by debian-install-v2 "if config say so just like in previous ext4 scenario".
  4. first-boot v2 failure: leave the minimal root and report; a later rerun resumes.
  5. Secure Boot: signed chain (shim + signed grub) in the INSTALLED system; OVMF SB vars in vm-lab.
  6. one CIDATA stick carries dr-install.conf and cloud-init's seed.
  7. the image is agnostic of v2: "dr-install images should be agnostic of `debian-install-v2`, instead just allow running a cloud init custom script, just like we do on netcup installations where we afterwards start `debian-install-v2`" - the first-boot script comes from the stick's cloud-init seed.
  8. layout track FS-agnostic, ZFS root joins on the same track via a separate installer image; interactive btrfs-vs-zfs image is a future flavour.
  9. benchmark (WP-10 P3 on btrfs) deferred to a later package.
-> Also: first-boot password behaviour ("a new root password is generated and shown on each boot until the first root login") = ok; the API-key build option does not apply to debian rollback.
## 2026-12-09 05:1xZ — operator, verbatim (mid-turn, during the boot investigation)

"maybe you can do the VM work on our hosts v1001/r1002? there are more ressources. otherwise do not be afraid to
run into swapping, paging is intended"

Derived decisions:
- **Guest work may move to v1001/r1002**, or stay local; host choice is the controller's, not a blocking question.
- **Paging is ACCEPTED.** The local start guard's `MemAvailable >= 3.5 GiB` floor is not a refusal against this
  instruction: `bin/start-guest.sh` now honours `DR_ALLOW_PAGING=1` (keeps only the PSI stop line). Used on both
  2026-12-09 boots.
- **Measured, for the record:** v1001 and r1002 each have 4 cores and ~6 GB available and **no KVM** (`/dev/kvm`
  absent, 0 `vmx`/`svm` flags) and no `vm-lab-qemu` image, so a guest there is TCG with more RAM, not faster.
  The 05:20Z local boot ran at near realtime, so local RAM was NOT the constraint this time.
