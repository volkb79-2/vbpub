# run-gate: 1 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-11-25 23:4xZ (operator)
- assay SPEC: a pure Opus job, NOW. It considers the current implementation AND the big picture / future: what we actually want and what would help more or be cleaner. It documents awkward things as they are, but marks them for possible deprecation or a cleaner future design.
- thrashguard integration: run-gate/assay must be able to work with thrashguard AND without it (absent = works). Asked: does querying thrashguard work, and what are the boundaries between the tools?
- Remote execution: the scheduling decision and config for CPU use is fleetd's, which owns the hosts. Asked: what are the options for running a test lane on a remote host, and what is missing next?
- agctl must report more than freeze state: job progress, host CPU/RAM use, disk free GB, and more. Asked: where is the problem?
- thrashguard §8 Q1 (max_park_s 30 min default, configurable, thaw on expiry, shared policy key with run-gate's PRESSURE_PAUSE_MAX), Q2 (park the whole container scope), Q5 (run-gate host group + fleetd service user = registrant; agctl/fleetd/hostobs readers = reader): as main recommended.

# NOTE: the extractor also produced `run-gate.md`; a HYPHENATED name can never be a role
# (ROLE_NAME_RE = [A-Za-z0-9][A-Za-z0-9._-]*$), so its sections are merged here. There is no
# `.controller-state/run_gate` role on disk today; run_gate is the registered project name.

# ---- INTELLIGENT ATTRIBUTION PASS, 2026-12-23 ----
## 2026-11-12 (operator, late) — verbatim
> `Image rollback: tester-unified:local is back to the old image (pytest 9.1.1) ...` - if this isnt a bug in new pytest, the solution is rather to change the tests than to revert pytest!
> `t3-pwmcp-v1.64.1-r7-r2.b-run-gate-pwmcp-r2-0a2dd64f-... 104.49% ...` - pwmcp often still only uses a single cpu. cant we run multiple instances for remaining candidates? `It stays at three workers, because the memory guard refuses a second instance.` sounds like a real design bug to fix: a) if i start 3 instances with 1 worker should yield (about) the same RAM usage as 1 instance with 3 workers. b) we plan for RAM overcommittment. c) KSM should be in place working.
> `The old program-dir plan.yaml carries a "moved" header and is a stale copy.` - just remove old things, dont keep around clutter.
> deepseek router might be out for the next days, rely on luna and sonnet.
> `I need your OK before purging the program-dir scratch` ok if we have everything valueable in the repo
> i remember you noticed some installation/rollout wasnt possible as you missed a socket or service for cgprofile ( cockpit CGPROFILE gap?) . maybe you need to write down all requirements/dependencies for all tools/ host setup how they interact (mdt docs should mostly have it? maybe it needs a more machine-consumable version?). so you know what you have to change on a host so things work. as you have control over r1002/v1001 think big and change things to achieve the needed setup. rebuild/redeploy new version should fix things easily?

Earlier same day: operator answered the routes question: "both luna and deepseek via opendesign (through codex/opencode) has been restored. resume sessions" (luna was; deepseek still 402 when probed 10:00Z).
## 2026-11-12 (operator interview, verbatim answers)
Q where should R2 campaign supervision live: "`supervision around them is netcup-specific shell` how is that netcup specific? only host installation should be, once the host is up we use ssh or `ciu` to talk to the remote host, correct? also our solution needs to work with any compute host we provide as possible target to run jobs. i tend towwards 1, run-gate would need to understand the gather lanes/candidates performance/ressource needs to distribute to known hosts (with their known capabilities) correctly. a central instance needs to know available host and their ressources and state so allocation can work. run this through opus considering all our existing tool landscape and plans for `ciu` v8."
Q config shape: "possible runner hosts have their own config/capabilities, does not belong in our repo but with the one service/tool providing those hosts/ressources (also like host-wide policy), it is state information. `workers per instance` is not useful for a lane thats a operator/controller decision, only a statement about a efficient upper bound makes sense, how well it can scale? a lane defines its resssource requirement and wall time based on host performance."
Q order: "Finish it, then migrate (Recommended)" (r2-guard job lands first).
Q host backups: "Delete them (Recommended)" -> deleted 2026-11-12: r1002/preserve-20261112, r1002/pre-reinstall-20261112, v1001/export-20261105, v1001/images-20261108, v1001/pre-reinstall-20261108, 7 git bundles (7.5 GB freed); kept ssh_known_hosts, scripts, runbooks, r2-closeouts, r2-handover-*.
## 2026-11-12 (operator turns not yet recorded above, verbatim; readback-6.md also holds every operator turn)
> `design bug in run-r2-campaign.sh` where is the file located? seems like general functionality should be part of our tools and with config this woudl then run? interview me
> `host backups need an operator-approved location.` what do we need host backups for?
> ` host agent sets advisor_max_cpu=10 (the kernel cap, as a percentage of one core) and a longer target scan time. ` that should be configured during `debian-install-v2` as well.   -> di2-ksm-cpu MERGED f3a76d371
> time for a compaction - persists state, update plan.yaml , check again if all our decisions what we discussed are persisted/get acted upon. create a prose extract you can read after compact.   -> readback-6.md (since marker 2715ed98-..., last marker 3e3cc65e-2f9e-4082-a8f7-63b6dc0152ac), plan.yaml RESUME-1/DEC-MATRIX, HANDOFF.md RESUME HERE #6, memory updated.

