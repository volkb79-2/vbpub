# ciu: 6 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-11-12 (operator interview 2, design review, verbatim)
Provider home: "mdt is just a devcontainer the operator uses. the simple solution would be with a ciu config - ciu would own those hosts then. but we could have several ciu projects all want things run. running happens through run-gate, assay already provides ressource and performance data, correct? so a central scheduler/distribution service (3) would make sense. lets keep auth and so on out of it for it, it would be run on the controller host, accessible only via our socket design based on group memebership. read and write separate. after e.g. r1002/v1001 are installed this service is given control over those hosts."
Overcommit: "factor 1.5 , monitor PSI, what means `runtime shedding`? would freeze a cgroup/container help so its content can be swapped out and other container can proceed with less swapping?"
Controller host as compute host: "Only small lanes".
Tick loop / shedding: "maybe even a little server process in a protected cgroup on each compute/runner host that does the freeze of other load to protect the host from thrashing. might synergize with planned `ctlstat` to give estate state."
-> Opus design agent a9b3ac9bdae97676b revising compute-design-20261112 accordingly (central scheduler service on the controller host with read/write unix sockets by group; per-host guard daemon; freeze+reclaim shedding; 1.5 overcommit; small lanes on controller host).

## 2026-11-12 (operator, late 2, verbatim)
> runs on r1002 cannot be compard with those on v1001. they are different hardware flavor.
> `Preparation phase` should run in parallel to executun phase.
> `tmpfs: the ciu and pwmcp R2 lanes use neither tmpfs nor io_sync = relaxed. Their work trees sit on the container's normal storage.` - why? we did all work with cow and tmpfs so R2 lanes can work efficiently! update our r1002/v1001 so this works if needed.
> `kernel only merges memory that is flagged with prctl(PR_SET_MEMORY_MERGE) or MADV_MERGEABLE. Nothing sets that for container processes by default` that is why ciu does KSM injection by default. this should be extended to run-gate starting containers.
> configuration of KSMd should be revisited so it does not run so often/much. maybe use 5-10% of 1 core.
> shedding: freeze+`memory.reclaim` is what we want then - park one thing that apparenty doesnt fit anymore on this host until something else finished or RAM requirements changed.
-> actions: ksm-default restarted as ksm-default2 (reuse ciu's ksm-optin shim in run-gate containers, opt-out flag); Sonnet host agent a32c1d03753dfa71a (COW/tmpfs/io_sync investigation + A/B on ONE host, ksmd advisor_max_cpu tuning); design revision message to Opus agent a9b3ac9bdae97676b (per-host performance fits, shared/overlapped baseline, freeze+reclaim parking).

## 2026-11-22 (operator takeover instruction, verbatim excerpts)

> "you are to continue work based on the latest summary mentioned below, this is the last summary for this project. get oriented, give me a status and plan update."
>
> "controller and other subcontroller we ran with claude for projects must not be used at this time. claude is unvailable. so you as codex take over work on this project. you are controller. you can offload work to child codex or deepseek routes as you see fit or do things yourself. be sure for codex to work with export CODEX_SQLITE_HOME=\"$HOME/.codex/sqlite-shared\" CODEX_HOME=\"$HOME/.codex2\" context. you keep working in the existing worktree(s) for now or create new ones with ciu worktree, integrate work as you progress. routes via deepseek-volker/deepseek-github2 are available for reviews as needed."
>
> "pick up work in existing worktrees, integerate when complete and merge to main when reviewed and tests pass."
>
> "if you need design review/decisions run a codex sol xhigh, resume it on further questions. interview me"

## 2026-11-26 00:2xZ (operator)
- ciu and run-gate combine in v8 anyway. ciu can already run things on remote hosts and owns its own host access keys: WITHOUT fleetd it may use those to run things there. WITH fleetd, fleetd does the smart scheduling (fit into RAM, use all available/designated CPUs) and the thrash protection, and runs things only on hosts it owns itself.
- agctl/estate boundary (fleetd = the one cross-host channel; hostobs and thrashguard host-local sources fleetd reads): approved.
- assay SPEC/review findings: figure them in; make a plan to fix, redesign or advance. Asked: the state of Rust support.

## 2026-11-26 06:2xZ (operator, fleetd P-fd-05 questions)
- Q2 controller-host RAM for fleetd jobs: max sum probably 3 GB.
- N1 swap: counting swap is bad logic. Goal: the WARM (not hot) working set of jobs sits in RAM; plan that against the target RAM. Example: r1002/v1001 have 8 GB RAM, protect ~0.5-1 GB for host services, so close to 7 GB is plannable for containers. Whatever they use seldom (cold) can be paged by design.
- N2 restricted key to the controller host: operator asked how cross-host communication works (ssh channel to a client vs doing things directly via ssh); locally on the controller ssh should not be necessary. Main to answer.
- N3 queue order: draft + reservation for long-waiting big jobs, but merge-unblocking gates get priority.
- Main ruled (06:1xZ): N5 remove dev wall-clock max_s (no time budgets, 11-25); N4 no new jobs while thrashguard holds anything frozen; Q6 yes (ciu queues through an installed runner, else own admission).

## 2026-12-18T09:40Z — rustdesk controller role bootstrap (operator, session `rustdesk`)

Turn 1 (verbatim):

"for your controller role: i started you on vbpub path because there is where we have controller scripts, agctl and decent agents.md and our own tools come from. i started this session with `CLAUDE_OD_ACCOUNT=volker claude-od`, you should ask claude session `vbpub-agctl` how to deal with our use case that you should now start work on a new project which sources are outside our own repo, but tbd it could just be a controller role which has no corresponding project in vbpub. you need to start by initializing your persistence directory and files/structure. do we already have support from agctl for this, yet? the other session should know and tell you, file things missing our use case as backlog.

`deployment-tree mirror of what runs on the server` - yes its more of a backup. we want to turn this into a generalized project while imprioving it. the main use case is for a consume a simple download to provide a ready to use version. for the exe this works - it is connected to a/our running service. but the msi does not honor the host/key information, also we would like to ship some config settings changed in the client, e.g. allow remote changes toggled on. we also want to make the proejct ready to run behind our `tls-edge` , so not only make it a `ciu` stack. we have precent to adopt/mirror configs from `jitsi-server` and `wp-aio`, including the vendoring of ciu, build/release config for cmru.

rustdesk names the public ed25519 part `key`, which is misleading, we could add a note to our docs about that. we have to live with it.

afaik we cannot retroactively remove the `.exe/msi` from past commits, right? we could only remove all commits completely?

probably you should start with own persistence for our role after you got answers"

DERIVED (binding for this role):
1. Persistence is initialised in vbpub's state root (`RESUME_READ_STATE` defaults to the nearest
   `.controller-state`; the role file is what makes the role real). Governed tree is external
   (`/workspaces/vbpro/rustdesk-downloader`) and stays external — DEC-001.
2. Ask `vbpub-agctl` about support for an externally-governed role; file the gaps as backlog
   (done: AGC-69, AGC-70, CTL-136). Answer received 2026-12-18: the STATE root is already
   decoupled; the governed tree is not modelled; the gate cannot reach an external checkout.
3. Product intent: a download must yield a READY-TO-USE client; the exe path works through the
   client-side filename convention; the MSI does not honour host/key; we want shipped settings
   (e.g. remote config modification on). Deployment: a ciu stack behind `tls-edge`, ciu vendored,
   cmru build/release — mirror `jitsi-server` (ciu root + edge consumer) and `wp-aio` (vendored
   ciu + cmru + bundle).
4. `key` in the RustDesk convention is the PUBLIC ed25519 key: add a docs note, "we have to live
   with it" — DEC-003.
5. History: binaries cannot be retroactively removed from past commits; only a full rewrite
   (`filter-repo` / fresh repo) could. Measured: the 5 artifacts ARE in `origin/main` history
   under the pre-refactor path, and the repo is PRIVATE.

# ---- INTELLIGENT ATTRIBUTION PASS, 2026-12-23 (CTL-163) ----
# These sections were previously TIE/keyword-free and are attributed here BY READING EACH
# SECTION'S DECISIONS, not its keyword count. One section routinely carries more than one
# project's decision, so the same verbatim text may appear in more than one project file.
# Index (tracked, not git-ignored): docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md

# 1 section(s) from the intelligent pass.

## 2026-11-12 (operator interview, verbatim answers)
Q where should R2 campaign supervision live: "`supervision around them is netcup-specific shell` how is that netcup specific? only host installation should be, once the host is up we use ssh or `ciu` to talk to the remote host, correct? also our solution needs to work with any compute host we provide as possible target to run jobs. i tend towwards 1, run-gate would need to understand the gather lanes/candidates performance/ressource needs to distribute to known hosts (with their known capabilities) correctly. a central instance needs to know available host and their ressources and state so allocation can work. run this through opus considering all our existing tool landscape and plans for `ciu` v8."
Q config shape: "possible runner hosts have their own config/capabilities, does not belong in our repo but with the one service/tool providing those hosts/ressources (also like host-wide policy), it is state information. `workers per instance` is not useful for a lane thats a operator/controller decision, only a statement about a efficient upper bound makes sense, how well it can scale? a lane defines its resssource requirement and wall time based on host performance."
Q order: "Finish it, then migrate (Recommended)" (r2-guard job lands first).
Q host backups: "Delete them (Recommended)" -> deleted 2026-11-12: r1002/preserve-20261112, r1002/pre-reinstall-20261112, v1001/export-20261105, v1001/images-20261108, v1001/pre-reinstall-20261108, 7 git bundles (7.5 GB freed); kept ssh_known_hosts, scripts, runbooks, r2-closeouts, r2-handover-*.
