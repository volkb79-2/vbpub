# CIU — known issues, TODO, and backlog

This is CIU's temporary canonical product issue tracker. Consumer projects keep
only pointers to issues filed here. Once nyxloom's per-entry backlog schema is
available, these open entries move to that format and
`nyxloom-trove/backlog.md` becomes canonical.

Normative behavior belongs in [`docs/SPEC.md`](docs/SPEC.md). A FIXED issue
means code, behavioral tests, SPEC, and user documentation landed together. A
WITHDRAWN issue means the claimed product behavior was removed or never
adopted after its premise was disproved; it must not remain described as a
shipped capability.

Last updated: 2026-12-18 — **CIU-256 FILED: a RELEASED defect in ciu 7.30.0.** CIU-249 carve (c-ii)
passes the CIU **config model** where the **Compose** service set belongs, so the mode-transition
sweep's selection is always empty and it removes every container of the project — including the ones
`docker compose up` created and waited healthy. A `--mode` run therefore never writes its receipt and
its caller waits out the full timeout. Filed from a real acceptance run of the published
`wp-aio-v0.1.1` bundle (see the CIU-256 section for the log, the cause and the fix direction).

2026-12-18 — **PKG-18 FIXED CIU-245 (docs) and CIU-213 (test hygiene), and re-verified the CIU-217
index row.** CIU-245: `docs/CIU.md` no longer teaches `expose_env` as a container-env escape hatch and
its example now interpolates `${LEGACY_PASS}` (see the entry). CIU-213: the last two non-delegating
`os.*` fake-patches are scoped and delegate, with mutation-proven witnesses. CIU-217: the index row
(`FIXED 2026-11-18 (7b9bbd337)`, corrected at `b40017209`) and the body agree with the tree (a passing
oracle, no xfail marker) — verified, no change. Also folded in: the `cli-extended>=0.8.1` floor claim
in `assay.toml`, `docs/SPEC.md` and the CIU-215 runbook (three stale literals of the same defect class
as the `ciu-gate` oracle corrected in the same package).

2026-12-18 — **CIU-256 FIXED IN THIS BRANCH (PKG-13, `685eb85b0`)**: the transition's selection is derived
from the Compose documents the run hands to compose (base render plus every mode overlay, one parse shared
with the S16.9 ownership labels), and an indeterminate or empty selection refuses instead of removing
everything; the real-model-shape fixture and the honest-ordering witnesses land with it. A real `--mode`
integration run to its receipt is still the acceptance this ticket asked for.

2026-12-17 — **CIU-249 carve (b)/(c) FIXED IN THIS BRANCH (PKG-8)** (mode
memory, the repeat refusal and the transition's residue ownership ship together; SPEC S7.12,
`docs/CONSUMERS.md` §29 and `docs/DESIGN-GUIDE.md` carry the rule, the four-flow table and the
reasoning). 2026-12-16 — **CIU-250 and CIU-251 FIXED IN THIS BRANCH (PKG-1)** (filed earlier the
same day from operator reports against `voice-screen-share/jitsi-server`): `ciu status` now seeds
from the root's own `ciu.env` through the same seam `resolve`/`exec` use, and its remedy no longer
tells you to regenerate a file that already has every value; a bare `ciu up` in a
`standalone_root` root whose stack is AT the root (no `[deploy.phases]`, no `[deploy.profiles]`)
now REFUSES rc 2 with the `[CIU-251]` token and the `ciu up --dir .` remedy instead of exiting 0
having deployed nothing (CIU-231(a) fixed only the multi-stack shape; every other empty selection
keeps its rc-0 no-op). Earlier same day — **CIU-250 and CIU-251 FILED** from those
`voice-screen-share/jitsi-server` reports: `ciu status` never seeded from the root's own `ciu.env`
(and its remedy text told you to regenerate a file that already has every value), and a bare
`ciu up` in a `standalone_root` single-stack root was a SILENT rc-0 no-op. **CIU-249 FILED** from the `wp-aio` bootstrap design (`--mode init` /
`--mode configure`: a named operational mode is not expressible; overlay templates cannot compose,
`-f` reaches only `--dir`, `--extend` is one-shot-only, and mode residue across a re-render is owned
by nobody). Previous update 2026-12-11 — **CIU-242..245 FILED** from consumer friction adopting ciu for the `wordpress-salvage` test fixture (slow/absent per-stack reset, hook docs split, no adoption walkthrough, `expose_env` semantics); evidence in `docs/CIU-CONSUMER-FRICTION-WPSALVAGE-2026-12-11.md`. Previous update 2026-11-26 — CIU-231 part (b) amended with the `down --dir` refusals; CIU-162 still reproduces on 7.28.0. Previous update 2026-11-25 — **CIU-235 FIXED IN THIS BRANCH (P-core-11 r2fix)** (the R2 per-candidate bound is now derived from the lane's own baseline instead of a fixed 5m guess, so a survivor can be reported; liveness keeps ending idle stalls only; the `ciu-gate` canary bound rises to 45m, and the three unjudged candidates are killed). Previous update 2026-11-24 — **CIU-227, CIU-230 and CIU-231 FIXED IN THIS BRANCH (P-core-11)** (hostdirs only after the S6.5 preconditions and none under `--dry-run`, the helper's refusal remedy, an empty selection from inside a stack dir refusing with the `--dir .` remedy). Before that on 2026-11-24 — **CIU-230 and CIU-231 FILED; CIU-227 and CIU-229 AMENDED** (T2 core controller, P-core-10 branch: no default cgroup parent for the S6.5 root helper; plain `ciu up` in a stack dir is an rc-0 no-op; a second dry-run hostdir specimen; `worktree rm` on a git-created worktree refuses once per nested root). Previous update 2026-11-24 — **CIU-220 and CIU-224 FIXED IN THIS BRANCH (P-core-10)** (bounded process I/O and the shared renderer; CIU-224..229 had been filed together on P-core-10). Previous update 2026-11-24 — **CIU-224..229 FILED** (T2 core, P-core-10 branch): the renderer adoption, the tester-gate retirement, an override that drops required hooks, hostdirs created before S6.5 preconditions, relative `--dir` with `--root-folder`, and three `ciu worktree rm` defects; CIU-220 design amended (cli-extended 0.8 procio); CIU-162 amended (consumer-stack networks). Previous update 2026-11-18 — **CIU-223 FIXED** (the four CIU-215 test files disable git's automatic gc and maintenance, and an autouse guard reports leftover direct children without signalling them; tests only, no release or consumer action). Previous update 2026-11-18 — **CIU-221 FILED** (`ciu up --dir` applies no profile `topology_overrides`; split from CIU-208, whose profile-mode fix is merged to main as `66db19734`, unreleased). Previous update 2026-11-13 — **CIU-214, CIU-215 and CIU-216 FILED** from the netcup-api-filter migration (`ciu down --dir` parser rejects flags the help lists; CIU 7 linked-worktree exec runners lack the git common-dir mount; `ciu worktree create` renders no `ciu.global.toml` without `DOCKER_HOST`). Previous update 2026-11-11 — **CIU-193 FIXED** on `ciu-193-down-owner-20261111` (`ciu down` ownership-filtered like `clean`; unlabelled candidates fail closed in worktrees). **CIU-205 and CIU-206 FILED and FIXED** (on `ciu-205-dir-selection-20261111` and `ciu-206-host-secret-20261111`, unreleased) from an independent review of the naf deployment plan: `ciu up --dir` omits the S3.12 selection facts from its render context and does not record or guard the resolved selection across invocations, while no host-wide cross-checkout operator-secret scope exists; an uncached stack can prompt or fail in another checkout only when neither an environment value nor a cached value is available, and an environment value can silently replace a cached value. **CIU-208 and CIU-209 FILED** from side findings in the CIU-205 implementation report: profile-mode `ciu up` does not carry a profile's `topology_overrides` into the per-stack engine render even though preflight renders and `ciu resolve` apply them; `ciu dev` bypasses `[ciu.instance] service_profiles` and the CIU-205 selection-record check by calling the profile-package resolver directly. CIU-204 remains OPEN (Docker network-cleanup evidence is UNVERIFIED and must be reconciled without inventing names). CIU-203 is FIXED on `ciu-fix-20261109`; CIU-141 is implemented on `ciu-run-20261105` (unreleased); CIU-202/134/153/154/155/156/157/158 are FIXED; CIU-151 remains OPEN pending live physical-path verification. Historical 7.18 wave update, 2026-10-27: CIU-135 FIXED (its tests and coverage repaired, record schema 6 added for Run-Gate); CIU-107 stays FIXED; CIU-134's retry implementation was parked with unresolved review findings now closed below; CIU-154 (branch pruning discards ignored resumable state; was CIU-143 on an unmerged branch, CIU-152 on the wave branch before integration) and CIU-153 (`rm` deletes unmerged branches) were FILED; CIU-151 has a second reproduction. Previous update 2026-10-15 — **CIU-144 and CIU-143 FILED**: linked-worktree JSON output can be polluted by the CIU-117 image-tag notice, and a conflicting Compose-managed network escapes `ciu check` and fails late during deployment. **CIU-140 remains IN PROGRESS; CIU-142 and CIU-139 remain OPEN (CIU-141 was OPEN then; it is implemented on `ciu-run-20261105` as of 2026-11-06). CIU-135 remains OPEN** pending its registered gate and final review; its candidate also includes direct `ciu up` network verification, truthful collision vs indeterminate status, unreadable CIU-root sibling records, exact legacy-network claims, and explicit root selection (P53 review 04). **CIU-129 is FIXED by Assay B146** for the hidden-failure diagnostic (first failing test retained in the R0 summary/claim; fail-fast coverage warning emitted). **CIU-136** tracks the open CIU-118 service-discovery follow-up (attached networks, aliases, URLs, exit status; the shipped `ciu resolve`/`ciu exec` stay FIXED). **CIU-131 FIXED**: the exact registered CMRU sequence passed on `fcffeee8c`; a controlled break of `get.py` failed on the intended key-duplication assertions. **CIU-128 FIXED** with its registered gate pass. The release flow runs the registered `enroll` lane inside tester-unified through CMRU's isolated DinD path, checks the installed Run-Gate wheel against both checkout modules, and uses a digest-pinned fixture. Previous update 2026-10-05: **CIU-103, CIU-107, CIU-109, CIU-112, CIU-115, CIU-118, CIU-119, CIU-124, CIU-125, CIU-126, and CIU-127 FIXED** in the CIU v7 worktree/identity wave; dstdns caller migration ships with CIU-118, and RG-70's direct service command path is folded into `ciu exec`, while run-gate remains the owner of declared test invocations and their budgets.

Later update, 2026-12-09 — **CIU-241 filed and CIU-240 amended** (`ciu
worktree refork` refuses a branch that is BEHIND the trunk, not diverged, and
reports it as "diverged"; CIU-240's mismatch is `source_git_root` alone and
affects 20 of this repository's 147 shared workspace records).

Later update, 2026-12-11 — **CIU-242..245 FILED** from adopting ciu for a consumer test fixture
(`wordpress-salvage/tests/wpfixture`, ciu 7.28.0): no per-stack reset and a `--dir` surface that is
asymmetric (`clean` has no `--dir`, `status --dir` needs `--gate`); the hook contract split between
`CIU.md` (stub) and `CONSUMERS.md` (full), with `DRY_RUN_SAFE` undocumented where hooks are looked
up; no walkthrough for converting an existing compose stack (minimum source file set, generated-vs-
source artefacts, governance-owned `cgroup_parent`, loopback `ports:`); and `expose_env` documented
as if it reached the container env when it reaches the compose process env (template must
interpolate `${VAR}`). Full evidence: `docs/CIU-CONSUMER-FRICTION-WPSALVAGE-2026-12-11.md`.

Later update, 2026-11-29 — **CIU-240 filed** (`ciu worktree rm` refuses an
instance created from inside a linked worktree that is gone).

Later update, 2026-11-25 — **CIU-235 FIXED IN THIS BRANCH (P-core-11 r2fix)**
(the R2 lane's 5m per-candidate wall budget was shorter than the ~416 s suite it
bounds, so an unkillable mutant was reported `BUDGET_EXCEEDED` instead of
`survived`; the bound is now DERIVED from the run's own baseline
(`budget_per_candidate = "auto"`), liveness ends IDLE stalls only, and the
`ciu-gate` canary's per-attempt bound rises to 45m; the three unjudged
candidates are killed by behavioural tests).

Later update, 2026-11-24 — **CIU-227, CIU-230 and CIU-231 FIXED IN THIS BRANCH
(P-core-11)** (S6.5 preconditions are evaluated before the first hostdir and
`--dry-run` creates none; the helper's refusals carry the variable, the
`.slice` shape and `systemctl list-units --type=slice`; an empty selection from
inside a stack dir of a multi-stack root refuses with the `--dir .` remedy).

Later update, 2026-11-24 — **CIU-232 FIXED IN THIS BRANCH (P-core-10 fix round
1); CIU-233 FILED** (procio's signal scope had overridden the foreground
one-shot's forwarding handlers; the 17 deferred captured subprocess readers
still need the bounded drain).

Later update, 2026-11-11 — **CIU-207 FILED (CIU R2 economics and diff-scoped
release campaign planning are not expressed by a declared campaign base or
cost preflight). CIU-210 FILED and PENDING on branch `r2-jobs-20261111`
(the CIU R2 lane is pinned to one worker by both its tag-time configuration
and its documentation-contract test).**

Later update, 2026-11-13 — **CIU-217 FILED** for the KSM ELF verifier accepting a zero-sized program-header entry declaration. The KSM R2 test-gap closure for CIU 7.25.1 is recorded below under CIU-211.

Later update, 2026-11-13 — **CIU-218 FILED** for an opt-in restricted `authorized_keys` forced-command mode used by the fleet campaign runner; general-purpose host enrollment remains the default.

Previously, 2026-09-02 — **V8-2 BACKPORTED (ciu-P47): the identity-file
split and the overlay rename.** `[ciu.instance.generated]` moved out of the
shared per-checkout overlay into its own CIU-owned
`ciu.instance.generated.toml` (plain TOML, rewritten wholesale — the
text-level surgical block replace that existed only to protect hand-authored
bytes in a shared file is deleted), and the overlay itself was renamed
`ciu.global.worktree.toml.j2` → `ciu.global.instance.toml.j2` as a hard
cutover with no fallback reads. ciu-P46's `retired-overlay-file`
migration-check rule went LIVE by the constant move alone, exactly as it was
designed to. Ships as **ciu 7.10.0** (BREAKING-as-MINOR, the established
override). **This closes the remaining half of the identity-file backport
program begun by CIU-60 and completed for the READ side by CIU-75** (row
below): CIU-75 made the generated table the sole fact source CIU reads;
ciu-P47 gave that table a file of its own and retired the name it was
borrowing. `docs/CONSUMERS.md` §21 carries the consumer migration; the
program record is the `ciu-P46`/`ciu-P47` handoffs and reports under
`nyxloom-trove/`. **CIU-50 is NOT part of this** and stays independently
deferred — it renames the `instance_id` KEY inside the config, which is a
different change that merely sounds adjacent.

Previously, 2026-09-01 — **F4 and F7 BACKPORTED EARLY (ciu-P46), ahead of
the v8 cutover.** `docs/CIU-V8-TESTING-GATE-PROPOSAL.md`'s secrets-audit table
lines 880 (F4, "Vault bootstrap out of `[state]`") and 883 (F7,
"Vault-presence static rule") are part of the v8 redesign of secrets and
identity (§10 / `SPEC-V8.md` §S10, §S4.1), whose full schema cutover
(V8-1..V8-20) is a large separate program that has not started. Both pieces
are self-contained, already-decided in the design docs, and depend on no v8
schema or registry work, so they were landed on today's v7 model now rather
than held: F4's exposure (a Vault root token written in plaintext into the
stack's ordinarily-rendered, ordinarily-readable `[state]` table, outside
every S4 leak-prevention mechanism) is live in every consumer today, and F7's
gap turns a static config defect into a mid-`ciu up` runtime failure.
Landed as: `persist: "secret"` (S9.4a), S4.16 source #3 migrated onto the
secret store with NO fallback, `ciu check`'s new `vault-presence` (S13.4d),
`state-secrets` (S3.4a) and `migration` stages, and the `ciu migration-check`
verb + rule registry (S13.7). The registry is deliberately extensible: the
follow-up overlay-file split/rename (ciu-P47) adds one detector body and
touches no plumbing.

**CIU-38 is explicitly NOT affected and stays OPEN/deferred.** A mid-design
framing suggested `persist: "secret"` would unblock per-service Vault AppRole
provisioning; that was wrong and was corrected before ciu-P46 was dispatched.
AppRole credentials route through **Vault itself** — a hook mints them into
Vault with its own `hvac`/HTTP calls and the consumer reads them back with an
ordinary `ASK_VAULT` directive — which works today with zero new CIU
mechanism (see `docs/V8-REALIZATION-GRAPH.md`'s traced example).
`persist: "secret"` exists solely for values that no directive **could**
express, Vault's own root token/unseal key being the only current instance.

Previously, 2026-08-31 — **CIU-54 FIXED (ciu-P45).** The 8 `cli.py` call
sites CIU-53's own follow-up named (`render`/`up`/`down`/`health --host`,
`up --layout`, `layouts`, `host-secrets`, `ssh`) resolved `repo_root` via a
bare `REPO_ROOT`-or-cwd fallback with no `--define-root` consideration at
all — a third, informal resolution strategy alongside `dev.resolve_repo_root`
(CIU-53) and `deploy.resolve_repo_root`. Design pass picked candidate (a):
route all 8 through `deploy.resolve_repo_root` (the SAME resolver each
verb's own local/profile branch already uses), not `dev.resolve_repo_root`'s
walk-up, because these verbs' remote-push/listing usage shape is a
`deploy.py` sibling, not a `dev`/`worktree` local-repo-identity question —
and because walk-up would have made e.g. plain `ciu up` resolve one way and
`ciu up --host x` resolve a DIFFERENT way. A new `_extract_define_root()`
consumes the flag before any per-site parser (or `_parse_layout_argv`'s
forbidden-flag guard) sees it, with `allow_abbrev=False` so ciu-P29's pinned
`--d`/`--r` abbreviation tests are unaffected. **Breaking**: no cwd
fallback — ambient `REPO_ROOT` or `--define-root` is now REQUIRED on these 8
verbs; nil blast radius inside this monorepo, `docs/CONSUMERS.md` #19 and
`docs/SPEC.md` S1.1a carry the detail. Full scope landed, all 8 sites, one
mechanism.

Previously, 2026-08-31 — **CIU-59, CIU-61, CIU-84, CIU-85 FIXED (ciu-P44,
a four-item bundle); CIU-86 FILED.** CIU-59: `workspace_env.
detect_devcontainer_name()` factors the four-times-duplicated devcontainer/
hostname fallback, correcting one real semantic drift found while verifying
(an explicitly-empty `DEVCONTAINER_NAME` now falls through to `HOSTNAME`
everywhere, matching the majority shape instead of one site's divergent
nested `.get`). CIU-61: `.gitignored.ciu` ITSELF had the bug the row's
premise assumed away (`ciu.global.toml.j2`/`**/ciu.toml.j2` wrongly listed
as ignored — they are committed override templates, S3.1a/CIU-8) — corrected
first, then `ciu init`'s `_GITIGNORE_ENTRIES` reconciled against it (three
real entries added) with a new test enforcing both files agree from now on.
CIU-84: a full sweep, not a one-line patch — four ungated `_run`-level
`info()` calls plus a second class entirely (two `[WARN]` deprecation
notices in `provisioning._probe_stack`, reached only through `action_check`'s
`--live` branch); a test now asserts `ciu check --json`'s stdout is `json.
loads`-able as ONE document. Fixing S13.4a's own stale doc text ("the
orchestrator's own [INFO] lines still precede the document") surfaced that
`ciu graph --format json` shares the SAME `_run`-level leak (now also
fixed) plus a narrower, `action_graph`-internal-only remainder, filed as
**CIU-86**. CIU-85: `_CIU_IDENTITY_ENV_KEYS` now derives its identity half
from `GENERATED_FACT_ENV_KEYS` (adding `PUBLIC_FQDN` by construction);
`_clean_in` gained the strip its two siblings already had; a THIRD sibling
builder (`_generate_env_in`) found carrying the same stale hand-written
literal was folded into the same fix. See each row for full detail.

Previously, 2026-08-31 — **CIU-75 FIXED (ciu-P42, after a round-1 REJECT
completed the cutover and a round-2 docs sweep); CIU-83 FIXED (controller,
`CHANGES.md` entries added for ciu-P43's four items before tagging 7.7.0);
CIU-82, CIU-84, CIU-85 FILED.** The v8 F2
identity cutover landed: `[ciu.instance.generated]` in
`ciu.global.worktree.toml.j2` is now the SOLE instance-fact source CIU reads,
and `ciu.env` is a legacy write-only export (still written, unchanged key set,
never read back). BREAKING, ships as **ciu 7.7.0**; new normative SPEC section
**S3.1c** owns identity-source precedence. Twelve call sites classified and
migrated — **and, after review round 1, the STEP-1 process-environment seed
that made all twelve insufficient on their own**: it read `ciu.env`
skip-if-present, so a sibling checkout's sourced identity still won at ~26
ambient-reading sites and in every rendered `$DOCKER_NETWORK_INTERNAL`.
`docs/CONSUMERS.md` §11b carries the consumer migration, including the dstdns
shapes found by a real, twice-run sweep. CIU-82 tracks the dstdns-side
notification that must be filed in that repo's own backlog.

The cutover rebased onto ciu-P43 below and merged with CIU-80's
`HookContext.identity_unreadable`: that flag is kept and re-pointed at the
overlay, and CIU-75 additionally makes its absent-vs-unreadable boundary
honest (P43's `is_file()` guard called a DIRECTORY where the record belongs
"absent"). Read CIU-80's row below as pre-CIU-75 history: the field is the
same field, the record it is about is now the overlay's generated table.
CIU-82 was numbered around P43's CIU-81, which is FIXED below. **CIU-83
FILED** by the same rebase (ciu-P43 landed no `CHANGES.md` entries, so
`[7.7.0]` announced only one of its two breaking changes) **and FIXED** by
the controller before tagging 7.7.0 — see its own row below.

Previously, 2026-08-31 — **CIU-79, CIU-80, CIU-81, CIU-77 FIXED (ciu-P43, a
four-item bundle).** CIU-79: `ciu dev`'s `_build_dev_image` resolves
`build.context`/`dockerfile` against `repo_root` now, sharing CIU-71's
repo-root-relative convention instead of the stack-dir-relative one it wrongly
used before. CIU-80: `HookContext` gains additive `identity_unreadable: bool`
(shape (b), per controller ruling — non-breaking) so a hook can tell a
genuinely unmanaged workspace apart from one whose `ciu.env` exists but could
not be parsed; both S3.12 identity readers (`deploy._workspace_identity`,
`engine.main_execution`'s STEP-12 read) set it identically, as the MANDATORY
pair this row's own text required. CIU-81: `scaffold.py`'s two Jinja render
paths (`_render_jinja`, `build_files`'s preflight `Environment`) adopt
`StrictUndefined`, matching `config_model.render_jinja2_text` — verified first
that every shipped scaffold template needed no lenient-Undefined behavior (the
two TOML templates carry zero Jinja syntax by render time; the one template
with real Jinja refs is never Jinja-rendered by `scaffold.py` at all). CIU-77:
the vendored gate judge bumped `assay-2.3.0.pyz` -> `assay-3.2.0.pyz`, verified
against 3.2.0's real CLI/config contract first (not assumed compatible) —
`assay.toml`'s body needed zero changes, only comment-block version mentions;
the row's own named risks (withdrawn mutation operators, judge provenance,
request-supplied base) all turned out inapplicable to ciu's R0/R1,
static-base lane. Full detail in each row below.

Previously, 2026-08-31 — **CIU-62, CIU-64, CIU-65, CIU-67, CIU-68 FIXED;
CIU-66 BLOCKED; CIU-80 FILED** (ciu-P41, a four-item bundle). CIU-67+CIU-68
were one live failure with two causes: `[deploy.health].timeout` (one probe
attempt's duration) was also serving as the S7.7 gate's overall wait budget,
and the gate that makes a `stack:*:healthy|completed` requirement reliable
was not running by default and could not be discovered from `ciu up --help`.
Now: a distinct `gate_timeout` key, a per-container budget DERIVED from each
service's own healthcheck, a gate that turns itself on for the refs that
need it, and a bounded poll so a dependency reported `starting` is waited
out rather than failed. CIU-64+CIU-65: `ciu up` runs `ciu check`'s static
pipeline itself before STEP 1 and refuses on ERROR findings (`--skip-check`
is break-glass and announces itself), and a hook's `validate_config` finding
can now carry a `WARN`/`ERROR` severity so "worth knowing" and "must block"
are finally different things. CIU-62: seven `ciu.env`-reading `except`
clauses widened to name all three failure modes — one MORE site than the
entry listed (`engine.py`'s S3.12 identity read, found at review) — plus one
deliberate semantics change: `ciu clean` no longer reads an unreadable
`ciu.env` as "this workspace has no identity network"; the two HookContext
identity sites keep their `{}` degradation for symmetry but now WARN on it,
and CIU-80 is filed for the stricter variant. **CIU-66 was attempted and
stopped**: `container_name()` mirrors a convention that consumer compose
TEMPLATES implement, so changing its signature breaks every ciu lookup, and
the stack qualifier it needs is not even expressible in the template context
yet — its row now carries the full blast radius and names the small additive
package that must come first. Merged onto ciu-P40's CIU-70 by hand: the
per-phase probe loop is the one place where CIU-70's `stacks=probe_graph`
and CIU-68(b)'s bounded retry meet, and taking either side of that conflict
wholesale silently reverts the other.

Previously, 2026-08-31 — **CIU-63 FIXED** (ciu-P39). `lint_graph`'s
requires-satisfied pass now recognizes a `stack:<path>:healthy|completed`
ref via the same `_STACK_RE` + `_resolve_declared_stack_path` resolution the
cycle-detection pass already used, satisfied whenever it resolves to a real
declared stack -- no `provides` self-declaration required. Shape (b) from
the original filing was implemented (remove the redundancy at its source),
not shape (a) (document around it); `docs/SPEC.md` S13.2/S13.3 updated.

Previously, 2026-08-31 — **CIU-71 FIXED, CIU-79 FILED** (ciu-P37).
CIU-71: every real `docker compose` invocation (`execute_docker_compose_with_logs`,
covering both native `up` and `--shipped`; `reset_service`'s `down`) now
passes `--project-directory <repo_root>`, so a stack's `build.context`
resolves repo-root-relative as intended; independent adversarial review ran
a live acceptance probe confirming the mechanism, then found three
documentation gaps (worked example needed `dockerfile:` too since Compose
resolves it relative to `context`, not `--project-directory`; the SPEC's
own justification claimed CIU's other paths are already repo-root-relative
when the code says they are stack-dir-relative; `--project-directory` also
relocates `.env` lookup, undocumented) — all three fixed as docs-only
follow-up, no engine.py behavior change. A third review pass caught the
`.env` fix itself framing the relocation backwards (a stack-local `.env` is
DROPPED unconditionally, not "shadowed" only when a repo-root `.env`
exists) — corrected in `docs/CONSUMERS.md` §18. CIU-79: `ciu dev`'s
`_build_dev_image` has the same relative-`context` defect in a `docker
build` invocation, found while confirming CIU-71's own fix was complete;
filed rather than fixed (out of CIU-71's scope, different command, no
`--project-directory` equivalent for bare `docker build`).

Previously, 2026-08-31 — **CIU-69, CIU-76 FIXED** (ciu-P36). CIU-69:
`exec_targets` added to `WORKTREE_TABLE_KEYS`; one test declares all three
`[ciu.worktree]` key families together, asserting budget/lease/exec-target
resolution all accept the combined table; `docs/CONFIG.md`'s stale two-key
description (flagged, deferred, then authorized by review) is now three
keys. CIU-76: `apply_lease` gained the same `now:` override its
`acquire_lease`/`make_lease_perpetual` calls already accepted, threaded
through both; the one test that actually hit the real-clock-vs-frozen-NOW
coincidence now passes `now=NOW` explicitly; independent review found the
`--perpetual` threading itself was untested (deleting it left the suite
green) and a direct oracle was added proving it.

Previously, 2026-08-31 — **CIU-78 FILED AND FIXED.** Two
`test_ciu_deploy_actions.py` tests hardcoded `sys.dont_write_bytecode is
False` after a save/restore, when the real gate's `assay.toml` environment
(`PYTHONDONTWRITEBYTECODE=1`) starts it `True` — independently found by both
ciu-P36 and ciu-P38 while gating unrelated fixes. Fixed directly (capture the
ambient value, compare restoration against that instead of a hardcoded
assumption); `provisioning.py`'s identical untested pattern left as an open
coverage gap, not folded into this fix.

Previously, 2026-08-31 — **CIU-76, CIU-77 FILED**, both found while ciu-P36
gated the CIU-69 fix. CIU-76: `apply_lease` has no `now:` override, making any
test of its time-based behavior fragile against the real advancing clock (one
such test, `test_re_expiring_after_an_extend_becomes_lease_expired_again`,
reproducibly fails on clean `main` today for exactly this reason — not a
lease-logic defect). CIU-77: ciu's own vendored self-test judge
(`tools/assay/assay-2.3.0.pyz`) is three major versions behind assay's actual
current release (3.2.0) — deliberately not bumped immediately, since assay
3.0.0 was itself breaking and five implementers are mid-flight gating against
the just-fixed 2.3.0 pin (`b8102bc2`, a separate same-day fix that only made
the stale pin internally consistent with the also-stale vendored artifact,
not a latest-version bump).

Later, 2026-08-31 — **CIU-74 FIXED (ciu-P38).** `render_jinja2_text` now
renders with `StrictUndefined`; `ciu.instances` made always-present
(defaulting to `{}`) at all three context-assembly sites so the sanctioned
`'api' in ciu.instances` idiom survives. See the entry below for detail and
`nyxloom-trove/reports/ciu-P38-REPORT.md` for the real post-rebase gate
verdict (this package's own R1 changed-lines coverage judgment PASSES at
100%). CIU-76 and CIU-78 -- both flagged during this package's own gate
runs as pre-existing failures unrelated to this fix -- are independently
fixed on `main` above; ciu-P38 rebased past both rather than re-filing or
re-fixing them.

Previously, 2026-08-31 — **CIU-75 FILED, CIU-55 RETRIAGED.** CIU-75 backports
v8 proposal F2 (identity source becomes the overlay TOML only, `ciu.env`
demoted to a legacy write-only export) ahead of the full v8 cutover, to ship
as a deliberately breaking **ciu 7.6.0**. CIU-55 (per-lane gate invocation
timing) is retriaged to run-gate RG-27 — the operator's re-read is that
run-gate, not ciu, is the layer with direct invocation visibility in the
current pre-v8 architecture; CIU-55's entry stays as a pointer, not deleted.

Previously, 2026-08-30 — **CIU-71 collision corrected, CIU-74 assigned.**
The 2026-08-26 v8-design-session backfill (`docs/CIU-V8-TESTING-GATE-PROPOSAL.md`
rev 2.0) misfiled the "leaf-typo templates render empty" `StrictUndefined`
finding as CIU-71, colliding with the same-day dstdns-P147b build-context
finding (D-244) that had already claimed CIU-71 the same day. CIU-71 stays
the build-context entry; the StrictUndefined finding is renumbered **CIU-74**
(next free ID) here and at all seven references in
`docs/CIU-V8-TESTING-GATE-PROPOSAL.md`. No behavioral change, backlog data
hygiene only.

Previously, 2026-08-30 — **CIU-72, CIU-73 FILED** from the assay 3.1.0
design review (`assay/nyxloom-trove/reports/assay-3.1-js-adapter-design-review-2026-08-30.md`),
both against the v8 gate (SPEC-V8 S15.3/S16): CIU-72 — the LaneResult copies
only `judge_provenance` and never the verdict's `helpers[]` (the Go oracle's
identity), and `ciu check` cannot see that a `javascript`/`go` assay lane
needs Node/Go in its environment because it reads lane names only — consume
`assay lanes --json` (assay B044) and derive `request_base` from it; CIU-73 —
assay's snapshot carries committed objects only, so a JS lane's `node_modules`
must come from the environment (offline npm cache baked or mounted); the demo
has no language-bound assay lane to exercise it. Operator ruling 2026-08-30:
file both AND annotate SPEC-V8/the demo with pointers (done in the same pass).

Previously, 2026-08-26 — **CIU-67, CIU-68 FILED**: a genuinely fresh
`ciu clean && ciu up` (the standard documented dstdns bring-up) failed at
phase_2 with `stack:infra/vault:healthy` reporting `starting`. Root cause is
two compounding gaps: `deploy.health.timeout` is silently reused for both a
per-probe Docker HEALTHCHECK duration (correctly small) and the S7.7
inter-phase gate's overall wait budget (needs to be much larger, CIU-67);
and that gate isn't part of `ciu up`'s default action sequence, isn't
documented in `ciu up --help`, and the one-shot `stack:*` probe it exists to
protect has zero retry of its own (CIU-68). Neither is a repeat of CIU-45's
mistake — both reproduced live, both real gaps in shipped behavior, not
"the mechanism exists and dstdns didn't use it."

Previously, 2026-08-26 — **CIU-66 FILED**: `container_name()`/CIU-51's
proposed `qname()` fold in project+instance only, never the declaring
stack — two stacks naming a service identically (e.g. two `postgres`)
compute the same container name, a hard Docker collision, not just the
softer DNS-alias ambiguity CIU-51 tracks. Currently latent in dstdns (no
live duplicate today — authentik shares db-core's one `postgres` instance
via its own schema, confirmed by reading `infra/authentik/ciu.defaults.toml.j2:56`,
not a second `postgres` service), but structurally unguarded against the
next stack that reuses a common name. Operator-proposed fix
(`<project>-<instance_id>-<stack-name>-<service>[-<replica>]`) is the
right shape and folds directly into CIU-51's `qname()` signature rather
than shipping alongside it.

Previously, 2026-08-26 — **CIU-48/CIU-49: dstdns's own follow-up FIXED**
(dstdns@41898e90). Both entries' ciu-side scaffold/docs work (ciu-P30) had
already shipped PARTIAL; dstdns has now propagated the qualified
`hostname:`/`internal_host` pattern into all 31 of its own compose
templates and its shared `ciu.global.defaults.toml.j2`, re-verified
2026-08-26 (zero bare sites remain outside dead/archived code). Table rows
and detail sections updated in place rather than re-filed, since the
underlying finding is unchanged — only which side of the ciu/consumer
boundary still owes work.

Previously, 2026-08-26 — **CIU-63, CIU-64, CIU-65 FILED** (dstdns/vbpub joint
ciu v8 design session): all three found while dstdns tried to close the
provisioning-graph gaps that session's own `V8-REALIZATION-GRAPH.md` had
identified (an undeclared vault-liveness dependency on 4 stacks, an
unexpressed schema-completion dependency on 3 stacks). Both turned out
already expressible via the shipped `stack:<name>:healthy|completed` ref
kind — live-verified against a real dstdns checkout's own containers — so
neither is a ciu bug in the CIU-45 sense (the mechanism exists, was
correctly used once dstdns knew to look for it). What CIU-63 catches
instead: `ciu check`'s static graph lint doesn't know `stack:*` refs are
resolved by live docker-inspect, not by a `provides` declaration, so using
one forces every referenced stack to redundantly self-declare
`provides = ["stack:X:..."]` — undocumented anywhere, discoverable only by
hitting the refusal and reading `lint_graph`'s source. CIU-64/CIU-65 are
smaller, adjacent workflow gaps found along the way: `ciu check` (and a
hook's `validate_config()`) never runs automatically before `ciu up`, and
`validate_config`'s `list[str]` return has no severity, despite
`warn_policy.py`'s `WARN`/`ERROR`/`NEVER` vocabulary already existing for
exactly this.

Previously, 2026-08-25 — **CIU-53 FIXED, CIU-54 FILED** (ciu-P32):
`dev.resolve_repo_root` checked ambient `REPO_ROOT` before `--define-root` —
the reverse of SPEC S1.1's own documented order, i.e. the CODE was violating
its own documented contract. Live-reproduced: an operator standing inside a
real ciu-managed repo, no `--define-root`, got a DIFFERENT sibling checkout's
worktrees back, because that checkout's ambient `REPO_ROOT` (from its
sourced `ciu.env`) silently outranked deriving the root from where they were
actually standing — the CIU-41 masked-default hazard one level up, for the
resolver that decides WHICH repo `ciu dev`/`ciu worktree *` operate on.
**CIU-53 FIXED:** `--define-root` now always wins outright; otherwise CIU
derives by walking up from cwd, and a successful derivation that disagrees
with a pre-set `REPO_ROOT` now REFUSES (tagged `[S1.1]`, naming both paths
and three remedies) rather than silently preferring either value — this
resolver feeds destructive verbs (`worktree rm`, `branches -y`, `clean`), so
a masked default is worse than a hard stop here (unlike `env generate`'s
identity tuple, which warns-and-proceeds because a fresh file is about to be
written anyway). Only when the walk-up finds NOTHING does CIU fall back to
ambient `REPO_ROOT`, unchanged from today. **CIU-54 FILED, OPEN:** ~8 OTHER
`cli.py` call sites resolve `repo_root` via a bare
`os.environ.get("REPO_ROOT", Path.cwd())` with no `--define-root`
consideration and no walk-up at all — a different, larger resolution
strategy, named but explicitly not touched by ciu-P32.

Previously, 2026-08-25 — **CIU-52 FIXED** (ciu-P31): reference-service
addressing ships as SPEC S16.1a's OPTIONAL, alias-keyed
`[ciu.instance.shared_infra.ref_services.<alias>]` table plus
`--shared-infra-ref-services`, CIU-deriving the reference's qualified
container name from the REFERENCE's own rendered config and authenticating it
against live Docker before recording it as this instance's
`topology.services.<alias>.internal_host`. The filing's own illustrative TOML
misread the shipped schema (it paired `services` with `ref_projects`); the
corrected understanding — `services` are the JOINER's own containers,
`ref_projects` the REFERENCE's projects, two independent lists about two
different instances — is recorded in that entry's disposition below, and S12's
`services[*].aliases` reservation is withdrawn rather than implemented. The
filed text is brought over from `main` in the same commit (this branch's copy
of this file predates `vbpub@4ccf7d4d`), so the row reads "filed, then fixed"
rather than ever appearing OPEN.

Previously, 2026-08-25 — **CIU-48 and CIU-49 PARTIAL** (ciu-P30): both
filed 2026-08-25 (`vbpub@4ccf7d4d`, from dstdns's §3.6 cockpit
multi-instance DNS-alias-ambiguity investigation,
`dstdns/nyxloom-trove/GUIDE.md` §3.6) alongside three siblings (CIU-50/51
still tracked on `main` only, not duplicated in this branch's copy of this
file pending merge; CIU-52 brought over and closed by ciu-P31 above).
Investigation found ciu ships NO default for either Compose
`hostname:` or `topology.services.*.internal_host` — both are entirely
consumer-declared (grep confirms `src/`'s templates set neither); the
filing's "31 dstdns templates + one hand-maintained override" fix is
therefore out of reach from a ciu-only session. **Shipped here:** a
correctly-qualified `hostname:` line in ciu's own `ciu init` scaffold
(`stack.compose.yml.j2`), plus DESIGN-GUIDE/CONFIG.md/CONSUMERS.md guidance
naming the hazard and prescribing the qualified pattern. **Not shipped, and
not shippable from this repo alone:** propagating the corrected pattern into
dstdns's own already-authored templates and its hand-maintained override —
that remains dstdns's own follow-up. Hence PARTIAL, not FIXED. See the CIU-48
and CIU-49 detail sections below for the full filed text plus this
disposition.

Previously, 2026-08-22 — backlog wave on
`feat/ciu-backlog-wave-39-42-46-47` shipped four fixes and CIU-25's git
half: **CIU-39 FIXED** (declared vendor baseline `[deploy.provenance]
vendor_images`; provenance documents now `schema_version: 2`; `verified-
match` reachable live — unblocks assay B004), **CIU-42 FIXED** (mechanism
reading adopted: `produced_by` ASK_VAULT producer declaration, S13.6
upfront refusal), **CIU-46 FIXED** (cutover per operator decision: the
basename fallback is WITHDRAWN — config-less shipped/reset deployments use
the workspace-identity compose project `{REPO_NAME}-{INSTANCE_ID}-{stack}`;
BREAKING, one-time migration in CONSUMERS §11), and **CIU-47 FIXED**
(S2.7 refined precedence extended to `PUBLIC_FQDN`). **CIU-25 partially
addressed**: `ciu worktree branches` ships the grounded GIT-layer survey +
prune (S16.8, `worktree.branches.v1`); the Docker-resource detector/reap
contract remains OPEN below. An independent three-reviewer adversarial pass
over the whole wave then landed hardening commits (`2a6176d4`..`040df76e`):
the branch-prune half-prune blocker, produced_by deployed-stack semantics,
Docker-canonical provenance comparison, shipped-mode root resolution, and
docs/example repairs — all gate-green at `040df76e`.

Previously, 2026-08-22 — released as **ciu-v6.4.0** (tag + wheel published;
CHANGES §[6.4.0]): CIU-41, CIU-43, CIU-44 and their adversarial-review repairs
went through the tester-unified gate and shipped. Backlog reconciliation the
same day: status table re-sorted by ID; two dstdns-P112 second-reproduction
notes that had been appended to CIU-23's WITHDRAWAL section relocated to
CIU-41 and CIU-42 where they belong; the dangling empty `### CIU-39 detail`
heading filled with a real stub. **CIU-46 FILED, OPEN** — the S6.4a residual:
a shipped stack under the legacy compose-project fallback escapes clean's
network/volume enumeration. **CIU-47 FILED, OPEN** — `PUBLIC_FQDN` ambient
adoption during generate, the masked-default family CIU-41 fixed for the
identity tuple.

Previously, 2026-08-21 — **CIU-41, CIU-43, CIU-44 marked FIXED** by the
consumer-wave branch `feat/ciu-consumer-wave-41-43-44`: S2.7 refined
precedence extended to the derived identity tuple during generate (CIU-41),
S6.4a identity-scoped network removal + compose-label volume pass with the
instance-vs-main split (CIU-43), and S3.12 deployment-selection facts in the
render/hook context (CIU-44). **CIU-45 WITHDRAWN**, same day it was filed.
dstdns's
own fresh adversarial code review of the P120 package that filed it reproduced
the actual failure from source and found it was a misdiagnosis: a missing
`provides` array in one dstdns stack (`infra/vault`), not a ciu limitation —
the `post_compose`-hook-as-provider pattern this issue claimed was impossible
already ships in the same repo (`infra/consul-server`). Full disposition below
under `## CIU-45`; `dstdns/nyxloom-trove/decisions.md` D-170.

Previously, 2026-08-21 — **CIU-45 FILED, OPEN** from dstdns P120's O7 live
attempt (`dstdns/nyxloom-trove/reports/dstdns-P120-REPORT.md` §O7): `requires`
provisions rather than verifies, so a path a non-ciu hook provisions
out-of-band can never pass the static provisioning-graph lint. This is the
second dstdns config-wave upstream ask filed the same day as CIU-44 (both from
the same carve-review round, D-162).

Previously, 2026-08-20 — **CIU-41..43 FILED, OPEN** from dstdns P111's
Mode-B live pass (findings F2/F3/F4 in
`dstdns/nyxloom-trove/reports/dstdns-P111-REPORT.md` §9): `ciu env generate`
silently inherits an ambient `DOCKER_NETWORK_INTERNAL` (CIU-41), no way to
express cross-profile `ASK_VAULT` producer dependencies (CIU-42), and
`ciu clean` leaves instance-scoped networks behind while reporting
`clean complete` (CIU-43).

Previously updated 2026-08-19 — merged from main: dstdns's five configuration/
landscape capability asks **CIU-34..38 FILED, OPEN** (renumbered from
CIU-29..33 on main because this branch had already allocated CIU-29; recorded
vbpub@b4d7c749), four of them carved as `ciu-P08..P11`
(`nyxloom-trove/handoffs/`, wave brief
`nyxloom-trove/ciu-config-wave-BRIEF-2026-08-19.md`); and assay's provenance
defect renumbered **CIU-28 → CIU-39** at this merge (this branch had also
independently allocated CIU-28 for worktree identity — assay-side references
updated the same day). Same day: **CIU-36 marked FIXED** by ciu-P08
(landscape_id validation + docs; S3.11) and **CIU-37 marked FIXED** by ciu-P09
(schema-validated configfile render; S5.7).

Last reconciled through CIU-209: 2026-11-11. Rows CIU-1–158 retain
their earlier reconciliation; later rows were checked against their detail
entries.

## Current status

| ID | Summary | Severity | Status |
|---|---|---:|---|
| CIU-23 | PostgreSQL-specific worktree data-isolation provider was grounded in a false consumer premise | Medium | WITHDRAWN |
| CIU-25 | No grounded stale worktree/stack detector and explicit reap transaction | Low | FIXED 2026-08-25 across THREE packages that are jointly the evidence — **ciu-P26** (the ownership lease, record schema v2, + `ciu.instance`/`ciu.repo-root` labels, S16.9) supplies the ownership signal; **ciu-P27** (`ciu worktree reap`, S16.10 + `worktree.reap.v1`/`worktree.lease.v1`) is the detector and the reap transaction; the git half shipped earlier as `ciu worktree branches` (S16.8 + `worktree.branches.v1`, 2026-08-22, **HOTFIXED by ciu-P28**). Reading ciu-P27 alone is not enough to reconstruct the substrate it depends on — see detail |
| CIU-26 | No live proof for CIU-23's PostgreSQL provider | Low | OBSOLETE |
| CIU-28 | Automation-safe worktree identity, allocation, adoption, and resume | Medium | FIXED — shipped `71f5ec79` (P04-P06), Assay-qualified in P07 (2026-08-20) |
| CIU-29 | Structured worktree control, capability discovery, exact up, and exact execution | Medium | FIXED — **P04–P06 SHIPPED** (S16.5–S16.7, checkpoint-B review 2026-08-19) + P07 qualification (2026-08-20), closes this row |
| CIU-34 | No `layout` object naming a host→bundles plan (dstdns config/landscape ask) | Medium | FIXED — `[deploy.layouts.<name>]` + `ciu up --layout` / `ciu layouts` (ciu-P10, S7.5c); **HOTFIXED 2026-08-25 (ciu-P29)** — the mutual-exclusion guard was abbreviation-blind and could silently deploy the wrong profile to every host, see the CIU-34 detail below |
| CIU-35 | No host-scoped home for pre-Vault local secrets (SSH bootstrap key, Tailscale authkey) | Medium | FIXED — `[deploy.hosts.<h>.secrets]` + `ciu host-secrets` (ciu-P11, S14.3a) |
| CIU-36 | No `landscape_id` identity dimension | Low | FIXED — S3.11 validation + docs (ciu-P08, 2026-08-19) |
| CIU-37 | Rendered app config not validatable against an app-provided JSON schema | Medium | FIXED — S5.7 schema-validated render (ciu-P09, 2026-08-19) |
| CIU-38 | No per-service Vault AppRole provisioning/delivery | Medium | OPEN — consumer-side-first (dstdns D-106); stays as the upstreaming ask |
| CIU-39 | `provenance` adjudicates vendor images ciu never built → `verified-match` unreachable live (was CIU-28 on main; blocks assay B004) | High | FIXED — `[deploy.provenance] vendor_images` declared baseline; running reference equal to a declaration is `vendor-pinned`, same-name/different-reference is vendor drift (`mismatch`); verdicts at `schema_version: 2`; digest pinning deliberately not built (S17.5, DESIGN-GUIDE; 2026-08-22). Unblocks assay B004's verified half |
| CIU-40 | Gate-layering refactor (estate D-110 + D-111): **`run-gate.py`** built as a vbpub mini-project (argparse, usage() with lane list + in-file revision, own tests for the docker/cgroup/pin-verify/clean-tree mechanics), reading a per-project **`run-gate.toml`** it alone parses (orchestration only; assay lanes reference `assay.toml` by name — judgment stays there); vbpub projects symlink it, external repos copy (revision = drift detector); nyxloom.toml [gates] becomes a thin argv pointer; overarching+project AGENTS.md name it the canonical entry IN the same carve; DE-VENDOR `tools/assay/*.pyz` once assay is baked into tester-unified from in-repo source (keep only the version pin) | Medium | FIXED — estate-wide adoption landed on vbpub main (`4c6eb2b6`, 2026-08-22); ciu's lane is now `./run-gate.py ciu`; de-vendor stays pending the assay image-bake |
| CIU-41 | `ciu env generate` silently inherits an ambient `DOCKER_NETWORK_INTERNAL`, so a fresh-worktree generate joins the MAIN stack's network (masked default; inconsistent with the S2.7 handling of `PHYSICAL_REPO_ROOT` in the same run) | Medium | FIXED — S2.7 refined precedence extended to the derived identity tuple (`REPO_NAME`/`INSTANCE_ID`/`DOCKER_NETWORK_INTERNAL`): ambient adopted only when consistent; mismatch → derived value + stderr warning naming the S16.1 `--shared-infra` remedy; post-generate bootstrap steps parse the just-written file by exact path (2026-08-21). Follow-up candidate (same contamination family, out of filed scope): PUBLIC_FQDN ambient adoption at generate time
| CIU-42 | No way to express that a stack's `ASK_VAULT` path is produced by another profile's provisioning — a partial profile selection (`core,db`) fails at the consuming stack with only the path name, not the missing producer | Low | FIXED — mechanism reading adopted: ASK_VAULT-only inline key `produced_by = "<profile>"`; a partial selection excluding the producer refuses upfront naming every unmet tuple (stack, secret, path, producer, selection, both remedies); unknown profile names are configuration errors; undeclared secrets keep today's behavior (S13.6, 2026-08-22) |
| CIU-43 | `ciu clean` reports `clean complete` while leaving instance-scoped networks behind (workspace network + compose `*_default`); by-design per `action_clean`'s docstring, a leak for ephemeral Mode-B instances | Medium | FIXED — S6.4a: clean removes the identity network (read from this workspace's own ciu.env) + each selected stack's `<compose-project>_default`, disconnecting lingering endpoints first (unremovable endpoint named, clean fails); instance-vs-main split (S16 record ⇒ unconditional, main keeps its workspace network but names the keep); post-clean invariant extended to networks from Docker STATE; volume pass gains an exact compose-label enumeration catching bare-project-prefix volumes (the 6.3.0 second reproduction's `<project>-vault-*` leak). Controlled-wrong oracle: no-op network removal fails the invariant (2026-08-21). Known residual: shipped stacks run under run_shipped's legacy-project fallback when project/env tags are absent, which escapes the compose-label enumeration — needs the same gate or label pass if a shipped stack ever hits it (RESOLVED by CIU-46's cutover, 2026-08-22)
| CIU-44 | Templates cannot see the SELECTED profile/stack set at render time: `CIU_SERVICES_PROFILE` is unset on the `--profile` argv path (`cli.py:1005-1015`; `workspace_env.py:875-877` leaves it commented out), so a feature flag like reverse-proxy's `enable_pwmcp_mcp` cannot be derived from "is infra/pwmcp deployed" and any render-time precondition is unreachable or always-fails. Ask: expose the resolved deployed-stack set (or profile list) to the Jinja context so a template can fail loudly when it references an undeployed upstream (§4.2a) | Medium | FIXED — S3.12: `ciu.selected_profiles` + `ciu.deployed_stacks` in every deployment render's Jinja context (up/dev/render-toml/preflight/check/graph), computed once per invocation and threaded unchanged to hooks (`ctx.selected_profiles`/`ctx.deployed_stacks` + `ctx.instance_id`/`ctx.network` from the workspace's own ciu.env); omitted elsewhere so references fail loudly; nothing persisted into ciu.env or exported to compose env (2026-08-21) |
| CIU-45 | ~~`requires` PROVISIONS rather than VERIFIES~~ — **misdiagnosis, see disposition below**. The lint rule is a plain `requires`/`provides` completeness check; a `post_compose` hook registering itself as a provider already ships (`infra/consul-server/ciu.defaults.toml.j2:9-17`). The actual dstdns failure was a missing `provides` array in one unrelated stack, fixed declaratively in-repo | — | **WITHDRAWN 2026-08-21** — see `## CIU-45` below for the full disposition; `dstdns/nyxloom-trove/decisions.md` D-170 |
| CIU-46 | Shipped stacks run under the legacy directory-derived compose project when `deploy.project_name`/`environment_tag` are absent (`engine.py run_shipped`), and clean's S6.4a enumeration then sees no projects at all — legacy-project networks/volumes survive a reported-clean teardown | Low | FIXED — **cutover, BREAKING**: the basename fallback is WITHDRAWN; config-less shipped/reset deployments derive the workspace-identity project `{REPO_NAME}-{INSTANCE_ID}-{stack}` from THIS checkout's ciu.env (`engine.identity_compose_project_name`, exact-path parsed), and clean enumerates the SAME names via the compose-label passes; missing/identity-less ciu.env refuses instead of silently skipping; no `-p`-less compose invocation remains anywhere in ciu; the S16.1 cannot-derive join refusal fell out as unreachable and is withdrawn. One-time migration for pre-existing deployments: CONSUMERS §11 (S6.4a item 7 + S8.7, 2026-08-22). Follow-up candidates named by the adversarial review: (a) non-round-tripping stack dirnames refuse (Vault/vault collision class closed); (b) two DIFFERENT dirs with the SAME normalized basename still collide in config-less mode — documented limit, tagged naming is the escape hatch; a stack-path label stamp at up would close it |
| CIU-47 | `ciu env generate` adopts an ambient `PUBLIC_FQDN` with no consistency check (`workspace_env.py` bare reads) — the same masked-default family CIU-41 fixed for the identity tuple; a main checkout's sourced `ciu.env` leaks its FQDN into a fresh worktree's generated file | Low | FIXED — S2.7 refined precedence extended to PUBLIC_FQDN: derived from THIS workspace's own inputs first (config entry → reverse DNS of the detected IP); ambient adopted only when equal or when detection yields no sourced value (offline host keeps the operator override silently); on mismatch the derived value is written and a warning names the ignored one; PUBLIC_FQDN joins GENERATED_IDENTITY_KEYS so post-generate steps act on the written record. PUBLIC_IP/PUBLIC_TLS_* stay plain pre-set-wins (out of scope). Controlled wrong: restoring the bare fallback fails oracle 1 (2026-08-22) |
| CIU-48 | Compose's `hostname:` field independently registers a bare, network-resolvable DNS alias — a second source of the §3.6 cockpit multi-instance ambiguity, separate from the automatic service-key alias (CIU-51) | High | PARTIAL (ciu's own product surface) / dstdns's operator pain FIXED — ciu-P30 shipped a correctly-qualified `hostname:` default in ciu's own `ciu init` scaffold + DESIGN-GUIDE/CONFIG.md/CONSUMERS.md guidance; dstdns propagated the pattern into all 31 of its own templates (dstdns@41898e90, 2026-08-25, re-verified 2026-08-26) (see detail) |
| CIU-49 | App-config `topology.services.*.internal_host`-style Jinja defaults render the bare service name instead of the already-computed qualified `{project}-{instance_id}-{service}` form, forcing consumers to hand-maintain per-worktree overrides (dstdns's `dstdns-mstest` template) | High | PARTIAL (ciu's own product surface) / dstdns's operator pain FIXED — ciu-P30 shipped CONFIG.md's `[topology.services.<name>]` section a SHOULD-level qualified-form prescription + CONSUMERS.md worked example; ciu ships no `internal_host` default of its own to change (S4.16/S7.4 is entirely consumer-declared), so dstdns fixed its own defaults template directly (dstdns@41898e90, 2026-08-25, re-verified 2026-08-26) (see detail) |
| CIU-52 | Implement S12's reserved `shared_infra.services[*].aliases` — after joining a reference instance's network, the joining instance has no CIU-declared name to call the reference's shared service by | High | FIXED — ciu-P31 shipped SPEC S16.1a: a new OPTIONAL alias-keyed `[ciu.instance.shared_infra.ref_services.<alias>]` table + `--shared-infra-ref-services ALIAS[,ALIAS=REF_SERVICE]`, deriving the reference's qualified container name from the REFERENCE's OWN rendered config (read-only, environ-isolated), authenticating it against live Docker before writing this instance's `[topology.services.<alias>]` block, and re-verifying before any join-time connect. Shipped shape deliberately differs from the filing: `services` (the JOINER's own containers) and `ref_projects` (the REFERENCE's projects) are NOT paired, so `services[*].aliases` could only ever have addressed the joiner's own copy of a service — the S12 reservation is withdrawn (see detail) |
| CIU-53 | `dev.resolve_repo_root` (consumed by `ciu dev`/`ciu worktree *`) checked ambient `REPO_ROOT` before `--define-root` — the REVERSE of SPEC S1.1's own documented order, i.e. the code violated its own documented contract; live-reproduced: standing inside a real ciu-managed repo with no `--define-root`, a sibling checkout's ambient `REPO_ROOT` silently won over deriving from cwd (CIU-41 masked-default hazard, one level up, for the resolver that picks WHICH repo destructive verbs operate on) | High | FIXED — ciu-P32: `--define-root` now always wins outright (no consistency check); otherwise CIU derives by walking up from cwd, and a successful derivation that disagrees with a pre-set `REPO_ROOT` REFUSES (`[S1.1]`-tagged, naming both paths + three remedies) instead of silently preferring either value — this resolver feeds destructive verbs (`worktree rm`, `branches -y`, `clean`), so a masked default is worse than a hard stop, unlike `env generate`'s warn-and-proceed identity tuple (a fresh file is about to be written anyway). Walk-up-finds-nothing still falls back to ambient `REPO_ROOT`, unchanged. All ~8 `cli.py` call sites verified to propagate the refusal as a clean `[ERROR] ...` + non-zero exit. SPEC.md/CONFIG.md/CIU.md/DESIGN-GUIDE.md corrected; `--help` names the hazard (see detail) |
| CIU-54 | 8 `cli.py` call sites (the `--host` remote branches of `render`/`up`/`down`/`health`, `up --layout`, `layouts`, `host-secrets`, `ssh`) resolve `repo_root` via a bare `os.environ.get("REPO_ROOT", Path.cwd())`, with NO `--define-root` consideration and NO walk-up at all — a separate, larger resolution strategy from `dev.resolve_repo_root`, closer to `deploy.py`'s own resolver, not closed by CIU-53 | Medium | FIXED — ciu-P45: all 8 sites now route through a new `_resolve_repo_root_deploy()`/`deploy.resolve_repo_root` (candidate (a); none of the 8 accepted `--define-root` at all, confirming the design pass's own precondition), the SAME resolver each verb's own local/profile branch already uses, via a new `_extract_define_root()` that consumes the flag before any per-site parser or `_parse_layout_argv`'s forbidden-flag guard sees it (`allow_abbrev=False`, so ciu-P29's pinned `--d`/`--r` abbreviation tests are unaffected). **Breaking**: no cwd fallback — ambient `REPO_ROOT` or `--define-root` is now REQUIRED; nil blast radius inside this monorepo (no shipped script relies on the old cwd fallback), `docs/CONSUMERS.md` #19 carries the migration note, `docs/SPEC.md` S1.1a documents the two-resolver split. Full scope landed, no subset deferral — see detail |
| CIU-55 | No per-lane gate invocation timing is measured or persisted anywhere — a controller deciding whether to run full R1+R2 rigor before merging, or defer R2 and merge provisionally, has no data and must guess | Medium | RETRIAGED 2026-08-31 -> run-gate RG-27 (`run-gate-project/KNOWN_ISSUES_TODO_BACKLOG.md`); this entry kept as a pointer, see detail |
| CIU-56 | The 100% gate's coverage of `src/ciu/hook_templates/post_compose_db.py` is SCHEDULING LUCK, not measurement: a hook module loaded the way CIU actually loads hooks (`hooks_runner._load_hook_module`, `spec_from_file_location` under a synthetic non-`ciu` module name) is not measured by `--cov=ciu` at all unless the SAME file was also imported normally in that worker process. Under `-n auto --dist load`, xdist splits `test_ciu_scaffold_hooks.py` across workers, so the shipped template's `run()` body is sometimes measured and sometimes not — the gate flips to 99.85% on any change to the suite's test COUNT, with zero source changes | High | FIXED — `run-ciu-tests.py` now runs `-n auto --dist loadfile`, keeping every test file's functions on one worker; verified 100.00% coverage across 5 consecutive runs with zero flips. The module-level-import half of the proposed fix was not additionally applied — `--dist loadfile` alone closed it (see detail) |
| CIU-57 | `tests/conftest.py`'s autouse ambient-env-scrub fixture (ciu-P13) never included `CIU_KSM`, despite CHANGES.md's own history recording multiple prior one-off `CIU_KSM=off` pins scattered across individual test fixtures to work around exactly this class of leak — local patches on individual flakes, never a fix of the shared fixture's actual coverage | Medium | FIXED — `CIU_KSM` added to `_AMBIENT_ENV_VARS`. Live-caught while investigating CIU-56: `test_absolute_governance_ksm_path_is_preserved_in_overlay` (`test_ciu_composefile_branch109.py`) intermittently failed `KeyError: 'volumes'` under `--dist loadfile` because `governance.resolve_ksm_optin` reads `CIU_KSM` fresh on every call and the test never pins it; a contaminated/leftover value silently changes which branch `composefile.generate_overlay` takes. No raw (non-monkeypatch) `os.environ["CIU_KSM"]` assignment or ambient shell value was found as the exact source — the fix closes the class regardless of the precise vector, matching the existing pattern for the other 6 scrubbed vars (see detail) |
| CIU-58 | Multiple tests build their fixture tree via `shutil.copytree` FROM the real, checked-in `test-repo/` directory (a SHARED, on-disk, non-per-test-isolated source) rather than from a synthetic/generated source — a concurrent xdist worker rendering into (or otherwise mutating) that same shared source directory races the `copytree` read, observed as a `shutil.copytree`/`os.scandir` failure over entries that include unexpected generated artifacts (`ciu.compose.yml`, `__pycache__`) alongside the template files | Medium | FIXED 2026-09-08 by **ciu-P51**, together with CIU-91 (read that row for the lock mechanism and for why `pytest.mark.xdist_group` could not be used). This row's own ask was the ENUMERATION — every consumer of a shared, non-`tmp_path` `test-repo/` path, not just the two files already known to collide. Full audit of all 11 test files mentioning `test-repo`/`TEST_REPO`, with the verdict for each: **WRITERS (mutate in place, now `LOCK_EX`)** — `test_ciu_test_repo.py`, 7 tests (`test_bootstrap_workspace_env_generates_env_file`, `test_render_global_and_stack_configs`, `test_app_config_full_pipeline_runs_under_dry_run`, `test_app_config_secrets_list`, `test_deploy_profiles_and_phases_match_spec`, `test_shipped_profiles_filter_flags_and_deduplicate_extra_stacks`, `test_workers_stack_configfile_fans_out_and_dev_profile`) — `_bootstrap` writes `test-repo/ciu.env` and the renders create/`_clean_stack_artifacts`-unlink `ciu.toml`/`ciu.toml.j2`/`ciu.compose.yml`/`.ciu/`/`vol-*` in the committed stacks. **DIRECTORY-WALKING READERS (now `LOCK_SH`)** — `test_ciu_render_selection_context.py`'s `_add_stack`/`_identity_probe_stack` (4 tests; the confirmed CIU-91 victim, and the one `copytree` with NO `ignore` filter at all); `test_spec_contracts.py`'s `add_stack`/`build_repo` (module-level mark, 78 tests); `test_ciu_identity_cutover_ciu75.py`'s `verb_repo` fixture (6 consumers, locked via the fixture since a fixture cannot carry a mark); `test_ciu_test_repo.py::test_deploy_render_all_configs_respects_phases`, which `copytree`s the WHOLE `test-repo/` tree including `ciu.env` (marked reader, not writer — it works entirely in `tmp_path` afterwards). Note that `test_spec_contracts.py` and `test_ciu_identity_cutover_ciu75.py` DO pass an `ignore=` callback that drops `ciu.toml`/`ciu.compose.yml`/`.ciu`/`__pycache__`/`vol-*` — but NOT `ciu.toml.j2`, which `_clean_stack_artifacts` also unlinks and which a prior render auto-creates, so both were genuinely racy on that one file even though they looked filtered. **NOT RACY, deliberately unmarked** — `test_hook_interfaces.py`, `test_ciu_shipped_hook_contracts.py`, `test_ciu_templates.py` and `test_ciu_test_repo.py::test_test_repo_exists`/`test_detects_standalone_root` read only COMMITTED paths (`ciu.defaults.toml.j2`, `config.toml.j2`, `pre_compose_app.py`, `post_compose_vault.py`, `ciu.global.defaults.toml.j2`, `files/demo-ca.pem`, `standalone/project/`) that no writer ever unlinks, via point `read_text`/`exists` calls rather than a directory walk — there is no TOCTOU window to close; `test_ciu_provisioning_ciu70_probe_container.py`, `test_ciu_deploy_actions.py` and `test_ciu_composefile.py` only MENTION `test-repo` in comments and never touch it. **The heavier fix this row proposed — (a) one pristine per-session copy, or (b) a synthetic fixture tree — was deliberately NOT done** (out of ciu-P51's scope by its own contract): the lock closes the confirmed TOCTOU mechanism and every same-shape collision the enumeration above found, so it is a complete fix for the class as currently understood rather than a stopgap. The one hazard it does NOT cover is the one this row already named as speculative — a NON-TEST process (an interactively-run `ciu` command against this same tree) mutating it concurrently; the lockfile is keyed by the resolved `test-repo/` path rather than per-run, so two concurrent pytest runs against the same checkout DO serialize, but a bare `ciu` invocation takes no such lock. Original filing follows: found live while stress-testing the CIU-56/CIU-57 fixes (2026-08-25), not caused by either; not investigated further — a structurally different, likely broader test-fixture-isolation problem across the suite, out of scope for this wave. A future package should enumerate every `copytree`/direct-read use of `test-repo/` (or any other shared non-tmp_path source) and either isolate a pristine copy once per session (not per test) or generate the fixture tree synthetically per test. **Review-added facts (ciu-P26 reviewer):** 9 test files read `test-repo/`, 3 via `copytree` — CIU-56's `--dist loadfile` fix removes only SAME-file races, cross-file concurrent access remains possible, so it likely makes this rarer without closing it; the directory currently holds gitignored, accumulating residue (`applications/app-config/ciu.compose.yml` + two `__pycache__` dirs) that is NOT tracked fixture content, so the race surface drifts between a fresh clone/CI and a developer machine — a cheap partial mitigation (render into `tmp_path`, or clean the residue) shrinks the surface without the full audit |
| CIU-59 | `os.environ.get("DEVCONTAINER_NAME") or os.environ.get("HOSTNAME", "")` is duplicated FOUR times with no factored helper — three pre-existing in `workspace_env.py` (`:598`, `:742`, `:964`) and a fourth added by ciu-P26 (`worktree.py:395`) | Low | FIXED — ciu-P44. `workspace_env.detect_devcontainer_name()` factored in, right before its first call site (`_detect_host_mdt_tmp`); all four sites (`_detect_host_mdt_tmp`, `_connect_devcontainer_to_network`, `generate_ciu_env`'s `ciu env print` report row, `worktree._host_identity`) now call it. Verified the fourth site's line-number drift the row flagged ("verify yourself, this may have drifted") — actual lines at fix time were `:697`/`:834`/`:1445` and `worktree.py:395`, not the row's `:598`/`:742`/`:964`. One real semantic difference found while verifying "matches semantically" (the row's own caveat): the THIRD site (`generate_ciu_env`) used a nested `os.environ.get("DEVCONTAINER_NAME", os.environ.get("HOSTNAME", ""))`, which returns an explicitly-empty `DEVCONTAINER_NAME` verbatim (key present, so the nested default never applies) rather than falling through to `HOSTNAME` the way the other three sites' `or`-form already did — the helper standardizes on the majority `or` shape, so an explicitly-empty `DEVCONTAINER_NAME` now falls through to `HOSTNAME` at that site too (documented in the helper's own docstring as a deliberate fix, not an incidental behavior change). `worktree._host_identity`'s own `or "unknown-host"` final fallback (not shared by the other three) is preserved as that call site's own addition. Tests: four new direct unit tests in `test_ciu_workspace_env_branch106.py` (`detect_devcontainer_name` prefers the container name / falls back to `HOSTNAME` / treats an explicit empty value as absent — the semantic-fix regression proof / empty when neither is set); the three pre-existing `_host_identity` tests in `test_ciu_worktree_lease.py` continue to cover the refactored call site's two main branches plus the never-empty-holder fallback unchanged |
| CIU-60 | Jinja TEMPLATE rendering's `env` context is still raw ambient `os.environ` (S3.2) — hooks got the safe treatment in S9.3, templates never did, so a shell that once sourced a sibling checkout's `ciu.env` renders THAT checkout's `PHYSICAL_REPO_ROOT` into a bind mount, silently. The level below CIU-53 (which repo a verb acts on): facts ABOUT the already-discovered workspace | High | FIXED — ciu-P33: `ciu env generate` now upserts a CIU-owned `[ciu.instance.generated]` table (six snake_case keys, from the SAME in-memory values it writes to `ciu.env`) into the gitignored per-checkout overlay `ciu.global.worktree.toml.j2`, so templates read them as `{{ ciu.instance.generated.* }}` through the merge `render_global_chain` ALREADY performs — no bespoke Jinja global (that proposal was rejected by the operator as a new invisible-variable hazard), a real `cat`-able file behind every value, and NOT gated on an S16 record so the primary checkout is covered too. Text-level surgical block replace, never a `tomllib`+`tomli_w` full-file round-trip: operator comments/formatting/unrelated tables survive byte for byte. Shipped with the same conversation's two QOL asks: `ciu env print` (`eval "$(ciu env print)"` — named `print`, never `apply`/`source`, because a subprocess cannot mutate its parent shell) and `ciu clean --vanilla` (additive; plain `clean` still leaves `ciu.global.toml`/`ciu.env`/the overlay untouched) — see detail |
| CIU-61 | `ciu init`'s `_GITIGNORE_ENTRIES` (`scaffold.py`) writes only 4 entries — `ciu.env`, `ciu.global.toml`, `**/.ciu/`, `**/ciu.compose.yml` — and omits `ciu.global.worktree.toml.j2`, which CIU's own published `.gitignored.ciu` sample rules DO list. Harmless until CIU-60; now that `ciu env generate` upserts `[ciu.instance.generated]` into that file on every run, a freshly scaffolded consumer repo gains an untracked, machine-specific file (host paths, instance id) that a developer can commit by accident. `ciu.worktree-instance.json` and `**/ciu.toml`/`**/ciu.toml.j2` are missing from the same list for the same reason | Medium | FIXED — ciu-P44. Read both files fully before deciding, per the row's own instruction, and found `.gitignored.ciu` ITSELF had a real bug the row's premise assumed away: it wrongly listed `ciu.global.toml.j2` and `**/ciu.toml.j2` as gitignored, contradicting SPEC S3.1a/CIU-8 (both are COMMITTED, hand-authored sparse override templates, never auto-created — the exact class `ciu.global.defaults.toml.j2`'s override sits beside) and contradicting ciu's OWN `.gitignore` in this repo, which already gets this right with an explicit callout comment. Blindly deriving `_GITIGNORE_ENTRIES` from the old `.gitignored.ciu` would therefore have shipped a WORSE bug (a scaffolded consumer's `ciu init` gitignoring operator-authored config it should track) than the one being fixed. Mechanism: `.gitignored.ciu` corrected first (removed the two wrongly-ignored template patterns, added an explanatory callout mirroring `.gitignore`'s own), THEN `_GITIGNORE_ENTRIES` reconciled against the corrected file — three real entries added (`ciu.worktree-instance.json`, `ciu.global.worktree.toml.j2`, `**/ciu.toml`), `ciu.global.toml.j2`/`**/ciu.toml.j2` deliberately NOT added (pinned by name in a dedicated test). `_GITIGNORE_ENTRIES` stays the hand-maintained runtime source (it ships inside the wheel and must not depend on a repo-root file existing post-install); `.gitignored.ciu` stays the documentation source; `tests/test_init_scaffolding.py::test_gitignore_entries_match_gitignored_ciu_sample` parses `.gitignored.ciu`'s real patterns and asserts the two sets are IDENTICAL (both directions — also catches a pattern added to `_GITIGNORE_ENTRIES` first), so this is a TESTED reconciliation, not a rederivation, closing the drift mechanically without a runtime coupling. `test_gitignore_entries_omit_the_committed_override_templates` pins the exclusion by name. `test_gitignore_fully_satisfied_appends_nothing`'s pre-seeded fixture updated to the 7-entry list. SPEC S19 updated |

| CIU-62 | A `ciu.env`-reading `except` clause not covering `UnicodeDecodeError` (a `ValueError` subclass, NOT an `OSError` subclass — `WorkspaceEnvError` is a *different* `ValueError` subclass, so neither name catches it) is a CLASS across this codebase, not one site: 6 sites, 4 distinct clause shapes, 3 gap profiles, across two subsystems (`worktree.py`, `deploy.py`) | Medium | FIXED — ciu-P41 (see the **FIXED — ciu-P41** paragraph at the end of this cell; the filed site-by-site analysis is kept above it because it is the map the fix was built from). Originally found by ciu-P33's second review round while applying `(OSError, WorkspaceEnvError)` to `cli._env_print` and discovering it left the non-UTF-8 case open (`_env_print` closed it by naming `UnicodeDecodeError` explicitly). The reviewer's own class-wide grep, before recommending any fix, found: **`worktree.py:1144`, `:1239`, `:3866`** — bare `except OSError` — **malformed entry AND non-UTF-8 both escape, strictly worse than the originally-filed site since the COMMON case (a malformed entry) fails, not just the exotic byte**; **`worktree.py:4271`** (the originally-filed site, S16.3's `_resolve_budget_candidates`) **+ `deploy.py:1886`** — `(OSError, WorkspaceEnvError)` / `(WorkspaceEnvError, OSError)` — miss non-UTF-8 only; **`deploy.py:2842`** — bare `except WorkspaceEnvError` — misses OSError AND non-UTF-8, **and swallows the exception to return `""`, so widening it changes what "no network" means — a design decision, not a token**; **`worktree.py:2888`, `:3252`** — `(OSError, ValueError)` — already correct, possibly by accident (a bare `ValueError` also catches `UnicodeDecodeError` since it's a subclass, but is broader than necessary and could mask an unrelated bug). Severity raised Low→Medium given three sites fail on the COMMON malformed-entry case, not just the rare non-UTF-8 byte. Fixing this properly needs a test per site under this repo's 100%-coverage gate — a small package, not a one-line patch. **FIXED — ciu-P41**: line numbers had all moved, so every site was re-derived by grepping the clause shapes. SEVEN narrow sites (not the six filed) now name `(OSError, UnicodeDecodeError, WorkspaceEnvError)`, matching `cli.py:805`'s shipped ordering: `worktree.py`'s `_preflight_shared_infra_for_add` + `connect_shared_infra_after_up` (S16.1) + `_clean_in` (S16) + `_resolve_budget_candidates` (S16.3), `deploy.py`'s `_workspace_identity`, and — found by the P41 reviewer, NOT in this entry's own list — `engine.py`'s S3.12 hook-identity read, the REAL-RUN twin of `_workspace_identity` building the same two `HookContext` fields, where a non-UTF-8 `ciu.env` crashed `ciu up` at STEP 12 while `ciu check` degraded cleanly on the same file; both now degrade to `{}` identically, since a preflight seeing an identity its own `run()` will not is the divergence S3.12/CIU-44 exists to prevent. `worktree.py:2888`/`:3252`'s `(OSError, ValueError)` left alone as this entry advises; `engine.py:1338`'s `except WorkspaceEnvError: raise` is NOT this class of defect (it re-raises, swallowing nothing) and is untouched. `deploy.py`'s `_workspace_identity_network` was the flagged DESIGN decision and was taken deliberately, not widened: an ABSENT `ciu.env` still means "no identity network" (legitimate — `ciu env generate` was never run) and stays green, but a PRESENT-but-unreadable one now raises and `action_clean` reports `workspace identity network unresolvable (S6.4a)` and fails the clean. Folding indeterminacy into `""` dropped the network from the removal pass AND from the S6.4a clause-5 survivor check in one move, so an instance clean could announce the zero-objects invariant satisfied over its own surviving network — the exact leak S6.4a was written to end, and the opposite of what its sibling volume/network/container enumerations already do (review B3: "never fold 'could not enumerate' into 'nothing to remove'"). SPEC S6.4a clause 1 rewritten. 13 tests, each driving a REAL malformed / non-UTF-8 `ciu.env` rather than a monkeypatched raiser, so each proves the exception type the shipped reader actually produces; the legitimate absent-file state is constructed as its own test so this cannot become a superset refusal. `test_identity_env_parse_failure_reads_as_no_network` asserted the pre-fix contract verbatim and was replaced by three tests encoding the new one. Controlled wrong implementation verified by hand on the `engine.py` site: restoring `(WorkspaceEnvError, OSError)` fails the non-UTF-8 case and passes the malformed-entry case — exactly the gap profile this entry attributes to that clause shape. Review addendum: the two HookContext identity sites (`deploy._workspace_identity`, `engine`'s STEP-12 read) KEEP their `{}` degradation — that symmetry is what stops a preflight seeing an identity its own `run()` will not — but they no longer do it SILENTLY: both now warn, naming the unreadable file and the `ciu env generate` repair. The deploy-side warning goes to STDERR, not through `warn()`, because `warn()` writes to stdout and `ciu check --json` (S13.4a) may put only the JSON document there; `engine`'s stays on stdout, its own idiom, having no machine-readable stdout channel to protect. **The stricter variant — both sites raise, or `HookContext` grows a third `identity_unreadable` state — is filed as CIU-80, which records that the two sites must change as a PAIR** |
| CIU-63 | `lint_graph` (`provisioning.py:134-156`) treats every `requires` entry as a plain string that must appear in SOME stack's `provides` array, regardless of ref kind — including `stack:<name>:healthy\|completed`, which is actually resolved by an entirely different mechanism (`_probe_stack`, live `docker inspect`, called only during a real `ciu up`/`--live` check) and never by reading any `provides` declaration. Live-reproduced against a real dstdns checkout (2026-08-26, ciu v8 design session): `_probe_stack` correctly returns `satisfied=True` for `stack:infra/vault:healthy` and `stack:infra/db-init:completed` against the checkout's own live containers, yet `ciu check` (both with and without `--live`) refuses BOTH with `[ERROR] ... requires 'stack:X:...' but nobody provides it` until the referenced stack redundantly self-declares `provides = ["stack:X:..."]` — a declaration `_probe_stack` never reads, added purely to satisfy the unrelated static string-matcher. No comment, SPEC section, or `--help` text anywhere documents that a `stack:*` ref needs this self-declaration; a consumer discovers it only by hitting the refusal and reading `lint_graph`'s source, exactly the kind of gap CIU-45's own "grep the mechanism before trusting the claim" lesson was about — except this direction: the mechanism to express the dependency already exists and works, but the tool's own static validator doesn't know it's the one that resolves this ref kind | Medium | FIXED — ciu-P39: shape (b) implemented, not (a). `lint_graph`'s requires-satisfied pass now recognizes a `stack:<path>:healthy|completed` ref via the same `_STACK_RE` match and `_resolve_declared_stack_path` resolution the cycle-detection pass already used, and treats it as satisfied whenever it resolves to a real declared stack -- no `provides` self-declaration required or read. Every other ref kind, and a `stack:*` ref that does not resolve to a real declared stack, keep the exact prior behavior. (a)'s minimal doc-only fix was not taken: (b) removes the redundancy at its source instead of documenting around it, since nothing about a `stack:*` ref's truth ever depended on any `provides` array to begin with. `docs/SPEC.md` S13.2/S13.3 updated; `ciu check --help`/`ciu --help` were checked and carry no ref-kind list to correct. 6 new tests in `test_ciu_provisioning.py` (positive: real stack, no self-declared provides, in `:healthy`/`:completed`/bare-selector form; negative: a non-resolving selector, an ambiguous selector, and a non-stack ref, all still error) |
| CIU-64 | `ciu check` — including a hook's `validate_config()` (S9.5) — runs only on the explicit `ciu check` verb, never as part of `ciu up`'s own preflight, despite being documented as genuinely side-effect-free (`run()` is never invoked by check). An operator who deploys directly via `ciu up` without a separate `ciu check` first gets no benefit from either the graph lint or any hook's static validation — the exact "relies on someone remembering" shape this tool's own `--check-env`/`validate_config` machinery exists to eliminate elsewhere | Low | FIXED — ciu-P41: implemented as proposed, and specified as new **SPEC S13.4c**. `deploy.check_preflight()` runs `action_check(..., live=False)` and raises `ValueError` on a non-zero return, which `engine._exit_code_for` maps to exit 2 — the same class and shape as the `[S7.x]` provisioning-graph refusal it was modelled on. Wired into BOTH of `_run`'s preflight blocks (the real one and the `--dry-run` one), reusing the SAME `rendered` selection the deploy preflights already computed, so there is one render, not two. Three placement decisions, each recorded because they were judgment calls: it runs FIRST among the preflights (an operator with a config defect gets one complete S13.4a report rather than being stopped by whichever narrower check fires first); it runs under `--dry-run` too (a dry run exists to find exactly this class of defect, and the check is side-effect-free either way); and `--skip-check` ANNOUNCES itself with a `[WARN]` naming what was skipped, because a silently skipped gate is a gate that is not there. WARN-severity findings (CIU-65) never reach the refusal — they print as `note: [WARN] …` and the deploy proceeds. **NOT covered: `ciu up --dir <stack>`** (single-stack mode) — the preflight sits in the multi-stack `deploy_needs_preflight` block where every other preflight lives; extending it is a separate question about a different code path, flagged rather than done silently. Docs (S9.5 and CONSUMERS §14 both asserted `validate_config` is called "**never** during `ciu up`", now false): SPEC S9.5 + new S13.4c, README feature 7, CONSUMERS §14, `ciu up --help`, CHANGES.md. 7 end-to-end tests driving `deploy.main()` through a REAL `check_preflight` and a REAL `validate_config` hook. Controlled wrong implementation: `test_skip_check_defaults_to_off` fails if `--skip-check` were ever defaulted on |
| CIU-65 | `validate_config(config, ctx) -> list[str]` (S9.5) returns a bare list of strings with no severity — every hook author's finding is implicitly the same weight, and there is no way for a finding to be "worth knowing" without also being "must block". ciu already has the exact severity vocabulary this needs and doesn't reuse: `warn_policy.py`'s `ciu.exit_on` (`WARN`/`ERROR`/`NEVER`) and `should_exit_on(severity, ...)`, used elsewhere in this same codebase for exactly this WARN-vs-ERROR distinction. The shipped reference hook (`src/ciu/hook_templates/post_compose_db.py::validate_config`) returns a flat `list[str]` today, so this is the actual current shape, not a hypothetical | Low | FIXED — ciu-P41. Filed from `dstdns/vbpub@ciu/docs/V8-REALIZATION-GRAPH.md` (operator directive: "non-empty list[str] should be typed so we have cases of WARN vs ERROR findings... we already have a enum setting that controls behaviour"). Implemented in SPEC S9.5 as the tuple form, not a `Finding` dataclass: a finding is either a bare message string (`ERROR`, unchanged — no existing hook changes weight) or a 2-element `tuple` **or `list`** `(severity, message)`. Lists are accepted deliberately: a hook assembling findings from JSON or a comprehension produces lists, and refusing them would be a trap with no safety value. `deploy.classify_hook_finding()` is the classifier; WARN routes to `report.note` (tagged `[WARN]`, and `note()` gained a `hook=` kwarg so a WARN names its hook exactly as an ERROR does), ERROR to `report.fail`, unchanged. **Severity-string strictness (the decision):** `str(v).strip().upper()` — the SAME normalization `warn_policy._validate_exit_on` already applies to this exact vocabulary — matched against exactly `{WARN, ERROR}`. An unrecognized severity is REFUSED as its own ERROR finding naming the accepted values, never defaulted in EITHER direction: defaulting to ERROR would merely be noisy, but defaulting to WARN (or accepting anything truthy as WARN) would let a typo — `"warning"`, `"Error!"` — silently downgrade a blocking finding to an advisory note, a masked default whose runs look identical to healthy ones. `NEVER` is deliberately EXCLUDED from the finding vocabulary (it is an `exit_on` *threshold*, "abort at nothing", not a property a finding can have) and is refused like any other unknown value, with its own test. **DECISION, do not "fix" this back in:** routing is deliberately NOT wired through `should_exit_on`/`ciu.exit_on`/`$CIU_EXIT_ON`, contrary to this entry's own original proposal. `_CheckReport`'s `.fail`/`.note` split IS the severity mechanism for `ciu check`; keying it off ambient config would make the same config with the same hooks produce a DIFFERENT machine-readable `--json` verdict depending on shell state — the exact ambient-state coupling S9.3/CIU-41 removed from hooks in the first place. `ciu.exit_on` governs CIU's own runtime warn sites (DESIGN-NOTES D6), not a hook's static findings. Independently reviewed and endorsed at the ciu-P41 review round; stated in SPEC S9.5 and CONSUMERS §14 as well as here. 11 tests covering both shapes, case/whitespace normalization, list-vs-tuple, the refused unknown severity, `NEVER` specifically, a wrong-length sequence still failing closed, the reworded contract-violation message, and the classifier's own unit table. The shipped reference hook (`hook_templates/post_compose_db.py`) still returns a flat `list[str]` — still correct and still blocking; demonstrating a WARN there would force a `template_revision` bump and was deliberately left out |
| CIU-66 | `deploy.container_name(config, service_name)` (`src/ciu/deploy.py:162-174`) computes `f"{project}-{env_tag}-{service_name}"` — no stack identifier anywhere in its inputs or output — and no code path in ciu checks whether two DIFFERENT stacks in the same deployment declare the same `service_name`. Confirmed by reading the function's signature and by grepping ciu's source for any cross-stack service-name uniqueness check: none exists. Two stacks both naming a service `postgres` (or `redis`, or any other generic name a stack author might independently pick) would compute the IDENTICAL `container_name`, which Docker refuses as a hard duplicate — not the softer DNS-alias ambiguity CIU-51 already tracks, a deploy-time failure. **Currently latent, not live**: grepped every `name = "..."` service declaration across dstdns's own active stacks (2026-08-26) and found no current duplicate (authentik shares db-core's single `postgres` instance via its own database/schema — `infra/authentik/ciu.defaults.toml.j2:56` — rather than declaring a second `postgres` service, so today's dstdns deployment does not trigger this). The gap is structural, not hypothetical: nothing in ciu guards against the NEXT stack that reuses a common name. **CIU-51's own proposed fix does not close this**: its `qname()` example derives from the same `{project}-{env_tag}-...` identity `container_name()` already uses, with no stack parameter added — a stack-name collision would survive CIU-51 being fully shipped exactly as currently drafted | Medium | OPEN — BLOCKED (ciu-P41) — see the **BLOCKED** paragraph at the end of this cell for the established blast radius and the concrete next step. Filed from `dstdns/vbpub@ciu/docs/V8-REALIZATION-GRAPH.md` (operator-proposed fix, 2026-08-26, on spotting the gap): fold the declaring stack's own name into the identity — `container_name()`/`qname()` become `f"{project}-{env_tag}-{stack_name}-{service_name}"`, i.e. `<project>-<instance_id>-<stack-name>-<service>[-<replica>]`. This is the SAME shape as `CIU-V8-TESTING-GATE-PROPOSAL.md` §1.15's `<stack>.<service>` compound identifier, so the fix should land as one change to CIU-51's `qname()` signature (adding a required `stack` argument) rather than a separate primitive — otherwise v8 ships two independent stack-qualification schemes, one for config addressing and one for container naming, that could drift from each other. Cross-reference CIU-51 (which this refines) and CIU-50 (the `instance_id` rename touches the same identity tuple). **BLOCKED — ciu-P41 attempted this and stopped; blast radius established, endorsed at review, no code changed.** The proposed fix CANNOT land as a `container_name()` signature change, and landing it as one would be destructive rather than merely incomplete. **`container_name()` does not name anything.** It MIRRORS a convention that CONSUMER-AUTHORED Jinja compose templates implement literally — `container_name: {{ deploy.project_name }}-{{ deploy.environment_tag }}-{{ <root_key>.<svc>.name }}`, in ciu's own scaffold `src/ciu/templates/stack.compose.yml.j2:7` and in all six `test-repo/` fixtures — and ciu only ever READS the value back: `grep -rn '"container_name"\|'"'"'container_name'"'"'' src/ciu/` returns exactly ONE hit, `deploy.py`'s `definition.get("container_name")` in `resolve_selection_health_containers`. ciu never writes the key. So changing the function alone makes every ciu lookup compute a name no container has, breaking at once: `provisioning.py`'s `_probe_pg`/`_probe_minio` (`pg:`/`minio:` probes), `_stack_container_name` (every `stack:*:healthy\|completed` ref), `worktree.py`'s CIU-52 `--shared-infra-ref-services` resolution, and `deploy.py`'s `run_health_gate` (test-only today). The P41 REVIEWER found FOUR MORE sites that hand-assemble the same `{project}-{env_tag}-{service}` shape without calling `container_name()` at all, and would therefore silently DIVERGE rather than break loudly: **`dev.py:299`, `engine.py:1516`, `deploy_pkg/health.py:265`, `deploy.py:3124`/`:3878`**. **Blocking sub-finding: the new name is not expressible today.** `render_ciu_context` (`deploy_pkg/profiles.py:364`) exposes exactly `selected_profiles` and `deployed_stacks` — there is no "the stack this render belongs to" fact anywhere in the template context, so a consumer template cannot emit `{project}-{env}-{stack}-{service}` even if it wanted to. **CONCRETE NEXT STEP, and it is a small standalone package:** expose a per-stack identity fact in `render_ciu_context` — additive, breaks nothing, and is the prerequisite for BOTH this entry and CIU-51's `qname()`. Do that first, as its own package. Only then is the rest reachable: ciu's own scaffold + all six `test-repo/` compose templates; a migration for every consumer's templates (dstdns has 31) with either a transition where ciu resolves BOTH name shapes or a flag day; a stack qualifier in the `--shared-infra-ref-services alias=service` CLI grammar (a user-facing break, CONSUMERS §8); and the four hand-assembled sites above. Two facts argue for the v8 cut rather than now, and this entry already says both: it is **latent, not live** (no duplicate service name exists in dstdns today), and it "should land as one change to CIU-51's `qname()` signature". Full analysis: `nyxloom-trove/reports/ciu-P41-REPORT.md` item 3 |
| CIU-67 | `deploy.health.timeout` is read for two semantically incompatible purposes with no distinct config key: (1) a Docker `HEALTHCHECK` field — how long ONE probe attempt (`wget`/`vault status`/etc.) may run before that attempt is considered failed, correctly a few seconds; (2) via `resolve_selection_health_containers`'s `default_timeout_s = _seconds(health_cfg.get("timeout", "30s"))` (`deploy.py:1453`), the S7.7 inter-phase health GATE's overall wait budget for a container to transition to `healthy` at all — which needs to be on the order of that container's `start_period` plus several `interval`s (minutes), not one probe's duration. A consumer authoring `[deploy.health].timeout` with only meaning (1) in mind (the field's own shape — interval/timeout/retries/start_period — IS Docker's own HEALTHCHECK syntax, giving no hint it's dual-purposed) silently sets meaning (2) to the same tiny number. Live-reproduced (dstdns, 2026-08-26, D-212): `[deploy.health] timeout = "5s"` (a correct, deliberate value for per-probe Docker timeout, documented inline as tuned for "this host's ~730ms write-await") meant every health-enabled container with no per-service `health_timeout` override got a 5-SECOND overall S7.7 gate budget — `pgadmin` (whose own healthcheck `start_period=240s`, `interval=10s` is equally deliberate) failed the gate on every single fresh deploy, 5 seconds after phase start, despite being on track to become healthy normally within its own declared grace period | Medium | FIXED — ciu-P41: `[deploy.health].gate_timeout` added as the distinct key, specified in SPEC S7.7 and documented in CONFIG.md (the `[deploy.health]` row, the `health_timeout` fallback paragraph, and a pasteable example that shows `timeout` and `gate_timeout` side by side answering different questions). A container's gate budget now resolves most-specific-first: the phase entry's `health_timeout` (the existing escape hatch, untouched and still the winner) → `gate_timeout` → otherwise DERIVED per container by `deploy.derive_gate_budget_s()` from that container's own rendered healthcheck. `resolve_gate_timeout_s()` returns `None` when the key is absent, never `0` — an absent key is not a value, and `None` is what selects the derivation. **DEPARTURE from this entry's proposal, endorsed at review: the derivation is `start_period + retries × interval`, not bare `start_period`.** A container only reports healthy on a successful probe and probes land on `interval` boundaries, so a budget of exactly `start_period` can expire one interval BEFORE the first post-grace probe runs; `start_period + retries × interval` is Docker's own worst case for a container still legitimately converging. Fields the healthcheck omits use Docker's documented defaults (interval 30s, retries 3, start_period 0s) — READ facts about daemon behaviour, not invented numbers — giving `DEFAULT_GATE_BUDGET_S = 90s`; a service declaring no healthcheck gets the same 90s and never waits on it (it classifies `no-healthcheck`, a READY status resolved on the gate's first poll). The live reproduction is pinned verbatim as a test: `timeout = "5s"` beside a service declaring `start_period: 240s, interval: 10s, retries: 3` must resolve to **270s**, not 5s. Note for the record: NO existing test pinned the old `timeout`→gate coupling, which is why the defect shipped. dstdns's 14 explicit `health_timeout` workaround overrides still win and can now be removed |
| CIU-68 | The S7.7 inter-phase health gate — the ONLY mechanism that makes a `stack:*:healthy` provisioning-preflight ref reliable across a phase boundary — is not part of `ciu up`'s default action sequence (`build_action_sequence` returns `["deploy"]` when no action flags are passed; `health_after_phase = "deploy" in actions and "healthcheck" in actions` is therefore `False` unless BOTH `--deploy` and `--healthcheck` are passed explicitly), and neither `--deploy` nor `--healthcheck` appears anywhere in `ciu up --help`'s printed flag list — an operator has no way to discover the flag from the tool itself. Separately, `provisioning_preflight`'s live probe path (`deploy.py:661-679`) calls `provisioning_pkg.probe_ref` exactly once per requirement with zero retry — `_probe_stack` (`provisioning.py:538`) is a single `docker inspect`, so a dependency reported `starting` (not yet converged, but on track) is treated identically to a dependency that will never satisfy. Live-reproduced (dstdns, 2026-08-26, D-212): a bare `ciu up` — the exact command this project's own docs prescribe as the standard bring-up (and, by grep, likely most consumers') — failed a genuinely fresh deploy at phase_2 because `stack:infra/vault:healthy` reported `starting`, one preflight call, no retry, immediate hard stop; vault reported healthy shortly after, unobserved | High | FIXED — ciu-P41 (see the **FIXED — ciu-P41** paragraph at the end of this cell). Filed from the same investigation as CIU-67 (fix these together: CIU-67 makes the gate's timeout correct once enabled; this makes the gate actually run by default and gives the one-shot probe a bounded retry). Proposed: (a) either make `health_after_phase` default `True` whenever any stack in the run declares a `stack:*:healthy\|completed` requirement (self-selecting — a run with no such refs pays nothing), or document `--deploy --healthcheck` prominently in `ciu up --help` and dstdns's own bring-up docs (done as an immediate step, `dstdns@<pending>`) as the correct invocation; (b) give `provisioning_preflight`'s live-probe path a bounded poll (reusing CIU-67's proposed `gate_timeout`/`start_period`-derived budget) instead of one-shot-and-fail specifically for the `starting` case, distinct from a genuinely absent/misconfigured dependency. **FIXED — ciu-P41, BOTH halves (the entry offers (a) as either/or; both were done, since discoverability was independently broken).** Specified in SPEC S7.7 as two new normative blocks. (a) The gate is now SELF-SELECTING: `deploy.selection_stack_health_requirement()` scans the rendered selection and `health_after_phase` turns on whenever any stack declares a `stack:*:healthy\|completed` requirement, announcing the ref responsible; a run with no such ref is unchanged and pays nothing. The computation moved to AFTER `rendered` exists, since the answer is derived from the rendered selection. `--deploy`, `--healthcheck` and `--check` are now listed in `ciu up --help` under a new Actions block regardless. (b) `ProbeResult` gained `retryable: bool = False` — the default keeps every existing construction fail-promptly, which is correct for them — set `True` in exactly the branches meaning "not satisfied YET, but on track", and `provisioning_preflight` polls only those, to `gate_timeout` (or the 90s default) at the gate's own 5s cadence, with ONE shared deadline per phase so ten retryable requirements do not each get a fresh full budget in sequence. **DEPARTURE, endorsed at review: retryability also covers `stack:*:completed` whose container is still RUNNING**, not only `:healthy`/`starting` as this entry proposes — it is the identical mistake in the other terminal (a one-shot job that has not finished yet is not a job that failed), and this entry's own trigger condition names both terminals. Everything else still fails PROMPTLY — absent container, `unhealthy`, non-zero exit, unavailable daemon, unparseable state — because a poll that waited on everything would turn every real misconfiguration into a long silent stall; there is a test asserting the non-retryable path never sleeps at all. A string-sniffing implementation (matching `"starting"` in `result.reason`) was REJECTED as AGENTS.md's "type for behaviour" anti-pattern; the flag is set at the branch that knows the condition. 33 tests in `tests/tests/test_ciu_health_gate_budget.py` (shared with CIU-67), including the self-selecting gate end-to-end through `deploy.main()` for both ref terminals and the bounded poll on a deterministic injected clock. `test_ciu_cli_parser.py`'s per-verb-help leak sentinel changed from `--deploy` to `--stop`: it asserted `--deploy` was ABSENT from `ciu up --help`, which is the exact absence this entry calls a defect |
| CIU-69 | `[ciu.worktree]` is documented as carrying THREE key families — S16.3 `max_concurrent_instances`, S16.9 `lease_ttl_hours`, and S16.7 `exec_targets.<alias>` (CONSUMERS §8; CHANGES "closed four-key grammar") — but `worktree.py:4009 WORKTREE_TABLE_KEYS = frozenset({"max_concurrent_instances", "lease_ttl_hours"})` and `_validate_worktree_table` (`worktree.py:4012-4024`) refuse ANY other key, and that validator runs on `ciu up`'s S16.3 budget path (`resolve_max_concurrent_instances`, `worktree.py:4108-4122`) and its S16.9 lease path (`resolve_lease_ttl_hours`, `worktree.py:4198`) whenever the table is present at all. Source-reproduced 2026-08-30 against `ciu 7.5.1.dev24`: `_validate_worktree_table({"max_concurrent_instances": 3, "exec_targets": {"tester": {...}}})` raises `WorktreeError: [S16.3] unknown key(s) in [ciu.worktree]: exec_targets`. A consumer that follows CONSUMERS §8 and declares an exec target in the same global config that also carries a budget or a lease TTL therefore has EVERY `ciu up` in a managed instance refuse — the two shipped contracts are mutually exclusive inside one table. ciu's own suite never combines them (`tests/tests/test_ciu_worktree.py` declares each family in isolation), which is why it went unnoticed; dstdns declares only `max_concurrent_instances` today | Medium | FIXED — ciu-P36: `WORKTREE_TABLE_KEYS` gains `exec_targets` (`worktree.py:4009`); `test_all_three_families_coexist_in_one_table` (`tests/tests/test_ciu_worktree_lease.py`) declares all three families in ONE `[ciu.worktree]` table, asserting `resolve_max_concurrent_instances`/`resolve_lease_ttl_hours`/`resolve_exec_targets_config` all accept it; controlled wrong implementation verified — removing `exec_targets` from the set fails that test with exactly `[S16.3] unknown key(s) in [ciu.worktree]: exec_targets`. `docs/CONFIG.md`'s `[ciu.worktree]` table and heading updated to name all three keys (was stale at two, flagged then fixed in the same package after review authorized it). Owning SPEC sections: S16.3, S16.7, S16.9 — none needed a text change (no literal key-set enumeration to update) |
| CIU-70 | `_probe_pg` (`src/ciu/provisioning.py:345-383`) and `_probe_minio` (`:386-408`) resolve the container they `docker exec` into as `container_name(config, "postgres")` / `container_name(config, "minio")` — the LITERAL service keys `postgres` and `minio` — and `_probe_pg` additionally runs `psql -U postgres` unconditionally. Nothing in SPEC S13.2's ref-kind table (`pg:role/<name>` → "`psql` → `pg_roles`"; `minio:user/<name>` → `mc admin user info`) or CONFIG.md states that the Postgres/MinIO service must be keyed exactly `postgres`/`minio`, and no config key exists to point the probe elsewhere. Source-confirmed 2026-08-30 (`ciu 7.5.1.dev24`). A consumer whose service is keyed anything else (`postgres_primary`, `pg`, `db`) gets `pg role 'x' not found (rc=1)` — byte-identical to the message for a genuinely missing role — so a correct deployment fails provisioning preflight with a misleading reason; and a consumer running TWO Postgres services keyed `postgres` in different stacks (exactly dstdns's `db-core/postgres` + `skywalking/postgres` situation from CIU-66, which derive the SAME container name) has the probe interrogate whichever container won the name, silently. dstdns happens to key its services `postgres`/`minio` and runs one MinIO, which is why the coupling has never surfaced | Medium | FIXED — ciu-P40 implemented option **(b)**. `probe_ref` takes the requires/provides graph (`stacks=`); `_probe_pg`/`_probe_minio` resolve the container from the stack whose `provides` carries the exact ref, through the existing `_stack_container_name` path, and refuse loudly instead of guessing when nothing provides the ref or when providers resolve to different containers. The graph handed to a probe spans every RENDERED stack (`deploy.provisioning_graph`), not the phase's `selection` — a cross-phase provider is in an earlier phase by construction, and `rendered` is itself selection-scoped per invocation, so the wide graph can never reach an unselected stack. Reason strings now split "container absent/stopped — NOT checked" from "does not exist (query ran, no matching row)" (`psql -tAc` exits 0 on an empty result, so exit 0 is the only status absence honestly follows from) and from "could not be checked (rc=N)". SPEC S13.2 + FEATURES.md updated; controlled wrong implementation reproduced red (`pg role 'api' not found (rc=1)` against `dstdns-dev-postgres`) and green (`pg role 'api' exists` against `dstdns-dev-pg`) — see `nyxloom-trove/reports/ciu-P40-REPORT.md`. NOT fixed by this package, deliberately: `psql -U postgres` is still unconditional (needs a new public config key), and two declared stack paths sharing a final segment still collapse onto one container name (that is CIU-66). Original filing: from the v8 design session (`docs/CIU-V8-TESTING-GATE-PROPOSAL.md` rev 2.0 §4.7/§4.11). In v8 the probe target is a declared fact (a `pg:`/`minio:` ref resolves to the RealizedService whose `provides`/`init_provides` carries it, through the same identity derivation everything else uses), so this entry is the backport-able half: (a) document the naming requirement in S13.2 + `ciu check --help`'s ref-kind list (minimal), or (b) resolve the container from the stack that `provides` the ref — the provider is already known to `lint_graph` — instead of a literal name, and make the reason string distinguish "container absent" (docker exec `No such container`) from "role/user absent". Controlled wrong implementation: a fixture with the Postgres service keyed `pg` and a `pg:role/x` ref must fail today with `not found (rc=1)` and pass after (b) with the role actually checked. Owning SPEC section: S13.2 |
| CIU-71 | A stack's relative `build.context` (e.g. `infra/mock-targets/ciu.defaults.toml.j2`'s `build_context = "."`) resolves against the COMPOSE FILE's own directory, not the repo root, because `ciu` never invokes `docker compose` with `--project-directory <repo-root>` — grepped the installed `ciu` package's own source, no such flag exists at any `docker compose` call site. Live-reproduced (dstdns-P147b, 2026-08-30, `ciu 7.5.1`, first-ever bring-up of `infra/mock-targets` — the ONLY stack in that consumer repo with a `build:` section at all, so no prior stack ever exercised this path): `ciu up --dir infra/mock-targets` failed `resolve : lstat .../infra/mock-targets/tests: no such file or directory`, because the stack's Dockerfile `COPY`s repo-root-relative paths (`tests/fixtures/mock_data`) that only resolve if `.` means the repo root, which it does not under Compose's own default | Medium | FIXED — ciu-P37: `execute_docker_compose_with_logs` (the ONE function both native `up` and `--shipped` call) and `reset_service`'s `down` construction both now require `repo_root` and pass `--project-directory <repo_root>`; fix (a) from this row's own proposal, chosen as prescribed rather than (b). New `tests/tests/test_ciu_compose_project_directory.py` reproduces the live failure mode with a real Dockerfile/COPY/build.context fixture and a confirmed-real controlled-wrong-implementation revert. Independent adversarial review ran a live `docker compose` acceptance probe confirming the mechanism itself, then required three documentation corrections (S8.1a, README.md, CONSUMERS.md #18): `dockerfile:` moves with `context:` (Compose resolves it relative to context, not `--project-directory` directly — live-confirmed: `failed to read dockerfile: open Dockerfile: no such file or directory` without it); the claim that CIU's other paths are already repo-root-relative was INVERTED — hostdirs, ASK_FILE secrets, and configfile schema/template paths all resolve stack-dir-relative, confirmed by reading `engine.py`/`materialize.py`/`composefile.py`; and `--project-directory` also relocates bare `.env` lookup (live-confirmed), accepted as correct behavior rather than compensated for with a second `--env-file` flag, since CIU itself never relies on bare `.env`. See `nyxloom-trove/reports/ciu-P37-REPORT.md` for the verbatim gate verdict and live probe output. |
| CIU-74 | `render_jinja2_text` (`src/ciu/config_model.py:386-397`) builds `jinja2.Template(text)` with the library-default `Undefined`, so a mistyped LEAF key renders as the empty string with no error. Live-reproduced 2026-08-30 (`ciu 7.5.1.dev24`): `{{ deploy.project_name }}-{{ deploy.environment_tg }}-postgres` against an ordinary `[deploy]` context renders `dstdns--postgres`; only the same typo one level deeper (`{{ deploy.health.timeout }}` with no `[deploy.health]` table) raises — which is the sole case SPEC S3.12 / S7.5b's "fails loudly (Jinja `UndefinedError`) rather than silently" promise actually covers. dstdns's 19 stack `ciu.compose.yml.j2` templates assemble container names, network names and labels by hand from `deploy.project_name` / `deploy.environment_tag` / `deploy.network_name` (70 / 68 / 59 references), so one dropped letter yields a syntactically valid compose file that joins the wrong network or names a container `dstdns--postgres`, caught only if something downstream happens to fail. The same default governs the compose renders at `composefile.py:287` and `:973` and every S3.2 TOML-template render | Medium | FIXED — ciu-P38 (`8416ce93`): `render_jinja2_text` now builds `jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True).from_string(text)`, exactly the proposal above. The S7.5b interaction is resolved the honest-shape way: `ciu.instances` is now an ALWAYS-PRESENT mapping (defaulting to `{}`) in every context-assembly site that merges the `ciu` table in (`config_model._make_render_context`, `composefile.render_compose`, `composefile.render_configfiles`), so `'api' in ciu.instances` keeps working with no fan-out declared — `ciu.selected_profiles`/`ciu.deployed_stacks` keep their existing, deliberately opposite, fail-loud-when-absent contract unchanged. Both oracles pass: the `dstdns--postgres` repro now raises naming `environment_tg`; a controlled-wrong-implementation test (bare `jinja2.Template(...)`) confirms it still silently renders `dstdns--postgres`, proving the strict test exercises the fix. SPEC S3.2 / S7.5d, CONSUMERS.md §16, README.md updated. Real gate (`./run-gate.py ciu`) verdict: R1 (assay's changed-lines 100% coverage judgment against this fix) PASSES at 100%; rebased past main's independent CIU-76/CIU-78 fixes before the final gate run — see `nyxloom-trove/reports/ciu-P38-REPORT.md` §4 for the post-rebase verdict and evidence |
| CIU-75 | Backport of v8's F2 identity decision: the per-instance overlay TOML becomes the SOLE source of instance/identity facts; `ciu.env` is demoted to a legacy, write-only export (`ciu env generate` keeps writing it for shells/tooling that still source it; `ciu env print`, already shipped by CIU-60, is the forward-looking export) and is never read back by ciu internals. Source-confirmed 2026-08-31: 12 call sites across `worktree.py` (1137, 1229, 2635, 2884, 3250, 3859, 4266), `engine.py` (948, 1182, 1484) and `deploy.py` (1882, 2838) read or existence-check `ciu.env` by exact path today — a larger surface than the v8 proposal doc's illustrative `paths.py`/`workspace_env.py` citation, and not all 12 are necessarily identity-fact reads (some may be plain existence checks); each site needs individual classification before this can be called complete | Medium | FIXED — ciu-P42, ships as **ciu 7.7.0** (BREAKING). All 12 sites classified individually (11 fact-reads migrated to `read_generated_facts`; the 1 pure existence check re-pointed at `has_generated_facts`, deliberately, because `ciu clean` now derives both its identity network and its identity compose project from the table). New SPEC section **S3.1c** owns identity-source precedence. **Review round 1 found the cutover incomplete and it was completed, not re-scoped:** the 12 sites were only half the surface — `bootstrap_workspace_env` still seeded `os.environ` from `ciu.env` at STEP 1 of every verb, skip-if-present, so a shell that had sourced a SIBLING checkout's export won at ~26 ambient-reading sites INCLUDING the `$DOCKER_NETWORK_INTERNAL` in every rendered template (live repro: `deploy.network_name` = the sibling's network). S3.1c clause 2a now seeds the six facts from the table, OVERRIDING ambient; `ciu.env` is read at startup for MACHINE facts only, by exact path, and can no longer abort a verb (its four bootstrap reads never had CIU-62's three-exception treatment, so a corrupt export crashed `ciu up` with a raw `UnicodeDecodeError`). Also from that round: the deprecation notice moved to stderr on bootstrap-triggered regeneration (it was breaking `ciu check --json`), and `ciu worktree reap` now reports the checkouts it could not delegate to `ciu clean` (bare `docker rm` leaves `vol-*` on disk — not a refusal, and it was silent). **Review round 2 was docs-only**: round 1's sweep of the stale `ciu.env`-as-read-source claims had been partial (it never touched `CONFIG.md` or `FEATURES.md` at all), so every `.md` under `docs/` plus the root README was re-grepped exhaustively rather than sampled — S16 `worktree rm`, S16.9's lease holder, S11's validation catalog, S6.4b, S8.2, CONFIG.md's hook-context/layer-model/reference-render/worktree-control passages, FEATURES.md, ARCHITECTURE.md, CIU.md, CIU-DEPLOY.md and DESIGN-GUIDE.md were corrected, DESIGN-GUIDE gained the missing WHY section for this decision, the published consumer helper gained the fourth indeterminacy check (and was executed against real records rather than eyeballed), and CIU-82's dstdns inventory was corrected again. Oracle: `tests/tests/test_ciu_identity_cutover_ciu75.py` — every site with `ciu.env` deleted AND corrupted, the converse (remove the OVERLAY and the same sites stop answering), and a hostile-ambient identity driven through a REAL verb. `docs/CONSUMERS.md` §11b carries the consumer migration. Detail + the dstdns sweep below; CIU-82 tracks the consumer-side notification |
| CIU-76 | `apply_lease` (`src/ciu/worktree.py:1512`, the `ciu worktree lease` CLI verb behind S16.9) has no `now:` override — it always acquires/extends relative to REAL wall-clock time (`_utc_now()`), even though the lower-level `acquire_lease`/`make_lease_perpetual` it calls both already accept one. Any test exercising `apply_lease`'s time-based behavior against a frozen fixture clock is therefore non-deterministic as the environment's real clock advances. Reproduced 2026-08-31: `tests/tests/test_ciu_worktree_reap.py::TestLeaseLifecycleChangesTheNextSurvey::test_re_expiring_after_an_extend_becomes_lease_expired_again` fails on a clean `main` checkout (`b8102bc2`) with `assert 'owned' == 'lease-expired'` — its `NOW` fixture is hardcoded `datetime(2026, 8, 25, ...)`; the container's real date has since advanced to 2026-08-31, so `apply_lease`'s real-clock 1h extend expires well after the test's frozen `NOW + 2 days` check point, and the survey correctly (by real time) still reports `owned`. Not a lease-logic defect — `_lease_is_expired`/`acquire_lease` are internally consistent; this is a test-determinism gap only, found while ciu-P36 was gating an unrelated fix (CIU-69) | Medium | FIXED — ciu-P36: `apply_lease` gained `now: datetime \| None = None`, threaded to both its `acquire_lease(...)`/`make_lease_perpetual(...)` calls (`--release` unaffected, not time-based); `test_re_expiring_after_an_extend_becomes_lease_expired_again` now passes `now=NOW`, verified deterministic by monkeypatching `_utc_now` to raise. Grepped all 18 `apply_lease(` call sites under `tests/` for the same latent fragility — only that one test hit it (documented per-site reasoning in `nyxloom-trove/reports/ciu-P36-REPORT.md`). Independent adversarial review then found the `--perpetual` threading itself untested (deleting `now=now` from the `make_lease_perpetual` call left the whole suite green); `test_perpetual_honours_an_injected_now` (`tests/tests/test_ciu_worktree_lease.py`) now asserts the injected instant directly, with a confirmed controlled-wrong-implementation failure |
| CIU-77 | ciu's own gate (`run-gate.toml [lanes.ciu]`) vendors and self-pins `tools/assay/assay-2.3.0.pyz` — three MAJOR versions behind assay's actual current release (`assay 3.2.0`, confirmed 2026-08-31). CIU-77 is NOT "bump the pin string": assay 3.0.0 was itself a breaking release for assay (`feat(assay)!: drop the withdrawn operator spellings at the v8 cut`, judge provenance now required per its own CHANGES.md) — the gate's shell harness (`assay run ciu --file assay.toml --verdict-json ...`) and `assay.toml`'s `schema_version = 2` / `[lanes.ciu.judge]` shape both need verifying against 3.2.0's actual CLI/config contract before any version bump, not assumed compatible. No refresh tooling exists for the vendored `.pyz` — it appears to be manually copied in; that gap should probably close alongside this fix so the drift doesn't recur | Medium | FIXED — ciu-P43. Verified against 3.2.0's real CLI/config contract BEFORE bumping, per this row's own requirement — not assumed compatible: (1) `assay lanes --json --file assay.toml` against ciu's UNMODIFIED `assay.toml` under a real installed 3.2.0 parsed clean (`base_source: "declared"`, `enforcement: "gate"`, `scope: "S1"`, `rigor: ["R0","R1"]` all round-tripped) — the `LANE_SCHEMA_VERSION` ciu's `schema_version = 2` targets has been unchanged since before 2.3.0, so `assay.toml`'s body needed ZERO changes, only its two comment-block version mentions; (2) `assay run --help` at 3.2.0 confirmed `assay run <lane> --file PATH --verdict-json PATH` is byte-identical CLI surface to what the gate's shell harness already constructs; (3) the three risk areas the row named all turned out inapplicable to ciu's lane specifically: the v8-cut withdrawn mutation-operator spellings (A-331) are R2/mutation-only and ciu's lane declares only `rigor = ["R0","R1"]`; judge provenance (B018) is opt-in via `--require-judge-provenance`, never passed by the gate harness; request-supplied base (B019) is opt-in via `judge.base_source = "request"`, and ciu's lane keeps its static `judge.base = "origin/main"` (confirmed `base_source: "declared"` above) — the shared `run-gate.py` harness (already RG-25/RG-26-updated ahead of this fix, independent of it) only appends `--request-base` to a lane whose inventory reports `base_source == "request"`, so ciu's lane never receives it. Only the VERDICT schema moved (v7->v8, `VERDICT_SCHEMA_VERSION`), and `run-gate.py`'s shell harness never parses verdict JSON itself — the gate's pass/fail is `assay run`'s own exit status (`set -euo pipefail`), so that axis has no ciu-side impact either. The vendored `.pyz` was rebuilt from the EXACT `assay-v3.2.0` tagged commit (a throwaway detached worktree at that tag + assay's own `gate/distribution/build_release.py --repo .. --outdir <scratch>`, the same mechanism assay's real releases use — `ASSAY_RELEASE_MANIFEST=created tag=assay-v3.2.0` confirmed a genuine tagged build, not a dev/SCM-fallback version), sha256-verified, and its `--version` output (`assay 3.2.0`) matches the new pin exactly. `run-gate.toml [lanes.ciu]`/`[lanes.ciu.pins.assay]` and `assay.toml`'s comment both repointed to `tools/assay/assay-3.2.0.pyz`; `README.md`, `docs/CONSUMERS.md` §12, and `nyxloom-trove/nyxloom.toml` updated to match. The three orphaned older vendored zipapps (`assay-2.1.0.pyz`, `assay-2.2.0.pyz`, and the just-superseded `assay-2.3.0.pyz`, each with its `.sha256`) were confirmed referenced nowhere else in ciu and deleted — the actual drift-recurrence mechanism this row flagged, since nothing had ever pruned a prior version on bump. No new automated refresh TOOLING was built (the nice-to-have half of this row): the verified-working manual SOP (worktree at the exact `assay-v<X>` tag + `build_release.py` + `sha256sum -c` + vendor + prune) is recorded here and in the LOG for the next bump to follow, rather than adding new code+tests to this already-largest item in the ciu-P43 bundle — a dedicated follow-up can script it if the manual SOP proves to recur often enough to be worth automating. `./run-gate.py ciu --worktree <this-worktree>` run for real against the bumped pin — see ciu-P43-REPORT.md for the verbatim verdict |
| CIU-78 | Two tests in `tests/tests/test_ciu_deploy_actions.py` (`test_check_suppresses_bytecode_writes_while_importing_hooks`, `test_check_restores_the_bytecode_flag_after_a_failed_import`) asserted `sys.dont_write_bytecode is False` after `deploy.action_check`'s save/restore of the flag (`deploy.py:2085-2095`; `provisioning.py:834-839` has the identical pattern, still untested either way). The save/restore logic itself was correct — it restores to whatever the AMBIENT value was — but the assertions hardcoded the assumption that ambient is `False`. `assay.toml`'s own declared gate environment (`env = { PYTHONPATH = "src", PYTHONDONTWRITEBYTECODE = "1" }`, line 25) sets `sys.dont_write_bytecode` to `True` at interpreter startup, so both assertions failed in the REAL gate. Independently found and filed by both ciu-P38 (gating CIU-74) and ciu-P36 (gating CIU-69, described only as "pre-existing bytecode failures" there before the mechanism was pinned down) | Medium | FIXED — both assertions now capture `ambient = sys.dont_write_bytecode` before the call and compare restoration against that captured value instead of a hardcoded `False`; verified green both with and without `PYTHONDONTWRITEBYTECODE=1` set. `provisioning.py:834-839`'s identical pattern remains genuinely untested (no assertion exists there to be wrong, just no coverage) — a future small package should add it, not fold in here since it's new coverage, not a fix |
| CIU-79 | `ciu dev`'s `_build_dev_image` (`src/ciu/dev.py:317-330`) has the SAME defect class CIU-71 fixed for `docker compose`, in a plain `docker build` invocation: `context = build.get("context", ".")` resolves relative to `stack_dir` (`run_fn(argv, cwd=str(stack_dir))`), never the repo root, and `dockerfile = build.get("dockerfile", "Dockerfile")` resolves relative to THAT context (`str(Path(context) / dockerfile)` — the exact rule CIU-71's own fix and docs now cite as `ciu dev`'s own precedent for how `dockerfile` moves with `context`). A `ciu dev` profile whose Dockerfile `COPY`s a repo-root-relative path — the same shape the CIU-71 live repro hit under `ciu up` — fails the same way under `ciu dev`, uncorrected: `ciu dev` runs an ordinary `docker build`, not `docker compose`, so there is no `--project-directory` equivalent to reach for; the fix shape is different (resolve `context` to an absolute, repo-root-relative path before building the argv, mirroring what CIU-71 now does one layer up) | Medium | FIXED — ciu-P43: `_build_dev_image` now takes `repo_root` and resolves `context` as `(Path(repo_root) / context).resolve()` before joining `dockerfile` onto it and appending it as the build's trailing positional argument — `run_dev` (the only caller) already had `repo_root` in scope. `test_build_context_resolves_against_repo_root_not_stack_dir` (`tests/tests/test_ciu_workspace_dev_remaining_boundaries.py`) reproduces the exact controlled-wrong-implementation shape this row specified: a Dockerfile `COPY`ing a repo-root-relative path, `context = "."`, asserting the COPY source is reachable from the resolved build context (manually confirmed failing against the pre-fix stack-dir resolution). The two pre-existing tests that pinned the old (buggy) stack-dir-relative argv shape were updated to the corrected repo-root-relative one. `docs/SPEC.md` S5a.1 and its S8.1a note, `docs/CONSUMERS.md` #18, and `README.md`'s DooD bullet now document that `ciu dev`'s `build.context`/`dockerfile` share S8.1a's repo-root-relative convention. **This is a breaking change**: an existing `[<root>.dev].build` profile whose Dockerfile lives in the stack dir (relying on the old, buggy stack-dir-relative resolution) now fails until `dockerfile` is repointed repo-root-relative — CONSUMERS #18 carries the migration note and repair; nil blast radius inside this monorepo (no shipped fixture/template declares `dev.build.context`) |
| CIU-80 | The two S3.12 workspace-identity readers — `deploy._workspace_identity` (the `ciu check` preflight's HookContext) and `engine.main_execution`'s own read at the STEP-12 context build (the real run's) — degrade an UNREADABLE `ciu.env` to `{}`, so `HookContext.instance_id` / `.network` become `None`. As of ciu-P41 (CIU-62) both also WARN, so the degradation is at least announced; but `None` still means two different things to a hook that reads it: "this workspace is genuinely unmanaged, no `ciu env generate` has run here" and "the record exists and CIU could not parse it". A hook cannot distinguish them from the context alone, and a hook that legitimately branches on identity (writing per-instance state, choosing a network) will silently take the unmanaged branch against a corrupt-but-present record. This is the same absence-for-emptiness shape CIU-62 fixed at `deploy._workspace_identity_network` (where `ciu clean` was under-cleaning silently); it was NOT fixed at these two because the correct answer here is genuinely less obvious — the `{}` degradation is what keeps preflight and real run answering the identity question identically (S3.12/CIU-44), and a preflight that saw an identity its own `run()` will not is a worse failure than the one being avoided | Low | FIXED — ciu-P43, shape (b) per the controller's ruling (non-breaking, keeps the whole ciu-P43 bundle additive). `HookContext` (`hooks_runner.py`) gains `identity_unreadable: bool = False`. `deploy._workspace_identity` now returns `(facts, identity_unreadable)` instead of a bare `dict` — its single call site and the two intermediate functions it threads through (`_check_stack_config`, `_check_hooks_for_stack`) all gained the new parameter — and `engine.main_execution`'s STEP-12 read gained a local `_hook_identity_unreadable` flag, set identically in its own `except (OSError, UnicodeDecodeError, WorkspaceEnvError)` clause. Both sites set the flag `True` ONLY on present-but-unreadable, `False` on genuinely-absent (the pre-existing `{}` degradation is otherwise unchanged — no CHANGES-worthy break). Changed as the MANDATORY pair this row specified: `test_identity_unreadable_agrees_between_check_preflight_and_real_run` (`tests/tests/test_ciu_render_selection_context.py`) drives ONE malformed `ciu.env` fixture through both `deploy._workspace_identity` and a real `engine.main_execution` run with a probe hook, asserting `ctx.identity_unreadable` agrees between them (both `True`) and that both are distinct from the legitimate-absent case (`test_workspace_identity_degradation_warns_on_stderr`'s `payload is None` branch, asserting `False`). `docs/SPEC.md` S9.3's HookContext contract, `docs/CONSUMERS.md` (§10's hook-identity bullet list and §"Teach a hook to validate its own config"), and `docs/CONFIG.md`'s hook-facts paragraph all updated to name the new field |
| CIU-81 | `scaffold.py` (`ciu init`) has two Jinja render paths CIU-74 never touched: `_render_jinja` (`scaffold.py:91-107`, the actual template-writing render) and `build_files`'s own inline `Environment(keep_trailing_newline=True)` (`scaffold.py:275-310`, the "validation-first: render + parse everything before writing" preflight). Both still render with the library-default lenient `Undefined`, unlike `config_model.render_jinja2_text` (the real S3.2 step 1) which has used `StrictUndefined` since CIU-74. The preflight is the one that matters most: its own comment says "parseability alone once shipped a repo that died at step 7" — it exists specifically to catch scaffold-template defects before `ciu init` writes them out, but now certifies those templates under WEAKER semantics than the pipeline that actually consumes them at a real `ciu up`. A scaffold template with a mistyped leaf variable can pass `ciu init` clean and only fail at the consumer's first real deploy — a false certification (AGENTS.md "a check is only as strong as what it actually compares"). Found by ciu-P38's CIU-74 review (blocker 4) while confirming "one render function, three call sites" was true of `render_jinja2_text` specifically but not of the whole codebase; `scaffold.py:91`'s docstring, which falsely claimed parity with the production engine, was corrected in the same review round (not itself a fix for this gap, just for the false claim) | Medium | FIXED — ciu-P43. Verified first, per this row's own requirement: every shipped scaffold template (`src/ciu/templates/global.defaults.toml.j2`, `stack.defaults.toml.j2`, `stack.compose.yml.j2`) was inspected — the two TOML templates carry ZERO Jinja `{{ }}`/`{% %}` syntax by the time `build_files` renders them (every `@@PLACEHOLDER@@` is substituted by plain `str.replace` before the Jinja env ever sees the text; only `$VAR`-style tokens remain, a DIFFERENT, later substitution mechanism, not Jinja), so no legitimate lenient-Undefined use exists to preserve; `stack.compose.yml.j2` (the one file with real Jinja refs) is shipped verbatim and is never Jinja-rendered by `scaffold.py` at all — it renders for real, under `config_model.render_jinja2_text`'s StrictUndefined, at the consumer's own `ciu up`. `StrictUndefined` adopted at both named sites (`_render_jinja`, `build_files`'s inline `Environment`), matching `config_model.render_jinja2_text`'s exact construction. Both preflight render call sites (global template, per-stack `ciu.defaults.toml.j2`) also gained a `try/except TemplateError` converting a genuine future undefined-reference defect into a clean `SystemExit` naming the template and the Jinja error, instead of a raw traceback — the natural completion of "this preflight exists to catch scaffold-template defects", not scope creep, since it's the exact code path this fix touches. Tests: `test_render_jinja_strict_undefined_raises_on_typo` (the helper itself); `test_build_files_global_preflight_catches_undefined_reference` + `test_build_files_stack_preflight_catches_undefined_reference` (`tests/test_init_scaffolding.py`) inject an undefined-reference template via the existing `monkeypatch.setattr(scaffold, "_template", ...)` pattern (mirroring `test_build_files_guard_rejects_global_without_shared_vars`) and assert the clean `SystemExit` at each of the two named sites; 100% line+branch coverage confirmed for `scaffold.py` against just this file's tests. `docs/SPEC.md` S19 updated. Owning SPEC section: S3.2 (render pipeline); `ciu init`'s own S19 |
| CIU-82 | dstdns vendors a second implementation of a read CIU-75 moved: `scripts/ciu/workspace_env.py`, a stub that parses `ciu.env` into a dict, reachable as `ciu.workspace_env` only inside the test-runner container (which puts `scripts/` on `PYTHONPATH` and has no real `ciu` wheel). It and its sibling `scripts/ciu/config_constants.py` are read by `scripts/config_helper.py:30,31` (`DOCKER_NETWORK_INTERNAL`) and `scripts/url_builder.py:17,18` (`REPO_ROOT`), so both hold identity CIU no longer consults and nothing detects the drift | Medium | OPEN — filed by ciu-P42 (CIU-75), 2026-08-31; re-audited at `dstdns@96fcf762`. Not ciu's code to change: the estate rule files a consumer finding in the CONSUMER's backlog, and this entry exists so the notification is not lost between repos. Full caller inventory, the two pre-existing broken imports found in the same sweep, and the six `source ciu.env` shell sites are in the detail entry below and in `docs/CONSUMERS.md` §11b |
| CIU-83 | ciu-P43's four items (CIU-77/79/80/81) landed with SPEC/CONSUMERS/CONFIG updates but no `CHANGES.md` entry at all — `git show 815c50d6 --stat` does not list the file. `## [7.7.0]` is the section all five of this checkpoint's items ship in, so as it stands the release notes describe CIU-75 only, while CIU-79 is BREAKING by ciu-P43's own merge message: two breaking changes, one announced | Medium | FIXED — controller, 2026-08-31, before tagging 7.7.0. `## [7.7.0]`'s opening blockquote now names CIU-79 as the release's second breaking change; the Adoption/Migration Notes section gained a CIU-79 paragraph; `### Changed` gained CIU-79's entry, `### Added` gained CIU-80's, `### Fixed` (new) gained CIU-81's and CIU-77's, and `### Documentation`/`### Testing` gained supplementary bullets for all four — matching the depth already present for CIU-75, drawn from ciu-P43's merge commit (`815c50d6`) and each item's backlog row |
| CIU-84 | `ciu check --json` writes `[INFO]` to stdout before the JSON document, breaking a naive `\| jq` — S13.4a and `_emit_check_report`'s docstring both say the document is the only thing the action writes, and `action_check` honors that, but `_run` reaches it past `deploy.py:4322`'s unconditional `info(f"Active service profile(s): …")` | Medium | FIXED — ciu-P44. Full sweep of the reachable call graph from `_run`'s check-action branch, as the row asked, not a one-line patch: (1) `_run` itself had FOUR unconditional `info()` calls reachable ahead of dispatch/during it (`Active service profile(s)`, `No action specified; defaulting to --deploy`, the S7.7 health-gate note, `>>> action: {action}`) — all four now route through a new local `_run_info` closure that prints to stderr instead whenever `--json`/`--format json` is set, rather than tracking exactly which action combination would reach the document (the simpler "no `_run`-level prose on stdout under a json-shaped flag, full stop" invariant is also the more robust one). (2) A SECOND class, in a different module, found by tracing `action_check`'s own `--live` branch into `provisioning.probe_ref`/`_probe_stack`: two unconditional `[WARN]` deprecation notices (the `one_shot`/`:completed` migration warnings, V8-PREP-5) printed straight to stdout with no `json_output` awareness at all — `probe_ref`/`_probe_stack` don't take that parameter, so both were moved to stderr UNCONDITIONALLY (matching CIU-75/CIU-62's own "STDERR, not a style preference" idiom) rather than threading a new parameter through a probe layer that has no other json-mode concept. (3) `action_check` itself, `_check_stack_config`, `_check_hooks_for_stack`, `render_selected_stacks`, and everything else in between were re-verified clean (either no raw stdout write, or already gated through `say`/`complain`) — `bootstrap_workspace_env`'s own deprecation-notice path (CIU-75) was independently confirmed to already route to stderr unconditionally, not touched. (4) While correcting SPEC S13.4a's own text (which had documented the pre-fix leak as INTENDED — "the orchestrator's own `[INFO]` lines still precede the document on stdout, exactly as for `ciu graph --format json`"), found that same sentence named a second, real sibling leak: `ciu graph --format json` shares the identical `_run`-level defect (S13.5's own "only the graph itself goes to stdout" claim was equally false for the same reason). `_run_info`'s gate now also covers `graph_format == "json"`. A THIRD, narrower gap surfaced by the same check — `action_graph`'s OWN internal `info()`/`error()` calls (not `_run`-level) are still ungated — is a separate surface (different function, needs its own parameter threading) and is filed as **CIU-86** rather than folded in here. Test: `test_check_json_stdout_is_exactly_one_json_document` (`test_ciu_deploy_direct79.py`) drives `deploy._run(["--check", "--json"])` end to end with the REAL `action_check` (not mocked) against an empty selection and asserts `json.loads()` on the ENTIRE captured stdout succeeds — the row's own required oracle, not a substring check — plus `test_run_info_routes_to_stderr_under_json_output` (the narrower `_run_info` unit proof) and five existing `test_ciu_provisioning.py` tests updated from asserting `[WARN]` in stdout to asserting it in stderr (and absent from stdout) for the `_probe_stack` fix. SPEC S13.4a's stale "[INFO] lines still precede the document" sentence corrected; S13.5 cross-referenced |
| CIU-85 | `worktree._clean_in` (`:1267`) builds its child environment as `dict(os.environ)` + the target's identity, without the `_CIU_IDENTITY_ENV_KEYS` strip its two siblings (`_sanitized_target_env:2962`, `_resolve_budget_candidates:4406`) perform — so the caller's `CIU_SERVICES_PROFILE`, which is in that tuple but is NOT an overlay fact and therefore not in the overwrite, leaks into the child `ciu clean`. Separately, `PUBLIC_FQDN` is missing from `_CIU_IDENTITY_ENV_KEYS` despite being one of the six identity facts since CIU-47 | Low | FIXED — ciu-P44. `_CIU_IDENTITY_ENV_KEYS` now derives its identity half from `GENERATED_FACT_ENV_KEYS.values()` (`workspace_env.py`'s canonical fact->env-name table), adding `PUBLIC_FQDN` by construction, plus the one hand-added non-fact member `CIU_SERVICES_PROFILE` — replacing the old six-item hand-written literal that had drifted. `_clean_in` now builds `{k: v for k, v in os.environ.items() if k not in _CIU_IDENTITY_ENV_KEYS}` before overlaying `identity`, matching `_sanitized_target_env`/`_resolve_budget_candidates`. A THIRD sibling builder found during the fix, `_generate_env_in` (`:1221`, strips before running `ciu env generate`), carried its own separately hand-written six-key literal (identical to the pre-fix `_CIU_IDENTITY_ENV_KEYS`, so also missing `PUBLIC_FQDN`) — not named in this row originally, but the same class of drift and the same one-line fix, so folded in rather than left half-done: it now references `_CIU_IDENTITY_ENV_KEYS` too. Tests: `test_identity_env_keys_match_the_canonical_fact_table_plus_profile` pins the derivation; `test_clean_strips_the_callers_service_profile_selection` is the controlled-wrong-implementation proof for the `CIU_SERVICES_PROFILE` leak (reverting the strip makes it fail); `test_clean_strips_a_stale_ambient_public_fqdn_not_carried_by_target` proves an FQDN-less target no longer inherits the caller's stale `PUBLIC_FQDN` (all three in `tests/tests/test_ciu_worktree.py`, `TestWorktreeSubprocessEnvironment`); `test_generate_env_strips_primary_instance_identity`'s existing `_IDENTITY_KEYS` fixture gained `PUBLIC_FQDN`, extending its existing loop assertion for free. SPEC S16.6 updated to name the same seven keys (six derived + one hand-added) instead of the old hand-listed six |
| CIU-86 | `action_graph`'s own `info()`/`error()` calls (`deploy.py`'s `"No stacks with requires/provides — nothing to graph"` note and the two `validate_stack_shape`/`validate_stack_provisioning` error paths) write unconditionally to stdout via `deploy.py`'s plain `print(..., flush=True)` helpers, with no gate on `fmt == "json"` — so `ciu graph --format json`'s own docstring claim ("diagnostics go to the logger (stderr); only the graph itself goes to stdout", matching SPEC S13.5) is false on any of those three paths, though the common "the graph rendered cleanly" case is unaffected since `print(provisioning_pkg.render_graph(...))` is the only stdout write on that path | Low | FIXED 2026-11-04 (428f19310): `action_graph` notices/errors go to stderr for every format; tests assert empty stdout (`test_ciu_deploy_direct73.py`, `deeper19`, `deeper2`). Originally: found by ciu-P44 while sweeping CIU-84's stdout-purity class one layer up: SPEC S13.4a's own (now-corrected) text named `ciu graph --format json` as sharing the `_run`-level leak CIU-84 fixed ("exactly as for `ciu graph --format json`"), which led to checking S13.5's own claim against `action_graph`'s actual body. The `_run`-level half of this (the orchestrator's `>>> action: graph`/`Active service profile(s)` lines) IS fixed by CIU-84's `_run_info` gate, now also keyed on `graph_format == "json"` — this row is only the remaining, `action_graph`-internal half, which needs `fmt`/a `json_output`-shaped parameter threaded into `action_graph`'s own `info`/`error` calls (or their two call sites switched to a local gated closure, mirroring `action_check`'s own `say`/`complain`) plus tests pinning stderr for the two error paths and the empty-graph note |
| CIU-87 | ciu's own integration test suite (`ciu/tests/tests/test_ciu_test_repo.py` + 7 sibling test files) drove real, non-mocked `ciu env generate`/`ciu up` calls against `tmp_path` fixture repos, joining the devcontainer to each test network without teardown | Medium | FIXED 2026-09-02 (ciu-P48) |
| CIU-88 | `ciu/nyxloom-trove/nyxloom.toml`'s `[gates.tester-unified].asserts` array includes `"assay-verdict"`, which is NOT a valid value in nyxloom's own asserts schema enum (`src/nyxloom/schemas/nyxloom-config.schema.json`, closed vocabulary `tests-pass\|changed-line-coverage\|mutation\|canary-verified`) — a live, checked-in schema violation, not just aspirational backlog prose. Currently undetectable in ciu's own pipeline: ciu has no self-lint unit test analogous to nyxloom's own dogfood `test_repos_own_config_no_findings`, and ciu's gate never invokes `nyxloom lint` against its own config | Low | FIXED UPSTREAM — **this row's premise is now false and was verified so, not assumed.** nyxloom-P98 landed NL-4 (`vbpub@479d7e71`, "fix(nyxloom): P98 -- NL-4, add assay-verdict to the asserts enum"), so `"assay-verdict"` IS a valid member of the closed vocabulary today: `nyxloom/src/nyxloom/schemas/nyxloom-config.schema.json` now enumerates `tests-pass\|changed-line-coverage\|mutation\|canary-verified\|assay-verdict`. ciu-P51 (2026-09-08) ran nyxloom's OWN CFG1 rule — `lint.lint_config`'s `Draft202012Validator(nyxloom-config.schema.json).iter_errors(...)` — directly against `ciu/nyxloom-trove/nyxloom.toml` and got **0 findings**, so there is nothing left to close and the file needs no edit. **ciu-P51's own handoff prescribed the opposite fix** (drop `"assay-verdict"` from the array, mirroring nyxloom-P48's comment) — NOT DONE, deliberately: that would now DELETE a valid, semantically meaningful declared assert from ciu's gate config and add a comment that is factually wrong ("it isn't a supported value ... yet"). Two follow-on facts for whoever picks this up: (1) `vbpub/nyxloom/nyxloom-trove/nyxloom.toml`'s own "assay-verdict is NOT listed" comment is now stale in the same way and should be revisited — out of ciu-P51's scope, not filed as a ciu issue since it is nyxloom's file; (2) the ORIGINAL secondary finding in this row still stands untouched — ciu has no self-lint unit test analogous to nyxloom's dogfood `test_repos_own_config_no_findings`, and ciu's gate never invokes `nyxloom lint` against its own config, so a FUTURE schema violation here would still be undetectable in ciu's own pipeline. Original filing follows: found 2026-09-02 by an independent adversarial reviewer during nyxloom-P48's own gate migration (an unrelated package moving nyxloom's OWN gate onto the same assay pattern ciu already uses), which hit the identical defect in nyxloom's copy first (filed there as NL-4) and then confirmed ciu already carries the same invalid value. Likely fix: once NL-4 adds `"assay-verdict"` to the schema enum, re-validate this file; or in the meantime just drop `"assay-verdict"` from ciu's `asserts` array the same way nyxloom-P48 did for its own copy, with a comment explaining the omission is deliberate, not forgotten |
| CIU-89 | CIU-70's own fix (ciu 7.5.1.dev24+) resolves a `pg:`/`minio:` probe's target container via `_resolve_probe_container` → `_stack_container_name(config, stack_path)` (`src/ciu/provisioning.py:401-448,645-670`), which takes the PROVIDING STACK's declared path (e.g. `infra/db-core`) and uses its final path SEGMENT (`db-core`) as the literal service-name argument to `container_name()` — i.e. it assumes the stack directory's own basename is itself a valid compose service key inside that stack. This holds for a single-service stack (redis-core → container `redis`) but is false BY CONSTRUCTION for a multi-service stack whose directory name matches none of its own compose service keys: dstdns's `infra/db-core` stack declares `provides = ["pg:db/dstdns", ...]` at the STACK level (`infra/db-core/ciu.defaults.toml.j2:19-20`) but runs postgres as a service keyed `postgres` (`container_name: {{ deploy.project_name }}-{{ deploy.environment_tag }}-{{ db_core.postgres.name }}`, `ciu.compose.yml.j2:61`) alongside five sibling services (`postgres-init`, `pgadmin`, `pgadmin-init`, `adminer`, `minio`, `minio-init`) — no container named `...-db-core` is ever created. The probe therefore always resolves `cname = container_name(config, "db-core")`, which never exists, and `docker exec` fails with "no such container" — worded IDENTICALLY to "the role/db is genuinely missing" from the caller's perspective (same failure shape CIU-70 itself was filed to fix, now reintroduced by CIU-70's own resolution strategy). Confirmed live 2026-09-02 (`ciu 7.10.1`) on a genuinely fresh Mode-B bring-up (dstdns-P152, `nyxloom-trove/reports/dstdns-P152-LOG.md`): `infra/db-init`'s `pg:db/dstdns` requirement failed provisioning preflight with `container 'p152-...-df56c9-db-core' unavailable (no such container) — pg db 'dstdns' was NOT checked`, even though the `dstdns` database and `controller_ddl` role both genuinely existed on the correctly-named `...-postgres` container (verified directly via `psql`) — i.e. a real, met precondition failing a broken *check*. This is NOT the CIU-70 entry's own predicted failure mode (a service keyed OTHER than `postgres`/`minio`, or two same-keyed services colliding) — it is the reverse: a correctly-keyed service (`postgres`) inside a stack whose OWN directory name differs from every one of its service keys, which CIU-70's stack-basename heuristic cannot express at all. Before CIU-70, the literal-hardcoded-`"postgres"`/`"minio"` behavior it replaced was ACCIDENTALLY correct here (dstdns happens to key its postgres service `postgres`), which is exactly why this coupling never surfaced until now. Proposed fix: resolve the probe container from the compose SERVICE that actually declares the `provides` entry, not the STACK's own path basename — either (a) let a stack's `provides` list carry an optional per-entry service-key override (e.g. a sibling `provides_container = {"pg:db/dstdns": "postgres"}` table, or a `pg:db/dstdns@postgres` selector suffix `parse_ref` learns to strip before matching but keeps for resolution), or (b) walk the stack's OWN rendered compose service list for one whose canonical service key matches the ref kind's own convention (`postgres`/`minio`) before falling back to the stack-basename guess — restoring today's dstdns-correct case while still refusing loudly (never guessing) when neither resolves. Controlled wrong implementation: a fixture with a stack directory `infra/foo-core` (provides `pg:db/bar` at the stack level) whose compose file keys its Postgres service `postgres` (not `foo-core`) must fail today (`container '...foo-core' unavailable') and pass after the fix (`pg db 'bar' exists`, probed against the `...postgres` container). Owning SPEC section: S13.2, same as CIU-70; `--no-preflight` (documented break-glass) is today's working consumer-side mitigation, used by dstdns-P152 to unblock its own bring-up after independently verifying the real precondition was met | Medium | FIXED — ciu-P49. Built the sibling `provides_container` override table (route (a) from this row's own proposed fix, not the compose-service-list walk — the handoff's design call, `nyxloom-trove/handoffs/ciu-P49-...md`): a stack's root-key table may declare `provides_container = { "<ref>" = "<service-key>" }`, validated by `config_model.validate_stack_provisioning` (`src/ciu/config_model.py:1267-1299`, new `[S13.2]`-tagged checks — a key not itself already in that stack's own `provides` list, or a non-string/empty value, is rejected, never silently ignored). `_resolve_probe_container` (`src/ciu/provisioning.py:401-465`) now checks `stacks[stack_path]['provides_container'].get(ref)` before falling back to `_stack_container_name`'s basename guess, passing an override straight to `container_name()` (same unresolvable-project/env-tag fallback `_stack_container_name` itself uses). Threaded the new key through the two `stacks`-dict builders that actually feed a live probe: `deploy.provisioning_graph()` (`src/ciu/deploy.py:632-649`, the `ciu up` per-phase probe graph) and `action_check`'s own builder (`src/ciu/deploy.py:3141-3167`, `ciu check --live`'s separate feed path) — deliberately NOT threaded into `action_graph`'s builder (`deploy.py:3306-3339`), since that dict is echoed verbatim into `--graph --fmt json`'s public `stacks` key and `--graph` never resolves a probe container (confirmed by a real test failure when first threaded there, then reverted). `docs/SPEC.md` S13.2 gained a `provides_container` subsection; `docs/CONFIG.md`'s requires/provides section gained a worked `infra/db-core`/`postgres` example. Purely additive — a ref absent from `provides_container`, or a stack declaring none, is byte-identical to before this package (pinned as a regression guard). Tests: `tests/tests/test_ciu_provisioning_ciu70_probe_container.py` (dedicated CIU-89 section — the exact `infra/foo-core`/`postgres` fixture this row's own "controlled wrong implementation" describes, both the before-fix-still-wrong pin and the after-fix-correct case, plus the undeclared-ref rejection) and `tests/tests/test_ciu_provisioning.py` (direct `_resolve_probe_container`/`probe_ref`/`validate_stack_provisioning` unit coverage, plus an `action_check --live` threading test) — all mutation-verified by actually reverting each fix line and confirming the exact predicted tests fail (ciu-P49 REPORT) |
| CIU-90 | Governance injects `mem_limit`/`memswap_limit`/`mem_reservation`/`blkio_config` per-service compose keys but has no CPU-quota key at all — `src/ciu/governance.py`'s `INJECTED_KEYS` tuple (the exhaustive, commented list of "compose service-level keys governance may inject") lists exactly those four plus `cgroup_parent`; nothing named `cpus`/`cpu_quota`/`cpu_period`/`nano_cpus`/`cpu_shares` exists anywhere in the module. A stack that enables governance and relies on it (rather than authoring its own compose-level CPU key, which none of dstdns's stacks currently do) gets memory and block-IO capped but literally unbounded CPU, silently — there is no error, warning, or doc note; the author simply never gets what the memory/IO precedent would lead them to assume is a parallel guarantee. Confirmed live 2026-09-02 on dstdns's `test-runner` container (`ciu`-governed, `cgroup_parent=dev-background.slice`): `docker inspect` shows `Memory=1073741824` (1GiB), `MemorySwap=18253611008` (~17GiB, i.e. ~16GiB swap on top), `MemoryReservation=268435456` (256MiB) — all correctly injected — alongside `NanoCpus=0 CpuQuota=0 CpuPeriod=0 CpuShares=0`, i.e. no CPU governance at all. Confirmed load-bearing, not merely theoretical: host PSI (`/proc/pressure/cpu`) showed `some avg300=12.05` (processes stalled waiting for a CPU ~12% of the time over 5 min) at the same moment `/proc/pressure/memory` showed `some avg300=2.16` — the actually-scarce, actually-contended resource across this host's concurrent ciu-governed containers is CPU, which is exactly the one governance dimension left unenforced; memory pressure, despite alarming-looking `free -h` swap figures, was not the real signal. This is a ratified product call (dstdns `decisions.md` D-264 PC-1: "worker-io needs a CPU quota CIU governance does not inject... File a `vbpub/ciu` backlog entry (durable fix)") that was never actually filed upstream — D-291 re-confirmed the omission (`grep -ci cpu KNOWN_ISSUES_TODO_BACKLOG.md` → 0) — filed now with the concrete live specimen the earlier note lacked. Proposed fix: add a CPU key to `INJECTED_KEYS` (`cpus` is the modern Compose Specification key, translating cleanly to a container's `NanoCpus`; `cpu_quota`+`cpu_period` is the legacy two-key form governance's memory keys already mirror) sourced from a new `governance.cpu_limit` config table entry, following the exact same "author's explicit key always wins, governance only fills what's unset" precedence `INJECTED_KEYS`' own docstring already states for the other four keys | Medium | FIXED — ciu-P49. Added the modern single-key `cpus` (Compose Specification's own key name, no config-table/compose-key translation needed, unlike `mem_swap_limit`→`memswap_limit`) to `GOVERNANCE_DEFAULTS` (`src/ciu/governance.py:80-88`, default `""` = unset/uncapped — deliberately NOT a nonzero default: D-264 PC-1's actual ask was that a stack that WANTS a quota gets one to configure, not that every already-governed, currently-uncapped service gets silently throttled by an invented estate-wide default on upgrade) and `INJECTED_KEYS` (`:260-278`). `resolve_config()` validates `""` (unset) or `float(cpus) > 0`, raising `[S15.21]` otherwise (`:422-438`, mirrors `io_weight`'s S15.14 shape/reasoning). `build_injections()` injects `frag["cpus"] = cpus` only when `governance.cpus` is set AND the author hasn't already set their own `cpus:` key (`:1033-1038`, same S15.3 author-precedence the other four keys already have), and the `cpus=` note is appended only when actually set, not unconditionally (`:1082`). New `docs/SPEC.md` S15.21 section (mirrors S15.14's shape) and a `docs/CONFIG.md` governance worked example. Tests: `tests/tests/test_ciu_governance.py` `TestResolveConfig`/`TestBuildInjections` — unset-default regression guard, valid values, `"0"`/`"-1"`/non-numeric rejection, injection, author-precedence — all mutation-verified by actually reverting each fix line and confirming the exact predicted oracles fail (ciu-P49 REPORT). Live verification, mirroring this row's own `docker inspect` method: a real `governance.build_injections()`-computed fragment (`cpus: "1.5"`) fed into an actual `docker compose up`, `docker inspect --format '{{.HostConfig.NanoCpus}}'` reporting `1500000000`; the unset-default case on the same harness reports `0` |
| CIU-91 | `tests/tests/test_ciu_render_selection_context.py::test_engine_threads_selection_into_configfiles_and_hooks` (via its `_add_stack` helper, `shutil.copytree(TEST_REPO/"applications"/"app-config", dst)`) intermittently fails `shutil.Error: [Errno 2] No such file or directory` on `test-repo/applications/app-config/ciu.toml` when the full suite runs against a genuinely fresh checkout under pytest-xdist `--dist loadfile`. `ciu.toml` under each `test-repo/` stack directory is a generated, gitignored file (`.gitignore: **/ciu.toml`) that `tests/tests/test_ciu_test_repo.py` renders DIRECTLY IN PLACE into the committed `test-repo/` tree, not into a `tmp_path` copy — e.g. `test_render_global_and_stack_configs` (renders all four stacks' `ciu.toml`) and `test_app_config_full_pipeline_runs_under_dry_run`, whose own `_clean_stack_artifacts` helper UNLINKS `ciu.toml` at the START of that test as prep for its own fresh render. `--dist loadfile` only guarantees ordering WITHIN one test file, never BETWEEN files, and both test files share the same ON-DISK `test-repo/` directory (not per-worker copies) — a genuine cross-worker TOCTOU race, and specifically that shape, not a broader "ran before anything was generated" ordering gap: the captured traceback's own `entries` list (`os.scandir`'s snapshot, taken once at the START of `shutil.copytree`) DOES include `<DirEntry 'ciu.toml'>` — the file demonstrably existed at listing time — so the failure is `_clean_stack_artifacts` (or another worker's own fresh-render cleanup) UNLINKING that same file in a different xdist worker strictly AFTER `os.scandir` ran but BEFORE `copy_function` reached it a few lines later; `shutil.copytree` cannot and does not raise this way for a file that was simply never generated (that file would not appear in `entries` at all, and the copy would silently proceed without it — corrected here after the adversarial ciu-P49 review round pointed out the original wording implied a mechanism `shutil.copytree` cannot actually produce). This is the same `test-repo/`-in-place-generation design `.gitignore`'s own comment ("ciu-P47. The integration suite generates into the committed test-repo/") acknowledges as intentional, but nothing in that design accounts for cross-file xdist parallelism sharing the one directory. Reproduced live during ciu-P49's own real gate run at commit `66c990ba` (a fresh assay-sandboxed checkout, no locally-primed `test-repo/` state): R0 failed with exactly this `shutil.Error` and traceback (full traceback in that run's `.assay/verdict-ciu.json` `result_stdout_tail`). An immediate re-run of the gate at the next commit (`69c573a0`, code-identical aside from one unrelated coverage-only test addition) passed cleanly with no such failure — did not reproduce on retry, consistent with a genuine intermittent race, not a deterministic regression from ciu-P49's own CIU-89/CIU-90 changes (neither of which touches `test-repo/`, `test_ciu_test_repo.py`, or `test_ciu_render_selection_context.py`). Proposed fix directions, not implemented here (out of ciu-P49's own scope — its own CIU-89/CIU-90 sections named disjoint files only): (a) `_add_stack` (and any other cross-test-file consumer of a `test-repo/` stack directory) renders its OWN copy of `app-config` from the `.j2` templates rather than depending on another test file having already rendered `ciu.toml` in place as an uncontrolled side effect; **(b) — the one that actually addresses the confirmed mechanism —** give the in-place-render tests in `test_ciu_test_repo.py` a dedicated non-parallel xdist group or a module-scoped lock, so `_clean_stack_artifacts`'s unlink can no longer race a concurrent worker's read of the same file; ~~(c) simplest — `_add_stack` renders `ciu.toml` itself from the template when absent rather than assuming it~~ — **struck, not a fix**: the confirmed mechanism is TOCTOU (the file IS present at `_add_stack`'s own `os.scandir` time, per the corrected reproduction above, and vanishes mid-copy), not absence — an "if absent, render it" guard in `_add_stack` would not even trigger, since the file was present when checked, and the underlying race with `_clean_stack_artifacts`'s concurrent unlink would still fire during the copy itself | Medium | FIXED 2026-09-08 by **ciu-P51**, via fix direction (b) — but by (b)'s SECOND named alternative (a lock), not its first (an `xdist_group` marker), because **the marker route is inert in this suite and that was measured, not assumed**: `pytest.mark.xdist_group` is honoured ONLY by the `loadgroup` scheduler (`xdist/remote.py:241`'s group-suffix rewrite is guarded by `if config.getvalue("loadgroup")`), and `run-ciu-tests.py:40` runs `--dist loadfile`. Measured on the pinned pytest-xdist 3.8.0: four tests carrying the SAME `xdist_group` name landed on four DIFFERENT workers under `--dist loadfile` and on one worker under `--dist loadgroup`. Switching the runner to `loadgroup` was rejected — it makes every UNMARKED test its own work unit (i.e. plain `load` distribution), which is exactly the non-deterministic coverage split CIU-56 adopted `loadfile` to fix, and `run-ciu-tests.py` was outside the package's Touch list besides. The shipped fix is an `fcntl` reader/writer lock in `tests/conftest.py` (`_hold_test_repo_lock`, `_serialize_shared_test_repo_access`, `shared_test_repo_read_lock`) keyed by the resolved `test-repo/` path in the system temp dir — a FILESYSTEM lock, not the "module-scoped lock" this row's own wording suggests, because xdist workers are separate PROCESSES and an in-process lock would serialize nothing. Writers (`@pytest.mark.ciu_test_repo_inplace`, 7 tests in `tests/tests/test_ciu_test_repo.py`) take `LOCK_EX` for the whole test; readers (`@pytest.mark.ciu_test_repo_reader`, 85 tests across `test_ciu_render_selection_context.py` + a module-level `pytestmark` on `test_spec_contracts.py`, plus `test_ciu_identity_cutover_ciu75.py`'s `verb_repo` fixture requesting the lock fixture directly) take `LOCK_SH`, so readers never block each other and a writer never overlaps a reader. Both marks are registered in conftest's own `pytest_configure` (this suite has NO `[tool.pytest.ini_options]` at all, so strict-markers is off and `xdist_group` itself is registered by pytest-xdist — but these two are ciu's own and needed registering). Same fix closes CIU-58; see that row for the full enumeration. Original filing follows: filed by ciu-P49 (fresh implementer), 2026-09-02, during that package's own gate run; mechanism corrected 2026-09-02 by ciu-P49's adversarial reviewer (the alternative-mechanism claim and fix direction (c) were both factually wrong, per the corrected description above) |
| CIU-92 | **v8 design set revision 3.0 / SPEC-V8 8.0.0-draft.3 (2026-09-02)** — a fresh adversarial review of the v8 design set (`docs/CIU-V8-ADVERSARIAL-REVIEW-2026-09-02.md`, 78 findings R-01..R-78, operator interviewed on ten forks) replaced proposal rev 2.1 and spec draft.2 with fresh texts. Structural changes every V8 implementer must read before carving: (1) `ciu gate` lifts run-gate's functionality but run-gate STAYS maintained standalone (operator decision; the "absorb and freeze" plan of rev 2.1 contradicted the estate's no-hard-dependency rule) and `ciu gate` gains a mandatory zero-instance mode (no instance/lock/rendered file/docker for a `[project]`+`[testing]`-only project, S16.11) with per-need preflights (no startup docker check, S18.3); (2) every declaration file is plain TOML — `ciu.toml`, `ciu.site.toml`, `ciu.instance.toml`, `ciu.stack.toml`, rendered `ciu.resolved.toml` — Jinja only in compose/config-file templates (P11); (3) consumers declare BINDINGS (`[ciu_stack.<svc>.binds.<local>] to/wait/delivery/env_prefix/facts`, `requires` as sugar) delivered like secrets (env or template); `routes`, `init_requires`, `uses`, `after`, the two-pass stack render and the hand-typed `contract` are gone — the contract is derived from bindings and every variant is checked against it (S5.3); (4) secrets are structured tables (`from = vault|generate|ask|file|host|ephemeral`, `path` resolved against a checked `[vault.paths]`, `delivery` incl. `hook`); (5) the instance lock is `flock` on the checkout directory, the rendered file is atomic (no in-place render, no completion marker); (6) hooks stay subprocess+JSON but ciu ships `ciu.hookkit` (`wait_healthy`/`wait_tcp`/`emit`/…, S12.5); (7) push secrets travel per SOURCE (local-source values travel; vault-sourced values are fetched by any target with a resolution to `vault`, else pre-fetched, S17.3.1); (8) v7 verbs all have dispositions (S18: `init`, `status`, `show`, `dev`, `ssh`, `provenance`, `migrate`, `schema`, `doctor`, `instance lease`), v7 exit-code meanings kept (+4 lock, +5 remote), one JSON envelope (`schema_version`); (9) `sequence` lanes, `[testing] inherit` (run-gate R-22), environment `binds`, exec mount proof (v7 S16.7 restored), provenance in every LaneResult; (10) fixed `ciu.*` ownership labels (no consumer prefix), declared host `fqdn`, `seeded` level name, `[project]`/`[bundles]`/`[layouts]`/`[realness]` top-level tables, `ciu.rendered/<svc>/<mirrored path>` directory mounts (v7 S5.3a kept), `ciu migrate --hostdirs` for the `vol-*` → `ciu-data/` data move. The demo `docs/v8-dstdns-demo/` is rewritten to the new notation (27 stacks + `examples/minimal/`). Carve list: proposal §4.4 V8-1..V8-22 with suggested checkpoints A–E; N18–N21 are safe-now items (run-gate reads `ciu.resolved.toml` identities; `ciu schema --json`; `ciu.hookkit` on v7; run-gate `sequence` lanes) | Medium | OPEN — design only, nothing implemented; 8.0.0 stays reserved for the cutover; the operator's interview answers are in the review §4 and the proposal §4.3.1. **2026-09-03: rev 3.1 / draft.4** after an independent third-party review (`docs/CIU-V8-THIRD-PARTY-REVIEW-2026-09-02.md`, 35 findings, verdict "not implementable as written" — accepted; dispositions in `docs/CIU-V8-THIRD-PARTY-REVIEW-RESPONSE-2026-09-03.md`): operator kept the in-checkout state posture (v7) and adopted manifested releases + activation receipts; draft.4 Appendix D lists every changed rule; new carve rows V8-23 (releases/receipts), V8-24 (gate conformance fixtures shared with run-gate), V8-25 (query surface, api headers); the minimum drivable judge is assay 4.1.0. **2026-09-03 (later): rev 3.2 / draft.5** after the same reviewer's round-2 delta audit (`docs/CIU-V8-THIRD-PARTY-REVIEW-ROUND2-2026-09-03.md`: disposition audit + T2-01..T2-10; all folded — spec Appendix D §D.2, response §6): receipts with a canonical subject and an activation id, remote facts refused without one unless `--allow-assumed` (S17.4.3–S17.5); the acceptance partition (S8.5.5) and `verify`/`unchecked` for empty-contract prepared variants (S5.3.6); every draft.4 key/flag/state/reason put into its closed set plus a generated conformance test (S3.8.5); the `pre_secrets` source matrix (S6.10); release closure from non-ignored stack files + hook `inputs`, image transport by digest or archive, `candidate`, CIU-owned `current`/`previous` switch and rollback (S17.3–S17.4); host-network `listen` (S6.3, S7.8); admission keyed by the slice's cgroup directory, per-run gate directories with `--resume`, one lane per exec target (S16.5.7, S16.6.1, S16.9.4); `owner_id`/`ciu.owner` behind `--move` (S4.5.3); exact `cpu_shares` inverse (S13.3); per-value lint exemption (S2.4.2). Operator decisions 2026-09-03: **v8 is built as the new subproject `vbpub/ciu8`** (console script `ciu8`; v7 `ciu/` maintenance-only; copy-adapt, never import; the 8.0.0 cutover renames `ciu8` → `ciu`, v7 → `ciu7`); the canonical lock keys + `ciu lease` (S14.4.7–S14.4.8; V8-26); `[ciu] inherit` for a closed policy list (S3.1.5; V8-27) with a per-project two-file tester stack over `tester-unified/` instead of a shared `location`. Checkpoint A = V8-1, V8-27, V8-14, V8-2, V8-11, V8-26, V8-13, V8-5. **Round 3 folded the same day → rev 3.3 / draft.6** (`docs/CIU-V8-THIRD-PARTY-REVIEW-ROUND3-2026-09-03.md`, T3-01..T3-10; spec Appendix D §D.3, response §7): every mutable file lives in a **state root** outside any release (S2.6; `ciu.host.toml` replaces `[ciu.host.generated]`, realness records move into `ciu.instance.json`); the activation manifest (`ciu activate plan`) and the prepare → apply → health → receipt → switch state machine (S17.4); the lock matrix + lock-free lease records + `CIU_LEASE_FDS` (S14.4.9); cold moves, copies refused, `adopt --owner` withdrawn (S4.1.2); inherit/build-context reach = the containing worktree, flattened into releases (S3.1.5, S6.2); random run ids, no `ciu gate --resume` (S16.9.4); consumer-vantage host-network probes (S8.5.2a); the per-reference image map (S17.6.1); `memory_max` mandatory, every hard cap aborts (S16.6.1, S13.3.2); the spec's enumerations tested (S3.8.6); demo `examples/monorepo/` fixture. New carve row V8-28 (executable fixtures). Handoff: `docs/CIU-V8-HANDOFF-2026-09-03.md` |
| CIU-93 | **No mechanism exists to enroll a genuinely fresh remote host into `.ciu.hosts.toml`** — S14 (v7)/S7.2+S17 (v8 draft.6) fully specify `ciu ssh`/`ciu up --host`/`--thin` push-activate for an **already-trusted** host (a working `ssh_key` + pinned `known_host` already present in the inventory file), but nothing covers getting from "bare host, nothing installed, no prior SSH trust" to that state — today it is 100% manual (`ssh-keygen` once, out-of-band public-key distribution, `ssh-keyscan` for TOFU, hand-edit the TOML), confirmed still fully manual live during dstdns-P171's carve (2026-09-02/03, seeded-infra remote-placement research). This is the exact gap dstdns decisions.md **D-097** (2026-08-19) named and explicitly deferred: "self-hosted `get.py --bootstrap-url --token` (behind tls-edge, GitHub-independent) DESIGNED + DEFERRED." Why ciu owns it: the artifact being populated (`.ciu.hosts.toml`) and every verb that consumes it (`ciu ssh`, `ciu up --host`, `--thin` activation) are ciu's; a consumer-side workaround would just be re-inventing S14/S17's own trust model per-project. Proposed contract, oracles, and the full design (a new `ciu host enroll <name>` verb; reuse of the already-production `cmru get-py`-generated installer pattern — proven live via `vbpub/tls-edge/get.py` — as the one-shot bootstrap artifact a remote admin runs by hand; control-side key generation so the private half never transits the wire; the same `bootstrap｜apply｜health[｜rollback]` adapter-verb vocabulary S14.6/S17.4 already require of a `--thin` host's `activate` contract, so an enrolled host's bootstrap script IS its activation script with no second artifact; refusal states for a dead/expired token, an unconfirmed host-key callback, and a target missing `openssh-server`) are written up in full at `docs/CIU-HOST-ENROLLMENT-PROPOSAL.md`. **Open cross-repo dependency, not yet filed**: `cmru get-py`'s template/renderer needs a second, self-hosted (non-GitHub-Releases) download backend before this verb is implementable end-to-end — see that proposal §6 | Medium | **FIXED** 2026-09-08 by **ciu-P52** (the v7 backport only; the v8 form, `SPEC-V8.md` S7.2.4 / V8-29, is untouched). `ciu host enroll` ships as a verb GROUP (`src/ciu/cli.py:1807`, `_host`) matching `worktree`'s existing grouped-verb shape rather than a third hyphenated flat verb — the proposal's own §6 table ("a `host` group beside the flat `host-secrets`") settles that naming, and `host-secrets` is left exactly where it is. Steps 1 and 2 are ONE subcommand disambiguated by `--ssh-host`/`--fingerprint`: `host_enroll.enroll_step1` (`src/ciu/host_enroll.py:167`) shells out to the real `ssh-keygen` into the existing S14.3a namespace via `secrets.materialize.host_secret_store` (0700/0600/0644), prints the public key + the version-pinned installer URL + the step-2 command, and writes NOTHING to the inventory; `host_enroll.enroll_step2` (`src/ciu/host_enroll.py:391`) keyscans, fingerprints each scanned key with OpenSSH's own `ssh-keygen -lf`, refuses on mismatch naming BOTH fingerprints (non-TTY without `--fingerprint` is a refusal, never a silent TOFU), proves the login with `ciu version` through the EXISTING `transport_ssh.ssh_exec` (so S14.4a's fail-closed pin and S14.4c's `[ADDR]:N` temp-known-hosts file are reused, not reimplemented), and only then writes the row. `--abort` (`src/ciu/host_enroll.py:229`) removes a pending step-1 pair. **The inventory file's first WRITER** is `hosts.write_host_row` (`src/ciu/hosts.py:510`), deliberately beside the reader it must round-trip against: **stdlib-only targeted text surgery, NOT `tomlkit`** — tomlkit is absent from both ciu's dependency closure and the gate's own `tester-unified:local` image (verified: `docker run tester-unified:local /opt/tester-venv/bin/python -c 'import tomlkit'` → ModuleNotFoundError), and that image's venv is built in cmru, a path this package is forbidden to touch. Safety comes from three places instead: `_classify_lines` (`src/ciu/hosts.py:265`) tracks multi-line basic/literal string state so a `[table]`-looking line inside a `"""` value is never read as a header, every header and key spelling is handed to `tomllib` itself rather than split by hand, and `_verify_round_trip` (`src/ciu/hosts.py:369`) REFUSES rather than writing anything it cannot prove is a pure single-row edit (result parses, the row is as asked, the operator's own keys survive, and the whole rest of the document is deep-equal). A new row is APPENDED at EOF (every prior byte copied verbatim); `--replace` rewrites only the managed keys inside the existing table's own body (`_replace_row_body`, `src/ciu/hosts.py:441`), keeping sub-tables, unmanaged keys and even a trailing comment on a rewritten line. Atomic (temp sibling + `os.replace`, mode preserved). A file using the top-level `[hosts.*]` form keeps it (`resolve_hosts_file`/`_inventory_prefix`) — writing `[deploy.hosts.*]` there would have made `load_hosts` stop seeing every existing row. Also shipped: `cmru.toml` `[project.installer]` + `--extra-asset get.py` on the push step, and the rendered installer committed at `ciu/get.py`. Specified as `docs/SPEC.md` **S14.7** (`docs/SPEC.md:2775`), which also now records KI-24's measured `from="P" <type>` (whitespace, never comma) correction and CIU-99. Oracles: `tests/tests/test_ciu_host_enroll.py` (98 tests) — O1 `TestStep1`, O4 `TestStep2`, O5's three controlled wrong implementations each pinned as their own test (`TestControlledWrongImplementations`), O6 `TestRenderedInstaller` (the committed `get.py`'s `enroll --help` flag set, byte-identity with a fresh `cmru get-py --project ciu` render, and the release coordinates cross-checked against ciu's own `cmru.toml`), plus `TestEnrollEndToEnd` — the chain oracle that runs step 1's OWN printed one-liner against a real sshd in a container, chains the fingerprint the target prints into step 2, and proves both outcomes of the `ciu version` probe. Prior status, for history: OPEN — design only, nothing implemented. Formalizes a tentative, never-filed idea from the same P171 carve session. Needs operator review on the four open questions in the proposal §7 (interactive-vs-async enrollment flow, `--host-hint` necessity, where the bootstrap tls-edge endpoint lives, and confirming this number is still the right one to use) before any implementation is carved. **2026-09-03 operator direction → proposal revision 2 (ACCEPTED for both lines):** no token, no callback, no tls-edge endpoint, no cmru download-backend prerequisite. `ciu host enroll <name>` (step 1) generates the key pair control-side and PRINTS a version-pinned one-liner — ciu's own `get.py` (new: `cmru get-py --project ciu`, committed at `ciu/get.py` + a release asset) run as `enroll --authorized-key '<public key>' --controller <FQDN> [--user U] [--docker] [--from PATTERN]` — which installs ciu, creates the deploy user, appends the key once and prints the host-key fingerprint; `ciu host enroll <name> --ssh-host ADDR --fingerprint SHA256:…` (step 2) keyscans, refuses on mismatch, proves the login with `ciu version`, and writes the pinned row with a round-trip writer. Specified as `docs/SPEC.md` **S14.7** (v7 backport package — an explicit operator exception to v7's maintenance-only posture, because dstdns P171 needs remote placement before ciu8) and `docs/SPEC-V8.md` draft.7 **S7.2.4** (carve row V8-29). The cmru half (`get.py enroll` template subcommand) is cmru **KI-24**. Oracles O1–O6 in the proposal §8. Open questions 1–3 of §7 withdrawn; question 4 settled (this number) |
| CIU-94 | **Governance has no per-container `memory.min` mechanism, and the config key that gestures at one (`mem_min`) is declared-intent-only — never injected, never admission-checked.** Confirmed live 2026-09-03 during dstdns P165's sql-mutation-gate host-stability incident (a disposable Postgres's oversized `shared_buffers` produced periodic zswap-refault CPU bursts that stalled a co-located production game server; full incident + design reasoning: dstdns `nyxloom-trove/decisions.md` **D-373**, `modern-debian-tools-python-debug/host-setup/CGROUP-NOTES.md` §"Per-container memory.min guarantees"). `src/ciu/governance.py`'s `GOVERNANCE_DEFAULTS["mem_min"]` (default `""`) is checked only against the resolved `cgroup_parent` slice's own live `MemoryMin=` at deploy-time preflight (`governance_slice_preflight`, S15.16) and is **never** written onto the container itself — unlike `mem_limit`→`memory.max` and `mem_reservation`→`memory.low`, both of which ARE injected as real Docker-level flags. There is no Docker/Compose field for a per-container `memory.min` (confirmed absent from both the Docker CLI and Compose Specification), so injection would need a post-start step writing directly to the container's own transient scope cgroup file — not a `docker run`/compose flag. Two things are missing, not one: (a) actually injecting the declared `mem_min` value onto the *child's own* scope once it starts, and (b) **admission control**: before starting a container with a declared claim, sum the currently-running siblings' own claims (under the same dedicated slice — see the host-setup design doc for why a shared, heterogeneous slice like `dev-background.slice` can't safely carry any `MemoryMin` at all, via cgroup v2's proportional-surplus-redistribution semantics) and refuse to start if admitting this one would exceed a static, human-provisioned slice-level ceiling — the chosen design (over a dynamic parent-reconciling script) specifically because it needs zero new host-systemd privilege for ciu and has no drift/leak class of bug from out-of-band container stops. Proposed shape: extend `INJECTED_KEYS`' pattern with a genuinely new (not `docker run`-flag-backed) injection path — a post-start `systemctl set-property --runtime <scope> MemoryMin=<value>` call (never a raw cgroupfs write — a routine `daemon-reload`, e.g. from an unrelated `apt install`, silently wipes those; `set-property` survives it, per `CGROUP-NOTES.md`'s own established doctrine) — plus a pre-start admission check reading live sibling claims from cgroupfs or ciu's own tracked stack state, refusing (loud, matching this whole estate's fail-fast convention) rather than silently starting under-guaranteed. Sizing/ceiling provisioning itself is host-setup's job (a new `dev-memory_min_guaranteed.slice`), not ciu's — this entry is the consumer-side half only | Medium | **FIXED** 2026-09-08 (ciu-P50; per `nyxloom-trove/decisions.md` D-012 this was built in v7 now, without waiting on the v8 comparison the row asked for). Both halves shipped, specified as SPEC.md **S15.23** (`docs/SPEC.md:3655`). **(b) admission control:** `governance.check_mem_min_admission` (`src/ciu/governance.py:1170`) reads the slice's OWN live `memory.min` from cgroupfs as the ceiling — never a mirrored CIU-side config value, so nothing can drift from what host-setup provisioned — sums every current occupant's own claim via CIU-95's new downward walk, and admits iff `sum + candidate <= ceiling` (an exactly-full slice ADMITS, mirroring `check_slice_memory_min`'s `>=`). Wired as `deploy.mem_min_admission_check` (`src/ciu/deploy.py:1236`), called per entry immediately before `_run_stack` (`src/ciu/deploy.py:2079`) so it sees occupants that earlier entries in the SAME run brought up; over-ceiling goes through `warn_or_raise(severity="ERROR")`, which raises by default (S10.3 → exit 2). No provisioned ceiling, or not host-rooted → informational skip, deliberately NOT a second deploy-blocking reason for the condition S15.16 already reports from the declaration side. **(a) injection:** `governance.container_transient_scope` (`src/ciu/governance.py:1253` — a port of `mdt-dev-governance-reconcile.sh`'s `/proc/<pid>/cgroup` `0::`-line + first-`.scope` trim) plus `governance.set_scope_memory_min` (`src/ciu/governance.py:1296`, `systemctl set-property --runtime <scope> MemoryMin=<bytes>` — never a raw cgroupfs write, which a routine `daemon-reload` would silently wipe), wired as `deploy.apply_mem_min_injections` (`src/ciu/deploy.py:1315`) right after a successful `_run_stack` (`src/ciu/deploy.py:2108`), enumerating the stack's real rendered `container_name`s. Injection failures are `[WARN]`, deliberately the opposite of admission's ERROR (the deploy has already succeeded by then). Every new function gates FIRST on `_systemd_is_pid1()` — a silent no-op inside a devcontainer. **Two known v1 limitations, documented rather than hidden:** admission counts ONE claim per STACK while injection applies the declared value to EVERY non-exempt service, so a multi-service stack dilutes protection for every OTHER occupant of the slice (S15.23's granularity note — forced by the compose YAML not being rendered yet at the admission call site); and the concurrent-admission race stays unlocked, as CGROUP-NOTES.md's own alternatives table already accepted. The `set-property` call is CIU's first-ever host write, reconciled against DESIGN-NOTES **D2**'s "verify-only, forever" framing in new **D9** (`docs/DESIGN-NOTES.md:532`), which also draws the line a future package must not drift past. `test-repo/infra/db-core` is the worked-example fixture (the "disposable Postgres" case from the source incident). **Live verification is NOT yet done** — the implementing environment has no host-rooted systemd, so `systemctl show <docker-<id>.scope> --property=MemoryMin` after a real deploy, and a genuine over-ceiling refusal, are deferred to whoever merges with host access (see `nyxloom-trove/archive/ciu-P50-REPORT.md`) |

| CIU-95 | **No preflight walks the slice tree to confirm a declared `memory.min`/`memory.low` would actually be effective — only the ancestor-chain VALUES are checked, never the `memory_recursiveprot` mount flag those values depend on.** `check_slice_memory_min`/`check_memory_min_ancestor_chain` (`src/ciu/governance.py:827`/`908`, S15.16) walk UPWARD from a named slice checking each ancestor's declared `MemoryMin`, but neither checks whether `/sys/fs/cgroup` is actually mounted with `memory_recursiveprot` — and `modern-debian-tools-python-debug/host-setup/CGROUP-NOTES.md` §5 documents, with a live incident (game host, 2026-07-17), that this flag can be silently stripped by a runtime remount: *"a slice's MemoryLow/MemoryMin does not reach the container pages below it — every floor and soft protection in both tiers silently protects nothing, while `systemctl show` happily reports the value you set."* A ciu deploy against a host in that state would report the ancestor chain "OK" (every declared value present and numerically adequate) while the actual protection is completely inert — a false-positive preflight, not a missing one. Filed alongside CIU-94's `dev-memory_min_guaranteed.slice` design work (dstdns D-373) which depends on this preflight actually meaning something. Second, related gap: nothing in governance.py walks **downward** (parent → children) at all — only upward ancestor checks exist — so there is no way to warn "this slice's `MemoryMin` protects OTHER, unexpected children too" (the proportional-surplus-redistribution hazard `CGROUP-NOTES.md`'s new "Per-container memory.min guarantees" section describes for a shared tier). Proposed: (a) add a `memory_recursiveprot` mount-flag check to the existing ancestor-walk functions (`grep cgroup2 /proc/mounts` for the flag, exactly `mdt-host-check.sh`'s own check — that script already treats this as FAIL not warn, for good reason) so a preflight can't report a green ancestor chain the flag itself has invalidated; (b) a downward enumeration (`cgroup.procs`/`cgroup.subtree_control` walk under a named slice, or `systemd-cgls`-equivalent) surfaced as an informational preflight note when a slice carries any `MemoryMin`/`MemoryLow`, listing every OTHER occupant that would share in surplus redistribution. Related but distinct from existing tooling: `scripts/cgroup-profiler`'s `--damon`/effective-limits-table already reports ancestor-vs-declared limits for a single *profiling run's* target, on demand — this entry is about a standing *deploy-time* preflight gate, not an on-demand observability report; the two could share the effective-limits computation rather than reimplement it | Medium | **FIXED** 2026-09-08 (ciu-P50, alongside CIU-94). Specified as SPEC.md **S15.22** (`docs/SPEC.md:3580`). **(a) the mount flag:** `governance.check_memory_recursiveprot` (`src/ciu/governance.py:1105`) reads `/proc/mounts` directly (no `findmnt` subprocess, unlike `mdt-host-check.sh`), finds the `cgroup2` line and tests its options for `memory_recursiveprot` as a whole comma-separated token. Deliberately a SEPARATE function called ONCE from `governance_slice_preflight` (`src/ciu/deploy.py:1568`), and only when some stack in the selection actually declares `mem_min` — it is a host-wide property of the mount, not a per-slice/per-ancestor one, so folding it into the existing ancestor walk would re-run an identical, slice-independent check once per ancestor per slice for zero extra information. Severity is **ERROR** (raises under the default `ciu.exit_on`), matching `mdt-host-check.sh`'s own FAIL-not-warn treatment and deliberately stronger than the `[S15.16]` ancestor-chain WARN sitting two lines below it: blast radius, not confidence — an inadequate chain scopes to ONE slice, a missing mount flag invalidates EVERY declared `mem_min` on the whole host at once. A pure cgroup-v1 host (no `cgroup2` line) abstains rather than falsely accusing. **(b) downward enumeration:** `governance.enumerate_slice_children` (`src/ciu/governance.py:1051`), built on `governance.CGROUP_ROOT` (`src/ciu/governance.py:307`) and `governance.slice_cgroup_path` (`src/ciu/governance.py:1004`, a pure reversal of `slice_ancestor_chain` into the cgroupfs's nested-directory layout), reads straight from cgroupfs with `pathlib` — the technique ported from `host-setup/scripts/mdt-slice-memory-min-low-audit.py`, no `systemctl`/`docker` per child. Its contract carefully separates `None` (ABSTENTION — not host-rooted; a devcontainer's own `/sys/fs/cgroup` is its OWN namespace-local root, so walking it would enumerate the wrong tree and report it as the right one) from `[]` (a DEFINITIVE zero — slice inactive or genuinely empty). Rather than shipping only as an informational preflight note, this primitive is load-bearing: it IS the sum CIU-94's admission control decides on. The shared effective-limits computation with `scripts/cgroup-profiler` suggested in this row was NOT done — the two still compute their own; that remains open if anyone wants it |
| CIU-96 | **`governance.check_mem_min_admission` / `deploy.mem_min_admission_check` (CIU-94/S15.23, `src/ciu/governance.py:1170`, `src/ciu/deploy.py:1236`) double-count a stack's own already-running prior instance on redeploy, and can spuriously refuse a no-net-change redeploy.** Admission sums every CURRENT occupant of the target slice (`governance.enumerate_slice_children`, CIU-95) with no notion of "this candidate is a replacement for an occupant already in that sum," and `mem_min_admission_check` runs before `_run_stack` stops the entry's own previous container. Found by ciu-P50's own adversarial code reviewer (2026-09-08), not by the implementer. Concretely: a slice sized correctly for its intended occupant(s) — exactly what `CGROUP-NOTES.md`'s sizing doctrine calls for, and exactly the case "an exactly-full slice still admits" (S15.23) is designed to allow — will refuse EVERY subsequent redeploy of a stack that already fully claims its ceiling, even though the net claim across the whole operation never changes; an ordinary config/image-update `ciu deploy` of a continuously-processing workload (CGROUP-NOTES.md's own motivating case) is arguably the MORE common path than a first deploy, not an edge case. Distinct from the already-accepted concurrent-admission race (CGROUP-NOTES.md's alternatives table: a graceful over-admit between two DIFFERENT stacks) — this is a spurious hard refuse of the SAME stack replacing itself. Documented as a known v1 limitation with an operational workaround (provision headroom for the redeploying stack's own claim, or `ciu down` before `ciu deploy` for guaranteed-slice stacks) in SPEC.md S15.23 and CHANGES.md rather than shipped silently. Proposed fix: exclude an entry's own current occupant(s) from the live sum before admitting its replacement — needs correlating a live cgroup child (an opaque `docker-<id>.scope` name) back to the SPECIFIC CIU entry that owns it, which nothing at the admission call site currently has (no container-name or compose-label correlation is available pre-`_run_stack`); real follow-up work, not a one-line patch | Medium | FIXED 2026-09-08 by **ciu-P51**, by the container-name correlation route (approach 1 of the two the handoff sketched). New `deploy._entry_prior_instance_scopes` (`src/ciu/deploy.py:1236`) reads the entry's PRIOR rendered `ciu.compose.yml` — still on disk at admission time, because the render happens inside `_run_stack`, AFTER the check — and for each non-exempt service walks the same chain `apply_mem_min_injections` already walks in the other direction (`container_name` → `_inspect_state` `.State.Pid` → `governance.container_transient_scope`), landing on the same `docker-<id>.scope` names `enumerate_slice_children` reports as child cgroups. `governance.check_mem_min_admission` (`src/ciu/governance.py:1170`) takes those as a new keyword-only `exclude_scopes` and drops them from the live sum by NAME INTERSECTION (never by subtracting an assumed value); `deploy.mem_min_admission_check` (`src/ciu/deploy.py:1400`) threads them through and logs the exclusion at `[INFO]`. **Approach 2 (label correlation) was rejected on evidence, not preference:** `governance.build_injections` emits only `cgroup_parent`/`mem_limit`/`memswap_limit`/`mem_reservation`/`cpus`/`blkio_config` (plus the KSM `environment`/`volumes` opt-in — still nothing label-shaped) — there is NO existing label infrastructure to build on, so that route meant inventing a labeling scheme, which the package's own scope explicitly forbade. Fails closed in every direction: no prior compose file (a genuine first deploy), unreadable/malformed YAML, no services, an exempt or unnameable service, a stale name, or a stopped container each yield no scope, so nothing is excluded and admission behaves exactly as before. **The dangerous direction is NOT unreachable in principle, per ciu-P51's own adversarial reviewer**: Docker's name uniqueness only guarantees at most one container holds a name at an instant, not that a name read out of a possibly-stale prior compose file still resolves to THIS entry's container — over-exclusion needs a stale name since claimed by a DIFFERENT entry AND that entry's container sharing the SAME guaranteed slice (exclusion is by intersection against `enumerate_slice_children`, so any other slice's container can never be dropped regardless); CIU's `{project}-{env}-{service}` naming makes the collision unlikely but does not rule it out — a known, low-probability residual risk, documented as such in SPEC.md and `deploy.py`'s own docstring, not a proven-impossible one. SPEC.md S15.23's known-limitation callout is replaced with the fix's own description (the separate concurrent-admission over-admit is called out there as still open and deliberately accepted). Oracles: `TestMemMinAdmissionExcludesOutgoingInstance` (`tests/tests/test_ciu_governance.py`, 7 tests — first-deploy regression guard, the redeploy fix, the exclusion-dropped controlled-wrong-implementation pinned as its own test, a DIFFERENT stack still refused, a second concurrent instance of the SAME stack still refused, a non-occupant exclusion as an exact no-op) + 9 tests in `tests/tests/test_ciu_deploy_actions.py` covering the correlation itself and the wiring |
| CIU-101 | `tests/tests/test_ciu_engine_luna_medium97.py::test_engine_module_guard_help_exits_cleanly_without_warning_summary` intermittently fails `assert all(item.category is RuntimeWarning for item in caught)` — some OTHER warning category (not identified further) is being caught alongside the expected `RuntimeWarning` in at least one full-suite run. Found by ciu-P51's adversarial reviewer (2026-09-08) while independently reproducing CIU-91's race — 1 failure in 15 full-suite (`run-ciu-tests.py`, `-n auto --dist loadfile`) runs against plain `main` (no ciu-P51 changes present at the commit tested), so this is unrelated to CIU-91/CIU-58/CIU-96/CIU-88 and pre-existing on `main`. Not investigated further — filed for visibility, same as CIU-58 was originally | Low | FIXED 2026-11-04 (9323e2e77) — probable cause: a finalizer warning (ResourceWarning/other category) from an earlier test landing in the `simplefilter("always")` window; the test now `gc.collect()`s first and asserts only that no non-RuntimeWarning originates from the ciu package. Root cause was not reproduced locally, so reopen if it recurs |
| CIU-99 | **`ciu host enroll`'s printed one-liner names an installer whose *install* step cannot resolve an asset for ciu — ciu releases publish a bare wheel, not the release BUNDLE `get.py` downloads.** `cmru get-py`'s emitted installer resolves `<tag><asset_suffix>` (cmru `docs/SPEC.md` S6.3 step 3) from the GitHub release, verifies its SHA256 + minisign manifest, stages it and installs any `[[project.installer.wheels]]` it carries into a private venv. ciu's `[steps.push]` runs `cmru.handlers wheel-publish`, whose only assets are `ciu-<version>-py3-none-any.whl` + its `.sha256` (plus, since ciu-P52, `get.py` itself via `--extra-asset`) — there is no `ciu-v<version>.tar.xz`, no `manifest.json`, and the wheel's own filename does not match `<tag><asset_suffix>` under ANY suffix, because the tag is `ciu-v7.11.0` while the wheel is `ciu-7.11.0-py3-none-any.whl`. Consequence: the one-liner S14.7a prints is correct and its URL resolves (the `get.py` asset is real), but a target admin who runs it WITHOUT `--no-install` gets an install-step failure, and S14.7c's `ciu version` proof then fails with the tagged "key accepted but ciu is not installed" refusal — the enrollment stops one step short of its own contract ("enrollment ends at 'ciu can SSH in, and ciu is installed there'", proposal §10). Found by ciu-P52 while wiring `[project.installer]`, not by a consumer. Not fixed there because the fix is release machinery, not enrollment logic, and the package's own scope was the verb: it needs a build step that assembles a `ciu-v<version>.tar.xz` containing `vendor/ciu-*.whl` + a `manifest.json` with the wheel's sha256, and a publish step that attaches it — i.e. moving ciu from cmru's wheel-project shape toward tls-edge's tarball+installer shape, or adding a second artifact alongside the wheel. Interim, documented behaviour: `enroll --no-install` installs the deploy user + key + prints fingerprints, and the target's ciu is installed by whatever means the estate already uses. Oracles for the fix: a rendered `get.py install --version ciu-v<version>` against a real release resolves, verifies and installs a working `ciu` (the same container shape `tests/tests/test_ciu_host_enroll.py::TestEnrollEndToEnd` already builds), and S14.7's end-to-end chain then completes with the install step ENABLED — the controlled wrong implementation being a bundle whose manifest sha256 does not match the wheel it ships, which must fail verification before extraction | Medium | DEFERRED TO V8.2 — not built in v7 by operator direction (2026-10-04); host enrollment is redesigned in v8.2 |
| CIU-100 | **`docs/SPEC.md` S14.7a specifies `--controller`'s auto-default source as `topology.external.public_fqdn`, but no config path in ciu ever sets that key — the real, established equivalent elsewhere in this codebase is `infrastructure.public_fqdn`** (`src/ciu/workspace_env.py:392`'s own resolution order, `docs/SPEC.md:219`). Confirmed by grep: `topology.external.public_fqdn` appears NOWHERE else in the source or docs except S14.7a's own text and `src/ciu/host_enroll.py`'s literal implementation of it (`resolve_controller`, `cli.py`'s own help text). Practical consequence: `ciu host enroll`'s documented convenience — "defaults from the declared controller, `--controller` only required when it is not declared" — never actually fires in real use, because the config key it reads is never set by anything; every real invocation silently requires `--controller` explicitly, with no error pointing at WHY the default never applied (the code correctly refuses with a clear message when NEITHER is present, so this is not a silent wrong answer, just a silently-dead convenience). Found and flagged, not fixed, by ciu-P52 (implementing S14.7 literally as written is the correct call per a fresh implementer's own scope — AUTHORING.md "product decisions are decisions, not silent workarounds" — this is a normative-text question for S14.7's own owner, not an implementation bug). Proposed fix: either correct S14.7a/proposal text to read `infrastructure.public_fqdn` (and `resolve_controller` to match) if that key is genuinely the intended source, or explain in S14.7a why host-enrollment needs a DIFFERENT, new config key than every other public-hostname consumer in this codebase — whichever is right, `resolve_controller` (`src/ciu/host_enroll.py:93-110`) and `cli.py:454`'s help text need to agree with the corrected spec | Low | DEFERRED TO V8.2 — not built in v7 by operator direction (2026-10-04); host enrollment is redesigned in v8.2 |
| CIU-102 | **A `post_compose` hook cannot read back a secret IT ITSELF persisted through S9.4a — `ctx.secret_file(name)` resolves DECLARED directive names only and raises `KeyError` for every hook-persisted one, which is by definition every S9.4a name** (S9.4a's own uniqueness rule forbids declaring one). Mechanism, read from installed ciu 7.11.0 source: `engine.py`'s `_secret_file` closure iterates `specs` (the output of `secret_directives.discover`) and `raise KeyError(name)` on a miss; hook-persisted names live only in `<stack>/.ciu/secrets/.hook-persisted.toml`, which nothing on the HookContext exposes. `ciu secrets list`/`reset` DO see them (`secret_materialize.hook_secret_rows`), so the provenance is tracked — it is only the hook-facing read that is missing. Why this is not theoretical: an idempotent hook that mints a credential the provider reveals ONLY ONCE (a Mattermost personal access token; the same is true of many API tokens) has to distinguish three states on every re-run — (a) not minted, (b) minted and still stored, (c) minted but the store file is gone. Without a read-back it can only see (a) vs (not-a), so it either silently skips — leaving the consumer with no credential, forever, with no signal — or mints again, leaving a live orphan credential that cannot be revoked by value. Found by nyxloom-P109 (2026-09-09) while extending `nyxloom/mattermost/hooks/post_compose_provision.py`; worked around there by computing `Path(ctx.stack_dir) / '.ciu' / 'secrets' / name` directly, which is NOT reaching around the API — S9.4a states that path normatively — but it does hardcode a layout the context should own. Proposed fix: extend `_secret_file` to fall through to the hook-persisted store (it is the same directory `secret_materialize.stack_store(working_dir)` already returns for non-`GEN_LOCAL`/`ASK_FILE` specs, so this is a lookup-order change, not new machinery), or add an explicit `ctx.hook_secret_file(name)` alongside it. Oracle: a hook that returns `{'x': {'value': 'v', 'persist': 'secret'}}` on run 1 must, on run 2, be able to observe that `x` exists WITHOUT the value having to be re-minted; the controlled wrong implementation is a `secret_file` that returns a path for an undeclared name that was never persisted either (it must still raise, not hand back a path to a file that does not exist and never will) | Medium | FIXED 2026-11-04 (06f50a8c1) — `engine.py` `_secret_file` falls through to the hook-persisted provenance sidecar; a never-persisted name still raises; test `test_hook_secret_lookup_resolves_hook_persisted_name_but_not_a_never_persisted_one` |
| CIU-103 | `ciu up --dry-run` executes the live post_compose hook | Medium | FIXED 2026-10-04 |
| CIU-104 | Worktree create can recreate a different checkout’s live container | Medium | FIXED — exact container-name ownership preflight refuses another or unknown checkout before Compose up |
| CIU-105 | No intent guard for destructive actions on a rightful protected instance | Medium | PARTIAL — remaining design open |
| CIU-106 | Worktree records lack the immutable fork commit | Medium | FIXED 2026-09-11 |
| CIU-107 | Interrupted adopt resume can reset and destroy later commits | High | FIXED 2026-10-04 |
| CIU-108 | No CIU declaration for container nice/renice priority | Medium | OPEN |
| CIU-109 | `ciu profiles` writes generated config during a read-only listing | Medium | FIXED 2026-10-04 |
| CIU-110 | Governance applies implicit I/O and resource defaults | Medium | FIXED 2026-09-27 |
| CIU-111 | io.cost benchmark source and ownership remain undecided | Medium | DECIDED 2026-12-18 — OUT OF SCOPE for ciu; `iogovmon` owns the host, `mdt-cockpit` owns `dev-*` slices |
| CIU-112 | Rootless managed worktree teardown and removal | Medium | FIXED 2026-10-04 by CIU-126 |
| CIU-113 | Consumer recipe for a project-owned inspection stack | Low | OPEN — documentation candidate |
| CIU-114 | CLI grammar/help/wizard extension | Low | ADOPTED and released in CIU 7.21.0; follow-up parser and confirmation wiring remains |
| CIU-115 | CIU-owned outdated identity records block siblings and teardown | Medium | FIXED 2026-10-04 |
| CIU-116 | Worktree shared-infrastructure reuse is not declared in project config | Medium | OPEN — waiting for shareability measurements |
| CIU-117 | Worktree builds overwrite the primary checkout image tag | Medium | FIXED — linked-worktree Compose and Bake image tags include its instance id by default |
| CIU-118 | No supported resolve/exec API for services of any instance | Medium | FIXED 2026-10-04; RG-70 direct command path folded into `ciu exec`; service-discovery follow-up tracked as CIU-136 |
| CIU-119 | v7 clean cannot remove resources owned by a retired instance id | Medium | FIXED 2026-10-04 with CIU-115 |
| CIU-120 | Reserved; intentionally unused | — | UNUSED |
| CIU-121 | Reserved; intentionally unused | — | UNUSED |
| CIU-122 | Host enrollment replacement can lose the active key | High | DEFERRED TO V8.2 — not built in v7 |
| CIU-123 | Host enrollment does not pin/prove the installed CIU release | High | DEFERRED TO V8.2 — not built in v7 |
| CIU-124 | `ciu up --dir` rejects documented deploy and healthcheck actions | Medium | FIXED 2026-10-04 |
| CIU-125 | Worktree create cannot start a committed worktree-specific environment | Medium | FIXED 2026-10-04 |
| CIU-126 | CIU rejects its own valid rootless worktree record and siblings can block lifecycle verbs | Medium | FIXED 2026-10-04 |
| CIU-127 | `ciu down` cannot stop one stack without targeting the whole project | Medium | FIXED 2026-10-04 |
| CIU-128 | Worktree reports `ready` before committed nested roots are prepared | High | FIXED 2026-10-05 |
| CIU-129 | `assay.toml` runs pytest with `--maxfail=1` plus coverage, so a failing run writes no coverage report and assay reports NO_MEASUREMENT instead of naming the test | Medium | FIXED 2026-10-13 by Assay B146 diagnostics; `--maxfail=1` retained for R2 early exit |
| CIU-130 | `ciu host upgrade <host> --version X`: upgrade an enrolled host's pinned ciu over the push-over-SSH path | Medium | OPEN — v8.2 (cmru program 2026-10, O9) |
| CIU-131 | The real-system `get.py enroll` oracles (O2/O3, ciu `enroll` lane) are in no automated release gate since the move from cmru | High | FIXED 2026-10-14 — registered CMRU gate and wheel/source preflight passed on `fcffeee8c`; controlled break failed on the intended key-duplication assertions |
| CIU-132 | Outdated-identity guard blocks a stopped stack's data-preserving migration and is not told ownership drift or stale persisted hostnames | High | OPEN |
| CIU-133 | `ciu up` hangs forever at "STEP 10/17 Resolving and materializing secrets" for a stack that IS its own ciu root (stack files in the root directory, the `mattermost/` and `pwmcp/` layout) when any GEN_LOCAL secret is declared. **Observed (2026-10-07, `ciu up --dir mattermost -y`):** `/proc/locks` listed the same PID as both holder and waiter (`->`), wchan `locks_lock_inode_wait`. `secrets/materialize.py::materialize` took `_flock(stack_dir/.ciu/lock)` and then `_flock(repo_root/.ciu/lock)`; with `stack_dir == repo_root` both are one file, flock locks an open file description, so the second `os.open()` + `LOCK_EX` blocked on the process's own first lock | High | FIXED 2026-10-07 (`dca8e1f75`): the project lock is taken only when `realpath(stack_lock) != realpath(project_lock)`, so a symlinked stack dir that resolves to the root is also covered; the stack lock already serializes the project store in that layout. Order for distinct files is unchanged (stack, then project, S4.26). **Oracle:** `tests/tests/test_ciu_materialize_self_root_lock.py` — real-flock subprocess with an 8 s timeout for `stack_dir == repo_root` and for a symlink to the root (both FAIL by timeout with the fix reverted, PASS with it), plus a `_flock` spy asserting both locks, stack first, for distinct paths. Sweep of every other `.ciu/lock` / flock site (`persist_hook_secret`, `materialize_host_secrets`, `worktree._allocation_lock`, `worktree_budget_slot`, `workspace_lock`) found no other same-file nesting |
| CIU-134 | Worktree removal can finish `ciu clean` and then fail deleting the checkout due to protected descendants, leaving a partial Git/CIU lifecycle state with no supported root-assisted retry | High | FIXED (2026-11-02) — exact-branch `--root-escalation` invokes the S6.5 helper only after Git reports a permission failure; durable cleanup/Git identity permits safe resume after registration loss. Retry dispatch re-derives the host path, compares it with the shared record, and checks captured parent/target identities inside the helper. Recursive binds and nested mounts are refused. Deferred resume re-walks the checkout against its checkpoint with a hard entry limit. CIU-151 remains open for live physical owner-label verification. |
| CIU-135 | Managed worktree overlay recovery, reset retries, network ownership, and explicit `ensure` constraints can be ambiguous or silently ignored | Medium | FIXED in main (landed in the ungated 7.17.0 line); the 7.18 wave repaired its drifted tests (182 failing + 36 erroring), covered its remaining branches (100% line and branch) and added record schema 6 for Run-Gate — gate evidence in the 7.18 release notes once cut (see `ciu/CHANGES.md` [Unreleased]) |
| CIU-136 | `ciu resolve` does not report live attached networks, aliases, derived URLs, or a nonzero status for an absent service | Medium | OPEN — extend the existing service-discovery follow-up from CIU-118 / nyxloom NL-38 |
| CIU-137 | `ciu clean` can delete host data after failed Compose teardown or follow a symlinked `vol-*` path outside the stack | High | FIXED (verified in code 2026-11-04) — `engine.py:688-703` refuses on failed compose down, `engine.py:1039-1049` refuses symlinked or escaping `vol-*`; tests `tests/tests/test_ciu_cov_wave_a.py:62,108`; landed in `24e9d87d6` |
| CIU-138 | Worktree removal cleans only the selected nested CIU root before deleting a checkout containing other committed roots | High | FIXED 2026-11-04 (ac6d1bc35) |
| CIU-139 | `ciu resolve --root-folder P` (and likely `ciu exec`) does not seed its environment from P's instance record, so an unprimed shell fails with missing `INSTANCE_ID`/`REPO_ROOT`/... while `ciu env print --root-folder P` succeeds | Medium | FIXED 2026-11-04 (428f19310) (filed 2026-10-15, dstdns deep review C04 F06) |
| CIU-140 | Private locked env generation prints a traceback for expected workspace errors | Low | FIXED (verified in code 2026-11-04) — `worktree.py:1995-2011` `_generate_env_with_lock_held` catches `WorkspaceEnvError` and prints `[ERROR]`, exit 1; test in `tests/tests/test_ciu_worktree.py`; landed in `1fa737782` |
| CIU-141 | No stack-scoped one-shot `ciu run`; gate lanes must reuse a persistent service or launch containers outside CIU's rendered network/secrets/mount/cgroup/user contract | Medium | IMPLEMENTED on `ciu-run-20261105` (unreleased; C1–C5). See the detailed entry below and `docs/SPEC.md` S8.9 for the contract. |
| CIU-142 | A managed worktree that is rebased keeps its spent `fork_point_sha` in `ciu.worktree-instance.json`, and no `ciu worktree` verb re-records it, so run-gate's derived base (SPEC R-35a: merge-base must equal the recorded fork point) refuses `NOT_RUN no-base` and every later gate needs a hand-passed `--base` | Medium | FIXED 2026-11-04 (ac6d1bc35) |
| CIU-144 | `ciu resolve --json` and `ciu check --json` in a linked worktree put the `[CIU-117] project-built images use worktree tag suffix ...` notice on STDOUT ahead of the JSON document whenever a selected stack declares Compose `build:` (`engine.scope_worktree_compose_images` bare `print`, `engine.py:1278`), so every JSON consumer fails to parse; a regression of CIU-84's S13.4a sweep | Medium | FIXED 2026-11-04 (428f19310) (filed 2026-10-15, dstdns P243, ciu 7.16.0) |
| CIU-146 | `ciu down --profile NAME` (and `--phases`) stops EVERY project container: `action_stop` matches the whole `^{project}-{env}-` prefix and never reads the selection, while `ciu down --help` says `--profile` restricts to the named host profile | High | FIXED 2026-11-04 (98fd3677d). Filed 2026-10-15 from dstdns (deep-review run, main 02ed2c8b), ciu 7.16.0. See the CIU-146 section |
| CIU-147 | `ciu up` reports success for a stack whose rendered, bind-mounted config file changed, while the running container keeps serving the OLD config: Compose's recreate diff hashes the service definition, not the content of a bind-mounted file, and CIU never forces a recreate or warns | Medium | FIXED 2026-11-04 (98fd3677d) |
| CIU-148 | `docs/SPEC.md` S15.20 and `docs/DESIGN-NOTES.md` D8 cite dstdns `docs/KSM-OPTIN-MEASUREMENTS.md`, which dstdns merged into `docs/RESOURCE-GOVERNANCE.md` (dstdns docs-sync W20) | Low | FIXED 2026-11-04 (60685e456) — both citations repointed to dstdns `docs/RESOURCE-GOVERNANCE.md` (sections 4 and 6); `grep -rn KSM-OPTIN-MEASUREMENTS docs` now only matches the backlog |
| CIU-149 | `tests/tests/test_ciu_cli_worktree.py::TestWorktreeCreateDispatch::test_forwards_all_options` fails in the registered `ciu` lane (and on origin/main): `--profile` without `--root-folder` hits the S16 selected-root refusal because ciu's own directory is not a CIU root, so `--maxfail=1` ends the lane as EMPTY_COVERAGE | Medium | FIXED (verified 2026-11-04) — `14b037d8a` "supply selected root in dispatch fixture" is an ancestor of main; `test_forwards_all_options` passes (test_ciu_cli_worktree.py green in the tester image) |
| CIU-150 | `ciu up` preflight cannot prove a named governance slice is loaded on the Docker host from a cockpit (the `systemctl` check is skipped as inconclusive) and does not look at compose-authored `cgroup_parent` at all, so a stack such as cgprofile's can start under an implicit unbounded slice | Major | FIXED 2026-11-04 (c2a7285d5) for the preflight scope: `governance_slice_preflight` checks literal compose-authored `cgroup_parent: <name>.slice`; definitely-absent refuses (exit 2); inconclusive (cockpit) WARNs and continues, per the operator decision recorded in the bug-fix program. Jinja-templated `cgroup_parent` values are not examined (only the governance-table path covers those). Interim cgprofile 1.1.0 daemon-side refusal stays |
| CIU-151 | `ciu worktree rm` cannot find a CIU root in an old checkout, so it refuses and only `--force` works (found 2026-10-05; operator-reported again 2026-10-21, text not recorded); related to CIU-115 (stale identity file) and CIU-134 (partial removal, third reproduction 2026-10-21) | Medium | OPEN — stage-1 code and simulated physical-path tests are in place, but physical owner-label behavior still needs live verification on a stack. `--force` can still strand resources after failed or unverifiable cleanup. |
| CIU-152 | Worktree record schema v6 producer contract: `base_ref` pinned to the fork SHA, moving base named separately as `base_branch_ref` (the contract run-gate 24.1.0 reads) | Low | FIXED in the 7.18 wave by CIU-135 (ciu now emits schema 6); verified 2026-11-04: `worktree.py:476` `base_branch_ref` field is recorded and serialised (`:547`), shipped in 7.18.0 |
| CIU-154 | `ciu worktree branches -y` judges a checkout by `git status --porcelain`, which omits ignored files, then removes it with a `git worktree remove` that deletes them: a Git-clean checkout holding resumable `.assay/` mutation progress is classified `prunable` and silently destroyed, and the hint calls it "safe to remove" | High | FIXED (2026-11-02) — survey/prune and rm expose bounded ignored-state inventories, block `.assay/` and any `vol-*` path component absent exact consent, require separate exact consent for dirty checkout changes, recheck before deletion, and disclose unclassified ignored paths; schema 3 |
| CIU-153 | `ciu worktree rm` deletes the branch with `git branch -D` even when it is not merged, with no `--keep-branch` and no documentation of it: unmerged commits survive only in the reflog (found 2026-10-19; 12 unmerged branches lost from one cleanup batch) | High | FIXED — default rm deletes only a tip proven merged into the recorded base, keeps and reports an unmerged tip; `--keep-branch` and `--delete-branch` expose explicit policy; library uses expected-tip compare-and-delete (2026-11-02) |
| CIU-155 | CIU's suite loses fixture-owned monkeypatches and later launches `python -m ciu.cli` in a child that cannot import CIU when no distribution is installed | Low | FIXED — scoped patch contexts preserve fixture patches; the full suite passes with a source-importing runner and clean child venv (2026-11-02) |
| CIU-156 | Protected-state consent shows no reason, and size alone now triggers it | Low | FIXED (2026-11-02) — `protected_reason` in message and JSON |
| CIU-157 | The post-clean recheck refuses a harmless class downgrade | Low | FIXED (2026-11-02) — only escalation refused |
| CIU-158 | The ignored-state walk has no total limit per checkout | Low | FIXED (2026-11-02) — total limit; remainder protected |
| CIU-159 | Worktree create/rm should snapshot and delete the project's declared CoW paths | — | OPEN |
| CIU-160 | Derive `docker_gid` from the effective Docker socket and remove the `DOCKER_GID` input/export | — | FIXED IN THIS BRANCH (PKG-7, 2026-12-17); gid `stat`ed from the effective socket (no group name, no export), `getgrnam("docker")` gone, no alias, refusal names every path + both escapes; test + live probe |
| CIU-161 | Worktree create fails multi-root preparation on a missing Docker gid and ignores `--branch` | — | FIXED 2026-11-05 |
| CIU-162 | `ciu env generate` creates unused consumer networks; `ciu up --dry-run` creates a network and attaches the devcontainer | — | FIXED IN THIS BRANCH (PKG-11, 2026-12-18): the network step is split and a dry run REPORTS it (`workspace_env.plan_workspace_network`, SPEC S2.8e); `env generate`, including a worktree's preparation children, creates no unused consumer-stack network; `tests/tests/test_ciu_162_165_dry_run_purity.py`; live consumer-stack probe not run |
| CIU-163 | A standalone CIU root that is not a git repository cannot generate its environment or deploy | — | FIXED in branch `ciu-pkg6-s16-git-shape-20261217` (unreleased; the Git-derived facts are recorded as ABSENT) |
| CIU-164 | The S6.5 root-helper preflight blocks hostdir creation in a devcontainer | — | FIXED 2026-11-05 |
| CIU-165 | A dry run creates operator-owned hostdirs that break the next real run | — | FIXED IN THIS BRANCH (PKG-11, 2026-12-18): the dry run takes CIU-227's pre-existing `plan_only` `create_hostdirs` path (witnessed, no code change); `tests/tests/test_ciu_162_165_dry_run_purity.py` |
| CIU-166 | Moving between a worktree and the primary changes identity, names and volumes without a supported way to preserve them | — | OPEN |
| CIU-167 | A new CIU root present only in a linked worktree fails the unconditionally derived primary-root budget probe | — | FIXED in branch `ciu-pkg6-s16-git-shape-20261217` (unreleased; operator decision 2026-12-17, option (a): absent policy = no cap, no lock) |
| CIU-168 | Remote verbs require generated local machine facts and a committed control checkout | — | FIXED 2026-11-05 |
| CIU-169 | Push-deploy preconditions are not checked or documented: remote command path, bundle parent and gitignore-without-git | — | FIXED 2026-11-05 |
| CIU-170 | `--host --dir` remote health/down dispatch runs outside the bundle or rejects the flag | — | FIXED 2026-11-05 |
| CIU-171 | Clean leaves remote/standalone compose and workspace networks behind | — | FIXED 2026-11-05 |
| CIU-172 | A legacy worktree record with a conflicting id blocks every worktree/up path | P2 | PARTIAL 2026-11-05 |
| CIU-173 | Worktree image-ref suffixing misses build-free project images | — | PARTIAL 2026-11-05 |
| CIU-174 | Failed worktree preparation and manual checkout removal leave records without a complete remedy | — | PARTIAL 2026-11-05 |
| CIU-175 | Non-thin remote push ships host secrets, `ciu.env` and ignores bundle exclusions | P1 | FIXED 2026-11-05 |
| CIU-176 | A standalone-root worktree renders the primary checkout's defaults during `ciu up --dir` | Major | FIXED 2026-11-05 |
| CIU-180 | Worktree `ciu up` refuses on the primary checkout's outdated generated facts | P2 | FIXED 2026-11-05 |
| CIU-181 | Devcontainer cleanup aborts on the root-helper preflight and read-only ignored files strand the checkout | P2 | FIXED 2026-11-05 |
| CIU-182 | `worktree rm --force` can deregister before deletion and has no complete dry-run | P3 | FIXED 2026-11-05 |
| CIU-183 | Adopting a deregistered leftover does not prove resource and lease cleanup | P3 | FIXED in branch `ciu-pkg19-adopted-leftover-20261222` (unreleased; identity-scoped clean + lease release before the delete, refusal otherwise, dry-run prediction) |
| CIU-184 | Adopt leaves a recovery-required record that ensure cannot resume | P2 | FIXED 2026-11-05 |
| CIU-185 | Unbaked worktree images either pull-fail or silently run main's stale `:local` tag | P2 | PARTIAL |
| CIU-186 | Worktree bake needs shell exports and names the main checkout's template | P3 | PARTIAL |
| CIU-187 | Worktree removal after up needs repeated flags and leaves container-owned data | P3 | PARTIAL |
| CIU-190 | The CIU R2 lane lacks the cgroup observer required for mutation measurement | — | FIXED 2026-11-05 |
| CIU-191 | Worktree removal with the primary's sourced environment tore down the primary's containers | — | FIXED 2026-11-05 |
| CIU-192 | An empty `CONTAINER_UID` export and leaked test environment made the release gate flaky | Major | FIXED 2026-11-05 |
| CIU-193 | `ciu down`/`stop` do not ownership-filter containers sharing deploy tags | Medium | FIXED 2026-11-11 on `ciu-193-down-owner-20261111` (unreleased) |
| CIU-194 | Governance tests depended on ambient `CGROUP_PARENT_DEV_BACKGROUND` forwarding | Major | FIXED 2026-11-05 |
| CIU-195 | R2 mutation survivors in clean ownership and worktree helpers had no behavioral tests | Minor | FIXED 2026-11-05 |
| CIU-196 | A release-gate retry test depended on filesystem timestamp granularity | Major | FIXED 2026-11-05 |
| CIU-197 | Adopt ended recovery-required and ensure could not resume the runtime-network verifier | Major | FIXED 2026-11-05 |
| CIU-198 | A clean failure removed some state, then exited with volumes and directories left behind | Major | EXPLAINED by CIU-200 |
| CIU-199 | Docker address-pool exhaustion had only a generic warning and left an empty network | Minor | PARTIAL 2026-11-05 |
| CIU-200 | Clean could remove containers before a missing reset label refused the run | Major | FIXED 2026-11-05 |
| CIU-201 | R2 mutation survivors left clean, adoption and dry-run guards unpinned | Minor | FIXED 2026-11-05 |
| CIU-202 | Worktree rm treated a global-only root as a stack and could partially clean sibling roots | Major | FIXED 2026-11-05 |
| CIU-203 | The CIU-gate dry-run test could not import CIU from its child checkout | Release-blocking | FIXED 2026-11-09 |
| CIU-204 | Sixteen removed Docker networks have no durable exact-name/ID evidence and no current inventory | Minor | OPEN 2026-11-10 |
| CIU-205 | `ciu up --dir` omits S3.12 selection facts, and the resolved selection is not recorded/guarded across invocations | Medium | FIXED 2026-11-11 on `ciu-205-dir-selection-20261111` (unreleased) |
| CIU-206 | No host-wide cross-checkout operator secret; an uncached stack can re-prompt or fail in another checkout only when neither an environment value nor a cached value is available, and env silently replaces a cached value | Medium | FIXED 2026-11-11 on `ciu-206-host-secret-20261111` (unreleased) |
| CIU-207 | Broad CIU R2 campaigns have no diff-scoped base or cost preflight for release planning | Major | OPEN 2026-11-11 |
| CIU-208 | Profile-mode `ciu up` drops a profile's `topology_overrides` from the per-stack engine render even though preflight renders and `ciu resolve` apply them | Medium | FIXED 2026-11-18 |
| CIU-209 | `ciu dev` bypasses `[ciu.instance] service_profiles` and the CIU-205 selection-record check | Medium | FIXED 2026-11-18 |
| CIU-210 | The CIU R2 lane is pinned to one worker in both tag-time configuration and its documentation-contract test | Major | PENDING on `r2-jobs-20261111` |
| CIU-211 | CIU R2 campaign 7241 survivor equivalences and seven bounded timeout decisions | Minor | KNOWN ISSUE/work record on `ciu-r2-tests-20261112` |
| CIU-212 | The CIU test suite has no per-test timeout, so non-terminating mutants exhaust the candidate budget | Major | OPEN 2026-11-12 |
| CIU-213 | Tests must scope process-wide `os.*` syscall fakes to the descriptor or path under test | Not rated in the entry | FIXED IN THIS BRANCH (PKG-18, 2026-12-18): the last two non-delegating fake-patches are scoped and delegate; mutation evidence in the entry |
| CIU-214 | `ciu down --dir PATH` rejects flags that `ciu down --help` lists (`--yes`, `--phases`, `--i-understand-this-is-protected`) | Minor | FIXED 2026-11-18 (`6776a1a0f`, verified an ancestor of origin/main 2026-12-17) |
| CIU-215 | Linked-worktree exec runners rendered by CIU 7 lack the git common-dir mount, so every assay lane fails with GIT_FAILED | Major | FIXED 2026-11-18 in ciu 7.26.0 (opt-in `[<stack>.linked_worktree] git_common_dir`; live probe passed, see the entry) |
| CIU-216 | `ciu worktree create` renders no `ciu.global.toml` when `DOCKER_HOST` is unset and the socket is at a non-default path | Minor | PARTIAL IN THIS BRANCH (PKG-11, 2026-12-18): the ciu half is the prepare-only INFO naming `ciu render`/`ciu up` (`tests/tests/test_ciu_216_create_info_names_the_renderer.py`); the early refusal is a cross-project request in run-gate-project (vbpub-core) |
| CIU-217 | The KSM ELF verifier accepts a program-header table whose declared entry size is zero (`e_phentsize = 0`) | Minor | FIXED 2026-11-18 (`7b9bbd337`; `_dt_needed_count` refuses `e_phentsize` below 56 when `e_phnum` is non-zero). **Index row corrected 2026-12-18 (PLAN-4 L4): it said "OPEN, strict xfail records it" while the body said FIXED — and the tree agrees with the BODY: `tests/tests/test_ciu_ksm.py::test_zero_program_header_entry_size_is_refused` is a passing oracle, no xfail marker** |
| CIU-218 | `ciu host enroll` cannot install an opt-in forced-command key for the fleet campaign runner | Major | FIXED 2026-11-27 in this branch (CIU-218 fix round 1) |
| CIU-219 | The packaged ciu skills have no grammar or coverage oracle, so a released verb can be absent from the text a consumer's agent reads | Minor | FIXED IN THIS BRANCH (PKG-10, 2026-12-18): `tests/tests/test_ciu219_skill_surface.py` (SPEC S10.9) |
| CIU-220 | Subprocess output loops wait for pipe EOF and can hang after the child has exited | High for unattended runs | FIXED IN THIS BRANCH (P-core-10) for `run_cmd` + Compose-up; CIU-233 owns the remaining 17 captured sites |
| CIU-221 | `ciu up --dir` applies no profile `topology_overrides` to the per-stack render, unlike profile-mode `ciu up` after CIU-208 | Medium | FIXED IN THIS BRANCH (PKG-11, 2026-12-18): `up --dir` carries the profile's accumulated `topology_overrides` over its own chain (SPEC S3.12 item 1, S7.4); `tests/tests/test_ciu_221_dir_topology_overrides.py`; `env_overrides`/`compose_profiles` stay open |
| CIU-222 | `ciu up` in a standalone, non-git instance directory (the PWMCP instance a cockpit image ships) aborts at the S16.3 git requirement, and a bare `git init` still fails (no `HEAD`) | Minor | FIXED in branch `ciu-pkg6-s16-git-shape-20261217` (unreleased; option (a), measured possible) |
| CIU-223 | The four CIU-215 tests leave git auto-maintenance children behind, so assay's R0 subreaper reports a leaked process tree | Major for CIU R2 baselines | FIXED 2026-11-18 (`132f7bebb`; tests only) |
| CIU-224 | ciu's `SeverityStream` is a private copy of the severity renderer (with the KI-184 defect) instead of cli-extended's shared renderer | Minor | FIXED IN THIS BRANCH (P-core-10) |
| CIU-225 | ciu's release gate still runs `cmru tester-gate`, which is being retired (cmru KI-191) | Minor | PARTIAL IN THIS BRANCH (PKG-10, 2026-12-18): the coverage gate is `run-gate ciu-gate`; the enroll half stays OPEN (the P-core-11 design note decides its isolated Docker daemon) |
| CIU-226 | A site override can replace a hook list the defaults require, silently dropping a stack's validator hook | Medium | FIXED IN THIS BRANCH (PKG-9, 2026-12-18); the new `hooks-required` stage (S9.1a) |
| CIU-227 | `ciu up` (also `--dry-run`) creates hostdirs before the S6.5 precondition check refuses | Medium | FIXED IN THIS BRANCH (P-core-11) |
| CIU-228 | `ciu up --dir <relative> --root-folder <root>` fails with `[no-ciu-root]`; how a relative `--dir` resolves with `--root-folder` is undefined | Minor | FIXED IN THIS BRANCH (CIU-254 package, 2026-12-18); SPEC S1.1c states the cwd rule and `engine._invocation_path` resolves `--dir` once at parse time; the entry's "joined twice" claim is withdrawn by measurement (no join of `--dir` and `--root-folder` exists) |
| CIU-229 | `ciu worktree rm`: a spurious first-attempt refusal, sibling roots without a generated identity refused, `--dry-run` reporting merged branches as kept-unmerged | Minor | FIXED IN THIS BRANCH (PKG-2, 2026-12-16); `__pycache__`/cache allowance plus the changed path named, one record-less refusal, mergedness against the configured upstream |
| CIU-230 | The S6.5 root helper has no default cgroup parent, and its refusal (`CGROUP_PARENT_DEV_INTERACTIVE` required) gives no remedy | Medium | FIXED IN THIS BRANCH (P-core-11) |
| CIU-231 | (a) `ciu up` with no `--dir` inside a stack dir of a multi-stack root used to be a silent rc-0 no-op; (b) `ciu down --dir <stack>` from the root refuses `[no-ciu-root]`, and `down --dir .` from a stack dir selects no stack | Medium | FIXED IN THIS BRANCH (P-core-11) for (a); (b) remains open |
| CIU-232 | procio's signal scope replaced the foreground one-shot's SIGTERM/SIGHUP forwarding handlers during `run_cmd` | Minor | FIXED IN THIS BRANCH (P-core-10 fix round 1) |
| CIU-233 | Nineteen deferred direct `subprocess.run(capture_output=True)` sites had no bounded post-exit drain (the ticket's "seventeen" was stale; the CIU-220 guard's own inventory is authoritative) | Minor | **FIXED-gating** (2026-12-18, `13f4a996d`+`dee2a38ab`+`c435e1297`; filed 2026-11-24 from the P-core-10 review) |
| CIU-234 | `procutil.run_cmd`'s helper-thread branch leaves the child running when a main-thread `KeyboardInterrupt` or `SystemExit` interrupts `worker.join()` | Minor | **FIXED (DELETED)** 2026-12-22 (L2, `bcaca136c`+`8b07fe515`): the branch and its `/proc` reap are REMOVED under cli-extended 0.8.1, the release the floor already names; the four contract arms stay green on the main-thread capture and the 10 ms poll residual dies with the reap. Interim workaround was `ce6899847`+`1ac6412e1` (PKG-16, 2026-12-18); filed 2026-11-24 from the P-core-10 review r2, finding M2 |
| CIU-235 | The CIU R2 lane's 5m per-candidate wall budget was shorter than the full suite, so an unkillable mutant was reported `BUDGET_EXCEEDED` and the lane could never report a survivor (now `budget_per_candidate = "auto"`, derived from the run's own baseline; liveness ends idle stalls only, and the working-candidate bound is the interim until Assay P4) | Major for CIU R2 evidence | FIXED IN THIS BRANCH (P-core-11 r2fix) |
| CIU-236 | Restricted-mode enrollment lacks a real-sshd acceptance test; `TestEnrollAgainstRealSystem` covers only ordinary enrollment | Minor | OPEN 2026-11-28 |
| CIU-237 | CIU's authorized_keys lock cannot serialize changes made by target-side writers that do not take the lock | Medium | FIXED IN THIS BRANCH (PKG-5, 2026-12-16); boundary stated in SPEC S14.7, CONSUMERS and CHANGES (lost update named), doc-oracle test + lock-held test |
| CIU-238 | Retry after a crashed first restricted add skipped the unrecorded-line refusal | Medium | FIXED IN THIS BRANCH (PKG-5, 2026-12-16); both scans run before the prepared-state clear, orphan marker/shape crash witnesses and the other-name guard |
| CIU-239 | `ciu worktree create` fails at env generation with `DOCKER_GID not found` where the Docker socket is hidden (pi controller sandbox) | Minor | FIXED IN THIS BRANCH (PKG-7, 2026-12-17); `create` completes without a gid and reports the endpoint BEFORE any Git work (offline arm CIU-248 verified unchanged); witnesses positive + negative |
| CIU-240 | `ciu worktree rm` refuses an instance created from inside a linked worktree that is gone | Minor | FIXED IN THIS BRANCH (PKG-2, 2026-12-16); identity by checkout path + common dir + branch, a removed worktree of the same repository accepted |
| CIU-241 | `ciu worktree refork` refuses a branch that is BEHIND the trunk (fully merged, trunk advanced) and reports it as diverged | Minor | FIXED IN THIS BRANCH (PKG-2, 2026-12-16); both containments accepted, only a genuine divergence refused |
| CIU-250 | `ciu status` is the ONE verb that never seeds from the root's own `ciu.env`, and its remedy told the operator to regenerate a file that already had every value | Medium | FIXED IN THIS BRANCH (PKG-1) |
| CIU-251 | A bare `ciu up` in a `standalone_root` + stack-at-the-root CIU root is a SILENT rc-0 no-op | High | FIXED IN THIS BRANCH (PKG-1) |
| CIU-252 | A mode overlay's own services carry no CIU ownership label, so `ciu down` in a worktree refuses to stop the containers its own `ciu up --mode` started | High for worktree instances using `--mode` | FIXED in branch `ciu-pkg6-s16-git-shape-20261217` (unreleased; both causes: the root-independent record lookup and the merged service set) |
| CIU-253 | PKG-5's `/run/lock` ownership check refuses the STANDARD sticky world-writable `/run/lock` (mode 1777, `0o1777 & 0o022 == 0o022`), so every `ciu host enroll` fails on a normal host and the `enroll` lane cannot pass: the lock-directory guard treated world-writable as unsafe without asking whether the sticky bit protects it | High (blocks any ciu release whose gate runs the enroll lane) | FIXED and RELEASED 2026-12-17 in **ciu 7.29.0** (tag `ciu-v7.29.0` -> `4d36883e4`, promoted `679e842bc`; fix `fd6137fb2`, docs `0cf324a0e`); the enroll lane passed inside the release gate (`11 passed, 155 deselected`, verdict PASS) and the fix also ships in that release's `get.py` asset, which is where `installer/enroll.py` lives |
| CIU-254 | A VENDORED ciu cannot find its own project root: `resolve_env_root` only tries `--root-folder` or a walk ABOVE the caller, and a vendored instance's root is BELOW it — so a consumer bundle invoked as documented (`<root>/bin/wp-aio init`, no `cd`) refuses `[no-ciu-root]` | High for any project that VENDORS ciu in its own root (blocks the documented install command) | FIXED IN THIS BRANCH (2026-12-18); S1.1b's vendored anchor (`<venv>/.ciu-root`, or the install root's unique marker child) sits between the flag and the walk at BOTH resolver sites, stale/inert by rule; READER only — no in-tree installer writes the opt-in marker |
| CIU-256 | CIU-249 carve (c-ii)'s mode-transition sweep is handed `merged.get("services")`, the CIU **configuration** model, which has no top-level `services` key (services are phase entries: `[deploy.phases.phase_1] services = [{path,name,enabled}]`). It is therefore always empty, so no container passes the `service in selected` filter and the sweep removes **every container of the project — including the ones `docker compose up` created and waited healthy seconds earlier**. A mode run's one-shot job is killed before it writes its receipt, so the caller waits out its full timeout | **High — RELEASED DEFECT**: shipped in ciu 7.30.0 (`e3e4e75db`, contained in tag `ciu-v7.30.0`). Blocks EVERY `--mode` run; `wp-aio` is the only estate project with modes, so no wp-aio instance can complete `init`/`configure` on 7.30.0 | **FIXED-gating** (2026-12-18, `685eb85b0`; filed by the `wp-aio` project controller, measured on a published `wp-aio-v0.1.1` root) |
| CIU-257 | `_detect_physical_repo_root`'s contract-2 fallback (`docker ps --format '{{.Label "devcontainer.local_folder"}}'`) returns a **same-value-for-every-repo_root** answer, so a NATIVE install at a non-mount path silently adopts ANOTHER project's physical root and identity: `get.py install` at `/srv/wp-aio-instance` (host, uid 0, none of this estate's devcontainers involved) generated `PHYSICAL_REPO_ROOT=/home/vb/volkb79-2/vbpub`, `INSTANCE_ID=cmqemn`, `DOCKER_NETWORK_INTERNAL=vbpub-cmqemn-network` — the vbpub COCKPIT's. The stack's hook bind `/wp-aio:ro` would have pointed at the wrong tree and its network would have collided with a RUNNING stack | **High for any native/standalone install**; silent, and it corrupts identity rather than failing | **FIXED-gating** (2026-12-18, `0bd1b13e6`; filed by the `wp-aio` project controller, measured on the HOST while deploying a prod instance) |
| CIU-258 | A `--shard K/N` with N above the candidate inventory produces EMPTY shards that report `status: ok`, so a STRICT `--merge-shards N` campaign can never merge — the failure reads as a crashed run, not a refusal | High for any sharded campaign | OPEN (2026-12-22); `select_mutation_shard` (`assay/src/assay/mutation_store.py:2975-2993`) validates `count` against `MAX_SHARD_COUNT` but NEVER against `len(candidates)`; filed in assay as **B655**. Also a plan-layer half: an empty plan on a `base_source = "request"` lane should WARN naming the resolved base (CIU-258 addendum) |
| CIU-260 | An empty-stderr decode `or ""` has no EFFECTIVE test, so the failing-command message can silently drop its `stderr:` context | Low behaviourally (the only survivor of the 2026-12-22 R2 campaign) | OPEN (2026-12-23); the covering test `test_error_message_contains_stderr` (`test_ciu_paths_procutil.py:265`) is a FALSE ORACLE — its marker is also inside `cmd_str`, which the message renders unconditionally, so it passes on BOTH mutation arms. Probe `"\nstderr:\n" in msg` distinguishes them (verified) |
| CIU-261 | `ciu worktree rm --json` on the LEFTOVER-ADOPTION path leaks the cleanup child's raw stdout into the JSON document; the flag that prevents it is only ever exercised on the branch where both mutation arms agree | Moderate (corrupts the single-document JSON contract a consumer parses; also drops the child timeout) | OPEN (2026-12-23); `worktree.py:8975` `**({"json_output": True} if _json_output else {})`; `_run_cleanup_child:2242-2243` takes an UNCAPTURED, untimed `subprocess.run` when false. `_clean_returns` DOES record the kwarg and arm 2 asserts `json_output: False` — the gap is that no leftover test passes `True`, where alone the arms diverge |

The approved milestone decisions and serial package order are in
[`nyxloom-trove/decisions.md`](nyxloom-trove/decisions.md) and
[`nyxloom-trove/roadmap.md`](nyxloom-trove/roadmap.md).

## How issues get here

Capture the originating observation, then re-verify it against the provider and
the alleged consumer before treating it as a product requirement. Every open
entry must state:

1. the observed mechanism and a live or source-grounded reproduction;
2. why CIU, rather than a consumer, owns the behavior;
3. the public contract and refusal states;
4. behavioral oracles including a controlled wrong implementation; and
5. the SPEC owner.

Defaults follow the estate rule: derive a fact, read its authoritative source,
or fail. Do not use a literal or ambient value as a substitute for information
available from the selected worktree or its configuration.

## CIU-23 — withdraw PostgreSQL-specific data isolation

**Disposition:** WITHDRAWN on 2026-08-17. Package A removed the implementation
after re-verification disproved its consumer premise.

### What was claimed

CIU-23 claimed that dstdns's `scripts/schema-gate.sh` demonstrated the need for
a uniquely named database on a shared PostgreSQL server. CIU consequently
shipped:

- `worktree add --data-isolation <profile>`;
- `DataIsolationProvisioner` and a default `PostgresProvisioner`;
- `CIU_DATA_ISOLATION_ENTITY`, `CIU_DATA_ISOLATION_PROFILE`, and
  `CIU_DATA_ISOLATION_DSN`; and
- S16.2 create/drop ordering around `worktree rm`.

### Re-verification

The premise was false when the issue was filed. dstdns committed its schema
gate on 2026-08-10, one day before CIU-23, and that original commit explicitly
uses a disposable PostgreSQL container. It rejects a scratch database on the
existing instance because obtaining CREATEDB requires the PostgreSQL superuser
and would put gate activity and deployed data in one blast radius.

No estate consumer uses the CIU flag, provider classes, or emitted environment
fields. The implementation is not a general data-slot abstraction: its profile
is a local Docker container name, it assumes the `postgres` administrative
user, it creates/drops a database without applying consumer schema, and its DSN
does not establish the connectivity/authentication facts a consumer needs.

### Required withdrawal

Remove the CLI flag, provider protocol/default, env fields, create/drop paths,
tests that assert the withdrawn behavior, and S16.2 user-facing contract. Keep
the historical record in Git/release history and state plainly in migration
notes that the next release removes a recently shipped but unused API.

A future general provision/drop hook requires a real consumer and a new issue;
it must be project-declared rather than a PostgreSQL default embedded in CIU.

**SPEC ownership:** remove S16.2 and reserve no replacement behavior.

### CIU-34..38 detail: five asks from dstdns's configuration/landscape decision — OPEN

**Filed by:** dstdns controller session, 2026-08-19, out of the configuration /
landscape / remote-deployment decision recorded in
`dstdns/docs/spec-configuration-and-landscape.md` (D-094…D-101). Per this file's
rule the asks live here; dstdns keeps only the pointer (spec §11). None is a
defect in shipped behaviour — each is a capability the decided model needs from
its deploy tool. Verified against `docs/CONFIG.md` + `src/` before filing (a
feature dstdns has not adopted is not a feature ciu is missing).

**CIU-34 — `layout`.** **FIXED** on 2026-08-19 (ciu-P10): `[deploy.layouts.<name>]`
now names a host→bundles plan plus the deployment's `environment`
(closed `dev|test|staging|prod`, the durable home of the environment value —
dstdns D-105 Q2). `ciu up --layout <name>` resolves + validates the layout
(unknown layout / bad `environment` / unknown bundle / unknown host / empty
hosts table → tagged `[S7.5c]` abort before any transport opens), then drives
the SPEC-J push (S14.2) to each host in declaration order with
`CIU_SERVICES_PROFILE` set to the host's bundles and
`CIU_LAYOUT` / `CIU_LAYOUT_HOST` / `CIU_DEPLOY_ENVIRONMENT` exported to the
remote command; a host failure aborts naming the not-yet-deployed remainder.
`--layout` is mutually exclusive with `--host`/`--profile`/`--dir`/`--thin`/
`--bootstrap`/`--rollback` (prefix-aware, so `--profile=core` is caught too —
see checkpoint C below); `ciu layouts` lists declarations. Evidence:
`Layout`/`resolve_layout`/`list_layouts` in `src/ciu/deploy_pkg/layouts.py`
(18 model tests in `tests/tests/test_ciu_deploy_layouts.py`, 19 CLI tests in
`tests/tests/test_ciu_cli_layouts.py` — fake ssh seams only, no live
transport); venv run (`.venv/bin/python run-ciu-tests.py`), 100% line+branch
— the iteration signal, not the ship gate; tester-unified gate run by the
controller at checkpoint review. Docs: SPEC S7.5c, CONFIG.md
`[deploy.layouts.<name>]` section, CHANGES.md. **Checkpoint C review
(2026-08-20)** found and fixed 3 blocking findings against the original
ciu-P10 merge: an empty `bundles = []` list was accepted and resolved to
"deploy every phase" on the remote (`resolve_profiles`' empty-list fallback,
the same shape as the 2026-07-16 dstdns incident) instead of being refused;
the `--host`/`--profile` mutual-exclusion check missed the `--profile=core`
equals form and didn't guard `--dir`/`--thin`/`--bootstrap`/`--rollback` at
all; and the push implementation was duplicated between `--host` and
`--layout` (already drifted — the layout path lacked the `docker_optional`
advisory) and is now one shared `_push_host` helper. Pre-checkpoint-C baseline
was 16 model / 12 CLI tests, not the 14 model tests this row previously
claimed (the P10 LOG's own count of 13 CLI tests was also off by one — see
its appended correction note); the 18/19 above are current-tree totals after
checkpoint C's added tests.

**CIU-34 hotfix (ciu-P29, 2026-08-25) — the mutual-exclusion guard was
abbreviation-blind; `--layout=NAME` never dispatched.** A retrospective
adversarial review reproduced a **silent wrong-profile production deploy** in
already-released behaviour (layouts shipped v6.3.0; every release since is
affected). **The claim this row made above — "`--layout` is mutually exclusive
with `--host`/`--profile`/`--dir`/`--thin`/`--bootstrap`/`--rollback`
(prefix-aware, so `--profile=core` is caught too)" — was true only for exact
and `=` spellings and is corrected here.** Checkpoint C made the guard
prefix-aware for the `=` form but left it a denylist of EXACT flag names,
while the remote parser it exists to protect (`deploy.parse_args`) is built
without `allow_abbrev=False`, i.e. with argparse's default
`allow_abbrev=True`. An abbreviation therefore passed the local guard, was
forwarded verbatim after the layout's own `export CIU_SERVICES_PROFILE=...`,
and resolved on the remote: `ciu up --layout prod --prof=core` against a
3-host prod layout exited **0** having pushed to all three hosts, with
`backend` (bundles `db,worker-io`) deploying `core`. The guard now registers
the forbidden long options on a local parser with the SAME `allow_abbrev`
semantics the remote uses and lets argparse resolve the spelling before the
check runs — every abbreviation length covered by construction, the resolved
flags consumed rather than forwarded, the refusal naming the resolved flag and
landing before any inventory lookup (zero transport). Separately, the
`"--flag" in argv` verb-dispatch tests missed every `=` form:
`ciu up --layout=NAME` skipped the layout path entirely, and — worse, because
`ciu-deploy` declares `--host` for its help text but never reads it (S10.2) —
`ciu up --host=web` (and `down`/`health`/`render`) parsed cleanly and ran a
LOCAL deploy of the active profile instead of the intended SPEC-J push, exit 0
and silent. Dispatch is now exact-or-`=` on `--layout`/`--host`/`--dir` via
one shared `_flag_given` predicate, **plus argparse-resolved abbreviations for
`--host`** — see the round-2 correction immediately below. Evidence:
`_flag_given` / `_parse_layout_argv` in
`src/ciu/cli.py`; 96 added tests in `tests/tests/test_ciu_cli_layouts.py`
(19 → **115** in that file across both rounds, superseding the "19 CLI tests"
count stated in the checkpoint-C paragraph above), including the review's exact
3-host reproduction
asserting ZERO transport calls, every abbreviation length of all six forbidden
flags in both forms, and `--layout=`/`--host=`/`--dir=` producing push
sequences identical to their space forms; venv run
(`.venv/bin/python run-ciu-tests.py`), 2714 passed, 100% line+branch — the
iteration signal, not the ship gate. Docs: SPEC S7.5c + S10.4, CHANGES.md.

**CIU-34 hotfix, round 2 (adversarial review REJECT, same day).** The round-1
fix above made dispatch exact-or-`=` and documented the claim *"an abbreviation
still fails loudly at whichever parser it reaches, so it can never deploy the
wrong thing."* **That claim was FALSE for `--host`, and this entry corrects
it.** Because `deploy.py` declares `--host` and reads it nowhere, `--hos=edge-a`
/ `--ho=edge-a` / `--hos edge-a` / `--ho edge-a` all parsed CLEANLY downstream,
had the host silently discarded, and ran a LOCAL deploy — **16 of the 20
verb × spelling combinations across `up`/`down`/`health`/`render` returned exit
0 having contacted zero remote hosts.** The `=`-only fix did not close the
hazard, it narrowed it. `--host` dispatch is now abbreviation-aware, resolved
by argparse (registering all three dispatch modifiers on one parser, so an
abbreviation ambiguous BETWEEN them would stay loudly ambiguous rather than be
claimed by whichever branch is tested first). `--layout`/`--dir` remain
exact-or-`=` **deliberately, and this is the corrected rule**: the question is
never "is an abbreviation possible" but "what does the fall-through parser DO
with it" — `ciu-deploy` has no `--layout`/`--dir`, so `--lay x` and `--di=/srv`
are `unrecognized arguments` and `--d /srv` is genuinely ambiguous there
against `--define-root PATH`; all fail loudly, and widening them would invent a
divergence rather than close one. That premise is pinned against the REAL
`deploy.parse_args` by
`test_dispatch_abbreviation_premise_against_the_real_deploy_parser`, plus a
distinct-second-character invariant test so a future colliding flag fails at
authoring time. The round-2 tests wrap the genuine `deploy.main`/`parse_args`
rather than a stub — a stubbed probe is vacuous here, since a dispatch
regression would hit the stub instead of performing the real local deploy, and
would mask both the bug and the fix.

**Follow-up filed by the round-2 review — `deploy.py` declares a flag it never
reads (root cause of the above), OPEN.** `deploy.py:3592` registers
`--host NAME` with the help text "Remote host name (from hosts inventory):
push-deploy via SSH (SPEC J)", and **nothing in the file ever reads
`args.host`** (grep confirms zero consumers). It exists only so the flag shows
up in `ciu-deploy --help`. That is what turned every `--host` dispatch miss
from a loud error into a silent local deploy: a "lying" flag that documents a
behaviour it does not implement. Fixing the DISPATCH layer in `cli.py` closes
the hazard for the real invocation surface — the `ciu` verb CLI — which is why
ciu-P29 stopped there (`deploy.py` was `scope.forbid` for that package). The
dead flag itself remains, and anyone invoking `ciu-deploy` directly still gets
a silently-ignored `--host`. A small future cleanup package should either make
`ciu-deploy --host` do what its help says or remove the declaration and point
at `ciu up --host`; it should NOT simply be deleted without checking S10.2's
help-surface contract. Lower urgency than the dispatch hazard, but it is the
root cause and should not be lost.

**Follow-up spotted, NOT fixed here (candidate for its own entry).** `ciu
bake`'s `--profile`-vs-positional-targets mutual exclusion (`_bake` in
`src/ciu/cli.py`) uses the same exact-or-`=` predicate this hotfix just
replaced in the layout guard: `any(a == "--profile" or
a.startswith("--profile=") ...)`. `ciu bake --prof=core web` therefore does
NOT trip the conflict; `--prof=core` is instead treated as a positional build
TARGET and handed to `docker buildx bake`. That is a loud failure rather than
a silent wrong deploy, and `bake` is outside ciu-P29's scope, so it was left
alone — but it is the same latent class and should be closed with the same
argparse-resolution approach.

**CIU-35 — host-scoped local secrets.** **FIXED** on 2026-08-19 (ciu-P11):
`[deploy.hosts.<h>.secrets]` now holds `ASK_EXTERNAL`/`GEN_LOCAL` entries
(SSH bootstrap key, Tailscale single-use authkey) resolvable *before* any
Vault exists on the target, later movable to Vault by the existing
directives. Entries are parsed with the existing `directives.parse_value`
(read-only) and only the two kinds are accepted at host scope — any other
directive is a tagged `[S14.3a]` error naming host+entry+reason.
`materialize_host_secrets` persists under the project store's
`hosts/<host>/<entry_name>` namespace (0700 dirs, atomic write, flock; the
per-stack global-uniqueness rule S4.6 deliberately does not apply across host
namespaces). `get_host` validates the subtable but pops it before return —
transport callers never see directives. `ciu host-secrets <host>
[--materialize | --list | --path NAME] [-y]` is explicit-only and never
prints values; nothing materializes implicitly inside `ssh`/`up --host`.
Evidence: 32 tests in `tests/tests/test_ciu_host_secrets.py` (fake seams,
tmp_path stores; closed-kind refusal, pop-before-return, store namespace,
resolution order, no-value-printing, no implicit materialization); venv run
(`.venv/bin/python run-ciu-tests.py`), 100% line+branch — the iteration
signal, not the ship gate; tester-unified gate run by the controller at
checkpoint review. Docs: SPEC S14.3a, CONFIG.md section + pre-Vault rationale
+ worked example, CHANGES.md. Also documented: the `CIU_SECRET_<NAME>` env
override is NOT host-scoped — the same exported value lands in every host's
namespace (known limitation, unsafe for single-use keys). **Checkpoint C
review (2026-08-20)** found and fixed 1 blocking finding (P11-B1): a pasted
value instead of a directive (e.g. a Tailscale authkey typo'd into
`[deploy.hosts.<h>.secrets]`) flowed verbatim into
`directives.parse_value`'s "[S4.2] Unknown directive '<token>'" message,
which `hosts.py` re-raised unchanged and the CLI printed to stderr — from
every `get_host()` caller, not just `ciu host-secrets`. `hosts.py` now raises
a fixed, non-leaking `[S14.3a]` reason instead of interpolating the upstream
message. Pre-checkpoint-C baseline was 31 tests, not the 30 this row
previously claimed (the P11 LOG's own count of 31 was already correct); the
32 above is the current-tree total after checkpoint C's added test.

**CIU-36 — `landscape_id` dimension.** A first-class identity value (beside
project/instance) exposed to templates and to S16 worktree instances, so a
consumer can render its Consul KV root (`dstdns/<landscape_id>/…`) and mesh ACL
tags from one source. **FIXED** on 2026-08-19 (ciu-P08): `[deploy].landscape_id`
is now validated as a DNS-label-safe slug (`^[a-z][a-z0-9-]{0,62}$`) on the
final merged global config (incl. the worktree overlay) with a tagged S3.11
abort, and documented in CONFIG.md + SPEC.md S3.11 with an explicit
disambiguation from the configfile-context `instance_id` (a per-service replica
index, not the workspace `INSTANCE_ID`). Evidence: 6 behavioral tests in
`tests/tests/test_ciu_config_model_landscape.py`; gate 100% line+branch.
Templates read it via `{{ deploy.landscape_id }}` with no plumbing change.

**CIU-37 — schema-validated render.** `[<root>.<service>.configfile.app]` (or the
render step) accepts `schema = "path/to/config-schema.json"` and validates the
rendered TOML against it, failing the render with the key path — the app's
generated JSON schema is the source, ciu only checks. **FIXED** on 2026-08-19
(ciu-P09): optional `schema` key per configfile entry, validated against the
app's JSON Schema (Draft 2020-12, TOML targets only) immediately after the
atomic write and before mount emission; violation names service, configfile
(per-instance suffix when `instances > 1`), and key path, and removes the
invalid rendered file. `jsonschema` is an optional extra (`ciu[schema]`);
declared schemas fail loudly when it is absent, never silently skip. Evidence:
10 behavioral tests in `tests/tests/test_ciu_configfile_schema.py`; gate 100%
line+branch. Runs on the up/dev path (engine step 12) — `ciu render` renders
TOML configs only; a dedicated `ciu render --configfiles` verb remains a
possible follow-up candidate (not in this package).

**CIU-38 — per-service AppRole.** Vault stack provisions one AppRole + policy per
declared service and a template helper delivers `role_id` + a `secret_id` file
path into that service's rendered config (no secret VALUES rendered). dstdns
decided runtime Vault fetch (SM2, D-098); if this lands upstream dstdns consumes
it, otherwise dstdns builds it locally and notes the delta here.

### CIU-39 detail — `verified-match` is unreachable for vendor images

Renumbered from main's CIU-28 at the 2026-08-19 merge (assay-side references
updated the same day). Mechanism (source: `deploy.py` `_provenance_result`):
a container's provenance status comes from its
`org.opencontainers.image.revision` label vs the checkout commit; an image
ciu never built (pulled from a vendor registry — dstdns runs vault,
authentik, consul this way) has no such label, is `unlabelled`, and never
contributes `match`. A deployment whose containers are all vendor artifacts
can therefore never leave `not-verified-no-evidence`: provenance has no
disposition that says "this image is a pinned vendor artifact, expected
unlabelled". Blocks assay B004 (coverage-judge qualification on pinned
artifacts).

This entry predates this tracker's five-point format; before it is carved,
capture the live reproduction (one `ciu provenance` run against an
all-vendor deployment) and decide the contract shape — candidates: a
declared vendor-baseline source (digest pin file) provenance can verify
against, or an explicit per-container `vendor-pinned` disposition distinct
from `unlabelled` — per [How issues get here](#how-issues-get-here).

**SPEC ownership:** S17 (provenance semantics).

### CIU-39 disposition — FIXED 2026-08-22

The live reproduction was never captured against a running all-vendor
deployment (no docker daemon in the carving environment); the contract was
decided from source + the assay B004 requirements instead, and the
controlled-wrong oracles pin the semantics. Operator decisions: declared
REFERENCES (not a digest pin file — DESIGN-GUIDE records why), and a schema
bump to `schema_version: 2` with the seven CIU-20 fixtures kept frozen as the
historical v1 grammar record and nine new v2 fixtures carrying the
assertions. `[deploy.provenance] vendor_images`; reference equality →
`vendor-pinned`; same canonical image NAME at another reference → vendor drift
(`mismatch`; references compared on Docker-canonical spellings); undeclared
unlabelled stays `unlabelled` in the document and contributes nothing — a
forgotten bake stays VISIBLE per container, while the overall flips from
no-evidence-WARN to green exactly as an own-image match always made it.
Malformed declarations refuse exit 2 — a silently ignored declaration would certify
exactly the deployment it was written to vouch for. `verified-match` is now
reachable for all-vendor deployments; B004's remaining blocker is assay-side
(`PROVENANCE_UNVERIFIED`, A-276).

## CIU-25 — stale worktree/stack detection and reap

**Status:** FIXED (2026-08-25, ciu-P26 + ciu-P27; git half 2026-08-22,
hotfixed by ciu-P28). Read the two 2026-08-25 sections below together — the
substrate and the verb are one answer, filed as two packages.

Originally PARTIAL (2026-08-22) — the GIT half shipped as
`ciu worktree branches` (SPEC S16.8, capability `worktree.branches.v1`):
a closed seven-category survey (base/mainline/current/managed-instance/
prunable/merged-dirty/unmerged) with per-branch attributes (#changed files
vs the merge-base, ahead/behind, last-commit age, dirty, ciu-instance
linkage), and `-y` removing EXACTLY the Git-provable prunable category
(worktree remove + `branch -d`, both re-verified by Git itself). No age
heuristic, no process inference — the constraints below are honored by
construction. The Docker-resource half (containers/volumes of a crashed
instance) remains OPEN with the same ownership/lease precondition.

**HOTFIX 2026-08-25 (ciu-P28)** — the git half as first shipped (v7.0.0,
`c92377fb`) violated the "must not destroy resources" constraint above in
four ways, each reproduced end-to-end by two independent retrospective
adversarial reviews: `-y` bare-removed the checkout of a LIVE CIU-managed
instance with no `ciu clean` first (the exact orphaned-container /
stranded-root-owned-`vol-*` outcome this entry exists to prevent); it judged
mergedness against the invoking linked worktree's HEAD instead of the
primary's, falsely reporting merged branches unmerged AFTER destroying their
checkouts; it self-destructed when invoked from a checkout whose own branch
was prunable, aborting the whole run with no document and silently skipping
every later candidate; and `--json` exited 0 on a partial prune. Fixed by
the new `managed-instance` category (never pruned — use `ciu worktree rm`),
a primary-worktree-rooted destructive pass with a third read-only
HEAD pre-check, an invoking-checkout guard plus a no-escape per-branch loop,
and one hoisted exit-code decision. Document `schema_version` is now `2`.
See `nyxloom-trove/archive/ciu-P28-hotfix-worktree-branches-prune-safety-LOG.md`.
**The Docker-resource half must not repeat this shape**: any future reap that
touches a MANAGED instance goes through clean-then-remove, never a bare
resource deletion.

`worktree rm` cleans before removing a checkout when it runs, but a crashed
dispatcher or forgotten teardown can leave containers and volumes running.
The old proposal to infer staleness from process lifetime or elapsed time is
not grounded: long-lived worktrees can be legitimate, and a missing process is
not proof that an instance is abandoned.

Before carving this issue, define an explicit ownership/lease signal and a
transactional reap contract. A future implementation must distinguish at least:

- registered and operator-owned;
- registered with an expired explicit lease;
- Git registration present but checkout path missing;
- Docker resources present but no CIU identity record; and
- a partially failed earlier cleanup.

It must not destroy resources based only on age, basename similarity, or a
missing local process. CIU-28's identity record is a prerequisite substrate,
not itself permission to reap.

**SUBSTRATE SHIPPED 2026-08-25 (ciu-P26, SPEC S16.9)** — the "explicit
ownership/lease signal" this entry demanded now exists, and nothing else does.
Shipped: record schema **v2**, adding one optional `lease` field
(`holder`/`acquired_at_utc`/`renewed_at_utc`/`expires_at_utc`/`mode`) whose
closed `mode` vocabulary GOVERNS the expiry — `held` REQUIRES
`expires_at_utc`, `perpetual` FORBIDS it, so "long-lived on purpose" is a
first-class declared state and never something an age heuristic has to guess
(the exact hazard this entry names). Naive, offset-less lease timestamps are
refused rather than parsed as local time. v1 records read forever and a READ
never rewrites one — only an operation that legitimately mutates the lease
writes v2. Policy key `[ciu.worktree].lease_ttl_hours`, with **no default**:
absent means no lease is ever acquired, so nothing already running gains new
expiry risk. `ciu up` acquires/renews for a MANAGED instance only (never a
PRIMARY checkout, never a dry run), BEFORE the compose call; `ciu clean` and
`ciu worktree rm` clear it **on success only** — a failed teardown, `--force`
included, keeps the claim, because erasing it would manufacture "unowned" out
of "unknown". `ciu worktree lease LOGICAL (--extend D | --perpetual |
--release)` is the explicit operator verb and queries no Docker state, so it
works on a stopped instance. Ownership labels `ciu.instance` /
`ciu.repo-root` are stamped on every container, volume and network a managed
`ciu up` creates, read from that workspace's own `ciu.env` by exact path
(never ambient — CIU-41). See
`nyxloom-trove/archive/ciu-P26-ciu25-lease-schema-and-labels-LOG.md`.

**REAP VERB SHIPPED 2026-08-25 (ciu-P27, SPEC S16.10)** — `ciu worktree reap
[-y] [--category C1,C2] [--dry-run] [--json]`, capability
`worktree.reap.v1` (shipped alongside `worktree.lease.v1`, which ciu-P26
implemented but left unadvertised). **This entry is only FIXED when read
together with ciu-P26**: the reap verb is exactly as safe as the lease/label
substrate it consults, and a reader following ciu-P27's evidence alone could
not reconstruct where its proof comes from.

The five states this entry demanded now map onto a closed SEVEN-category
partition, every group landing in exactly one:

| Demanded state | Shipped category | Destroyed by `-y`? |
|---|---|---|
| registered and operator-owned | `owned` | never |
| registered with an expired explicit lease | `lease-expired` | yes |
| Git registration present but checkout path missing | `checkout-missing` | yes |
| Docker resources present but no CIU identity record | `orphaned` / `unattributable` | `orphaned` yes; `unattributable` **never** |
| a partially failed earlier cleanup | `partial-cleanup` | yes |
| *(added)* attribution unresolvable | `ambiguous` | **never** |

The constraint "must not destroy resources based only on age, basename
similarity, or a missing local process" is honored BY CONSTRUCTION: none of
those three is an input to any decision in the module. Proven negatively by
test — a year-old lease-less instance, a fully-stopped instance, and two
worktrees with the IDENTICAL directory basename and one-character-apart
instance ids all survive `-y` untouched.

`unattributable` and `ambiguous` are not merely off by default, they are
**structurally unreachable**: `--category` refuses their names (exit 2)
rather than selecting them, so no flag combination destroys a group CIU
cannot attribute. The ciu-P28 lesson is binding: a group whose checkout
survives is disposed of by `ciu clean -y` run inside it, never by a bare
resource deletion, and a clean that fails is reported rather than
second-guessed.

**Two named narrowings from the carve, both deliberate.**
`partial-cleanup` was carved as "recovery-required OR a group with some (not
all) of its resources present OR a previously-failed reap". The middle clause
is WITHDRAWN as undecidable and unsafe — nothing records what "all" would be
for a group, and `ciu down` preserves volumes on purpose, so an owned,
valid-leased, merely-stopped instance would have qualified and lost its
data; the third is not persisted anywhere. Only the record's own DECLARED
`state: "recovery-required"` remains. Separately, `checkout-missing` is
decided from the group's `ciu.repo-root` label rather than from a record,
because the instance record lives INSIDE the checkout and a vanished checkout
takes its record with it.

**Still open (small, named).** `ciu up --shipped` leases but is not
label-stamped — a generated fragment under a vendored stack would survive
every `clean`, which skips `reset_service` for shipped stacks; closing it
needs a shipped-stack artifact lifecycle. Consequence for reap: a shipped
stack's resources are attributed by identity-form compose project name only,
and fall to `unattributable` when the project is config-derived. Also by
design: the identity network of an instance whose checkout AND record are
both gone carries no label (created by `ciu env generate`, outside compose)
and is out of reap's reach — remove it by hand.

**SPEC ownership:** S16.8 (branch hygiene), S16.9 (lease + labels), S16.10
(the reap verb).

## CIU-26 — deferred PostgreSQL proof

**Disposition:** OBSOLETE on 2026-08-17 because CIU-23 was withdrawn.

CIU-26 asked for a live PostgreSQL proof of the default provider. Building that
lane would validate an unused, incorrectly grounded abstraction. Package A
removed the provider. CIU-26 is therefore OBSOLETE, not FIXED: no
live-provider claim remains to prove.

## CIU-28 — automation-safe worktree identity and lifecycle

**Reported by:** nyxloom/vbpub, 2026-08-17, while qualifying CIU as an automated
environment provider.

### Observed gap

The current `worktree add NAME` conflates a logical identity, branch, directory
basename, and lookup key. It always creates a new branch, cannot adopt or resume
an existing checkout, and persists no durable lifecycle record. Runtime
`INSTANCE_ID` is only six SHA-256 hex characters derived from physical path;
collision checking currently occurs only in a later S16.3 deployment-cap path.

### Required contract

1. Preserve simple `worktree add NAME` behavior for people while separating
   logical name, display name, branch, Git worktree path, and CIU-root offset in
   the internal/public model.
2. Persist a schema-versioned, atomic, non-secret record at
   `<target-ciu-root>/ciu.worktree-instance.json`. It owns logical identity,
   allocation timestamp, requested Git/path facts, runtime identity, selected
   profile/shared-infra presence, and one closed lifecycle state:
   `allocating`, `ready`, or `recovery-required`. Current HEAD is derived, not
   frozen in the record. Credentials and DSNs are forbidden.
3. Add a sparse, non-secret, gitignored
   `<target-ciu-root>/ciu.global.worktree.toml.j2` merged after the committed
   global defaults and project override. It owns durable per-worktree global
   configuration, including selected service profiles and shared-infrastructure
   intent, and survives both `ciu clean` and `ciu env generate`. `ciu.env`
   returns to generated machine/runtime facts only; the lifecycle record does
   not become a second authority for overlay values.
4. Logical names are unique within one Git worktree family; independent clones
   may reuse them. Host runtime/network identities must still reject collision.
5. Support explicit create-new, adopt-existing, and idempotent ensure/resume.
   Create refuses an occupied identity before side effects. Adopt is the only
   operation allowed to take ownership of unmanaged state. Ensure reuses an
   exact ready match and completes only a mechanically recognizable interrupted
   CIU-owned allocation. Mismatch refuses; repair is explicit.
6. Generated display names use UTC
   `<prefix>-<YYYYMMDD_HHMMSS>-<feature-description>`. Prefix means project OR
   component, supplied by the caller. Generated branch and directory basename
   are exactly equal. Allocate under the Git-family lock and add a suffix only
   for an actual same-second collision. Resume retains the original name.
7. Before Git/env side effects, reject conflicting logical identity, target
   path, or active branch. After generating the target's own `ciu.env` but
   before marking ready, reject duplicate `INSTANCE_ID` or network identity.
   A partial attempt remains inspectable and cannot masquerade as ready.
8. Lifecycle operations provide schema-versioned JSON with closed status and
   recovery vocabularies. Human output remains presentation only.

### Behavioral oracles

- Two generated allocations sharing an injected UTC second receive distinct
  names under one family lock; a retry of either resolves its original record.
- Matching ensure creates no branch, directory, env, or record write. A
  one-field branch/path/logical mismatch refuses.
- A forced runtime-hash collision refuses before ready and leaves a declared
  recovery state, never two usable instances with one network identity.
- An existing unmanaged checkout is refused by ensure and accepted only by
  explicit adopt after all facts validate.
- Nested CIU roots retain the exact Git-root-to-CIU-root offset in every
  checkout; no code treats the Git root as the CIU root by convenience.
- Regenerating `ciu.env` and running `ciu clean` preserve the worktree overlay;
  the selected profiles/shared-infrastructure intent still resolve from it.

**SPEC ownership:** replace/extend S16 identity and lifecycle.

## CIU-29 — structured control and exact execution

**Reported by:** nyxloom/vbpub, 2026-08-17, from the same qualification.

### Observed gap

Lifecycle output is prose-only, there is no exact inspect result, and automation
must source `ciu.env` or infer features from SemVer. There is also no operation
that explicitly starts a selected worktree instance or executes in its exact
local/container environment without inherited sibling-root contamination.

### Required contract

1. Add versioned JSON for lifecycle, list, inspect, and remove. Report logical
   identity, display/branch/path facts, CIU-root offset, primary/detached state,
   lifecycle state, current Git revision, runtime ID/network, selected profile,
   and non-secret optional-feature presence. Partial failures name exact
   retained resources and a closed recovery status.
2. Add a versioned `ciu capabilities --json` document with closed identifiers
   for public machine contracts. Its schema version is independent of package
   SemVer. Consumers allowlist capabilities; unknown identifiers are not
   interpreted as compatible.
3. Add `ciu worktree up <logical-id>`. It resolves one managed record, parses
   that target's `ciu.env` by exact path, replaces conflicting inherited CIU
   root/identity variables, and invokes CIU's existing up path for that target.
   It is the explicit start operation.
4. Add `ciu worktree exec <logical-id> -- <argv>` for non-container consumers.
   It uses the selected checkout/CIU root and exact target env, no shell, and
   propagates the child exit code. It never starts or cleans anything.
5. Add `ciu worktree exec <logical-id> --target <alias> -- <argv>` for container
   consumers. Aliases are declared in project config and are the only
   automation selection surface; arbitrary service selection is forbidden.
   Each alias declares an exact stack, service, workdir, and optional
   `requires_worktree_mount = false` (default is true).
6. Resolve a target against the selected instance's exact Compose project,
   service label, and own network. Zero or multiple running containers refuse.
   When mount verification is enabled, inspect Docker mounts and prove the
   selected worktree maps to the declared container workdir before execution.
   Invoke `docker exec` without a shell and propagate the exact exit code.
7. No exec mode implicitly invokes `up`. Nyxloom requires a container alias for
   cockpit-doctrine projects; CIU retains local exec for non-container users.
8. Every command accepts/resolves an explicit CIU root and reports it in JSON.
   Ambient `REPO_ROOT`, `PHYSICAL_REPO_ROOT`, network, instance, and profile
   values from a sibling checkout cannot redirect the selected operation.

### Boundary with Assay and workflow tools

CIU owns WHERE: exact checkout, generated environment, stack/container, and
argv transport. Assay owns evidence judgment. Nyxloom owns workflow policy and
the decision to require container targets. CIU neither imports Assay nor parses
its verdict. A caller may run a pinned Assay artifact as the child argv.

### Behavioral oracles

- Similar basenames and stale ambient root variables cannot redirect inspect,
  up, local exec, or container exec.
- Missing/malformed record or env refuses before any child or Docker mutation.
- Local and container argv preserve argument boundaries and representative exit
  codes without `shell=True`.
- Target alias absence, zero/multiple label matches, wrong instance network,
  and wrong/missing worktree mount each refuse before payload execution.
- Capability output changes only with a reviewed public contract and contains
  no inferred future compatibility.

**SPEC ownership:** S16 machine interface and versioned capability schema; S17
continues to own provenance semantics.

## CIU-41 — `ciu env generate` silently inherits an ambient `DOCKER_NETWORK_INTERNAL`

**Filed by:** dstdns P111 (auth-config-cutover, Mode-B live pass), 2026-08-20.
Provenance: `dstdns/nyxloom-trove/reports/dstdns-P111-REPORT.md` §9 F2 and §11
item 5. Reproduced live, then source-confirmed against `src/ciu/workspace_env.py`
before filing.

### Observed mechanism and reproduction

In the dstdns devcontainer, `~/.bashrc` sources the MAIN checkout's `ciu.env`,
so every shell — interactive and agent alike — carries
`DOCKER_NETWORK_INTERNAL=dstdns-98535c-network`. Running `ciu env generate` in a
fresh worktree (`/workspaces/dstdns/.worktrees/p111-auth-cutover`):

- derived a correct fresh `INSTANCE_ID` (`e893b0`) from the physical-path hash;
- but **kept the ambient network name**: the generated `ciu.env` carried the
  MAIN stack's `dstdns-98535c-network` instead of the derived
  `p111-auth-cutover-e893b0-network`.

Net effect: an intended Mode-B (own-network) instance silently becomes a Mode-A
attach — containers running worktree code join the main stack's network. The
SAME run handles exactly this contamination species correctly for
`PHYSICAL_REPO_ROOT` (S2.7 refined precedence: a pre-set env value wins only
when consistent with the mountinfo-derived value, else the derived value is
used and a stderr warning names the ignored ambient one), so the handling is
internally inconsistent.

Source mechanism: `_compute_network_name` (`src/ciu/workspace_env.py`, ~line
563) returns
`os.environ.get("DOCKER_NETWORK_INTERNAL", network_name)` — the ambient value
wins unconditionally, with no consistency check and no warning. Parallel bare
env reads exist at ~761/931/974. This is the **masked default** anti-pattern
(dstdns AGENTS §4.2a #3): invisible in every interactive shell because the
ambient value is correct for the main checkout, surfacing only in the one
context where it matters — a generate for a different workspace — which is
exactly the non-interactive agent context. It is also the same defect family
S2.7's docstring records for `PHYSICAL_REPO_ROOT` (the 2026-07 dstdns→nyxloom
leak); the network name never received the fix.

**Workaround used in the field:**
`env -u DOCKER_NETWORK_INTERNAL -u INSTANCE_ID -u PHYSICAL_REPO_ROOT -u REPO_ROOT -u REPO_NAME ciu env generate`
→ correct `p111-auth-cutover-e893b0-network`.

**Second reproduction (2026-08-20, dstdns P112 Mode-B):** verbatim recurrence in the very next package — `ciu env generate` inherited main's `DOCKER_NETWORK_INTERNAL` and would have silently produced a Mode-A stack; caught only because the P111 write-up primed the operator's agent to check. Two consecutive packages → priority bump warranted.

### Why CIU owns it

`env generate` is the identity-computation verb; its output is the record every
later ciu command trusts (S16's worktree cross-checks compare the record
AGAINST `ciu.env`, so a contaminated generate poisons the identity at birth and
the cross-checks then defend the wrong value). A consumer cannot fix this by
documentation: any consumer whose login shell sources a checkout's `ciu.env` —
the documented convenience pattern — has the ambient value in every derived
shell.

### Proposed contract

Extend the S2.7 refined-precedence pattern from `PHYSICAL_REPO_ROOT` to the
derived identity tuple (`REPO_NAME` / `INSTANCE_ID` /
`DOCKER_NETWORK_INTERNAL`) during `env generate`: a pre-set value wins ONLY
when consistent with the value derived for THIS repo root; on mismatch, use the
derived value and warn on stderr naming the ignored ambient value. (Stricter
alternative reading: generate's entire job is computing fresh identity, so it
ignores ambient identity values outright and takes overrides only via explicit
flags; ambient-env precedence would remain for the read path of
already-generated workspaces.)

### Oracles

- Generate in a worktree with the main instance's `DOCKER_NETWORK_INTERNAL`
  exported → generated `ciu.env` carries the derived
  `<repo>-<instance>-network`, and a warning names the ignored ambient value.
- Generate with a consistent pre-set value (equal to derived) → silent, output
  unchanged.
- Controlled wrong implementation: restoring the bare
  `os.environ.get(..., derived)` fallback must fail the first oracle.

**SPEC ownership:** S2 (workspace environment), extending S2.7's precedence
contract to the derived identity values.

## CIU-42 — cross-profile `ASK_VAULT` producers are inexpressible; partial profile selections fail with only the path name

**Filed by:** dstdns P111 (Mode-B live pass), 2026-08-20. Provenance:
`dstdns/nyxloom-trove/reports/dstdns-P111-REPORT.md` §9 F3 and §11 item 4.

### Observed mechanism and reproduction

A Mode-B instance deployed with `CIU_SERVICES_PROFILE="core,db"` (per dstdns
GUIDE §3.4b), then incrementally
`ciu up --dir applications/{controller,webapp-server}`. Both app stacks declare
`ASK_VAULT` secrets that only the `identity` profile's provisioning (or a hook)
writes — `authentik/bootstrap_token` (controller) and
`vault/webapp-server/token` (webapp-server) — and `ASK_VAULT` correctly refuses
when the path is absent. So a `core,db` selection cannot start the app tier at
all, and the refusal names the missing *path* but not its *producer*. The
identity profile is multi-GB (Authentik) and the host had 2.9 GB available, so
"just deploy identity" was not an option. Resolved in the field by seeding both
paths in the INSTANCE's own Vault with disposable placeholders — consistent
with the stacks' own comments ("an identity-less deploy has nothing for this
check to protect") and touching no shared state.

**Second reproduction (2026-08-20, dstdns P112 Mode-B):** `core,db` again could not start controller/webapp-server without the two identity-profile `ASK_VAULT` paths; resolved the same way (disposable placeholders in the instance's own Vault, disclosed). Two consecutive packages → priority bump warranted.

### Two readings — both presented deliberately

1. **Doc gap.** Partial-profile selections that exclude a producing profile are
   simply unsupported without manual seeding; then ciu's documentation
   (CONFIG.md, secrets × profiles interaction) should say so and describe the
   placeholder-seeding recipe as the sanctioned pattern. (dstdns is folding the
   recipe into its own GUIDE §3.4b regardless — the consumer-side half of this
   finding.)
2. **Mechanism gap.** A stack cannot DECLARE that an `ASK_VAULT:<path>` is
   produced by another profile's provisioning. With such a declaration (e.g. a
   `produced_by = "<profile>"` annotation beside the directive, or an S13
   typed reference), `ciu up` under a partial selection could refuse UPFRONT
   naming the missing producer — "`authentik/bootstrap_token` is provisioned
   by profile `identity`, which is not in your selection; deploy it or seed
   the path" — instead of failing at the individual consuming stack with only
   the bare path. S13 (`requires`/`provides`) already has the right vocabulary
   shape.

### Why CIU owns it

`ASK_VAULT`'s refusal contract and profile selection are both ciu's contracts;
the consumer can document around their interaction but cannot express the
dependency to the tool.

### Oracles (mechanism reading)

- A partial selection missing a declared producer refuses pre-deploy, naming
  producer profile + path + the seeding alternative.
- A selection including the producer profile is unaffected.
- An undeclared `ASK_VAULT` keeps today's behavior exactly.
- Controlled wrong implementation: dropping the declaration lookup regresses to
  the bare-path refusal and must fail the first oracle.

**SPEC ownership:** S4 (`ASK_VAULT` refusal contract) + S13 (declaration) if
the mechanism reading is chosen; CONFIG.md only if the doc reading is chosen.

## CIU-43 — `ciu clean` leaves instance-scoped networks behind while reporting `clean complete`

**Filed by:** dstdns P111 (Mode-B live pass teardown), 2026-08-20. Provenance:
`dstdns/nyxloom-trove/reports/dstdns-P111-REPORT.md` §8.3 and §9 F4. Reproduced
live; source-checked against `src/ciu/deploy.py` before filing. dstdns GUIDE
§3.3 has carried this consumer-side for a while ("a success message is not
sufficient"); this filing moves it upstream.

### Observed mechanism and reproduction

After a full Mode-B pass (instance `e893b0`, container/volume prefix
`p111-auth-cutover-e893b0-`), `ciu clean -y` from the worktree under its own
`ciu.env` printed `clean complete`. Leftover check by exact instance prefix:

- containers: none. instance-prefixed volumes: none.
- networks: **two remained** — `p111-auth-cutover-e893b0-network` (the
  workspace network `env generate`/`up` creates via `ensure_workspace_network`)
  and `p111-auth-cutover-e893b0-vault_default` (the compose-created default
  network of the vault stack).

Manual fallback per dstdns GUIDE §3.3: disconnect the named
`dstdns-devcontainer-vb` endpoint from the first network, then
`docker network rm` on both fully-resolved names — after which zero objects
with the prefix remained.

Secondary observation from the same teardown (D-130 amendment in the REPORT):
the named Vault volumes `p111-auth-cutover-vault-{data,logs}` carry the
PROJECT prefix (`<branch>-vault-*`), not the instance prefix, and also
survived — worth checking whether `action_clean`'s project-prefixed volume
pass covers nested/sibling compose projects' volume naming, though the
headline of this issue is networks.

### Design-vs-regression — both readings

`action_clean`'s own docstring (`src/ciu/deploy.py`, ~line 1679) says the
network survival is deliberate: "Network removal is NOT performed (v1 had no
explicit --clean-networks; the network is left in place)." That is defensible
for the long-lived MAIN workspace, whose network the devcontainer itself stays
connected to. It is wrong for ephemeral Mode-B worktree instances: every
instance creates identity-scoped networks that nothing ever removes, so they
accumulate one teardown at a time — and `clean complete` overstates what
happened either way. Note CIU-19 ("instance-scoped cleanup", FIXED, S6.4)
covered containers and volumes; networks were left outside its scope. And even
granting the deliberate-keep reading, the compose-created `*_default` network
is not covered by the stated v1 rationale at all — `docker compose down`
normally removes the networks it created, so its survival suggests the
per-stack reset path isn't reaching compose's own network cleanup (plausibly
because step 1 already force-removed the containers, or because an external
endpoint — the cockpit — pinned it).

### Proposed contract

A full `ciu clean` removes the identity-scoped networks it (or its compose
runs) created: disconnect lingering endpoints it can name (or refuse, naming
them), then remove. If keeping the invoking workspace's own network is desired
(the devcontainer-residence case), keep it explicitly and SAY so — the success
message must name anything deliberately left behind, never claim `clean
complete` over surviving identity-scoped objects. A `--clean-only-networks` /
`--keep-network` flag pair is one shape; unconditional removal for S16 worktree
instances plus keep-with-notice for the main workspace is another.

### Oracles

- Mode-B instance `up` → `clean` leaves ZERO Docker objects carrying the
  instance identity (containers, volumes, networks — including compose
  `*_default` names).
- `clean` with the devcontainer still connected to the instance network either
  disconnect-then-removes or refuses naming the endpoint — never silently
  keeps.
- Main-workspace `clean` that deliberately keeps the workspace network names it
  in output.
- Controlled wrong implementation: restoring today's no-network-removal path
  must fail the first oracle.

**SPEC ownership:** S6.4 cleanup semantics.

## CIU-45 — WITHDRAWN: `requires` does not "provision rather than verify"

**Disposition:** WITHDRAWN on 2026-08-21, one day after filing. The finding itself is void — not
superseded, not already fixed, but based on a misdiagnosis that a second, independent reproduction
disproved.

**What was claimed:** that ciu's provisioning-graph lint demands a declarative `GEN_TO_VAULT` row
for every `requires` entry, so a Vault path minted entirely out-of-band by a `post_compose` hook
(never by a `GEN_TO_VAULT` directive) could never satisfy it — and that no mechanism exists for a
`post_compose` hook to register itself as a provider in the graph.

**Why it's false:** `ciu/src/ciu/provisioning.py:90-113`'s lint rule is "every `requires` ref
appears in some stack's `provides` array" — a plain declarative string list in a stack's own
`ciu.defaults.toml.j2`, unrelated to `GEN_TO_VAULT`/secret-directive machinery. A `post_compose`
hook registering itself as a provider is not a missing capability; it is the SHIPPED, already-used
pattern at `infra/consul-server/ciu.defaults.toml.j2:9-17` in the very consumer repo that filed this
issue — a hook mints per-service Vault tokens and the stack declares `provides = ["vault:secret/
consul/<svc>/token", ...]` alongside it. dstdns P120's actual failure was that a DIFFERENT stack
(`infra/vault`) simply never added its own `provides` array for the AppRole credentials its hook
mints — a six-line, in-repo, declarative omission, not a ciu gap. No runtime provisioning was ever
attempted in the original reproduction (`docker ps -a` showed zero containers); the static preflight
lint had already refused before any hook ran, so "provisions rather than verifies" was never
actually observed, only inferred.

**Reproduction that found this:** dstdns's own fresh adversarial code reviewer, dispatched blind
against the P120 package that filed this issue, independently re-derived the failure from source
(`provisioning.py`) rather than trusting the original report, proved the six-line fix restores
`ciu check` to green on every profile, and named the exact in-repo precedent above. Full account:
`dstdns/nyxloom-trove/decisions.md` D-170.

**Lesson for future filings:** a "ciu structurally cannot express X" claim needs an actual grep for
the mechanism named in ciu's own error text before it is trusted, not just confirmation that a
predicted refusal occurred. The consumer's own repo already had two working examples of the pattern
this issue claimed was impossible.

## CIU-46 — shipped stacks under the legacy compose-project fallback escape clean's S6.4a enumeration

**Filed by:** ciu controller session, 2026-08-22, from the residual recorded
in CIU-43's FIXED row during the consumer-wave adversarial review.
Source-grounded: `engine.py` `run_shipped` (~line 1638) falls back to
`shipped_project = None` (legacy directory-derived compose project) with only
a warning when `deploy.project_name`/`environment_tag` are absent — shipped
mode does not require a full deploy config (S8.5) — while clean's
`_stack_compose_projects` (`deploy.py`) returns `[]` under exactly that
condition, so the S6.4a network/volume enumeration never learns the legacy
project name and its `*_default` network and label-prefixed volumes survive a
reported-clean teardown.

### Why CIU owns it

S6.4a's contract is "clean leaves zero identity-scoped Docker objects, or
fails loudly". The shipped path silently re-creates the CIU-43 leak species
for any shipped stack deployed without tags; the consumer cannot fix this
from its side — the enumeration is ciu's.

### Proposed contract

When clean encounters a selected shipped stack whose compose project cannot
be derived (tags absent), either (a) enumerate the legacy directory-derived
project name with the same compose-label filters and clean it, or (b) refuse
clean for that stack naming the missing tags — never silently skip. Match
whatever `run_shipped`'s fallback actually named at up time.

### Oracles

- Shipped stack deployed via the legacy fallback (no tags) → clean removes
  its `*_default` network and label-prefixed volumes, or refuses naming the
  tags; `clean complete` over a survivor is the controlled-wrong
  implementation and must fail the oracle.
- Tagged shipped stacks keep today's exact behavior.

**SPEC ownership:** S6.4a (cleanup semantics), extending its shipped-stack
coverage.

## CIU-47 — `env generate` adopts an ambient `PUBLIC_FQDN` with no consistency check

**Filed by:** ciu controller session, 2026-08-22, from the follow-up
candidate named out-of-scope in CIU-41's FIXED row. Source-grounded:
`workspace_env.py` reads `PUBLIC_FQDN` from the ambient environment at
generate time (bare `os.environ.get` at ~lines 278 and 1060) with no
comparison against anything derived for THIS workspace — the identical
masked-default shape CIU-41 fixed for `REPO_NAME`/`INSTANCE_ID`/
`DOCKER_NETWORK_INTERNAL`. Any consumer whose login shell sources a main
checkout's `ciu.env` (the documented convenience pattern) carries main's
`PUBLIC_FQDN` into a fresh worktree's generated file, where it becomes the
worktree's recorded public name.

### Why CIU owns it

Same reasoning as CIU-41: `env generate` is the identity-computation verb and
its output is the record every later command trusts; the S2.7 refined
precedence now covers the identity tuple but deliberately stopped at the
filed scope, leaving this sibling unfixed.

### Proposed contract

Extend S2.7 refined precedence to `PUBLIC_FQDN`: during generate, an ambient
value is adopted only when consistent with the value this workspace's own
inputs derive; on mismatch use the derived value and warn on stderr naming
the ignored ambient value. (Note `PUBLIC_FQDN` is host-derived rather than
path-derived — decide what "consistent with this workspace" means: likely
re-detection via the same detection path, with an explicit flag as the only
override.)

### Oracles

- Generate in a worktree with main's `PUBLIC_FQDN` exported → generated
  `ciu.env` carries the workspace-derived value and a warning names the
  ignored ambient one.
- Consistent pre-set value → silent, output unchanged.
- Controlled wrong implementation: restoring the bare
  `os.environ.get("PUBLIC_FQDN", ...)` fallback must fail the first oracle.

**SPEC ownership:** S2 (workspace environment), extending S2.7.

## CIU-48 — Compose `hostname:` independently registers a bare, ambiguous DNS alias

**Filed by:** dstdns controller session, 2026-08-25, from the §3.6
cockpit-alias-ambiguity investigation
(`dstdns/nyxloom-trove/GUIDE.md` §3.6,
`dstdns/nyxloom-trove/CONTROLLER-BRIEF.md`). Empirically confirmed, not
assumed — reproduced live:

```
$ docker run -d --name test-svcA --hostname aliasname busybox sleep 60
$ docker run --rm busybox nslookup aliasname
Non-authoritative answer:
Name:   aliasname
Address: 172.25.0.2
```

`aliasname` (the `--hostname`/Compose `hostname:` value) resolves from a
third container independently of the container's actual name — a SECOND,
separate mechanism from Compose's automatic service-key alias (CIU-51),
and one CIU already controls directly at template-render time. dstdns's own
compose templates set `hostname:` to the bare service name in 31 locations
(e.g. `infra/db-core/ciu.compose.yml.j2:59`:
`hostname: {{ db_core.postgres.name }}` → renders bare `postgres`).

### Why CIU owns it

`hostname:` is a value CIU's own template rendering already controls, using
identity facts (`deploy.project_name`/`deploy.environment_tag`) it already
computes uniformly for every deployment (`container_name()`,
`src/ciu/deploy.py:138-151` — confirmed nothing worktree-conditional in its
derivation). This is not a consumer-side workaround; the fix belongs in the
same render layer that already produces `container_name`.

### Proposed contract

```jinja
# before (31 sites across dstdns alone)
hostname: {{ db_core.postgres.name }}

# after — same variables container_name() already uses
hostname: {{ deploy.project_name }}-{{ deploy.environment_tag }}-{{ db_core.postgres.name }}
```

A template-default value change, applied uniformly (main included, not
`ciu worktree`-specific) — the ambiguity only *manifests* as a worktree
problem because main rarely coexists with a second same-shaped instance;
the underlying defect is present on every deployment. Open question to
audit before changing (not assumed either way): does anything currently
rely on the container's self-reported hostname matching its bare service
name for a reason unrelated to DNS (log self-identification, TLS SNI)? The
service-key alias (CIU-51) remains available regardless, so intra-stack
bare-name reachability is not lost by this change alone.

### Oracles

- From a container attached to two independent CIU-deployed stacks'
  networks simultaneously (the exact §3.6 scenario), resolving a service's
  `hostname:`-derived qualified name returns exactly one deployment's
  container, deterministically.
- Controlled wrong implementation: a `hostname:` value that's unique-looking
  but not derived from `deploy.project_name`/`environment_tag` (e.g. a
  random suffix) — reintroduces a second identity axis to keep in sync,
  the exact staleness class this closes.

**SPEC ownership:** the compose-template rendering layer that already
supplies `container_name` (same code path, `src/ciu/deploy.py` +
consumer `*/ciu.compose.yml.j2` templates).

### Disposition (ciu-P30, 2026-08-25) — PARTIAL

Shipped: ciu's own `ciu init`-generated scaffold
(`src/ciu/templates/stack.compose.yml.j2`) now sets `hostname:` to the exact
same expression `container_name:` already uses, so a FRESHLY scaffolded
stack gets a correctly-qualified `hostname:` by default. Plus a new
DESIGN-GUIDE.md section naming this hazard by its §3.6 term, and a CONSUMERS.md
worked example showing the qualified pattern to paste into a hand-authored
template. **Not shipped:** any change to dstdns's 31 already-authored compose
templates — those live in the dstdns repository, not reachable or editable
from a ciu session. Propagating the corrected pattern into them is dstdns's
own follow-up work. This row is PARTIAL, not FIXED, so as not to overclaim
that a ciu release alone closes dstdns's actual operator pain.

### Follow-up (dstdns@41898e90, 2026-08-25) — dstdns's own side now FIXED

All 31 sites qualified: `hostname:` now matches the adjacent
`container_name:` expression in every active dstdns compose template
(`ciu.compose.yml.j2` under `applications/`, `infra/`, `infra-global/`, and
root). Re-verified 2026-08-26: a grep across every live template turns up
zero remaining bare `hostname:` lines; the only unqualified stragglers are
in `legacy-experiments/` and `retired-legacy/`, both dead/archived, out of
scope by design. One deliberate, explicitly-commented exception remains:
`pwmcp_mcp`'s `internal_host` stays bare (an externally-joined
`[pwmcp.consumer]` alias, not a locally `hostname:`-qualified service — see
CIU-49's parallel note). This entry's own scope (ciu-side scaffold + docs)
stays PARTIAL — that's ciu's own product surface, unaffected by what one
consumer does with it — but the "dstdns's actual operator pain" this row
exists to track is now closed. — App-config `internal_host`-style defaults render the bare service name, not the already-qualified form

**Filed by:** dstdns controller session, 2026-08-25, same investigation as
CIU-48 (file together). `ciu.global.defaults.toml.j2`'s
`topology.services.<svc>.internal_host` (and equivalent per-stack defaults)
currently default to the bare name:

```toml
[topology.services.vault]
internal_host = "vault"
```

Application config built from this template inherits the §3.6 ambiguity —
except here the consumer is the APPLICATION's own outbound connection code,
not Docker DNS directly. This is already hand-worked-around exactly once:
dstdns's `test/multistack-v1` worktree (documented as the permanent live
Mode-B template) manually overrides it:

```toml
internal_host = "dstdns-mstest-f2d1cb-vault"  # instance config: scoped (GUIDE 3.6)
```

### Why CIU owns it

Same reasoning as CIU-48: the qualifying identity facts are already
computed by CIU for every deployment; a consumer hand-maintaining a
per-worktree override is exactly the staleness hazard CIU's own instance
identity machinery exists to make unnecessary — the NEXT worktree template
someone copies from `dstdns-mstest` carries a wrong, copy-pasted instance
ID the moment it diverges.

### Proposed contract

```toml
# proposed default, ciu.global.defaults.toml.j2
[topology.services.vault]
internal_host = "{{ deploy.project_name }}-{{ deploy.environment_tag }}-vault"
```

Template default, uniform across every deployment, not `ciu worktree`-
specific (same reasoning as CIU-48). Once shipped, dstdns's hand-maintained
override becomes redundant and can be deleted. **Does not yet cover the
shared-infra case** (a joining instance needs the REFERENCE instance's
qualified name, not its own) — that's CIU-52, filed separately rather than
conflated here.

### Oracles

- Render the same template for two different `deploy.environment_tag`
  values (simulating two coexisting instances): the two `internal_host`
  outputs differ and each is independently correct, never requiring a hand
  override to differ.
- Controlled wrong implementation: hardcoding the qualified form as a
  literal per-stack override instead of deriving it from
  `deploy.project_name`/`environment_tag` in the shared template —
  reintroduces the exact per-worktree drift hazard this closes.

**SPEC ownership:** CIU's global config-default template layer
(`ciu.global.defaults.toml.j2` and equivalent per-project defaults).

### Disposition (ciu-P30, 2026-08-25) — PARTIAL

Shipped: `docs/CONFIG.md`'s `[topology.services.<name>]` section now carries
a SHOULD-level prescription to qualify `internal_host` with the same
`container_name()` derivation, an unambiguous annotation of the existing
worked example, and a link to the new DESIGN-GUIDE hazard section; plus a
CONSUMERS.md worked example. **Not shipped:** ciu ships no `internal_host`
default of its own anywhere (`global.defaults.toml.j2` has no `[topology]`
block at all — confirmed by grep) — there is no ciu-shipped default to
change. dstdns's hand-maintained `dstdns-mstest` override remains
unmodified; removing it in favor of the prescribed qualified pattern is
dstdns's own follow-up, out of reach from this repo. PARTIAL, not FIXED.

### Follow-up (dstdns@41898e90, 2026-08-25) — dstdns's own side now FIXED

`ciu.global.defaults.toml.j2`'s `[topology.services.*]` block now derives
every `internal_host` as `$REPO_NAME-$INSTANCE_ID-<service>` (the shell-env
form of the same identity facts `container_name()` uses), for every
service including the ones this entry named (`vault`, `postgres`, etc.) —
re-verified 2026-08-26, zero bare `internal_host` defaults remain in the
live template. The literal `dstdns-mstest-f2d1cb-vault`-style hand override
this entry quoted is gone from the `test/multistack-v1` worktree's current
checked-in config (checked directly — no `internal_host` line at all in
either its `ciu.global.toml.j2` or rendered `ciu.global.toml`); whether that
means it was already cleaned up independently or never survived a rebase is
not reconstructed here, but the hazard this entry tracks — a hand-maintained
per-worktree override drifting from a since-fixed shared default — is
closed either way. **Still not covered, by design (per this entry's own
"Proposed contract" note above):** the shared-infra cross-instance case,
where a JOINING instance needs the REFERENCE instance's qualified name —
that's CIU-52 (FIXED separately, ciu-P31). Same pwmcp exception as CIU-48.

## CIU-50 — `deploy.environment_tag` should be `deploy.instance_id` (naming clarity, not a defect)

**Filed by:** dstdns operator directive, 2026-08-25, same investigation.
`environment_tag` is CIU's per-deployment INSTANCE identifier (the
component making `container_name()`'s output unique) but reads as though it
names a deployment ENVIRONMENT (dev/staging/prod) — a different, more
common concept in infra tooling. This ambiguity cost real investigation
time this session (the field's actual purpose had to be re-derived from
source rather than inferred from its name).

### Why CIU owns it

Pure naming-clarity request on CIU's own config schema; no behavior change.

### Proposed contract

Rename `deploy.environment_tag` → `deploy.instance_id` (namespace TBD —
`ciu.instance_id` was also suggested; settle against CIU's existing config
structure). Measured blast radius: 9 files in ciu's own `src/` (core site
`src/ciu/deploy.py`, including a hard-fail validation message quoting the
literal key name), 46 files in dstdns's own templates — grep-and-replace
scale, but a SCHEMA KEY rename (unlike CIU-48/49's pure default-value
changes), so every consumer's rendered config keys change shape. Proposed
as a v8-timed cutover rather than a silent rename on stable current-CIU
config, per this project's own no-dual-naming greenfield doctrine — not
proposed as an immediate backport for this reason specifically.

### Oracles

- Every config surface (rendered TOML, generated docs, CLI help) names
  `instance_id` consistently, no dual-naming transition period.
- Controlled wrong implementation: a partial rename leaving some consumer
  templates on the old key while ciu's own source moves to the new one —
  silent breakage, not a clean rename.

**SPEC ownership:** CIU's deployment config schema (`deploy.*` namespace,
`src/ciu/deploy.py`) — land alongside v8's other `deploy.*` schema work if
any lands in the same pass.

## CIU-51 — Eliminating Compose's automatic bare service-key alias (the full §3.6 fix; v8-scale, not a backport)

**Filed by:** dstdns operator directive, 2026-08-25, same investigation —
explicitly requested as "how would that change look like." This is the
harder half CIU-48/49 do not close: Compose ALWAYS registers a service's
top-level YAML key as a network-scoped DNS alias, confirmed against
Compose's own docs (`services` reference: "aliases declares *alternative*
hostnames... the service name itself remains resolvable") — no documented
mechanism suppresses this per-network.

### Concrete before/after

Today (representative pattern across dstdns's compose templates):

```yaml
services:
  vault:                                    # bare compose service KEY — this is what gets auto-aliased
    container_name: dstdns-98535c-vault     # already qualified (unrelated mechanism, doesn't help)
  consul-server:
    depends_on:
      vault: {condition: service_healthy}
    healthcheck:
      test: ["CMD", "curl", "http://vault:8200/v1/sys/health"]
```

To eliminate the bare alias, the KEY itself must already be qualified,
because the key is what Compose auto-aliases:

```yaml
services:
  dstdns-98535c-vault:                      # key IS the qualified form now
    container_name: dstdns-98535c-vault
  dstdns-98535c-consul-server:
    depends_on:
      dstdns-98535c-vault: {condition: service_healthy}   # every reference must follow
    healthcheck:
      test: ["CMD", "curl", "http://dstdns-98535c-vault:8200/v1/sys/health"]
```

Every service key, every `depends_on:` entry, every intra-stack healthcheck/
init-script reference to a sibling by bare name has to move together in one
atomic pass per stack — a partial migration is a Compose parse-time error
(loud, at least, unlike today's silent ambiguity) rather than a
hand-editable transition.

### Why CIU owns it, and what CIU would need to provide

A template-level qualifying primitive, so authors don't hand-interpolate
`{{ deploy.project_name }}-{{ deploy.environment_tag }}-` at every service
key and reference (pure repetition-as-correctness — the exact staleness
hazard class CIU-48/49 also close, but at compose-structure scale instead
of a single default value):

```jinja
services:
  {{ qname('vault') }}:
    container_name: {{ qname('vault') }}
  {{ qname('consul-server') }}:
    depends_on:
      {{ qname('vault') }}: {condition: service_healthy}
```

where `qname()` is a single CIU-provided template function deriving from
the same identity facts `container_name()` already uses — one source of
truth referenced everywhere, never re-typed.

### Why this is explicitly NOT proposed as a backport

Unlike CIU-48/49 (pure default-VALUE changes), this is a breaking
compose-template STRUCTURE change requiring a new template primitive to
exist before any consumer template can adopt it, and a partial migration is
actively worse than the status quo. This is exactly the class of change
v8's `docs/SPEC-RECONCILIATION-2026-08-24.md` "Priority 1: Structural
clarity" bucket exists to absorb deliberately, in one coordinated pass
across all consumer templates — not proposed as a same-day patch on live
current-CIU deployments. CIU-48/49, by contrast, close most of the actual
operator pain (everything except direct ad-hoc bare-name DNS lookups from
outside CIU's own config layer) without this larger change.

**Superseded in one respect by CIU-66 (2026-08-26):** the `qname('vault')`
example above derives from project+instance only, same as `container_name()`
today — it does not add a stack identifier, so two different stacks naming a
service identically would still collide under this proposal exactly as
drafted. CIU-66 proposes `qname()` take a required `stack` argument; land
that signature here rather than shipping `qname()` first and revising its
signature later.

### Oracles

- After this change, the bare service name is NOT resolvable via DNS from
  ANY container in the stack — `getent hosts vault` from a sibling
  container fails (NXDOMAIN), where today it succeeds (ambiguously, when
  multi-homed).
- Controlled wrong implementation: qualifying the service KEY but adding a
  compose long-form `aliases:` entry that re-adds the bare name "for
  convenience" — reintroduces the alias through the back door while
  looking migrated.

**SPEC ownership:** new surface (compose-template Jinja global
functions/filters) — cross-reference
`docs/SPEC-RECONCILIATION-2026-08-24.md` §2b/§2e (`CIU-V8-PREP-3`/`-6`)
as the nearest existing v8 work touching service naming/addressing; land
alongside it.

## CIU-52 — Implement S12's reserved `shared_infra.services[*].aliases`

**Filed by:** dstdns controller session, 2026-08-25, same investigation —
the naming half of the operator's "pass the existing instance's container
names to the new instance" proposal. `docs/SPEC.md:1152-1159` (S12) already
reserves `ciu.instance.shared_infra.services[*].aliases` as
not-yet-implemented. The join mechanism itself IS shipped and appears
production-hardened: `docs/SPEC.md:2482-2560` (S16.1/CIU-22),
`ciu worktree add NAME --shared-infra REF --shared-infra-services S1[,S2]
--shared-infra-ref-projects R1[,R2]` — concurrency-safe liveness
re-validation, Docker-state idempotency, scoped rollback. What's missing:
after joining a reference instance's network, the joining instance has no
CIU-declared name to call the shared service by.

### Why CIU owns it

Additive to an already-shipped mechanism (S16.1) — implementing a reserved
field, not new architecture.

### Proposed contract

```toml
# worktree B's config, joining worktree A's vault
[[shared_infra.services]]
name = "vault"
ref_project = "dstdns"
ref_instance_id = "98535c"          # A's instance_id — derived, not hand-typed
aliases = ["vault"]                 # what B's own templates may call it
```

CIU resolves `aliases` into B's own `topology.services.vault.internal_host`
(CIU-49's field) automatically at join time, pointing at A's already-
qualified `container_name` output — B's config keeps a short local name
while the underlying resolution is CIU-managed, not a bare Docker DNS alias
subject to CIU-51's ambiguity at all.

### Oracles

- After `ciu worktree add ... --shared-infra-services vault`, the joining
  instance's rendered `internal_host` resolves to the reference instance's
  qualified `container_name`, with no hand-written override needed (contrast
  dstdns's current hand-maintained `dstdns-mstest` override for the
  non-shared case, CIU-49).
- Controlled wrong implementation: injecting the reference instance's BARE
  service name instead of its qualified `container_name` — reproduces the
  exact bug this closes, relocated to the shared-infra path.
- Fixture: instance A (reference) + instance B (diverging, shared-infra
  join) + instance C (unrelated, own vault) coexisting — B's resolution is
  scoped to A specifically, unaffected by C.

**SPEC ownership:** `docs/SPEC.md` S12 (declares the field) + S16.1/CIU-22
(the join mechanism this attaches to).

### Disposition (ciu-P31, 2026-08-25) — FIXED

Shipped as SPEC **S16.1a**: a new OPTIONAL, alias-keyed
`[ciu.instance.shared_infra.ref_services.<alias>]` table
(`{service, container, port?}`), the `--shared-infra-ref-services
ALIAS[,ALIAS=REF_SERVICE]` flag on `add`/`create`/`ensure`/`adopt`, add-time
derivation from the REFERENCE's OWN rendered config (`write_rendered=False`,
`environ=<the reference's ciu.env>`) through the same
`deploy.container_name()` used everywhere else, authentication of that
derived name against live Docker state before it is written, an emitted
`[topology.services.<alias>]` block in the joining instance's worktree
overlay, and join-time re-verification before any `docker network connect`.
All three filed oracles are covered as real tests, including the
controlled-wrong (bare-name) mutant and the adversarial three-instance
fixture where C is connected to A's network carrying the identical
`com.docker.compose.service=vault` label.

**Shipped shape differs from the filing's illustrative TOML, deliberately —
the filing misread the shipped schema.** It assumed `shared_infra.services`
and `shared_infra.ref_projects` are paired (one service entry carrying its
owning reference project, with `aliases` hanging off it). They are not, and
never were: **`services` names THIS (joining) instance's OWN diverging-tier
containers** — `connect_shared_infra_after_up`'s target-discovery loop filters
on `com.docker.compose.project=<THIS instance's compose project>` — while
**`ref_projects` names the REFERENCE's compose projects**, consulted only by
`_check_reference_network_and_projects` for AND-combined liveness. They are
two independent lists about two different instances (the shipped fixture uses
two services against one ref project), so neither can name a reference-side
service, and `services[*].aliases` could only ever have addressed the
joiner's own copy of a service — pointing this instance's `vault` at the
reference's `vault` would have been actively wrong. Hence the third,
independent `ref_services` axis; the S12 reservation is withdrawn rather than
implemented. Recorded here explicitly so a future reader does not repeat the
filing's own misreading.

## CIU-53 — `dev.resolve_repo_root` checked ambient REPO_ROOT before `--define-root`

**Filed by:** operator live reproduction, 2026-08-25, in the vbpub/dstdns
joint devcontainer. Corroborated by the worktree-identity-wave retrospective
review's HIGH finding #2 (`dev.py:40-44`, ambient `REPO_ROOT` overriding an
explicit `--define-root`, contradicting CIU-29 req 8's own oracle).

### Observed mechanism and reproduction

Running `ciu worktree list` (and every `ciu dev`/`ciu worktree *` verb) with
no `--define-root`, from inside a real ciu-managed repo, while the shell's
`REPO_ROOT` carried a DIFFERENT, sibling checkout's value (from that
checkout's sourced `ciu.env` — the documented convenience pattern CIU-41
already named): the ambient value silently won, so the command operated on
the WRONG repo. `dev.resolve_repo_root`'s pre-fix body:

```python
env_root = os.environ.get("REPO_ROOT")
if env_root:
    return Path(env_root).resolve()
if define_root:
    return Path(define_root).resolve()
...  # walk-up, only reached when neither is set
```

`REPO_ROOT` was checked **before** `define_root` — the reverse of SPEC S1.1's
own documented order (`--define-root` → `REPO_ROOT` env → walk-up). The CODE
was violating its own documented contract; an explicit `--define-root` did
not even win over a conflicting ambient value. Separately, the previously
*documented* order itself still had a masked-default gap: even with
`--define-root` correctly checked first, an ambient `REPO_ROOT` would still
silently outrank a successful walk-up derivation whenever `--define-root`
was omitted — the exact CIU-41 hazard family, one level up, for the resolver
that decides WHICH repo a command operates on before any identity is even
read.

### Why CIU owns it

`resolve_repo_root` feeds `ciu dev` and every `ciu worktree *` verb,
including destructive ones (`worktree rm`, `worktree branches -y`, and by
extension anything the selected root's `ciu clean` later removes). A
consumer cannot work around a resolver that silently guesses which repo it
operates on; the fix has to live in the resolver itself.

### Disposition — FIXED 2026-08-25 (ciu-P32)

`dev.resolve_repo_root`'s precedence is now: `define_root` (explicit) always
wins outright, no consistency check — an explicit flag is not second-guessed
by a shell variable. Otherwise CIU walks up from `start_dir` for
`ciu.global.defaults.toml.j2`. When that walk-up SUCCEEDS: no ambient
`REPO_ROOT` → use the derived root silently (identical to today); a
consistent ambient value → silent; a DISAGREEING ambient value → REFUSE with
a `[S1.1]`-tagged `ValueError` naming both paths and three remedies (unset
`REPO_ROOT`, pass `--define-root`, or `cd` into the intended repo) — a
refusal rather than `env generate`'s warn-and-proceed, because this value
selects a repo for destructive verbs directly, not a value about to be
freshly written to a generated file. When the walk-up finds NOTHING at all,
CIU falls back to ambient `REPO_ROOT` if set, else `start_dir` — today's
ultimate fallback, unchanged (there is no derived answer for an ambient value
to disagree with in that case). All ~8 real call sites in `cli.py` (`_ksm`,
`_provenance`, `_status`, `_bake`, `_worktree`'s main body, `_worktree_exec`
via its injected resolver, and the `dev` verb inline in `main()`) now funnel
through one `_resolve_repo_root_cli` helper that turns the `ValueError` into
a clean `[ERROR] ...` message + `SystemExit(2)`, matching this codebase's
standard CLI error convention — never a raw traceback, never a caller that
proceeds anyway.

### Oracles

- A real ciu-managed tree, cwd nested inside it, no `--define-root`, ambient
  `REPO_ROOT` set to a different real path → REFUSE naming both paths.
- Same tree, no ambient `REPO_ROOT` at all → derive silently, unaffected
  (the common case never regresses).
- `--define-root` given, ambient `REPO_ROOT` conflicting → `--define-root`
  wins outright, no refusal.
- Walk-up finds nothing, ambient `REPO_ROOT` set → falls back to it
  (unchanged). Walk-up finds nothing, no ambient → falls back to `start_dir`
  (unchanged).
- Every real `cli.py` call site surfaces the refusal as `[ERROR] ...` +
  non-zero exit, not a raw traceback.

**SPEC ownership:** S1.1 (repo-root resolution).

## CIU-54 — 8 other `cli.py` call sites resolve REPO_ROOT via a bare `os.environ.get` fallback

**Filed by:** ciu-P32, as the explicitly-named follow-up from CIU-53's O6
oracle (do not silently widen scope to fix these here).

### Observed mechanism

Independent of `dev.resolve_repo_root` (CIU-53), 8 call sites in `cli.py`
resolve `repo_root` via a bare `Path(os.environ.get("REPO_ROOT", Path.cwd()))`
with NO `--define-root` consideration and NO walk-up at all:

- the `--host` remote branch of `render` (`elif verb == "render"`, `--host`
  path)
- `layouts`
- the `--layout` and `--host` branches of `up` (two separate sites)
- the `--host` branch of `down`
- the `--host` branch of `health`
- `host-secrets`
- `ssh`

This is a THIRD resolution strategy in this codebase, alongside
`dev.resolve_repo_root` (CIU-53, fixed) and `deploy.resolve_repo_root`
(`src/ciu/deploy.py`, which already refuses on an explicit
`--define-root`/ambient `REPO_ROOT` disagreement — a useful existing
precedent, but a different function, in a `scope.forbid` file for ciu-P32).
None of these 8 sites derive from cwd at all; they trust `REPO_ROOT` (or cwd
if unset) unconditionally, with no ambient-consistency check and no walk-up
fallback.

### Why this is a separate ask, not an extension of CIU-53

These sites are all on REMOTE/push-deploy paths (`--host`, `ssh`,
`host-secrets`) or listing verbs (`layouts`) — a different usage shape from
`dev`/`worktree`'s local-repo-identity question, closer to `deploy.py`'s own
resolver than to `dev.resolve_repo_root`. Unifying all of these under one
resolution strategy touches more verbs and is closer to a `deploy.py`
refactor — real scope creep beyond CIU-53's `dev.py`/`cli.py` fix.

### Proposed contract

Not yet designed. At minimum, candidates to evaluate: (a) route these
through `deploy.resolve_repo_root` (already implements a `--define-root`
refusal-on-disagreement, just needs each site to pass its own `--define-root`
value where one exists); (b) route through `dev.resolve_repo_root`/
`_resolve_repo_root_cli` if walk-up-from-cwd is actually desired for these
verbs too. Needs a design pass naming which of these 8 verbs actually accept
a `--define-root` flag today (several currently do not) before either is a
safe change.

### Disposition — FIXED 2026-08-31 (ciu-P45)

Re-derived the 8 sites myself (line numbers had drifted, count held at 8):
`render --host`, `layouts`, `up --layout`, `up --host`, `down --host`,
`health --host`, `host-secrets`, `ssh`. Verified the design pass's own
precondition first — read every one of these 8 sites' local argparse wiring
directly: **none of them registered `--define-root`/`--root-folder` at
all**, confirming the entry's own hint. Chose **candidate (a)**: all 8 now
call a new `_resolve_repo_root_deploy()` wrapper around
`deploy.resolve_repo_root` (the sibling of `_resolve_repo_root_cli`, which
wraps `dev.resolve_repo_root`), because each of these 8 sites' verb ALREADY
routes its own local/profile branch through `deploy.main` →
`deploy.resolve_repo_root` (e.g. plain `ciu up` with no modifier) — routing
the `--host`/`--layout`/listing branches through the SAME function keeps a
verb's resolution identical across all of its own branches, rather than
leaving a third, bespoke strategy in place or adopting
`dev.resolve_repo_root`'s walk-up (which would have made e.g. `ciu up`
resolve one way and `ciu up --host x` resolve a DIFFERENT way — a worse
inconsistency than the one being fixed). Walk-up fits `dev`/`worktree`'s
local-repo-identity question, not these verbs' remote-push/listing shape —
confirmed against the code, not just asserted.

**Mechanism.** A new `_extract_define_root(rest)` pulls
`--define-root`/`--root-folder` out of `rest` FIRST, at every one of the 8
sites, before any other local parsing — consumed there, never left to leak
into a remote argv (`render`/`up`/`down`/`health --host`'s `ssh_exec`/
`_push_host` calls, `ssh`'s `cmd_argv`) or reach `_parse_layout_argv`'s
forbidden-flag guard. It runs with `allow_abbrev=False` deliberately: it
precedes each site's own flag vocabulary, so it cannot verify an
abbreviation is unambiguous the way a single shared parser can, and
`up --layout`'s own pinned abbreviation tests (ciu-P29,
`test_up_layout_refuses_every_abbreviated_forbidden_flag_*_form`) require
bare `--d`/`--r` to still resolve to `--dir`/`--rollback` in
`_parse_layout_argv`'s guard — exactly the prefixes `--define-root`/
`--root-folder` would otherwise have claimed first. `_resolve_repo_root_deploy`
then mirrors `_resolve_repo_root_cli`'s exit contract: any `ValueError`
(`deploy.WorkspaceEnvError` included) becomes `[ERROR] ...` + `SystemExit(2)`,
never a raw traceback.

**Breaking.** `deploy.resolve_repo_root` requires ambient `REPO_ROOT` (or an
explicit `--define-root`) — no cwd fallback. A caller of one of these 8
verbs that previously relied on the cwd fallback (never having sourced
`ciu.env`) now gets a clean refusal instead of a silent cwd guess. On
`render`/`up`/`down`/`health`, `--define-root` was ALREADY documented
verb-wide in `--help`, so this also closes a real doc/behavior mismatch on
the `--host` branch specifically, not just an internal-consistency nicety.
Investigated blast radius directly (not asserted): no shipped `.sh`/CI
script under this repo invokes any of these 8 verbs without first sourcing
`ciu.env`; `docs/CONSUMERS.md` #19 carries the full migration note and
`docs/SPEC.md` S1.1a documents the two-resolver split. `fix(ciu)!:` commit
marker used.

**Full scope landed** — no subset deferral; all 8 sites fixed in one
package, same mechanism throughout.

### Oracles

- Every one of the 8 sites accepts `--define-root`/`--root-folder` and
  resolves against it (verified per-site, including the two `up --layout`/
  `up --host` sites and `layouts`/`host-secrets`, which previously took no
  local flags at all).
- `--define-root` is consumed LOCALLY and never appears in the one remote
  argv string forwarded to a `--host`/`ssh` target (verified for `render`/
  `up`/`down`/`health --host`, `up --layout`, and `ssh`'s `-- cmd` boundary
  specifically — a `--define-root` literal appearing AFTER `--` is remote
  command text, never a local flag).
- `--define-root` disagreeing with a set ambient `REPO_ROOT` REFUSES with a
  `[S1.1]`-tagged message naming both paths (verified on `ssh` and
  `up --layout`), matching `deploy.resolve_repo_root`'s existing contract.
- No ambient `REPO_ROOT` and no `--define-root` REFUSES with `[ERROR]
  REPO_ROOT not set...` rather than silently using cwd (verified on `ssh`
  and `host-secrets`).
- `up --layout`'s forbidden-flag guard still catches every abbreviation
  length of its own 6 flags, including bare `--d`/`--r`, unaffected by the
  new flag (ciu-P29's pinned suite, re-run green, unmodified).
- Real gate green at 100% line+branch coverage (see `ciu-P45-REPORT.md`).

**SPEC ownership:** S1.1a (new sub-clause, `docs/SPEC.md`) — extends S1.1's
walk-up resolver with the deploy-routed resolver's own order, and names
which verbs use which.

## CIU-55 — No per-lane gate invocation timing is measured, so provisional-merge
rigor tradeoffs are guesses, not decisions

> **RETRIAGED 2026-08-31 -> run-gate RG-27.** The operator's re-read: in the
> CURRENT (pre-v8, pre-gate-absorption) architecture, run-gate is the layer
> that actually invokes each lane and has direct, unmediated visibility into
> start/stop timestamps and exit status — CIU would have to wrap or
> intercept run-gate's own invocation loop to get the same data first-hand,
> which is more machinery than the "CIU already owns a per-instance
> persisted-state file" argument below saves. The full design (bounded
> per-commit history, a latest-result slot that accepts unsuccessful/aborted
> runs without polluting history, a query verb in both machine- and
> human-readable form) now lives at `run-gate-project/KNOWN_ISSUES_TODO_BACKLOG.md`
> RG-27. The reasoning below is kept as the recorded design discussion that
> produced this ID, not as an active spec.

**Filed by:** dstdns operator directive, 2026-08-25, during a controller
handoff-mandate interview (`dstdns/nyxloom-trove/decisions.md` D-204). The
mandate under discussion proposed a lighter merge policy — merge on R0+R1 +
adversarial review, defer R2 to a sidetrack, "good enough" provisional merge
to unblock dependent packages, higher rigor run async later. Asked to adopt
it, the operator declined to decide blind: *"we need estimates/last
measurements how long a specific rigor for each lane [takes]. something ciu
could handle in v8 when managing lane invocation and persist measurement
results to a table in `ciu.global.toml` or a separate file? then we can make
smarter choices, e.g. skip a long rigor, do a provisional merge ... and run
higher rigor async on remote host."*

### Observed mechanism (the gap, not a defect)

Per the current dstdns gate-layering split (`run-gate` owns invocation
mechanics, `assay` owns judgment policy, CIU owns runner lifecycle —
`vbpub@4c6eb2b6`, CIU-40), lane duration is currently informal: a controller
or implementer notices a gate command took "a while" from wall-clock
observation while waiting on it, and that observation is lost the moment the
terminal scrolls past it. Nothing durable records:

- how long lane X took THIS run, on THIS worktree/instance, for THIS commit
- how that compares to lane X's typical/historical duration
- which lanes are cheap-to-always-run vs. expensive-enough-to-consider-
  deferring

Without this, "defer R2, run it async" is not a measured tradeoff — it is a
guess dressed as a policy, and the dstdns core-workflow track explicitly
declined to adopt it blind on 2026-08-25 (D-204) for exactly this reason: the
just-completed wave's full-R1+R2 discipline caught two real defects (a
silently-reintroduced fix, a vacuous test oracle) that a deferred-R2 policy
would have let ship.

### Concrete shape (illustrative, not a commitment)

```toml
# ciu.global.toml (or a sibling, e.g. ciu.lane-timing.toml) — per CIU instance
[lane_timing."gate.schema"]
last_duration_s = 41.2
last_run_at = "2026-08-25T14:03:11Z"
last_worktree = "p132-worker-io-execution-repair"
last_commit = "9b334adf"
last_outcome = "pass"
p50_duration_s = 38.7      # rolling stat across N most recent invocations
p95_duration_s = 52.0
sample_count = 14

[lane_timing."gate.assay-dlq"]
last_duration_s = 612.4    # an R2-class lane, visibly the expensive one
...
```

A controller could then ask CIU (or a thin CLI: `ciu lane-timing show
<lane>`) "what does this lane typically cost" BEFORE deciding whether to
gate synchronously or dispatch it async and merge provisionally pending its
result — an informed skip, not a blind one.

### Why CIU owns it, not run-gate or assay

`run-gate` invokes lanes but is deliberately mechanics-only per CIU-40's own
layering (argv/docker/cgroup/pin-verify — no judgment, no persisted state
across runs). `assay` owns mutation-judgment policy, not timing. CIU already
owns runner LIFECYCLE (the worktree/instance a gate runs inside,
`ciu.global.toml`/`ciu.env` as the existing per-instance persisted-state
surface) — it is the only layer with both (a) a stable per-instance identity
to key measurements against and (b) a config file already treated as the
place durable CIU-instance facts live. Timing capture itself could be a thin
wrapper CIU hands `run-gate` (start/stop timestamps around the invocation it
already shells out to) rather than CIU parsing lane semantics.

### Proposed contract (not yet designed — this entry makes the ask findable)

- CIU records start/end wall-clock time + outcome (pass/fail/error) for
  every lane invocation it launches, keyed by lane name + instance identity
  + commit.
- Persisted to a CIU-owned file (`ciu.global.toml` lane-timing table, or a
  sibling file if commingling with deployment identity config is
  undesirable — needs a design call).
- A query surface (`ciu lane-timing show <lane>` at minimum) so a controller
  can read recent/typical duration before deciding sync-vs-async/defer.
- Explicitly OUT of scope for this entry: CIU does not decide the
  rigor/defer POLICY itself — that stays a consumer (dstdns controller)
  decision informed by the data CIU now provides. CIU's job stops at
  measuring and persisting.

### Oracles

Not yet written — needs a design pass first (file location, retention/rollup
policy — unbounded history vs. rolling window, concurrent-instance write
safety if two worktrees' gates run simultaneously against the same
`ciu.global.toml`).

- Controlled wrong implementation to watch for once built: recording only
  the LAST invocation with no rolling stat — a single slow outlier run (host
  under load from an unrelated process) would then look like the lane's
  permanent cost, defeating the entire point of informed decision-making.

**SPEC ownership:** new surface — no existing SPEC.md section owns
invocation-timing telemetry; nearest neighbor is CIU-40's runner-lifecycle
split. v8-timed: this is new persisted state and a new query surface, not a
same-day patch on current CIU, and dstdns's own merge-rigor decision (D-204)
does not block on it — it explicitly deferred adopting any lighter policy
until this kind of data exists.

## CIU-56 — the gate's hook-template coverage is scheduling luck, not measurement

**Filed by:** ciu-P26, 2026-08-25, after the 100% gate flipped to 99.85% on a
change that touches no hook code whatsoever.

### Observed mechanism (reproduced, not inferred)

`hooks_runner._load_hook_module` loads a hook the way CIU really does — by
FILE PATH, via `importlib.util.spec_from_file_location`, under a synthetic
module name `_ciu_hook_<stem>_<id>` that is deliberately not inside the `ciu`
package namespace. **`--cov=ciu` does not measure such a module at all**
unless the same file was ALSO imported normally, as
`ciu.hook_templates.post_compose_db`, earlier in that same worker process:

```
$ .venv/bin/python -m pytest \
    "tests/tests/test_ciu_scaffold_hooks.py::test_shipped_template_run_defaults_ready_and_reports_missing_secret" \
    --cov=ciu --cov-branch --cov-report=term-missing -q -n 0
src/ciu/hook_templates/post_compose_db.py   19  19   4  0    0%   27-82
1 passed

$ # ... the SAME test, preceded in-process by the normal-import test:
$ .venv/bin/python -m pytest \
    ".../test_shipped_template_module_shape" \
    ".../test_shipped_template_run_defaults_ready_and_reports_missing_secret" \
    --cov=ciu --cov-branch -q -n 0 -p no:randomly
src/ciu/hook_templates/post_compose_db.py   19   6   4  1   61%   46, 75-82
```

The test passes and `run()` genuinely executes in BOTH runs. Only the second
one is measured. So the shipped template's `run()` body is not actually
covered by the gate; it merely LOOKS covered whenever xdist happens to place
the two kinds of test in one worker.

`run-ciu-tests.py` runs `-n auto` with xdist's default `--dist load`, which
distributes test-by-test and therefore SPLITS `test_ciu_scaffold_hooks.py`
across workers. Whether the co-location happens is scheduling luck, and the
luck changes with the suite's test COUNT.

### Why this is a gate-integrity bug, not a flake to retry

Reproduced on the **clean baseline** (`HEAD = 6f80e2cf`, zero source changes)
by adding one file of 122 trivial `assert True` tests: 2 of 3 `-n auto` runs
then reported `post_compose_db.py` at 17% and the gate at 99.85%. Removing
that file restored 6/6 green. ciu-P26's own +122 real tests reproduce it 6/6.
Every future package that adds tests will keep tripping it, and — worse — the
15 statements in question have never really been measured.

Green under `-n 0` (serial), and under `-n auto --dist loadfile`, which keeps
a file's tests in one worker. `run-ciu-tests.py` forwards extra argv, so
`.venv/bin/python run-ciu-tests.py --dist loadfile` is green today.

### Proposed fix (needs a file outside ciu-P26's scope.touch)

Either, or preferably both:

1. `tests/tests/test_ciu_scaffold_hooks.py` — add a module-level
   `import ciu.hook_templates.post_compose_db  # noqa: F401` so EVERY worker
   that runs any test from that file has the module normally imported, making
   the path-loaded execution measurable regardless of scheduling. One line,
   no behavior change.
2. `run-ciu-tests.py` — add `--dist loadfile`, so a test file's coverage can
   never depend on cross-worker placement again. This is the general fix; the
   same latent trap applies to any other file whose coverage needs two
   different tests to share a process.

A follow-up should also ask the broader question the reproducer exposes: is
any OTHER path-loaded module (consumer hooks under `tests/`, scaffolded hook
copies) silently unmeasured today?

**SPEC ownership:** none — this is gate/test-infrastructure, not normative
behavior.

## CIU-57 — `CIU_KSM` missing from the autouse ambient-env scrub fixture

**Filed by:** controller, 2026-08-25, while verifying the CIU-56 fix
(`--dist loadfile`) by re-running the gate several times in a row.

### Observed mechanism

`tests/conftest.py`'s `_scrub_ambient_identity_env` (ciu-P13) clears a
closed list of ambient env vars before every test body via
`monkeypatch.delenv`, specifically so a test's outcome cannot depend on
whatever the invoking shell (or an earlier test) happened to leave set.
`CIU_KSM` was never in that list, despite `governance.resolve_ksm_optin`
reading it fresh on every call and CHANGES.md's own history recording at
least two prior one-off fixture-level pins
(`pin CIU_KSM=off in build_repo`, `pin CIU_KSM=off in the S4.12 refresh
test`) as "flake hunt" fixes for exactly this class of leak — local
patches on individual symptoms, never a fix of the shared fixture's
actual coverage.

Live-reproduced while re-running the gate under the new `--dist loadfile`
(CIU-56's fix): `test_absolute_governance_ksm_path_is_preserved_in_overlay`
(`test_ciu_composefile_branch109.py`) intermittently failed
`KeyError: 'volumes'`. Root cause traced to
`composefile.generate_overlay` (`src/ciu/composefile.py:1227`):
`ksm_rel = governance_mod.resolve_ksm_optin(str(gov_cfg.get("ksm_optin") or ""))`
— if `CIU_KSM` is set to anything in `("0", "off", "false", "no", "")` at
call time, the test's own configured `ksm_optin` (a real shim path) is
silently overridden to empty, so neither the `BUILTIN_KSM` branch nor the
`elif ksm_rel:` branch fires, `_ksm_optin_source` is never set, and the
resulting compose service never gets a `volumes` key at all — exactly the
observed `KeyError`.

**Exact contamination vector not pinned down**: no raw (non-monkeypatch)
`os.environ["CIU_KSM"] = ...` assignment exists anywhere in `src/` or
`tests/` (grepped), the one test that sets it
(`test_spec_contracts.py:151`) does so via `monkeypatch.setenv` (which
auto-reverts at that test's own teardown), and the ambient devcontainer
shell does not have it set either. The fix closes the class regardless of
the precise vector — the same reasoning already applied to the other 6
scrubbed vars, none of which needed their leak source individually
diagnosed before being added.

### Fix

Added `"CIU_KSM"` to `tests/conftest.py`'s `_AMBIENT_ENV_VARS`. Verified:
5 consecutive full-gate runs green afterward (this specific test did not
recur as a failure across ~10 total gate runs following the fix).

**SPEC ownership:** none — gate/test-infrastructure.

## CIU-58 — shared, on-disk `test-repo/` fixture source is not test-isolated, races under parallel workers

**Filed by:** controller, 2026-08-25, found live while stress-testing the
CIU-56/CIU-57 fixes with repeated full gate runs — not caused by either.

### Observed mechanism

`test_ciu_render_selection_context.py::test_engine_threads_selection_into_configfiles_and_hooks`
failed once (of roughly 10 repeated full-gate runs) inside its own
`_add_stack` helper's `shutil.copytree(SRC_APP, dst)` call, where `SRC_APP`
is `test-repo/applications/app-config` — a real, checked-in directory in
the repository, not a fresh per-test tmp_path. The failing run's captured
`entries` listing included `ciu.compose.yml` (a rendered, normally-
gitignored artifact) and `__pycache__` alongside the template's own
source files, suggesting the shared source directory's on-disk state can
be mutated (rendered into, executed) by something else running
concurrently, and `copytree`'s directory-entry enumeration can be
racing that mutation — a classic TOCTOU between listing entries and
copying each one.

This is a **structurally different** problem from CIU-57 (no shared env
var involved) and was not investigated further: pinning down which OTHER
test, fixture, or process actually mutates `test-repo/applications/
app-config` — and whether it is another test in a sibling worker, a
leftover artifact from an interactively-run `ciu` command against this
same tree (this repo's own `test-repo/` is also used for manual smoke
testing), or something else — needs a dedicated investigation, not a
guess.

### Why not fixed now

Out of scope for this wave (identity-facts/CIU-25 groundwork), and
genuinely rare in this run (1 of ~10). Filing it rather than letting it be
rediscovered from scratch, per this backlog's own established practice.

### Proposed direction (not designed)

Enumerate every test that reads `test-repo/` (or any other shared,
non-`tmp_path` source) via `copytree`/direct read, and either: (a) isolate
one pristine copy of the needed subtree once per test SESSION (not per
test) into a location nothing else touches, or (b) generate the fixture
tree synthetically per test instead of copying from a shared, mutable,
checked-in directory at all.

**SPEC ownership:** none — gate/test-infrastructure.

## CIU-60 — Jinja TEMPLATE rendering's `env` context is still raw ambient `os.environ`; hooks got the safe S9.3 treatment, templates never did

**Filed by:** ciu-P33 (controller, from the operator architecture discussion
of 2026-08-25 — the same devcontainer live-bug thread that produced CIU-53),
alongside the fix, so a future reader finds the "why" without re-deriving it.

### The operator's question

Verbatim in substance: *"should the `env` / `ciu.global.defaults.toml.j2`
usage be reconsidered for every `ciu` verb"* — followed by the three
constraints that closed the design: *"we cannot write generated vars to
`ciu.global.toml.j2` because this gets committed"*, *"we could write to
`ciu.global.toml` instead of using `ciu.env`"*, and (separately) *"`ciu env
apply` or `ciu env source`"* / *"does `ciu clean` also remove
`ciu.global.toml`? … maybe have a `ciu clean --vanilla`"*.

### Observed gap

S9.3 already stops hooks from trusting ambient state: a hook receives
`ctx.instance_id`/`ctx.network` read from THIS workspace's own `ciu.env` by
exact path. S3.2's template render context never got that treatment — `env`
is raw `os.environ`. So the documented convenience of a login shell having
sourced a sibling checkout's `ciu.env` (the CIU-41/CIU-47/CIU-53
contamination path, live-reproduced three times this session) makes a
template's `{{ env.PHYSICAL_REPO_ROOT }}` render the OTHER checkout's host
path — silently, into a bind mount, with no error anywhere. CIU-53 closed the
level ABOVE this (which repo a verb operates on); this is facts ABOUT the
already-discovered workspace.

### Why the obvious fix was rejected

The first controller proposal was a fresh-every-render Jinja context
injection: `ciu.physical_repo_root` and friends, computed per render. The
operator rejected it, correctly — it manufactures a variable that appears
from nowhere, backed by no file, that cannot be inspected or diffed. That is
the same "magically available var" hazard the whole session was fighting;
trading an ambient value for an invisible one is not a fix.

### Resolution (shipped by ciu-P33)

SPEC S3.1b gains a CIU-owned `[ciu.instance.generated]` table inside the
already-shipped, already-gitignored, already-clean-surviving per-checkout
overlay `ciu.global.worktree.toml.j2` — CIU-52's exact precedent, a different
field. `ciu env generate` upserts six snake_case keys (`repo_name`,
`instance_id`, `network`, `physical_repo_root`, `repo_root`, `public_fqdn`)
from the SAME in-memory values it writes to `ciu.env`, never re-derived and
never read back. Templates then reach them as
`{{ ciu.instance.generated.physical_repo_root }}` through the merge
`render_global_chain` ALREADY performs on this file — no new context-building
code anywhere, and a real file behind every value. The write is not gated on
an S16 instance record, because the read side is not either: gating would have
left the primary/main checkout (where the operator was standing) unfixed.

The write is a text-level surgical block replace, not a `tomllib` +
`tomli_w` full-file round-trip: the latter carries every VALUE across
correctly while destroying every comment and reformatting every table in a
file S3.1b explicitly invites operators to edit. CIU owns exactly the bytes
from its table header to the next table (minus that region's trailing
comment run, which belongs to the following table); everything else survives
byte for byte, forever. Hand-edits inside the owned table are silently
overwritten, and the block says so inline.

`ciu.global.toml` was rejected as the destination on a mechanical fact: it has
no state preservation. Only a stack's own `ciu.toml` preserves `[state]`
across re-render (S3.4); the global rendered file is regenerated whole from
its source layers on nearly every verb.

The two QOL asks from the same conversation shipped with it:

- **`ciu env print`** (S10.1) — prints the existing `ciu.env` as `export
  KEY='value'` lines for `eval "$(ciu env print)"`. Deliberately NOT `apply`
  or `source`: a subprocess cannot mutate its parent shell's environment, so
  either of those names would document a capability no implementation can
  provide.
- **`ciu clean --vanilla`** (S6.4b) — additionally removes `ciu.global.toml`,
  `ciu.env` and `ciu.global.worktree.toml.j2`. Purely additive; plain `clean`
  still leaves all three untouched (regression-guarded), and `--vanilla` runs
  only after a teardown that actually succeeded.

### Side-finding: the file SPEC calls gitignored was not, here

SPEC S3.1b and CIU's own published `.gitignored.ciu` sample rules both list
`ciu.global.worktree.toml.j2` as gitignored. CIU's OWN `.gitignore` did not —
invisible until now, because nothing wrote this file at a TRACKED repo root:
`_write_worktree_overlay`'s only call site is worktree creation, always into
a fresh checkout. With `env generate` now upserting into it unconditionally,
the integration suite (`test_ciu_test_repo.py`, which generates into the
committed `test-repo/` fixture) immediately left an untracked file that would
red the dirty-tree gate (S18.4) on every run. Fixed in the same commit by
adding `**/ciu.global.worktree.toml.j2`. The consumer-facing half of the same
omission — `ciu init`'s scaffolded `.gitignore` — is filed as **CIU-61**;
`scaffold.py` was outside this package's scope.

**SPEC ownership:** S3.1b (`[ciu.instance.generated]`), S6.4b
(`clean --vanilla`), S10.1 (`ciu env print`).

## CIU-61 — FIXED (ciu-P44) — `ciu init`'s scaffolded `.gitignore` omits `ciu.global.worktree.toml.j2` (and two others)

**Filed by:** ciu-P33, 2026-08-25, as the named follow-up from the
`.gitignore` side-finding above.

### Observed

`scaffold.py`'s `_GITIGNORE_ENTRIES` writes four entries into a consumer's
`.gitignore`: `ciu.env`, `ciu.global.toml`, `**/.ciu/`,
`**/ciu.compose.yml`. CIU's own published `.gitignored.ciu` sample-rules file
lists eight, including `ciu.global.worktree.toml.j2`,
`ciu.worktree-instance.json`, `**/ciu.toml` and `**/ciu.toml.j2`. Two
hand-maintained copies of one list, already drifted.

### Why it matters now

Before CIU-60, `ciu.global.worktree.toml.j2` only ever appeared in a checkout
a managed worktree command had just created. `ciu env generate` now upserts
`[ciu.instance.generated]` into it on every run, in every checkout including
the primary one. A freshly `ciu init`-ed consumer repo therefore gains an
untracked file carrying machine-specific facts — this developer's host path
(`physical_repo_root`), instance id, and public FQDN — which is exactly the
class of value that should never reach a tracked file, and which an
unsuspecting `git add -A` will commit.

### Proposed direction (not designed)

Reconcile the two lists. Prefer deriving `_GITIGNORE_ENTRIES` from
`.gitignored.ciu` (or vice versa) over adding a fifth literal to a list that
has already proven it drifts; the per-entry "why" comments the scaffolder
attaches would need a home in whichever file becomes the source.

**SPEC ownership:** S19.1 (`ciu init` scaffold), S3.1b (the file's declared
gitignored status).

## CIU-71 — a stack's relative `build.context` resolves against the compose file's own directory, not the repo root, because `ciu` never passes `--project-directory`

**Filed by:** dstdns-P147b, 2026-08-30 (`dstdns@1171d8d3`,
`nyxloom-trove/decisions.md` D-244; worktree
`/workspaces/dstdns/.worktrees/p147b-vertical-corpus-e2e`).

### Observed

`ciu up --dir infra/mock-targets` (dstdns) failed:

```
resolve : lstat /workspaces/dstdns/.worktrees/p147b-vertical-corpus-e2e/infra/mock-targets/tests: no such file or directory
```

`infra/mock-targets/ciu.defaults.toml.j2` declares
`[mock_targets.image] build_context = "."`, rendered into the stack's
`ciu.compose.yml.j2` as a relative `build: context: .`. The stack's own
Dockerfile `COPY`s from `tests/` (a repo-root-relative path, e.g.
`COPY tests/fixtures/mock_data ...`), which only resolves correctly if
Compose treats `.` as the REPO ROOT. It does not: `docker compose`
resolves a relative build `context:` against the **compose file's own
directory** (`infra/mock-targets/`) unless invoked with
`--project-directory <repo-root>` — which `ciu` never passes (grepped the
installed `ciu` package's own source: no such flag exists anywhere in its
`docker compose` invocation call sites).

### Why this was invisible until now

`infra/mock-targets` is the ONLY stack in the dstdns consumer repo with a
`build:` section at all — every other stack references a pre-baked
`image:` tag, so `ciu`'s compose invocation never needed to get a build
context right before. dstdns-P147b's own package was the first-ever bring-up
of `infra/mock-targets`.

### Workaround used (disclosed, not a fix)

An untracked, gitignored, per-instance `infra/mock-targets/ciu.toml.j2`
overlay setting `build_context = "../.."` (stack-relative, since Compose's
default DOES resolve against the compose file's own directory) — destroyed
automatically at `ciu worktree rm`, never reaching the tracked checkout.

### Fix

Two independent directions, either sufficient alone:
1. **ciu (this repo):** always invoke `docker compose` with
   `--project-directory <repo-root>` (`PHYSICAL_REPO_ROOT`/`REPO_ROOT`
   already resolved elsewhere in the codebase) so every stack's relative
   paths — build contexts included — resolve against the repo root
   uniformly, matching what a stack author would reasonably expect from a
   tool that already centralizes path resolution for bind mounts.
2. **Consumer-side (no ciu change):** document that a stack's own
   `build.context` must be REPO-ROOT-relative as authored (e.g. `"."`
   really means "the compose file's own directory", so a Dockerfile that
   `COPY`s repo-root-relative paths must instead declare
   `build_context = "../.."`-style paths, stack-relative). Weaker: every
   future stack author must rediscover this the same way P147b did.

**SPEC ownership:** wherever `ciu`'s compose-invocation construction lives
(the `docker compose ... up -d` call site building the argv from rendered
stack config) — not yet cross-referenced to a SPEC section number by this
filer; the next triager should locate and record it.

## CIU-72 — v8 gate: the LaneResult must carry the verdict's `helpers[]`; `ciu check`/`ciu gate doctor` must verify environment fitness for language-bound assay lanes via `assay lanes --json`; `request_base` is derivable, not restated

**Filed by:** the assay 3.1.0 design review, 2026-08-30
(`assay/nyxloom-trove/reports/assay-3.1-js-adapter-design-review-2026-08-30.md`
§4 D3; assay **B044** is the judge-side half). **SPEC ownership:** SPEC-V8
S16.9 (LaneResult), S15.3 stage 12, S16.4/S16.5, S16.10 (`ciu gate doctor`).
Pointer notes were added at those sections in the same pass (operator ruling
2026-08-30: file AND annotate).

### Observed (in the spec, before any code exists)

1. S16.9's LaneResult copies `judge_provenance` and the resolved `REF` from
   the verdict and nothing else. assay's verdict also carries `helpers[]`
   (`verdict.schema.json` `properties.helpers`: `role`/`tool`/
   `resolved_path`/`identity` — "every external helper an adapter actually
   invoked… so a coverage or mutation claim is reproducible against a known
   tool identity", assay A-230a). The Go adapter (assay A-217/A-239) records
   its statement-position oracle there. A Go verdict's gate envelope without
   it is not reproducible from the LaneResult alone — exactly the property
   S16.9 exists to guarantee for `judge_provenance`.
2. S15.3 stage 12 reads `assay.toml` for lane names only (a deliberate
   boundary; keep it). Consequence: a `judge.language = "javascript"` lane
   in an environment without Node, or a Go lane without its helper, passes
   `ciu check` and fails at run time — `NO_MEASUREMENT`/
   `MISSING_EXTERNAL_TOOL` at best; with `npx` and no `--no-install`, an
   unpinned registry fetch (assay B041). The fitness fact is knowable
   statically.
3. S16.5's `request_base = true` restates the assay lane's own
   `judge.base_source = "request"` — one fact, two spellings (the proposal's
   P1); when they disagree the failure is assay's run-time refusal, not a
   `ciu check` finding.

### Fix

- **S16.9:** `helpers?: [...]` copied verbatim from the verdict (present iff
  the verdict carries it; never `[]`).
- **S15.3 stage 12 / S16.10:** when the judge is reachable in the lane's
  environment (the same "reachable" as the S16.3.1 floor check — one exec,
  not two), run `assay lanes --json --file assay.toml` (assay B044,
  `inventory_schema: 1`) once per gate run and, per assay lane: (a) every
  `external_tools` entry and `argv0` resolves on PATH inside the environment
  (`command -v`), else ERROR `[S16.4] lane 'ui-unit' needs 'node' in
  environment 'tester'`; (b) `request_base` is derived from `base_source ==
  "request"`; an explicit `request_base` key stays legal as a restatement
  that must AGREE (`[S16.5] request_base = false but assay lane 'p129…'
  delegates its base`). `ciu gate doctor` prints the per-lane table.
- Boundary respected: ciu never parses `assay.toml` beyond lane names; it
  asks the judge, exactly as it asks `assay --version`.

### Backport to the current gate (run-gate v23) — filed 2026-08-30

(b) and (c) are backportable on run-gate's current `schema_version = 1`
(the proposal's own §4.11 "ship now" class) and are filed as run-gate
**RG-25** (per-lane toolchain fitness in `doctor`/`--check-env`) and
**RG-26** (`run-gate <lane> --base REF` → `--request-base REF`, with the
delegating lanes DERIVED from `assay lanes --json` — no restated key at
all, which v7 gets for free and S16.5 should keep in mind). Both depend on
assay B044. (a) is v8-only: run-gate emits no LaneResult envelope of any
kind (`run-gate.py` writes no result JSON — the verdict file IS the result,
and it already carries `judge_provenance` and, later, `helpers[]`), and
the proposal freezes run-gate at v23 with a one-release overlap.

### Acceptance

- [ ] S16.9/S15.3/S16.5/S16.10 amended (the pointer notes become normative
      text); a LaneResult fixture carrying `helpers`;
- [ ] a check-stage test: a javascript lane + an environment image without
      `node` → ERROR naming lane/tool/environment; with `node` → passes;
- [ ] a `request_base` disagreement test;
- [ ] the floor check and the inventory call share one judge-reachable
      code path.

---

## CIU-73 — v8 demo/spec: a language-bound (`javascript`) assay lane, and the dependency-closure cache on the tester environment; say once that closures are the environment's

**Filed by:** the assay 3.1.0 design review, 2026-08-30 (§3 G1, §4 D5;
assay **B041** is the judge-side half). **SPEC ownership:** S16.4
(`extra_mounts`, `image_from`), S16.5, Appendix A (migration); the demo's
`[testing]` and `assay.toml`.

### Observed

- assay's snapshot is `git read-tree <commit>` into a temp dir — committed
  objects only (assay `isolation.py:577`, A-161/A-184). A JS lane's
  `node_modules` (gitignored, in-tree) never exists inside it; Python (venv)
  and Go (`GOMODCACHE`) closures are out-of-tree and never met this.
- dstdns's `tools/test-runner` image ships Node and runs `npm ci` into the
  bind-mounted checkout at gate time (`Dockerfile:17-43`); nothing reaches
  the snapshot.
- The v8 demo's only UI lane is `kind = "command"` (typecheck + browser
  tests); no assay lane in the model is language-bound, so nothing exercised
  whether an S16.4 environment can express "this lane's closure lives here".

### Fix

- **S16.4**, one sentence: an environment also provides a lane's dependency
  closure — an offline package cache baked into the image or mounted via
  `extra_mounts`; assay's lane rebuilds the in-tree closure offline from the
  committed lockfile (assay B041 pattern (a)); `link_paths` (assay B041 (b))
  is the lane's declared alternative and is recorded in the verdict.
- **Demo** (done in this pass, with pointers to this entry):
  `[testing.environments.tester] extra_mounts = ["/var/cache/dstdns/npm:/opt/npm-cache"]`;
  `[testing.lanes.ui-unit] kind = "assay"` → assay lane `ui_unit`
  (`javascript`, offline `npm ci`, `--no-install` runner, `producer` to
  follow assay B045); the demo README row.
- **Appendix A** migration note: the tester image bakes the npm cache from
  the committed lockfile (dstdns-side), or the host provides the directory
  named in `extra_mounts`.

### Backport to the current gate (run-gate v23) — filed 2026-08-30

Needs no ciu or run-gate code at all: `exec` environments get the cache
from the runner STACK (baked into the image from the committed lockfile, or
a compose volume in the runner's `ciu.compose.yml.j2` — consumer config);
ephemeral environments use `RUN_GATE_EXTRA_MOUNTS=<host>=/opt/npm-cache`
(`run-gate.py:34`, existing knob). The doc sentence now lives in run-gate
`CONSUMERS.md` (`kind = "assay"` section, "Where a lane's dependency
closure lives", 2026-08-30). Only the demo/spec half of this entry is v8's.

### Acceptance

- [ ] S16.4 sentence + Appendix A note;
- [ ] the demo lane validates (`validate_demo.py`) and CIU-72's stage-12
      check reports `node` fitness for it;
- [ ] `ciu gate doctor` lists the mount.

---

## CIU-75 — FIXED (ciu-P42) — backport v8 F2 identity: the overlay becomes the sole instance-fact source, `ciu.env` demoted to a legacy write-only export (BREAKING, ships as ciu 7.7.0)

**Status: FIXED 2026-08-31 by ciu-P42**, pending release as **ciu 7.7.0**.
All four acceptance criteria met — see the checked boxes at the end of this
entry. Implementation: SPEC **S3.1c** (new section, identity-source
precedence), `workspace_env.read_generated_facts` / `has_generated_facts` /
`identity_env_from_facts` / `read_instance_identity_env` /
`seed_identity_env`, twelve migrated call sites plus the STEP-1 environment
seed, `tests/tests/test_ciu_identity_cutover_ciu75.py`, `docs/CONSUMERS.md`
§11b, `CHANGES.md` `[7.7.0]`. Report:
`nyxloom-trove/reports/ciu-P42-REPORT.md`.

**Round-1 review: the first implementation was REJECTED as an incomplete
cutover, and completing it — not narrowing the claim — is what closed this.**
The twelve sites of the gap analysis below were real but were not the whole
surface. `bootstrap_workspace_env` — STEP 1 of `ciu up`/`check`/`render`/
`graph` — still seeded `os.environ` from `ciu.env`, and it seeded
skip-if-present, so an inherited value was never displaced. Roughly 26
internal sites read `REPO_ROOT` / `PHYSICAL_REPO_ROOT` /
`DOCKER_NETWORK_INTERNAL` / `PUBLIC_FQDN` straight from ambient, and so does
every `$VAR` in a rendered config — including the shipped
`network_name = "$DOCKER_NETWORK_INTERNAL"`. A shell that had sourced a
SIBLING checkout's `ciu.env` therefore still won, with nothing corrupted and
nothing hand-edited (the reviewer reproduced a render naming the sibling's
network). Clause 1 of S3.1c was true of the twelve sites and false of the
product. Now S3.1c clause 2a seeds the six facts from the table, OVERRIDING
ambient; `ciu.env` is read at startup for MACHINE facts only, by exact path,
and cannot abort a verb. Three further round-1 findings landed with it: the
deprecation notice was breaking `ciu check --json` (stdout, ahead of the
document) and is now on stderr for bootstrap-triggered regeneration; `ciu
worktree reap` now reports a checkout it could not delegate to `ciu clean`
instead of silently bare-`docker rm`-ing it; and the stale
`ciu.env`-as-read-source claims left standing across SPEC and CONSUMERS were
swept.

**Version note (2026-08-31, controller):** originally filed targeting
`ciu 7.6.0`. The Checkpoint-1 backlog wave (CIU-62/63/64/65/67/68/69/70/71/74
+ CIU-76 test-determinism fix) released first and consumed `ciu-v7.6.0` as
its own natural minor bump. This entry now targets **ciu 7.7.0** instead —
still an explicit override of the estate's normal "breaking waits for the
next major" convention (the number moved by one, the deliberate-override
reasoning below is unchanged).

**Filed by:** operator directive, 2026-08-31. The v8 proposal's F2 fork
(`docs/CIU-V8-TESTING-GATE-PROPOSAL.md` §4.3.1 table, §4.1.3 "Identity
source") decided: identity facts move fully into the overlay TOML, `ciu.env`
becomes legacy output — "the main repo is also a worktree — just a special
one." CIU-60 (FIXED, current 7.5.x) already upserts
`[ciu.instance.generated]` into the gitignored overlay
`ciu.global.worktree.toml.j2` on every `ciu env generate`, but per the v8
doc's own V8-2 gap note, `ciu.env` **remains the thing ciu internals
actually read** — the overlay write was additive, not a cutover. The
operator's instruction: backport the cutover half of F2 now, ahead of v8's
other schema-revision-8 changes (file renames, `[testing]` absorption, etc.
— those stay v8-only), released as **ciu 7.7.0** (see the version note
above) — an explicit override of
the estate's usual "breaking changes wait for the next major" convention,
because this specific change is self-contained and does not require v8's
other, much larger schema changes to ship safely on its own.

### The gap

`ciu.env` is read (or existence-checked) by exact path at 12 call sites,
source-confirmed 2026-08-31: `worktree.py:1137,1229,2635,2884,3250,3859,4266`;
`engine.py:948,1182,1484`; `deploy.py:1882,2838`. This is a materially larger
surface than the v8 proposal doc's own citation (`paths.py:70/78`,
`workspace_env.py:1167ff`), which was either illustrative or written against
a different checkout state — do not trust it as the exhaustive site list.
Each of the 12 needs individual classification before a fix can be called
complete:

- some are plain **existence checks** (`.is_file()`) used as a worktree/
  instance-readiness signal — these may be fine to keep, or may need to
  check for the overlay's presence instead, depending on what "ready" means
  post-cutover;
- some **read identity/instance fields** out of the file's contents — these
  are the ones that must move to reading the merged overlay/rendered config
  instead;
- none should be assumed identical in shape to the two the v8 doc names;
  each is a real read of real production code and needs its own before/
  after pair, not a blanket sed.

### Proposed contract

1. Every site above that reads `ciu.env` for **facts** (not merely checking
   its existence) switches to reading the same facts from the merged
   overlay / rendered instance config — the same source CIU-60 already
   populates.
2. `ciu env generate` keeps **writing** `ciu.env` — unchanged key set, so a
   consumer's login shell or cockpit alias that still does
   `source ciu.env` keeps working byte-for-byte. Only the READ side inside
   ciu itself moves; this is a write-only legacy export from here on.
3. `ciu env print` (shipped, CIU-60) is documented as the forward path;
   `ciu.env`-sourcing consumers get one release of a WARN (not a refusal)
   nudging them toward `eval "$(ciu env print)"`, matching this codebase's
   existing one-release-WARN-then-refuse precedent (e.g. the
   `ciu.global.worktree.toml.j2` rename in the v8 migration shape).
4. A test proves the cutover, not just the intent: delete or corrupt
   `ciu.env` after a normal `ciu env generate`, then exercise every verb
   whose 12 call sites above read facts from it — none may change behavior
   or fail. Only the overlay/rendered config is load-bearing afterward.

### Why this is breaking, and why 7.6 anyway

Any external tooling that relies on ciu **regenerating** `ciu.env` in
response to identity changes it detects by reading `ciu.env` back (a
plausible but unconfirmed pattern — needs a grep across dstdns and any other
consumer before release) breaks silently unless it's re-pointed at the
overlay or `ciu env print`. This is exactly the kind of "shipped = merge +
release + consumer migration notes" case AGENTS.md's user-facing-docs rule
exists for: CONSUMERS.md gets a dedicated migration section, and
CHANGES.md's entry is marked BREAKING, before this can be called done.

### Acceptance

- [x] all 12 sites individually classified (existence-check vs. fact-read)
      and, for fact-reads, migrated to the overlay/rendered config — 11
      fact-reads migrated; 1 (`worktree._reap_uses_clean`) was a pure
      existence check and was RE-POINTED at the overlay's generated table
      rather than left alone, because post-cutover `ciu clean` derives its
      identity network and identity project from that table, so the old check
      would have certified a readiness that no longer holds. Per-site table
      in the report. **Plus the 13th site the gap analysis did not name and
      review round 1 found**: `bootstrap_workspace_env`'s seeding of
      `os.environ`, which fed every ambient reader in the process (S3.1c
      clause 2a). A per-site migration alone left the sibling-checkout leak
      wide open;
- [x] `ciu env generate` still writes `ciu.env`, byte-identical key set, one
      release of WARN pointing at `ciu env print` — the WARN is emitted by
      BOTH `ciu env generate` (stdout) and `ciu env` (stderr, so the verb's
      `key=value` stdout stays parseable). **Stream corrected in round 1**: a
      regeneration triggered from inside another verb's STEP 1 announces on
      stderr, because `deploy._run` is `ciu check --json`'s entry point and a
      stdout notice there preceded the JSON document (S3.1c clause 3);
- [x] the delete-`ciu.env`-after-generate test above, green, covering every
      verb touched — `tests/tests/test_ciu_identity_cutover_ciu75.py`, which
      runs the whole site sweep TWICE (deleted, and replaced by undecodable
      bytes) plus a converse case proving the overlay is what carries the
      answers. **Round 1 added the oracle that the site sweep could not
      provide**: a hostile/stale ambient identity driven through a REAL verb
      (`ciu secrets list` — full STEP 1 + `render_global_chain`, no daemon),
      asserting the RECORD reaches `deploy.network_name` and the sibling value
      does not. The site sweep drove the twelve helpers directly, which is
      exactly why it could not see the seeding hole; `tests/conftest.py`'s
      autouse ambient-identity scrubber meant no other test could either;
- [x] CONSUMERS.md migration section + CHANGES.md BREAKING entry — landed;
      **release as ciu 7.7.0 still pending** (tag/release is the merge step's,
      not this package's);
- [x] a grep across `dstdns` (and any other reachable consumer) for
      `ciu.env`-reading tooling — dstdns WAS reachable
      (`/workspaces/dstdns`, HEAD `a1098ad8`; **re-audited exhaustively in
      round 1 at `dstdns@96fcf762`**, which found THREE importers of the
      vendored stub rather than one, a sibling `config_constants.py` stub the
      first pass missed, and no key-extraction shell site at all — corrected
      inventory in CIU-82 and in `docs/CONSUMERS.md` §11b). The risk is
      **confirmed, not ruled out**: all shapes still work this release, and
      all are named in §11b. The load-bearing one is
      `dstdns/scripts/ciu/workspace_env.py`, a vendored stub that PARSES
      `ciu.env` into a dict for `scripts/config_helper.py` inside the
      test-runner container — a second implementation of a read CIU has now
      moved. **Follow-up owed in dstdns's own backlog** (out of this
      package's worktree scope): re-point that stub at the overlay's
      `[ciu.instance.generated]` table before `ciu.env` stops being written.
      See CIU-82 below for the ciu-side tracking of that notification.

**SPEC ownership:** RESOLVED — `docs/SPEC.md` **S3.1c** ("Identity-source
precedence", CIU-75) is the new normative section. S2.7 still covers
derivation and S3.1b the write side; S3.1c owns which record CIU READS, the
reader's three outcomes, the readiness signal, and the child/candidate
environment rule.

---

## CIU-82 — notify dstdns: its vendored `ciu.env` parser must move to the overlay before `ciu.env` stops being written

**Filed by:** ciu-P42 (CIU-75 implementation), 2026-08-31. (Numbered 82, not 81:
CIU-81 was already taken by ciu-P38's scaffold.py `StrictUndefined` filing —
the real-ID-collision hazard this backlog has hit before.)

CIU-75's consumer sweep found `dstdns/scripts/ciu/workspace_env.py` — a
vendored stub reimplementing `load_workspace_env`/`ensure_workspace_env` by
PARSING `ciu.env`. It is reachable as `ciu.workspace_env` only inside the
test-runner container, which puts `scripts/` on `PYTHONPATH`
(`tools/test-runner/Dockerfile:168`, `tools/test-runner/ciu.compose.yml.j2:36`)
and has no real `ciu` wheel; in the devcontainer the installed package shadows
it entirely. `scripts/ciu/` has no `__init__.py` — it is a PEP 420 namespace
package, which is why that shadowing works at all.

**Re-audited 2026-08-31 at `dstdns@96fcf762` (ciu-P42 review round 1). Three
importers, not one, plus a sibling stub the first audit missed:**

- `scripts/config_helper.py:30` —
  `from ciu.workspace_env import load_workspace_env, ensure_workspace_env, WorkspaceEnvError`;
  calls at `:140-142`, then reads `DOCKER_NETWORK_INTERNAL` at `:145`. Its
  error text at `:148-149` names `ciu.env`.
- `scripts/url_builder.py:18` — the same three symbols; `load_workspace_env`
  at `:74`, `ensure_workspace_env(["REPO_ROOT"])` at `:75`. NOT named in the
  first audit.
- `tests/smoke/test-deployment-validation.py:144-148` — a `sys.path` hack that
  inserts `scripts` and then imports bare `workspace_env`, which lives one
  directory deeper. `scripts/workspace_env.py` does not exist, so this probe
  has only ever raised `ModuleNotFoundError` into a swallowed
  `"Failed to read ciu.env: {stderr}"` at `:151-153`. Pre-existing, not caused
  by CIU-75, but it is in the code that must be re-pointed.
- `scripts/ciu/config_constants.py` — the sibling stub both live importers
  also depend on (`url_builder.py:17`, `config_helper.py:31`, for
  `GLOBAL_CONFIG_RENDERED`); its own docstring says it mirrors ciu's. Any
  migration touches this package too. Two adjacent defects the same sweep
  found: `scripts/render_template.py:20` imports `STACK_CONFIG_ACTIVE`, which
  exists in NEITHER the stub nor real ciu (so that module is unconditionally
  unimportable, and four `infra/*/start.sh` scripts invoke it), and
  `tools/admin-debug/render_ddcli_config.py:44` hardcodes
  `GLOBAL_CONFIG_RENDERED = "ciu.global.toml"` rather than importing it.

**Shell — NINE `source` statements across EIGHT files** (count corrected in
review round 2; the earlier "six places" was wrong). Re-verified line by line
at `dstdns@e1712adc`:

| file:line | note |
|---|---|
| `scripts/ciu-env.sh:66` | the canonical loader; asserts `REPO_ROOT`/`PHYSICAL_REPO_ROOT` at `:68`; sourced in turn by `scripts/devcontainer-exec.sh:28` and `scripts/admin-debug-exec.sh:26` |
| **`scripts/devcontainer-exec.sh:96`** | **the migration-relevant one — see below** |
| `env-workspace-setup-generate.sh:256` | generate-then-source |
| `.devcontainer/finalize.post.d/10-dstdns-ciu.sh:29` | post-create |
| `.devcontainer/finalize.post.d/10-dstdns-ciu.sh:68` | the same file again, inside the `~/.bashrc` block it writes — the ambient source for every interactive shell |
| `.vscode/run-ciu-render.sh:12` · `run-ciu-render-all.sh:13` · `run-deploy.sh:16` · `copilot-cmd.sh:53` | editor task wrappers |

**`scripts/devcontainer-exec.sh:83-104` (`get_network_name`, called at `:148`
and `:183`) is the site to migrate first**, and it was missing from this
entry's first version. It sources `ciu.env` *specifically to fetch*
`DOCKER_NETWORK_INTERNAL` and hard-fails when the file is absent
("ciu.env not found - run env-workspace-setup-generate.sh") — live code
consuming one identity fact, i.e. exactly the shape CIU-75 moved, whose
whole-file `source` is incidental. It escaped the first audit because the
source target is the VARIABLE `"$env_file"`, not the literal `ciu.env`: a
lesson for the next sweep of this kind, since a grep for the filename beside
`source` finds eight of the nine and misses the one that matters most.

There is NO `grep`/`sed`/`awk`/`cut` extraction from `ciu.env` anywhere in
dstdns — every site above is a whole-file `source`, which keeps working. The
one grep-the-file recipe is in a HANDOFF DOC
(`nyxloom-trove/handoffs/dstdns-P147-vertical-corpus-e2e.md:473`) and is
already wrong: it greps `CIU_INSTANCE_ID`, a key `ciu.env` has never had.
Note `scripts/ciu-env.sh:48-50` documents "ciu.env wins over anything already
in the environment" — post-CIU-75 that precedence AGREES with ciu's own
(S3.1c clause 2a), where before it could silently disagree.

**Not affected, and worth stating so nobody migrates it needlessly:** dstdns's
templates consume all six identity keys as `$VAR`
(`ciu.global.defaults.toml.j2:51,52,74,75,76,134,135,136,431,438…`, plus a
dozen `${PHYSICAL_REPO_ROOT:?…}` compose guards). Those resolve from the
process environment ciu itself now seeds from the overlay, so they are
strictly MORE correct after 7.7.0 — a stale sibling value can no longer reach
them.

This is not ciu's code to change, and the estate rule is that a finding about
a consumer is filed in the CONSUMER's backlog. This entry exists only so the
notification is not lost between repos.

- [ ] file the equivalent item in dstdns's backlog (re-point the stub at
      `ciu.global.worktree.toml.j2`'s `[ciu.instance.generated]` table, which
      is already present in every checkout and needs no `ciu` import — the
      block-scanning `read_ciu_identity` helper published in
      `ciu/docs/CONSUMERS.md` §11b is copy-pasteable), naming ALL THREE
      importers and the `config_constants.py` dependency;
- [ ] re-point `scripts/devcontainer-exec.sh:83-104` — the one shell site that
      reads a specific identity fact rather than sourcing for convenience;
- [ ] fix `tests/smoke/test-deployment-validation.py`'s import path while
      re-pointing it — it has never worked, and its failure is swallowed;
- [ ] the lower-risk shapes (the `source ciu.env` sites, the handoff recipe,
      the `cat ciu.env` CI artifact in `.github/workflows/ciu-env-cicd-test.yml`)
      can follow;
- [ ] only after all consumers are off it may a later ciu release stop
      WRITING `ciu.env` (S3.1c clause 2 keeps the write until then).

---

## CIU-83 — ciu-P43's four items are in SPEC/CONSUMERS but in no `CHANGES.md` entry, so 7.7.0's release notes omit a BREAKING change

**FIXED — controller, 2026-08-31, before tagging 7.7.0.** `ciu/CHANGES.md`'s
`## [7.7.0]` section now carries entries for all four ciu-P43 items, matching
the depth already present for CIU-75: the opening blockquote and the
Adoption/Migration Notes section both now name CIU-79 as the release's second
breaking change (with the CONSUMERS #18 migration pointer); `### Changed`
carries CIU-79's full entry; `### Added` carries CIU-80's; a new `### Fixed`
section carries CIU-81's and CIU-77's; `### Documentation` and `### Testing`
each gained supplementary bullets for all four. Content drawn from ciu-P43's
merge commit (`815c50d6`, quoted below) and each item's own backlog row —
not written from memory. Checked against the checkpoint's full merge list
(ciu-P42, ciu-P43, run-gate-P02, run-gate-P03), per this entry's own
prescription.

**Filed by:** ciu-P42, 2026-08-31, found while rebasing onto ciu-P43
(`815c50d6`) — not a defect in this package, and not fixed here.

`git show 815c50d6 --stat` does not list `ciu/CHANGES.md`: CIU-77 (vendored
judge `assay-2.3.0` → `3.2.0`), CIU-79, CIU-80 and CIU-81 landed with SPEC,
CONSUMERS, CONFIG and report updates but no changelog entry at all. Nothing is
undocumented in the normative sense — the SPEC and CONSUMERS halves are there —
but `## [7.7.0]` is the section all five of this checkpoint's items ship in,
and it currently describes CIU-75 only (plus one CIU-75 × CIU-80 interaction
bullet this package added, which is the sole changelog mention CIU-80 has).

Why this is worth an entry rather than a silent fix by the next package:

- **CIU-79 is BREAKING** by ciu-P43's own merge message — a `[<root>.dev].build`
  profile whose Dockerfile sits in the stack dir now fails until `dockerfile`
  is repointed repo-root-relative. A reader of 7.7.0's notes, which open by
  declaring the release's one deliberate breaking change (CIU-75), would not
  learn about it. Two breaking changes, one announced.
- **CIU-77 changed the gate's judge**, which is exactly the kind of fact a
  consumer pinning ciu's own toolchain reads release notes for.
- The estate rule is that user-facing docs land WITH the change; a release
  section assembled at tag time from memory is the failure mode that rule
  exists to prevent.

- [x] add `[7.7.0]` entries for CIU-77, CIU-79 (marked BREAKING, with the
      migration CONSUMERS #18 already carries), CIU-80 and CIU-81, before
      7.7.0 is tagged;
- [x] whoever tags 7.7.0: check the section against the merge list for the
      whole checkpoint, not against one package's report.

---

## CIU-84 — FIXED (ciu-P44) — `ciu check --json` still writes `[INFO]` to stdout ahead of the document (S13.4a)

**Filed by:** ciu-P42 review round 2, 2026-08-31. **Pre-existing — NOT caused
by CIU-75**, and deliberately not fixed there: CIU-75's own contribution to
this class (the deprecation notice on the bootstrap-regeneration path) was
fixed in review round 1, and widening the fix to unrelated emitters would have
been scope creep in a release already carrying a breaking change.

S13.4a and `_emit_check_report`'s own docstring say the JSON document is "the
only thing this action writes". `action_check` honors that for its own prose
(`if not json_output` guards at `deploy.py:2924,2928,3122`), but `_run`
reaches it through code that does not: `deploy.py:4322`'s
`info(f"Active service profile(s): …")` prints unconditionally, on stdout,
before dispatch. So `ciu check --json | jq` sees at least one `[INFO]` line
first.

The same hazard CIU-75 hit at STEP 1 (a stdout notice ahead of the document),
one layer up, and the same fix shape: route pre-dispatch diagnostics to stderr
when `--json` is set, or gate them. Worth a sweep of every `info()`/`warn()`
reachable from `_run` before `action_check`, not a one-line patch, since the
next emitter added would silently reintroduce it.

- [ ] find every stdout write reachable on the `--json` path before the
      document is emitted (`info`, `warn`, `_log_info`, `_log_warn`, and the
      engine's `check_runtime_dependencies` banner);
- [ ] route or gate them, and add a test asserting `ciu check --json`'s stdout
      parses as ONE JSON document — the only assertion that keeps this closed.

---

## CIU-85 — FIXED (ciu-P44) — `_clean_in`'s child environment skips the identity strip its two siblings perform, and `PUBLIC_FQDN` is missing from `_CIU_IDENTITY_ENV_KEYS`

**Filed by:** ciu-P42 review round 2, 2026-08-31 (reviewer-reported,
independently confirmed). Neutralized in practice today; filed because the
neutralization is incidental, not designed.

CIU has three builders of "an environment representing ANOTHER checkout"
(S3.1c clause 7). Two strip the caller's identity first —
`_sanitized_target_env` (`worktree.py:2962`) and `_resolve_budget_candidates`
(`:4406`) both build `{k: v for k, v in os.environ.items() if k not in
_CIU_IDENTITY_ENV_KEYS}`. The third, `_clean_in` (`worktree.py:1267`), does
`env = dict(os.environ); env.update(identity)` — no strip.

Why it is harmless *today*: `_clean_in` refuses outright when the target's
table carries no identity (`:1259`), so `identity` always overwrites all six
keys it defines, and since CIU-75 STEP 1 has already override-seeded them
anyway. But `_CIU_IDENTITY_ENV_KEYS` also carries `CIU_SERVICES_PROFILE`,
which is NOT an overlay fact and therefore not in `identity` — so the caller's
profile selection *does* leak into the child `ciu clean`, where its two
siblings would have stripped it.

Two related asymmetries in the same tuple:

- **`PUBLIC_FQDN` is absent from `_CIU_IDENTITY_ENV_KEYS`** even though it is
  one of the six identity facts (it joined the identity tuple in CIU-47).
  Currently masked because `identity_env_from_facts` carries an empty
  `public_fqdn` through as `""`, so the target's value — empty or not — still
  overwrites the caller's. Masked, not absent.
- The tuple is hand-maintained beside `GENERATED_FACT_ENV_KEYS`, which is the
  same two-lists-that-must-agree shape CIU-75 removed elsewhere by deriving
  one from the other (`LEGACY_IDENTITY_ENV_KEYS`).

- [ ] give `_clean_in` the same strip its siblings use;
- [ ] derive the identity half of `_CIU_IDENTITY_ENV_KEYS` from
      `GENERATED_FACT_ENV_KEYS` (adding `PUBLIC_FQDN` by construction) and keep
      only the non-fact members (`CIU_SERVICES_PROFILE`) listed by hand;
- [ ] one test per builder asserting a caller-set `CIU_SERVICES_PROFILE` and
      `PUBLIC_FQDN` never reach the child — the assertion that would have
      caught this.

---


## CIU-87 — FIXED (ciu-P48) — integration test suite leaks a Docker network + devcontainer network-membership per real run

**Filed by:** dstdns, 2026-09-01, during a tooling-adoption/hygiene pass (see
`dstdns/docs/plan-tooling-adoption-and-hygiene-2026-09-01.md` §4). Found while
diagnosing why dstdns package P152 was blocked all of the prior session on
host Docker network address-pool exhaustion. Source-confirmed via a fork
investigation before filing (not assumed from the live evidence alone).

### Observed mechanism and reproduction

21 networks named `test-repo-<6hex>-network` had accumulated on the shared
devcontainer host, all created within a ~45-minute window on 2026-08-31
(`02:16`–`03:01`). `docker network inspect` on every one of them showed
exactly one attached container: `dstdns-devcontainer-vb` — the devcontainer
itself, not any ciu-managed workload container. `docker network ls` showed 33
total networks at the time, which is what exhausted the address pool P152's
Mode-B bring-up needs.

Root cause: `ciu/tests/tests/test_ciu_test_repo.py` and 7 sibling test files
use a literal `test-repo` fixture-repo name (`TEST_REPO = REPO_ROOT /
"test-repo"`, `workspace_env.py`-adjacent test fixtures) or `tmp_path /
"test-repo"` per-test roots, and drive REAL (non-mocked-Docker) `ciu env
generate`/`ciu up` invocations against them as part of exercising ciu's own
provisioning code paths. Network naming is
`instance_id = sha256(physical_root)[:6]` (`workspace_env.py:758`) —
deterministic per path, so 21 distinct hashes correspond to 21 distinct
`tmp_path` invocations across one test-suite run.

Every real `ciu env generate` under `ENV_TYPE=devcontainer` calls
`_connect_devcontainer_to_network()` (`workspace_env.py:850-895`, invoked
from `workspace_env.py:1006`) — a deliberate S1.9 feature so the devcontainer
can resolve a freshly-provisioned stack's container names by DNS. Nothing
gates this on "real work" vs. "test suite exercising this code for real";
running the suite from inside a devcontainer triggers the identical
production side effect the feature exists for in production use.

No teardown exists for this in the test suite. Grepping every `conftest.py`
under `ciu/` found zero network-cleanup fixtures. The only
disconnect/remove code lives in product paths: `deploy.py:3621` (part of
`ciu clean`'s own teardown) and `worktree.py:2680`, whose own operator-hint
string reads `"docker network rm {network}  # only if no container is still
joined"` — i.e. `ciu clean` deliberately REFUSES to remove a network while a
container (here, the never-disconnected devcontainer) remains joined. Since
these tests never call `ciu clean`/`ciu worktree reap` afterward, and
pytest's `tmp_path` teardown only deletes the temporary directory (not
Docker state), both the network and the devcontainer's membership in it leak
permanently — and even a LATER manual `ciu clean` invocation against the
now-vanished `tmp_path` can't reach them, because the safety guard blocks
removal while still joined and nothing else ever disconnects it.

Cleanup for the 21 already-leaked networks was safe and has been applied at
dstdns (not a fix, a local no-op-from-the-workload's-perspective cleanup):
`docker network disconnect -f <net> dstdns-devcontainer-vb && docker network
rm <net>` for each — all 21 had zero ciu-managed workload containers
attached, only the devcontainer itself.

### Why ciu owns it

The leak is entirely inside ciu's own test suite and its own product
teardown logic (`_connect_devcontainer_to_network`, `ciu clean`'s
still-joined refusal) — a consumer repo has no visibility into, or ability
to fix, what ciu's tests do to the host Docker daemon they run against. Any
consumer whose devcontainer ever runs ciu's real (non-mocked) test suite —
directly, or via a `test-runner`/CI container sharing the same Docker
socket — accumulates one leaked network per invocation, monotonically, with
no operator-visible signal until something else (like P152's fresh Mode-B
bring-up) hits the exhausted address pool.

### Proposed contract

Either of two independent fixes closes this (a combination is stronger):

1. **Test-suite teardown.** A `conftest.py`-level fixture (session- or
   module-scoped, matching how `test-repo`/`tmp_path` fixtures are already
   scoped) that disconnects the devcontainer from and removes every network
   created during that test run — mirroring what `ciu clean`/`ciu worktree
   reap` do for a real workspace, but driven by the test's own knowledge of
   which `instance_id`/network it just created rather than requiring a live
   workspace to reap.
2. **`ENV_TYPE` test-mode gate.** `_connect_devcontainer_to_network()` skips
   the real `docker network connect` side effect when the test suite marks
   itself as exercising this code path for verification rather than for a
   real provisioning run — analogous to how other parts of ciu already
   distinguish mocked-Docker unit coverage from real-Docker integration
   coverage.

### Behavioral oracles

- Run the real (non-mocked) suite twice in a row inside one devcontainer;
  `docker network ls | grep -c '^test-repo-'` must return to its pre-run
  count after each run, not accumulate.
- `docker network inspect` on any network the suite creates must show the
  devcontainer disconnected (zero attached containers, or the network
  itself absent) once the suite process exits, success or failure.
- Controlled wrong implementation: reverting the teardown fixture (or
  removing the `ENV_TYPE` gate) must make the first oracle fail again within
  one run.

**SPEC ownership:** S1.9 (devcontainer network join) and S16 (worktree
lifecycle/reap) — this is the test-suite-side gap in the discipline S16.10
(`ciu worktree reap`) already establishes for real workspaces.

### Resolution (ciu-P48, 2026-09-02) — both fixes built, measured on the real shared daemon

**What shipped.** Both proposed fixes, as recommended, plus corrections to
this entry's own accounting (below).

1. **`CIU_TEST_SUITE=1`** (`workspace_env._test_suite_gate_active()`), checked
   in `_ensure_network_exists()` and `_connect_devcontainer_to_network()`,
   suppresses the daemon side effect. Deliberately a NEW signal, not a
   relaxation of the existing `ENV_TYPE` check: that check is legitimate S1.9
   behavior and is what makes the feature work in real devcontainer use, so it
   is untouched and is still evaluated FIRST. The gate is matched against the
   exact string `"1"`; a stray ambient value cannot disarm a real network
   join. It is set only by `tests/conftest.py` — at module import (so
   collection-time code and any `ciu` subprocess a test spawns inherit it) and
   re-asserted per test through `monkeypatch` (so a test that changes it is
   restored, failures included). Neither the empty-`DOCKER_NETWORK_INTERNAL`
   refusal nor any other identity contract is suppressed: the gate stops the
   side effect, never the validation.
2. **A surgical teardown fixture** (`_track_real_docker_networks`, autouse,
   yield-form so it runs on failure too). It wraps the two product functions
   and registers a side effect ONLY when that call is what caused it, probing
   the daemon before and after: a network must have come into EXISTENCE across
   the call, and the cockpit's MEMBERSHIP must have appeared across it. It
   then releases exactly those — `docker network disconnect -f` first, then
   `docker network rm`, the order `deploy.py`/`worktree.py` already use and
   the one the daemon requires. Explicitly NOT a `docker network ls --filter
   name=…` sweep: this devcontainer is a shared host and a network the test
   did not create is someone else's live work. Networks merely JOINED are
   disconnected but never removed. The probing costs nothing while the gate of
   (1) is active, since the product then cannot reach the daemon at all.

   The membership half was NOT observation-gated in the first cut and was
   caught by this package's adversarial review (B1): it recorded every name
   the product was ASKED to connect, so a boundary test that fully mocked
   `subprocess.run` and merely NAMED a network still had teardown issue a real
   `docker network disconnect -f` against the live daemon — the reviewer
   demonstrated it forcibly detaching the cockpit from a network created
   outside the test. Fixed by giving `joined` the same before/after discipline
   `created` always had, and pinned by three tests including an end-to-end one
   driving the real fixture through a mocked seam.

Nine boundary tests whose actual subject IS the gated code opt out through a
named `real_network_side_effects` fixture, which lifts (1) for that test and
leaves (2) armed — the opt-out this entry's proposed contract asked for.

**On prior art.** `CIU_TEST_SUITE` is the THIRD member of an existing house
pattern, not a new invention: `CIU_SKIP_DOOD_PREFLIGHT` (`engine.py`, S1.5)
is documented in-source as "for tests", uses the same exact `== "1"` match,
and is already listed in `docs/SPEC.md` alongside `CIU_ADOPT_LEGACY_PROJECT`
and `CIU_SSH_INSECURE_TOFU`. S2.8a cross-references that family. A hookable
seam also already existed — `tests/tests/test_spec_contracts.py`'s file-level
autouse fixture no-opping `ensure_workspace_network` — but it is in-process
only, so it would not have covered the `ciu`-subprocess paths this gate does;
the env-var mechanism is still the right choice, just not for the "no
precedent existed" reason ciu-P48 originally gave.

**Corrections to this entry's own reproduction.** Instrumenting the real
functions and running the whole suite (`PYTEST_CURRENT_TEST` attribution) gave
the complete accounting, which differs from what was filed. *(Caveat on that
trace: it was collected before the exhausted-pool condition below was
discovered, so some of its `CREATE` lines record attempts that the daemon
refused. Its ATTRIBUTION — which test made which call — is unaffected by
that, and the two-file conclusion was independently reproduced three times by
this package's adversarial reviewer via direct instrumentation on a healthy
pool. The COUNTS in that trace should not be read as leak counts; the table
below is the measured record.)*

- The leak comes from **two test files, not eight**:
  `tests/tests/test_ciu_test_repo.py` and
  `tests/tests/test_ciu_identity_cutover_ciu75.py`. The "7 sibling files"
  matching the `test-repo` fixture-name pattern mostly mock
  `ensure_workspace_network` and never reach the daemon; the second leaking
  prefix (`repo-*`) is `test_ciu_identity_cutover_ciu75.py`'s `tmp_path /
  "repo"` roots, **not** `test_ciu_worktree.py`/`test_ciu_worktree_lease.py`,
  which construct `repo-…-network` name STRINGS but create no networks.
- The network name's prefix is just `physical_root.name.lower()`, so prefix
  matching (`^test-repo-`, `^repo-`) is an unreliable way to find these. The
  fix and its oracle are name-agnostic for that reason.
- The suite also creates and correctly REMOVES several networks per run — the
  ones where the cockpit never got joined. Only the joined ones leak, which is
  precisely the mechanism this entry identified.

**Behavioral oracles — actual numbers, real shared daemon, 2026-09-02.**
All measured by full `docker network ls` NAME-SET diffs, not counts alone,
because other agents work on this host concurrently. Every row below was
re-measured in the review-fix pass, after a `docker network create`/`rm` probe
confirmed the pool could still produce the effect.

| Configuration | before → after | networks leaked |
|---|---|---|
| Both fixes OFF (control) | 18 → 22 | **+4** (`repo-48473e`, `repo-e3e94f`, `test-repo-1c9480`, `test-repo-adb5a9`) |
| Gate OFF, teardown fixture ON (control) | 18 → 18 | 0 — the fixture really disconnected and removed all 4 |
| Both fixes ON, run 1 | 18 → 18 | 0, identical name set |
| Both fixes ON, run 2 (immediately after) | 18 → 18 | 0, identical name set |

`^test-repo-`/`^repo-` count **0 → 0 → 0** across both fixed runs.
Second oracle (`docker network inspect` shows the cockpit disconnected, or the
network absent, once the suite exits): satisfied — under both fixes the suite
creates no network at all, and the gate-OFF control demonstrates the
disconnect-then-remove path working for real on the daemon.

> **The `+4` figure was first reported as `+6`, and that was wrong.** The
> original control run's before/after window overlapped a concurrent
> co-tenant's own ciu suite run on this shared host, and two of that run's
> networks — which share the same `repo-*` naming — were counted as this
> suite's. A name-set diff does not protect against that when the co-tenant's
> names come from the same generator. `+4` (2 `repo-*` + 2 `test-repo-*`) was
> reproduced independently by this package's adversarial reviewer and again by
> the implementer in the review-fix pass, and is what the instrumented
> attribution predicts (4 creates, 2 of them joined, 2 correctly reaped by the
> test's own `ciu clean`). **Measuring a leak rate on a shared daemon needs a
> quiet window, not just a diff.**

**Controlled wrong implementation.** Pinned executably, not asserted in prose:
`tests/tests/test_ciu87_network_side_effect_gate.py` (28 tests, each naming in
its docstring the wrong implementation it fails against). Measured, not
predicted:

| Mutation | Tests that fail | Host effect |
|---|---|---|
| Gate disarmed (conftest raises `"0"` instead of `"1"`) | 4 — `test_the_suite_declares_the_gate_for_every_test`, `test_gate_suppresses_network_create_and_cockpit_attach`, `test_gate_reaches_a_spawned_ciu_subprocess`, `test_conftest_raises_the_gate_at_import_not_only_per_test` | none — the fixture catches it (row 2) |
| Import-time assignment deleted, autouse fixture kept | 1 — `test_conftest_raises_the_gate_at_import_not_only_per_test`, and only that one | none |
| Gate disarmed AND teardown fixture disarmed (`autouse=False`) | a 5th — `test_the_teardown_net_is_armed_for_every_test` | **+4 networks — row 1** |
| `joined` registered unconditionally (the B1 defect) | 3 — `test_tracker_registers_a_join_only_when_a_membership_really_appeared`, `test_tracker_ignores_a_membership_that_predates_the_call`, `test_a_mocked_seam_join_leaves_the_teardown_ledger_empty` | a real `disconnect -f` against a network no test created |

**Host cleanup applied as part of this work.** The pool was found **fully
exhausted** — `docker network create` failed with *"all predefined address
pools have been fully subnetted"*, the exact P152-class blocker this entry was
filed from, and it silently invalidated a first measurement attempt (nothing
could leak because nothing could be created). 17 leaked networks (12
`repo-*`, 5 `test-repo-*`), each verified to hold **zero** ciu-managed
workload containers — only `dstdns-devcontainer-vb` itself — were disconnected
and removed, the same no-op-from-any-workload's-perspective cleanup dstdns
applied at filing time. That restored the pool and made the oracle measurable.

A further 6 networks — 4 from the both-fixes-OFF control row and 2
(`repo-4176ba`, `repo-d060db`) left behind by an earlier control run — were
released the same way in the review-fix pass. The latter pair had been
reported, wrongly, as "another session's concurrent leak, left untouched";
their creation timestamps are 0.5 s apart, the signature of
`test_ciu_identity_cutover_ciu75.py`'s own network pair, and both held only
`dstdns-devcontainer-vb`. They were this package's own residue, and the claim
that they were a co-tenant's has been withdrawn. `^(test-)?repo-` on this host
is now **0**.

## CIU-97 — `docs/CONFIG.md`'s own `known_host` "format" prose contradicts its own worked examples (and the source), and caused a downstream consumer doc defect

**Filed by:** dstdns, 2026-09-08, during dstdns-P171's adversarial code review
(`dstdns/nyxloom-trove/decisions.md` D-395 finding 1). The review verified the
mechanism against ciu 7.11.0's installed source before filing here, per the
estate's "verify against source, not paraphrase" discipline — this is exactly
the doc that broke that discipline in the first place.

### Observed mechanism and reproduction

`docs/CONFIG.md` §S14.3 ("Host Inventory File") is internally inconsistent
about what the `known_host` host-table key contains:

- Three worked examples in the same file (lines 1319, 1348, 1452 as of this
  filing) all correctly show `known_host = "ssh-ed25519 AAAA…"` — key
  material ONLY, no hostname.
- Immediately after the second of those examples, the prose at lines
  1374-1377 says:

  > **`known_host` format.** For the default port (22) use the bare hostname
  > form (`hostname ssh-ed25519 AAAA…`). For non-default ports use the
  > bracketed form: `[hostname]:port ssh-ed25519 AAAA…`. CIU constructs the
  > temp known-hosts file accordingly so OpenSSH's strict host-key check
  > passes.

  This directly contradicts the three examples immediately around it: it
  describes `known_host` itself as containing a hostname token (bare or
  bracketed depending on port), when the actual value ciu wants in that key
  is key material only.

**Source ground truth** (`src/ciu/transport_ssh.py`, `_known_hosts_file`):

```python
host_token = ssh_host if ssh_port == 22 else f"[{ssh_host}]:{ssh_port}"
line = f"{host_token} {known_host}\n"
```

`host_token` — the hostname/port token described in the "format" paragraph
above — is built by ciu itself from `ssh_host`/`ssh_port` and is NEVER
supplied by the operator. `known_host` is only ever the second half of the
line: the SSH key type + base64 data. The "format" paragraph conflates the
two, describing `host_token`'s construction as if it were `known_host`'s own
"format".

**Downstream consequence (why this is more than a doc nit):** dstdns's
`docs/DEPLOYMENT-GUIDE.md` worked example was authored by generalizing from
this exact paragraph rather than the source, and its `known_host` value
embedded the hostname a second time —
`known_host = "core1.example.internal ssh-ed25519 AAAA...redacted-placeholder..."`.
Had that value been used as-is, the resulting known_hosts line would be
`{host_token} {hostname} ssh-ed25519 ...` — three space-separated fields
instead of two — which is not a valid `known_hosts(5)` entry and fails
`StrictHostKeyChecking=yes` for every SSH-based ciu verb (`ciu ssh`,
`ciu up --host`, `ciu render --host`, `ciu down --host`, `ciu health --host`).
This was caught by an adversarial code review before it reached a real
deployment, not by ciu's own docs.

### Why ciu owns it

The worked examples are already correct; the prose contradicting them is
ciu's own documentation defect, not a consumer misreading. A consumer who
reads only the "format" paragraph (plausible — it is the one paragraph
explicitly titled with the key's name) reproduces the defect exactly as
dstdns did.

### Proposed fix

Rewrite the "`known_host` format" paragraph to state the mechanism the way
`transport_ssh.py` actually implements it, e.g.:

> **What ciu writes to the temp known_hosts file.** ciu builds the line as
> `{host_token} {known_host}`. `host_token` is derived entirely by ciu from
> `ssh_host`/`ssh_port` — `ssh_host` verbatim when `ssh_port` is 22, or
> `[ssh_host]:ssh_port` otherwise — and is never something you write.
> `known_host` is always the SSH key material alone (key-type prefix +
> base64 data, e.g. `ssh-ed25519 AAAA…`), regardless of port; it never
> contains a hostname in any form.

Also worth an explicit one-line callout right after the first worked example
(line ~1319-1320) saying "this is key material only, see below" so a reader
skimming top-to-bottom hits the correct framing before the contradictory
paragraph, not after.

### Behavioral oracle for the fix

A doc-lint style check (mirroring what dstdns added at
`tests/config/test_p171_locks.py::TestOE1RemoteHostDocAgreement::test_known_host_values_are_key_material_only`)
that parses every `known_host = "..."` value out of `docs/CONFIG.md`'s fenced
TOML examples and asserts each splits into exactly two space-separated
fields, with the first matching a known SSH key-type prefix
(`ssh-ed25519`, `ssh-rsa`, `ecdsa-sha2-*`, etc.) — a value shaped like
`<hostname> <key>` would fail it. Consumers can copy the same pattern for
their own generalized docs.

**Severity:** Medium — a docs-only defect, but one that reproducibly
produces an invalid, silently-broken deploy config for any consumer who
authors from prose rather than source, with a fail-closed (not silent)
failure mode (`StrictHostKeyChecking` refuses the connection) — annoying but
not a security hole in itself.

## CIU-98 — a plain `ciu worktree add` worktree's generated identity never syncs with the shared-infra container `run-gate` actually uses, silently defeating GUIDE.md's own lock-naming recipe

**Filed by:** dstdns, 2026-09-08, during dstdns-P176's checkpoint-resume
session, while following `nyxloom-trove/GUIDE.md`'s own documented
gate-concurrency recipe verbatim before running `run-gate gate`. Verified
against ciu 7.11.0's installed source and live Docker state, not paraphrased.

### Observed mechanism and reproduction

A dstdns worktree created via the plain, universally-documented recipe
(`ciu worktree add NAME --base main` — no `--shared-infra-ref-services`, no
`ciu worktree up`; the handoff declares `stack: none`, i.e. it is never
separately deployed) gets its own independent generated identity at creation
time. `.worktrees/p176-ui-design-system-primitives/ciu.instance.generated.toml`
holds `repo_name = "p176-ui-design-system-primitives"`,
`instance_id = "6b0a6e"`, `network = "p176-ui-design-system-primitives-6b0a6e-network"`
(mirrored in the legacy `ciu.env` export). No Docker resource with that
identity has ever existed for this worktree (`docker ps -a --filter
name=6b0a6e` / `name=p176` both empty throughout the session).

`run-gate <lane> --worktree <that path>` for `environment = "test-runner"`
lanes, however, correctly and consistently resolves to the PRIMARY
checkout's own shared, persistent container — `docker exec ... dstdns-98535c-test-runner
...` — and its own verbose log line names the source: `container
dstdns-98535c-test-runner (ciu.global.toml deploy.project_name+environment_tag
(repo: /workspaces/dstdns/ciu.global.toml))`. run-gate derives container
identity from the PRIMARY checkout's `ciu.global.toml`, never from the target
worktree's own generated facts. This dual path is deliberate, not a fluke:
two sibling worktrees active in the same session (`p172-...`,
`p175-...`) DO carry their own dedicated `<identity>-test-runner` containers
(a genuine Mode-B bring-up per GUIDE.md §3.4b), confirming that a worktree
either gets its own stack explicitly, or — the overwhelmingly common case,
since most dstdns packages ship `stack: none` — falls back to the primary's
shared one with NO identity reconciliation in between.

`ciu env print` (`read_generated_facts`, CIU-75's now-canonical overlay-TOML
read) has no way to reflect this: it reports whatever identity was assigned
at `ciu worktree add`/`ciu env generate` time, with no liveness check against
which container a consumer like run-gate will actually use.

### Why ciu owns it

`nyxloom-trove/GUIDE.md`'s consumer-side flock lock-naming recipe is built
explicitly on a guarantee only ciu can provide:

> "This also makes sharing correct automatically: if a worktree ever
> attaches to another instance's test-runner (ciu's
> `--shared-infra-ref-services`, §3.4b) rather than getting its own, it
> naturally resolves the SAME `REPO_NAME-INSTANCE_ID` pair and therefore the
> SAME lock — real mutual exclusion when containers are genuinely shared."

That guarantee does not hold for a worktree that was simply never given its
own stack via an explicit attach step — the default dstdns case. Following
the documented recipe verbatim (`eval "$(ciu env print)"; flock
"/tmp/${REPO_NAME}-${INSTANCE_ID}-testrunner.lock" run-gate gate --worktree
"$(pwd)"`) from inside such a worktree silently produces a lock keyed to an
identity with zero live holders/waiters: **no actual mutual exclusion at
all** against a concurrent gate run (from a different worktree, or main)
that also falls back to the same shared `dstdns-98535c-test-runner`
container. `flock` still "succeeds" — nothing else holds that specific,
uniquely-named lock file — so there is no error and no warning; the
protection is simply absent. This is a consumer-side recipe built on an
identity primitive only ciu defines and assigns, so ciu is the only party
that can close the gap (a consumer cannot derive "is my generated identity
live" from anything it owns itself).

### Proposed fix

Not mutually exclusive:

1. `ciu env print` (or a new flag on it) reports the PRIMARY checkout's
   identity by default for a worktree that has no live containers of its own
   for a given lane's `environment`, rather than always vending its own
   `ciu.instance.generated.toml` unconditionally.
2. A stable, scriptable way to ask "what identity will lane X's `environment`
   actually resolve to for worktree Y" — run-gate's own verbose log line
   already computes the right answer; expose the equivalent from ciu itself
   (e.g. `ciu env print --for-environment test-runner`) so consumer-side lock
   recipes key off that instead of the raw generated facts.
3. At minimum, `ciu worktree inspect` / a new `ciu env print --live` warns
   when the generated identity's declared network/expected container has no
   live Docker match, so a consumer relying on it for lock-naming is not
   silently unprotected.

### Behavioral oracle for the fix

A worktree created via the plain `ciu worktree add` recipe (no shared-infra
attach, no dedicated `ciu worktree up`), with `run-gate <lane> --worktree
<path>` verified (via its own log line) to target the primary checkout's
shared container: `ciu env print`'s reported `REPO_NAME`/`INSTANCE_ID` MUST
equal the primary checkout's own (or the fix must otherwise make the
consumer-side lock recipe correct by construction). Today it instead reports
the worktree's own independent, never-deployed identity. A fix that only
changes cosmetics (e.g. renaming a field) without closing this equality gap
does not resolve the finding.

**Workaround used for the originating gate run:** derived
`REPO_NAME=dstdns`/`INSTANCE_ID=98535c` from the PRIMARY checkout's own
`/workspaces/dstdns/ciu.env` instead of the worktree's, confirmed correct via
run-gate's own log line naming the container it actually used.

**Owning SPEC section:** S3.1c (CIU-75's identity-source precedence) is the
closest existing section; this finding is that S3.1c has no clause for "does
the generated identity correspond to anything live," which is the missing
piece a consumer-side lock recipe needs.

**Severity:** Medium — silent loss of a safety mechanism (mutual exclusion
on a shared container) rather than a functional break; the failure mode is
contention/flakiness under concurrent dispatch, not a hard error, which is
exactly why it went unnoticed until traced by hand.

## CIU-103 — `ciu up --dry-run` runs the real `post_compose` hook against the live stack; only `docker compose up` itself is skipped

**Filed by:** nyxloom, 2026-09-09, during the live nyxloom-P109/P110
Mattermost cutover (hardening + PAT enablement + public exposure). Verified
live, not paraphrased: reproduced twice in the same session, on the real
`nyxloom-prod-mattermost` stack.

### Observed mechanism and reproduction

`ciu up --dir <stack> --dry-run -y` is documented and used throughout this
effort's own recipes as a safe, read-only way to preview a rendered config
diff before committing to a real deploy (e.g. `mattermost/README.md`'s
go-public recipe step 1: "`ciu up --dry-run` first, read the diff, then real
`ciu up`"). It is not read-only. `engine.py`'s deploy pipeline skips only the
`docker compose up` invocation itself under `--dry-run` — every other
pipeline step, including the stack's `post_compose` hook
(`hooks/post_compose_provision.py` for this stack), runs for real against
whatever is already live.

Live consequence: running P110 step 1's documented `ciu up --dry-run` against
the already-merged nyxloom-P109 code (which declares a new `nyxloom-intake`
account, `intake` channel, and incoming webhook) actually created that
account, channel, and webhook on the live Mattermost instance — before the
real, non-dry-run `ciu up` in the very next command was ever issued. It was
only non-destructive here because the hook's provisioning is itself
idempotent and additive (the same real `ciu up` that followed simply found
everything already provisioned and changed nothing further) — a hook with a
non-idempotent or destructive `post_compose` step would not have this safety
net, and "everything happened to be idempotent" is not something a caller of
`--dry-run` should have to rely on.

A second-order symptom from the same cause: once a stack's config declares a
value the LIVE container doesn't have yet (here, `enable_user_access_tokens =
true` before the real `ciu up` had recreated the container with it), a
`--dry-run` that runs the real hook against the still-old live container can
itself exit non-zero (the hook correctly refuses to mint a PAT against a
server that doesn't have the feature enabled yet) — a dry-run preview
command failing with a real error code, for a reason that has nothing to do
with the render being previewed.

### Why this matters

`--dry-run` is the standard, repeatedly-recommended way (in this project's
own generated recipes, and presumably elsewhere) to inspect a change before
committing to a live deploy — the entire value proposition is "safe to run
against production first." A hook author or recipe author who trusts that
contract and writes a `post_compose` hook with a real side effect gated only
on "did compose actually come up" (rather than on the dry-run flag itself)
will silently execute that side effect during what every caller believes is
a preview.

### Proposed fix

Either (a) skip `post_compose` (and any other hook with real side effects)
under `--dry-run` the same way `docker compose up` is skipped, and print what
WOULD run instead — restoring the documented read-only contract — or (b) if
hooks must keep running under `--dry-run` for some load-bearing reason (e.g.
a hook that only computes/validates config), pass an explicit `dry_run` flag
into the hook context so hook authors can choose to no-op their own mutating
steps, and document loudly that `--dry-run` is NOT read-only for stacks with
hooks unless the hook itself opts into that contract.

### Oracles

- `ciu up --dir <stack> --dry-run -y` against a stack whose `post_compose`
  hook has an observable side effect (e.g. creates a file, calls a mocked
  external API) must produce ZERO observable side effects, matching what
  every existing `--dry-run` caller in this codebase's own documentation
  already assumes.
- A regression test: a stack fixture with a `post_compose` hook that
  increments a counter/writes a marker file; assert the marker is absent
  after `--dry-run` and present only after a real `ciu up`.

### Severity

High — this is not a hypothetical: it mutated a live, production,
soon-to-be-internet-facing service during what its own operator/recipe
believed was a safe preview step, and was caught only because the
provisioning hook in question happened to already be idempotent. A
less-idempotent hook would have caused real, unintended live-state changes
under a command whose entire purpose is previewing without changing state.

**Disposition (2026-10-04): FIXED.** `post_compose` hooks now run during dry-run only with a literal module-level `DRY_RUN_SAFE = True`; unsafe hooks are skipped before import. `ciu profiles` now renders in memory and does not persist `ciu.global.toml` (CIU-109). S9.6 and the consumer/design docs define both contracts; behavioral tests cover opted-in, skipped, and pre-hook cases.

## CIU-104 — `ciu worktree create` gives no protection or warning when a worktree's stack recreates a DIFFERENT checkout's already-running container under the same name

**Filed by:** nyxloom, 2026-09-10, during nyxloom-P111 (Mattermost
file-attachments flag). Verified live and by reading source
(`src/ciu/worktree.py`, `src/ciu/deploy.py`, `src/ciu/scaffold.py`), not
paraphrased; reproduced once, deliberately not retried against production a
second time.

### Observed mechanism and reproduction

`ciu worktree create` derives a genuinely unique `INSTANCE_ID`/network/
hostdir-base from the worktree's own physical path — this part works and is
what `docs/SPEC.md` S16's opening paragraph documents ("a second checkout
gets its own network, container prefix and volumes"). It does **not** touch
`[deploy]` (`project_name`/`environment_tag`) at all — confirmed by grep,
no writes to either key anywhere in `worktree.py`'s create/ensure path — and
`scaffold.py`'s own `ciu init` default for a **fresh** repo is the literal
string `environment_tag = "dev"` (not derived from `INSTANCE_ID` either), so
this is ciu's general convention, not something specific to a hand-edited
config.

`deploy.py::container_name()` — ciu's own documented S7.7/S7.8 naming
convention — is `f"{project}-{env_tag}-{service_name}"`, driven entirely by
those two static values. A package's compose template setting an explicit
`container_name:` from that expression (verified in
`nyxloom/mattermost/ciu.compose.yml.j2` lines 18/70:
`container_name: {{ mattermost.container_prefix }}-mattermost[-db]`) is
correct, documented use of the convention — needed by any package that wants
a stable, predictable name for a real deployment (DNS, hardcoded recipes,
ingress routing labels).

Net effect: for any repo whose `[deploy]` declares a fixed,
already-in-use `environment_tag` (a legitimate choice — e.g. `"prod"`, so a
redeploy from a fresh clone still targets the same live containers), **every
checkout of that repo, worktree or not, renders the identical
`container_name`.** Docker Compose, given an explicit `container_name:`,
identifies the container by that literal name regardless of which directory
invoked `up` — it does not scope by compose-project. So `ciu up` from a
freshly created worktree of such a repo does not create new/parallel
containers: it silently stops and recreates the PRIMARY checkout's live
containers, rebinding them to the worktree's own (different, freshly-empty)
hostdir/secret paths. No refusal, no warning — `docker compose` reports
`Recreate`/`Recreated` exactly as it would for an ordinary, intended
redeploy.

Reproduced live: `nyxloom/mattermost` declares `environment_tag = "prod"` in
`nyxloom/ciu.global.defaults.toml.j2` (P106, for the legitimate reason
above). `ciu up --dir mattermost -y` run from inside a `ciu worktree
create`-created worktree (`nyxloom-p111`) recreated the LIVE, publicly
reachable `nyxloom-prod-mattermost`/`nyxloom-prod-mattermost-db` containers,
rebinding them to the worktree's freshly-created EMPTY hostdirs — the public
Mattermost instance briefly (~83s) served a fresh/empty bootstrap instance
instead of production. Caught immediately and fixed by re-running `ciu up`
from the primary checkout (which recreated the same containers back onto the
correct paths); no data was lost, because bind mounts meant the original
data on disk was never touched. `--dry-run` would not have caught this
either — CIU-103 (this file, immediately above) already established that
`--dry-run` runs the real `post_compose` hook against whatever container
name resolves as live, which here is exactly the wrongly-recreated one.

### Why ciu owns it

This directly contradicts the plain-language guarantee in `docs/SPEC.md`
S16's opening paragraph for any package using ciu's own documented S7.7/S7.8
container-naming convention with a non-default `environment_tag` — which is
the recommended pattern for a real, named deployment identity. It is also
the same class of hazard (silent duplicate/silent takeover, "will not choose
one for you") that this codebase's own established fail-closed philosophy
already refuses elsewhere (RG-35/R-39e's "never two clients on one lane",
`_ensure_tokens`'s orphan refusal in the mattermost hook) — just not yet
covered for this path. It is related to, but a different root cause from,
CIU-98 (worktree identity not syncing with what a *consumer* like run-gate
actually resolves to): CIU-98 is about a stale/unlive generated identity
being reported for LOCK-NAMING purposes; this is about `ciu up` itself
having no guard against silently taking over a container that provably
belongs to a different, currently-live `repo_root`.

### Proposed fix

Not mutually exclusive:

1. `ciu up` (and `ciu check`'s live-adjacent paths) refuses, or at minimum
   loudly warns and requires `-y`-beyond-the-usual-confirmation, when a
   container name it is about to create/recreate already exists, is
   currently RUNNING, and its existing mounts/labels point at a different
   physical `repo_root` than the one invoking the command.
2. `ciu worktree create`/`ensure` detects that the target stack's rendered
   `environment_tag` is a non-`"dev"` fixed value with a live container
   already matching that name, and refuses `ciu up` (not `ciu check`, which
   stays safely in-memory) against it from the worktree without an explicit
   override/acknowledgement flag.
3. At minimum, `docs/SPEC.md` S16's opening paragraph and `ciu worktree
   create --help` should say plainly that container-name uniqueness is
   **not** guaranteed by the worktree mechanism and depends entirely on the
   target package's own `deploy.environment_tag` choice — as written today
   it reads as an unqualified guarantee, which is what led directly to this
   incident (the operating session's own prior, carefully-derived worktree
   safety lesson explicitly relied on that paragraph and only verified
   hostdir-path isolation, never container-identity isolation).

### Oracles

- Two checkouts of the same ciu-managed repo (a primary and a
  `ciu worktree create`-created worktree) where the target stack declares a
  non-default `environment_tag`: `ciu up --dir <stack> -y` from the
  worktree, with the primary's containers already running, must NOT recreate
  the primary's containers without an explicit, named override — either by
  refusing outright (oracle: exit non-zero, primary containers' mounts
  unchanged after the attempt) or by requiring a flag whose absence causes
  the same refusal.
- A regression fixture: two checkouts (a real second `git worktree`
  suffices, no `ciu worktree create` needed to reproduce) of a stack with a
  fixed non-default `environment_tag` and an explicit `container_name:`;
  bring the primary up, then attempt `ciu up` from the second checkout;
  assert the primary's container ID does not change and its mounts still
  resolve to the primary's own paths.

### Severity

High — this is a live-production-affecting silent takeover, not a
hypothetical, reproduced against a real internet-facing service. It was
recoverable only because the affected package happens to use bind mounts for
its stateful paths (so the original data was untouched on disk) and the
takeover was caught within ~83 seconds; a package using named volumes for
its primary state, or a longer detection gap, would have looked like — or
caused — real, harder-to-diagnose data loss.

### Correction / additional context, 2026-09-10 (same day, operator follow-up)

The proposed-fix section above under-sold what is ALREADY available in v7,
today, with zero new ciu code: `dstdns/ciu.global.defaults.toml.j2:75` sets
`environment_tag = "$INSTANCE_ID"` (an existing S3.2 `$VAR`-expansion
mechanism, not new), which makes `container_name()`
(`{project}-{env_tag}-{service}`) resolve to `dstdns-98535c-<service>` for
EVERY dstdns container — confirmed live via `docker ps`
(`dstdns-98535c-postgres`, `dstdns-98535c-controller`, etc., and the same
`$REPO_NAME-$INSTANCE_ID-<service>` shape reused for internal hostnames
throughout the same file). This is a general, already-working v7 pattern
any project can adopt; nyxloom's mattermost package (the one that hit this
finding) simply never adopted it, hardcoding a literal `environment_tag =
"prod"` instead. Had it used `"$INSTANCE_ID"`, this specific incident could
not have happened — a worktree's different physical path derives a
different `INSTANCE_ID` automatically, so the worktree's container name
would never have collided with the primary's, with no ciu change at all.

This does NOT close the finding — nothing currently stops an author from
doing what nyxloom's mattermost package did (a fixed literal instead of
`$INSTANCE_ID`), and nothing warns when that choice later collides with a
worktree. But it re-weights proposed fix (c): rather than only clarifying
that container-name uniqueness isn't guaranteed, `ciu init`'s scaffold
(`scaffold.py`'s `environment_tag` default) and `docs/CONFIG.md`/`SPEC.md`
S7.7/S7.8 could actively RECOMMEND (or for a project wanting worktree
safety, require) `environment_tag = "$INSTANCE_ID"` as the default/blessed
value, documented alongside dstdns's own file as the worked example, rather
than defaulting to an inert literal (`"dev"`) that gives no hint this
hazard exists. A stack that genuinely wants a stable, non-instance-varying
name (nyxloom/mattermost's real, legitimate reason: a public DNS name and
hardcoded operator recipes) would still opt out deliberately — but that
would then be a visible, intentional choice instead of the accidental
default shape every fresh `ciu init` currently produces.

**v8: absorb.** Checked against SPEC-V8 draft.12: S4.1.1 derives the
path-based instance identity and refuses an id collision at allocation;
S4.5.1 labels resources with `ciu.project`, `ciu.instance`, and
`ciu.checkout`; S4.5.4 verifies all three before a mutating verb removes or
recreates a resource. Draft.12 has no `owner_id` and no S4.5.3 ownership
token. The v7 implementation below uses the current checkout path plus
Docker Compose's project and service labels for the legacy resource set.

### Status — FIXED, 2026-10-05

Proposed-fix option 3 (re-weighted per the Correction above) landed:
`scaffold.py`'s `ciu init` default is now `environment_tag =
"$INSTANCE_ID"`, so the ordinary generated name varies by checkout. This
reduces accidental collisions for fresh projects; existing explicit names
still need the runtime ownership check below. The scaffold change was
gate-verified (R0+R1 PASS, 100% coverage).

**Disposition (2026-10-05): FIXED.** Before any real Compose `up`, CIU now
checks each explicit `container_name` against Docker's full container list
using exact name equality. An existing name is reusable only when Docker's
resolved Compose working-directory, project, and service labels prove it is
the same checkout and service. Compose resolves interpolation with the same
files, environment, and profiles as the upcoming start. A different checkout,
missing/contradictory labels, failed query, or inspection race refuses before
Compose starts. The guard covers native and shipped Compose paths; ordinary generated Compose
names without explicit `container_name` already include the per-instance
project. The scaffold default remains `environment_tag = "$INSTANCE_ID"`.

This means: any EXISTING repo that already
declares a fixed, non-`$INSTANCE_ID` `environment_tag` literal (as
nyxloom/mattermost's own `"prod"` did, fixed by hand separately, not by
this scaffold change), or any new repo whose author deliberately opts
out of the new default, now gets a refusal when a live or stopped container
with the exact declared name is owned by a different checkout. Resolve the
collision by giving worktrees distinct explicit names. When a template
derives those names from `environment_tag`, use its instance-derived value;
CIU does not offer a container-takeover override.

## CIU-105 — no protection against the RIGHTFUL owner's own accidental `ciu down`/`ciu clean` against a flagged-important instance, in v7 or as currently designed for v8

**Filed by:** nyxloom, 2026-09-10, same session as CIU-104, prompted by an
operator question during that finding's follow-up: "how does the
`owner_id` refusal protect a prod instance when the user correctly runs
`ciu down`/`ciu clean` for THAT instance?" It doesn't, and that is a
distinct, real gap from CIU-104, not a restatement of it.

### Observed mechanism

CIU-104's `owner_id` mitigation (S4.1.1/S4.5.3, `docs/SPEC-V8.md`) answers
exactly one question: "does this resource belong to the checkout invoking
this command?" When the answer is yes — the operator standing in the
actual primary/production checkout, running `ciu down` or `ciu clean`
there, on purpose or by mistake (wrong terminal tab, muscle memory, forgot
which checkout they're in) — the token matches perfectly and the command
proceeds with zero friction. Ownership answers "is this mine to touch",
never "did I mean to touch it right now." These are different failure
modes: CIU-104 is cross-instance (someone/something else's checkout
touching mine); this is same-instance self-inflicted (the rightful owner's
own slip).

Verified in v7 by reading source, not assumed: the ONLY `input()`-gated
confirmation anywhere in the CLI is `ciu secrets reset`
(`src/ciu/engine.py:2189`, `Delete {scope} for {working_dir.name}? [y/N]`).
`ciu down` and `ciu clean` have no confirmation step at all — `-y` is
accepted but nothing prompts without it either; they simply execute.
Verified in the current v8 design by reading `docs/SPEC-V8.md` S14.1.3/
S14.1.4 (down/clean's normative definitions) and S9.5.6 (clean's one
refusal, which — like S4.5.3 — is a CROSS-instance check: "another
instance's containers are attached to this instance's network"): neither
mentions any same-owner confirmation gate. An earlier design draft (see
CIU-104's correction above) had exactly this — `[deploy.profiles.<name>.
locks] down = true / clean = true` requiring "explicit unlock AND
interactive confirmation," with a named `production-lockdown` profile —
and it is gone from the current spec, replaced ONLY by the (orthogonal)
`owner_id` mechanism. Nothing fills the gap it left.

### Why ciu owns it

This is the same class of protection every mature infra tool provides for
exactly this failure mode, and it is a category ciu does not cover at any
layer today: AWS EC2 termination protection, Kubernetes finalizers/
`ResourceQuota` guards, Terraform's `prevent_destroy`, even a plain `rm -i`
— all exist because "the command that ran was exactly what the authorized
operator typed" is not the same fact as "the operator meant to run it
against THIS target, right now." A project author cannot build this
themselves: `ciu down`/`ciu clean` are ciu's own verbs, and nothing in a
stack's declarations can intercept or gate them.

### Proposed fix

Reintroduce the dropped mechanism's INTENT (not necessarily its literal
shape) as its own, standalone feature — independent of `owner_id`, and
buildable in v7 without waiting for the rest of the v8 identity model:

1. A declared, project-level flag (e.g. `[deploy] protected = true`, or a
   named profile as the earlier draft had) that a stack/project author (or
   an operator, post-deploy) sets for an instance they consider
   important/production.
2. With it set, `ciu down` and `ciu clean` (and arguably a `ciu up` that
   would RECREATE, not just reconcile, an already-running protected
   service — the exact CIU-104 incident's own last step) refuse without an
   additional, explicit signal beyond the ordinary `-y`: a typed
   confirmation of the instance/project name (the GitHub "type the repo
   name to delete it" pattern), a separate `--i-understand-this-is-
   protected` flag, or both.
3. The flag should be checked from the RENDERED config the live container
   was actually deployed with (or a label stamped at deploy time, mirroring
   `ciu.owner`), not just the caller's current tree — so a protected
   instance stays protected even from a checkout whose local `protected`
   value was since (accidentally or not) edited back to false.

### Behavioral oracle for the fix

An instance deployed with `protected = true`: `ciu down`/`ciu clean` (and a
config change that would force-recreate a running protected service) with
ordinary `-y` and no additional confirmation MUST refuse, naming what
additional step is required; the SAME commands against an instance without
the flag proceed exactly as they do today (no regression for the common
case). A regression test: deploy a protected fixture stack, attempt
`ciu down -y`/`ciu clean -y`, assert refusal and that the container is
still running/present after the attempt.

### Severity

Medium-High — no live incident has resulted from this specific gap (unlike
CIU-104), but the blast radius when it does fire is total data loss for
whatever the instance holds (a `ciu clean` removes named volumes), it is
trivially easy to trigger (a wrong-tab mistake, not a rare cross-instance
coincidence), and the mitigating design already existed once and was
dropped without a replacement — this is a known, previously-solved gap
reopening, not an undiscovered one.

### Status — PARTIALLY FIXED, 2026-09-11

Proposed-fix options 1+2 landed as a single mechanism: `[deploy].protected`
(bool, opt-in, validated on the final merged config —
`config_model._validate_deploy_protected`, mirroring CIU-36's
`landscape_id`). `deploy.py`'s `_refuse_if_protected` gates the
`--stop`/`--clean` dispatch — set `protected = true` and ordinary `-y`
refuses, naming `--i-understand-this-is-protected` as the required
additional step; an unprotected instance is completely unaffected. The
Behavioral Oracle's spirit is met via mocked-docker unit tests proving
teardown mechanics never run when refused (`test_ciu105_protected_
teardown.py`), rather than a live-container fixture. Gate-verified
(R0+R1 PASS, 100% coverage).

Deliberately NOT covered, still open:
- **Proposed-fix point 3** (label-based tamper-resistance): the check
  reads `[deploy].protected` from the invoking checkout's own current
  rendered config, not a label stamped on the live container at deploy
  time. A protected instance whose local config is later (accidentally
  or not) edited back to `false` loses the guard. Needs a deploy-time
  label-stamping mechanism this repo does not have yet — which would
  ALSO serve CIU-104's still-open repo_root-identity check (options 1/2
  there), so building it once could close a slice of both entries
  together.
- **A `ciu up` that would force-recreate an already-running protected
  service** (explicitly named in the original proposed fix as "arguably"
  in scope, and it is the exact CIU-104 incident's own last step): not
  gated by this fix at all. Only `--stop`/`--clean` are guarded.

## Compact resolved index

Detailed history for closed work lives in the normative SPEC, release notes,
archived handoffs/reports, and Git history rather than this active tracker.

| IDs | Disposition | Normative/result pointer |
|---|---|---|
| CIU-1 | NOT A GAP | S5 already supplied config render/mount behavior |
| CIU-2–CIU-8 | FIXED and released | S3.1a, S4.20, S5.3, S5a, S6.4, S9.3, S10.4 |
| CIU-9 | FIXED | S6.4 DooD physical-path removal |
| CIU-10 | FIXED | S2 workspace-root reconciliation |
| CIU-11 | FIXED | S1.2 standalone-root enforcement |
| CIU-12 | FIXED | S14.6 docker-optional push/activate |
| CIU-13 | FIXED | S15.10 governance merge |
| CIU-14–CIU-15 | FIXED | S15.11 logical-vs-physical KSM validation |
| CIU-16–CIU-17 | FIXED | CLI version verb and KSM override documentation |
| CIU-18 | FIXED | S17.2 provenance enforcement |
| CIU-19 | FIXED | S6.4 instance-scoped cleanup |
| CIU-20 | FIXED | S17.3 structured provenance verdict |
| CIU-21 | FIXED | S17.4 in-container image revision |
| CIU-22 | FIXED | S16.1 shared-infrastructure join |
| CIU-24 | FIXED | S16.3 worktree concurrency budget |
| CIU-27 | FIXED | S17.2 explicit no-preflight break-glass behavior |
| CIU-36 | FIXED | S3.11 `[deploy].landscape_id` validation + docs |
| CIU-37 | FIXED | S5.7 schema-validated configfile render (`ciu[schema]` extra) |

`CIU-COMMENT-ENV` is fixed under S3.2: environment expansion ignores TOML
comments while preserving comment text.

## CIU-106 — the worktree instance record stores `base_ref` (a mutable NAME) but never the FORK COMMIT, so no consumer can tell a spent record from a healthy one

`ciu worktree create|add` writes `base_ref = <--base>` (default `"main"`)
into `ciu.worktree-instance.json` (`src/ciu/worktree.py`,
`WorktreeInstanceRecord.to_dict`, `create()`), and `adopt()` writes the
adopted checkout's HEAD there instead. The record is never updated
afterwards.

`base_ref` alone cannot answer the question a downstream consumer
actually has — *"what did this worktree fork from?"* — because the branch
it names keeps moving. Once that branch has ABSORBED the worktree's own
work (a `--no-ff` merge, or a fast-forward), `merge-base(base_ref, HEAD)`
is no longer the fork point: it becomes the worktree's own pre-merge tip.
There is then no local signal distinguishing "this base absorbed my work"
from "I forked here" — in the fast-forward case, none exists even in
principle — because the fork commit is the one fact that was never
written down.

### Provenance

Found 2026-09-11 implementing vbpub `run-gate`'s RG-51, which set out to
default a gate's changed-line comparison base to the worktree's own fork
point by reading this record instead of `merge-base HEAD @{upstream}`
(the remote-tracking default rots when origin lags local `main` — it was
101 commits behind at the time). Three independent adversarial review
rounds each found the same class of defect in successive attempts to make
that safe with `base_ref` alone:

1. an `adopt`-written SHA is an ancestor of HEAD, so the judged diff
   collapses to post-adopt commits only;
2. a merged-and-not-torn-down worktree's `base_ref = "main"` yields
   `merge-base == HEAD` — **4 of the 7 real ciu worktrees in vbpub were in
   exactly this state**;
3. adding ONE follow-up commit to such a worktree makes the guard for (2)
   stop firing while `merge-base` still sits on the pre-merge tip, so the
   branch's earlier work silently leaves the judged set.

All three narrow the judged diff, i.e. they make a gate PASS work it never
examined. RG-51 is held OPEN and unmerged because of (3).

### Proposed fix

Record the fork commit OID at creation time, when ciu unambiguously knows
it (`git rev-parse <base>` immediately before/at `git worktree add`), as a
new key alongside `base_ref` — e.g. `base_commit`. `adopt()` can record the
`merge-base` of the adopted branch with its base, or record nothing and
say so, rather than writing HEAD into a field consumers read as a fork
point.

That single addition makes the consumer-side rule decidable: use the
record only while `merge-base(base_ref, HEAD)` still equals the recorded
`base_commit`; when it has moved past it, the record is spent — fall back
and say so. Nothing else run-gate could compute locally distinguishes
those two states.

Schema note: this is additive, so it fits the existing
`schema_version`/`WORKTREE_INSTANCE_BASE_SCHEMA_VERSION` mechanism, and a
consumer that does not find the key can simply decline to use the record
(which is what run-gate does today for every other unusable shape).
Consumers read this file as a loose FILE-FORMAT contract by well-known
filename — run-gate deliberately does not import `ciu` — so the key name
and its meaning are the whole interface.

### Status — FIXED 2026-09-11, as proposed above

`WorktreeInstanceRecord` gained `fork_point_sha: str | None = None`.
`_finish_allocation` resolves the new worktree's own
`git rev-parse --verify HEAD^{commit}` immediately after the
`git reset --hard <base_ref>` that checks it out — the one moment the
fork commit is unambiguous, because the new branch has no commits of its
own yet, so its tip and `merge-base(base, <new branch>)` are the same
commit. `adopt()` leaves it `None`: it reaches `_finish_allocation` with
`checkout_required=False`, no reset runs, and an adopted checkout has no
knowable fork commit — `None` is the honest answer rather than a
plausible-looking wrong one.

**The capture POINT was corrected by round-4 review, and the difference
is real.** The first cut resolved `git rev-parse <base>^{commit}` in
`repo_root` right after `git worktree add --no-checkout` returned. That
reads as equivalent and is not: `--no-checkout` leaves the new branch at
`<base>` as it stood THEN, and it is the later
`reset --hard record.base_ref` — after the record and the overlay have
already been written — that re-resolves `base_ref` and sets the tip the
worktree actually carries. Those two resolutions are separated by real
work, so they can disagree.
A commit landing on the base branch inside that window — this estate runs
several sessions concurrently, which is exactly why the record exists —
recorded a SHA the worktree never forked from, and a consumer testing it
for equality would then refuse a healthy record forever. The regression
test races a real commit onto `main` from inside a patched
`_write_worktree_overlay` and pins that the recorded value is the
CHECKED-OUT tip, not the base as it stood at entry.

Decisions worth recording, because each one had an alternative:

- **No `schema_version` bump.** The key is OPTIONAL on read, so a record
  with it and a record without it are both valid v1 (and both valid v2).
  `_record_from_dict`'s closed-key-set check is otherwise untouched —
  `optional = {"fork_point_sha"}` widens it by exactly one name, and an
  invented key is still refused. Bumping would have forced a migration
  for a field whose absence is already a legitimate, permanent state
  (`adopt`, and every record written before today).
- **Emitted only when non-`None`**, like `lease` is emitted only from
  v2. An `adopt` record and a pre-CIU-106 record therefore share ONE
  serialized shape, instead of a reader having to tell `"fork_point_sha":
  null` apart from absence. `to_dict()` for a record without one is
  byte-identical to what this version always wrote.
- **Present-but-malformed is a REFUSAL**, absent is not. A consumer's
  whole use of this field is an equality test against a fresh
  `merge-base`, so a value that could never match would masquerade as a
  spent record forever; `_FULL_SHA_RE` requires the full 40-hex lower-case
  object name git actually emits.
- **A failed `rev-parse` degrades to `None`, it does not fail the
  create.** Provenance is a nice-to-have for a downstream gate; a
  worktree the operator asked for must not be refused because an extra
  git call did not answer. Consumers fail closed on absence anyway.

**Downgrade note:** an older `ciu` reading a record written by this
version will refuse it (`unknown=['fork_point_sha']`), because the
closed-key-set check is strict in that direction. Forward compatibility
(new ciu, old records) is what this change buys; backward compatibility
(old ciu, new records) is not, and was not before either.

Consumer side: vbpub `run-gate` (RG-51) uses it as
`merge-base(base_ref, HEAD) == fork_point_sha`, failing closed on
absence, and then hands the verified fork COMMIT downstream rather than
the branch name. See that entry for why equality — and not "has the base
moved" — is the right test, and for the one case it does NOT cover (a
worktree with no commits of its own, where fork == merge-base == HEAD;
that needs the separate "base already contains HEAD" guard, verified
empirically rather than derived).

## CIU-107 — a HARD-interrupted `adopt` leaves a record whose resume `git reset --hard`s the operator's own checkout, destroying commits made there

`adopt()` writes the instance record (`state="allocating"`,
`recovery_status=None`) and only then does the rest of its work.
`ensure()` decides how to resume a partial allocation from
`recovery_status` alone:

```python
checkout_required = record.recovery_status in (None, "checkout-incomplete")
```

so a record left behind with `None` resumes as if it still needed a
CHECKOUT — and for an adopt record `base_ref` is the adopted checkout's
HEAD *as it stood at adopt time*. `_finish_allocation` then runs
`git reset --hard <that SHA>` inside the operator's own worktree,
**discarding every commit made there since**. Nothing warns, and nothing
in `ciu worktree ensure`'s own output suggests it is about to rewrite a
checkout the operator has been working in.

`create()` does not have this problem: its `base_ref` is the base branch,
the worktree it resets is one ciu just made, and there is nothing there to
lose.

Found 2026-09-11 by round-5 adversarial review of CIU-106, and reproduced:
a partial adopt, one real commit in the adopted checkout, then
`ensure` — `HEAD` came back at the adopt-time SHA and the commit was gone.

### Status — PARTIALLY MITIGATED 2026-09-11, root cause OPEN

The reachable-by-exception half is closed as part of CIU-106: `adopt`'s
`_write_worktree_overlay` call is now wrapped (`WorktreeError` and
`OSError` — it writes a file, so ENOSPC and a read-only mount are real)
and marks `env-generation-failed`, which resumes with
`checkout_required=False`, adopt's own normal shape. A regression test
covers it, red-proven against the unwrapped code.

What remains OPEN is the structural half, which no `try`/`except` can
reach: a SIGKILL, a power loss, or a `^C` at the wrong microsecond between
`_write_instance_record` and the marker leaves exactly the same
`None`-status adopt record. The fix has to be a fact IN the record rather
than a marker written afterwards — the record already knows everything
needed (an adopt record's `base_ref` is a raw object name, a create
record's is a ref name), but inferring intent from the shape of a field is
the kind of cleverness this file exists to avoid. Directions:

- Give the record an explicit provenance field (`origin: "create" |
  "adopt"`) and have `ensure` consult THAT, never `recovery_status`, for
  the checkout decision. Additive and optional-on-read, the same shape
  CIU-106 used.
- Or refuse to reset at all when the resume would move HEAD: compare the
  worktree's current HEAD against `base_ref` first and require the
  operator to say so explicitly. Narrower, and it also protects the
  `create` path against a future caller that gets `base_ref` wrong.

Either way this is a worktree-lifecycle decision with its own blast
radius (`ensure` is on the resume path of every managed worktree), not
something to fold into a consumer-driven provenance change, which is why
CIU-106 shipped the wrapper and filed the rest.

**Disposition (2026-10-04): FIXED.** Adopt records are resumable only while current HEAD matches the recorded target. A moved or unreadable HEAD refuses with `[CIU-107]`; resume never resets the adopted checkout. Tests cover both successful same-HEAD resume and preservation/refusal after a new commit. S16 and all three user-facing docs now state the rule.

## CIU-108 — `[deployment.resources]` covers cgroup CPU shares and OOM-kill preference, not OS-scheduler nice value, so a consumer on a shared host reinvented it as a local script cluster

Found 2026-09-17 auditing a consumer (dstdns) for scripts that should be
tool features rather than local reinventions.

dstdns runs on a host shared with a production workload (its own
decisions.md D-338 program) and carries an 8-script cluster
(`apply-resource-constraints.sh`, `boost-production-priority.sh`,
`boost-from-devcontainer.sh`, `cpu-priority-comparison.sh`,
`docker-nice-wrapper.sh`, `priority-management-workflow.sh`,
`set-container-nice.sh`, `resource-constraints-quickref.sh`) whose entire
job is Linux `nice`/`renice` management of container processes: lower test
containers' scheduling priority, optionally raise production's, with an
entrypoint-wrapper variant (`docker-nice-wrapper.sh`) that sets nice value
at container start rather than after the fact.

This sits directly alongside ciu's OWN `[deployment.resources]`
(`cpu_shares`, `oom_score_adj`) — the consumer's own
`priority-management-workflow.sh` documents `[deployment.resources]` as
"STEP 1" of its workflow and this script cluster as the necessary STEPS 2-3
ciu doesn't cover. `cpu_shares` is a cgroup-level *contested-time-slice*
allocation; OS nice value is a *scheduler-preference-ordering* concern —
genuinely different axes, and a host running production alongside dev/test
work cares about both. `oom_score_adj` is already declarative in ciu; nice
value is not, so it drifts back to 0 on every container restart under the
current manual-script approach, unlike everything else in
`[deployment.resources]`.

**Proposed fix:** extend `[deployment.resources]` with a declarative `nice`
key, applied via an entrypoint-wrapper mechanism (the consumer's own
`docker-nice-wrapper.sh` is a working reference implementation of the
approach) so a stack's "run at nice N" becomes render-input config exactly
like `cpu_shares` already is, rather than a `sudo` script an operator runs
once and which silently stops applying on the next restart.

**Oracles:** (1) a stack declaring `nice = N` starts its main process(es) at
that nice value, verified via `ps -o ni=`, no manual step required; (2) a
stack declaring no `nice` key is unaffected (nice 0, purely additive); (3) a
wrong implementation that sets nice on a container's PID 1 (often a
supervisor/tini) rather than the actual worker process is the discriminating
negative — the check must confirm the process doing the work, not just PID
1; (4) restarting the container preserves the declared value, which a
one-shot post-deploy `renice` cannot do by construction.

Not yet started; filed as a proposal, not claimed to be scoped for a
specific release.

## CIU-109 — `ciu profiles`, a read-only listing verb, PERSISTS `ciu.global.toml` at the resolved repo root; inside a registered worktree that silently repoints every consumer that resolves a container name from it

Found 2026-09-21 in a consumer (dstdns), where it cost four assay mutation
lanes and one composite gate. Confirmed by live reproduction, not inferred.

**The behaviour.** `ciu profiles` prints the host profile table and exits 0.
It also writes a ~25 KB `ciu.global.toml` into whatever repo root it resolves
from its CWD. Reproduced directly:

```
$ cd /workspaces/dstdns/.worktrees/p194-b2-io-fault && ls ciu.global.toml
ls: cannot access 'ciu.global.toml': No such file or directory
$ ciu profiles > /dev/null; echo "exit=$?"
exit=0
$ grep -E '^(project_name|environment_tag)' ciu.global.toml
project_name = "p194-b2-io-fault"
environment_tag = "24c7ce"
```

No container is started — the verb only lists. The file is a side effect.

**Why it matters.** That directory is a *registered* ciu worktree instance
(its own `ciu.env`, `REPO_NAME=p194-b2-io-fault`, `INSTANCE_ID=24c7ce`) whose
package deliberately runs in **Mode A** — it gates against the PRIMARY
checkout's shared stack and has no stack of its own. The rendered file
therefore carries an identity for infrastructure that does not exist.

`run-gate` resolves its persistent runner from `ciu.global.toml`'s
`deploy.project_name` + `environment_tag`, preferring the **judged worktree's**
copy and falling back to the repo root's only when there is none. The instant
this file appeared, every lane in that checkout began addressing
`p194-b2-io-fault-24c7ce-test-runner` — a container that has never existed.

The blast radius was four assay mutation lanes and one composite gate, all
exiting 2 **without executing a single test**. The failure text names a missing
container, but in a package whose deliverable was mutation testing, "four R2
lanes went red" reads as "the lanes found something". It is the opposite:
nothing ran. The same checkout's R1 lane had passed 100 seconds earlier,
because it resolved its container *before* the file appeared — so the two runs
differed only in which file `run-gate` read, which its own banner records:

| when | container resolved | banner |
|---|---|---|
| before | `dstdns-98535c-test-runner` | `(repo: /workspaces/dstdns/ciu.global.toml)` |
| after | `p194-b2-io-fault-24c7ce-test-runner` | `(judged worktree: .../ciu.global.toml)` |

Six sibling worktrees of the same repo, registered the same way, had no
`ciu.global.toml` and resolved correctly. One verb in one directory was the
whole difference.

**Why ciu owns this.** `run-gate`'s behaviour is defensible and its diagnostics
were good — it named the exact file it read and REFUSED rather than guessing at
a container. The questionable half is a listing verb persisting rendered
deployment identity for a stack it did not deploy.

ciu already treats this as an invariant it must not break.
`src/ciu/worktree.py` (~:1104) documents `write_rendered=False` as "mandatory
and load-bearing" precisely because it "keeps CIU from writing
``ciu.global.toml`` into a checkout it does not own", and every reader call site
honours it (`worktree.py:1119`, `:3370`, `:4417`, and S16.3's
`_resolve_budget_candidates` at `:4560`). But
`config_model.render_global_chain(working_dir, repo_root, *, write_rendered=True, ...)`
**defaults to `True`**, and the sole writer (`config_model.py:775-777`) is gated
only by that flag — so the invariant is enforced call site by call site, and the
`ciu up`/`ciu render` pipeline that `profiles` shares (`engine.py:1404/1408`,
STEP 2 of 17) omits it, correctly for `up` and as a side effect for `profiles`.

**Proposed fix.**

1. Verbs that only REPORT should render with `write_rendered=False`. `profiles`
   is the confirmed case; `status`, `diagnose` and any other listing verb
   sharing the `main_execution` prologue should be audited in the same pass —
   the ask is the enumeration, not the one verb.
2. Preferably make it structural rather than per-call-site: either invert the
   default to `write_rendered=False`, or split the API into a pure
   `read_global_chain()` and an explicit `render_and_write_global_chain()`, so a
   reader cannot persist by omission. The current arrangement means any new
   read-only verb reintroduces this by writing the obvious code.

**Behavioral oracles.**

- **O1** From inside a registered worktree with no deployed stack, run `ciu
  profiles`; assert no `ciu.global.toml` exists afterwards. Controlled wrong
  implementation: today's build creates one and must FAIL O1.
- **O2** Assert the whole checkout is byte-identical before/after a reporting
  verb (directory hash), not merely that the one filename is absent — the class
  is "a reader persisted something", not "this file appeared".
- **O3** `ciu up` / `ciu render` run from that same worktree MUST still write it.
  The distinction is the verb's contract, not the directory, and a fix that
  suppresses the write everywhere would break legitimate Mode-B rendering.

**Provenance.** dstdns package P194 (B2-IO-FAULT). Narrative, sibling census and
banner comparison: `dstdns/nyxloom-trove/reports/dstdns-P194-LOG.md` entries 18
and 19 (dstdns@af4a23e2 and successor). Observed against ciu **7.15.0**,
run-gate 23.9.1. The stray artifact is preserved at
`/tmp/claude-1003/p194-worktree-ciu.global.toml.bak` on that host.

**Two hypotheses were falsified before this one was confirmed**, and both are
recorded because each would have sent a maintainer to the wrong module: (a)
`ciu up --dir <stack>` run from the PRIMARY checkout — refuted by tracing every
`render_global_chain` call site, since `repo_root` derives only from
`--define-root`/`REPO_ROOT` via `resolve_env_root`'s upward walk and never from
the worktree registry, and a stale ambient `REPO_ROOT` makes
`config_model.chain_dirs` raise `ValueError` rather than write silently; (b) a
worktree-record-enumerating path inside `ciu up` — refuted, the only such path
(S16.3 `_resolve_budget_candidates`) passes `write_rendered=False`. Nothing in
`CHANGES.md` covers this at or after 7.14/7.15.

**Disposition (2026-10-04): FIXED with CIU-103.** The profiles listing selects its action before config rendering and calls the renderer with `write_rendered=False`; its output stays a report and cannot create/update `ciu.global.toml`. Regression coverage asserts no generated config file is written.

## CIU-110

Issue:
```
the numbers come from:
- wiops=400 — a hardcoded estate-wide default in vbpub/ciu/src/ciu/governance.py's GOVERNANCE_DEFAULTS.
- riops=200 — derived (baseline × 2/3) from a stored fio measurement (ciu iops-baseline), not hardcoded.
- dstdns's own ciu.global.toml [governance] block doesn't override either — it only sets mem_limit/device/cgroup_parent/ksm_optin, so it silently inherits both defaults.
```

This goes against our rules of "no defaults in code". *Any* default must only be set in config files. 
For cgroup limits, if none are explicitly set, none shall be applied. 
The values we can potentially use should be set in the commented default ciu global config file. 

Do a test pass that our `ciu init` writes complete config files with *all* tables/values/structures the user might want to activate (remove comments).

**RESOLVED 2026-09-27.** `governance.py` no longer adds its old RAM, swap,
reservation, read-IOPS, or write-IOPS defaults to a service. Missing/empty
`read_iops` is uncapped; only an explicit `read_iops = 0` opts into measured
derivation. Positive read/write values are explicit caps. The generated
`ciu.global.defaults.toml.j2` now contains every current governance setting
as editable TOML (including nested memory-profile tables), starts disabled,
and defaults every cap to unset/zero. `tests/test_init_scaffolding.py`
compares its parsed key set with the shipped loader defaults and checks the
uncapped policy; governance unit and compose-overlay tests cover omitted and
explicit one-direction IOPS behavior. See D-013/D-014 and SPEC S15/S19.
If baseline derivation computes a zero cap, the overlay now refuses to render
instead of silently omitting the explicitly requested cap.

## CIU-111

`iops-baseline` and io-governance needs to be reworked.
we already use a improved io.cost benchmark, see `scripts/debian-install-v2/tools/iocost-calibrate.sh`
this is not completely decided if we should just consume externally run benchmark results. 
if we should allow pointing in our config to a official io.cost benchmark file. 
so far we relied on cgroups (and io limits) being set up on the host (see `modern-debian-tools-python-debug/host-setup`)
but it could be worth to allow ciu to do things itself. ciu will also get a optional daemon which might be the right way to 
proceed with this integration.

**OPERATOR DECISION (2026-12-18): OUT OF SCOPE for ciu, for now.** Verbatim: "CIU-111: io limits
are out of scope for ciu for now. host is adapted by iogovmon, mdt-cockpit manages `dev-*` slices
including io limits and weights if any."

So the ownership boundary is settled and ciu holds no io-governance mandate:
- **`iogovmon`** adapts the HOST (the `io.cost` model, the benchmark, the host-wide knobs).
- **`mdt-cockpit`** manages the `dev-*` SLICES, `io` limits and weights included.
- **ciu** does not set, derive, benchmark or police io limits; it is a consumer of a slice that
  already carries them.

**Why this item looked bigger than it was.** The tree does carry an io-baseline path (`run_iops_baseline`
writes `RIOPS_MAX`, `read_iops_baseline` parses it, `derive_read_iops` takes **2/3** of it with
`FALLBACK_READ_IOPS = 200` when absent, and `workspace_env.generate_ciu_env` writes the result into the
instance env as a cgroup **read_iops** cap). Measured 2026-12-18: that cap is the one that stops a ciu
stack saturating a co-tenant's disk. It is a CONVENIENCE for a host with no slice-level io policy,
not ciu's mandate — and on a host where mdt-cockpit owns the slice, a ciu-computed cap is a second
writer of the same limit, which is the hazard, not the safety.

**Disposition: keep the shipped behaviour, change nothing.** Setting `RIOPS_MAX` keeps working for a
host without slice governance; nothing derives it automatically. The two design options this entry
weighed (external-canonical benchmark file, or ciu running the benchmark itself) are BOTH declined
with the decision above, and the optional ciu daemon is not the vehicle either. Re-open only if
`iogovmon`/`mdt-cockpit` ask ciu to consume their numbers — in which case the deliverable on ciu's
side is a documented INPUT, not a benchmark runner.

Index disposition: OPEN → decided/out-of-scope; it is no longer an open design question and needs no
package, no test change and no release note.

## CIU-112

`worktree lacks ciu instance identity so ciu won't clean them` - if people now start using `ciu worktree` to create a worktree: does it work when there is no riu root in the repo? and does the tear down/removal work? both should be possible. removal might give a warning, i do not see a reason to refuse?

**Disposition (2026-10-04): FIXED by CIU-126.** Rootless records remain in the shared on-disk format and are accepted only when their own checkout lacks a CIU root marker. Removal skips CIU cleanup/lease handling for that exact case and removes the Git worktree; an unrelated unreadable sibling no longer blocks it.

## CIU-113 — Add a consumer onboarding recipe for a project-owned inspection stack

**Status: OPEN — documentation candidate.**

A consumer project needed a disposable CIU stack to inspect a legacy database
without adding runtime packages to the devcontainer. The useful workflow was
spread across CIU behavior and project-specific Docker commands, so the
consumer had to discover several steps: initialize the project CIU root,
generate and export its environment with `eval "$(ciu env print)"`, start a
stack under a non-root directory with `ciu up --dir`, mount source data
read-only and generated output separately, and run a one-shot command inside
the CIU-managed service. The devcontainer also needed to join the project's
network so it could inspect the generated output or later reach an internal
service.

Add a copy-pasteable `docs/CONSUMERS.md` example for this non-worktree project
workflow. It should name which directory is the CIU root and which is the
stack root; show the minimum config and `ciu init`/`ciu up` sequence; use the
generated environment export; demonstrate read-only input and writable output
mounts; and explain how to find and run a command in the selected service.
Clarify the boundary between a normal project bridge with no published ports
and Docker's stricter `--internal` network mode. The stack-scoped one-shot
`ciu run` product/API decision is now tracked separately as CIU-141; this
recipe should use that supported command once it ships rather than making
consumers depend on Docker labels.

The gap surfaced while preparing an MDB inspection stack in
`mh-access-to-web`; the workflow succeeded using CIU 7.15.0 and a small
project wrapper, but the consumer guide's practical examples focus on managed
worktrees and did not cover this first-project adoption path.

Additional finding while splitting that consumer into independent CIU roots
(2026-10-02): this Docker daemon's default address pools are exhausted, so
`ciu env generate` cannot create the newly generated project network even
though the root and stack configuration are valid. CIU has no consumer-facing
way to request a free explicit subnet for that identity network. The onboarding
recipe should explain how to diagnose this without pruning networks owned by
other projects, and CIU should consider a supported per-root subnet/IPAM setting
whose network remains identity-scoped and cleanable by CIU. This is a separate
provisioning concern from Docker's `--internal` egress-isolation flag.

The consumer wrapper also initially tried to pre-build with a bare `docker
compose -f <stack-compose> build`; the stack's root-relative `build.context =
"."` then resolved against the compose-file directory and failed. `ciu up`
already builds and starts the declared service with the right project root, so
the wrapper now lets CIU perform that work. Include this in the recipe's
"ordinary CIU build vs direct Compose" guidance.

`ciu init --wizard` could enter questionaire for setup. 

## CIU-114 Adopt cli-extended (unified adoption, order 8 of 8)

**Status: adopted, merged, and released in CIU 7.21.0** (see [`CHANGES.md`](CHANGES.md) and [`docs/CLI-SURFACE-DECISIONS-20261104.md`](docs/CLI-SURFACE-DECISIONS-20261104.md)). CIU's v7 CLI now uses `cli-extended`'s `CliRegistry` for verb registration and shared CLI identity, groups, constraints, and presentation flags; `doctor` and `skills` are shared verbs, skills ship as package data, `cli-extended audit` reports no failures (AC-08/AC-12 remain recorded manual rows), and `surface check` passes against the reviewed catalog (`docs/cli-review.toml`).

Remaining work: the internal implementation parsers for `deploy`, `engine`, and `worktree` still sit behind adapters; `runtime.confirm` is not wired into `up` or `clean`; and C3/C9/C10/C13 wait for v8. The registered 8 h CIU gate lane was not run on the adoption branch, so this entry makes no gate-evidence claim for that branch. The shipped status above replaces the earlier planning text of this entry. The [`cli-extended adoption decisions`](../libraries/cli-extended/docs/PROGRAM-2026-10-UNIFIED-ADOPTION.md) and [`adoption checklist`](../libraries/cli-extended/docs/ADOPTION-CHECKLIST.md) retain the historical plan and acceptance rows.

## CIU-115 a pre-schema-2 `ciu.instance.generated.toml` (CIU's OWN regenerable artifact) fail-closes teardown and unrelated stacks' `ciu up`

Severity: Medium. Type: bugfix. Spec owner: S3.1c, S16, S16.3. Filed 2026-10-02 from dstdns
(controller session, devcontainer rebuild picked up ciu 7.15.1).

**Observed (live, ciu 7.15.1).** `vbpub@20236e437` (2026-09-22) made `schema_version = 2`
mandatory on read (`workspace_env.py:1356` `_require_generated_schema_version`). Every checkout
whose file was written by an older ciu now carries `schema_version=None`, and:
1. `ciu up --dir <stack>` in the MAIN checkout refuses at STEP 1 (`[S3.1c] ... has
   schema_version=None; expected 2`) — expected, and `ciu env generate` repairs it.
2. **`ciu up --dir infra/schema-gate-pg` in the main checkout, AFTER main was regenerated,
   still refused at STEP 16** (`[S16.3] could not read/parse
   .worktrees/p214-b3-env-impl/ciu.instance.generated.toml: ... schema_version=None`) — the
   S16.3 sibling budget scan turns one stale SIBLING into a refusal of an unrelated instance.
3. **`ciu worktree rm <name> -y` refuses** (`[S16] could not read <wt>: [S3.1c] ...`, rc=2) for
   every such worktree (10 of 15 in dstdns). Teardown — the operation an operator reaches for to
   get RID of a stale checkout — is blocked by the stale checkout's own CIU-written file.
   Workaround used: `ciu env generate --root-folder <wt>` then `ciu worktree rm` (rc=0 ×10).
   That workaround has a side effect: generate CREATES a docker network for an instance about
   to be deleted.

No CHANGES.md entry for 20236e437 tells consumers to regenerate every worktree's identity file;
combined with `vbpub@d1eb98770`'s base36 id scheme (identity changed `98535c`→`hox0ju` on
regenerate), the upgrade is a silent breaking change for any checkout with live worktrees.

**Why ciu owns it.** The file is CIU-owned, "rewritten in full by every `ciu env generate`; hand
edits are silently overwritten" — no consumer can author or migrate it.

**Operator ruling (2026-10-02): leaving a stale record alone is itself the bug.**
`_seed_identity_or_repair` (`workspace_env.py:1495`) deliberately repairs only an ABSENT record and
treats a PRESENT-but-outdated one as "loud rather than overwritten" (S3.1c clause 4). A pre-schema-2
record is not ambiguous user data: it is CIU's own artifact in an older format, and the identity it
encodes is DERIVABLE (a hash of the physical path). Refusing to rewrite it only converts a ciu
upgrade into a manual chore in every checkout and worktree. Scope of the ruling: an OUTDATED-FORMAT
record (missing/older `schema_version`) is regenerated in place; a record that is CORRUPT at the
current schema (unparseable TOML, wrong types) may still refuse — that one could hide a real fault.

**Proposed contract.**
- EVERY verb that reads the record (runtime-start, read-only, teardown) regenerates an
  outdated-format record in place with a WARN naming the file and the old/new `instance_id` (the
  id can change when the derivation changed, e.g. vbpub@d1eb98770's base36 scheme), then proceeds.
- `ciu worktree rm`/`clean` never refuses to delete on an outdated record.
- S16.3 sibling scan: a stale sibling is counted (conservative) with a WARN, not a refusal of the
  current instance. Never fold "unreadable" into "absent" (cf. CIU-62's S6.4a rule) — count it.
- CHANGES.md gains the missing consumer-action note for 20236e437 + d1eb98770 (instance ids change;
  regenerate every worktree; anything literal on the old id goes stale).

**Oracles.** (1) a worktree whose generated file lacks `schema_version` is removed by
`ciu worktree rm -y` with rc=0 and no network left behind; (2) with one such sibling present,
`ciu up` on another instance proceeds and the S16.3 count includes the sibling; (3) controlled
wrong implementation: treating the stale sibling as absent fails oracle (2)'s count assertion;
(4) `ciu up` on a pre-schema-2 file regenerates it, WARNs with old→new instance_id, and deploys;
(5) a current-schema file with a corrupt value still refuses (the repair is format migration, not a
blanket overwrite) — controlled wrong implementation: an unconditional overwrite passes (4) but
fails (5).

**Amendment (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11 and proposal rev 4.9):** v8 absorbs this as S4.1.2 (repair in place) with `ciu clean --identity` (S14.1.5; proposal N25), and the operator's 2026-10-02 ruling stands. One ordering to carry into the v7 build so the two lines do not diverge: SPEC-V8 repairs in place **only when no live container, network or volume carries the old id**; when some do, it refuses first, naming `ciu clean --identity <old>` (the derivation changed under this checkout) or `--move`/`--fresh` (another path), because Docker labels are immutable and a silently regenerated id orphans the old resources, which is exactly the D-645 fallout the Observed section cites. The proposed contract's "regenerates ... then proceeds" is amended to that ordering: regenerate and proceed when nothing is live under the old id; with live old-id resources WARN, refuse, and name the `clean --identity` remedy (`ciu worktree rm` still never refuses on an outdated record). The third bullet (the S16.3 sibling scan counts a stale sibling instead of refusing) is a **v7-only** fix: v8 has no instance count and no sibling scan (`max_concurrent_instances` is dropped, S14.6; D-647 #4). The id itself is unchanged by the cutover (the derivation is 7.15.1's, over the **physical** path, S4.1.1).

**Disposition (2026-10-04): FIXED; CIU-119 v7 work is included.** CIU distinguishes a recognized older generated-facts schema from current-schema corruption. It checks the old network and exact ownership labels before repair, refuses with `ciu clean --identity <old-id>` when old resources remain, and otherwise regenerates with an old-to-new warning. `clean --identity` removes resources by exact `ciu.instance`/checkout labels; S16.3 counts an unreadable sibling as a possible active instance. Tests cover safe repair, live old-id refusal, foreign-checkout collision, current-schema corruption, and exact-label cleanup. The release-time adoption note remains for the generated release section, per CHANGES.md's release process.

## CIU-116 — which infra a worktree instance reuses is a per-invocation CLI flag group, not a committed consumer declaration

Severity: Medium. Type: feature. Spec owner: S16.1, S16.1a (v8: S9.5 joins). Filed 2026-10-03 from dstdns (tooling-boundary pass, `dstdns/docs/proposals/TOOLING-BOUNDARY-2026-10.md` Q1).

**Observed (ciu 7.15.1).**
- Reusing a reference instance's infra from a new worktree takes four all-or-nothing flags on every `ciu worktree create`: `--shared-infra REF --shared-infra-services ... --shared-infra-ref-projects ... [--shared-infra-ref-services A=S]`, at `src/ciu/cli.py:1514-1521`, S16.1. The intent is then recorded per instance under `[ciu.instance.shared_infra]`.
- The answer to "which of my services may a worktree borrow, from which reference, under which compose project" is a property of the PROJECT. It is the same for every worktree of a given purpose. It is not a per-invocation choice.
- In dstdns it was never used. dstdns GUIDE §3.4b still leaves `--shared-infra-ref-projects <TBD>` "not filled in on purpose", because nobody could state the compose project name with confidence at the moment of typing a command.
- Instead dstdns runs Mode A, where worktrees are judged in main's runner (consumer workaround, D-362), and Mode B, where each worktree gets its own full infra (2-3 stacks host cap). Both are worse than declared reuse.

**Why ciu owns it.** ciu derives every name the flags ask the operator to type (compose project, container name, network). A committed declaration lets ciu validate the reuse graph once, at `ciu check`, instead of trusting a hand-typed string at create time.

**Proposed contract.**
- A committed table in the project's global defaults. Reference: an instance label or `primary`, the git family's primary checkout. Stack names, not compose project names: ciu derives the project.

```toml
[ciu.worktree.reuse.<preset>]
reference = "primary"
services  = ["vault", "consul", "redis"]
ref_services = { vault = "vault" }
```

- `ciu worktree create NAME --reuse <preset>` applies it. An optional `[ciu.worktree] default_reuse = "<preset>"` makes it the default, with `--no-reuse` to opt out. The four flags stay as an override that `ciu check` validates against the same graph.
- Liveness, the post-up join and rollback stay exactly as S16.1 specifies.

**Oracles.**
1. With a preset declared, `ciu worktree create w --reuse gate --json` records the same `[ciu.instance.shared_infra]` the four flags would have recorded. The ref projects are derived, never typed.
2. A preset naming a service the reference does not run refuses at create time, before any side effect.
3. `ciu check` on the primary reports a preset whose `services` are not provided by any reference stack.
4. Controlled wrong implementation: deriving the ref project from the stack directory basename instead of `engine.compose_project_name` must fail oracle 1 against dstdns's `infra/vault`.

**v8: absorb.** SPEC-V8 S9.5 moves joins into the operator-authored, per-instance `ciu.instance.toml` (`ciu instance add --join`). That is still per instance. v8 needs the project-level preset as well, e.g. `[instances.join_presets.<p>]` in `ciu.toml`, consumed by `instance init --join-preset`.

**Amendment (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11 and proposal rev 4.9):** the **v8: absorb** paragraph above is superseded: draft.8+ specifies the project-level preset. SPEC-V8 S9.5.1: `[ciu.instances.join_presets.<p>]` in `ciu.toml` with `reference` (`primary` or an instance label) and `services` (LogicalServices), `[ciu.instances] default_join_preset`, `ciu instance init --join-preset P | --no-join`; `ciu instance add --join` is withdrawn (S9.5.5, number retired). Differences from the v7 shape proposed here, to keep in view when building it: v8 has no `ref_services` alias map (a preset names LogicalServices and `ciu check` stage 12 refuses a name the reference does not provide, S9.5.9), and every preset service must declare `share` with a `tenant` hook so a joiner gets **its own namespace** inside the shared service (S5.2.5, S9.5.8–S9.5.10; D-651 Q9), which the v7 build, being v7 S16.1, does not have. The Observed section's "Mode A / Mode B" are the dstdns terms of that date: since D-666 a worktree runs its **own** test-runner (CIU-125) and borrows only what a preset names (vault), so Mode A, judging in main's runner, is retired. The v8.2 split (remote deployment) does not touch joins.

## CIU-117 — a linked worktree's `ciu bake`/`up` builds the SHARED image tag; isolation is a consumer render-layer edit

Severity: Medium. Type: feature. Spec owner: S8.x (bake), S17 (provenance). v8: S6.2, S17.6.1. Filed 2026-10-03 from dstdns.

**Observed.**
- Project-built images carry one tag for every instance of a project (dstdns: `image_tag = "latest"`, e.g. `tools/test-runner/ciu.defaults.toml.j2:17-19`).
- A linked worktree that changes app code or the runner's dependency closure, and bakes, overwrites the tag the primary instance runs. Main's next restart then picks up unreviewed code.
- dstdns's only defence is prose: GUIDE §3.2 "Images" says "override `image_tag` to `<handoff-id>` in the render-input layer". A Mode-B agent violated it despite the handoff forbidding it (dstdns memory `feedback-mode-b-agent-can-violate-own-tag-oracle`).
- This also blocks the "worktree may change its own test runtime" use case: a worktree cannot get its own runner image without a hand edit to tracked templates.

**Why ciu owns it.** ciu knows whether the checkout is the primary or a linked worktree (S16 records) and owns the tag at render and bake time. A consumer cannot express "the tag depends on the instance" except through Jinja on `ciu.instance_id`, which every consumer would re-invent.

**Proposed contract.**
- For project-built images (`build` declared), a linked worktree instance renders `image_tag` as `<declared>-<instance_id>` by default. Opt out per project with `[ciu.worktree] shared_image_tags = true`.
- `ciu bake` from a linked worktree refuses to write a tag that the primary's rendered config names, unless `--allow-shared-tag` is given.
- Pulled (vendor) images are untouched.
- `ciu status --json` reports each service's image reference, so a gate (run-gate RG-73 `image_from_ciu`) can follow it.

**Oracles.**
1. In a linked worktree, `ciu render` gives `dstdns/test-runner:latest-<id>`, and the primary still renders `:latest`.
2. `ciu bake` in the worktree leaves the image id of `:latest` unchanged.
3. With the opt-out set, the tags are equal and bake proceeds.
4. Controlled wrong implementation: suffixing pulled images too must fail a test that `postgres:16` is unchanged.

**v8: absorb.** No instance-scoping rule for project-built tags was found in SPEC-V8 draft.7 S6.2 or S17.6.1 (grep). The image map is per reference, so two instances building one reference collide exactly as in v7.

**Amendment (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11 and proposal rev 4.9):** the **v8: absorb** paragraph above is superseded: draft.8+ specifies it (proposal V8-35, N26). SPEC-V8 S6.2 and S17.6.1: a linked worktree's project-built reference is tagged `<declared tag>-<instance_id>`, the compose `image:` is injected with it, `image_from` names it (S16.4, S16.11.6), and `ciu build` refuses to tag, retag or push a tag the primary's image map names (`[S17.6] refusing to overwrite dstdns/test-runner:latest, which the primary names`). S17.6 stays in **8.0** under the v8.2 split (only releases and activation moved). Two differences, stated so the v7 build does not read as a disagreement: v8 has **no opt-out** (no `shared_image_tags`, no `--allow-shared-tag`; greenfield, AGENTS §4.1), so the opt-out of the proposed contract is a v7-line safety valve for existing adopters only; and `ciu status --json`'s image reference is, in v8, `ciu resolve --json` (S4.4.3). With D-666 this is also how a worktree changes its **own** runner's runtime without touching main's `:latest`.

**Amendment (2026-10-05; checked against SPEC-V8 draft.12): v8: absorb.**
S6.2 classifies project-built images from the `build` declaration and
S17.6.1 scopes each project-owned reference in a linked worktree to
`<declared tag>-<instance_id>`. Compose uses that reference, while the
primary retains the declared tag; v8 refuses to write any tag named by the
primary image map. The rule remains in v8.0. V7 exposes a per-project
`[ciu.worktree].shared_image_tags = true` safety valve for existing consumers
and a one-command `ciu bake --allow-shared-tag` escape hatch; neither is in
v8's contract. Pulled images remain unchanged in both lines.

**Disposition (2026-10-05): FIXED.** Linked-worktree Compose rendering now
adds the generated instance id only to image references whose Compose service
declares `build`; other services sharing the same reference receive the same
scoped reference, and pulled images remain unchanged. `ciu bake` reads the
resolved Buildx target/tag plan and scopes its output tags before building.
The primary keeps declared tags. Before writing, CIU resolves the primary
checkout's active image map and refuses a colliding scoped tag; failure to
resolve that map refuses instead of passing as empty. Project policy can opt
out with `shared_image_tags = true`; an individual bake can opt out with
`--allow-shared-tag`. A linked Git checkout with no resolvable CIU root and
generated identity refuses an unscoped Bake unless that explicit flag is
supplied. CIU-104 independently refuses an exact explicit container-name
collision unless Docker labels prove the same checkout, project, and service.

## CIU-118 — no supported way to name or exec into a service of ANY instance (the primary included); consumers re-derive container names from the rendered file

Severity: Medium. Type: feature. Spec owner: S16.6, S16.7 (v8: S4.4, S14.6.3). Related: CIU-113's "stack-scoped one-shot `exec`" product question; run-gate RG-70 is folded into this entry's `ciu exec` surface. Filed 2026-10-03 from dstdns.

**Observed.**
- `ciu worktree exec LOGICAL --target ALIAS` (S16.7) resolves a declared container and proves its mount. It works only for a `ready` managed worktree record and only for targets in `[ciu.worktree.exec_targets]`. Nothing covers the primary checkout, or a one-off "which container is service X of this instance".
- dstdns therefore carries its own copies:
  - `scripts/config_helper.py` (572 lines, 333 references): `container`/`containers`/`network`/`prefix`/`port`/`env` subcommands, rebuilding `{project_name}-{environment_tag}-{svc}` at `:151,180`. The `env` subcommand hardcodes `DOCKER_GATEWAY_IP=172.17.0.1` (`:557`).
  - Four more test-runner-name derivations (`scripts/schema-gate.sh:214-219`, the p1xx assay-schema scripts, `fresh-landscape-gate.sh:144-153`).
  - `scripts/admin-debug-exec.sh:29`, which still calls the retired `scripts/container-exec.py` and is broken.
  - `.vscode/{connect-devcontainer-network,collect-core-logs,otel-tail,show-otel-*}.sh`.
- Every copy breaks when ciu's naming or identity changes. ciu 7.15's base36 instance id (vbpub@d1eb98770) silently invalidated `p129-assay-schema.sh:34-39`, which re-implements the id hash.

**Why ciu owns it.** It is the only component that forms these names (S7.7/S7.8). A query surface makes the derivation a data contract instead of an algorithm consumers copy.

**Proposed contract.**
- `ciu resolve [--root-folder P] [--stack S] [--service X] --json` returns `container_name`, `compose_project`, `network`, `image`, `internal_host`/`port` for one or all services of THIS instance, from the rendered config. Read-only, with no docker call unless `--live` (which adds state and health).
- `ciu exec [--root-folder P] <stack>[:<service>] -- ARGV...` runs in that one running container. It follows S16.7's rules (exact labels, exactly one container, no implicit `up`, mount proof when the declared target requires it) for every instance, the primary included.
- `ciu network attach-self` replaces hand-rolled devcontainer network joins, generalizing `_connect_devcontainer_to_network`.

**Oracles.**
1. `ciu resolve --service test_runner --json` in dstdns main returns the same container name `docker ps` shows. After a ciu identity change it still matches with no consumer edit.
2. `ciu exec tools/test-runner -- true` returns 0 in the primary and in a worktree, each hitting its own container.
3. Zero or two matching containers refuse.
4. Controlled wrong implementation: resolving by name substring must fail a fixture with `test-runner` and `test-runner-ui`.

**v8: absorb.** v8 makes identities data (`[resolved.identities]`, S4.4), which settles naming. `ciu instance exec --env` (S14.6.3) covers gate environments only, so a generic service exec is still missing.

**Amendment (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11 and proposal rev 4.9):** the **v8: absorb** paragraph above is superseded: draft.8+ specifies both verbs (proposal V8-34, N26). `ciu resolve [--realization r] [--service s] [--live] --json` (identities as data, S4.4.3, and the two lock keys, S14.4.7) and `ciu exec <realization>[:<svc>] -- <cmd>` (the primary included, after the mount proof S16.4.3) are S18; the v7 `--stack S` / `<stack>[:<service>]` selectors are v8's realization names. `ciu instance exec --env` is **withdrawn** (S14.6.3), replaced by `ciu gate exec [--env E] -- <cmd>`; the "covers gate environments only" gap is closed. `ciu network attach-self` has no v8 verb: S14.1.4 and `[ciu] auto_connect_network` (S3.4.7) cover CIU's own container; a devcontainer joining an instance network by hand stays an open v8 question. The v8.2 split does not touch these verbs.

**Disposition (2026-10-04): CIU v7 API FIXED; RG-70 folded here.** `ciu resolve --json` returns exact rendered service identities in a v8-shaped `resolved.identities` object and is read-only unless `--live` is requested. Repeated `--profile` options select the exact profile composition for optional stacks; no profile is inferred or silently substituted. `ciu exec` requires one exact already-running service and passes argv without a shell, returning the child status; terminal use requests Docker's interactive terminal, while scripts and pipes remain non-interactive. Declared worktree targets keep the mount proof. This is the canonical direct-command path into a worktree's test-runner, so RG-70 adds no second command surface; run-gate continues to own declared lanes and gate budgets. The dstdns host, editor, and admin-debug caller migrations ship with the consumer change; host scripts read generated environment facts through `ciu env print`, replacing the duplicate `scripts/ciu-env.sh`. Legacy live-test fixtures remain in `ConfigHelper` because the test-runner image does not contain the CIU CLI. Tests cover exact service filtering, optional-profile selection, no Docker/no writes, exact Docker labels, ambiguous matches, terminal allocation, and exit propagation.

## CIU-136 — service-discovery gaps in `ciu resolve` (original CIU-118 follow-up)

Severity: Medium. Type: feature. Filed 2026-10-13 by assigning an id to the open follow-up from nyxloom NL-38. The CIU-118 row remains FIXED for the shipped v7 `ciu resolve`/`ciu exec` API; this entry tracks only the gaps below. The former issue-id collision with `cmru-wave-2026-10` is cleared because that branch is merged and released.

A "service discovery query" was proposed as a new verb (`ciu resolve <stack>[.<service>]` printing container, compose project, networks, aliases and URLs, with `--json`, non-zero when not running). `ciu resolve` already exists (this entry, ciu 7.15.3; SPEC-V8 S18 / `SPEC-V8.md:744`, S4.4.3 at `:200`), so this is an extension of it, not a new item. Checked 2026-10-07 on the live nyxloom checkout (`eval "$(ciu env print)"` first; without it `ciu resolve` stops with "Missing required environment values"):

- **What the output has today** (`ciu/src/ciu/deploy.py` `resolve_identities`, row built at `:612-635`): `compose_key`, `compose_project`, `container_name`, `hostname`, `image`, `network`, `internal_host`, `port`, and `live` with `--live` (`:636`). For `mattermost`: `compose_project = nyxloom-3oqua1-mattermost`, `container_name = nyxloom-3oqua1-mattermost` (correct).
- **Gap 1, `network` is the instance network, not what the service is attached to.** It is `deploy.network_name` or the facts `network` (`deploy.py:481`; value `nyxloom-cmqemn-3oqua1-network`), but the live mattermost container is attached to `nyxloom-3oqua1-mattermost_internal` and `ingress_public` only (`docker inspect`). A stack that declares its own `networks:` (mattermost, `nyxloom/mattermost/ciu.compose.yml.j2:362-370`) is therefore described by a network it is not on.
- **Gap 2, no aliases and no URLs.** `internal_host`/`port` come only from `topology` and are `null` for mattermost. Nothing reports the DNS aliases (live: `nyxloom-3oqua1-mattermost`, `mattermost`, on both attached networks), the internal URL (`http://<alias>:8065`) or a published URL. Consumers rebuild them.
- **Gap 3, "not running" is not an exit status.** `ciu resolve --profile default --stack nyxloomd --live --json` (stack stopped) printed `live.state = "absent"` and exited 0. A caller that needs "refuse when down" must parse JSON.
- **Gap 4 (observed, cause not investigated): selection.** With the primed environment, bare `ciu resolve --json` in `/workspaces/vbpub/nyxloom` returned `identities: {}` and `--stack mattermost` was refused ("not in the current deploy selection") although `ciu.global.toml` lists `mattermost` in `[deploy.profiles.default]`; adding `--profile default` returned both stacks. Check whether an unprimed or ambient selection is the cause.

**Proposed extension (v7, then S18 in v8).**
- Each service row gains `networks` (every network the rendered compose attaches the service to, with the aliases compose will give it; with `--live`, what `docker inspect` reports) and `urls` (`internal`: `http://<service alias>:<port>` on the stack's private network; `published`: only when the service publishes a port or a routed host). `network` stays for compatibility.
  - **Port source.** ciu derives the port from the rendered service's own `expose:` and `ports:` entries (for mattermost, the single `expose:` entry at the mattermost stack's `ciu.compose.yml.j2:332-333`, which the template fills from `mattermost.app.port`; that template declares no `ports:`). It never reads the port from `topology` (null today) and never guesses.
  - **Ambiguity rule.** With zero or several exposed ports for the service, `urls` is omitted for that row (and the row says why), rather than picking one.
- A flag `--require-running` makes `--live` exit with a dedicated non-zero code when no container of the selected service is running, and prints nothing but an error naming the compose project. Proposed code: 3 (only exit 0 was measured here; the implementer confirms 3 is free against ciu's exit-code list before fixing it).
- v8: `SPEC-V8.md:464` already injects the service `compose_key` and `container_name` as aliases on the instance network, and S4.3.1 (`:189`) requires them unique there; the follow-up should state the alias list in the S18 row so consumers need not know that rule.

**Oracles.** (1) For nyxloom/mattermost, `networks` lists `nyxloom-<id>-mattermost_internal` with aliases containing `mattermost`, and `urls.internal` is `http://mattermost:8065` (port taken from the service's single `expose:` entry), with no consumer edit after an identity change. (2) A service with zero exposed ports, and one with two, each yield a row with no `urls` and a stated reason; neither gets a guessed port. (3) `--live --require-running` on the stopped `nyxloomd` stack exits with the dedicated code. (4) Controlled wrong implementation: reporting only the instance network must fail (1); reading the port from `topology` (null) or defaulting to 80 must fail (1) and (2).

**Consumers (cross-reference).**
- nyxloom `NL-38` (`nyxloom/nyxloom-trove/backlog/NL-38-*.md`, "Design (controller ruling 2026-10-07)"): the intake bridge must resolve the mattermost container and base URL at runtime instead of reading literals from `nyxloom.toml`.
- `nyxloom/mattermost/tools/mm_reachability.py`: today derives the same facts itself. It reads the gitignored rendered `mattermost/ciu.toml` (`load_config`, `:190-201`), builds `container = f"{container_prefix}-{app.name}"` (`:331`), `internal_base = http://{container}:{port}` and `external_base = https://{public_host}` when `expose_public` (`:335-336`), and gets networks from `docker inspect` (`:344-347`) plus whether its own host is on one of them (`:366` onward). Because it never reads `nyxloom.toml`, it could not detect the NL-38 drift; it should consume `ciu resolve --json` (rows above) and compare against the bridge's resolved values.

## CIU-119 — the instance-id derivation changed in 7.15 while SPEC-V8 still specifies the old one, and consumers that re-derive it break silently

Severity: Medium. Type: spec correction. Spec owner: S3.1c (v7), SPEC-V8 S4.1.1. Related: CIU-115 (repair-in-place of outdated records), CIU-105 (the operator's 8-hex note). Filed 2026-10-03 from dstdns (D-645).

**Observed.**
- vbpub@d1eb98770 (7.15.x) moved the id to a base36 derivation: dstdns main went from `98535c` to `hox0ju`.
- SPEC-V8 draft.7 S4.1.1 still says "the first 6 hex characters of SHA-256 over the checkout's physical absolute path". The proposal (§4.1.4), the demo and the spec examples all use `dstdns-98535c-*`. SPEC-V8's own consumer-input table (line ~840) records an operator note proposing 8 hex.
- Unless v8 adopts the v7.15 derivation verbatim, the v7→v8 cutover changes every instance id a second time. Every literal or re-derived id goes stale, and every named volume orphans (v8 S4.1.2: named volumes cannot follow an id change). This is the D-645 fallout again: 32 stopped containers and 3 volumes of the retired identity had to be removed with raw `docker rm`, because `ciu clean` cannot address a retired identity.
- dstdns found one consumer re-derivation: `scripts/p129-assay-schema.sh:34-39` (`sha256(path)[:6]`), now wrong.

**Proposed contract.**
- (1) Decide the derivation once and state it in both specs. Recommended: v8 adopts v7.15's derivation unchanged, so the cutover is identity-neutral.
- (2) State in both specs that the derivation is NOT a consumer contract. Consumers read the record (`ciu env print`, CIU-118's `ciu resolve`).
- (3) Any future derivation change ships with CIU-115's repair-in-place plus a `ciu clean --identity <old-id>` path that can remove the resources of a retired identity by label.
- (4) Replace the `98535c` examples in the v8 set.

**Oracles.**
1. A v8 `instance init` in a checkout whose v7.15 record says `hox0ju` derives `hox0ju`.
2. After a derivation change, `ciu clean --identity <old>` removes only resources labelled with the old id.
3. Controlled wrong implementation: a v8 using SHA-256 hex must fail oracle 1.

**v8: absorb** (spec correction, S4.1.1).

**Amendment (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11 and proposal rev 4.9):** the spec correction asked for here is **done in SPEC-V8**: S4.1.1 adopts 7.15.1's `workspace_id_for_path` verbatim over the **physical** path (the path the Docker daemon sees, proven by S4.1.4's sentinel), so the cutover is identity-neutral (Appendix A step 1) and contract (1) holds; S4.1.1 states that the derivation is not a consumer contract and points consumers at `ciu env print` and `ciu resolve --json` ((2), CIU-118); S14.1.5 is `ciu clean --identity <old>` ((3), proposal N25); the examples use `<instance_id>` ((4)); oracles 1-3 are acceptance rows. What remains open is the **v7 half** of (3) (`ciu clean --identity` on ciu 7), tracked by N25. The v8.2 split does not touch identity: the release halves of S4.1.2/S4.1.4 moved, the checkout derivation did not.

**Disposition (2026-10-04): FIXED on the v7 line with CIU-115.** SPEC-V8 already uses the v7 physical-path base36 derivation; this package adds the missing v7 `ciu clean --identity <old-id>` implementation needed to retire resources from an old id without re-deriving the identity in consumers.

## CIU-122 — `ciu host enroll --replace` destroys the active key before the new one is proven, the enrollment key aliases the S14.3a host-secret store, and concurrent enrollments lose each other's writes

Severity: High (credential loss; silent aliasing of a secret path). Type: bugfix. Spec owner: `docs/SPEC.md` S14.7 (v7), S14.3a; v8 form SPEC-V8 S7.2.4. Filed 2026-10-03 from the v8 round-4 third-party review (T4-06) by the v8 spec writer (dstdns D-658). Related: CIU-93 (the feature), CIU-99, cmru KI-24. v8: the rewritten contract is SPEC-V8 draft.9 S7.2.4 and `docs/CIU-HOST-ENROLLMENT-PROPOSAL.md` rev 3 §11; this entry is the **v7 line's** shipped defect.

**Observed (source, `src/ciu/host_enroll.py`).**
- `enroll_step1` with `replace=True` calls `generate_key_pair(repo_root, name, …)` at the same `key_paths(repo_root, name)` as the active key (`:221`). The old private key is overwritten at step 1. If the admin's console command is mistyped or never run, the old public key stays authorized on the target and the only private key that could log in is gone; `--abort` then removes the new pair as well.
- The key lives at `<repo>/.ciu/secrets/hosts/<name>/ssh_key` (`KEY_ENTRY`, `:52-64`), exactly the path S14.3a assigns to a host-scoped secret entry named `ssh_key` (`ssh_key = "GEN_LOCAL:…"`). A project already using that valid S14 path has its secret bytes overwritten by an OpenSSH private key, and the converse.
- Nothing serializes two enrollments: the inventory read-modify-write and the key generation take no lock, so two controllers (or two shells) enrolling different names concurrently can drop one row.

**Why ciu owns it.** The verb, the key path and the inventory writer are ciu's.

**Proposed contract.**
- Every attempt creates a random **pending generation** under an enrollment-specific directory outside the S14.3a store namespace; the active key and row stay untouched until target authorization and an exact-version proof (CIU-123) succeed, then one atomic switch; `--abort` removes only the named pending generation; the old generation is retained until an explicit `--revoke-old`.
- A no-follow file lock around key-generation state and the inventory update; temp file, `fsync`, atomic rename, generation compare.

**Oracles.** A failed step 2 leaves the active key and row byte-identical; `--abort` removes only the named pending generation; an existing `ssh_key` host secret is not touched by enrollment; two concurrent enrollments of different names both rows present; a controlled wrong implementation that regenerates at the active path fails the first oracle.

**Amendment (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11 and proposal rev 4.9):** scheduling, not design: the v8 form of this contract (SPEC-V8 S7.2.4, proposal V8-29) is part of **v8.2**, after v8.1 admission (D-666), so this entry describes the **v7 line's shipped defect**, which matters for repos that have not cut over: after a repo's 8.0 cutover remote deployment and enrollment are unavailable until v8.2 and there is no `ciu7` bridge (dstdns D-667); the references above to "draft.9 S7.2.4" and "enrollment proposal rev 3 §11" are draft.11 S7.2.4 (tagged v8.2) and rev 4 §11. The proposed contract is unchanged and matches draft.11 (pending generations, atomic promotion, `--revoke-old`, no-follow locks).

**Moved here from cmru KI-50 (2026-10, cmru program O4, package W1-CIU-ENROLL): the installer-side half.** The enrollment code (`get.py enroll`) is now ciu-owned: `ciu/installer/enroll.py`, inlined into `ciu/get.py` by cmru's `[project.installer] extensions`. The move was verbatim; the defect below is unchanged and still open. Evidence as filed (2026-10-03, v8 round-4 third-party review T4-08, filed by the v8 spec writer, dstdns D-658; severity High; related KI-24, KI-25, cmru KI-49 now in CIU-123, CIU-93, SPEC-V8 draft.9 S7.2.4):

> **cmru KI-50 — `get.py enroll` mutates root-trusted `authorized_keys` through attacker-controllable paths and an unvalidated `--from` pattern.**
>
> **Observed (source, then `get.py.tmpl:1066-1135`, now `ciu/installer/enroll.py` `_enroll_install_key` / `_build_key_line`).** The subcommand resolves the user, then `ssh_dir.mkdir(parents=True, exist_ok=True)`, `os.chmod(ssh_dir, 0o700)`, `os.chown(ssh_dir, …)`, reads `authorized_keys` as text and later `os.chmod`/`os.chown`s it. It does not validate the passwd record's home, shell or uid, does not open through directory descriptors or refuse symlinks, non-regular files or extra links, takes no lock against `sshd` or a concurrent enrollment, and rewrites the file without a verified atomic transaction. `--from PATTERN` is placed into an OpenSSH option string (`from="…"`) with no accepted grammar and no refusal of quotes, backslashes or CR/LF. A pre-existing deploy user whose `~/.ssh/authorized_keys` is a symlink to `/root/.ssh/authorized_keys` has root's file chowned and appended to.
>
> **Proposed contract.** Resolve the user through the account database and validate home, uid/gid and shell; walk home, `.ssh` and `authorized_keys` with no-follow directory descriptors and require the expected owner, type and link count (refuse, never repair); lock a dedicated file in the verified `.ssh`, parse the records, write a complete temporary file preserving unrelated bytes, `fsync`, rename atomically, `fsync` the directory; append at most once under that lock; serialize the record, never concatenate; accept `--from` only against a closed grammar (addresses, CIDRs, label patterns with `*`/`?`, each optionally negated) and refuse quotes, backslashes, whitespace and CR/LF; shell-quote every printed argument.
>
> **Oracles.** A symlinked, hard-linked or FIFO `authorized_keys` and a foreign-owned `.ssh` are refused with the target untouched; a concurrent second enrollment leaves one key line; a pre-existing unrelated key and comment survive byte-for-byte; a `--from` value with a quote, CR or LF is refused before anything is written; a controlled wrong implementation that follows the symlink fails the first oracle.

The moved tests (`ciu/tests/tests/test_getpy_enroll.py`) and the bare-host container lane (`ciu/run-gate.toml` `[lanes.enroll]`) are the oracle base for this fix; cmru's `EXTENSION_API` contract limits the fragment to the documented template names.

## CIU-123 — `ciu host enroll` step 2 proves only that *some* `ciu version` exits zero; the printed command does not pin the installed release; the `known_host` grammar contradicts the transport; the no-fingerprint path trusts the scan

Severity: High (the trust path of a root-level install). Type: bugfix. Spec owner: `docs/SPEC.md` S14.7 (v7); v8 SPEC-V8 S7.2.4. Filed 2026-10-03 from the v8 round-4 third-party review (T4-05, T4-07 host half, T4-10) by the v8 spec writer (dstdns D-658). Related: CIU-93, CIU-99 (asset resolution; a different defect), cmru KI-49/KI-50.

**Observed (source).**
- `host_enroll.py:411` runs `exec_fn(host_cfg, ["ciu", "version"], …)` and accepts any zero exit: a stale, newer, PATH-shadowing or different `ciu` satisfies step 2, and no version, line or API is compared.
- The printed one-liner pins the `get.py` URL but not the installed release: cmru's `get.py` resolves `latest` when `--version` does not reach the install path (`get.py.tmpl:1195-1205`, `:1262`), so a release published between printing and running is installed.
- `known_host`: v7 S14.4c says the entry must contain `[host]:port`, while `transport_ssh._known_hosts_file` (`:77-88`) prepends the host token itself; following both yields two host tokens and a failed pin.
- Step 2 without `--fingerprint` asks a TTY to confirm fingerprints produced by the same unauthenticated network path (no second channel).

**Proposed contract.** The printed command carries `--version ciu-v<version>` and a mode-0600 download whose SHA-256 is checked before it runs, the digest and the manifest key being printed by ciu from the wheel's own `ciu/enroll_trust.json` (dstdns D-661; the operator supplies neither); step 2 invokes the installer-reported **absolute** launcher with `version --json` and compares exact version, line and API versions (a wrong-version and a PATH-shadow binary must fail); `known_host` is the key only, a value carrying a host token is refused; `--fingerprint` is required and typed, scan-and-confirm only under `CIU_SSH_INSECURE_TOFU=1`, labelled "no second channel".

**Oracles.** A controlled wrong-version `ciu` and a PATH-shadowing `ciu` both fail step 2; a printed command without `--version` fails a lint test; a `known_host` with a host token is refused; step 2 without `--fingerprint` and without the env opt-in is refused.

**Amendment (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11 and proposal rev 4.9):** scheduling only (see CIU-122): the v8 form is v8.2; this is the v7 line's defect and its contract names the D-661 trust root (the controller's wheel, `ciu/enroll_trust.json`), which draft.11 S7.2.4 states identically. cmru KI-49 must record the installer digest and manifest key into package data before any ciu release carries an enrollment trust entry; a release whose `get.py enroll` is unverified has no entry (R3-07).

**Moved here from cmru KI-49 (2026-10, cmru program O4, package W1-CIU-ENROLL): the installer-side half.** `get.py enroll` is now ciu-owned (`ciu/installer/enroll.py`, inlined into `ciu/get.py` via cmru's installer extensions); the move was verbatim and the defect below is unchanged and open. Evidence as filed (2026-10-03, v8 round-4 third-party review T4-05/T4-07, filed by the v8 spec writer, dstdns D-658; severity High; related KI-24, CIU-93, CIU-122, SPEC-V8 draft.9 S7.2.4, `ciu/docs/CIU-HOST-ENROLLMENT-PROPOSAL.md` rev 4 §11):

> **cmru KI-49 — `get.py enroll` runs unauthenticated as root: the installer is not verified before it executes, minisign is skipped without a key, and the install is not pinned to the requested release.**
>
> **Observed (source, then `src/cmru/templates/get.py.tmpl`).**
> - `curl … | sudo python3 -` gives the downloaded bytes root execution authority. The SHA-256 sidecar and the optional minisign check run **inside** those bytes and cover the later bundle, not the verifier itself (`download_and_verify`, template `:491-525`; this function stays in cmru's generic template).
> - `--manifest-pubkey` absent → "skipping minisign verification" (template `:522-524`): an unsigned install proceeds.
> - `--version` is optional; without it `resolve_latest_tag` runs (template `:1195-1205`, `:1262`), so the printed version-pinned URL authenticates neither the selected wheel nor the installed result. `_install_wheels` installs into a private venv and the subcommand defines no stable launcher path.
>
> **Proposed contract.** `enroll` requires `--version`, and requires `--manifest-pubkey` and refuses an absent signature; the installer's own digest is verified by the caller **before** execution (trust root ruled in dstdns D-661: the controller's installed ciu wheel carries the digest of that version's committed `get.py` and the release's manifest public key in `ciu/enroll_trust.json`; so `cmru release` must render and hash `get.py` and record the digest and the manifest public key into the project's package data **before the wheel is built**, and the `[project.installer]` table must name the file it writes); the subcommand reports the absolute launcher path (`<install_dir_system>/bin/ciu`) that ciu's step 2 invokes; prerequisite failures are raised before any payload fetch.
>
> **Oracles.** `enroll` without `--version` or without a signature refuses and installs nothing; a tampered `get.py` fails the caller's digest check before `sudo python3` runs; a published newer release does not change the installed version; a controlled wrong implementation that resolves `latest` fails the third; the reported launcher path exists and reports the pinned version.

Split of ownership after the move: the generic installer's signature/digest/pinning behaviour (the first two Observed bullets) is cmru's installer-hardening package (W1-INSTALLER, GETPY-REDESIGN R1/R4); the `enroll`-specific requirements (mandatory `--version`/`--manifest-pubkey`, launcher path report) are this entry's, implemented in `ciu/installer/enroll.py`.

## CIU-124 — `ciu up --dir <stack>` rejects `--deploy`/`--healthcheck`, though `ciu up --help` lists them as actions of every `ciu up`

Severity: Medium (the documented form fails with a usage error; consumers' docs and CI copy it). Type: bugfix. Spec owner: `docs/SPEC.md` S10.2 (actions) / single-stack mode. Filed 2026-10-03 from dstdns P237 (implementer escalation; controller verified on ciu 7.15.1). Related: CIU-68 (auto health gate).

**Observed.** `ciu up --dir tools/admin-debug --deploy --healthcheck -y` → `ciu: error: unrecognized arguments: --deploy --healthcheck`; same for either flag alone. `ciu up --help` (7.15.1) presents "Actions (S10.2) — with none of these, `ciu up` runs --deploy: --deploy / --healthcheck / --check" above the mode-specific sections, so a reader takes them as valid in every mode. The actions are defined only on the profile/multi-stack parser (`deploy.py:4749-4792`); single-stack mode routes to the engine parser, which has neither. dstdns `AGENTS.md` §5 carried `ciu up --dir applications/controller --deploy --healthcheck` as its one-service example for weeks — evidence the help text misleads.

**Proposed contract.** Either (a) single-stack mode accepts `--deploy` (no-op: deploying is its only action) and `--healthcheck` (runs the S7.7 gate for that one stack after start), or (b) the help text moves the Actions block under profile mode and single-stack mode refuses them with a message naming the valid form. (a) is preferred: the same command line works in both modes and the health gate is useful per stack.

**Oracles.** `ciu up --dir <stack> --deploy --healthcheck --dry-run -y` exits 0 and, without `--dry-run`, runs the health gate for that stack (a stack whose healthcheck fails makes the command fail); a controlled wrong implementation that accepts and ignores `--healthcheck` is caught by the failing-health row; `ciu up --help` lists only flags each mode accepts (a test parses the help and the parsers and compares).
**Amendment (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11 and proposal rev 4.9):** v8 has no such defect: `ciu up` has one action (the deploy, whose wave gates and acceptance are S8.5; `ciu check` runs automatically before it, S15), so there is no `--deploy`/`--healthcheck`/`--check`, and one Realization is selected with the global flag `--realization r` (S18), not `--dir`. The entry is therefore a **v7-line** fix, with (a) preferred as written. dstdns's per-worktree recipe (D-666, P241) starts a worktree's own runner with `ciu up --dir tools/test-runner` and must spell it without the action flags until this lands.

**Disposition (2026-10-04): FIXED with CIU-125.** The profile and single-stack parsers share the `--deploy`/`--healthcheck` parent; the single-stack gate runs only after that stack starts and is skipped during dry-run. The help/parser comparison and failing-health behavior have regression coverage.

## CIU-125 — `ciu worktree create` prepares an instance but never starts the project's own test environment, and `ciu worktree up` can only start the whole default deploy set: which stacks a worktree brings up is a hand-typed command, not a committed declaration

Severity: Medium. Type: feature. Spec owner: v7 S16 (worktree lifecycle, S16.1 `create`, `worktree up`); v8 S14.6 / S18 (`instance init`; proposed addition, below). Filed 2026-10-03 from dstdns D-666. Checked first: CIU-116 (a committed *reuse* preset; this is the committed *own-environment* declaration), CIU-124 (`ciu up --dir` flags), SPEC-V8 draft.11 S9.5, S14.6, S18, and ciu's CHANGES.md (no `--up`, no `up` list).

**Why now.** D-666: a worktree contains its own test-runner and **ciu has to start it there**; `ciu worktree` creates a unique instance id for exactly that purpose, and there is no reason to judge a worktree in main's runner (the retired Mode A). dstdns GUIDE §3.4 prescribes `ciu worktree create`, then `ciu up --dir tools/test-runner` inside the worktree, then `run-gate <lane> --worktree <wt>`, then teardown. The middle step is a command an agent types from prose in three documents.

**Observed (ciu 7.15.1; source).**
- `worktree.create` is documented as "Deploy is deliberately NOT performed: `create` prepares an instance" (`worktree.py` ~3651). `emit_record` prints `next: cd <ciu root> && ciu up`.
- `ciu worktree up LOGICAL` (`up_instance`, `worktree.py` ~3162) runs `ciu up` in the instance's CIU root: the project's **whole default deploy set**. It takes no stack and no profile (`cli.py` `p_up` has only `logical_name`), though `ciu up --dir <stack>` single-stack mode exists. A project whose worktree needs one stack (dstdns: `tools/test-runner`) cannot say so, and starting the full stack in every worktree is what the host cap (2-3 stacks) forbids.
- The create-time kwarg `profile` exists on `create` but has no CLI flag, and nothing commits it.

**Checked against v8: a gap in both lines.** SPEC-V8 `ciu instance init [--layout L] [--bundles …] [--join-preset P | --no-join]` (S14.1.1, S18) initializes an *existing* checkout; it writes the instance file and does not deploy. `bundles` in `ciu.instance.toml` is the operator's, per instance, never committed, so what a fresh worktree instance brings up is again typed. Join presets (S9.5.1) cover *borrowing* another instance's infrastructure (with a tenant namespace each), not *starting one's own*. `ciu up --bundles test` starts a declared bundle only if the operator types it. And no v8 verb **creates** the linked worktree: S18 keeps `ciu worktree …` only as an alias for one release. The v8.2 split (remote deployment) does not touch any of this.

**Proposed contract (v7), as ruled (D-667): the bundles are declared in v7 config.** v7's word for a set of stacks that deploy together is a profile (`[deploy.profiles]`, which `ciu migrate` turns into v8 bundles, Appendix A step 2). The declared profiles are one selection and must be passed together in one `ciu up`; separate calls break cross-profile preflights such as dstdns's `db` requirement for `core`.
- A committed list in the project's global defaults: `[ciu.worktree] up = ["<profile>", …]` (profile names), validated by `ciu check` (each must exist), started in the profiles' own dependency order.
- `ciu worktree create NAME --up` runs, after the instance is created, the new `worktree up` below. `ciu worktree up LOGICAL` starts the **declared** profiles when `[ciu.worktree] up` is set in ONE invocation (`ciu up --profile <a> --profile <b> … --deploy --healthcheck`; one profile may hold one stack, e.g. the test-runner), so cross-profile preflights see the full selection; else the whole default deploy set as today; `--all` forces the whole set. Without `--up`, `create` deploys nothing (unchanged). This avoids `ciu up --dir` and so CIU-124.
- `ciu worktree rm` tears down what `up` started (unchanged: it removes by label).

**v8 mapping (ruled D-667: in 8.0).** SPEC-V8 S14.1.6 (applies to **linked worktrees only**: the primary checkout keeps its full default set, as the setting is the worktree's own environment; the v7 `[ciu.worktree] up` likewise applies to worktree creation only): `[ciu.instances] default_bundles` (closed key, S14.6; the profiles above become bundles) is written into `[ciu.instance] bundles` of a new instance file when `--bundles` is not given, and `ciu instance init --up` runs `ciu up` for the selection after init has released the instance lock (an `up` failure keeps the instance); stage 4 refuses an undeclared bundle name; Appendix E `instances_keys`; proposal V8-39 and N30. v8 specifies no verb that creates the linked worktree (S18 keeps `ciu worktree …` only as a one-release alias), so in v8 `instance init --up` is the single step in a worktree created by git or nyxloom.

**Oracles.**
1. With dstdns's `[ciu.worktree] up = ["core", "db", "test"]` (where `db` requires `core` and `test` holds the test-runner), `ciu worktree create w --up` passes all three profiles in one deploy invocation, leaves exactly their selected containers running, every one labelled with w's own `ciu.instance`, and no other stack's. A split-per-profile implementation fails the database preflight oracle.
2. Without `--up`, nothing runs (today's behaviour).
3. An `up` entry that is not a declared profile refuses at `ciu check` before any side effect.
4. A failing health gate makes `create --up` exit non-zero but keeps the worktree, and the error names `ciu worktree up`.
5. `ciu worktree up w` with the list declared starts only the list; with `--all` the whole default set.
6. Controlled wrong implementation: starting the whole default deploy set whenever `--up` is given fails oracle 1.
7. v8 (SPEC-V8 S14.1.6): `ciu instance init --up` in a fresh worktree with `default_bundles = ["test"]` starts the `test` bundle's services and nothing else; `--bundles all` overrides it; an undeclared name fails stage 4.

**Related:** CIU-116, CIU-124, run-gate RG-79 (the refusal that tells an agent to run this), RG-80, dstdns P241 (the validated end-to-end recipe), proposal row N30.

**Disposition (2026-10-04): FIXED.** `[ciu.worktree].up` is validated by `ciu check`; `create --up` prepares then starts all declared profiles in one `ciu up --profile … --deploy --healthcheck` call, preserving cross-profile preflight. The dstdns consumer example uses `core`, `db`, and `test` together. Startup failure keeps the created worktree and names the `worktree up` retry. Docs show `ciu worktree create NAME --up`.

## CIU-126 — CIU rejects its own valid rootless worktree record, and one unreadable sibling blocks unrelated lifecycle verbs

Severity: Medium. Type: bugfix. Spec owner: v7 S16 (worktree lifecycle and registry); v8 check: SPEC-V8 S14.1.1, S14.7 and S16.11. Filed 2026-10-04 from the vbpub worktree incident; related: CIU-112, CIU-115.

**Observed.** `create()` deliberately writes a `ready` CIU worktree record with `runtime = {instance_id = null, network = null}` when the selected Git family has no CIU root marker (`src/ciu/worktree.py:3595-3601`; the comment says a generic Git worktree is valid without a CIU root). The reader `_record_from_dict` rejects every ready record with a null runtime identity (`:424`). Those rules landed separately: the refusal predates the generic-worktree writer, so current CIU writes a record it then cannot read. In vbpub's `dstdns`/vbpub family, the root has no `ciu.global.defaults.toml.j2`; the `.worktrees/rg55-p1-r2-20261003/ciu.worktree-instance.json` record is this exact CIU-written form. It is the only null-identity record among 15 siblings.

**Why the family scan is wrong.** `list_instance_records()` is used by create, list, remove, lease, and branch-hygiene paths. A single unreadable or inconsistent sibling currently prevents unrelated work. A null identity cannot collide with a runtime id or network. A record that cannot be parsed is conservatively counted and warned about; it refuses only when its logical name or checkout path is the target being allocated or removed. `rm` must not refuse because a different sibling is corrupt.

**Contract.** Keep the on-disk record format unchanged for older CIU readers sharing the family. The reader accepts `ready` with both runtime values null only when the record checkout's own CIU root marker (`ciu.global.defaults.toml.j2`) is absent; the marker is a filesystem fact, not a deduction from missing data. If the marker exists, a ready record with a null identity still refuses. Parse and cross-check each registered sibling independently. Warn and count each unreadable/inconsistent sibling, continue with readable siblings, protect untrusted branches from Git-only pruning, and refuse only when the requested logical name or checkout path is implicated. Rootless managed worktree removal skips CIU cleanup and lease release, then removes the Git worktree through the shared lifecycle adapter.

**Oracles.** (1) Two consecutive `ciu worktree create` calls succeed in a rootless Git family, and every state `create()` writes round-trips through `read_instance_record()` in rootless and CIU-root families. (2) A corrupt unrelated sibling produces a warning and does not block create, list, lease, branches, reap survey, or removal of a different valid worktree. (3) A corrupt record naming the requested logical identity or occupying the requested checkout path refuses before that target is changed. (4) A CIU-root ready record with both runtime values null remains rejected; controlled wrong implementation: accepting null identity for every ready record fails this oracle. (5) Reap does not treat a rootless ready record as an unresolved possible owner of CIU-labelled resources.

**v8: n/a for the v7 format bug.** SPEC-V8 S14.1.1/S14.7 writes lifecycle state only for linked CIU instances, while S16.11 defines gate-only zero-instance projects with no instance record. A rootless Git worktree has no CIU instance to initialize, so v8 does not write this v7 record shape. Preserve the general reader rule: only trust explicit, readable lifecycle facts; never infer an identity from null fields.

**Bootstrap and acceptance.** Package 0 cannot use the broken `ciu worktree create` to make its own checkout, so a plain `git worktree add` is the authorized bootstrap. Keep the vbpub `.worktrees/rg55-p1-r2-20261003/ciu.worktree-instance.json` record unchanged. The acceptance command is `ciu worktree create` in the vbpub family with that sibling still present and untouched. RG-47/65 is merged; from this checkout's repository root, run `./ciu/run-gate.py ciu --worktree "$PWD"`. This follows the runner symlink in the CIU project and names the repository root as the selected worktree, so both config and judged source come from this checkout.

**Disposition (2026-10-04): FIXED.** Rootless record bytes are unchanged; `ready` null-identity records are read only when the corresponding checkout has no CIU root marker. Registry parsing isolates corrupt siblings, warns/counts them, and protects untrusted branches; a corrupt target name/path still refuses. Round-trip, target refusal, lifecycle-isolation, and rootless reap cases are covered. The authorized bootstrap used plain Git worktree creation. The real `ciu worktree create` acceptance succeeded in the vbpub family while `rg55-p1-r2-20261003/ciu.worktree-instance.json` remained byte-identical (SHA-256 before and after: `2187f8f7960c9761efb9f24a5886a9c1ed55095c88f00f3fa104cf693b467c10`); the acceptance checkout was then removed with `ciu worktree rm`.

## CIU-127 — `ciu down` cannot stop one stack without targeting the whole project

Severity: Medium. Type: feature. Spec owner: v7 S10.2a; v8 check: SPEC-V8 S14.1.3 and S18. Filed 2026-10-04 while migrating dstdns `admin-debug-exec.sh` to CIU-118.

**Observed.** `ciu down` only exposes profile/project-wide `--stop`. dstdns's admin-debug wrapper starts the single `tools/admin-debug` stack, while `[deploy.profiles.admin]` also selects `infra/pwmcp`. Stopping the profile would take down that neighboring stack; retaining `docker stop` in the wrapper would bypass CIU's lifecycle API.

**Contract.** `ciu down --dir PATH [--profile NAME ...] [--root-folder PATH]` resolves exactly one repository stack, obtains its `compose_project` from CIU's resolved identity document, lists running containers by exact `com.docker.compose.project` label, and stops only those container IDs. It preserves volumes. Optional stacks require the profile that selects them. A Docker list failure refuses and never becomes an empty result; a stack outside the selected CIU root refuses.

**Oracles.** (1) A stack with two running services stops both IDs returned under its exact Compose-project label. (2) A neighboring stack's containers are never in the stop argv. (3) An optional-profile-only stack resolves only when its explicit profile is given. (4) A failed `docker ps` refuses before any stop. (5) An already-stopped stack returns success without a stop call.

**v8 mapping.** SPEC-V8 S14.1.3/S18 selects `ciu down --realization R`. Projects needing one stack to stop independently represent it as its own Realization; v7's `--dir` is scoped to one Compose project and does not stop a profile's neighbors.

**Disposition (2026-10-04): FIXED.** `ciu down --dir` uses CIU resolve data and the exact Compose project label. The dstdns wrapper now stops its admin-debug stack through CIU with `--profile admin`; Docker query failures are errors, and volumes remain untouched.

## CIU-128 — a worktree reports `ready` before all committed nested CIU roots are prepared

Severity: High (false lifecycle certification can send consumers into an
incompletely initialized checkout). Type: bugfix. Spec owner: v7 S16.1 and
S16.4; v8 mapping: SPEC-V8 S14.1.1 and S14.7.1. Filed 2026-10-04 from
RG-55's CIU worktree inspection.

**Observed.** `create()` called `_finish_allocation()`, which wrote the CIU
instance record as `ready`, before `create()` discovered and prepared the
remaining committed roots and persisted the neutral workspace's `root_entries`
metadata. A concurrent `inspect` could observe `ready` during that window. If
nested generation failed, `create()` changed the record to
`recovery-required`, but `ensure()` could take the generic-root shortcut and
mark the allocation ready without retrying nested preparation. A hard
interruption in the original window could also strand a ready record without
completed root metadata.

**Required contract.** Keep the CIU record `allocating` until every committed
root at the allocated checkout's exact allocation commit has readable
generated facts and its root entry is persisted in shared workspace metadata.
On recoverable failure, retain the checkout as `recovery-required`; `ensure`
repeats missing work and verifies older ready records before returning them.
Root discovery uses the allocation's saved commit, not a mutable base name
in the primary checkout. If creation cannot prove that exact commit, refuse
and leave the allocation `recovery-required`; never publish `ready` with an
unknown root set. A recorded full-SHA `base_ref` is authoritative for
adopted or older records; if only a symbolic base remains without
`fork_point_sha`, a full-SHA `base_ref` is used directly; otherwise the neutral
workspace `base_commit` is usable only while HEAD still equals it. If a
symbolic base and moved HEAD make the allocation commit unknowable, refuse
rather than infer a new root set. Root-entry and lease-mirror changes are
read-modify-write operations on the shared workspace record and must preserve
each other's metadata under the Git-family lock.

**Oracles.** (1) During nested generation, a concurrent `inspect --json`
reports `allocating`, never `ready`. (2) Inject one nested-root generation
failure, confirm `create` leaves `recovery-required` and no nested facts, then
restore generation and verify `ensure` creates the facts and returns `ready`
only after root metadata is stored. (3) A pre-fix ready record missing root
facts/metadata is repaired by `ensure`, not returned unchanged. (4) Moving a
symbolic base after allocation cannot change the root set selected for that
checkout. (5) `ensure` never hard-resets an existing or adopted checkout. A
fork-point-bearing partial allocation repairs roots against that saved commit
while preserving later commits; a moved checkout without a fork point refuses.
(6) A ready record without a provable allocation commit is
demoted to `recovery-required` before refusal, so an unverified record is never
left certified as ready. (7) A stale lease-mirror read cannot erase root
entries written concurrently to the shared record. (8) If `rev-parse` fails or
returns a non-SHA during create, creation refuses and leaves a
`recovery-required` record; it never degrades to a false `ready` result. (9)
Repairing an incomplete historical `ready` record with its recorded network
still present succeeds for that same identity while sibling identity checks
remain active; a `True -> False` mutation of the repair allowance is killed.

**v8: absorb the readiness ordering.** SPEC-V8 S14.1.1 writes generated and
host facts and establishes the instance file before writing the linked
worktree's shared record (S14.7.1). That already carries the important
initialize-before-record contract. The v7 aggregate `root_entries` list is
specific to a generic Git worktree containing multiple CIU roots; v8 has one
instance per checkout, so that aggregate metadata detail is not applicable.

**Disposition (2026-10-05): FIXED.** The ready transition now follows nested-root fact generation and locked shared metadata persistence. `ensure` verifies historical readiness and derives the original allocation commit from saved facts. A partial allocation with a recorded fork point repairs against that commit without resetting later work; an older no-fork-point record whose checkout moved is demoted to `recovery-required` and refused. The registered CIU gate passed on implementation commit `b588cd96ecf0f9e0fb2fa8f47654906e911def9a` (run `195b964ff850afc73eff9c6e708babb8`, 2026-10-05): R0/R1/R2/R3 PASS, 100% branch coverage, 28/28 mutation candidates killed, no budget overruns, and the import-break canary detected. The final gate covers this backlog disposition update.

## CIU-129 — `assay.toml` runs pytest with `--maxfail=1` plus coverage: a failing run hides the failing test behind `NO_MEASUREMENT`

Severity: Medium. Type: bugfix. Filed 2026-10-05 by the cmru program 2026-10 (package W0-GATE); not changed there.

**Observed.** `ciu/assay.toml` (~:28) passes `--cov-fail-under=100 --maxfail=1` with `--cov-report=json:coverage.json`. pytest-cov writes its report after the `yield` in its `pytest_runtestloop` hookwrapper; under `--maxfail`, `session.Failed` is raised before that code runs, so a failing run writes no `coverage.json`. Assay then reports `NO_MEASUREMENT/EMPTY_COVERAGE`, ranked above the failed R0, and the headline never names the failing test. Reproduced for cmru (pytest 9.1.1 / coverage 7.16.2 / pytest-cov 7.1.0), where it hid 25 consecutive release failures.

**Fix direction.** Keep `--maxfail=1` only on the mutation-candidate runs the comment at ~:34 describes (an R2 candidate stopping at its first failure); drop it from the R0/R1/R3 lane that also produces coverage, and consider declaring `--junitxml` as an artifact.

**Related.** cmru BG-03 (fixed in cmru's own lanes), assay B146 (verdict summary should name an R0 FAIL and the first failure), nyxloom NL-37 (filed as NL-31, renumbered 2026-10-07; same pattern in `nyxloom/assay.toml`).

**Disposition (2026-10-13): FIXED for the hidden-failure diagnostic by Assay B146.** The current same-repository Assay source retains the first recognized R0 failure in the summary and claim detail, and emits a coverage fail-fast advisory. CIU's `--maxfail=1` remains because native R2 mutation candidates need to stop at their first failing test. A failed run can still have incomplete coverage; it is now visible as an R0 failure with a named test when pytest output provides one, rather than only an unexplained `NO_MEASUREMENT` headline.

## CIU-130 — `ciu host upgrade <host> --version X`: upgrade an enrolled host's pinned ciu over the push-over-SSH path

Severity: Medium. Type: feature. Target: **v8.2** (with the enrollment rewrite, CIU-122/CIU-123). Filed 2026-10-06 by the cmru program 2026-10 (package W1-CIU-ENROLL, operator decision O9, which retired cmru's agent/controller: push over SSH is the one remote path).

**Gap.** Enrollment installs a pinned ciu on a host once; nothing upgrades it afterwards. With cmru's agent/controller deleted there is no pull-based update path either, so an enrolled host stays on the version it was enrolled with unless an operator re-runs the installer by hand on the host.

**Proposed contract.**
- `ciu host upgrade <host> --version X` runs from the controller over the existing push-over-SSH transport (the same SSH identity, pinned `known_host` and `exec_fn` path `host enroll` step 2 uses). `X` is required; there is no "latest".
- It reuses the installer's **pinned-version install**: the rendered `get.py install --version <tag>` (GETPY-REDESIGN R3: `--version` is required, a different installed version is refused unless `--allow-version-change`, the same version is an idempotent no-op that re-verifies the recorded manifest digest; R1: the installer is verified against the digest/key the controller's wheel carries before it runs as root). Upgrade is therefore the explicit version-change case, and the `--allow-version-change` flag is what the verb passes.
- Success is proven the way enrollment step 2 will prove it (GETPY-REDESIGN R8 / CIU-123): the installer reports the absolute launcher path and the installed tag in its `ENROLL-RESULT`-style line, and the controller runs `<launcher> version --json` over SSH and compares the exact version before updating the host's recorded version in the inventory. A failed proof leaves the previous release current (the installer's rollback applies) and the inventory row unchanged.

**Oracles.** A host upgraded to X reports X from its launcher; `--version` omitted is refused with no SSH contact; a wrong-version or PATH-shadowing `ciu` fails the proof and the inventory row is byte-identical; a failed install leaves the prior release current; upgrading to the already-installed version is a no-op.

**Related.** CIU-93 (enrollment), CIU-99 (asset resolution), CIU-122/CIU-123 (the enrollment hardening this builds on), cmru `GETPY-REDESIGN` R1/R3/R8 (`cmru/nyxloom-trove`/program 2026-10 installer review), cmru O9.

## CIU-131 — the real-system `get.py enroll` oracles (O2/O3) are in no automated release gate since the move from cmru

Severity: High (the root-level `authorized_keys` writer lost its automated real-system evidence). Type: gate gap. Filed 2026-10-06 by the cmru program 2026-10 (package W1-CIU-ENROLL review, controller ruling).

**Observed.** Until the move, cmru's `gate` ran an `enroll` lane (`TestEnrollAgainstRealSystem`: real user creation, `authorized_keys` writes, modes/ownership, a host-key fingerprint cross-check and a real-sshd login) on every cmru release. The code and tests moved to ciu (`ciu/installer/enroll.py`, `ciu/tests/tests/test_getpy_enroll.py`) and cmru's lane was removed. CIU's `[lanes.enroll]` (`ciu/run-gate.toml`, `CIU_ENROLL_REQUIRED=1`, `mode = "host"`) was not invoked by CIU's Assay lane, which runs in tester-unified without Docker access, so the container tests could skip.

**Implemented direction.** CIU's `[steps.run-tests]` runs the registered `enroll` lane after the full suite through `cmru tester-gate --enable-docker`; the installed Run-Gate console script is invoked inside tester-unified. A preflight compares the installed wheel's `run_gate` and `run_gate_admission` module bytes with the selected checkout and refuses a stale tester image. `CIU_ENROLL_REQUIRED=1` keeps missing prerequisites fail-closed. The fixture base image is digest-pinned. Run-Gate remains a general tool that supports host-mode execution; MDT policy governs the MDT cockpit's role separately.

**Cost to note.** CMRU verifies the gates slice and places/caps the outer tester and DinD sidecar before the lane begins. The sidecar is capped at 1.5 CPUs and 2 GiB; its nested fixture is capped at 1.5 CPUs and 1 GiB and inherits the sidecar's placement. The nested daemon cannot resolve a host slice, so fixtures do not set `--cgroup-parent`. The fixture uses a digest-pinned Debian base but still installs packages from Debian mirrors. In the supported CMRU path, the tester targets the isolated sidecar; the endpoint-string preflight alone does not authenticate a daemon for arbitrary manual invocations.

**Oracles.** A CIU release cannot complete without the `enroll` lane verdict PASS. The lane runs after the full suite through CMRU's isolated tester-gate; the installed Run-Gate wheel must byte-match both checkout modules; and missing Docker wiring or a fixture build failure fails closed. Verified 2026-10-14: the registered sequence passed on `fcffeee8c` (4,417 passed, 9 expected skips in the full suite; 11 passed in `enroll`), and appending a duplicate authorized-key line to the committed `get.py` made the lane fail on three real filesystem assertions (8 passed, 3 failed). The controlled mutation was restored and its Git object hash matched the committed file.

**Implementation update (2026-10-14).** CIU's `[steps.run-tests]` invokes the
registered `enroll` lane through CMRU's isolated tester-gate after the ordinary
`tester-unified` suite. The installed Run-Gate CLI executes the lane inside
that tester container after a byte-for-byte check against the selected
checkout. The lane requires CMRU's exact `tcp://localhost:2375` endpoint and
forwarded gates-slice fact. In this supported CMRU path, the tester is attached
to the isolated sidecar; the endpoint check by itself does not authenticate a
daemon for arbitrary manual invocations. The lane opts out of Run-Gate resource
profiling: its nested Docker view cannot inspect the outer tester container's
host cgroup, while CMRU enforces the host placement and caps. The exact-tip
registered sequence and controlled-break oracle passed on 2026-10-14; the
tester-unified Run-Gate wheel check reported a byte match for both modules.

**Related.** CIU-122/CIU-123 (the fix work these oracles protect), cmru KI-25 (the original lane).

## CIU-132 — recovering a stopped prod stack across the identity-scheme change needs a hand-run `clean --identity`, a manual hostdir re-own, and a manual named-volume copy

Severity: High (it stands between a stopped production stack and its own data). Type: bugfix + feature. Spec owner: S3.1c, S6.3, S16.9, CIU-115/CIU-119. Filed 2026-10-06 from the nyxloom Mattermost restore. At filing time the CMRU W1 branch was believed to reserve higher issue ids; that branch has since merged and shipped, so the collision concern is no longer current.

**Observed (ciu 7.15.2).** `nyxloom-1dd3d1-mattermost{,-db}` had been stopped for three weeks (network deleted) and `ciu up --dir nyxloom/mattermost` was refused: `[S3.1c] ciu.instance.generated.toml has outdated identity '1dd3d1', and Docker still has resources carrying it. Remove those resources with ciu clean --identity 1dd3d1`. Recovery with zero data loss took four hand steps that CIU could have owned.
1. **The guard cannot pass in place, by design.** The record was schema-1 and its id `1dd3d1` came from the pre-base36 derivation; `workspace_id_for_path("/home/vb/volkb79-2/vbpub/nyxloom")` now yields `3oqua1`, so there is no same-id in-place migration. Every container, network and project-named volume therefore changes name (`nyxloom-1dd3d1-*` to `nyxloom-3oqua1-*`). The only supported exit is `ciu clean --identity 1dd3d1`, whose message does not say what it will and will not delete. Measured: it removed the 2 stopped containers and the 2 compose-labelled named volumes and touched no `vol-*` hostdir (it does not, per `action_clean_identity`). It missed `mattermost_mattermost-data`, which carried no `com.docker.compose.project` label (and no `ciu.instance` label). The operator has to read ~150 lines of source to learn that.
2. **Named-volume data is silently orphaned, not migrated.** The new project gets fresh empty named volumes (`nyxloom-3oqua1-mattermost_*`). Uploaded files live in the old-named volume and must be copied across by hand (the README's 2026-09-10 recipe). Nothing warns that the old volume still holds data.
3. **S6.3 then refuses the bind-mounted hostdirs.** `vol-mattermost-config`, `vol-mattermost-logs` and `vol-postgres-data` were owned `1003:1003` (the devcontainer user) instead of the declared `2000:994` / `70:994`, with file contents `1003` too. Something between 2026-09-11 and now re-owned the whole trees. S6.3 refused with `Existing hostdir has incompatible ownership/permissions`; the fix was a hand `chown -R` through a throwaway root container. A top-level-only `chown`, as the README step 3 shows, would have left Postgres unable to read its own 0600 files.
4. **Persisted webhook URLs embed the instance-id hostname.** `daemon_webhook_url` and `intake_webhook_url` carried `http://nyxloom-1dd3d1-mattermost:8065`. Here the post_compose hook happened to re-persist them with the new host on the first `ciu up`, so this one is closed, but `clean --identity` should say so.

**Proposed contract.**
- `ciu clean --identity OLD --dry-run` (or default preview) lists exactly what it will remove (containers, networks, volumes), and what it will KEEP, naming every volume and hostdir that survives, including unlabelled project-prefixed named volumes.
- A supported `ciu migrate-identity` (v8 `--move` is the model): after the clean, it copies each retired project's non-empty named volumes into the same-named volumes of the new identity, refusing to overwrite a non-empty target, instead of leaving an operator recipe in a README.
- S6.3 offers `--fix-hostdir-ownership` (via the existing S6.5 root helper) that re-owns the hostdir tree recursively when the recorded owner is the operator, rather than refusing with a hand-fix hint.
- The outdated-identity error names the NEW id the regeneration will produce and states that no same-id path exists.

**Oracles.** (1) A stopped stack with an outdated-identity record and compose-labelled named volumes: preview names every removal and every survivor; the survivor list includes an unlabelled `<oldproject>_*` volume. (2) After migrate, the new project's named volumes carry the old volumes' file set; a non-empty target is refused. (3) A hostdir tree owned by the operator uid is re-owned to the declared owner/group recursively; a tree owned by a foreign uid still refuses. Controlled wrong implementation for (3): chown of the top directory only passes the S6.3 check but leaves Postgres unable to start.

**Disposition (2026-10-06):** OPEN. Data was recovered by hand: full tar backup first, `ciu clean --identity 1dd3d1`, hostdir `chown -R`, `ciu up`, named-volume data copied from the retired volume. Production Mattermost is up and healthy on identity `3oqua1`.

## CIU-134 — `ciu worktree rm` can partially clean CIU/Git state, then leave a permission-protected checkout with no supported retry

**Status: FIXED (2026-11-02).** Stage 2 adds exact-branch consent for a
permission-specific retry through S6.5, persists successful-cleanup and Git
identity evidence so a second invocation can resume after registration loss,
and extends the schema-2 removal report with `privileged_retry` and exact
remaining paths. Stage 1/2 together retain protected ignored state until its
separate exact discard consent, report all removal phases, and keep branch
deletion conditional on the captured tip. CIU-151 remains open only for live
verification of markerless physical owner-path behavior.

Severity: High (a lifecycle command can complete resource cleanup but leave a broken or orphaned checkout that requires manual privileged filesystem work). Type: bugfix. Owner: CIU's worktree adapter plus `libraries/worktree`'s checkout-removal lifecycle.

**Observed (2026-10-13).** Removing the old `assay-b131-r2` worktree with `ciu worktree rm assay-b131-r2 -y --json` completed CIU's `clean` phase, then the shared lifecycle's `git worktree remove --force` failed while deleting nested ignored scratch worktrees whose permissions prevented the operator uid from removing their descendants. By then the lease/resource cleanup had already happened. Git had partially advanced its worktree metadata, leaving an invalid `.git` gitfile while the checkout contents remained. CIU's error did not give a reliable phase-by-phase account or a supported retry. The operator had to archive the remaining scratch state, preserve the identity/receipt artifacts, and use `host-escape` manually as root to remove the exact checkout directory.

**Required contract.**

- Track and report each removal phase separately: CIU resource cleanup, lease release, checkout deletion, Git worktree registration repair/removal, branch removal, and CIU/shared-record removal. If a phase fails, name the exact checkout path, the completed phases, and the artifacts known to remain. When Git has partially advanced metadata, say that state may be partial; do not claim that the checkout is still a healthy managed worktree.
- Only after successful cleanup and a Git `EACCES`/`EPERM`, offer the retry. `--root-escalation BRANCH` is explicit exact-branch consent; without it JSON names the relative targets and prints a resumable command. `-y` and `--force` never imply root consent.
- Revalidate the Git family, durable shared record, checkout inode and `.git` link, Git admin inode/reverse link, and exact branch before each helper target. Targets must resolve below the real checkout, contain no symlink component, and use the shared record's physical checkout mapping; the helper refuses an absent bind source and runs under a verified loaded cgroup slice.
- Delete only confirmed permission-blocking descendants, skip empty read-only directories, and refuse if the bounded blocker scan is incomplete. If Git already dropped registration, resume only from the durable successful-cleanup checkpoint. Remove at most the captured admin directory and never run broad `git worktree prune`.
- Preserve `ciu clean`'s ordering and refusal. If cleanup or identity proof fails, do not invoke the helper. A failed helper or remaining checkout returns nonzero and names the paths still present.

**Oracles.** (1) Normal removal and failed cleanup never call the helper. (2) A permission failure with no consent offers exact relative targets and a command; a second temp-repository invocation resumes after Git's registration is gone. (3) Wrong-branch consent, a reused Git admin name, a replaced checkout, symlink escape, or mismatched physical namespace refuses before helper use. (4) A real locked temporary worktree plus an empty read-only directory does not escalate; a non-permission refusal never calls the callback. (5) Helper argv includes the verified loaded cgroup parent and an absent bind source fails closed. (6) JSON mode keeps child cleanup prose off stdout. (7) An absent shared record is reported as `created-and-removed`, and a branch moved during consent is preserved by expected-tip deletion. (8) Helper failure and retry refusal report what remains. No live helper/container or real worktree was used by the tests.

**Implementation note.** CIU reuses the S6.5 helper through a recovery callback in `libraries/worktree`; the neutral library only recognizes explicit permission failures, rechecks the captured checkout/admin identity, and exposes `finish_workspace_removal` for a durable post-registration-loss retry. CIU owns inventory, consent, physical path translation, cgroup validation, and its phase/JSON report.

**Disposition:** FIXED in the current stage-2 branch. The historical affected checkout was recovered manually at the time; implementation and tests use temporary repositories only. No privileged helper was invoked against a live checkout.

**Prior implementation attempt PARKED 2026-10-27 (ref `park/ciu-134-root-escalation-20261014`).** An implementation of the contract above (per-phase `rm` report, `--root-escalation {ask,yes,no}`, a `checkout_recovery`/`on_phase` callback pair in `libraries/worktree` `remove_workspace`) exists on that ref. Its static adversarial review of 2026-10-15 was never resolved, so it was NOT shipped in 7.18. Findings a successor must close (each needs a test that fails without the fix):
1. *P1, wrong namespace.* The privileged helper is given a path translated with the selected CIU root, but a checkout under `<git-root>/.worktrees/` is outside a nested `<git-root>/<root>`, so on a Docker-outside-of-Docker host the logical path passes through unchanged and the helper can act on a different host path or create an empty bind source. Derive both daemon paths from the Git-family mount mapping, compare with the shared record's physical path, and make the helper refuse an absent bind target.
2. *P1, unrelated refusal escalates.* The "permission blocker" probe treats any directory lacking write+execute as a blocker; an EMPTY read-only directory is removable by its writable parent, so a locked-worktree refusal plus such a directory reaches the helper. Establish that Git failed while deleting this checkout AND find a permission condition that actually obstructs that deletion. Test with a real locked worktree and an empty read-only directory.
3. *P1, reusable administration name.* The Git administration directory is captured by pathname; while consent is pending, a direct `git worktree add` can reuse the freed name and the later deletion removes another checkout's administration directory. Capture and recheck its identity and reverse `gitdir` link, and re-verify that no other registered checkout owns it immediately before deletion.
4. *P1, unrunnable recovery command.* The printed `ciu worktree rm NAME --root-escalation yes` cannot resume once Git has already dropped the registration (the next run stops at "no worktree named"). Provide a resume path backed by durable identity plus successful-cleanup evidence, or withhold a command that cannot run; test the printed command as a second invocation.
5. *P1, unplaced helper.* `privileged_rmtree` starts `docker run --rm` without a verified loaded cgroup parent; use the configured tier, verify its unit, no hardcoded fallback, cover the real argv.
6. *P2, `rm --json` is not one document.* The child `ciu clean` writes prose to stdout before the JSON; route child diagnostics to stderr in JSON mode.
7. *P2, phase ledger over-claims.* `shared_record_removal` starts `pending` even when no shared record existed and can be reported complete without any removal; distinguish absent-before from removed-by-this-operation.
8. *P2, unpinned branch deletion.* After a long prompt the branch is deleted with `git branch -D`; capture the object id before removal and use an expected-value ref deletion so an advanced branch is preserved and reported.
Also (found 2026-10-27 while repairing the parked tests): Git removes every deletable file before failing on a protected descendant, including the checkout-local CIU record, so any pre-retry identity proof must accept the record's absence when the shared ledger row (outside the checkout) still proves the exact target, and must refuse when that row is changed or removed. `docs/FEATURES.md` also needs the new option once it ships.

**Resolution of parked findings (2026-11-02; S2 safety hardening).** (1) At every helper dispatch, `_physical_retry_target` recomputes the physical checkout mapping from mount information and refuses unless it equals the shared record's `physical_worktree_path`. It never stats that translated host path in the local namespace. The helper receives device/inode identities captured from the logical target and its parent, then compares them after Docker resolves the bind source; a swapped parent or target exits 43 before `rm`. This checks that the helper sees the same objects CIU inspected, but it is not an atomic pin on Docker's path resolution. (2) The blocker inventory requires Git's explicit permission diagnostic plus a nonempty unwritable descendant; empty read-only directories are skipped, and a real locked temp worktree does not escalate. (3) The retry checkpoint captures the admin inode and reverse link; consent-time tests reuse that admin name and confirm refusal before helper use. (4) The exact command re-enters from the shared durable checkpoint after Git removes registration; the temp-repository oracle exercises both invocations, including loss of the local CIU record. (5) S6.5 requires a verified loaded interactive cgroup slice. Its bind is non-recursive, its mountinfo check refuses any mount below `/t`, and Docker CLI/Engine versions below 25.0.0 refuse before container launch; argv and preflight tests stub Docker. (6) JSON removal routes child cleanup prose to stderr, leaving stdout as one document. (7) The phase report says `created-and-removed` only when this operation created the temporary evidence record; otherwise it distinguishes an existing record from no record. (8) CIU and the shared library retain the captured branch tip and use expected-value `update-ref` deletion; existing branch-race tests confirm an advanced ref survives. The additional 2026-10-27 checkout-local-record finding is covered by the resume oracle: absence is accepted only while the exact shared checkpoint still exists. For deferred resume, CIU now records a checkpoint time and rewalks the leftover tree before helper work and immediately before unprivileged deletion; new `.assay`/`vol-*` components, newer entries, unreadable paths, and the 100,000-entry cap refuse. The failure report caps prose at 20 paths plus the total while preserving the full JSON list.
**Second reproduction, 2026-10-15 (priority evidence; dstdns P243, ciu 7.16.0).** `ciu worktree rm p243-lane-repair -y` completed its clean: containers, 6 volumes and the network were removed, with `[SUCCESS] clean complete`. It then failed with `[S16] shared workspace removal failed: git worktree remove failed (255): ... Permission denied`. Git had already dropped the worktree registration, but the directory and the branch remained. Five root-owned descendants were written by the runner and the schema-lane clones: `.coverage`, `tests/schema/__pycache__/*.pyc` and `.ciu/ksm/ksm-optin-*.so`. Recovered by hand: a one-shot root container (`rm -rf`) on the host path, then `git worktree prune` and `git branch -d`. Every lane-running worktree leaves such files, so the failure is systematic for dstdns. The supported retry through the S6.5 helper is still needed. The `.ciu/ksm` artifact is CIU's own.


**Third reproduction, 2026-10-21 (worktree cleanup, BL-01).** Operator report (details unrecorded; source: controller report
2026-10-21, not in repo): `ciu worktree rm` left a half-deleted tree, which the operator finished by hand. The exact error text
is not recorded anywhere in the repo. Suspected, **unverified**: read-only directories in the tree, the same
permission-protected-descendant shape as the reproductions above. Required contract unchanged. Proposal: the removal clears the
read-only bit on directories it owns before deleting (or reports them by name) instead of stopping half-way.

## CIU-135 — managed worktree overlay intent and recovery can be ambiguous

Severity: Medium. Type: bugfix. Filed 2026-10-13 after reviewing the unmerged
CIU-107/120 worktree branch family against current `main`. The old branch's
useful overlay-preflight behavior is being rebuilt against the current record
and lifecycle design; its stale record schema and CIU-120/121 ids are not
being merged.

**Observed.** `create()` currently creates the shared Git workspace and writes
the CIU instance record before `_write_worktree_overlay()` validates and
renders a requested profile. A malformed value such as `core,,db` can
therefore fail after a checkout, branch, shared record and CIU record exist.
`adopt()` similarly records ownership before rejecting an existing overlay
that conflicts with its flags. A hard interruption after the CIU record is
written but before the initial overlay is published loses the requested
profile/shared-infrastructure data; `ensure()` has no saved source from which
to restore it and can finish with the requested selection absent.

**Required contract.**

- Validate and render the complete initial overlay before any allocation
  mutation. Invalid profile/shared-infrastructure syntax leaves no new Git
  branch or checkout, no shared or CIU record, and no Git exclude change.
- Persist the exact rendered payload and a known/unknown marker in the CIU
  allocation record before publishing the overlay. Schema v4 introduced the
  pending overlay marker and created/adopted origin; schema v5 adds the
  checkout-reset checkpoint and verified Docker network id. Ready v1-v4
  records remain readable, but incomplete legacy records without enough
  overlay/recovery evidence are refused rather than treated as an empty request.
- Persist a separate `initial_overlay_pending` marker. It starts true and is
  cleared atomically with the first `ready` record. A later ready-root repair
  may temporarily set lifecycle state to `allocating`; retries must preserve
  the cleared marker so they cannot replay the initial payload over later
  operator edits or deletion. The marker is schema v4; ready v3 records remain
  readable, but incomplete v3 records are refused because their recovery
  phase cannot be inferred safely.
- Persist whether the checkout was created or explicitly adopted. During
  initial recovery, origin or a generic `env-generation-failed` status alone
  must not authorize network reuse. Require the saved Docker object id or a
  matching `io.ciu.instance-id` label. An unlabelled legacy network needs the
  explicit `--adopt-existing-network` assertion, which records its object id;
  a conflicting owner label always refuses. Check a present network on the
  ready fast path and retain its last id through an outage.
- Expose `--profile` through the create/adopt/ensure CLI. When `ensure` finds an
  existing record, reject explicit profile/shared-infrastructure options rather
  than silently ignoring them; option-free recovery uses the exact saved
  request and ready overlays remain operator-owned. Reject an explicitly empty
  profile before mutation, and require the profile to resolve to a committed
  target CIU root in the selected base.
- Persist the initial checkout-reset phase before `reset --hard`. If CIU cannot
  checkpoint the exact resulting HEAD, `ensure` refuses to reset again. A
  pristine `--no-checkout` tree and a tree whose tracked files were staged for
  deletion have the same Git status, so status alone is not a safe retry proof.
- Treat explicit `ensure --base` and `--worktree-dir` as constraints on an
  existing allocation: the base must resolve to its recorded allocation
  commit, and the directory must resolve to the recorded checkout path. Refuse
  when either comparison cannot be proven.
- Resolve a create request's base ref once to a full commit before any
  allocation side effect. Validate the requested CIU root at that commit, and
  pass the same commit to the shared workspace allocation and first reset; a
  later movement of the symbolic ref must not change the checked-out tree.
- Resolve the selected nested CIU root for every worktree verb that looks up
  CIU records (`create --up`, `ensure`, `adopt`, `inspect`, `up`, `exec`,
  `lease`, `list`, `rm`, `branches`, and `reap`). Git operations remain
  family-wide, but record lookup must use the same root offset that wrote the
  record. Rootless Git families keep their record-only behavior.
- Verify present network ownership immediately before managed `worktree up`
  launches its child. A Docker permission/execution failure is indeterminate,
  not network absence, and must refuse without falsely demoting a ready record
  to a collision. A one-time explicit legacy claim may record an unlabelled
  network only if no network object id is already saved.
- Verify managed network identity in the shared network-startup path used by
  direct native and shipped `ciu up`, before network creation/attachment and
  again after creation. `worktree up` alone is not a complete guard because
  operators can invoke the stack command directly from a managed checkout.
- Require an exact network object to exist before `--adopt-existing-network`
  can claim it. A missing network cannot satisfy an assertion of ownership.
- Classify an unlabelled same-name replacement with a different saved object
  id as unproven (`runtime-verification-failed`), not a proven collision.
  Keep `runtime-collision` for a duplicate identity/network or a foreign owner
  label.
- Fail runtime identity admission when a sibling record cannot be read and
  that sibling has a CIU root at the selected offset. Keep listing best effort
  and do not let malformed rootless worktrees block a CIU runtime allocation.
- Refuse an explicit worktree `--root-folder` that is neither a CIU root nor
  the containing Git-family root; do not silently use the caller's current
  directory to select a different root.
- Reserve `runtime-collision` for a proven duplicate identity or foreign
  network. A failed Git-family registry read or Docker ownership probe during
  allocation is `runtime-verification-failed`, not evidence that another
  instance owns the identity; retry `ensure` after the probe works.
- Serialize lease and lifecycle read-modify-write operations through the same
  Git-family allocation lock. Each mutation re-reads after acquiring the lock
  so a stale lease snapshot cannot restore pending overlay state or erase a
  network id.
- After replacing the CIU record, fsync its containing directory. If that sync
  fails after rename, report the replacement and uncertain durability rather
  than claiming the record was untouched.
- Ignore the managed-record writer's unique temporary file in the repository
  root, CIU project ignore file, and `ciu init`'s published sample rules, so a
  hard interruption cannot leave gate-visible scratch.
- When `ensure` resumes an incomplete allocation, restore a missing recorded
  payload atomically. Accept an existing regular file only when it matches the
  recorded payload exactly; refuse symlinks, non-regular files and conflicting
  files without replacing them. Once the allocation is ready, the checkpoint
  is no longer enforced: operator edits or deletion remain in place on later
  `ensure` calls. An adopt with no overlay flags preserves the checkout's
  pre-existing operator overlay.
- Publish a new overlay without a replace race: if another file appears after
  preflight, CIU must preserve it and report the conflict.

**Oracles.** (1) Calling the lifecycle API with `profile="core,,db"` leaves
the Git branch/path, shared record, CIU record and Git exclude byte-identical
to baseline. (2) The same malformed profile on `adopt` leaves the unmanaged
checkout and all records unchanged. (3) Interrupt after the CIU record
checkpoint but before overlay publication, then `ensure`: the exact requested
bytes are restored before the worktree becomes ready. (4) Edit or replace the missing overlay
before recovery `ensure`: CIU refuses and preserves the operator's file. (5) A
partial v1/v2 record without saved overlay intent and an incomplete v3 record
without a recovery-phase marker refuse before changing the checkout. (6) A file
created between preflight and publish is never overwritten. (7) After readiness,
`ensure` preserves operator edits and does not recreate an operator-deleted
overlay. (8) Interrupt a ready-root repair
after it moves the record to `allocating`, then retry `ensure`: it repairs
generated facts while preserving both an operator-edited overlay and an
operator-deleted overlay, even if that worktree's recorded network remains
live. (9) A failed create followed by a network appearing before retry must
refuse unless its object id or matching owner label proves ownership; an
unlabelled network requires the explicit claim. A same-name replacement must
be detected on a ready `ensure`, while a missing network retains the last
recorded id. (10) Interrupt a v2 ready-record repair after migration to v5;
retry completes without inventing overlay intent. (11) CLI `--profile` reaches
create/adopt, targets the selected committed nested root, and refuses without
one; an empty profile leaves allocation state unchanged. `ensure` rejects
explicit overlay options for an existing record, a base resolving to another
commit, and a worktree directory resolving to another path. (12) After reset
succeeds but before its fork point is saved, stage deletions of all tracked
paths and retry `ensure`: it refuses without another reset and preserves the
staged deletions. (13) In a nested-root repository, create with `--up`, then
ensure, adopt, inspect, up, lease, exec, list, branches, reap, and remove
through the selected root; each operation uses that root's record offset.
(14) Move the base branch after its snapshot
and remove the selected root marker from the new branch tip: creation still
validates and checks out the original commit. (15) Interleave a lease update
with the first ready transition: the final record is ready, the overlay marker
stays clear, and a network id written by creation remains. (16) Replace a
recorded network and call `worktree up`: CIU refuses before starting the child.
(17) After recording an object id, `--adopt-existing-network` cannot replace
it with a different unlabelled object. (18) A missing Docker executable is
treated as absence, but `PermissionError` refuses and leaves a ready record
ready. (19) The record writer fsyncs the file before replace and the parent
directory after replace; a parent-sync failure reports the already-replaced
record with uncertain durability. Controlled wrong implementations that write
the record first, infer missing intent, replay an initial overlay after
readiness, reuse a network based only on failure status, silently ignore
`ensure` options, treat probe errors as absence, skip startup ownership checks,
or use `os.replace` to publish operator overlays must fail their oracles.
(20) A failed family-registry or Docker ownership probe during allocation is
recorded as `runtime-verification-failed`, while a proven duplicate remains
`runtime-collision`; a failed managed `up` probe leaves the ready record and
does not start its child.
(21) A generated managed-record staging filename is ignored by both the CIU
project and a fresh `ciu init` scaffold, and the scaffold list matches the
published `.gitignored.ciu` sample.
(22) `runtime-verification-failed` is accepted as a record status and appears
in a user-facing document, so the documentation contract detects if the new
closed recovery value is omitted.
(23) Direct native and shipped `ciu up` verify the managed record and network
before network setup and again afterward; an ownership mismatch refuses
before network attachment/deployment, and a newly created exact network id is
checkpointed. `ciu worktree up` keeps its pre-child check. (24) A non-CIU,
non-family explicit `--root-folder` exits 2 with a diagnostic instead of
falling back to the current directory. (25) An absent network cannot satisfy
`--adopt-existing-network`, and an unproven replacement is recorded as
`runtime-verification-failed` while a foreign owner label remains
`runtime-collision`. (26) A malformed CIU-root sibling blocks runtime
identity admission but remains visible as a best-effort listing warning; a
malformed rootless sibling does not block identity admission. Controlled wrong
implementations that bypass direct-start verification, mark an unproven
network as a collision, silently accept a missing claim target, or ignore an
unreadable CIU-root sibling must fail their oracles.

(27) Interrupt creation after the neutral shared record is durable but before
the CIU-local record is written; `ensure` restores the exact saved overlay
intent and completes the same checkout without allocating another branch or
path. (28) Remove a ready managed checkout's CIU-local record: direct startup
refuses before Docker, then `ensure` restores the ready record from the shared
snapshot without changing existing overlay bytes. A primary checkout without
a managed shared record remains allowed. (29) Full `ciu env generate`
verifies managed identity and ownership before creating or attaching a
network; a foreign owner label prevents both side effects and any successful
network-setup report, while allocation accepts only a matching checkpointed
`allocating` record. (30) An explicit Git-family root from inside a nested
CIU root selects that nearest nested root even when the family root has a
marker; an arbitrary existing descendant refuses. (31) Corrupt a CIU-root
sibling's record and delete its marker only in the working tree; runtime
admission still refuses based on committed `HEAD` membership. (32) Corrupt or
duplicate a CIU-root sibling after a managed instance is ready; direct native
and shipped startup both refuse before Compose. (33) Change the generated
identity between identity-only and full environment generation; recovery is
recorded as `runtime-verification-failed`, not a proven `runtime-collision`.
(34) The shared native/shipped Compose boundary performs a final ownership
check immediately before process launch, refuses if the managed network
disappeared or lost ownership proof, and never invokes Compose on that
failure. The docs state that another Docker actor can still replace the
network between the point-in-time check and Compose's later name lookup. No
implementation may claim atomic object-id binding that Compose does not
provide.

**File list.** `src/ciu/worktree.py`, `src/ciu/workspace_env.py`,
`src/ciu/engine.py`, `src/ciu/scaffold.py`,
`src/ciu/cli.py`; the owning worktree lifecycle, workspace-network and CLI tests;
`tests/test_init_scaffolding.py`, `tests/tests/test_ciu_documentation_contract.py`,
`tests/tests/test_ciu_engine_execution_boundaries.py`;
the root `.gitignore`, `ciu/.gitignore`, and the shipped `.gitignored.ciu`
rules for interrupted atomic-writer scratch;
`docs/SPEC.md`, `docs/DESIGN-GUIDE.md`, `docs/CONSUMERS.md`, `docs/CONFIG.md`,
`docs/CIU.md`, and `README.md`; the root `AGENTS.md` Run-Gate invocation rule;
`libraries/worktree/SPEC.md` and `libraries/worktree/CONSUMERS.md` CLI examples;
this backlog entry; the P53 review reports including Review 05; and the next CIU `CHANGES.md`
release-note section. The
three adopter-facing documents (README, DESIGN-GUIDE, CONSUMERS) are required
before merge, alongside the normative spec and configuration reference.

**Disposition (2026-10-27): FIXED in the 7.18 wave.** The implementation was in main since the ungated 7.17.0 release; its tests had drifted from it (182 failing, 36 erroring on main, a keyword-only argument called positionally in the overlay-root preflight broke every managed create) and about 125 lines / 70 branches were uncovered. 7.18 fixes the call, repairs and extends the tests, and adds record schema 6 (`base_branch_ref`) so Run-Gate can read ciu-created records. Original status text follows.

(superseded) OPEN pending the registered CIU gate and final read-only
review. The seven findings from Review 05 are folded into the same package:
missing local-record recovery from the shared snapshot, full env-generation
ownership verification, exact root selection, committed sibling-root
membership, direct-start family admission, a final network check at the shared
Compose boundary with the external-Docker race documented, and truthful
identity-drift classification. Earlier findings include the six findings from
the second independent review, eight findings from the final broad design
review, two adjacent gaps found while closing those findings, and five
additional findings from the final follow-up review; all are folded into the
isolated implementation and regression oracles. The exact candidate still
needs its registered CIU gate and a final read-only review before merge.

## CIU-137 — `ciu clean` must prove teardown and host-path safety before deleting data

**Status:** implementation and focused regressions are in the integrated release candidate; registered CIU gate and final review pending. Severity: high (cleanup can erase a bind-mounted data directory while a service remains active).

**Observed:** `docker compose down` failure was logged as a warning, after which CIU deleted `vol-*` host directories and rendered configuration. A nonzero teardown can leave project containers running against those directories. Separately, `_rmtree_with_fallback` resolves a symlinked `vol-*` path to its target before invoking the root helper, so a link inside a stack could widen deletion to an unrelated host directory.

**Required contract:** after a failed Compose teardown, CIU may continue only when an exact `com.docker.compose.project=<project>` container query succeeds and returns no containers. A remaining container, failed query, or unavailable Docker daemon must stop before host-directory and rendered-config deletion. Before deleting volume directories, CIU refuses symlinked `vol-*` entries and verifies every resolved target remains under the resolved stack directory. Errors name the project/path and state which cleanup data was preserved.

**Oracles:** (1) a stale project with no containers is allowed to continue after a successful exact-label query; (2) one remaining container stops cleanup and preserves host data/config; (3) an inspection error is indeterminate, stops cleanup, and preserves both; (4) a `vol-*` symlink to an external directory is refused without invoking the root helper or deleting the target; (5) ordinary in-stack directories still use the existing native/DooD removal path.

**File list:** `src/ciu/engine.py`, focused reset tests, `README.md`, `docs/CONSUMERS.md`, `docs/DESIGN-GUIDE.md`, `docs/SPEC.md`, and this backlog.

## CIU-138 — worktree removal must clean every committed nested CIU root

**Status:** FIXED 2026-11-04 (ac6d1bc35): `remove` discovers the committed roots at the target's own HEAD (`_sibling_committed_roots`) and cleans each sibling under its own identity before the selected root and before deletion; any discovery/identity/clean failure preserves the checkout and records and names the roots already cleaned. Tests: `tests/tests/test_ciu_worktree_rm_roots.py`. Found in the 2026-10-15 broad release review. Severity: high (other nested stacks can keep containers and host data after their checkout is removed).

**Observed:** worktree allocation prepares every committed nested CIU root, while removal currently invokes `ciu clean` only for the selected root (or skips clean for a rootless family record) before deleting the whole checkout.

**Required contract:** discover the committed roots from the exact target worktree HEAD; verify each root's identity and clean it under its own environment. Any discovery, identity, or cleanup failure must preserve the checkout and lifecycle records. Release only the lease for a root whose clean succeeded. A truly rootless checkout remains removable without inventing a root.

**Oracles:** (1) two committed roots both receive cleanup before shared Git removal; (2) a sibling-root failure preserves checkout and records while reporting prior successful roots; (3) an unreadable or mismatched root refuses before deleting any checkout; (4) a rootless managed worktree still removes without invoking a guessed cleanup.

**File list:** `src/ciu/worktree.py`, worktree lifecycle tests, `README.md`, `docs/CONSUMERS.md`, `docs/DESIGN-GUIDE.md`, `docs/SPEC.md`, and this backlog.

## CIU-139 — `ciu resolve --root-folder` does not seed its environment from the selected checkout's instance record

**Status:** FIXED 2026-11-04 (428f19310): `cli._seed_selected_root_env` runs `bootstrap_workspace_env` for `resolve` and `exec`; a missing record refuses naming `ciu env generate`. Tests: `test_ciu_resolve_unprimed_env.py`. Filed 2026-10-15 from the dstdns deep review (auditor C04, finding F06), ciu 7.16.0. Severity Medium. Related to the CIU-118 follow-up (branch-local entry "service-discovery gaps in `ciu resolve`", whose Gap 4 measured results only "with the primed environment").

**Observed.** In an unprimed shell:

```
env -i HOME=$HOME PATH=$PATH ciu resolve --root-folder /workspaces/dstdns \
  --profile test --stack tools/test-runner --service test-runner --json
```

fails with `Missing required environment values ... CONTAINER_UID, DOCKER_GID, DOCKER_NETWORK_INTERNAL, INSTANCE_ID, PHYSICAL_REPO_ROOT, PUBLIC_FQDN, REPO_NAME, REPO_ROOT`. `ciu env print --root-folder /workspaces/dstdns` exits 0 in the same shell. This contradicts the S3.1b / consumer promise that ciu seeds its own environment from `ciu.instance.generated.toml` (dstdns D-645). The dstdns cutover branch wraps it (`scripts/ciu_resolve.py` `read_ciu_env()`), and the raw commands its docs show fail for any agent whose shell was not primed. `ciu exec` likely shares the render path (not run: it would execute in a live container).

**Proposed contract.** `resolve` and `exec` seed from the selected root's instance record exactly as `up` and `env print` do; if the record is absent they refuse naming it and the verb that creates it.

**Oracles.** Unprimed-shell `resolve --root-folder P` returns P's identities; run from an unrelated cwd it still resolves P (a cwd-seeded implementation fails this); with the record deleted it refuses with the remedy.

**SPEC owner.** S3.1b (instance record), the CIU-118 resolve/exec contract.

## CIU-140 — private locked env generation prints a traceback for expected workspace errors

**Status:** fix and regression test in the 2026-10-14 release candidate; registered CIU gate and final review pending. Severity: low (diagnostic quality; the operation still fails closed).

**Observed:** managed worktree recovery invokes `action_generate_env(..., allocation_lock_held=True)` in a private Python child so it does not reacquire the allocation lock. Unlike the public `ciu env generate` handler, that child did not catch `WorkspaceEnvError`; malformed or unreadable workspace facts therefore produced a traceback instead of the normal `[ERROR]` message.

**Chosen behavior:** route the private child through a private helper that catches only `WorkspaceEnvError`, prints the same concise error form as the CLI, and returns exit 1. Unexpected programming errors still retain their traceback.

**Oracle:** a focused test forces `WorkspaceEnvError` through the private helper and asserts the exact stderr line and exit code; a neighboring test verifies the allocation-lock bypass remains private and does not add a user-facing CLI flag.

## CIU-141 — Run one command in a fresh container from a rendered CIU service

**Status:** IMPLEMENTED on `ciu-run-20261105` (unreleased; C1–C5). Severity: Medium. Type: feature. Spec owners: S8.9 and generated S10.8. Related: CIU-113 (consumer recipe), CIU-118 (`resolve`/`exec`), CIU-139 (root-scoped environment), RG-99 and RG-102.

**Implemented contract.** `ciu run [--root-folder P] [--profile NAME ...] [--name NAME] [--label KEY=VALUE ...] [--env-name NAME ...] [--extend FILE] [--detach --json] [--events-fd N | --events-file PATH] [--dry-run --json] <stack>[:<service>] -- ARGV...` prepares the selected service through CIU and runs exact argv without a shell or dependencies. The rendered service owns image, user, working directory, network, secrets, mounts and cgroup parent. Foreground uses `docker compose run --name N` without `--rm`, emits its exact inspected ID, forwards signals, checks inspected status, then removes by exact name. Detached mode emits a JSON launch object with the exact ID and leaves cleanup to the caller. `ciu run reap` surveys and removes eligible abandoned runs by full ID after owner and checkout checks. Plain `down` preserves one-shots; `clean` removes this checkout's own one-shots and refuses before teardown if another/unknown checkout owns a match.

**Decisions and limits.** The real-Compose spike amendments in `reports/rg-102-C0-SPIKE.md` take precedence over the original plan. `ciu run` ships in v7; `ciu gate` remains unregistered. V1 has no first-instruction observer barrier. SQL-mutation continues using operator-provided DSNs through `--env-name`; `[.ciu]` Run-Gate services keep exec-mode service mount git-hardening parity.

**Evidence.** C1–C4 plus two independent review fix rounds are separate commits on this branch. Unit coverage of `src/ciu/oneshot.py` is 100% line and branch (`tests/tests/test_ciu_run_*.py`, `test_ciu_engine_run_clean_guard.py`, `test_ciu_engine_up_dry_run_pin.py`). The registered DinD acceptance lane (`ciu-run-os-integration`, `tests/os_integration/test_ciu_run_real_docker.py`) covers the rendered network, secret, mounts, non-root user, cgroup, foreground events and status, interruption, immediate exit, a name collision with a persistent container (detached, foreground, dry-run), concurrent containers, abandoned-run reaping, plain down and clean behavior. The pre-fix round-one acceptance pass and the 6,006-test full unit run predate the review fixes and are superseded by the controller's post-fix acceptance run; the contract and spike amendments are in `docs/SPEC.md` S8.9 and `docs/DESIGN-GUIDE.md`.

## CIU-142 — no way to re-record a managed worktree's fork point after a legitimate rebase

**Status:** FIXED 2026-11-04 (ac6d1bc35): `ciu worktree refork LOGICAL [--onto TRUNK] [--json]` plus a `fork_point` status in `inspect`; record schema 6 unchanged (previous value and timestamp live in the refork JSON document only). Tests: `tests/tests/test_ciu_worktree_refork.py`. Filed 2026-10-15 from dstdns package P242 (a 2026-10-04 branch rebased onto current main), ciu 7.16.0 with the run-gate 24.0.0 candidate. Severity Medium. Not a duplicate of CIU-106 or the other fork-point entries, which cover creation and repair, not rebase. Allocated after checking `cmru-release-readiness-20261015`, which already uses CIU-140 and CIU-141.

**Observed.** The worktree record says `fork_point_sha f20fde93...`. After `git rebase main`, `merge-base(main, HEAD)` is `305d8519`. `run-gate gate --worktree "$PWD"` then refuses with `NOT_RUN no-base`, because run-gate SPEC R-35a derives a worktree base only when the merge-base EQUALS the record's fork point. That refusal is correct: a stale record must not choose a base silently. But the only remedy is a hand-passed `--base <sha>` on every later gate invocation. `ciu worktree --help` lists create/adopt/ensure/rm/list/inspect/lease/branches/reap/up/exec; `ensure` repairs from the saved allocation commit and does not re-fork.

**Why ciu owns it.** The record is ciu's (S6 worktree lifecycle). run-gate only reads it, and it is right to fail closed.

**Proposed contract.** A verb such as `ciu worktree refork [<path>] [--onto <trunk-ref>]`:
- It refuses unless the configured trunk is an ancestor of HEAD.
- It refuses on a dirty tree.
- It records the new fork point (`merge-base(trunk, HEAD)`) with a timestamp and the previous value.
- It is idempotent.
- Optionally, `ciu worktree inspect` flags a record whose fork point is no longer the merge-base, naming the verb.

**Oracles.**
- A fixture worktree, rebased onto a newer trunk: after `refork`, run-gate derives the base without `--base`.
- `refork` refuses when trunk is not an ancestor (a branch that diverged, not one that was rebased).
- `inspect` reports the stale record before `refork` and a clean record after it.
- A wrong implementation that writes `HEAD` as the fork point fails the first oracle (the base would equal HEAD, so the changed-line diff would be empty).

**SPEC owner.** S6 worktree lifecycle (instance record); consumer contract run-gate R-35a.

## CIU-143 — `ciu check` misses a Compose network that conflicts with CIU's workspace network

**Status:** **FIXED-gating** (2026-12-18, `f97e1755e`, branch `pkg15-refuse-and-measure`; filed 2026-10-15 from the Topos PWMCP-instance deployment on CIU 7.16.0). Severity Medium. Type: bugfix. Related to S2.8, S8.3, and S13.4a. **Residual, NOT in this package:** oracles 1 and 4 name the SINGLE-STACK path too, and it still runs no static preflight — `ciu check` accepts no `--dir` (its registry options are `--profile`/`--phases`/`--root-folder`/`--live`) and `ciu up --dir` is `engine.main`, which never calls `check_preflight`. That half is registry/adapter surface (a later package owns it); the stage itself is reachable for every profile-mode run, including `ciu up`'s own preflight.

**Resolution (2026-12-18, `f97e1755e`).** A new `network-ownership` stage (`deploy._check_network_ownership`, wired into `_check_stack_config` right after the `compose-render` stage and its YAML parse, so the document is parsed once) reports the contradiction statically and side-effect-free: no hook runs, nothing is written, and Docker is never contacted (an autouse oracle fails the test if `procutil.docker` is called). The compared name is the one CIU itself prepares — `deploy.network_name` when declared, else the generated identity `network` fact, the same `deploy.network_name or facts.get("network")` precedence `ensure_workspace_network` resolves — and the compared field is the network's own rendered `name:`, never its Compose key (an entry without `name:` is created as `<project>_<key>` and cannot collide; flagging it would be a superset refusal). `external: true` (and `external:` as a mapping) is the accepted shape and is never flagged; a distinctly-named Compose-owned network is never flagged either. The finding names the stack, the network key, the Docker name, the source of the compared name (`deploy.network_name` or the generated identity network) and both fixes ("declare `external: true`", "give this Compose-owned network a different name"), and it is exit 2 like every other static stage. Oracles: `tests/tests/test_ciu_143_network_ownership.py` drives the REAL `action_check` for the three required arms (arm 1 fails and names everything, arm 2 `external: true` passes, arm 3 a distinct name passes) plus the negatives that keep it from crying wolf (absent `external` = the same ownership claim, a key-only entry, no `networks:` block, a null network body, a non-mapping `networks:` block, no declared name and no identity fact, and the identity-derived case). Controlled-wrong: disabling the finding turns six arms RED and leaves every negative green, i.e. the negatives do not depend on the finding existing. Profile-mode `ciu up` inherits the refusal through S13.4c's `check_preflight` (CIU-64).

**Observed.** The Topos root sets `deploy.network_name` to its CIU-derived workspace network. Its `pwmcp-instance` stack renders that same name as the Compose `default` network with `external: false`. CIU ensures the workspace network before Compose starts; Compose then rejects the existing network because it lacks Compose's `com.docker.compose.network=default` label. `ciu check` passed, the image was pulled, and `ciu up --dir pwmcp-instance` failed only at `docker compose up` with the network-label error. A preceding plain `ciu up` with an empty default profile also created the workspace network and reported that no stacks were selected, but the direct stack command reproduces the ownership collision on its own.

**Why CIU owns this gap.** The consumer's immediate configuration remedy is to declare the CIU workspace network external, or give its Compose-owned network a distinct name. CIU's config preflight owns the contract that makes this mismatch fail early and clearly: a clean static check must not certify a rendered stack that is guaranteed to conflict with the workspace network CIU prepares.

**Required contract.** Before any image pull or Compose invocation, `ciu check` and `ciu up` identify a selected stack network whose rendered name equals `deploy.network_name` while `external` is false. The error names the stack/network and explains both valid fixes: set `external = true` for the CIU workspace network, or use a different name for a Compose-owned network. `--dir` and profile selection report the same finding. Independent Compose-owned networks with distinct names remain valid; an external workspace network passes.

**Oracles.** (1) A fixture with `name: {{ deploy.network_name }}` and `external: false` fails `ciu check` with the ownership mismatch, without Docker calls; `ciu up` refuses before pulling images or starting Compose. (2) The same fixture with `external: true` passes and uses CIU's workspace network. (3) A Compose-owned network with a distinct name passes and is created by Compose. (4) Both single-stack and profile-selected deployments report the same owning stack and network.

**SPEC owner.** S2.8 (workspace network preparation), S8.3 (single-stack deployment), and S13.4a (static config validation).

## CIU-144 — the CIU-117 image-scoping notice goes to STDOUT and breaks `ciu resolve --json` / `ciu check --json` in a linked worktree

**Status:** FIXED 2026-11-04 (428f19310): the notice at `engine.scope_worktree_compose_images` now writes to stderr; `test_scope_worktree_image_check_accepts_explicit_primary_map_and_no_change` asserts it moved (stderr) rather than vanished. Filed 2026-10-15 from dstdns package P243 (LANE-REPAIR), ciu 7.16.0. Severity Medium. Type: bugfix. Same class as CIU-84 (stdout writes on a `--json` path, S13.4a), introduced afterwards by CIU-117.

**Observed.** In dstdns's linked worktree `.worktrees/p243-lane-repair`, while `infra/seeded-targets/ciu.compose.yml.j2` still declared a Compose `build:`, `ciu resolve --json` with that stack selected wrote `[CIU-117] project-built images use worktree tag suffix '<suffix>'` as its first stdout line, so the runner's identity-cache hook and every `json.loads` consumer failed with `JSONDecodeError: Expecting value: line 1 column 1`. After dstdns removed its last `build:` (P243 O4, AGENTS §4.3) the same invocations print a clean document, which is consistent with the mechanism below: the notice fires only when scoping changed the rendered Compose.

**Mechanism (source).** `cli._resolve_identities_cli` -> `deploy.resolve_identities` (`deploy.py:431`) -> `engine.scope_worktree_compose_images` (`deploy.py:569`), which ends with a bare `print(f"[CIU-117] project-built images use worktree tag suffix {suffix!r}", flush=True)` (`engine.py:1278-1281`) whenever `scoped != rendered_compose`, i.e. a linked worktree (`suffix is not None`) and at least one service with a `build` declaration (`image_isolation.compose_may_require_image_scoping`). The CLI then prints the JSON document after it. `deploy._check_stack_config` (`deploy.py:3828`) reaches the same function, so `ciu check --json` has the same pollution; CIU-84's oracle `test_check_json_stdout_is_exactly_one_json_document` does not cover a linked worktree with a `build:` stack, which is why it stayed green.

**Why CIU owns it.** S18 (`ciu resolve`) and S13.4a (`ciu check --json`) promise exactly one JSON document on stdout. The consumer cannot filter it safely: stripping non-JSON lines is a workaround that hides the next regression.

**Required contract.** Diagnostic and informational lines go to stderr on every code path a `--json` verb reaches (or through the logger that already routes to stderr); stdout carries only the JSON document. The notice may stay on stdout for human verbs (`ciu up`, `ciu render`) if that is intended, but the decision belongs at the CLI edge, not inside `engine`.

**Oracles.**
1. A fixture linked worktree whose selected stack declares `build:`: `ciu resolve --json` stdout parses with `json.loads` as one document and stderr contains the CIU-117 notice.
2. The same fixture: `ciu check --json` stdout is exactly one JSON document (extend CIU-84's oracle with this shape).
3. The primary checkout and a linked worktree without any `build:` stay byte-identical to today.
4. Controlled wrong implementation: deleting the notice entirely passes oracle 1 but fails the stderr half of it, so the test must assert the notice moved, not vanished.

**SPEC owner.** S18 (resolve data surface), S13.4a (check JSON contract), S6 CIU-117 worktree image isolation.

## CIU-146 — `ciu down --profile` / `--phases` stop every project container; the selection is parsed and then ignored

**Status:** FIXED 2026-11-04 (98fd3677d). Filed 2026-10-15 from dstdns (deep-review run, main 02ed2c8b), ciu 7.16.0. Severity High. Type: bugfix. Related to CIU-127 (`down --dir`, the per-stack stop), but CIU-127 assumed that profile-wide stop already worked.

**Observed.** On dstdns main, with 26 project containers running (core, db, runner, apps, workers, identity, observability and seeded), the operator wanted to free memory while keeping the runner. They ran:
`ciu down --profile apps --profile worker-io --profile worker-db --profile identity --profile observability --profile seeded`
It printed `Active service profile(s): apps,worker-io,worker-db,identity,observability,seeded` and then stopped all 25 running containers. That included `vault`, `consul`, `redis` (profile `core`), `postgres`, `minio`, `pgadmin`, `adminer` (profile `db`) and `test-runner` (profile `runner`), none of which the named profiles select (`ciu profiles`). A detached gate chain waiting on that runner would have failed against a stopped container. Recovery: `ciu up --profile core --profile db --profile runner --deploy --healthcheck`. Volumes are preserved, so no data was lost.

**Mechanism (source).**
- `deploy.action_stop(config)` (`src/ciu/deploy.py:4413`) takes only `config`. It calls `_matching_containers(config)` (`:4337`), which lists running containers by the anchored `^{project}-{env}-` name prefix, and stops all of them in one `docker stop`.
- The parsed profile/phase selection never reaches the stop action.
- Meanwhile `cli.py:391`/`:406` document `--profile NAME   restrict to the named host profile (repeatable)` and `--phases N,M   restrict to the given phase numbers` for `ciu down`.

**Why CIU owns it.** The selection grammar is CIU's, and so is the help text. A consumer cannot work around it except with raw `docker stop`, which AGENTS-style consumer contracts forbid (CIU is the lifecycle API). The defect turns a narrow, intended stop into a project-wide one without any warning: a silent widening, the most dangerous direction for a teardown verb.

**Required contract.**
- `ciu down --profile P [--profile Q]` and `ciu down --phases N,M` stop only the running containers of the stacks the selection resolves. Resolve each stack's `compose_project` from CIU's resolved identities and list containers by the exact `com.docker.compose.project` label, the same mechanism CIU-127 specifies for `--dir`.
- A bare `ciu down` stays project-wide.
- If a selection cannot be resolved, or restriction is not supported on a path (for example `--host`), the verb refuses with an error naming the flag. It never falls back to the whole project.

**Oracles.**
1. Two profiles with disjoint stacks, both running: `ciu down --profile A` leaves every container of B's stacks running and stops all of A's.
2. `ciu down --phases N` stops only phase-N stacks.
3. Bare `ciu down` still stops every project container (regression guard).
4. An unknown profile name refuses before any `docker stop`.
5. Controlled wrong implementation: today's `action_stop` passes oracle 3 and fails oracle 1, so a test that only checks "something was stopped" cannot pass for it.

**SPEC owner.** S7.8 (`--stop`), S7.4 (host profiles), S10.2a (CIU-127 per-stack stop). v8 mapping: SPEC-V8 S14.1.3 `ciu down --realization R` must keep the same never-widen rule.

## CIU-147 — a changed bind-mounted rendered config does not recreate the container, and `ciu up` reports success

**Status:** FIXED 2026-11-04 (98fd3677d). Filed 2026-10-15 from the dstdns deep review (GUIDE B064 / dstdns backlog B064, first observed in dstdns package P60 on 2026-08-04), ciu 7.16.0. Severity Medium. Type: bugfix.

**Observed.** A service reads a rendered file bind-mounted at `/etc/<svc>/config.toml`. After a re-render changed that file, `ciu up --dir <stack>` finished green and the container kept serving the old values. In P60 `GET .../settings/defaults` returned `{}` while a direct Consul KV read returned correct data, because the process had started 9 minutes before the config file it reads was re-rendered. Distinguishing observation: `docker inspect <container> --format '{{.State.StartedAt}}'` predates `stat -c %y` of the rendered file.

**Mechanism (source).** Docker Compose decides to recreate a container from a hash of the service definition. A bind mount contributes its path, not its file content, so a content change leaves the hash equal. `src/ciu` never passes `--force-recreate` (no match in `src/` or `docs/SPEC.md`) and never compares the rendered file against the container's start time.

**Why CIU owns it.** CIU renders the file, owns the `up` verb and reports its success. A consumer cannot detect the stale process from CIU's output and can only work around it with a raw `docker restart`, which AGENTS-style consumer contracts forbid.

**Required contract.** When `ciu up` re-renders a file that is bind-mounted into a service and the file's content differs from the previous render, the service is recreated (or the verb names the stale service and refuses to report plain success). An unchanged render recreates nothing.

**Oracles.**
1. Render, `ciu up`, change one value in the config template, `ciu up` again: the container's `StartedAt` is newer than the second render's mtime and the process serves the new value.
2. A second `ciu up` with no template change leaves `StartedAt` unchanged.
3. Controlled wrong implementation: `--force-recreate` on every `up` passes oracle 1 and fails oracle 2.

**SPEC owner.** S7.8 (stack deployment) and S8.3 (single-stack deployment).

## CIU-148 — SPEC S15.20 and DESIGN-NOTES D8 cite a dstdns measurement doc that moved

**Mechanism (source).** `docs/SPEC.md` S15.20 ("Full data: dstdns `docs/KSM-OPTIN-MEASUREMENTS.md`") and `docs/DESIGN-NOTES.md` D8 (line 479) point at a dstdns file. dstdns docs-sync W20 merged that file into dstdns `docs/RESOURCE-GOVERNANCE.md` (section 6, dated measurements) and archived the original under `docs/archive/analyses/`.

**Why CIU owns it.** The citations live in CIU's own docs.

**Required contract.** Repoint both citations to dstdns `docs/RESOURCE-GOVERNANCE.md` (sections 4 and 6), or state the data inline.

**Oracles.** `grep -rn KSM-OPTIN-MEASUREMENTS docs` in ciu is empty.

**SPEC owner.** S15.20.

## CIU-149 — `test_forwards_all_options` trips the S16 selected-root refusal, so the registered `ciu` lane fails fast with EMPTY_COVERAGE

**Evidence (2026-10-20).** `run-gate ciu` fails with `R0: FAIL (first failing test: TestWorktreeCreateDispatch.test_forwards_all_options)`, `NO_MEASUREMENT/EMPTY_COVERAGE (exit 3)`, both on a pwmcp-07 branch (`cce3488e4`) and on an origin/main-equivalent worktree (`e334720d3`, ciu code identical to main): logs `/tmp/run-gate/lanes/ciu/051ee6b1ef567417b628a3d8e355e715.log` and `/tmp/run-gate/lanes/ciu/b0096705ee70c4693ca19aecfe97e9ed.log`. Reproduced outside the lane: the test fails with `assert 2 == 0` and stderr `[S16] initial overlay and existing-network options require a selected CIU root; run from that root or pass its path with --root-folder`.

**Mechanism.** The test calls `cli._worktree(["create", "mypkg", "--base", "develop", "--profile", "core,db", ...])` with no `--root-folder`. `ciu/src/ciu/cli.py` (~line 1990) refuses `--profile` and the network/shared-infra options when `_resolve_worktree_ciu_root_cli` finds no CIU root from the working directory; a clean checkout has no `ciu.toml` at the repository root or in `ciu/`, so no CIU root resolves from either working directory and the test (cwd-dependent, never given a root) always hits the refusal. The lane's `--maxfail=1` then stops at the first failure, which leaves the declared coverage artifact unwritten, so Assay reports EMPTY_COVERAGE instead of the test failure (its own warning: "pytest --maxfail can stop the suite after failures and leave the declared coverage artifact incomplete").

**Not caused by** the pwmcp-07 / KI-89 change (no ciu source or test touched; only `ciu/get.py` was re-rendered, and the byte-identity test `TestRenderedInstaller::test_render_is_byte_identical_to_the_committed_file` passes in-process). It also means the byte-identity test has no gate evidence while this stands, because the lane stops before reaching it.

**Required contract.** Give the test an explicit root (`--root-folder` to a temp CIU root, or `monkeypatch.chdir` into one), so it asserts option forwarding rather than cwd luck; consider dropping `--maxfail=1` from the lane (or declaring the failure honestly) so one failure cannot masquerade as an empty-coverage measurement.

**Oracles.** `run-gate ciu` completes with a verdict that reflects the whole suite; the test passes from the lane's cwd.

## CIU-150 — no Docker-host proof that a stack's cgroup parent slice is loaded before container creation

**Evidence (2026-10-21).** The cgprofile-v1.0.0 Sol review (blocker 4) found that `scripts/cgroup-profiler/ciu.compose.yml.j2:94` authors `cgroup_parent: "cgprofile.slice"` outright, and that systemd auto-creates an uninstalled slice with no limits while the container still starts. CIU's `governance_preflight` (`ciu/src/ciu/deploy.py`, the `check_slice_unit` loop) (a) only examines slices resolved from the stack's `[governance]` table, never a compose-authored `cgroup_parent`, and (b) `return`s silently when `governance.check_slice_unit` is inconclusive, which is the normal cockpit case (no systemd PID 1 in the devcontainer).

**Why CIU owns it.** Placement of a deployed container is CIU's supported workflow; the fix needs a probe that runs on the Docker host, not in the cockpit.

**Sol requirement (verbatim).** "The supported deployment workflow needs a Docker-host systemd probe that proves `LoadState=loaded` before container creation; missing or unprovable units must refuse. Test both installed and missing-unit hosts."

**Required contract.** Before creating any container whose resolved `cgroup_parent` (governance OR compose-authored) is a named non-default slice, prove `LoadState=loaded` through a Docker-host systemd probe; a missing or unprovable unit refuses (exit 2) naming the unit and the install step. Do not treat an inconclusive probe as success.

**Oracles.** An installed-unit host passes; a missing-unit host refuses; a cockpit with no host probe refuses (not skips) for a stack that names a non-default slice.

**Interim.** cgprofile 1.1.0 (CGP-110) refuses to start `serve` when `cgprofile.slice` has no finite `memory.max` (`scripts/cgroup-profiler/lib/serve.py` `daemon_slice_bounded`). That guards the one known case after container creation; it does not replace this probe.

**SPEC owner.** S15.G9-1.

## CIU-151 — `ciu worktree rm` cannot find a CIU root in an old checkout; only `--force` works

Severity: Medium. Type: bugfix. Filed 2026-10-21 (BL-01) from the worktree cleanups of 2026-10-05 and 2026-10-21.

**Observed.** In an old checkout, `ciu worktree rm` cannot find a CIU root, refuses, and only `--force` works. Cause (a missing
root marker) is a **hypothesis, not verified**. Evidence: controller report 2026-10-21 (not in repo), quoting an operator/controller
session memory note for the 2026-10-05 run: "`cmru-secret-git-auth` via `ciu worktree rm --force` (ciu clean can't find a root in
an old checkout; force is safe only after checking no containers/volumes/networks for its instance id and no
`vol-*`/foreign-owned files)". The 2026-10-21 recurrence is operator-reported; its exact refusal text is **not recorded**.

**Why it matters.** `--force` skips the resource cleanup that `ciu clean` exists to do, so the operator must first verify by
hand that no container, volume or network of that instance remains. Teardown is the operation an operator reaches for to get
rid of a stale checkout, and it is blocked for an old checkout (compare CIU-115, where a pre-schema-2 identity file blocked it).

**Existing entries checked.** CIU-115 (stale generated file fail-closes `worktree rm`; workaround `ciu env generate`) and CIU-134
(partial removal) are related but not the same: here no root is found at all, so there is nothing for `env generate` to repair.

**Required contract.** For a worktree whose record exists in the shared worktree records but whose checkout has no findable CIU root,
`rm` derives the instance identity and root offset from the exact shared record, verifies that the primary checkout contains the
same committed CIU root at that offset, runs identity-scoped `clean` there, and only then removes the checkout. It refuses if the
record, root, or identity cannot be verified; `--force` retains its separate meaning of continuing after an unsuccessful clean.
Oracle: a temporary Git fixture with the target marker and local CIU record removed uses the recorded identity through the
primary CIU root and removes the target only after cleanup succeeds.

**Status (2026-11-02): OPEN — implementation and simulated-path coverage are present; live stack verification remains required.**
`ciu worktree rm` reads the local record or its cross-checked shared-ledger snapshot, confirms the exact checkout path, branch,
and root offset, and verifies the committed root in the primary checkout. Markerless cleanup passes the target's physical CIU
root to `ciu clean --expected-checkout`; a physical root from the old checkout's generated facts is used only after matching
the logical root, instance ID, and the physical-root resolver that stamps Docker labels. The deploy guard compares that
physical path with the primary's generated physical root and still rejects the primary instance ID. Regression tests use a
physical label prefix different from the checkout's logical path; the live owner-label behavior has not yet been verified on a
stack, so CIU-151 stays OPEN until that probe is recorded.

The N1 follow-up treats the second ignored-state inventory as the state left for Git checkout deletion and reports grouped
entries removed by `ciu clean` separately as `removed_by_clean`. It refuses new, reclassified, newly unsized, or growing state,
while allowing entries that clean removed or shrank. The exact protected-state flag is retry-safe: after a partial failure,
the same exact branch name is accepted when the protected state is already gone. The N3 follow-up caps refusal messages at 20
paths plus the total count; failure JSON retains the complete `uncommitted_changes` list. `--force` can continue after failed or
unverifiable cleanup and strand resources, so it is not a cleanup remedy. Git permission failures after successful cleanup use CIU-134's separate exact-branch retry.

**Verification (2026-11-02):** focused worktree, CLI, and identity tests passed
(512 passed) under the simulation plugin. The full CIU suite also passed under
that plugin (4,807 passed, 9 skipped, 15 warnings); `cli.py`, `deploy.py`, and
`worktree.py` each retained 100% line and branch coverage, with 100% overall
coverage. The skips are environment-dependent. CIU-151 remains OPEN because
the owner-label physical-path behavior still needs a live stack probe.

## CIU-152 — worktree record schema v6: pin `base_ref` to the fork SHA and name the moving base separately as `base_branch_ref` (run-gate's R-35a reader already ships)

**Status:** FIXED in the ciu 7.18 wave (CIU-135 added record schema 6: `src/ciu/worktree.py` `WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION = 6`, emitting `base_ref` as the pinned fork SHA and `base_branch_ref`); originally filed 2026-10-27 from the run-gate 24.1.0 wave as the producer-side contract.

**Context.** run-gate 24.1.0 reads `ciu.worktree-instance.json` schema v6 (`run_gate.py` `_usable_recorded_branch_base`,
`CIU_BASE_BRANCH_SCHEMA_VERSION = 6`; docs `run-gate-project/docs/DESIGN-GUIDE.md` "ciu record schema v6", `CONSUMERS.md`,
SPEC R-35a) and refuses v7+. ciu today emits v1..v5 (`src/ciu/worktree.py:75-79`) with a symbolic `base_ref`; no v6 exists
yet, so the reader is a run-gate-side statement of the contract it expects.

**Required contract when ciu bumps to v6.** `schema_version: 6`; `base_ref` = the pinned FULL fork commit id (40/64 hex),
equal to `fork_point_sha`; a new `base_branch_ref` = the canonical LOCAL branch name the tree was forked from (plain
gate-safe text; never `refs/heads/...`, a tag, a remote-tracking ref or a SHA), or JSON null when ciu cannot name one
(adopt, tag, raw commit). run-gate anchors every freshness clause on `refs/heads/<base_branch_ref>` and hands the judge
`fork_point_sha`; any deviation degrades with a `--base` remedy. If ciu's v6 ends up shaped differently, run-gate's reader
must change in the same release wave.

**Second reproduction, 2026-10-19 (cleanup of 18 old checkouts).** Seven recorded checkouts were refused by `ciu worktree rm` with `[no-ciu-root]` ("no CIU root above the checkout"); the message names the cause (the generated-defaults template marker is absent above the checkout), which confirms the missing-marker hypothesis for this shape. The only offered ways out were `--force` (skips the resource cleanup `ciu clean` exists for) and `--root-folder`; a rootless record should be removable by the documented path, or the refusal should name a safe one. No resources were touched; the checkouts were left for an operator decision.

## CIU-154 — worktree pruning discards ignored, resumable state that the branch survey never shows

**Status: FIXED (2026-11-02).** Filed 2026-10-15 (as CIU-143 on an unmerged branch; renumbered CIU-154 on integration because main assigned CIU-143 to the Compose-network check) from a controller observation made while reviewing CIU-134. Severity High: the loss is silent and irreversible, and the state it destroys is expensive (a mutation campaign restarts from mutant #1). At filing, this entry defined the contract and oracles without implementation; stage 1 now implements them in S16.8 and `worktree rm`. SPEC owner: S16.8 (branch hygiene).

**Observed (measured 2026-10-15 in a throwaway repository, then read in the code).**
- `branch_hygiene` (`ciu/src/ciu/worktree.py`, the `dirty` computation) runs `git status --porcelain` in each branch's checkout. That output never lists ignored files, so a checkout whose only content beyond Git's index is ignored is `dirty: false`.
- `prune_branches` then runs plain `git worktree remove <checkout>`. Git's cleanliness test is the same "no tracked modification, no untracked file" test, so it succeeds, and it deletes the ignored files with the directory. Measured: a worktree with an ignored `.assay/progress-lane.jsonl` and an ignored `__pycache__/` had empty porcelain output, `git worktree remove` exited 0, and the checkout and both ignored entries were gone.
- Here `.assay/` is ignored at the root (`.gitignore:355`) and holds exactly what AGENTS.md says it holds: the `--resume` state and `--progress` stream of every assay lane, "git-ignored … never in the judged tree". This repo's default worktree layout is `.worktrees/<branch>`, so such checkouts are ordinary unmanaged ones, which is the population `-y` is allowed to prune (a CIU-managed checkout is categorised `managed-instance` and skipped).
- The wording compounds it: the survey hint says the `prunable` branches "are fully merged and safe to remove". "Merged" is a statement about commits; "safe" is a claim about the checkout that the check cannot support.

**Why this is a check-narrower-than-its-message defect.** The status the survey reports is "this checkout holds nothing the operator would miss". The comparison it performs is "Git has no tracked or untracked changes here". The two collapse different real conditions into one value: a checkout with nothing but regenerable cache, and a checkout holding hours of mutation progress, both read `dirty: false`. AGENTS.md "A check is only as strong as what it actually compares" asks for both directions to be checked: here the dangerous condition is reported as benign (progress reported as nothing), and the fix must not swing to the opposite error of reporting every cache as dangerous (oracle 4).

**Safety contract (normative for the future work item).**
1. **The survey exposes ignored state.** Each branch entry that has a checkout gains an `ignored_state` field: the checkout's top-level ignored entries, each with a `class` and a bounded size fact (file count and bytes, capped, never following symlinks and never walking into a directory beyond the cap). `dirty` keeps its present meaning (tracked or untracked-not-ignored, as Git reports) and the docs say so; it is not widened, because every consumer of the field relies on that meaning.
2. **Classes are a closed vocabulary decided by a fact, not a heuristic.** A class is `protected` only when the tool that owns the path documents that the content is resumable and not regenerable. The initial table, in CIU, is: `protected` = the git-ignored assay state directory (`.assay/`, owner: assay; resume state and progress stream), and CIU-owned persisted data (`vol-*` stack volume directories, which hold stack data). `regenerable` = files CIU or a toolchain rewrites on demand (`ciu.env`, `ciu.instance.generated.toml`, the instance record, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`). Everything else is `unclassified`. Ordinary caches are not protected: a cache is never `protected` unless its owner documents otherwise, and adding a class is a reviewed change to the table with the owner's document cited.
3. **Only `protected` state blocks.** `unclassified` and `regenerable` entries are disclosed but never block `-y`, so the guard cannot cry wolf on a healthy estate (AGENTS.md corollary: a refusal whose condition matches ordinary, legitimate state gets switched off). `unclassified` is shown with its size so the operator can reclassify it; it is not silently treated as either.
4. **A new category.** `BRANCH_CATEGORIES` gains `merged-protected` (merged, Git-clean, holds `protected` state), parallel to `merged-dirty`. A `merged-protected` branch is not `prunable`.
5. **`--yes` never discards protected state.** `-y` prunes exactly `prunable` and reports each `merged-protected` branch as skipped with the protected paths and sizes. Discarding requires an explicit disposition naming the exact branch: `--discard-protected-state BRANCH` (repeatable; exact names, no glob and no `all`, so one flag cannot authorise an unseen set). The result lists what was discarded (path, file count, bytes) so the loss is recorded even when intended.
6. **Indeterminate is not empty.** If ignored state cannot be enumerated for a checkout, that checkout is never `prunable` and the entry reports the failure and its cause (AGENTS.md anti-pattern 2, absence for emptiness). `ignored_state: []` means "read, and none".
7. **Honest wording.** The hint no longer says "safe to remove". It says what was checked: "fully merged, no tracked or untracked changes, and no protected ignored state; ignored caches that `-y` will delete are listed per branch". `README` / `DESIGN-GUIDE` / `CONSUMERS` / `FEATURES` say the same, and the DESIGN-GUIDE records why `dirty` was not widened.
8. **Same primitive, same rule.** `ciu worktree rm` adopts the same ignored-state classification and exact disposition, protects any `vol-*` path component below nested CIU roots, and requires separate exact consent for tracked or non-ignored untracked changes. It rechecks both state inventories immediately before deletion. The stage-2 permission-specific retry extends the stage-1 phase report without combining protected-state discard consent with root consent.

**Disposition.** The first class table is static inside CIU: `.assay/` and any `vol-*` path component are the evidence-backed protected paths, and a per-tool declaration marker has no consumer yet. Add a class only with owner documentation and a reviewed change to the closed vocabulary.

**Oracles (behavioral; each asserts filesystem and Git outcomes, not command strings; none is timing-based).**
1. *Protected state is exposed.* A real repository with `.assay/` git-ignored, a merged branch whose linked checkout contains `.assay/progress-lane.jsonl` and `.assay/state/resume.json`, and an otherwise clean tree: `git status --porcelain` is empty, yet the survey reports category `merged-protected`, lists `.assay` as `protected` with its file count and bytes, and the hint does not call it safe to remove.
2. *`-y` preserves it.* On that fixture, `branches -y` leaves the checkout, both files (byte-identical) and the branch in place, and reports the branch as skipped with the reason. A porcelain-only implementation fails oracle 1; a "remove then warn" implementation fails this one.
3. *Explicit disposition discards exactly what was named.* `--discard-protected-state <that branch>` removes the checkout and branch and lists the discarded files; a second fixture branch with the same `.assay/` content, not named, survives the same invocation intact.
4. *Benign state is not over-blocked.* An identical fixture whose only ignored content is `__pycache__/` and `.pytest_cache/` stays `prunable` and is removed by `-y`, with the caches disclosed in the survey. An "any ignored file blocks" implementation fails this one.
5. *CIU-owned data versus regenerable files.* A checkout with a populated `vol-*` directory is `merged-protected`; one with only `ciu.env` and a generated overlay is `prunable`.
6. *Unknown content is disclosed, not guessed.* An ignored top-level `scratch/` is reported `unclassified` with its size, does not block, and is not described as protected.
7. *Indeterminate is not empty.* With enumeration of ignored state made to fail for one checkout (fault injected at the Git call boundary), that branch is not `prunable`, the failure is reported with its cause, and `ignored_state` is not `[]`. A fail-open implementation removes it.
8. *Symlinks are not followed.* An ignored `.assay` that is a symlink to a directory outside the checkout is reported without sizing the target, and pruning (when permitted) removes only the link, never the target's contents.
9. *Wording and docs.* The survey hint and all four user documents carry the new wording, every example parses with the shipped loader, and every cross-document anchor resolves (the AGENTS.md documentation tests).
10. *`rm` parity.* `ciu worktree rm` on a managed checkout holding `.assay/` progress refuses without the same explicit disposition and, with it, reports what was discarded. Implemented in stage 1.

**Not covered here.** Whether `.run-gate/` evidence and the assay state should be one class or two, and whether a mutation lane's evidence belongs to the owner tool's own retention policy, are questions for run-gate and assay; this entry lists only what CIU can evidence today.

**Disposition (2026-11-02): FIXED.** Survey entries now include grouped ignored paths, evidence-backed classes, bounded file/byte
counts, and cap/error facts without following symlinks. `dirty` retains its Git meaning. Protected `.assay/` state and any
`vol-*` path component, including below nested CIU roots, require exact branch consent; `rm` separately requires exact consent for
tracked and non-ignored untracked changes. `rm` inventories ignored state and Git status again immediately before checkout
deletion, reports the second inventory, and allows only the verified byte-count rewrite of its own record when clearing a lease.
Unreadable protected entries remain classified and unsized, with the CIU-134 permission-specific retry named in the refusal when Git reports an actual EACCES/EPERM deletion failure.
Logs, artifacts, evidence, and other ignored paths are unclassified, disclosed, and removed. Checkout-deletion failures disclose
partial removal. The full hermetic CIU suite passes (4,767 passed, 9 skipped) and CIU's touched CLI, deploy, and worktree modules
have 100% line and branch coverage.

## CIU-153 — `ciu worktree rm` always deletes the branch, even one that is not merged, and has no way to keep it

Severity: High (silent loss of the only ref to unmerged commits). Type: bugfix. Filed 2026-10-27 (release wave) from the 2026-10-19 worktree cleanup record.

**Observed (ciu 7.16.0, 2026-10-19).** `ciu worktree rm LOGICAL -y` removes the checkout and then also deletes the checked-out branch ref. Nothing documents this: CONSUMERS.md section 5 documents only "`ciu clean` then `git worktree remove`", and the `-y` help text is silent about the branch. In one cleanup batch the removal deleted the branch of a merged checkout (benign; restored with `git branch NAME SHA`, and the ref list matched the baseline) and, in a second phase, 36 further branches, 12 of them not merged into the base. An unmerged branch that is the sole holder of its commits becomes reachable only through the reflog, with no prompt and no warning. The mechanism is the shared lifecycle's `remove_workspace(delete_branch=True)` default (libraries/worktree), which runs `git branch -D` unconditionally.

**Why this is a defect.** `ciu worktree branches` already applies the correct safety (a branch is prunable only when it is an ancestor of the base); `rm` applies none, so the same operator intent ("remove this checkout") carries a destructive side effect that the survey verb refuses.

**Required contract.**
- `rm` deletes the branch only when it is an ancestor of the base ref (the `branches` rule) or the operator names it explicitly; otherwise it keeps the branch, says so, and prints the tip commit.
- Add `--keep-branch` (keep unconditionally) and `--delete-branch` (the explicit, named destructive form for an unmerged branch). Whether keeping becomes the default in every case is an operator decision; the minimum is the merged-only safety above.
- Document the branch behaviour in CONSUMERS.md section 5, the DESIGN-GUIDE and the verb's `--help`.
- Report the branch outcome in the removal output (when the parked CIU-134 per-phase report ships, as its `branch_removal` phase: `deleted`, `kept-unmerged`, `kept-by-option`; until then in the existing removal message).

**Oracles.** (1) A managed checkout whose branch holds a commit not in the base: after `rm`, the branch ref exists with the same tip and the output says it was kept. (2) A merged branch is deleted as before. (3) `--keep-branch` keeps a merged branch. (4) `--delete-branch` on an unmerged branch deletes it and prints the lost tip. (5) A detached checkout reports `skipped-detached`.

**Disposition (2026-11-02): FIXED.** Default removal deletes only a tip proven merged into the recorded base branch; otherwise it keeps and reports the branch and full tip. `--keep-branch` and `--delete-branch` expose explicit choices. The library compares the exact pre-cleanup tip before deleting a selected branch. Branch outcome is included in human output, JSON, and the phase report.

## CIU-155 — the test suite must run without an installed CIU distribution

**Observed.** The CIU lane imports the selected checkout's source tree, not an
installed CIU distribution. Several tests called `monkeypatch.undo()` to clear
one temporary behavior, which also removed fixture-owned patches such as
`fake_generate_env`. A later worktree creation then started the real
`python -m ciu.cli` child from a temporary repository, where CIU was not
importable. An editable installation in the development environment masked the
failure.

**Required contract.** The full suite passes when its parent process imports
CIU from the checkout while child Python processes have no CIU distribution.
Tests that intentionally launch a real CIU CLI provide the checkout source
path explicitly; temporary patches restore only their own behavior.

**Disposition (2026-11-02): FIXED.** Tests now use scoped monkeypatch contexts
or restore only the targeted attribute. The source-only simulation passed the
full suite (4,761 passed, 9 skipped), and the two touched modules passed under
the normal estate interpreter (392 passed).

## CIU-156 — protected-state consent shows no reason, and size alone now triggers it

**Status: FIXED (2026-11-02).** Any ignored tree over 10,000 files or 1 GiB (a worktree `.venv` or `node_modules`) is
classified protected, so `rm` needs `--discard-protected-state` and `branches -y` skips it. `protected_reason` (`name`,
`descendant`, `walk-capped`, or `unreadable`) appears in both the human message and JSON. Tests cover each reason and schema-2
output.

## CIU-157 — the post-clean recheck refuses a harmless class downgrade

**Status: FIXED (2026-11-02).** The observed recheck refusal occurred when an entry shrank below the size threshold or lost its
protected descendant and changed from protected to a lower class (`worktree.py` `_ignored_state_changed`). The recheck now
permits that downgrade and refuses only escalation or growth. Temp-checkout tests exercise both conditions.

## CIU-158 — the ignored-state walk has no total limit per checkout

**Status: FIXED (2026-11-02).** Previously, the 10,000-file limit applied per ignored entry, so a checkout could trigger about
100 million `lstat` calls; `rm` walked twice and the `branches` survey walked every checkout. A single 100,000-entry budget now
spans all ignored roots in a checkout; unvisited paths are protected with reason `walk-capped`. A multi-root test verifies the
shared budget and fail-closed remainder.

## CIU-134 / CIU-151 status after stage 2 (2026-11-02)

CIU-134 is FIXED by the consented retry, durable resume checkpoint, and exact-path S6.5 helper described above. CIU-151 remains
OPEN until the physical owner-label path behavior is verified on a live stack. Tests used temporary Git repositories and did
not invoke a privileged helper against a real checkout.

## CIU-159 — `ciu worktree create/rm` should snapshot and delete the project's declared CoW paths

**Status: OPEN.** Depends on `libraries/cowtree` COW-BL-01 (declaration schema) and COW-BL-02 (provision and worktree
operations). Estate convention: AGENTS.md "Directory conventions and VM files".

**Decision (operator).** Ciu stays agnostic of `artifacts`, `vm-lab` and `downloads`. The project declares its CoW-managed
gitignored paths in the shared cowtree schema (`path`, `mode` = `clone-from-main`, `compression`, `fallback`); ciu reads the
declaration only through cowtree. The checkout, with `.worktrees/` inside it, lives on the CoW filesystem. Worktrees still come
from git. No mount-over, no `MDT_*` or other environment path override.

**Required behavior.**

- **`worktree create`.** Run `git worktree add`; then, for each declared path, snapshot main's subvolume into the worktree and
  restore the tracked placeholder files (`README.md`, `.gitignore`) from the worktree's own branch, so `git status` is clean
  right after creation. A path without a main subvolume (main not provisioned) is created as an empty folder with the
  placeholder, and one INFO line says main is not provisioned.
- **Plain host (fallback).** The checkout is not on a CoW filesystem, or the backend is unavailable: each declared path stays
  the empty committed placeholder and ciu prints one INFO line per path. Exit status is unchanged, and nothing is retried.
- **`worktree rm`.**
  - Delete the declared subvolumes with the subvolume-delete ioctl before removing the tree (never `rm -rf` into a subvolume).
  - Keep the protected-state report: declared paths still count as ignored state (CIU-156/CIU-158 classes), and the consent
    flag still gates discarding them.
  - Refuse when a foreign mount sits under the worktree, with "detach <path> first" (the check is shared through
    `libraries/worktree`, WT-OW-01).
- **Persistence.** Content a worktree should keep is copied (reflink) to main's declared path by the user; ciu does not merge
  back, and the worktree-create message says so once.
- **Provisioning is not ciu's job.** Creating the subvolumes in main is the cowtree provision operation, run by the project's
  setup or by an explicit `cowtree provision` call; ciu never provisions on `worktree create`.

**Acceptance.**

- Temp-checkout tests with a FakeBackend: create on a provisioned main (snapshot, then restore, clean status), create on an
  unprovisioned main (empty folder plus INFO), plain-host fallback (one INFO per path), rm deleting declared subvolumes in order,
  rm refusing under a foreign mount, rm with protected state needing consent.
- One live btrfs run on the tester host proves a clean `git status` after create and no residue after rm.
- Nothing in `ciu/` names `vm-lab`, `downloads` or `artifacts` outside tests.

<!-- Id note (2026-11-04): CIU-159 is the highest id on main and on all fix-ciu-* branches at filing time; verify before merging. -->

## CIU-160 — `docker_gid` is derived by `stat` of the effective Docker socket; the `DOCKER_GID` input and the `ciu.env` key are removed

**Status: FIXED IN THIS BRANCH (PKG-7, `ciu-pkg7-docker-endpoint-20261217`, 2026-12-17).** Filed 2026-11-04. Implemented as designed below, with one design point corrected against the code: the classic default probes `/var/run/docker.sock` (the Docker client's own default) BEFORE the `/var/run/docker-host.sock` relay mount, and the derivation additionally refuses a socket it can find but cannot `stat` (naming the path and the OS error). An exported `DOCKER_GID` is IGNORED with one stderr WARN when it disagrees rather than refused: refusing would break environments where CIU itself has already seeded the derived fact (`[ciu.instance.machine] docker_gid` -> `os.environ`), and this entry's requirement is that a stale value cannot silently WIN — it does not. Tests: `tests/tests/test_ciu_pkg7_docker_endpoint.py` (real AF_UNIX socket, absent-endpoint refusal naming all three paths, no `getgrnam` call, no `ciu.env` key, fact still seeded from the record) plus the updated `test_ciu_worktree_create_without_docker_gid.py`.

**Problem.** `_detect_docker_gid` (`workspace_env.py:511-526`) tries the `DOCKER_GID` environment variable, then `stat` of
`/var/run/docker{-host,}.sock`, then `getgrnam("docker")`, and raises "DOCKER_GID not found" otherwise. The result is persisted into `ciu.env`
(`:2036`) and feeds hostdir ownership (`engine.py:757-788` `CONTAINER_UID:DOCKER_GID 0775`), secret chowns (`secrets/materialize.py:206,384`),
TLS readability checks (`workspace_env.py:1007-1095`) and the TLS helper container's `user_uid:docker_gid` (`:1021`). In the cockpit the socket
is `/run/docker-api/docker.sock` (`DOCKER_HOST`), a path the stat fallbacks no longer probe, and `getgrnam("docker")` inside an image can name
another gid; the persisted number is a machine fact wrong on any other host. Seen 2026-11-04: `ciu worktree create` aborts multi-root
preparation with this message (CIU-161).

**Decision record (operator, 2026-11-04, binding).** The cockpit uses the fixed `mdt-docker` group (gid 2751, mdt-cockpit MDT-053/054) on the relay
socket; every consumer derives the gid by `stat` on the socket it mounts. The ciu env key is removed from the ciu.env writer with NO alias.
New acceptance criterion from the operator: repo tools must keep working when a user does NOT use the mdt cockpit.

**Design.**

- `docker_gid` becomes a value computed on demand by `stat` of the effective socket: `DOCKER_HOST` when it is `unix://...`, else
  `/var/run/docker.sock`, then `/var/run/docker-host.sock` (the old second probe); gid 0 or an unreadable socket gives one clear error naming the
  path that was read and the remedy ("the user needs the docker access of this environment"), never a group name.
- The `DOCKER_GID` environment input is no longer read. A set `DOCKER_GID` env var or a `DOCKER_GID` key in an existing `ciu.env` is refused with
  a message naming the replacement (derived from the socket) so a stale file cannot silently win.
- The `ciu.env` writer stops emitting the key; consumers inside ciu (hostdirs, secrets, TLS helper, checks) call the one derive function.
- Ownership coupling stays as is (`hostdir_group` decoupling would be a separate change); migration note in `docs/CIU.md`: `chgrp` existing
  hostdirs per the mdt-cockpit README recipe after the group change.
- `getgrnam("docker")` fallback removed.

**Acceptance criteria.**

- Unit tests: `DOCKER_HOST=unix://<tmp socket>` with an arbitrary gid is read; default paths; missing socket error text; `ciu.env` with
  the old key is refused; no `DOCKER_GID` key is written; hostdir and TLS paths use the derived gid.
- Grep test: no `DOCKER_GID` in `ciu/src` except the refusal message.
- **Non-mdt path (operator criterion).** A test and a CONSUMERS note: on a plain Debian host or a non-mdt devcontainer the gid comes from the
  socket actually used, a user with only the normal docker access works, and nothing requires `mdt-docker` or the mdt cockpit.

**Test plan.** Unit tests with temp sockets and monkeypatched `stat`; one cockpit run of `ciu env generate` showing no key and a correct hostdir owner.

**Dependencies and order.** After mdt-cockpit MDT-053/054 (the group exists) for the live check; the code can land earlier because it only reads
the socket. Unblocks CIU-161 for the cockpit case.

## CIU-161 — `ciu worktree create` fails multi-root preparation with "DOCKER_GID not found" and ignores the requested `--branch` name

**Status: FIXED 2026-11-05 (branch fix-ciu-161-20261105; CIU-160's full redesign was NOT part of it; it landed with PKG-7, 2026-12-17).** Cockpit repro: `DOCKER_GID` unset and the relay socket at `/run/docker-api/docker.sock` made `_detect_docker_gid` miss it; the gid is now `stat`ed from `DOCKER_HOST` first. Preparation passes `CIU_PREPARE_WITHOUT_DOCKER_GID=1` to its `ciu env generate` children, so a missing group id downgrades to an empty `DOCKER_GID` + one INFO line, and an absent Docker socket skips the runtime-network uniqueness probe (INFO); Docker-using verbs keep the hard refusal, now with a remedy. `--branch` is honoured exactly (verified live and by test; the reported rename did not reproduce once preparation completes). Failed preparation still leaves the checkout + record, named with `ciu worktree ensure <name>` as the resume (unchanged contract). Residual: `worktree create` still creates the Docker network when a socket exists (CIU-162).

**Observed.**

1. In the cockpit, `ciu worktree create` stops in multi-root preparation (`worktree.py:5957`, `[S16] multi-root preparation failed ...`) with
   `DOCKER_GID not found. Ensure docker group exists or set DOCKER_GID.` (`workspace_env.py:526`): the env derivation runs as part of preparing the new
   root and the stat fallbacks miss the relay socket (CIU-160 root cause).
2. The created branch is renamed: the requested `--branch` name is not honored (the worktree carries another, generated name).

**Design.**

- Root cause 1 is removed by CIU-160; additionally, preparing a worktree must not require the Docker socket at all unless the root declares
  stacks that use it: a missing socket downgrades to a skipped step with one INFO line, not a hard failure of `worktree create`.
- Root cause 2: trace where the branch name is rewritten (the worktree record or the S16 preparation path) and honor the requested name exactly,
  failing clearly if the name is invalid or exists; a rename is only ever an explicit option, never a silent default.
- `worktree create` must leave no half-created state when preparation fails (branch and checkout either both exist and are usable, or neither).

**Acceptance criteria.**

- Test: `worktree create --branch X` yields branch `X` exactly, on success and on a prepared-with-warning path.
- Test: with no Docker socket and no `DOCKER_GID`, create succeeds for a root without Docker stacks and prints one INFO line.
- Test: a failing preparation step cleans up or names exactly what was left.
- **Non-mdt path.** The same create works on a plain host and in a non-mdt devcontainer (no mdt paths read).

**Test plan.** Temp-repo tests with a FakeBackend for the Docker probe; a live create in the cockpit and on a plain checkout.

**Dependencies and order.** CIU-160 first; then this fix.

## CIU-162 — `ciu env generate` and `ciu up --dry-run` have side effects: they create a Docker network and attach the devcontainer

**Status: FIXED — PKG-11 (2026-12-18) on `origin/main`**: the network step is split and a dry run
REPORTS instead of creating. Verified in the code, not from the row: `deploy.py:7154` passes
`report_only=True`, and `workspace_env.py:2836` derives `plan_only=report_only` from it. Witness:
`0cc489f12` ("make env generate's report_only a stated witness"). **This line said OPEN until
2026-12-23** — the fix shipped and the entry was never closed. (Filed 2026-11-04, observed live the
same day.)

**Observed.** Commands documented as generation or dry-run create a Docker network and attach the running devcontainer to it as a side effect
(shared-infra join in the workspace environment step). A dry run must not change Docker state; an attached network also outlives the command and
shows up in later cleanup, and a name collision across checkouts is the class behind CIU-104.

**Design.**

- Split the env step into a pure derivation (read-only: stat the socket, inspect existing networks) and the join/create step. `env generate` and
  every `--dry-run` run only the pure part; they print "would create network X / attach container Y" instead.
- The real `ciu up`/`ciu env` (non-dry) keeps creating and attaching, with the exact container named in the message.
- Cleanup stays as today for real runs; a dry run leaves nothing to clean.

**Acceptance criteria.**

- A test with a fake Docker client records zero mutating calls (network create, connect) for `env generate` and `up --dry-run`, and the
  expected calls for the real run.
- Docs (`docs/CIU.md`) state which commands are read-only.
- **Non-mdt path.** The pure derivation works with no devcontainer and no mdt paths.

**Test plan.** FakeBackend call-recording tests; one live check that `docker network ls` is unchanged after a dry run (filter to the project's own network name only, no all-container inventories).

**Dependencies and order.** Independent of CIU-160/161; can land in any order.


**Amendment (2026-11-24, from vbpub-edge, tls-edge/vss acceptance on r1002, ciu 7.26.0).** `ciu env generate` on a native host also creates unused networks for consumer stacks (`jitsi-server-8t8og4-863dot-network`, `fluxer-server-8t8og4-yjhhex-network`). They remain after `ciu down`. The close test should cover a consumer stack's network, not only the devcontainer attachment.

**Amendment (2026-11-26, ciu 7.28.0).** `ciu env generate` still creates unused networks for consumer stacks. This reproduces the same side effect. Source: `/workspaces/vbpub/.controller-state/edge/reports/P-edge-11b-400-report.md`, sections 7 and 12 (V2). The close test must confirm that `env generate` creates no unused consumer-stack networks.

**Disposition (PKG-11, this branch — FIXED, unreleased).**
The step is SPLIT as the entry's Design asks. `workspace_env.plan_workspace_network`
(`ciu/src/ciu/workspace_env.py:1394`) is the pure derivation: it stats the endpoint and INSPECTS
the existing network and membership, prints `PLAN_NETWORK_CREATE` / `PLAN_NETWORK_CONNECT`
(defined :1387-1388), and issues no `docker network create` or `docker network connect`.
`ensure_workspace_network(plan_only=...)` (:1624) stops at it (:1675), and every dry-run
entry point passes `plan_only`: `engine.py:3028` (single-stack `--dir --dry-run`) and
`engine.py:3850` (the shipped path). `ciu env generate` — and the per-root `env generate` a
worktree preparation runs (`worktree.py:2168` and `:2174`) — takes
`bootstrap_env_init(report_only=True)` (`workspace_env.py:2745`, called :2811 from
`deploy.py:6790` with `report_only=True`), so it creates no unused
CONSUMER-STACK network either. The real `ciu up` still creates the network and attaches this
devcontainer, naming the exact container; `_prepare_only` (CIU-141) is a real start's preparation
and is unchanged. SPEC S2.8e and `docs/CIU.md` "What is read-only, and about what" state the
contract. Oracle: `tests/tests/test_ciu_162_165_dry_run_purity.py` records zero mutating calls on
the fake client for `env generate` and `up --dry-run`, and the real-run positive still requires
them. **Limit, stated rather than papered over:** the 2026-11-26 amendment asks the close test to
confirm `env generate` leaves no unused CONSUMER-STACK network. That is covered STRUCTURALLY (the
verb now takes the plan-only path, including its worktree-preparation children), but the original
live vss/edge host case was NOT re-run; a live before/after `docker network ls` probe belongs to
the controller, not this package.

## CIU-163 — a standalone CIU root that is not a git repository cannot run `ciu env generate` or `ciu up`

**Status: FIXED — `116c37155` on `origin/main`**, whose body names CIU-163 among the four it fixes
"at the seam". **This line said OPEN until 2026-12-23** — the fix shipped and the entry was never
closed. (Filed 2026-11-04, found while packaging tls-edge as a get.py instance.)

**Observed.** A standalone root (`[ciu] standalone_root = true`) installed by a CMRU installer lives in `<root>/stack/`, which is not a
git repository. `ciu env generate` stops with `[S16.3] git rev-parse --git-common-dir failed ... not a git repository`; with a repository
but no commit, `git rev-parse HEAD` fails; `ciu up` then stops with `[S1.7] .ciu is not gitignored` unless a `.gitignore` covers `.ciu/`.
The same flow as documented for other installed stacks (for example `ciu env generate` in a `/srv/<name>-instance` root with no `.git`;
pwmcp is the candidate to verify) hits the same refusals.

**Workaround in use.** The tls-edge installer adapter runs `git init` plus one empty commit in `<root>/stack` and ships an instance
`.gitignore`. That makes an installed stack depend on git being present and on a repository nobody reviews.

**Design.**

- A standalone root without `.git` is a supported shape: identity (INSTANCE_ID) comes from the physical path only; the git-derived fields
  (common dir, HEAD) are recorded as absent, not fatal.
- `.ciu/` ignore handling: when there is no repository the S1.7 check is skipped (nothing to commit by accident); inside a repository it stays.
- The check that rejects a dirty or uncommitted tree does not apply to a root without a repository.

**Acceptance criteria.**

- Test with a temporary standalone root that has no `.git`: `env generate`, `check` and `up --dry-run` succeed; a root with `.git` and no ignore for `.ciu/` still fails S1.7.
- Docs (`docs/CIU.md`) state the standalone-root shape and that git is optional.
- Once released, the tls-edge adapter drops its `git init` (tls-edge backlog item).
- **Non-mdt path.** The test needs no devcontainer, no Docker socket and no mdt paths (uses the pure derivation of CIU-162).

**Dependencies and order.** After CIU-162 (shares the env-step split).

**Disposition (PKG-6, this branch — FIXED, unreleased).** The Git-derived
fields are recorded as ABSENT. `workspace_env`'s existing `git_context_expected`
hook now also tolerates a repository whose `HEAD` does not resolve (a fresh
`git init`), through `worktree.repository_without_commit`, while a repository
that exists and cannot be READ still raises `[S2.8]`. The S16 steps that need
a Git common directory are skipped for a POSITIVELY non-Git root
(`worktree._git_family_absent` → no family allocation lock) and the
managed-checkout record lookup answers "no record"
(`_shared_record_for_checkout`). S1.7's `.ciu/` ignore check was already
skipped outside a work tree and stays enforced inside one, including a repo
with no commit. **Measured live on this branch, no Docker side effects
required:** in a `ciu init` root with no `.git`, `ciu env generate`, `ciu check`
and `ciu up --dry-run` all exit 0; in a root WITH `.git`, one commit and no
`.ciu` ignore, `ciu up --dry-run` still fails `[S1.7]`. The tls-edge adapter
may drop its `git init` once this releases. Witnesses:
`tests/test_ciu_pkg6_s16_git_shape.py` `TestTheNonGitRoot`.
## CIU-167 — `ciu up` of a NEW ciu root inside a linked git worktree always fails S16.3 ("derived primary CIU root ... does not exist")

**Status: FIXED — `116c37155` on `origin/main`**, whose body names CIU-167 among the four it fixes
"at the seam"; PKG-7's report (`2e3a90855`) records the CIU-167 correction as "already delivered by
PKG-6". **This line said OPEN until 2026-12-23** — the fix shipped and the entry was never closed.
(Filed 2026-11-04, observed live the same day on `voice-screen-share/fluxer-server`.)

**Observed.** A ciu root that exists only on a feature branch (a new project, not yet merged) cannot be started from its own worktree: `ciu up` renders
and writes everything, reaches `docker compose up`, then aborts with
`[S16.3] derived primary CIU root <primary>/<offset> (primary worktree <primary> + offset <offset>) does not exist`. `worktree.primary_ciu_root`
raises when the offset directory is absent in the primary checkout, and `worktree_budget_slot` calls it unconditionally, so the failure happens even
when no `[ciu.worktree]` policy and no `CIU_MAX_CONCURRENT_WORKTREES` exist anywhere. The only in-tool workaround is to create an empty directory in
the shared primary checkout; the workaround used instead was running the generated `ciu.compose.yml` + `.ciu/ciu.compose.overlay.yml` with
`docker compose -p <project>` by hand and running the post_compose hook through a small harness (no budget, no lock).

**Design.** A missing derived primary root means "the primary checkout has no policy for this root": treat it exactly like the documented
"absent `ciu.global.defaults.toml.j2` at the primary root" case (no file policy, no Docker query, no lock) when no ambient override is set; keep the
loud error only when `CIU_MAX_CONCURRENT_WORKTREES` is set (a cap that cannot be enforced must not be silently dropped).


- A test with a linked worktree whose CIU root is absent from the primary worktree: `ciu up` proceeds with no cap and no lock, and fails loudly
  only when the ambient cap override is present.
- SPEC S16.3 states the absent-primary-root case next to the absent-template case.
- **Non-mdt path.** Plain git, no devcontainer.

**Related.** CIU-161 (`ciu worktree create` also fails for this class of root), CIU-162 (dry-run side effects hit the same flow).

**Disposition (PKG-6, this branch — FIXED, unreleased; operator decision 2026-12-17, option (a)).**
`worktree._primary_worktree_table` now treats an absent derived primary CIU root
as NO POLICY — no cap, no lock, no lease TTL — instead of letting
`primary_ciu_root` abort the whole `ciu up`; `primary_ciu_root` itself keeps
its `[S16.3]` refusal for any caller that asked it for THE root. **The entry's
claim above that `worktree_budget_slot` "calls it unconditionally" is PARTLY
WRONG about shipped code**, corrected here by measurement: the slot already
begins with `if cap is None: yield; return`, so no Docker call and no lock
happen without a cap. The unconditional call was
`resolve_worktree_cap` → `_primary_worktree_table` → `primary_ciu_root`, and
that is where the abort came from. Loudness is preserved for a CONFIGURED cap:
an ambient `CIU_MAX_CONCURRENT_WORKTREES` is still honoured against a `None`
table, and `worktree_budget_slot` refuses loudly when it cannot enumerate the
family. Witnesses: `TestAbsentPrimaryCiuRootIsNoPolicy` — the absent policy
(no cap/lock/lease), the configured cap's loud refusal, and
`primary_ciu_root`'s own refusal unchanged.

## CIU-164 — in a devcontainer the S6.5 root helper preflight always fails, so `ciu up` cannot create a hostdir owned by any uid but the operator's

**Status: FIXED on branch ciu-triage-20261105 (unreleased; filed 2026-11-04, ops-vss-20261104; `voice-screen-share/jitsi-server`, ciu 7.19.0).** The inconclusive-probe degrade is CIU-181's `_root_helper_cgroup_parent` change; the acceptance case (uid 1000 hostdir through the helper, one warning, no systemd PID 1) is `test_hostdir_uid_1000_created_through_helper_without_systemd_pid1` in `test_ciu_engine_deeper6.py` (docker mocked; the fake-`systemctl` shim form is covered by the governance probe tests).

**Observed.** `ciu up` stops at step 8 with `[ERROR] S6.5 root helper cgroup parent 'dev-interactive.slice' is not verified loaded: systemctl is
present but systemd is not PID 1 in this mount namespace (...) — governed cgroup slices cannot be checked from inside this container; skipping
the slice-existence preflight`. The message says "skipping" but the run exits 1, so the helper that creates/chowns hostdirs for service uids
(declared `uid`/`gid` in `[x.hostdir]`) is unusable from the devcontainer, which is the standard place where agents run `ciu`. Stacks whose images
run as another uid (all four Jitsi images, uid 1000) therefore cannot be started with `ciu up` at all.

**Workaround in use.** Create each `vol-*` dir once, `chown`/`chmod` it with a one-shot root container that bind-mounts the HOST path of the project
(`docker run --rm --user 0 --entrypoint sh -v <host path>:/t <any local image with sh> -c 'chown 1000:1000 /t/vol-x; chmod 0750 /t/vol-x'`); S6.3 then
reports "Exists with compatible ownership" and `ciu up` completes.

**Design.** When the cgroup slice cannot be verified because systemd is not PID 1, the helper preflight must degrade as its own message says (warn, skip
the slice check, still run the helper, with the parent slice taken from `[governance]`), not exit. Alternatively run the check on the host through the
same Docker endpoint (`docker run --pid=host`-free: read `/sys/fs/cgroup/<slice>` via a bind mount of the cgroup2 root, read-only).

**Acceptance criteria.** Test with a fake `systemctl` shim and no `/run/systemd/system`: a hostdir with `uid = 1000` is created and owned by 1000 through the
helper, with one warning. A host with systemd as PID 1 and a missing slice still refuses.

## CIU-165 — `ciu up --dry-run` creates hostdirs owned by the operator, and the next real run refuses them (S6.3)

**Status: OPEN (filed 2026-11-04, ops-vss-20261104).**

**Observed.** `ciu up --dry-run` (step 8 "Creating volume directories") created `vol-web-config` and `vol-prosody-config` in the project root as
`1003:1003` while the declared owner for prosody was uid 100 (the dry-run has no root helper). A following `ciu up --dry-run` or real `ciu up` then fails
`[S6.3] Existing hostdir has incompatible ownership/permissions ... Fix ownership or remove the directory.` A dry run must not leave state that breaks the
real run.

**Design.** Dry-run creates nothing on disk (renders into a temp area or only reports "would create"), or creates dirs only when it can apply the final owner.

**Acceptance criteria.** After `ciu up --dry-run` the project directory contains no new `vol-*` entries; a second dry-run and then a real run behave the same as a run without the first.

**Related.** CIU-162 (other dry-run side effects).

**Disposition (PKG-11, this branch — FIXED, unreleased).**
The behaviour is the pre-existing CIU-227 `plan_only` path of `engine.create_hostdirs`
(`ciu/src/ciu/engine.py:884`, called :3118 with `plan_only=dry_run and not _prepare_only`): resolve, validate, report
`Would create: <path> (<uid>:<gid>, <mode>)`, create nothing; the S6.3/S6.6 refusals and the S6.2
absolute-physical rewrite still apply. This package changes no product code here — it WITNESSES
that the dry run takes it, which is what the entry's Acceptance criteria asks: the oracle
(`tests/tests/test_ciu_162_165_dry_run_purity.py`) runs two real `ciu up --dry-run` passes, then
the REAL Step-8 step and a second real pass, against a control stack that never ran a dry run;
no `vol-*` entry appears, and the real run does not refuse. `docs/CIU.md` lists hostdir creation
among what a dry run does not do.

## CIU-166 — moving a project from a worktree to the primary checkout changes its instance id, project name and named volumes, with no way to keep them

**Status: OPEN (filed 2026-11-04, ops-vss-20261104; observed on `fluxer-server`, instance `bh3dhm` in the worktree, `gfhimt` in the primary).**

**Observed.** `ciu env generate` always derives a new random instance id for a root that has no `ciu.instance.generated.toml` in the new checkout; the file
is regenerated in full even when a copy of the old one is placed there. Compose project, container names (`fluxer-bh3dhm-*` to `fluxer-gfhimt-*`) and named
volumes (`fluxer-bh3dhm_postgres-data` to `fluxer-gfhimt_postgres-data`) change, so a stack started from a feature worktree cannot be taken over by the
primary checkout without losing its data (the old volumes stay behind, unreferenced). Accounts had to be recreated by the user hook.

**Design.** An explicit, documented way to pin an instance id (a key in `ciu.global.instance.toml.j2` or `ciu env generate --instance-id`), honoured when it matches the
`[a-z0-9]{6}` shape; or a `ciu adopt` step that renames the project's named volumes. At minimum the docs of `ciu.instance.generated.toml` state that identity is not portable.

**Acceptance criteria.** Test: generate with `--instance-id abc123` twice in two checkouts and get identical project/volume names; without the option behaviour is unchanged.

**Note.** The backlog already carries two entries numbered CIU-163 (standalone root without git; new root in a linked worktree): one needs renumbering by the owner of that file.

## CIU-168 — `ciu ssh` / `ciu up --host` need a fully generated local `ciu.env` (incl. `DOCKER_GID`) and a committed git repo on the control host

**Status: FIXED 2026-11-05 on branch ciu-remote-deploy-20261105 (unreleased; local tests only, gate lane pending).** The remote verbs render the global config with inert placeholders for the control host's machine/identity keys and write nothing, so no `ciu.env`, `DOCKER_GID`, docker group or local network is needed; an unborn git HEAD in `ciu env generate` is a tagged `[S2.8]` error. Test: `test_remote_config_load_needs_no_machine_facts_and_writes_nothing`, `test_generate_ciu_env_reports_an_unborn_head_as_a_tagged_error`. Not proven: a live `ciu up --host` from a Docker-less control host (dstdns P8).**

**Observed.** On a control host that only SSHes (no Docker daemon, no docker group): `ciu ssh v1001 -- true` stops with `could not load global configuration for remote
operation: Missing required environment values ... CONTAINER_GID, CONTAINER_UID, DOCKER_GID, DOCKER_NETWORK_INTERNAL`. `DOCKER_GID=990 ciu env generate` is the only way
forward, it needs at least one commit (`git rev-parse HEAD failed (128)` traceback on an unborn HEAD, same family as CIU-163), and it CREATES a docker network and connects
the devcontainer to it (`ciu-remote-test-x5cmew-network`) on the control host, a local side effect of a verb that was only meant to reach a remote host.

**Design.** The remote verbs (S14.1/S14.2) need the global config only for the host inventory and the repo layout; they must not require machine facts of the control host.
Load the global config with placeholders for the four values (or lazily), never create a network for them, and report an unborn HEAD as a tagged error, not a traceback.

**Acceptance criteria.** On a host without a docker group and without `ciu.env`, `ciu ssh HOST -- true` and `ciu up --host HOST --dry-run` work; no docker network is created locally.

## CIU-169 — push-deploy preconditions are not checked or documented: `ciu` must be on the remote non-login PATH, `bundle_dir`'s parent must exist, and `**/.ciu/` must be gitignored although `.git` is not shipped

**Status: FIXED 2026-11-05 on branch ciu-remote-deploy-20261105 (unreleased; local tests only, gate lane pending).** One-RTT preflight (`command -v <remote_ciu>`, `mkdir -p bundle_dir`) with remedy text, new host key `remote_ciu`, and the S1.7 guard accepts the shipped `.gitignore` text when `git check-ignore` cannot answer. The `--thin` scp/tar path is NOT covered by the preflight (its own mkdir exists in activate.py). Review follow-up (F3/F4/F5): a leading `~/` in `bundle_dir`/`remote_ciu` is expanded deliberately (`~user`, whitespace and a non-string `remote_ciu` are refused with exit 2 before anything is sent, also before the preflight mkdir), the remote verb chain fails closed when `ciu env print` fails, and the gitignore text guard only trusts files from the bundle root down and honours `!` negations.**

**Observed.** Three consecutive failures of `ciu up --host v1001 --dir whoami` against a fresh Debian host with ciu installed in a user venv: (1) the remote command `ciu env generate ...` finds no `ciu`
(non-login SSH PATH does not include `~/.local/bin` or a venv); (2) `rsync: mkdir "/home/runner/ciu-remote-test/current" failed: No such file or directory` because rsync creates only the last
path element of `bundle_dir`; (3) after the bundle arrived, `[S1.7] .../whoami/.ciu is not gitignored` although `.git` is excluded from the bundle, so the remote has no repository to ask (the check passed locally only because of the local `.gitignore`).

**Design.** (1) `ciu up --host` runs a preflight `command -v ciu` over SSH and prints the exact fix (symlink into `/usr/local/bin`, or a `remote_ciu = "/path/to/ciu"` host key). (2) Create `bundle_dir` with `mkdir -p` before rsync/scp. (3) S1.7 must work on a bundle without `.git` by checking the shipped `.gitignore` text, or the bundle must ship a minimal `.git`-free equivalent marker.

**Acceptance criteria.** The three steps succeed unattended on a host with ciu at an absolute path configured in the host row, with a nested `bundle_dir`, and a project whose `.gitignore` contains `**/.ciu/`.

## CIU-170 — `ciu health --host` rejects `--dir`, and `ciu down --host --dir STACK` runs remotely outside the bundle (no ciu root, no env)

**Status: FIXED 2026-11-05 on branch ciu-remote-deploy-20261105 (unreleased; local tests only, gate lane pending).** Root cause was two-fold: the 7.20 registry declared `--dir`/`--host` mutually exclusive on `up` and `down` (and `status` had no `--dir`), and `render`/`down`/`status --gate --host` ran outside the bundle. Now all three run `cd <bundle_dir> && eval "$(ciu env print)" && ciu ...` and accept `--dir`; `status --gate --dir` also works locally. The former residue (`[S18] --stack ... is not in the current deploy selection`) is by design per SPEC S10.2a: `down --dir` resolves the stack through the deploy selection, so an optional stack needs `--profile NAME`; the remote `down --host H --dir S --profile P` forwards the profile verbatim and the refusal text names `--profile` (tests: `test_remote_down_dir_forwards_the_profile_that_declares_an_optional_stack`, `test_stop_stack_refuses_a_stack_outside_the_deploy_selection_and_names_the_profile`). A non-optional stack (dstdns `whoami` case) was not reproducible offline; confirm on v1001 in P8.**

**Observed.** `ciu health --host v1001 --dir whoami` fails with `ciu: error: unrecognized arguments: --dir whoami`. `ciu down --host v1001 --dir whoami` connects but the remote command runs in the login directory:
`[no-ciu-root] no CIU root above /home/runner; expected ciu.global.defaults.toml.j2`. Only `ciu up` does the `cd <bundle_dir> && ciu env generate && ciu render` chain. Manual teardown needed
`ciu ssh v1001 -- 'cd BUNDLE && eval "$(ciu env print)" && ciu down --dir whoami'`, and that still refused with `[S18] --stack 'whoami' is not in the current deploy selection` (use `ciu clean -y`).

**Design.** Build every remote command (up, down, clean, health, render) with the same `cd <bundle_dir> && eval "$(ciu env print)" && ...` prefix, and accept the same selection flags as the local verbs.

**Acceptance criteria.** Test with a recorded SSH stub: `down --host X --dir S` and `health --host X --dir S` produce the same prefix as `up`.

## CIU-171 — `ciu clean` leaves the compose default network and the workspace network of a remote or standalone bundle

**Status: FIXED 2026-11-05 on branch ciu-remote-deploy-20261105 (unreleased; local tests only, gate lane pending).** The main-workspace network keep now requires an attached endpoint; compose networks of the bundle's stack directories outside the selection are removed, matched by exact compose-project label value (review F1: no prefix match, so `prod` never touches `prod-x`; a network with a foreign attached endpoint is kept and named, never disconnected). Tests: `test_tagged_sweep_*` (prod vs prod-x, shared network with a foreign container), `test_main_workspace_network_without_a_devcontainer_is_removed`, `test_clean_removes_tagged_project_networks_of_a_stack_outside_the_selection`.**

**Observed.** After `ciu up --host v1001 --dir whoami` and `ciu clean -y` on the target the container is gone but `v1001-remote-test-rt-whoami_default` (the compose default network of the stack) and `current-qokpsa-network` (created by
`ciu env generate`, "kept: ... workspace network of the main workspace (devcontainer residence)") remain, in a bundle that is not a devcontainer. S6.4 promises "zero project containers and volumes remain"; networks are outside that invariant but pin an address pool (`docker_default_address_pools`) on small hosts.

**Design.** `clean` removes the stack's own compose networks; the workspace network is kept only when a devcontainer is actually attached to it, else removed with a one-line message.

**Acceptance criteria.** After up + clean in a non-devcontainer bundle, `docker network ls` shows no network whose name carries the project name or the instance id.
## CIU-172 — a legacy (schema v1) worktree record whose id differs from the path-derived id refuses every `ciu worktree up` / `ciu up`, and the refusals name no remedy

**Status:** PARTIALLY FIXED 2026-11-05 (branch fix-ciu-161-20261105): both refusals now name `ciu worktree ensure <name>` and `--adopt-existing-network` (test-asserted). STILL OPEN: automatic migration of a v1 record by `ensure`, and the `ciu env generate`-without-`DOCKER_GID` half is covered only by the CIU-161 change for worktree preparation and the clearer CIU-161 refusal text (the CIU-160 socket-derivation redesign was finished later by PKG-7, 2026-12-17). Filed 2026-11-04 from dstdns (P220, worktree `p220-test-runner-ui`; ciu 7.19.0). Severity: P2.

**Observed.** A worktree created on 2026-09-30 carries a schema-v1 record with `runtime.instance_id = f234d8`; a later `ciu env generate` (2026-10-02) wrote `ciu.instance.generated.toml` with the path-derived `20spbc` and created the network `p220-test-runner-ui-20spbc-network`. On 2026-11-04 `ciu worktree up <name>` stopped with `[S16] .../ciu.instance.generated.toml instance_id '20spbc' does not match the selected record's 'f234d8'`, and plain `ciu up` with `generated runtime identity for <root> does not match its managed worktree record`. Neither message names a remedy. `ciu env generate` alone fails without `DOCKER_GID` in the environment (`DOCKER_GID not found`), which a caller shell often lacks. The working recovery was undocumented: `DOCKER_GID=<gid> ciu worktree ensure <name>` (it regenerates the facts and then stops with `recovery-required`: `cannot prove ownership of existing runtime network '...-20spbc-network'`), then `ciu worktree ensure <name> --adopt-existing-network`.

**Design.** Make both refusals name the remedy (`ciu worktree ensure <name>`, then `--adopt-existing-network` when the network is unlabeled), or have `ensure` migrate a v1 record whose generated facts disagree in one guarded step. `ciu env generate` should read `DOCKER_GID` from the docker group or the devcontainer env the same way `ciu up` does, or say how to set it.

**Acceptance criteria.** Test: a schema-v1 record with a different id than the generated facts, plus an unlabeled legacy network, recovers through the message's own named commands; the two refusal texts contain the remedy.

## CIU-173 — CIU-117 image-ref suffixing applies only to services with `build:`, `extends` or `include`; a stack without them runs main's `:local` in a worktree

**Status: PARTIALLY FIXED 2026-11-05 on branch ciu-remote-deploy-20261105 (unreleased; the acceptance text asks for automatic classification from the images table, which is NOT implemented; only the declared-list route works).** Design chosen: declaration, not Bake-plan inference: `[ciu.worktree] project_images = [...]` (effective config, add-only) scopes listed images of a build-free stack; documented in SPEC S17.6. dstdns must add the list to its config.**

**Observed.** `engine.scope_worktree_compose_images` returns early unless a rendered service has `build:`, `extends` or `include` (`image_isolation.compose_may_require_image_scoping`).
dstdns compose has no `build:` by policy (AGENTS 4.3), and `ciu check` in the worktree printed no `[CIU-117]` notice. A linked worktree therefore bakes `dstdns/<svc>:local-<suffix>`
but its compose still runs main's `:local`, so a worktree test exercises the wrong image.

**Design.** Classify project-built images from the Bake plan or the global images table (not from compose keys) and suffix the rendered compose refs of exactly those images in a linked worktree;
alternatively document and test the instance-layer override (`[images.<key>].ref` pointed at the `:local-<id>` tag), which is the recorded workaround and has not been exercised.

**Acceptance criteria.** Test with a compose that has only `image:` refs matching images in the global images table: in a linked worktree the rendered refs carry the instance suffix and the notice is printed;
in the main checkout nothing changes.

## CIU-174 — after a failed `ciu worktree create` preparation the checkout and its record remain, and a manual `git worktree remove` leaves a stale shared-registry record whose refusal names no remedy

**Status: PARTIALLY FIXED 2026-11-05 on branch ciu-remote-deploy-20261105 (unreleased; the remedy text is tested, but the acceptance claim that the named command succeeds after a manual `git worktree remove` is not proven).** Chosen: keep the partial allocation (it is the resumable `ensure` state) and name `ciu worktree ensure NAME` / `ciu worktree rm NAME`; the stale-record "already recorded" refusal names the same. Not done: automatic rollback of checkout+record on preparation failure, and a registry prune for a record whose checkout is gone without a CIU record (verify that `ensure` restores it in P8).**

**Observed.** When worktree preparation fails (CIU-161), the created checkout and its worktree record stay behind. Removing the checkout by hand with `git worktree remove` leaves the record in
the shared workspace registry, and the next create at that path refuses with "physical workspace path is already recorded" without naming a remedy (`ciu worktree rm <name>` or a registry repair command).

**Design.** (a) Roll the checkout and record back when preparation fails after creation (or mark the record `recovery-required` and say so); (b) make the "already recorded" refusal name the owning
record and the remedy (`ciu worktree rm <name>`, and for a record whose path no longer exists, a prune such as `ciu worktree prune`/`rm --stale`).

**Acceptance criteria.** Test: a forced preparation failure leaves no checkout or record (or a record that `ciu worktree rm` removes); after a manual `git worktree remove` the next create refuses with a text containing the remedy command, and that command succeeds.

## CIU-184 — `ciu worktree adopt` fails on `DOCKER_GID not found` and leaves a `recovery-required` record that `ensure` cannot resume (circular)

**Status: FIXED 2026-11-05 by CIU-161 plus the adopt-without-DOCKER_GID test on branch ciu-176-20261105 (reference commit `ffd937926`; unreleased, not yet merged to main). Filed from dstdns CP0, installed ciu 7.21.0; evidence `reports/dstdns-cp0-CONTINUATION.md` F1. Severity: P2. Related: CIU-160, CIU-161, CIU-172, CIU-176.** Re-check on that branch: `adopt` and `ensure` prepare through `_generate_env_in`, which sets `CIU_PREPARE_WITHOUT_DOCKER_GID=1` (CIU-161), so the missing-`DOCKER_GID` step no longer fails; `test_adopt_prepares_without_a_docker_gid` (`tests/tests/test_ciu_worktree_create_without_docker_gid.py`) pins that an `adopt` whose env-generation child has no `DOCKER_GID` reaches state `ready`. The loop described below came from the installed 7.21.0 wheel (older than the source). A different failing step in adopt/ensure is not covered by this closure and would be a new entry.

**Observed.** `ciu worktree adopt` of a plain `git worktree add` checkout fails in its env generation with `DOCKER_GID not found` when the caller shell lacks `DOCKER_GID`. The record is left `recovery-required`. `ciu worktree ensure <name>` then repeats the same env generation and refuses with the same recovery-required state, so the loop never closes. The unreleased source (CIU-161 fix) repairs `create` but `adopt` still fails after one failed attempt because the record already exists. Only `ciu worktree rm` (which itself needs two tries, CIU-187) clears it.

**Design.** `adopt` and `ensure` derive `DOCKER_GID` themselves (docker group or socket stat, CIU-160 design) and treat a record that is `recovery-required` solely because of a missing env value as resumable; `adopt` rolls the record back (or leaves it resumable) on failure (cf. CIU-174).

**Acceptance criteria.** Test: `adopt` in an environment without `DOCKER_GID` either succeeds or leaves a record that a second `adopt`/`ensure` completes; never a state only `rm` clears.

## CIU-185 — `ciu worktree up` on a stack whose images were never baked under the plain `:local` ref stops with a registry `pull access denied`, and would otherwise run main's stale image

**Status: PARTIALLY FIXED (filed 2026-11-05 from dstdns CP0; evidence `reports/dstdns-cp0-REPORT.md` "Stack bring-up"). Severity: P2 (stale-image false-green trap). Root cause CIU-173 is PARTIALLY FIXED on main: `[ciu.worktree] project_images = [...]` (`worktree.declared_project_images`, `engine.scope_worktree_compose_images`) suffixes the listed refs of a build-free stack in a linked worktree, so once dstdns declares its images the rendered refs are `:local-<id>` and neither the pull nor main's stale `:local` is used. Still OPEN: the independent early refusal (a missing suffixed image fails before any pull and names `ciu bake`): no such message or pre-pull check exists in `src/ciu` (grep for `ciu bake` in engine/worktree/image_isolation/deploy finds none); and no automatic classification from the images table (CIU-173).**

**Observed.** Compose names `dstdns/<svc>:local`; `ciu bake` in a worktree writes `dstdns/<svc>:local-<id>` (CIU-173 confirmed live). `ciu worktree up` for a service whose `:local` tag never existed failed with `pull access denied for dstdns/test-runner-ui` (a registry pull of a local-only image); for services whose `:local` existed from main's older bake it silently ran that stale image (the 2026-10-16 test-runner). The manual remedy was `docker tag dstdns/<svc>:local-<id> dstdns/<svc>:local` for every project image, which is only safe when exactly one stack is live.

**Design.** Fix CIU-173 so the rendered refs carry the suffix; independently, `up` in a worktree should fail early with "image <ref> is project-built; run `ciu bake`" when a baked-suffix image is missing, and never attempt a registry pull of a ref matching the project images table.

**Acceptance criteria.** Test: worktree with a missing suffixed image refuses before any pull and names `ciu bake`; with the suffixed image present the container's image id equals the baked id, never main's `:local`.

## CIU-186 — `ciu bake` in a worktree reports `Missing required environment values in <MAIN>/ciu.global.defaults.toml.j2` until `eval "$(ciu env print)"` is exported; the message names the wrong file

**Status: PARTIALLY FIXED on branch ciu-176-20261105 (reference commits `50b93a8d4`, `ffd937926`; unreleased, not yet merged to main). Filed from dstdns CP0; evidence `reports/dstdns-cp0-CONTINUATION.md` F2. Severity: P3.** Same code path as CIU-176: `ciu bake` in a worktree calls `deploy.resolve_primary_image_references`, which renders the PRIMARY's `ciu.global.defaults.toml.j2` from the primary's own generated facts (`_render_environment_for_checkout` scrubs the legacy identity exports), so the file named in the message is the main checkout's by design. Fixed there: when the primary has no `ciu.instance.generated.toml`, `_require_primary_generated_facts` raises `[CIU-176]` naming the primary root and `cd <primary> && ciu env generate` instead of the misleading "Missing required environment values"; `bake` no longer doubles the prefix (`[CIU-117] [CIU-176]`); tests `test_refuses_naming_primary_root_and_command`, `test_bake_surfaces_the_refusal_without_a_doubled_prefix` (`tests/tests/test_ciu_176_worktree_stack.py`). Still OPEN: that branch does not explain why exporting `ciu env print` made bake succeed here (the primary comparison ignores identity exports, so the primary evidently had facts and the missing keys were non-identity shell values); a missing-env refusal raised while rendering the primary's template still names the primary template without saying the value must come from the shell, and the worktree-only `.env*` hint does not apply to it. Not verified against dstdns; needs a repro with a primary that has generated facts.

**Observed.** In a worktree created by `ciu worktree create`, `ciu bake` stops with `Missing required environment values in <main checkout>/ciu.global.defaults.toml.j2` although the missing values are instance facts of the worktree. Exporting `eval "$(ciu env print | grep -E '^(export )?[A-Z_]+=')"` first makes bake succeed (all 11 images, exit 0). The message points at the main checkout's template, not at the worktree or the missing keys' source.

**Design.** `bake` loads the same instance facts as `ciu up` (generated TOML) without needing the shell exports; if values are truly missing, name the keys, the worktree root and `ciu env print`.

**Acceptance criteria.** Test: `ciu bake` in a fresh worktree with an empty environment runs; a forced missing key yields a message naming the key and the worktree path, not the main checkout.

## CIU-187 — `ciu worktree rm` after `ciu up` needs two or three tries, a committed tree and `--discard-protected-state <branch>`; the first refusals do not say so

**Status: PARTIALLY FIXED on main via the ciu-triage merge (`9beede8e4`, unreleased); filed from dstdns CP0, evidence `reports/dstdns-cp0-CONTINUATION.md` F4. Severity: P3. Related: CIU-164, CIU-174, CIU-181, CIU-182, CIU-183.** Fixed: `ciu clean` aborting in a devcontainer on the S6.5 root-helper preflight (CIU-181 / CIU-164, `test_clean_helper_preflight_warns_when_systemd_is_not_pid1`); 0444 files stranding the checkout (CIU-181, `test_rm_removes_readonly_ignored_file_and_second_rm_names_leftover`); a deregistered-but-present leftover is restored or finished by a repeat `rm` (CIU-182, `test_rm_adopts_a_deregistered_leftover_with_exact_consent`, `libraries/worktree/tests/test_boundaries.py`); `rm NAME --dry-run` lists the blockers and the exact `--discard-protected-state <branch>` / `--discard-changes <branch>` flags in one call without changing anything (`test_dry_run_reports_blockers_and_leaves_everything_in_place`). The protected-state refusal already names `--discard-protected-state <branch>` (`worktree.py`, "protected ignored state remains in ..."). Still OPEN: (a) the `ignored state changed since the initial inventory; review the reported inventory and retry` refusal (worktree.py) names no flag, and the observation that a first `rm` after `up` only establishes identity is not shown fixed; (b) the root-owned `vol-redis-data/appendonlydir` leftover: CIU-181 makes the root helper usable in a devcontainer, but no test covers a container-owned subtree surviving a one-call `rm` (CIU-183 closed adoption's resource and lease release); (c) `ciu clean` exit 1 after a complete cleanup is not shown fixed (CIU-164 covers only the preflight abort).

**Observed.** After `ciu up`, `ciu worktree rm <name> --yes --keep-branch` refuses with `ignored state changed` (the stack's `vol-*` data), then needs `--discard-protected-state <branch>` and a committed tree; the first attempt only establishes identity, a second or third removes the stack. `ciu clean` exits 1 although the cleanup completed. A root-owned `vol-redis-data/appendonlydir` also survived the removal and needed a privileged exact-path remove via a throwaway container (the devcontainer cannot delete it).

**Design.** One guided command: `rm` states the exact flags it needs in the first refusal, completes in one invocation, and removes container-owned volume content through the same helper that created it (or lists the exact leftover paths).

**Acceptance criteria.** Test: up then `rm <name> --yes --discard-protected-state <branch>` removes containers, networks, volumes and the directory in one call; the refusal without the flag names it.
## CIU-180 — `ciu up` in a managed worktree refuses on the PRIMARY checkout's outdated generated facts, naming a file outside the worktree and a command that cannot fix it

**Status: FIXED 2026-11-05 (branch ciu-triage-20261105). Severity: P2.** Reported from another project on ciu 7.21.0 in a devcontainer.

**Observed.** `ciu up --dir STACK` in a linked worktree stopped at STEP 13/17 with `[S3.1c] <PRIMARY>/ciu.instance.generated.toml has outdated identity '7125ab'; ... Run ciu env generate`. The file is the primary root's (a schema-v1, header-less record written by an older ciu); `deploy.resolve_primary_image_references` (CIU-117 image-map comparison) reads it strictly through `_render_environment_for_checkout(primary_root)`, and `ciu env generate` in the worktree cannot repair another checkout. Dry-run passed (no primary read). Candidate sites checked: reference-root reads and `read_generated_facts(..., allow_repair=False)` in deploy/worktree; only the image-map path reads the primary's facts during `ciu up`.

**Fix.** `worktree.require_current_primary_facts(repo_root)`: if the primary CIU root has a generated-facts file that is not current, raise `[CIU-180]` naming the primary root and `cd <primary> && ciu env generate`. Called up front by `worktree.create` and `worktree.ensure` (before any side effect) and by `resolve_primary_image_references` (raised as the ValueError that path already surfaces), so a stale primary is detected at create time, not at STEP 13.

**Related.** CIU-172 (v1 record migration by `ensure`, still OPEN), CIU-166, CIU-160/161 (161 fixed on fix-ciu-161-20261105; 160 with PKG-7, 2026-12-17), CIU-174. Not yet fixed elsewhere: neither ciu-remote-deploy-20261105 nor ciu-findings-20261105 touches this path.

## CIU-181 — `ciu worktree rm` cannot clean up in a devcontainer: the S6.5 root-helper preflight aborts `ciu clean`, and read-only ignored files strand the checkout

**Status: FIXED 2026-11-05 (branch ciu-triage-20261105; unreleased; the open remainder was split out as CIU-182, also fixed). Severity: P2.** Reported from another project on ciu 7.21.0.

**Observed.** `ciu clean` (run by `rm`) stopped at `S6.5 root helper cgroup parent 'dev-interactive.slice' is not verified loaded: systemctl is present but systemd is not PID 1 ...` even though the `vol-*` dirs belong to the caller's uid. This is the CIU-164 preflight hit by clean instead of up. With `--force`, git deregistered the worktree but 13 MB of 0444 gitignored files stayed.

**Fix (done).** (1) `engine._root_helper_cgroup_parent`: an ENVIRONMENTAL inconclusive slice probe (`governance.slice_probe_unavailable()`: no systemctl / systemd not PID 1) now warns and proceeds, as its own message says; a definite `False` AND a probe that failed on a real systemd host (5 s timeout, OSError) still refuse. This is the CIU-164 design for every helper caller (up, clean, reset). CIU-164's acceptance (helper creates a uid-1000 hostdir) is tested separately and CIU-164 is FIXED. (2) `engine._rmtree_with_fallback` (native host): a caller-owned `vol-*` tree has read-only entries made writable before the local rmtree; a PermissionError still falls back to the helper. In DooD the helper stays mandatory (CIU-9 doctrine, test-pinned), but with (1) it now runs in a devcontainer instead of aborting. (3) `worktree.remove` makes caller-owned read-only entries of the checkout writable before `git worktree remove`, so 0444 files / 0555 dirs no longer fail the deletion (test proven red without it). (4) A repeat `rm` of a deregistered-but-present checkout names the leftover directory and the manual remedy instead of the bare "no worktree named".

**Related.** CIU-164, CIU-174, CIU-182.

## CIU-182 — `ciu worktree rm --force` can deregister a checkout it then fails to delete; `rm` has no `--dry-run` listing what `--force` would leak

**Status: FIXED 2026-11-05 (branch ciu-triage-20261105; unreleased). Severity: P3.** Implemented: (a) `worktree.remove_workspace` copies the Git admin directory before `git worktree remove --force` and restores it when deletion fails without a permission-recovery offer, so the registration survives and `rm` can be retried; (b) `ciu worktree rm NAME --dry-run [--json]` lists blockers (mounts, protected state, uncommitted changes) and entries that would be left behind (unreadable or foreign-owned unwritable directories) and changes nothing; (c) `rm NAME` adopts and finishes a deregistered `.worktrees/NAME` directory when its shared record, dangling `.git` pointer, no mounts, and the exact `--discard-protected-state BRANCH` (protected names) and `--discard-changes BRANCH` consents all hold; the branch is always kept.

**Observed.** `git worktree remove --force` drops the administrative registration even when deleting the working tree fails (root cause lives in git plus `libraries/worktree` `remove_workspace`, which runs git first). After CIU-181 the common trigger (read-only caller-owned files) is gone, but a checkout holding foreign-uid entries still leaves a registered-nowhere directory on a failed delete (the leftover is now named, but there is no retry path).

**Design (implemented).** (a) `libraries/worktree.remove_workspace` backs up the Git admin directory (a failed backup is a clean refusal before git runs), runs `git worktree remove --force`, and on a failed deletion restores or repairs the registration (never for a hollow checkout, never when a permission-recovery offer applies); (b) `rm --dry-run` lists blockers detectable without side effects (mounts, protected state, uncommitted changes) and entries that would be left behind; it runs git with `GIT_OPTIONAL_LOCKS=0` and changes nothing, but it does not predict an active lease, `ciu clean` refusals or `--root-escalation` outcomes; (c) `rm NAME` adopts a deregistered leftover under the stated safety rules. Permission loosening of the checkout now runs as the library's pre-removal callback, after every library refusal.

**Acceptance criteria.** A checkout with a foreign-uid entry: `rm --force` fails leaving the registration; fixing ownership and re-running completes it; `rm --dry-run` lists the entry without changing anything.

## CIU-183 — adopting a deregistered leftover does not release the dead instance's Docker/port/lease records

**Status: FIXED on branch `ciu-pkg19-adopted-leftover-20261222` (unreleased). Severity: P3.** `rm NAME` adoption (CIU-182 c) used to mark `resource_cleanup` and `lease_release` as `skipped-leftover`, assuming the failed first `rm` had already cleaned resources (the registration is dropped last). It could not prove that, deleted the checkout immediately on the strength of it, and never released the allocation/port records — so a leftover whose instance still had containers lost its checkout out from under a running stack and leaked its lease. Implemented: the caller's managed record is threaded into `adopt_leftover`, which now (a) derives the instance id from that record only (Git is gone in this branch) and REFUSES, leaving the checkout on disk, when the shared record proves no managed instance, when it carries no instance id, when the primary CIU root or the leftover's physical checkout cannot be resolved from its generated facts, when the identity clean exits non-zero, or when it could not run at all; (b) runs the shipped identity-scoped seam `_clean_with_primary_identity` from the primary root against that instance's physical checkout (the same call the no-marker arm of `remove` makes), marking `resource_cleanup` `complete` only on exit 0; (c) releases the lease only AFTER that clean succeeded, so a failed clean leaves the lease exactly as it was; (d) `--dry-run` predicts the same clean (or the same refusal) in `details["dry_run"]["resource_cleanup"]` and runs no clean. `--force` deliberately has no arm here. Witnesses in `tests/tests/test_ciu_worktree.py`: `test_leftover_with_live_instance_resources_is_refused_and_kept` (real `deploy.action_clean_identity` over a fake Docker reporting one live labelled container), `test_leftover_adoption_cleans_by_identity_then_releases_the_lease`, `test_leftover_adoption_stops_when_the_identity_clean_fails`, `test_leftover_adoption_refuses_an_instance_it_cannot_name`, `test_leftover_adoption_refuses_when_the_clean_cannot_be_predicted`, `test_leftover_adoption_stops_when_the_lease_cannot_be_released`, `test_leftover_dry_run_predicts_the_identity_clean_and_changes_nothing`, `test_leftover_dry_run_predicts_the_refusal_it_would_issue`; CLI arms in `test_ciu_cli_worktree.py::test_dry_run_prints_the_plan_and_forwards_the_flag`.

**Deviation, decided deliberately:** the ticket named `release_own_lease(ciu_root)` as the release seam. That function's mirror step (`_sync_shared_lease` -> `_shared_record_for_checkout`) rediscovers the checkout's Git family, and this branch is entered only when Git no longer registers the checkout (it refuses a live administration above), so `release_own_lease` would raise `[S16.9] could not update shared workspace lease` on EVERY adoption and strand a cleaned checkout. The branch therefore releases the shared record it already holds with `shared.release_lease(record)` — the lock-protected write the no-marker arm uses once a record's own instance store is gone — still only after a verified clean, and still marking `failed` + refusing on a raising release. `docs/SPEC.md` states nothing about the adopt-a-leftover branch or the removed `skipped-leftover` marks; the change is documented in `docs/DESIGN-GUIDE.md` (rationale), `docs/CONSUMERS.md` §5 (worked dry run), `docs/FEATURES.md` and `README.md`.

## CIU-175 — non-thin `ciu up --host` pushes `.ciu/` (host secrets), `ciu.env` and ignores the host's `bundle_excludes`

**Status: FIXED 2026-11-05 on branch ciu-remote-deploy-20261105 (unreleased; local tests only, gate lane pending).** Found in the dstdns P8 review (finding 1), ciu 7.21.0. Severity: P1 (secret exposure). Every push (rsync, tar+scp, `--thin`) now excludes `.git`, `.ciu` (file/dir/symlink, any depth), `ciu.env` and `vol-*` unconditionally and applies `bundle_excludes` on top (`activate.bundle_excludes_for`, `cli._push_host`); SPEC S14.2/S14.6 and CHANGES updated. Review follow-up (F2/F4/F6): the tar fallback now has rsync's pattern semantics (equivalence test against real tar+rsync), `vol-*` joined the mandatory set, and a rendered `ciu.toml`/`ciu.compose.yml` is documented as pushed unless excluded (not verified whether Vault-resolved values reach them). Tests: `tests/tests/test_ciu_bundle_excludes.py` (incl. a real rsync run against temp dirs) and the `remote_dispatch` pair.

**Observed.** `cli._push_host` called `ssh_sync` with no `excludes`; only `--thin` honoured `bundle_excludes`, so a full-stack push shipped the control host's `.ciu/` (e.g. the GHCR read token) and `ciu.env`, and per-host protections such as the instance file were ignored.

**Acceptance criteria.** The generated rsync command never transfers `.ciu/` and leaves a pre-existing target instance file named in `bundle_excludes` neither overwritten nor deleted.

## CIU-176 - a managed worktree of a standalone-root repo cannot start a stack: `ciu up --dir` renders the MAIN checkout's `ciu.global.defaults.toml.j2` and refuses on missing env

**Status:** FIXED 2026-11-05 on branch ciu-176-20261105 (root cause + findings 2-4; finding 1, the adopt/ensure loop, was re-checked: `adopt` and `ensure` prepare through `_generate_env_in`, which sets `CIU_PREPARE_WITHOUT_DOCKER_GID=1` (CIU-161), and `test_adopt_prepares_without_a_docker_gid` now pins that an adopt without a Docker group id reaches `ready`; the filed CIU-184 on ciu-findings-20261105 should be closed as fixed by CIU-161 plus that test unless a different failing step is shown; CIU-186 on that branch shares `resolve_primary_image_references` with this fix and should be re-checked or marked duplicate). Root cause: the CIU-117 primary image-map comparison renders the PRIMARY's template from the primary's OWN generated facts and deliberately scrubs the shell's identity exports (`_render_environment_for_checkout`); a primary with no `ciu.instance.generated.toml` therefore failed in the primary's template with all four identity keys "missing", whatever the worktree exported. It now refuses with `[CIU-176]` naming the primary root and `ciu env generate` there (the worktree's own template is already what `ciu up --dir` resolves; the refusal precedes any primary render, pinned by test). Finding 2: the message is already the CIU-161 text in source (the installed 7.21.0 wheel was older). Finding 3: not hardcoded in source; a stale `DEVCONTAINER_NAME` machine fact was attached, now the own container id is resolved. Finding 4: the refusal names the primary's gitignored `.env*` files the worktree lacks. Severity: major (blocks per-worktree gate runners). Found adopting run-gate in netcup-api-filter (`netcup-api-filter@38f8731`, ciu 7.21.0, mdt cockpit, `DOCKER_HOST=unix:///run/docker-api/docker.sock`).

**Repro.** naf is a standalone root (`standalone_root = true`). From main: `ciu worktree create rg --base feat-run-gate --branch rg-gate` succeeds (worktree `.worktrees/rg`, `ciu.env` generated). In that worktree: `eval "$(ciu env print)"` (REPO_ROOT, PHYSICAL_REPO_ROOT, DOCKER_NETWORK_INTERNAL, PUBLIC_FQDN all set), then `ciu up --dir tooling/test-runner --yes` (also with `--root-folder "$PWD"` and an absolute `--dir`). Steps 1-12 pass; step 13 "Rendering compose template" fails: `Missing required environment values in /workspaces/netcup-api-filter/ciu.global.defaults.toml.j2: DOCKER_NETWORK_INTERNAL, PHYSICAL_REPO_ROOT, PUBLIC_FQDN, REPO_ROOT`. The path named is the MAIN checkout's template, not the worktree's own copy, although every required variable is exported.

**Related findings from the same session (fix or split).**
1. `ciu worktree adopt rg <path>` of a checkout whose full `ciu env generate` fails ends `recovery-required`; `ciu worktree ensure rg` then re-runs the same step and fails identically (circular, no new diagnostic), and `ciu env generate` inside the checkout refuses with "managed worktree is 'recovery-required'". `ciu worktree rm` then needs `--discard-changes <branch>` (the generated `ciu.instance.generated.toml` counts as a change when the consumer does not gitignore it) and `--force` (`ciu clean` cannot render). Wanted: a recovery path that can make progress, and the generated file treated as non-dirt.
2. The adopt-time failure text was `DOCKER_GID not found. Ensure docker group exists or set DOCKER_GID.` although the Docker socket named by `DOCKER_HOST` exists and `workspace_env._detect_docker_gid` would read its group; that message is not in the current source tree (installed wheel differs from the checkout?). The mdt cockpit has gid 994 but no `docker` group name.
3. `ciu worktree create` tries to connect a hardcoded devcontainer name (`dstdns-devcontainer-vb`) to the new network and warns `No such container` in any other cockpit; the name must be derived (own container id / hostname), never fixed.
4. A worktree has none of the main checkout's gitignored `.env.*` files, so `NAF_GUARD_USER` (required by the root template) is missing until the operator sources main's `.env.guard`; the refusal does not say where the value comes from.
Acceptance: `ciu worktree create` + `ciu up --dir <stack>` works in a worktree of a standalone-root repo with only documented inputs, and a test pins the worktree-local template resolution.

## CIU-190 - the `ciu` R2 mutation lane always ended NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE (no `resource_observer`)

**Status: FIXED 2026-11-05 on branch ciu-r2-observer-20261105 (unreleased; config-only, no src change). Evidence extended 2026-11-11 by the host campaign.** Found by the R2 board agent on a test host running ciu 7.22.0. `[lanes.ciu]` in run-gate.toml lacked `resource_observer = "cgprofile"` while assay.toml also sets `liveness = true`; the observer supplies separate candidate resource-limit evidence, not liveness, and its lane declaration also requires `resources.pids`. Fix: both keys added (pattern of pwmcp/run-gate-project R2 lanes); the `ciu` (async R2 campaign) vs `ciu-gate` (release gate R0/R1/R3) distinction is explicit in run-gate.toml, assay.toml and README; pinned by `test_run_gate_ciu_lane_declares_cgroup_observer_for_r2` in `tests/tests/test_ciu_documentation_contract.py`.

**Acceptance criteria.** An R2 campaign on lane `ciu` reaches mutation judgment instead of NO_MEASUREMENT; `ciu-gate` is unchanged and declares no observer.

**Host-campaign evidence (2026-11-11).** The host-campaign controller session record measured the shipped split in practice: the async `ciu` campaign on the latest release discovered 627 candidates and advanced at roughly 0.4 candidates/minute, or 100-150 seconds per candidate. The release gate remains `ciu-gate`; CIU-207 now owns the missing campaign-planning, diff-scope, inventory, and cost-preflight contract. This extension does not reopen CIU-190's observer fix.

## CIU-191 - `ciu worktree rm <name>` run with the MAIN checkout's env sourced tore down the main project's containers

**Status: FIXED 2026-11-05 on branch ciu-191-20261105 (unreleased).** Root cause: the deploy tags (`naf`/`dev`) were not per-instance, so clean's S7.8 name prefix `naf-dev-` and the compose project name selected the MAIN checkout's objects too; the ambient environment was already scrubbed. Fix: ownership-label filter (`ciu.instance`/`ciu.repo-root`) on prefix- and project-selected containers/volumes (unlabelled = left alone in a worktree instance), compose networks with a non-provable endpoint kept instead of disconnected (closes the F1 finding for stack networks), `ciu clean --dry-run` plan shown before the `--yes` gate and in `worktree rm --dry-run`, extra identity keys scrubbed, third-instance shell refused. Deviation: a shell exporting the PRIMARY's identity is accepted (it is the devcontainer's normal state, refusing it would refuse every removal); the labels make it harmless. Pinned by `tests/tests/test_ciu_191_worktree_rm_foreign_identity.py::test_worktree_clean_with_other_instance_env_leaves_that_instance_untouched` (acceptance), `test_a_label_on_another_checkout_is_not_ours_even_with_our_instance_id`, `test_main_checkout_still_removes_its_own_and_its_legacy_unlabelled_objects`, `test_dry_run_prints_the_plan_and_changes_nothing`, `test_clean_in_runs_the_plan_first_and_both_children_get_a_scrubbed_env`, `test_rm_refuses_a_third_instance_shell_before_cleaning_anything`.

**Original report.** Found in netcup-api-filter (`netcup-api-filter@3786024`, ciu 7.21.0). Sequence: main checkout had six running stacks (`naf-dev-*`). From the main checkout, in a subshell that had sourced main's `ciu.env`, `.env.workspace` and `.env.guard`, I ran `ciu worktree rm rg --yes --delete-branch` for a clean, never-started managed worktree (`.worktrees/rg`, own network `rg-avsg3x-network`). Its phases reported `resource_cleanup: complete`; afterwards every `naf-dev-*` container of the MAIN project (runners, mocks, app, pwmcp) was gone, and the main network and images were intact. Inference (not proven): the `clean` step resolved the main project's identity from the ambient environment (`REPO_ROOT`, `INSTANCE_ID`, `DOCKER_NETWORK_INTERNAL`) instead of the worktree's own record.

**Wanted.** `worktree rm` must derive the cleanup target ONLY from the managed record and the target checkout (as `env generate` already ignores a stale pre-set `INSTANCE_ID`), refuse when the ambient identity differs from the record, and print which containers/networks/volumes it will remove before `--yes` proceeds. Acceptance: a test that runs `worktree rm` with another instance's env exported and asserts that instance's containers are untouched.

## CIU-192 - intermittent release-gate failure "Missing required workspace environment variables: CONTAINER_UID" (empty id export persisted by `ciu env generate`; tests leaked `os.environ`)

**Status:** FIXED 2026-11-05 on branch ciu-env-leak-20261105 (unreleased); severity: major (a flaky release gate). Cause: `generate_ciu_env` read `USER_UID`/`USER_GID`/`DOCKER_UID`/`CONTAINER_UID`/`CONTAINER_GID` with `os.environ.get(key, default)`, so an exported EMPTY value became `container_uid = ""` in the machine facts and the next bootstrap raised the error. In the suite the empty value came from an earlier test in the same xdist worker: `bootstrap_workspace_env` writes machine facts into `os.environ` and nothing restored them (`write_instance_facts` fixtures carry `user_uid = ""`), and `--dist loadfile` assigns files to workers nondeterministically, so tests that run the real `generate_ciu_env` (`test_ciu_identity_cutover_ciu75.py`, `test_ciu_resolve_unprimed_env.py`) failed only after certain files. The tester container has no ambient `CONTAINER_UID`, which a devcontainer shell usually has. Reproduced deterministically with `USER_UID= ` and `CONTAINER_UID` unset (5 failures, the gate's message); fixed by treating empty as unset and by a protocol-level `os.environ` snapshot/restore in `tests/conftest.py`. Regression: `tests/tests/test_ciu_env_leak_ciu192.py`. Flake ledger: FL-12 (libraries/test-policy).

## CIU-193 - `ciu down` / `--stop` is not ownership-filtered: it stops every checkout's containers that share the deploy tags

**Status:** FIXED 2026-11-11 on branch ciu-193-down-owner-20261111 (unreleased); severity: medium (same class as CIU-104/CIU-191, found in the CIU-191 review). Fix as proposed: `deploy._stop_owner` applies the CIU-191 owner (`_clean_owner` + `_owner_verdict`) to every `down` form when the config is tagged (untagged projects are identity-derived, CIU-46, and stay unfiltered); bare `action_stop` now receives the repo root from `deploy._run`, `_stack_project_containers` takes `owner`/`skipped`, and `stop_stack` (`--dir`) lists with the label format. Skips are printed (`NOT stopping <name>: <reason>`) and exit 0; an unattributable worktree (facts without an instance id) refuses with `[CIU-193]`; an ownership-listing failure fails the `down`. Decision recorded: the main checkout's `down` now also leaves a worktree's LABELLED containers alone (symmetric with `clean`). Review round 1 (Codex luna, FIX) found two gaps, both fixed: a linked git worktree without an S16 record (which `ciu up` never labels) silently skipped its own unlabelled containers and exited 0 - it now refuses with `[CIU-193]`; and the unfiltered bare listing still folded a `docker ps` failure into "nothing running" - `_matching_containers(strict=True)` now raises. Round 2 (FIX): the round-1 shortcut that skipped filtering when `environment_tag` equals the checkout's instance id was unsafe (another checkout may use that literal tag) and is removed; the round-1 refusal in unrecorded linked worktrees is replaced by Compose evidence: in a worktree an unlabelled candidate is its own when `com.docker.compose.project.working_dir` lies inside the checkout (the CIU-141 primary evidence), which also covers pre-S16.9 containers. Round 3 (FIX): lexical containment accepted a checkout nested below the worktree, a symlink out and an in-root `--project-directory` with external compose files; the evidence now requires `working_dir` AND every `config_files` entry to exist, resolve inside the checkout and cross no nested `.git` boundary. Round 4 (FIX): a nested CIU root and a registered worktree with a hidden `.git` were still accepted, and a shipped stack's deleted temporary `-f` override made its own container unattributable; CIU-root markers and the `git worktree list` registry are boundaries now (an unanswerable registry proves nothing), and a gone config file is judged by its directory. Round 5 (FIX): a primary checkout still stopped an unlabelled container whose Compose paths lie in a registered or nested worktree; the primary now leaves those (positive evidence only: registered worktree anywhere, nested `.git`/CIU-root/registered boundary), keeping CIU-191's rule otherwise so a `ciu down --host` bundle without `.git` is unchanged; SPEC S7.8 names the undecidable residual (hidden unregistered clone, hand-written labels). Round 6 (FIX): with the CIU root below its git worktree root (monorepo), the containing worktree counted as another (fixed). Round 7 (FIX) found yet another layout edge (a prunable nested worktree inside the primary). SCOPE CUT (naf controller decision, 2026-11-11, after seven rounds of path-heuristic edges for UNLABELLED containers): the Compose `working_dir`/`config_files` evidence and the git-registry machinery are removed. Labelled candidates are filtered exactly; a worktree instance leaves every unlabelled candidate running, names it and says to stop it by name (fail closed); the primary keeps CIU-191's rule (unlabelled = its own). Residuals (SPEC S7.8): a primary's `down` still stops a worktree's unlabelled containers under shared tags; a worktree's own unlabelled containers (pre-S16.9, unrecorded linked worktree, shipped stacks) are left for the operator. Tests: `tests/tests/test_ciu_193_down_ownership.py` (27; 20 fail on `f731d0437`, the other 7 pin unchanged behaviour; 2 fail on the pre-cut head `bef5c594d`; 10 hand mutations of the remaining guards killed). The Wanted/Acceptance text below is the original filing. Original status: OPEN. `action_stop` (bare `ciu down`) stops `_matching_containers(config)` by the `{project}-{env}-` name prefix with no owner, and the restricted/`--dir` paths (`action_stop` with a selection, `stop_stack`) enumerate by the shared `com.docker.compose.project` label. With non per-instance deploy tags, `ciu down` in a worktree stops the main checkout's `naf-dev-*` containers. `worktree rm` does not call these paths, so the CIU-191 incident is unaffected.

**Wanted.** Pass `owner=_clean_owner(repo_root)` to `_matching_containers` in `action_stop`, and apply `_owner_verdict` on the ps listing (`ciu.instance`/`ciu.repo-root` labels) in the `_stack_project_containers`-based stops and in `stop_stack`; print the containers left alone, with the reason.

**Acceptance criteria.** A test with a fake docker holding another instance's labelled containers under the same tags: `ciu down`, `ciu down --profile` and `ciu down --dir` in a worktree stop only containers labelled for that worktree; the main checkout's `down` is unchanged for its own and unlabelled containers.
## CIU-194 - release gate fails in a container that does not forward `CGROUP_PARENT_DEV_BACKGROUND` (four governance tests read the runner's environment)

**Status:** FIXED 2026-11-05 on branch ciu-flake2-20261105 (unreleased); severity: major (a release-gate failure that depends on how the gate was launched). Cause: `test_spec_contracts.py::TestVaultBackedFlows::test_gen_to_vault_*` and `test_ciu_release_gate_coverage.py::test_builtin_ksm_*` reach `governance.resolve_cgroup_parent` with no configured parent, which falls back to `$CGROUP_PARENT_DEV_BACKGROUND`. A tester-gate container has it only when the launcher forwards it; the tests used to pass through the `os.environ` leak removed by CIU-192. Fix: autouse `_default_cgroup_parent` in `tests/conftest.py` pins the variable per test (the missing-parent refusal tests `delenv` it); regression `test_ciu_ambient_cgroup_ciu194.py` runs two of the tests in a child pytest without the variable (fails before, passes after). Production code unchanged. Ledger: FL-13.

## CIU-195 - R2 mutation survivors of ciu 7.22.0 (deploy.py `_known_stack_projects`, engine.py `_gitignore_text_ignores`, worktree.py `_docker_network_exists`)

**Status:** FIXED 2026-11-05 on branch ciu-survivors-20261105 (unreleased); severity: minor (test strength). Campaign `ciu-r2-20261105e` (5e669f9db, base ciu-v7.21.0): 70 judged, 66 killed, 4 survived. (1) deploy.py:4841 `or`->`and` in `_known_stack_projects`: test `test_known_stack_projects_needs_both_tags_each_one_alone_is_refused`. (2) engine.py:2585 `and`->`or`: equivalent mutant (`root in stack.parents` implies `root != stack`; an unrelated root yields no extra chain entries); the dead conjunct is removed, the surviving behaviour is pinned by the existing `test_a_bundle_root_that_is_not_an_ancestor_only_trusts_the_stack_file`. (3) worktree.py:5169 `flush=True`->`False`: `test_absent_socket_info_is_flushed`. (4) worktree.py:5174 `or`->`and` in the error detail: `test_failing_probe_with_empty_stderr_reports_stdout`. Each new test fails with its mutation applied by hand in a scratch copy.

## CIU-196 - release gate failure: `test_same_call_retry_refuses_new_protected_state_before_library_rmtree` depended on filesystem timestamp granularity

**Status:** FIXED 2026-11-05 on branch ciu-integ-20261105 (unreleased); severity: major (release-gate blocker, test-only). Cause: the test created new protected state after the permission checkpoint and expected the mtime refusal ("changed after the permission checkpoint"). Kernel file timestamps are coarse (jiffy granularity) and can be older than `time.time_ns()` taken just before, so the new entries were not newer than the cutoff and the second, independent protected-name check refused instead ("new protected-state component"). Production safety was intact in both cases (retry refused before the library rmtree, state preserved). Fix: the test pins every mtime with `os.utime` and is parametrized over both refusal paths. Production code unchanged.

## CIU-197 - `ciu worktree adopt` always ended `recovery-required` and `ensure` could not resume it (the runtime-network verifier refused the adopt's own `recovery-required` record)

**Status:** FIXED 2026-11-05 on branch ciu-e2e-findings-20261105 (unreleased); severity: major (adopt was unusable for any checkout with a CIU root). Found in the dstdns e2e session (`reports/dstdns-e2e-REPORT.md`, deviations): "adopt of a fresh worktree ended recovery-required, ensure could not resume". Cause (reproduced in a scratch repo, no pool exhaustion needed): `_finish_allocation` writes `state="recovery-required"` for an adopt as its durable no-reset marker, then runs the full `ciu env generate` child, whose `ensure_workspace_network(verify_managed_instance=True, allow_allocating_instance=True)` -> `verify_own_runtime_network` accepted only `allocating`: "managed worktree 'X' is 'recovery-required'; run `ciu worktree ensure X` before starting it". The same refusal then hit every `ensure`. Fix: with `allow_allocating_instance`, an `adopted` record in `recovery-required` is accepted too (`worktree.py`); `ciu up` and a non-adopted `recovery-required` record are still refused. Tests: `tests/tests/test_ciu_197_199_adopt_and_pool.py` (red without the fix: the acceptance case and an end-to-end adopt whose env stand-in verifies like the real child).

**The branch deletion in the same report is not a defect.** `rm` deletes the branch only when its tip is contained in the recorded base (a just-created adopt branch has no commits of its own, so nothing is lost); an unmerged tip is `kept-unmerged` (verified live in the scratch repo with a committed change; pinned by `test_ciu_worktree.py` / `test_ciu_cli_worktree.py` kept-unmerged cases), and `--keep-branch` always keeps it. Remaining wording gap: the `rm` summary for a deleted-because-merged branch could say "(empty: no commits beyond the base)"; not filed separately.

**Related.** CIU-161, CIU-182, CIU-183, CIU-187 (the "changed since the initial inventory" refusal seen again in the scratch `rm --discard-changes` run, still OPEN).

## CIU-198 - `ciu clean --yes` exited 1 leaving containers, volumes and vol-* dirs (30 containers + 5 volumes) that had to be removed by exact name

**Status:** EXPLAINED by CIU-200 (2026-11-05, ciu-labels-prefix-20261105; unreleased): the stack in this report was reset by the failing `reset_service` path, and the non-atomic ordering (containers removed in step 1, reset refusing in step 2) matches "exit 1 with leftovers". CIU-200 fixes the refusal and makes clean refuse before removing anything; leave open only if a failure recurs on a root that HAS `[deploy.labels]`. Original status: OPEN (not reproduced). Severity: major while unexplained. Evidence: dstdns e2e (`reports/dstdns-e2e-REPORT.md`, deviations): worktree stack `xjmkca` (24+ containers), `ciu clean --yes` exit 1, then 30 containers, 5 volumes, 2 image tags and `vol-*` dirs removed by exact name; the transcript of the clean output was not kept. Attempted reproduction (scratch repo, real docker, a shipped stack plus an app stack): `ciu clean --yes` removed the container, both project networks and returned 0; it does not reproduce the failure for a small stack. Reading `deploy.action_clean`: containers left standing can only come from (a) step 1 matching none of them (names/labels not under the deploy-tag prefix or compose project that the CLEAN's own generated identity yields, e.g. a stack started from a differently generated identity) or (b) `docker rm -f` failing (warned as `docker rm failed: <stderr>`, then the post-clean invariant names the survivors and exits 1). Only a transcript distinguishes them; `vol-*` leftovers are the known CIU-164/CIU-181 root-owned-tree path (a failed `reset_service` also `break`s the per-stack loop unless `--ignore-errors`, leaving later stacks' vol dirs).

**Needed.** The `ciu clean --yes` output of a failing run (or a scratch reproduction with an identity regenerated between `up` and `clean`, which is the likely shape: the worktree here was recreated and `env generate` re-run). Proposal if (a) is confirmed: the clean refuses before step 1 when the generated identity differs from the running containers' `ciu.instance` label, naming `ciu clean --identity <old id>` (which exists). Proposal for the vol-* half: do not `break` after one stack's reset failure when `--yes` was given; continue and report all.

**Related.** CIU-164, CIU-181, CIU-191, CIU-193. CIU-202 tracks a separate
global-only root that incorrectly failed during sibling cleanup; it does not
change the CIU-198 reset failure described above.

## CIU-199 - Docker address-pool exhaustion while creating a worktree instance network was an unexplained one-line warning, and a leftover empty network from a finished run stayed behind

**Status:** PARTIALLY FIXED 2026-11-05 on branch ciu-e2e-findings-20261105 (unreleased); severity: minor (diagnosis) / OPEN (leftover networks). Found in the dstdns routes/e2e sessions: `ciu worktree create` succeeded but the instance network could not be created ("all predefined address pools have been fully subnetted"); `ciu env generate` printed only that daemon line as `[WARN] Network setup skipped`, and an empty network `dstdns-hox0ju-network` from an earlier run-gate run was occupying a subnet. Fixed: `workspace_env._network_pool_remedy` appends the cause (too many user-defined networks), the statement that nothing was created or removed, and the remedy (remove an EMPTY finished-run network by exact name, `ciu worktree reap` survey, or have the host operator widen `default-address-pools`); matches both daemon spellings. Tests in `test_ciu_197_199_adopt_and_pool.py` (message, other errors unaffected, no `network rm` ever issued). `create` deliberately stays successful (network creation is deferred and a warning in `env generate` since CIU-87/CIU-161: preparing a checkout never requires the daemon).

**Still OPEN.** (1) CIU never removes a network it does not own to make room, by design; the leftover `dstdns-hox0ju-network` was created by a run-gate lane, not by `ciu worktree`, so a ciu-side cleanup is not possible without ownership proof (the network carries no ciu owner label; filed as an observation for run-gate: lanes that create a compose network should remove it on exit, RG backlog). (2) A preflight that counts the host's networks against the daemon pool cannot be exact (pool config is not readable from the client); not proposed.

**Related.** CIU-87, CIU-161, CIU-197, CIU-25 (`ciu worktree reap`).

## CIU-200 - `ciu clean` / `ciu worktree rm` failed with `deploy.labels.prefix is required for reset` on roots without `[deploy.labels]`, after step 1 had already removed the containers; `--dry-run` did not report it

**Status:** FIXED 2026-11-05 on branch ciu-labels-prefix-20261105 (unreleased); severity: major. Found by the topos session: `ciu worktree rm` of a vbpub worktree failed `[S16] ciu clean failed (exit 1) in sibling CIU root .../tls-edge`; `ciu clean --yes` there printed `reset failed for ciu-stack: deploy.labels.prefix is required for reset` (`engine.reset_service`). Cause: ciu required `[deploy.labels] prefix` (a scaffold-only table, documented as "keep in sync with project_name") with no fallback, while four estate roots (tls-edge, pwmcp, topos, nyxloom `ciu.global.defaults.toml.j2`) never declare it; the prefix is only the orphan sweep's `<prefix>.component=` filter and the scaffolded stack template stamps `<project_name>.component`. So ciu was the one at fault (a required key with an obvious, documented derivation), not tls-edge (whose config is unchanged). Second defect: `action_clean` removed containers (step 1) before step 2's reset refused, leaving volumes, `vol-*` dirs and rendered files - the CIU-198 shape - and neither `--dry-run` nor the plan evaluated reset's preconditions. Fixed: `engine.reset_label_prefix` falls back to `deploy.project_name`; `engine.reset_refusal` is the single precondition check; `action_clean` renders and checks every selected stack before step 1 (refuses `[CIU-200] ...; nothing was removed`, rc 1) and `--dry-run` prints `plan: clean would refuse to reset ...` and exits 1; `--ignore-errors` keeps its best-effort behaviour. Tests: `tests/tests/test_ciu_200_clean_reset_refusal.py`, `test_ciu_reset_service.py`.

**Still OPEN / not done.** (1) `ciu check` has no reset-precondition stage; with the fallback the only remaining refusal is a missing `deploy.project_name` (a tagless config that `up` supports via the identity project but `reset_service` refuses) - consider making reset use the identity project name there. (2) The sibling-root partial-cleanup risk is FIXED by CIU-202: `worktree rm` validates every root's clean plan before the first clean in a multi-root checkout. A later runtime failure can still follow successful cleanups; root cleanups remain non-atomic.

**Related.** CIU-198, CIU-202, CIU-46, CIU-19.

## CIU-201 - R2 mutation survivors of ciu 7.23.0 (deploy.py clean ownership, worktree.py leftover adoption, engine.py symlink walks, workspace_env.py own-container inspect, cli_registry.py dry-run forwarding)

**Status:** FIXED 2026-11-05 on branch ciu-survivors2-20261105 (unreleased); severity: minor (test strength; one behaviour-neutral simplification). Campaign `ciu-v7230-r2-sup` (b9df2475c, base ciu-v7.22.0): 191 judged, 153 killed, 38 survived (0 crashed/hung/budget). Root cause by class: (a) the ownership-filtered `clean` helpers and the own-container inspect were only tested with fakes that ignore `capture`/`check`/`text`, so those flags were unpinned; fixed with a fake `docker` EXECUTABLE on PATH (real child process, real flag handling); (b) symlink-following walks, `allow_repair=False`, `flush=True`, dry-run forwarding and the leftover-adoption tail (`record unlink missing_ok`, `resumed`, branch `tip`, `.git` pointer guards) had no behavioural test; (c) two provably equivalent mutants (`_is_linked_git_worktree`: `text=True` and `return None`, both only feed a truthiness test; verified `True/True/False/False` for text on and off in a real linked worktree) are removed at the source by calling `procutil.run_cmd` (always text; unknown is `""`), the module's stated single-subprocess rule. Line numbers are 7.23.0; "now" is the line on the branch.

| Survivor (7.23.0 line) | Mutation | Class | Test / change |
| --- | --- | --- | --- |
| cli_registry.py:618 | `dry_run=True`->False (`worktree rm`) | gap | `test_adapters_respell_the_validated_command[worktree rm one --dry-run]` |
| cli_registry.py:930 | `dry_run=True`->False (`clean`) | gap | `...[clean --dry-run]` |
| config_model.py:330 | `or`->`and` (gitdir shape) | gap | `test_hint_needs_a_dot_git_worktrees_pointer[.git/other/wt, notgit/worktrees/wt]` |
| deploy.py:4432 | `frozen=True`->False | gap | `test_clean_owner_is_an_immutable_record_that_is_attributable_by_default` |
| deploy.py:4447 | `unattributable=False`->True (default) | gap | same test |
| deploy.py:4464 | `allow_repair=False`->True in `_clean_owner` | gap | `test_clean_owner_reads_outdated_facts_without_repairing_them` |
| deploy.py:4517 (x2) | `capture`->False, `check`->True in `_owned_names` | gap | `test_owned_names_keeps_owned_and_reports_foreign_with_reason`, `..._refuses_a_failed_listing_with_its_own_error` |
| deploy.py:4528, 4529 | `>`->`>=` label-field guards | gap | `test_owned_names_tolerates_lines_with_fewer_than_three_fields` |
| deploy.py:4753 | `text=True`->False (`_is_linked_git_worktree`) | EQUIVALENT | site removed: `procutil.run_cmd`; `test_linked_git_worktree_is_detected_with_real_git` |
| deploy.py:4756 | `return None`->`[]` | EQUIVALENT | site removed (`return ""`) |
| deploy.py:4974 (x2) | `capture`/`check` in `_endpoint_foreign_reason` | gap | `test_endpoint_ownership_is_read_from_the_inspect_labels`, `..._cannot_be_inspected_is_foreign_not_an_exception` |
| deploy.py:4976, 4978, 4980 | `!=`->`==`; `or`->`and`; `>`->`>=` | gap | `test_endpoint_*` (own label, one-field output) |
| deploy.py:4991 (x2) | `capture`/`check` in `_network_foreign_reason` | gap | `test_network_ownership_is_read_from_its_labels`, `test_network_that_cannot_be_inspected_...` |
| deploy.py:5599 | `or`->`and` (plan root line) | gap | `test_clean_plan_names_the_known_root_and_marks_an_unknown_one` |
| deploy.py:5604 | `all_states=True`->False (plan) | gap | `test_clean_plan_lists_stopped_containers_too` |
| deploy.py:6588 | `plan_only: True`->False (`--clean --dry-run`) | gap | `test_clean_dry_run_reaches_the_cleanup_in_plan_only_mode` |
| engine.py:456 | `flush=True`->False (slice warning) | gap | `test_unverified_slice_warning_is_flushed` |
| engine.py:616, 643 | `followlinks=False`->True | gap | `test_ownership_scan_does_not_follow_a_symlink_out_of_the_tree`, `test_make_writable_does_not_follow_a_symlink_out_of_the_tree` |
| workspace_env.py:1028-1030 | `capture_output`, `text`, `check` of the own-container inspect | gap | `test_own_container_name_comes_from_the_inspect_output`, `test_failed_own_inspect_warns_with_the_docker_error_and_keeps_the_name` |
| workspace_env.py:1034 (x2) | `or`->`and` in the warning detail | gap | `test_failed_own_inspect_warns_*`, `..._without_stderr_says_no_name_was_returned` |
| worktree.py:6225 | `allow_repair=False`->True | gap | `TestCiu201SurvivorClosure::test_outdated_primary_facts_are_refused_never_repaired` |
| worktree.py:7785, 7805 | `follow_symlinks=False`->True (leak / protected scans) | gap | `..._leak_scan_does_not_follow_a_symlink`, `..._leftover_protected_scan_does_not_follow_a_symlink` |
| worktree.py:8115 | `and`->`or` (`.git` pointer guard) | gap | `..._leftover_without_a_git_file_is_refused_as_pointerless` (+ symlinked `.git` case) |
| worktree.py:8170 | `or`->`and` (branch tip) | gap | `..._adopting_a_leftover_reports_its_tip_and_tolerates_a_gone_record` |
| worktree.py:8206 | `missing_ok=True`->False | gap | same test (record already dropped by another remover) |
| worktree.py:8216 | `resumed=True`->False | gap | same test |
| worktree.py:8405 | `!=`->`==` (dry-run branch plan) | gap | `..._dry_run_branch_plan_omits_the_internal_delete_flag` |

Every new test was verified to FAIL with its mutation hand-applied in a scratch copy (`reports/ciu-survivors2-REPORT.md`). Tests: `tests/tests/test_ciu_201_survivors2.py`, `test_ciu_worktree.py::TestCiu201SurvivorClosure`, `test_ciu_cli_registry.py`.

**Related.** CIU-195 (previous closeout, same pattern), CIU-191 (clean ownership), CIU-182 (dry-run / leftover adoption).

## CIU-202 - `worktree rm` treats a global-only root as a stack and may clean earlier roots before a later root refuses

**Status:** FIXED 2026-11-05 on branch `ciu-sibling-roots-20261105` (unreleased); severity: major (worktree removal refused on a valid root and could otherwise partially clean several roots). `workspace.discover_committed_roots` correctly uses committed `ciu.global.defaults.toml.j2` markers, but `ciu clean` always rendered the selected stack; `config_model.render_stack` raised `ciu.defaults.toml.j2 not found` for `pwmcp/standalone`, which has global defaults and an install override but no stack. A clean plan for only the selected root also missed failures in sibling roots, and real `worktree rm` had no all-roots preflight.

Fix: keep global-only directories as CIU roots because the global marker owns root identity and global configuration. `ciu clean` detects whether the root has a native stack marker or shipped compose and returns the documented INFO no-op when it has neither. For a multi-root checkout, `worktree rm` runs read-only clean plans for all sibling roots and the selected root before any cleanup; without `--force`, a failed plan preserves the checkout before cleaning any root. `--dry-run` shows the same root-plan blockers. Tests copy the real stack root, PWMCP global-plus-install-only root, and nested `ciu/test-repo` markers into a scratch Git tree, assert discovery succeeds for each shape, invoke global-only clean with fake Docker on PATH, and pin successful, failed, and dry-run preflight ordering. The new behavioral tests failed before the fix (5 failures); focused tests pass after it. Review fix round: the no-op applies only to the stack/container/volume parts - `ciu clean --vanilla` in a global-only root still removes the identity network (the instance-vs-main keep rule applies) and then the `VANILLA_RESET_FILES`, and says what it did instead of "nothing to clean"; `_root_has_cleanable_stack` has direct per-shape tests and the root-shape test is now a regression test that runs the real clean entrypoint on the global-only root. User documentation: README, DESIGN-GUIDE, CONSUMERS, and SPEC.

**Related.** CIU-200 (all-root partial cleanup), CIU-198 (separate reset failure), CIU-138 (committed-root discovery).

## CIU-203 — `ciu-gate` R0 dry-run removal test cannot import CIU from its temporary child checkout

**Status:** FIXED 2026-11-09 on branch `ciu-fix-20261109`; severity: release-blocking (deterministic R0 failure). The `ciu-gate` lane supplies a relative `PYTHONPATH=src:../cmru/src:../libraries/worktree/src`. `test_dry_run_of_a_clean_checkout_has_no_blockers` reaches the real `ciu clean --dry-run` child, whose cwd is the temporary Git worktree; Python resolves those entries against that cwd and cannot import `ciu`. The relative lane path was introduced in `e08501b0d` on 2026-11-04. CIU-202 added selected-root cleanup preflight to the dry-run path in `58a2b4420` on 2026-11-05, making the existing test (added in `265eef22e` earlier that day) exercise this child and exposing the failure.

Fix: `tests/conftest.py::python_child_env` derives CIU, CMRU, and worktree-library source roots from the conftest file location and resolves every inherited relative `PYTHONPATH` entry against the CIU project root. An autouse fixture applies the absolute environment before each test, including product subprocesses that copy `os.environ`. Python-child test helpers use the same builder. A foreign-cwd behavioral guard imports `ciu` in a Python child and asserts its source file came from this checkout. The baseline failure was reproduced on `6b7a3216f5ac4515010424f2e4c2de65d447f91c` with the single target test.

The CIU changelog records this test-only release-gate repair under `Testing`; no public capability or product behavior changed.

## CIU-204 — the removal of 16 unused Docker networks has no durable exact-name/ID evidence, and the current network state is UNVERIFIED

**Status:** OPEN (filed 2026-11-10); priority minor audit/compatibility item. Source: the 2026-11-10 session audit (T-066) and its source session-audit row 18.

**Problem.** A controller cleanup narrated that 16 unused Docker networks were removed, but no durable report or evidence file records their exact names/IDs, removal time, ownership labels, or the reason each was safe to remove. The current network state was not checked. CIU owns Docker network lifecycle and cleanup contracts, so this is the closest owning project even though the historical action may have used an operator-local command rather than a supported CIU verb. The exact 16 identities are currently unavailable and must not be inferred from current lists or counts.

**Evidence.** The source session-audit records row 18 as `PARTIAL`: the narration says the action happened, but there is no durable path/evidence list naming the removed set. The audit synthesis says the current state is UNVERIFIED and asks for reconciliation, explicitly requiring a reviewed limitation if contemporaneous data cannot be recovered. No repository record provides the missing names.

**Minimal solution.** Reconcile from read-only facts. Search the available contemporaneous controller/session records for exact names/IDs and timestamps. If found, write one durable cleanup record with the exact pre/post network listing, each removed name and ID, ownership evidence, reason, and command/result. If the identities cannot be reconstructed, write that limitation explicitly and mark the historical set unverified. For the current state, capture a timestamped `docker network ls` inventory with exact IDs/names and classify any network by ownership evidence; do not delete anything from a current-list heuristic. Future cleanup evidence should come from a supported verb or a recorded exact reviewed list, never from narration alone.

**Where.**

- CIU cleanup documentation and the installer/network cleanup evidence report.
- `ciu/src/ciu/deploy.py`: `action_clean` and network ownership/removal reporting for future exact-name evidence.
- CIU tests for dry-run/removal reporting when a future verb materializes the cleanup record.

**Acceptance idea.** A fixture with a reviewed exact-name set produces a record containing pre/post inventories, every exact ID/name, ownership/reason, and command result. A missing contemporaneous record yields a reviewed `historical identities unrecoverable; current state as of <timestamp>` record rather than invented names. A network absent from the reviewed set is never removed.

**Priority.** Minor. No running workload is known to be affected; the defect is auditability and current-state uncertainty.

**Close when.** The historical 16-network set is evidenced by exact identities or a reviewed limitation is recorded, the current network state has a timestamped read-only inventory, and future cleanup paths can persist the same proof without reconstructing it from logs.

## CIU-205 — `ciu up --dir` omits S3.12 selection facts, and the resolved selection is not recorded/guarded across invocations

**Status:** FIXED 2026-11-11 on branch `ciu-205-dir-selection-20261111` (unreleased; filed 2026-11-11); priority medium. Reporter: the netcup-api-filter (naf) controller session, from its independent review of the naf deployment plan; no implementation in this documentation-only filing.

**Problem.** S3.12/CIU-44 makes `ciu.selected_profiles` and
`ciu.deployed_stacks` available to deployment renders and hooks. An operator
can persistently configure a default in `[ciu.instance] service_profiles`
(SPEC S3.1b), and `deploy.resolve_profiles` honors it when no profile names
are supplied; the absence of a configurable default is not the gap. The
single-stack `ciu up --dir <stack>` path calls `engine.main_execution` without
`ciu_context`, so when the selection facts are absent from the render context,
a template that references them fails with the documented Jinja
`UndefinedError`, even though `--dir` is a deployment render and is the
single-stack form named by consumer instructions. S3.12 clause 4 persists no
`ciu.*` fact and exports none, so the selection resolved by one invocation is
also not recorded or guarded across invocations. Consequently, a later
profile-based `ciu up` may resolve a different selection for the same stack
and silently re-render it with a different topology.

**Evidence.** `ciu/src/ciu/engine.py:1990-2023` makes `ciu_context` optional
and deliberately omits the S3.12 keys when it is `None`;
`ciu/src/ciu/engine.py:3130-3147` passes the working directory, compose file,
and other flags in the `--dir` branch but no selection context.
`ciu/src/ciu/deploy.py:228-251` already reads the configured
`[ciu.instance] service_profiles` default when no profile names are supplied;
SPEC S3.1b (`ciu/docs/SPEC.md:280-296`) defines and preserves that
operator-owned file. SPEC S3.12 (`ciu/docs/SPEC.md:545-574`), including
clause 4 at `:571-574`, says no `ciu.*` value is written to `ciu.env` or
exported to the compose environment. SPEC-V8 S9.4
(`ciu/docs/SPEC-V8.md:403-404`) specifies a future immutable per-layout
selection record and its reset semantics. CIU-44 is fixed for profile
deployment renders; this entry is the unhandled engine-mode and
cross-invocation half, not a duplicate of CIU-44.

**Proposed minimal solution.** In the `--dir` path, construct the S3.12 context
for this invocation: resolve profiles through the existing
`deploy.resolve_profiles` default and set `deployed_stacks` to the single
target stack. Then, behind an explicit opt-in key, record the first resolved
selection in instance state and make a later `up` that resolves a conflicting
selection refuse by naming the difference and the `ciu clean --vanilla` remedy.
Use SPEC-V8 S9.4's reset semantics: a successful plain `ciu clean` preserves
the record; only a successful `ciu clean --vanilla` clears it, and a failed or
partial clean must not clear it. The record must not go into `ciu.env` or be
exported as compose environment; it is the v7-shaped half of SPEC-V8 S9.4.

**Where.**

- `ciu/src/ciu/engine.py`: the `--dir` dispatch and `main_execution` context
  construction.
- `ciu/src/ciu/deploy.py`: `resolve_profiles` and the instance-state selection
  check shared by profile and single-stack runs.
- `ciu/docs/SPEC.md` S3.12, `ciu/docs/CONSUMERS.md` section 10, and
  `ciu/docs/CONFIG.md` for the opt-in persistence key.
- CIU engine/deploy/profile tests, including a real template render under the
  single-stack parser.

**Acceptance test idea.** A template using `ciu.selected_profiles` renders
under `ciu up --dir` with the configured instance default. With the opt-in
guard, the first selection is recorded, a later `up` with another selection
refuses and names `ciu clean --vanilla`, and a non-conflicting rerun succeeds.
A successful plain `ciu clean` preserves the record; `ciu clean --vanilla`
clears it; a failed or partial clean leaves it intact. A controlled-wrong run
that omits the context still raises `UndefinedError`; one that changes the
persisted selection without refusing fails its oracle.

**Priority.** Medium. The failure is either immediate and confusing or, after
an apparently successful deployment, a silent topology change.

**Close when.** `--dir` supplies the same coherent S3.12 facts to templates
and hooks as profile deployment, the opt-in record prevents a conflicting
selection across invocations with SPEC-V8 S9.4's reset semantics,
SPEC/configuration documentation matches the shipped behavior, and the focused
CIU tests pass on a clean final commit.

## CIU-206 — no host-wide (cross-checkout) operator secret: an uncached stack can re-prompt or fail in another checkout only when neither an environment value nor a cached value is available, and env silently replaces its cached value

**Status:** FIXED 2026-11-11 on branch `ciu-206-host-secret-20261111` (unreleased; filed 2026-11-11); priority medium. Reporter: the netcup-api-filter (naf) controller session, from its independent review of the naf deployment plan; no implementation in this documentation-only filing.

**Problem.** `ASK_EXTERNAL` caches in the per-stack store and `GEN_LOCAL` in
the per-checkout project store (SPEC S4.9), so an operator-supplied credential
shared by every checkout, such as a mailbox or DNS-provider account used by
live tests, can be prompted for or fail non-interactively once per stack
whenever a worktree has neither an environment value nor a cached value.
There is no local host-wide operator-secret scope shared across checkouts.
`ASK_FILE` can reference a file outside the checkout, but the v7 contract
requires only that the external absolute path exist and be readable; it does
not document or test whether that path is reachable by the Docker daemon under
DooD.

**Evidence.** External naf context (WP6 and its independent Opus review, as
reported by the filing session and not re-read here) identifies the
cross-checkout credential duplication. In
`ciu/src/ciu/secrets/materialize.py:422-449`, `ASK_EXTERNAL` checks
the environment locator and then `CIU_SECRET_*`; when neither is present, it
reuses the per-stack cache. Only when both are absent does it prompt
interactively or fail non-interactively. An environment value calls
`_persist`, whose atomic replacement at `:165-202` overwrites the cached
value without a notice. A second worktree has a different per-stack cache
(`:80-102`) and can therefore prompt or fail again when no environment value
is supplied; `GEN_LOCAL` uses the per-checkout project store instead. SPEC-V8
S10.4 defines host-scoped secrets,
but its S10.6.1 store is still one per instance; v7 exposes
`[deploy.hosts.<h>.secrets]` only for remote-host bootstrap material (S14.3a,
CIU-35), not a local cockpit credential shared by checkouts; its store is
the project-store namespace under `ciu/docs/SPEC.md:4162-4188`. `ASK_FILE`'s
S4.14 external-path clause (`ciu/docs/SPEC.md:712-715`) makes
`ciu/src/ciu/secrets/materialize.py:452-466` use the external absolute path
verbatim, but supplies neither a host-wide declaration nor a tested
DooD reachability rule.

**Proposed minimal solution.** Define one documented local host-scoped operator
secret source in the v7 secret grammar, or a documented and tested `ASK_FILE`
pattern for a host-level file, including the exact mount-path rules at the
Docker-daemon boundary. A host-level source is materialized once and can be
file-mounted into any checkout's requesting stacks without another prompt or a
checkout-local copy. In the chosen scope, values are disclosed to the process
that materializes them but never printed. Independently, when an environment
value would overwrite an existing `ASK_EXTERNAL` store value, print a notice
naming the secret and that the stored value was replaced, never the value.

**Where.**

- `ciu/src/ciu/secrets/materialize.py`: `ASK_EXTERNAL` resolution, reuse, and
  overwrite behavior; `ASK_FILE` path validation for the selected host-wide
  pattern.
- `ciu/src/ciu/hosts.py` and the `secrets host` CLI/docs if the existing
  host-secret namespace is extended rather than using `ASK_FILE`.
- `ciu/docs/SPEC.md` S4 and S14.3a (or a new numbered scope), `ciu/docs/CONFIG.md`
  secrets chapter, and `ciu/docs/CONSUMERS.md`.
- CIU secret materialization, host-secret, and Docker-boundary tests.

**Acceptance test idea.** Two checkouts declare the same operator credential
from one host-level source; the second materialization does not prompt and does
not create a second authoritative copy. A Docker-path fixture proves the
declared source is visible at the daemon under the documented DooD form. An
environment value replacing a stored value emits a notice naming the secret;
the test asserts the value itself never appears in output.

**Priority.** Medium. The workaround duplicates operator state, invites drift
between checkouts, and currently changes a cached credential without saying so.

**Close when.** One supported host-wide source or tested host-file pattern
serves every checkout under the documented path rules, the no-second-prompt
and Docker-reachability oracles pass, environment-over-store replacement is
disclosed without leaking content, and the grammar and user documentation
describe the same contract. A recorded decision not to add host-wide storage
also closes the item when it documents the tested `ASK_FILE` alternative for
the target deployment and verifies it at the daemon boundary.

## CIU-207 — broad CIU R2 campaigns have no diff-scoped base or cost preflight for release planning

**Status:** OPEN (filed 2026-11-11); priority major (a single ordinary campaign can consume about a day of a test host); source: host-campaign controller session record 2026-11-11; related to CIU-190, Run-Gate RG-26/RG-263, and netcup NC-37.

**Problem.** CIU's async R2 lane executes the whole CIU suite per mutant, so candidate count determines campaign duration. The lane has `base_source = "request"` and a broad historical source diff can select hundreds of candidates, but CIU's release documentation and campaign contract do not require an explicit latest-release diff base, a source-diff preflight, or an inventory/cost estimate before launching. Operators can therefore spend a day rediscovering source changes that are small or absent, or run a historical base and produce a candidate population unrelated to the release being evaluated. CIU-190 correctly separates async R2 (`ciu`) from the release gate (`ciu-gate`), but does not define how the asynchronous campaign is scoped and planned.

**Evidence.** The host-campaign controller session record 2026-11-11 measured CIU candidates at about 100-150 seconds each, with 627 candidates implying roughly 20-26 hours on the slower test host. The previous release `ciu-v7.24.0` as the base for `ciu-v7.24.1` changed no file under `ciu/src`, producing `NO_MUTANTS` only after a roughly four-minute baseline. The eventual campaign used `ciu-v7.22.0`, yielding 9-10 source files and 627 candidates. The record explicitly leaves release-gating/base-scope planning as follow-up work. CIU-190 already records that `ciu-gate` is the release gate and `ciu` is the asynchronous latest-release mutation campaign.

**Proposed minimal solution.** Define a release-campaign planning contract before launch:

- `ciu-gate` remains the merge/release gate (R0/R1/R3); `ciu` R2 never blocks release.
- The async campaign requires an explicit latest-released comparison base unless a narrower source scope has a recorded decision; do not default to the oldest historical R2 base or to `HEAD`.
- Before materialization/baseline, run the read-only `git diff --stat <base> <tag> -- ciu/src` check. An empty source diff is a named no-source-work result, not `NO_MUTANTS` evidence.
- Produce a bounded preflight inventory: resolved base/tag commits, changed source files, selected candidate count, per-candidate cost reference, estimated serial wall time, lane budget, and expected number of resumable attempts. The estimate must cite measured data and show the calculation; it is not a fabricated hardware default.
- Require the chosen base, source scope, inventory, and estimate to be recorded in campaign metadata and remain immutable across resume attempts. A different base requires a new campaign name.

Keep the implementation in the supported campaign/planning surfaces; do not encode host speed or make the release workflow depend on a particular host.

**Where.** `ciu/run-gate.toml` and `ciu/assay.toml` lane documentation; `ciu/README.md`, `ciu/docs/DESIGN-GUIDE.md`, and campaign/consumer guidance; the T3 campaign entry/preflight owned by netcup NC-37 and generic Run-Gate source-diff checking in RG-263; CIU docs-contract tests.

**Acceptance test idea.** A planning fixture with a latest-release source diff records the commits, changed files, candidate inventory, measured seconds-per-candidate input, estimated wall time, and attempt count. A tests-only diff is refused before baseline with a distinct no-source-work reason. A historical/broad base without a recorded decision is refused, while a recorded narrower-scope campaign is admitted. A resume with a different base refuses. A docs contract asserts `ciu-gate` is not the R2 campaign and that CIU R2 cannot block a release. Removing the base/inventory/cost preflight fails the focused oracle.

**Priority.** Major. The measured 20-26-hour campaign makes an unscoped or under-explained base a substantial host-capacity and release-timing hazard.

**Close when.** CIU documents `ciu-gate` as the release gate and the explicit latest-release diff-scoped `ciu` R2 campaign contract; NC-37/RG-263 provide the pre-baseline source-diff and frozen-base enforcement; a bounded inventory/cost preflight records its evidence before execution; and pass, tests-only-refusal, broad-base-refusal, and mismatched-resume oracles pass on a clean final commit.

## CIU-208 — profile-mode `ciu up` drops a profile's `topology_overrides` from the per-stack engine render

**Status:** FIXED 2026-11-18 (merged to main as `66db19734`, unreleased; fix commit 8d8dd2ed3). Resolution: `Profile.topology_overrides` carries the accumulated override; `action_deploy` -> `_run_stack` -> `engine.main_execution(topology_overrides=...)` deep-merges it over the per-stack render's own `topology` (override only, not the root `Profile.config`, so the render's own chain values for every other key stay); callers passing none keep today's call shape. A nested global layer cannot exist below a CIU root (a nested defaults file becomes its own env root), so the nested-fixture idea was replaced by a unit test that the merge never swaps the rendered chain. `ciu up --dir` is unchanged (CIU-205 scope; it derives only the selection facts). Original filing: priority medium; source: CIU-205 implementation report section 4 item 4; related to S7.4/CIU-44 and CIU-205. CIU-44 is FIXED; CIU-205 is FIXED, unreleased, and merged on main. This is a pre-existing S7.4 defect in profile-mode `ciu up`, not a missing part of CIU-205's deliberately narrower `--dir` selection-facts fix.

**Problem.** Profile resolution deep-merges a selected profile's
`topology_overrides` into `Profile.config`. CIU's preflight render and the
`ciu resolve` identity render use that overridden config, so they report the
profile's host/port/flag values. The real per-stack deployment does not:
`action_deploy` calls `_run_stack` without the resolved profile config, and
`main_execution` re-renders the global chain from disk without applying the
profile override before rendering the stack. A config or Compose template
that reads `topology.services.<name>.<key>` therefore receives the disk-chain
value in the container that starts, while `ciu resolve`, preflight validation,
and `--render-toml` can report the profile-overridden value. This violates
S7.4's promise that `topology_overrides` applies while the profile is active.

CIU owns the defect because it composes profiles and renders the effective
config; a consumer cannot make its own override survive CIU's second render.
This matters to naf, whose planned internal/public deployment types want
per-profile flags under `[topology.*]`: such a flag can pass validation and
be visible to `ciu resolve` yet be absent from the deployed workload. At the
checked dstdns main (`994e5f82cc5cb53b0d3a4d6ff7d1ebc6b9bdb55b`) there is no
current live `topology_overrides` declaration in a CIU config and therefore
no current dstdns workload impact; `applications/worker-io/ciu.compose.yml.j2:67`
and the controller counterpart mention the mechanism only in comments.

**Evidence.**

- `ciu/docs/SPEC.md:1227-1233` defines `topology_overrides` as deep-merged
  over `topology.*` while the profile is active.
- `ciu/src/ciu/deploy_pkg/profiles.py:306-338` deep-merges the active profiles'
  topological overrides into the returned `Profile.config`.
- `ciu/src/ciu/deploy.py:371-400` renders selected stacks for preflight with
  `profile.config`; `ciu/src/ciu/deploy.py:6806-6809` invokes that preflight
  render in profile mode.
- `ciu/src/ciu/deploy.py:444-484` resolves service identities through
  `profile.config`, which is why `ciu resolve` sees the override.
- `ciu/src/ciu/deploy.py:2885-2894` starts each selected stack through
  `_run_stack` with env, compose profiles and selection facts but no resolved
  profile config or topology override.
- `ciu/src/ciu/deploy.py:2950-2998` shows `_run_stack` has no profile-config
  parameter and calls `engine.main_execution` without one.
- `ciu/src/ciu/engine.py:2079-2087` re-renders the global chain from disk, and
  `ciu/src/ciu/engine.py:2103-2113` renders the stack from that unchanged
  chain. `ciu/src/ciu/engine.py:2636-2639` explicitly records this current
  profile-mode limitation.

**Reproduction idea.** Use a fixture whose global default sets
`[topology.services.redis] internal_host = "base-default"`, whose selected
profile sets the same key to `"profile-peer"`, and whose stack template writes
the value into a config file or Compose environment entry. The preflight
render and `ciu resolve` report `profile-peer`; the real
`action_deploy`/`_run_stack` path renders `base-default` into the stack that
is handed to Compose.

**Proposed minimal solution.** Thread the active profile's composed
`topology_overrides` (or the resolved profile config plus a targeted override)
into `_run_stack` and `engine.main_execution`, and apply the override to the
global chain after `main_execution` renders it. Applying only the accumulated
topology override preserves the effect of directories below the repo root in
the normal global chain; replacing that chain wholesale with root
`profile.config` would lose nested layers. The overridden chain must then feed
the Step 3 stack render and every downstream consumer of the effective stack
config. Do not fix this only in the preflight path.

**Where.** `ciu/src/ciu/deploy.py` (`action_deploy`, `_run_stack`),
`ciu/src/ciu/engine.py` (`main_execution`'s global-render boundary), and
`ciu/src/ciu/deploy_pkg/profiles.py` if the composed topology override needs
to be carried explicitly. Add focused deploy/profile tests; update
`ciu/docs/SPEC.md` S7.4/S3.12 and consumer guidance to state one effective-render
contract if the wording needs clarification.

**Acceptance test idea.** A focused integration test drives real
`action_deploy` into `_run_stack` with Docker/Compose faked only at the process
boundary: the stack template receives `"profile-peer"`, and the final Compose
config carries the same value that `ciu resolve` reports. The controlled-wrong
implementation that omits the profile from `_run_stack` receives
`"base-default"` and fails the oracle. A nested-global fixture also proves the
override is applied without replacing the working directory's own chain
layers. A test that reads only the preflight rendering is insufficient because
it already passes.

**Priority.** Medium. A mismatch between validation/resolve output and the
deployed workload can silently send a multi-host workload to the wrong
endpoint or disable an intended deployment flag; it is currently latent in
dstdns but directly relevant to naf's planned profiles.

**Close when.** Profile-mode `ciu up` applies the same composed
`topology_overrides` to the per-stack engine render and final Compose config as
it applies to preflight and `ciu resolve`, nested global-chain layers remain
effective, the live-path oracle fails in the controlled-wrong implementation,
and the normative/documented contract matches the implementation.

## CIU-209 — `ciu dev` bypasses `[ciu.instance] service_profiles` and the CIU-205 selection-record check

**Status:** FIXED 2026-11-18 (merged to main as `66db19734`, unreleased; fix commit 3710298ba). Resolution: `ciu dev` resolves through `deploy.resolve_profiles` and calls `selection_record.enforce(..., write=False)` after resolving and before any stack render or Docker call; SPEC S3.12 clause 5 and S5a.3, CONSUMERS and CHANGES (behaviour change noted) updated. Original filing: priority medium; source: CIU-205 implementation report section 4 item 4; related to CIU-205, which is FIXED, unreleased, and merged on main. This does not reopen CIU-205's `ciu up --dir` scope.

**Problem.** `ciu dev` calls
`deploy_pkg.profiles.resolve_profiles` directly. That resolver falls back to
`CIU_SERVICES_PROFILE` and then the unnamed default; it has no access to the
instance overlay and therefore ignores `[ciu.instance] service_profiles`.
The `deploy.resolve_profiles` wrapper, used by plain `ciu up` and since CIU-205
by `ciu up --dir`, checks the instance default first when no `--profile` was
given. Consequently, a checkout can render its orchestration selection as one
profile while `ciu dev` renders another without any explicit CLI selection.
`ciu dev` also computes S3.12 selection facts and starts a Docker container
but never calls `selection_record.enforce`, so an existing CIU-205 record does
not guard this path against a conflicting profile.

CIU owns both parts: `[ciu.instance] service_profiles` is a CIU-defined
default-selection source, and the selection record is a CIU-owned guard
checked by CIU verbs before Docker mutation. Leaving `ciu dev` outside both
rules lets the same checkout render different deployment-type facts depending
on which CIU verb is used.

**Evidence.**

- `ciu/src/ciu/dev.py:333-343` imports the profile package directly and calls
  its `resolve_profiles`, passing only the literal `--profile` value.
- `ciu/src/ciu/deploy_pkg/profiles.py:252-264` resolves the direct call from
  names, then `CIU_SERVICES_PROFILE`, then the default; it does not read
  `[ciu.instance] service_profiles`.
- `ciu/src/ciu/deploy.py:229-252` is the wrapper that reads and validates
  `[ciu.instance] service_profiles` before delegating to the profile package.
- `ciu/src/ciu/engine.py:2074-2077` and `:2630-2649` show the CIU-205
  single-stack path using that wrapper and the value as its selection facts.
- `ciu/src/ciu/dev.py:345-353` renders `ciu dev` using the directly resolved
  profile and its `ciu.selected_profiles`; `:392-400` starts the resulting
  Docker command.
- `selection_record.enforce` is called only at
  `ciu/src/ciu/engine.py:2092-2097`,
  `ciu/src/ciu/deploy.py:2882-2884`, and
  `ciu/src/ciu/deploy.py:6793-6797`; neither `ciu/src/ciu/dev.py` nor the
  `ciu dev` CLI dispatch calls it.

**Reproduction idea.** Put
`service_profiles = ["public"]` in `ciu.global.instance.toml.j2` and a
different profile in ambient `CIU_SERVICES_PROFILE`. A stack template branches
on `'public' in ciu.selected_profiles`. `ciu up`/`ciu up --dir` selects the
instance default, while `ciu dev` follows the direct resolver's env fallback
and renders the unselected branch. With a CIU-205 record
`["public"]` and `ciu dev --profile internal`, the conflicting dev path starts
without the exit-2 refusal that guards `ciu up`.

**Proposed minimal solution.** Replace the direct package call in `ciu dev`
with `deploy.resolve_profiles`, preserving explicit `--profile` precedence and
the per-checkout instance default; the resolver correction itself is a
one-line call-site change. After computing the selection facts and before
building/running the dev container, call
`selection_record.enforce(..., write=False)`. Proposed semantics: `ciu dev`
checks an existing record but does not create one, because a dev run does not
establish a deployment type. Document that read-only guard boundary in S3.12
clause 5.

**Compatibility note.** This intentionally changes `ciu dev` for checkouts
that set `[ciu.instance] service_profiles`: with no explicit `--profile`, the
instance default now wins over ambient `CIU_SERVICES_PROFILE`, so the rendered
topology overrides and `ciu.selected_profiles` can change. The resolver-only
change does not alter dev's rendered environment overrides: `run_dev` renders
from `resolved_profile.config`, while profile `env_overrides` are held
separately and are not consumed by that render. Explicit `--profile` still
wins; checkouts without `service_profiles` retain CLI/env resolution, and the
added record check has no effect until the checkout opts into
`[ciu.selection_record]`. Record this as a user-visible behavior change in the
release notes and consumer documentation.

**Where.** `ciu/src/ciu/dev.py` (`run_dev` and its CLI dispatch if the guard
needs the repo root/profile context), `ciu/tests/tests/test_ciu_dev*.py`,
`ciu/docs/SPEC.md` S3.1b/S7.5/S3.12 clause 5, `ciu/CHANGES.md`, and consumer
guidance for `ciu dev`.

**Acceptance test idea.** A fixture with profiles `internal` and `public`,
instance `service_profiles = ["public"]`, ambient
`CIU_SERVICES_PROFILE=internal`, and a template rendering
`'public' in ciu.selected_profiles` runs `ciu dev` through its fake Docker
build/run boundary and observes `public`; an explicit `--profile internal`
observes `internal`; and a checkout without `service_profiles` retains the
ambient fallback. With a guarded `public` selection record,
`ciu dev --profile internal` exits 2 before build/run and names both subsets;
a matching `public` invocation proceeds. The controlled-wrong implementation
that calls the profile package directly observes `internal` and fails both
the instance-default and record-conflict oracles.

**Priority.** Medium. The default profile is intended to be authoritative for
one checkout; ignoring it changes the dev render and bypasses the only
cross-invocation deployment-type guard.

**Close when.** `ciu dev` resolves the same instance-default/CLI precedence as
`ciu up`, its selection is compatible with the CIU-205 record contract before
Docker mutation, the behavior change and compatibility impact are documented,
and the instance-default, explicit-override, ambient-fallback, matching-record,
and conflicting-record oracles pass on a clean final commit.

## CIU-210 — the CIU R2 lane is pinned to one worker in both tag-time configuration and its documentation-contract test

**Status:** PENDING on branch `r2-jobs-20261111` (job `r2-jobs`); priority major (the committed configuration leaves most available lane capacity unused and its documentation-contract test prevents a corrected release tree from reaching R0). Source: host-parallel R2 controller record 2026-11-11; related to CIU-207, Assay B527/B528, Run-Gate RG-264, and netcup NC-41.

**Problem.** CIU's async R2 lane is pinned serial by `ciu/assay.toml`:
`judge.mutation.jobs = 1`, with the CIU lane's declared memory too small for
more than one worker. The documentation-contract test at
`ciu/tests/tests/test_ciu_documentation_contract.py` also asserts
`judge.mutation.jobs == 1`, so changing the lane declaration alone makes the
R0 baseline fail before mutation starts. The serial declaration and test
therefore encode a capacity ceiling that is part of the judged tree and cannot
be raised during a running campaign without changing the judge identity and
invalidating finished-candidate state.

**Evidence.** The host-parallel R2 controller record measured the CIU lane at
three workers as 1.27 candidates/min versus 0.41 candidates/min serial, a
3.1x increase, on the four-core test host used for the pilot. Host memory
stayed flat at about 2.2 GB and the run reported no OOM. A first restart after
changing the lane declaration alone failed R0 at the `jobs == 1` assertion;
a second tree with both the declaration and test changed ran parallel
candidates normally, demonstrating that both files must move together.

**Pending correction.** Branch `r2-jobs-20261111` (job `r2-jobs`) changes the
lane to `jobs_max = 3`, raises its memory allocation to 3g, and relaxes the
documentation-contract test to assert the three-worker ceiling rather than a
serial override. That branch must be merged before the next CIU release can
exercise a parallel R2 lane.

**Where.** `ciu/assay.toml`, `ciu/run-gate.toml`,
`ciu/tests/tests/test_ciu_documentation_contract.py`, CIU release/campaign
documentation, and the release-tag evidence.

**Acceptance test idea.** A clean release tree declares a positive worker
ceiling greater than one and sufficient lane memory, and its documentation
contract pins the ceiling without also pinning an explicit serial override.
The existing controlled-wrong declaration that restores `jobs = 1`, omits
`jobs_max`, or under-allocates memory fails the focused contract before a
campaign can start.

**Close when.** Branch `r2-jobs-20261111` is merged, the next released CIU
tree contains the three-worker ceiling and matching 3g lane memory, and that
release's R2 lane records all of the following evidence: a PASS baseline; a
Run-Gate attempt log showing the selected worker count `N > 1`; active
candidate progress and finished-candidate state under that release tag; and
no OOM or other capacity refusal. The campaign evidence must also show that
the ceiling was committed in the tagged tree before the run, not changed while
the campaign was active.

## CIU-211 — equivalence and bounded-timeout record for CIU R2 campaign survivors

**Status:** KNOWN ISSUE/work record for the campaign evidence on branch
`ciu-r2-tests-20261112`; no CIU-specific Assay equivalence-waiver mechanism is
configured. Twelve candidates remain survivors in the original verdict with
the source-level dispositions below. Seven `budget_exceeded` candidates were
reapplied by hand and killed through deterministic, bounded tests; their
timeout-killed campaign label is not itself counted as a kill. The remaining
suite-level per-test deadline gap is tracked separately as CIU-212.

The 7.25.0 follow-up equivalences below are indexed by source location and
mutation because the supplied campaign file set did not include candidate
hashes for these rows.

**Equivalent candidates.**
- `bebee6f0bbdd0fd9f2b5697097639b5387ed1d35fc43dd567814a41980911092` —
  `_is_linked_git_worktree.rev()` returns `""` or `None` only on command
  failure; its caller tests both with truthiness and short-circuits before
  `realpath`, so the result is identical.
- `1409e8cec99fa5dc79236c7dd3cf4be428fedc9a80852b06af81d6e611d03284` —
  `_root_has_cleanable_stack()` resolves its root and removes every symlink
  directory from `os.walk`'s descent list; `followlinks=True` cannot traverse
  those children.
- `a6ea8803203888e4222e335953a8f2cf3e6937e5454f9d0e240dd0a4836ba1ce` —
  the prepare-only progress message is followed only by result construction
  and function return, so normal CLI process exit flushes the same output.
- `de47231c52974668686e82de56b0b751b760a38d7a660b4c638e2db5d9bb37b9` —
  the dry-run “skipping compose up” message is followed by result construction
  and return; no child process or blocking operation waits on the flush.
- `45f4e33b281c17e49984a078229e66a37d1179c2389758b7eaa4528766cdf9cc` —
  the supported one-shot preparation caller passes `skip_hooks` explicitly to
  `engine.prepare_stack`, so that internal helper's default is not consumed.
- `9de29b8c1199292035de29b85c4774967f3415a6d4a64d9f8cd3aebd83abef85` —
  the supported `ciu run` caller passes `opts.skip_hooks` explicitly to
  `oneshot.run_cli`; its internal helper default is not consumed.
- `726989a145d7ad4e80cbf09cc184df6ba9cb26fc9c919e41c41c9ac3680adbc2` —
  changing key order in the normalized extension YAML only changes a private
  temporary input; Compose parses the same YAML mapping.
- `a2ca1cef7c649179a1c6cb0fec8c9f3b4813ac61b6fbadd5f21763adfcc86ba1` —
  `_compose_file_args()` writes the normalized extension to a private temp
  file; unsorted YAML mapping keys have the same Compose meaning.
- `de3f30a43951fc6c9f1719b39eb07bd8ba223d01eefda9d7e814833c7b23a817` —
  `_run_detached()` always passes `detach=True`, and `_run_compose_argv()`
  disables TTY/stdin whenever detached regardless of `interactive`.
- `24801879a3334de2c85ab87c80dfbd066b0bb27714d7dac4fcc2439a45c3d1bb` —
  after `forwarded_signal` is set, the Docker signal command either raises
  and exits or succeeds and sets `signal_deadline` before the next loop guard;
  the two non-None facts are paired on every reachable path.
- `89ce62ebee7c13d7791a81cbe18defb49f8c140bf672660bedd0385e82cb3205` —
  every `_preflight_clean_roots()` call supplies `json_output` explicitly,
  so its default does not affect a caller.
- `d48d03b2e6ed85a035ab541c601daa679b142e2d510e19173a39e150f2ae7790` —
  `_preflight_clean_roots()` calls `_clean_in(..., plan_only=True)`; that path
  always builds `--dry-run`, and the `yes` value is never used to mutate state.

**7.25.0 source-location equivalences.**

| Source location | Mutation | Equivalence rationale |
|---|---|---|
| `engine.py:2545` | `flush=True` → `False` on the “Starting stack” progress message | The text, control flow, and Compose invocation are unchanged; only delivery timing can differ while stdout is buffered, and the owning CLI flushes the same output when it returns. |
| `materialize.py:623` | `flush=True` → `False` on the replacement notice | The same diagnostic and secret result are produced; stderr is line-buffered and the stream is flushed on process exit. |
| `selection_record.py:149` | `flush=True` → `False` on the record-created notice | The record is already atomically published and the function returns the same selection; only progress-output delivery timing can differ. |
| `oneshot.py:711` | `flush=True` → `False` on the event-sink failure notice | The same failure notice is emitted and the one-shot continues with the same dropped-event behavior; no control-flow decision depends on the flush flag. |
| `deploy.py:5808` | `followlinks=False` → `True` in the cleanability walk | The loop removes symlink directories from `directories` before descent, so the walker never follows those links. This is the 7.25.0 location for the existing symlink-pruning equivalence above. |
| `deploy.py:4886` | `return ""` → `None` on a failed Git metadata query | Both values are falsey, and the caller short-circuits on truthiness before `realpath`; this is the 7.25.0 location for the existing Git-metadata equivalence above. |

**CIU 7.25.1 KSM survivor closure.** The 20 survivors from the CIU R2 7.25.1 report were individually replayed against the new KSM tests in an isolated scratch checkout. Nineteen are test gaps and are killed by the behavioral tests listed in the package report; one is equivalent.

| Source location | Mutation | Disposition |
|---|---|---|
| `ksm.py:135` | `or` → `and` | Killed by `test_wrong_magic_in_header_sized_object_is_refused` using a 200-byte ELF-shaped blob with wrong magic. |
| `ksm.py:135` | `<` → `<=` | Killed by `test_64_byte_elf_header_threshold_distinguishes_short_and_exact`; a complete 64-byte header remains accepted. |
| `ksm.py:150` | `>` → `>=` | Killed by `test_program_header_ending_at_eof_is_accepted_but_truncation_is_refused`. |
| `ksm.py:187` | `==` → `!=` | Killed by `test_dependency_error_uses_the_matching_singular_or_plural`. |
| `ksm.py:233` | `parents=True` → `False` | Killed by `test_build_creates_all_cache_parent_directories[shim]`. |
| `ksm.py:254` | `capture_output=True` → `False` | Killed by `test_failed_build_reports_captured_text_with_stderr_precedence[shim]`. |
| `ksm.py:254` | `text=True` → `False` | Killed by `test_failed_build_reports_captured_text_with_stderr_precedence[shim]`. |
| `ksm.py:264` | `or` → `and` | Killed by `test_failed_build_reports_captured_text_with_stderr_precedence[shim]`. |
| `ksm.py:277` | `missing_ok=True` → `False` | Killed by `test_missing_bad_build_artifact_does_not_mask_verification_error[shim]`. |
| `ksm.py:280` | `missing_ok=True` → `False` | Killed by `test_source_cleanup_is_safe_when_the_copy_is_already_gone[shim]`. |
| `ksm.py:347` | `parents=True` → `False` | Killed by `test_build_creates_all_cache_parent_directories[wrapper]`. |
| `ksm.py:362` | `capture_output=True` → `False` | Killed by `test_failed_build_reports_captured_text_with_stderr_precedence[wrapper]`. |
| `ksm.py:362` | `text=True` → `False` | Killed by `test_failed_build_reports_captured_text_with_stderr_precedence[wrapper]`. |
| `ksm.py:372` | `or` → `and` | Killed by `test_failed_build_reports_captured_text_with_stderr_precedence[wrapper]`. |
| `ksm.py:381` | `missing_ok=True` → `False` | Killed by `test_missing_bad_build_artifact_does_not_mask_verification_error[wrapper]`. |
| `ksm.py:384` | `missing_ok=True` → `False` | Killed by `test_source_cleanup_is_safe_when_the_copy_is_already_gone[wrapper]`. |
| `ksm.py:403` | `capture_output=True` → `False` | Killed by `test_image_entrypoint_returns_the_captured_declared_array`. |
| `ksm.py:403` | `text=True` → `False` | Killed by `test_image_entrypoint_treats_json_null_as_no_entrypoint`. |
| `ksm.py:403` | `check=False` → `True` | Killed by `test_image_entrypoint_returns_none_for_nonzero_inspect_without_raising`. |
| `ksm.py:465` | `""` → `None` | EQUIVALENT: the sole consumer, `check_entrypoint_drift`, tests `not current` before comparing it; both values are falsey and produce the same refusal for an uninspectable image. |

The malformed-header probes also found a separate accepted-invalid-input defect: `e_phentsize = 0` is used as an empty bounds length while the parser still reads fixed-width fields. CIU-217 tracks that defect; the strict xfail documents current behavior and is not counted as a survivor closure.

**Review scope.** These equivalences are tied to campaign 7241 and the stated
control-flow invariants. If any invariant changes, re-triage the corresponding
candidate before relying on this record; do not silently convert the original
survivor verdict into a kill.

**Seven budget-exceeded decisions.** The candidate IDs and mutations below are
the complete `budget_exceeded.csv` set. Each mutant was reapplied in a scratch
copy and the named focused test failed promptly; the unmutated branch passes
the same test. The decisions use injected clocks, fake process sentinels, and
the fake process's poll limit, so none relies on host speed or a wall-clock
wait.

| Candidate ID | Mutation | Why it never terminates | Bounded decision | Test or reason |
|---|---|---|---|---|
| `be980696232af74d984cc101e748931e4de388098d544cca81a2394ce07b7bbd` | `_EventWriter.__init__`: `self.failed = False` → `True` | The event sink starts dead, so launch/exit records are permanently suppressed and an event consumer waits for output that cannot arrive. | test added | `tests/tests/test_ciu_r2_7241_survivors.py::test_event_writer_starts_live_and_emits_a_record` |
| `26d710e1d03c6fbe92363a53f59de588cf352d2758b523db810f1f8245215fca` | `_EventWriter.write`: `written <= 0` → `written < 0` | A zero-byte write leaves the memoryview unchanged and the loop immediately retries forever. | test added | `tests/tests/test_ciu_r2_7241_survivors.py::test_event_writer_treats_zero_byte_write_as_a_bounded_failure`; a second-write sentinel raises instead of waiting. |
| `31fc9e9fc82339745bffdce00c08a25e5a40e6b91ae0596820d39787cb0833af` | `_run_foreground`: initial `escalated = False` → `True` | The grace-deadline branch believes escalation already happened and never sends the grace-expired kill while Compose remains alive. | test added | `tests/tests/test_ciu_run_launch.py::test_foreground_escalation_is_once_even_while_compose_remains_alive`; fake monotonic time and a bounded fake process force the transition. |
| `b1193374a0c63a2bc2fd2defc0d87ce426aa147bf207e9ae141dee53cb626a22` | `_run_foreground` poll: `returncode is not None` → `returncode is None` | The inverted exit check treats a live Compose client as exited and can no longer take the terminal break for a real exit, leaving the launch path unresolved. | test added | `tests/tests/test_ciu_run_launch.py::test_foreground_start_timeout_removes_ours_and_stops_the_compose_client`; the fake poll limit bounds the wrong path. |
| `97dabf64f11267ecbfa5e3a578b7a49e161030d4f7e8bdef2bad43fe29865bcb` | `_run_foreground` start guard: `launched is None` → `launched is not None` | The missing-launch deadline becomes unreachable, so a Compose process that never exposes the container is polled forever. | test added | `tests/tests/test_ciu_run_launch.py::test_foreground_start_timeout_removes_ours_and_stops_the_compose_client`; the fake poll limit bounds the wrong path. |
| `d0f6ec4e3e3891bb72f3499f8081f7c62ba30c729b183a15ddc84512aff13343` | `_run_foreground` escalation guard: `forwarded_signal is not None` → `is None` | After a signal is forwarded, the guard becomes false forever, so escalation never fires while Compose remains alive. | test added | `tests/tests/test_ciu_run_launch.py::test_foreground_escalation_is_once_even_while_compose_remains_alive`; fake monotonic time and a bounded fake process force the transition. |
| `1820562f20b00866601536d1f6df3e088b67df90ff06231e072517a93d62068b` | `_run_foreground` escalation guard: `signal_deadline is not None` → `is None` | The deadline-established branch becomes false forever, so the process is never escalated after the signal grace period. | test added | `tests/tests/test_ciu_run_launch.py::test_foreground_escalation_is_once_even_while_compose_remains_alive`; fake monotonic time and a bounded fake process force the transition. |

## CIU-212 — the CIU test suite has no per-test timeout, so non-terminating mutants exhaust the candidate budget instead of failing promptly

**Status:** OPEN (filed 2026-11-12); priority major for R2 classification and
capacity. Source: CIU R2 campaign 7241 analysis (2026-11-12); related to the
behavioral survivor work and equivalence record on pending branch
`ciu-r2-tests-20261112`. This entry covers the remaining suite-level timeout
gap, not another survivor test or equivalence disposition.

**Problem.** Both CIU's `ciu` R2 lane and `ciu-gate` invoke pytest without a
per-test deadline. `--maxfail=1` stops after a failing assertion, but it cannot
bound a test that never returns. Campaign 7241 therefore recorded seven
CPU-live, non-terminating `oneshot.py` mutants as `budget_exceeded` rather than
as ordinary kills. The same lack of a per-test bound makes a slow suite and a
true hang indistinguishable at the candidate budget. The margin is thin:
survivors reached 282 s against the 300 s candidate budget, and 21 survivors
exceeded 250 s. Future worker contention can therefore turn an ordinary slow
survivor into another adverse bucket or hide it behind a timeout.

**Evidence.** Campaign `ciu-v7.24.1` against `ciu-v7.22.0` judged 627
candidates: 539 killed, 81 survived, and 7 `budget_exceeded`. All seven are in
`ciu/src/ciu/oneshot.py` at release lines 660, 703, 1176, 1276, 1287, 1292
(two operators at 1292). They are timeout-killed after about 301 s and
CPU-live at the deadline: a zero-byte sink write spins, foreground poll-loop
guards are unreachable, and signal escalation/failure state never advances.
The current pytest configuration has no `pytest-timeout` dependency,
`timeout_method`, or command-line deadline. The pending survivor branch adds
behavioral coverage and documents source-level equivalences, but it does not
add a suite-wide test deadline.

**Minimal solution.** Add an explicit per-test deadline to both CIU pytest
lanes, using a timeout plugin whose failure protocol terminates the test
process rather than leaving a live worker. Keep the R2 per-candidate budget as
the outer guard. Calibrate the per-test bound from measured CIU test durations
under the selected worker count, record that derivation and its margin in the
lane documentation, and revise it only through a recorded lane/judge identity
change. A timeout must surface as an ordinary failed test naming the hung
test, so Assay classifies the mutant as killed rather than alive at the
candidate deadline.

**Where.** `ciu/pyproject.toml` test dependency closure,
`ciu/tests/conftest.py` or the pytest configuration location chosen for one
policy source, both pytest argv lists in `ciu/assay.toml`, the timeout-policy
contract in `ciu/tests/tests/test_ciu_documentation_contract.py`, and the R2
docs that state the candidate-budget/test-deadline distinction.

**Acceptance test idea.** A deterministic child that busy-loops or waits on a
never-written event fails the lane because of the per-test deadline, with the
hanging test named; a normal slow contract test below the selected bound
passes. Reapply the seven campaign mutants in a scratch tree and verify each
fails promptly inside its test rather than consuming the full candidate
budget. A three-worker measurement records the slowest legitimate tests and
the remaining margin, and no normal test is killed by the new policy.

**Priority.** Major. The current suite cannot distinguish a hung mutant from a
slow suite, converts true kills into unresolved campaign outcomes, and risks
hidden survivors as worker contention rises.

**Close when.** Both CIU pytest lanes enforce one documented, calibrated
per-test deadline that terminates hangs as named test failures; the seven
7241 timeout candidates are reproduced as ordinary kills; the slowest
legitimate tests pass with recorded margin under the selected R2 worker
ceiling; and a fresh campaign records no non-terminating candidate in the
`budget_exceeded` bucket on a clean final commit.

## CIU-213 — tests must scope process-wide `os.*` syscall fakes to the descriptor or path under test

**Status:** FIXED (filed 2026-11-12; closed 2026-12-18, PKG-18). Pytest 9.2 calls
`os.fstat` during capture and teardown. The run-launch, transport-temporary-file,
workspace-env, and worktree-overlay tests originally replaced shared `os.write`,
`os.fdopen`, or `os.open` with raising or incomplete fakes for every caller. They
now match the synthetic descriptor or overlay path under test and delegate
every other call to the saved real function.

**Disposition (PKG-18, 2026-12-18): FIXED.** Two exact-symbol patches were still
genuine violations, and both are now scoped with delegation:

- `tests/tests/test_ciu_host_enroll.py` `_interrupting_replace(target)` — was
  `monkeypatch.setattr(os, "replace", boom)` with `boom` raising
  `OSError("interrupted")` for every rename in the process. Now it raises only
  when the DESTINATION is the `.ciu.hosts.toml` under test and delegates every
  other src/dst to the saved real `os.replace`.
- `tests/tests/test_ciu_dev.py` `_cwd_fake(nested)` — was
  `lambda: str(nested_cwd)` answering a constant for every caller. Now it
  answers the fixture tree only while a `ciu` module is on the calling stack
  (the resolver under test reaches `Path.cwd()` from a CIU handler) and
  delegates every other caller to the real `os.getcwd`.

Measured inventory after the fix (`grep -rn 'setattr(os, "' ciu/tests/`): three
hits remain, none a violation. `test_ciu_resolve_unprimed_env.py:37` is
`setattr(os, "environ", os.environ.copy())` — a VALUE substitution of the
mapping, not a syscall fake, with no delegation question to answer. The two
fixed sites are the other two. `grep -rnE 'setattr\((builtins|io), "open"'`
returns one hit, `test_ciu_worktree.py:3113`, which already delegates through
a saved `real_open`.

Witnesses (both added RED first, then green on the scoping commit):
`test_ciu_host_enroll.py`
`test_the_replace_guard_delegates_for_an_unrelated_destination` performs an
unrelated `os.replace` through the patched symbol, and `test_ciu_dev.py`
`test_the_cwd_fake_delegates_for_callers_outside_ciu` reads `os.getcwd` from
outside CIU's code and requires the real cwd. The pre-existing short-write /
temporary-file-cleanup oracle and the six parametrized conflicting-root call
sites stay green. Mutation evidence: one hand-mutation removing the delegation
from BOTH guards made exactly those two witnesses fail (`2 failed, 7304 passed`,
lane `ciu-gate` on `8e81fbc49`, temporary commit reverted) — the cleanup oracle
and all six call sites stayed green, which is what makes the witnesses the
owners of the delegation rather than of some unrelated behaviour.

**Contract.** A process-wide `os.*` patch must prove the fd/path is the one
under test. It may affect only that call and must delegate unrelated calls to
the real function. The original short-write, temporary-file cleanup, and
overlay-refusal oracles remain mandatory. `builtins.open` and `io.open`
patches follow the same rule.

**Close when.** No non-delegating exact-symbol test patch remains in CIU,
the registered CIU unit lane passes on a clean final commit, and a deliberate
removal of an unrelated-call fallback is shown to fail the owning focused
test.

## CIU-214 — `ciu down --dir PATH` rejects flags that `ciu down --help` lists (`--yes`, `--phases`, `--i-understand-this-is-protected`)

**Status:** FIXED (2026-11-18, `6776a1a0f` on branch `ciu-20261118_045219-wt-bugs-20261118`; the `--dir` parser accepts `--yes`, `--phases` and `--i-understand-this-is-protected` with the main form's meaning, `stop_stack` takes `phases` and `protected_ack`); severity: minor, automation friction. Found migrating netcup-api-filter onto CIU 7.25 (reproduced on 7.25.1: `ciu down --dir <path> --yes` exits with `ciu down --dir: error: unrecognized arguments: --yes`).

**Cause (read from source).** The `--dir` branch of `ciu down` (`ciu/src/ciu/cli.py`, the `verb == "down"` handler, about lines 2056-2090) builds its own sub-parser that declares only `--dir` and `--profile` and calls `parse_args`. The registry adapter (`cli_registry.py`, about lines 161-162) forwards `--yes` whenever the caller gave it, and `ciu down --help` lists `--yes`, `--phases` and `--i-understand-this-is-protected`, so each of them is rejected on the `--dir` form. `down` never prompts for confirmation (`deploy.py`, `_refuse_if_protected`: `--stop`/`--clean` have never had an `input()` gate), so `--yes` is harmless there; the defect is that the parser and the help disagree, which breaks a non-interactive caller that passes the documented flag.

**Wanted.** The adapter and the `--dir` parser accept the same flags as the help lists (or the help marks which flags apply to which form).

**Close when.** A CLI parse test covers `ciu down --dir <stack>` with every flag the help lists for `down`, and none is rejected as unrecognized.

## CIU-215 — linked-worktree exec runners rendered by CIU 7 lack the git common-dir mount, so every assay lane fails with GIT_FAILED

**Status:** FIXED 2026-11-18 in ciu 7.26.0 (resolution below; filed 2026-11-13; 2026-11-18 analysis: CIU 7 has no exec-runner concept to attach the mount to; the runner is a project stack rendered from the project's own `ciu.compose.yml.j2`, so a backport must first decide how CIU 7 identifies the runner service and where it injects the mount); severity: major for projects that gate from linked worktrees. Found in netcup-api-filter (per-checkout test runners, CIU 7.25.0). Related: the v8 design mounts the git common directory for exec environments of a linked checkout (`ciu/docs/SPEC-V8.md` S16.4, S16.4.9 and S16.12; dstdns D-653 Q7); CIU 7 does not.

**Resolution (2026-11-18): FIXED in ciu 7.26.0.** Design decided in `ciu/docs/DESIGN-NOTE-2026-11-CIU-215-CIU-220.md` (Decision 1); implemented 2026-11-18 (P7), then accepted by the live probe (design note test 10; runbook `ciu/docs/RUNBOOK-CIU-215-LIVE-PROBE.md`; evidence: `artifacts/release-program-20261027/reports/ciu215-probe-REPORT.md` and `ciu215-probe-evidence/`): **Run A (netcup-api-filter, lane `recovery_codes`, `git_common_dir = "ro"`) PASSED** (proof line, `git rev-parse`/`git status` fine, an in-runner `git commit` fails EROFS with rc 128 as designed, the lane reached its verdict with `snapshot_selection = "repository"`, the `rw` sub-check worked). **Run B (dstdns, lane `p128_persister_lineage`) reached a real verdict under `ro`** (`FAIL/UNCOVERED_LINES`, a coverage judgement, no `GIT_FAILED`) once the sibling runner was started as the invoking uid; without that fix the lane ended `ERROR/GIT_FAILED` (`[Errno 1] Operation not permitted: 12`) under `ro` (where the leftover snapshot held a root-owned `.pytest_cache` and a root-owned coverage file), and ended with the identical error under the flat `:rw` baseline and under ciu `rw`, so that failure was not mount-mode related; on this evidence the earlier `dstdns@7a2c7b9c` finding was most likely the same root-uid problem (that September run was not reproduced). The dstdns script fix (`--user` invoker uid:gid on the sibling containers of `scripts/p128-assay-schema.sh` and likely `p129`/`p165`/`p201`) belongs to the dstdns owner, and assay's reporting of a non-git `OSError` as `GIT_FAILED` is tracked in the assay backlog (assay B556). Consequence: the SPEC-V8 S16.4.9/S6.2.4 flat `rw` mount was amended to `ro` by default with an opt-in `rw` (SPEC-V8 S16.4.9 and S6.2.4). The opt-in `[<root>.linked_worktree]` table and the `.ciu/ciu.compose.gitdir.yml` fragment are in `ciu/src/ciu/engine.py`/`worktree.py`/`gitconfig_sanitize.py`; documented in SPEC S16.9a, CONSUMERS 5f.

**Observed.** A per-checkout exec runner mounts only the worktree. A linked worktree's `.git` is a file that points at the main repository's git directory outside the mount, so inside the runner `git` fails and every assay lane (which needs a git context) ends with `GIT_FAILED`. Shared runners that mount the whole repository never showed it. netcup-api-filter works around it by adding the linked worktree's `.git` common-dir mount to its own `tooling/test-runner/ciu.compose.yml.j2`.

**Wanted.** Backport the v8 common-dir mount to CIU 7 for exec runners created for a linked worktree, so the project template does not need to know about it.

**Close when (met 2026-11-18).** A runner created for a linked worktree runs `git rev-parse HEAD` and an assay lane to a verdict without any project-side mount (netcup-api-filter: lane verdict PASS; dstdns: lane verdict reached under `ro`, see the resolution above).

## CIU-216 — `ciu worktree create` renders no `ciu.global.toml` when `DOCKER_HOST` is unset and the Docker socket is at a non-default path

**Status:** PARTIAL (filed 2026-11-13; its run-gate half is filed as **RG-343**
in `run-gate-project/KNOWN_ISSUES_TODO_BACKLOG.md` and is not re-filed here; 2026-11-18 analysis: `ciu worktree create` without `--up` is prepare-only by design and never renders `ciu.global.toml` (CIU-161, `worktree.py` `_docker_network_exists`: "preparing a checkout does not need Docker"; with no Docker socket creation deliberately continues with an INFO instead of failing); only `ciu up` / `render` (`create --up`, `worktree up`) write it. The defect is therefore late and unnamed: the consumer that needs the rendered file (a run-gate exec-mode lane) fails on infrastructure without naming the missing file or the command that produces it; reshaped 2026-11-18 from "create must render it"); severity: minor, unclear late failure. Found in netcup-api-filter on CIU 7.25.0 (a clean environment with `env -i`, socket at a non-default path). Not re-reproduced on 7.25.1.

**Observed.** `ciu worktree create` finished and created the checkout and its identity file, but the worktree had no `ciu.global.toml`, so run-gate lanes for it failed on infrastructure instead of on the code. Setting `DOCKER_HOST` to the socket, or copying a sibling's rendered file, restored it. The command printed no error.

**Wanted.** The consumer that needs the rendered `ciu.global.toml` (a run-gate exec-mode lane reading it) refuses early, naming the missing file, the command that produces it (`ciu render`, or `ciu up`) and, when `DOCKER_HOST` is unset with no default socket, the missing Docker endpoint and `DOCKER_HOST=unix:///path/to/docker.sock`. `ciu worktree create` stays prepare-only; its existing INFO may additionally say that `ciu.global.toml` is rendered later by `ciu render`/`ciu up`.

**Close when.** A lane run in a freshly created worktree that has no `ciu.global.toml` ends with a refusal naming the file and the producing command (not a late infrastructure failure), and a test pins that message under a clean environment (`DOCKER_HOST` unset, socket at a non-default path). Which project (run-gate or ciu) owns the refusal is to be decided when this is carved.

**Disposition (PKG-11, this branch — SPLIT; the ciu half FIXED, unreleased; the run-gate half is NOT in this package).**
The entry's Close-when leaves ownership open; the decision is to SPLIT it. The ciu half is
`worktree._report_docker_endpoint_for_preparation` (`ciu/src/ciu/worktree.py:6476`): the
prepare-only INFO now says `ciu.global.toml` is rendered later by `ciu render` or `ciu up`, and it
keeps naming every socket path it tried plus `DOCKER_HOST`. `create` stays prepare-only (CIU-161)
and adds NO refusal, because a refusal naming the file, the producing command and
`DOCKER_HOST=unix:///path/to/docker.sock` belongs to the consumer that needs the file. An offline
root (S2.8b) gets no endpoint line at all. Oracle:
`tests/tests/test_ciu_216_create_info_names_the_renderer.py` pins the sentence, the socket paths,
`DOCKER_HOST`, the offline negative and that `create` still needs no Docker.
The run-gate half — the early refusal naming the missing file and the producing command — is NOT
in this package: it belongs to `run-gate-project/` (vbpub-core) as a cross-project request the
controller files there, named here rather than silently dropped. CIU-216 therefore does not close
on this branch alone; its Close-when still needs that lane-run refusal, so this entry is PARTIAL.

## CIU-217 — KSM ELF verifier accepts a zero-sized program-header entry declaration

**Status:** FIXED (2026-11-18, `7b9bbd337` on branch `ciu-20261118_045219-wt-bugs-20261118`; `_dt_needed_count` refuses a program-header table with `e_phentsize` below 56 when `e_phnum` is non-zero; the xfail is removed and undersized-entry oracles added); severity: minor, fail-open artifact verification.

**Observed.** A dependency-free ELF64-shaped object with one program header and `e_phentsize = 0` passes `_verify`. `_dt_needed_count` uses the zero entry size for its bounds check, then reads program-header fields at their fixed offsets anyway. The verifier therefore accepts an artifact whose declared program-header table cannot be interpreted as specified. The strict xfail `test_zero_program_header_entry_size_is_refused` records this behavior without weakening the verifier or hiding the issue.

**Wanted.** Refuse an ELF program-header table whose declared entry size is smaller than the ELF64 program-header structure that the parser reads, with the normal `cannot verify` refusal.

**Close when.** A production fix makes the xfail pass, and a malformed-header oracle demonstrates that an undersized `e_phentsize` cannot be accepted as a dependency-free object.

## CIU-218 — opt-in restricted forced-command host enrollment

**Status:** RESOLVED (2026-11-27, fix round 1). Related: CIU-93, fleetd FD-009
and the compute-host campaign design, §3.7.

**Implemented.** `ciu host enroll --forced-command` is opt-in and requires an
explicit absolute normalized `--agent-path` and a `--fleetd-group` accepted by
fleetd; optional `--agent-policy` is explicit when supplied. The supplied
public key is one bare supported type on one line, with strict canonical
base64 and matching embedded key type. The target writes exactly
`restrict,command="<agent> forced-command --group <group> [--policy <path>]"`
with `restrict` mandatory and no option that can re-enable pty, forwarding or
user-rc. CIU installs the fixed
`<absolute agent path> forced-command --group <group>` argv, with `--policy
PATH` only when supplied. CIU builds no wrapper and accepts or parses no SSH
remote command. fleetd's `_parser` in
`fleetd/src/fleetd/agent_entry.py` defines the command-line interface; the host
agent enforces the operation-request grammar.

Step 1 records restricted mode, path, group and optional policy with the
pending key and prints a matching step-2 proof description. Step 2 retains the
pinned host-key check on every remote step. For restricted mode it starts SSH
without a remote command or PTY and sends no stdin bytes. It accepts only empty
stderr and one well-formed `fleet-host-agent/1` length-prefixed JSON error
frame (with a string `agent_version`, non-empty `error.reason` and
`error.exit_code = 3`) plus matching SSH exit 3; empty stdin makes fleetd's
`serve_connection` report the truncated-frame identity-or-transport error
after group resolution. Unknown-group refusal, shell output, any extra or
invalid frame, overflow, no output, timeout or status mismatch refuses before
the inventory row is written. The 20-second/65,540-byte bounds are finite.
This proves pinned login, forced-command execution and group resolution, not
that an agent operation succeeds. Ordinary mode keeps its existing `ciu
version` proof.

Root-owned state at `/var/lib/ciu/enroll-state` records, per target uid/name,
the exact written line hash, decoded key-blob hash and any separator LF CIU
inserted. Rotation and removal act only on an exact record match present once.
An unrecorded marker or restricted command shape is refused with its line;
markers and line structure never establish ownership. The root-owned state
directory/files use `0700`/`0600`. A lost state file must be restored from a
trusted root-owned backup; without one, back up and manually inspect/recover
`authorized_keys`, because CIU intentionally refuses to infer ownership.
Prepared/committed state ordering and pending removal state make both crash
halves recoverable by exact hashes, or refuse ambiguity without deleting a
foreign entry. A shared root-protected lock serializes both enrollment modes
and removal, and restricted replacement verifies file identity and contents
before atomic commit. CIU follows no symlink planted at `.ssh` or
`authorized_keys`; the parent directories of a nonstandard home path are
trusted (SPEC).

The one-blob/one-form rule compares decoded key bytes in both enrollment
orders. Ordinary enrollment retains its previous output, messages, exit
codes and append behavior, including past unparseable lines; its only added
key refusal is a matching blob on a line with the visible restricted marker or
fixed command shape, recorded or not. Add/remove restores original file bytes,
including no-final-newline files. `get.py` is kept equal to the installer
source render.

The host agent's request grammar is tested in
`fleetd/tests/test_agent_protocol.py::test_validate_request_covers_request_shape_argv_candidate_and_dev_errors`
and `fleetd/tests/test_agent_verbs.py::test_agent_dispatch_returns_admission_documents_for_submit_status_and_cancel`;
framing, group resolution and unknown-group refusal are covered by
`fleetd/tests/test_agent_server.py::test_forced_command_uses_framed_stdin_stdout_and_transport_group`
and `test_forced_command_refuses_unknown_transport_group_on_wire`. CIU's
pending-mode/step-2 probe is tested in
`ciu/tests/tests/test_ciu_host_enroll.py::TestStep1::test_forced_mode_persists_probe_inputs_and_prints_matching_step2`,
`TestStep2::test_forced_step2_sends_empty_input_no_command_and_requires_matching_error_frame`,
`test_forced_step2_refuses_nonmatching_agent_probe_without_inventory_row` and
`test_forced_step2_timeout_refuses_without_inventory_row`. Installer ownership,
serialization, decoded-key conflicts and byte preservation are covered by
`ciu/tests/tests/test_getpy_enroll.py::TestFleetdForcedCommand`.
No live host action is part of CIU-218.

## CIU-219 — the packaged ciu skills have no grammar or coverage oracle

**Status:** FIXED and merged (filed 2026-11-15 during the estate-wide skills
refresh); severity: minor (documentation drift, no product behaviour). Fixed by
`tests/tests/test_ciu219_skill_surface.py` (commit `ba03f3a13`): the grammar
oracle (every documented command resolves to a registered verb path and uses
only that path's options) and the coverage oracle (every registered leaf verb is
documented or exempted with a NAMED covering skill), each witnessed failing in
both directions against the packaged skills.

**Observed.** `ciu skills install|check` bind the INSTALLED copy to the packaged
one (`cli_extended.skills`), and that is all that is verified. No test parses the
`ciu ...` lines in `ciu/src/ciu/skills/ciu-cli/SKILL.md` against the registered
grammar, and none asserts that a registered verb appears at all. The 2026-11-15
refresh measured the consequence: the text was written against 7.18-era usage and
never described `ciu run`/`ciu run reap`, `ciu exec`, `ciu resolve`, `--layout`
/`--thin` / `--bootstrap` / `--rollback`, `governance iops-baseline`, the
`ASK_HOST` directive, `[ciu.selection_record]`, or the CIU-193 `down` ownership
filter. The stack skill additionally told an operator to cap a stack with
`[<stack>.governance].cpus` alone, which is parsed but NOT emitted unless
`enabled = true`.

**Wanted.** A test in `ciu/tests` that (1) parses every `ciu ...` command in both
packaged SKILLs against `cli_registry.build_cli()` with the same helper style
CMRU uses, and (2) asserts every registered leaf verb appears at least once in
`ciu-cli` or in a declared exemption list naming `ciu-stack` (worktree verbs).
Both directions matter: one catches a removed flag, the other catches a new verb
nobody documented.

**Close when.** Mutating a documented flag and deleting a documented verb each
turn the test red, the refreshed 7.25.1 text passes unchanged, and
`ciu skills check` still reports the installed copies current.

**Disposition (PKG-10, this branch — FIXED, unreleased, 2026-12-18).**
`tests/tests/test_ciu219_skill_surface.py` + SPEC S10.9. It reads CODE SPANS ONLY
(fenced blocks and inline backticks) from both packaged SKILL.md files, resolves
each `ciu ...` command against `cli_registry.build_cli()` (delegates included, so
`ciu env print` / `ciu worktree create` are judged by their own group's grammar),
and refuses any option that verb path does not accept. Coverage requires each
registered LEAF verb in `ciu-cli` or in a DECLARED `EXEMPTIONS` entry naming the
skill that covers it — and asserts that skill really documents it, so an entry
cannot hide drift. Non-vacuity comes first: file identity (the skills are read
from beside the module that REGISTERED the grammar, with `src` pinned ahead of any
installed wheel — measured: the cockpit's installed ciu 7.29.1 wheel shadowed
`src` and the first run "failed" on text that was not in the file), a per-skill
command COUNT, and a named verb each. Close-when evidence, all three directions
measured: mutating `--healthcheck` to `--healthchecks` in ciu-cli turns the
options arm red ONLY; deleting the `ciu provenance` example turns the coverage
arm red (`ciu provenance: in no skill, not exempted`); registering an
undocumented, unexempted verb turns the same arm red
(`ciu shadowprobe: in no skill, not exempted`). The negative arms were also shown
to DEPEND on the implementation: an out-of-repo plugin neutering the flag
decision (`flag_is_accepted -> True`) makes the mutated-flag run green again, and
one neutering the reader (`documented_commands -> []`) reds on the COUNT first.
The refreshed text passes unchanged after the two human-shaped corrections the
parser found and could not fix: `ciu health` (retired in 7.20, now
`ciu status --gate`) is no longer presented as a command, and `ciu skills
list`/`ciu skills uninstall` (registered, in neither skill) are now documented in
ciu-cli's environment block. R2 is a later campaign.

## CIU-220 — subprocess output loops wait for pipe EOF and can hang after the child has exited

**Status:** FIXED IN THIS BRANCH (P-core-10) (filed 2026-11-17, from cmru KI-178); severity: high for unattended runs.

**Design:** `ciu/docs/DESIGN-NOTE-2026-11-CIU-215-CIU-220.md` Decision 2. Amended 2026-11-24: the helper's home is decided. It is `cli_extended.procio` (cli-extended 0.8.0): `procutil.run_cmd` goes through `procio.run_capture`, and the `engine.py` streaming loop goes through `procio.run_streaming`. Process-killing tests carry `@pytest.mark.requires_contained_cgroup` (test-policy TP-13), with the plugin loaded from source. Implemented by P-core-10 (T2) on this branch.

**Observed.** `ciu/src/ciu/engine.py:1600-1605` starts a command with `stdout=PIPE, stderr=STDOUT` and iterates `proc.stdout` to EOF. EOF arrives only when every holder of the write end has closed it, so a grandchild that outlives the command (a credential helper, a daemonised helper, a restarted daemon's client) keeps `ciu` blocked after the command itself has exited. The shape was reproduced in cmru and `build-push.py` on 2026-11-17 (an 11-minute silent hang); it has not been reproduced in ciu, which is why this is filed as an audit item.

**Wanted.** Reuse the bounded post-exit drain, process-group start and optional no-progress watchdog from cmru KI-178 for every `ciu` subprocess reader (`engine.py` and the other `Popen(stdout=PIPE)` and `subprocess.run(capture_output=True)` sites that have no timeout), with a WARN naming the pids still holding the pipe.

**Close when.** A test whose command exits while a background `sleep` holds stdout returns the command's exit code within the drain period, and a grep-based guard test lists the remaining unbounded readers as explicit, justified exceptions only.

**Resolution (2026-11-24, P-core-10 branch).** `procutil.run_cmd(capture=True)`
uses `run_capture` with the shared two-second drain and timeout reaping.
Compose-up uses `run_streaming`, keeps the child's exit code, drains for at
most two seconds, emits one PID-naming `[WARN]`, replaces malformed bytes and
applies the exported 1800-second no-progress watchdog. This closes CIU-220 for
those two converted boundaries. The behavioral oracles start real children;
the guard lists all 40 remaining direct subprocess calls, separating the 27
calls without a timeout keyword from 13 explicitly bounded calls. CIU-233 owns
the 17 deferred captured `subprocess.run` sites. The renderer/process suite
supplies the close-when holder and guard evidence.

## CIU-221 — `ciu up --dir` applies no profile `topology_overrides` to the per-stack render

**Status:** FIXED and merged (filed 2026-11-18; fix `4c4df0cd6` in
`tests/tests/test_ciu_221_dir_topology_overrides.py`, SPEC S7.4 updated);
severity: Medium. Split from CIU-208 and CIU-205: CIU-205 deliberately derived only the S3.12 selection facts for `ciu up --dir`, and the CIU-208 fix covers profile-mode `ciu up` only. CIU-208 is fixed on main (fix commit `8d8dd2ed3`, merged as `66db19734`), unreleased.

**Observed.** `engine.single_stack_ciu_context` (`ciu/src/ciu/engine.py`, CIU-205) resolves the checkout's default selection and returns only the `ciu` facts (`selected_profiles`, `deployed_stacks`); its docstring says the profile's env/topology overrides and compose profiles are not applied. `ciu up --dir PATH` therefore renders the stack from the global chain on disk, so a template reading `topology.services.<name>.<key>` receives the disk-chain value even when the checkout's selected profile overrides it. Profile-mode `ciu up` carries the accumulated override into `engine.main_execution` after the CIU-208 fix (new `topology_overrides` parameter, deep-merged over the rendered chain's `topology`), but the `--dir` path passes none, so the two paths now disagree for the same selection. The limit is currently documented, not refused: `ciu/docs/SPEC.md` S3.12 item 1 says `--dir` "still applies no profile `env_overrides`, `compose_profiles` or `topology_overrides`" (the parenthetical there now points to S7.4 for the profile-mode behaviour).

**Wanted.** The `--dir` path carries the resolved profile's `topology_overrides` into the per-stack render exactly like profile mode: the same accumulated override, deep-merged over the topology of the chain that stack renders, so keys the profile does not override keep that chain's value. Whether `--dir` should also apply `env_overrides` and `compose_profiles` is a separate decision and is not part of this entry; SPEC S3.12 item 1 and S7.4 are updated to state whichever contract results.

**Close when.** A test with the CIU-208 fixture (`ciu/tests/tests/test_ciu_208_profile_topology_overrides.py`) driven through `ciu up --dir` renders the profile-overridden value, and a controlled-wrong implementation that passes no override on the `--dir` path renders the disk-chain value and fails the oracle; a nested-global-chain layer stays effective; and SPEC S3.12 no longer says `--dir` applies no `topology_overrides`.

**Disposition (PKG-11, this branch — FIXED, unreleased).**
`engine.single_stack_selection` (`ciu/src/ciu/engine.py:3685`) now returns the S3.12 facts AND the
resolved profile's ACCUMULATED `topology_overrides`; `single_stack_ciu_context` (:3718) stays the
facts-only wrapper, and the engine call site (:2925) passes the override into the per-stack
render, deep-merged OVER the topology that stack's own global chain rendered — so a key the
profile does not override keeps the chain's value, including a committed chain LAYER between the
repo root and the stack. An explicit `topology_overrides` argument still wins. SPEC S3.12 item 1
and S7.4 now state the contract instead of the "applies no `topology_overrides`" limit.
Oracle: `tests/tests/test_ciu_221_dir_topology_overrides.py` drives the CIU-208 fixture through
`ciu up --dir`: the render shows the profile-overridden value, the no-profile control shows the
disk-chain value, and a nested layer stays effective. The `env_overrides` / `compose_profiles`
half is DELIBERATELY still open and is stated as open in SPEC S3.12 item 1 and S7.4; the entry
declares it a separate decision.

## CIU-222 — `ciu up` in a standalone, non-git instance directory aborts at the S16.3 git requirement

**Status: FIXED — `116c37155` on `origin/main`** ("S16 identity is root-independent — ownership
lookup, merged labels, **non-git roots**, absent-cap policy"; its body names CIU-222 explicitly, and
a positively non-git root skips the family allocation lock). **This line said OPEN until 2026-12-23**
— the fix shipped and the entry was never closed. (Filed 2026-11-18 by the controller's cockpit
provisioning check on ciu 7.25.1; severity: Minor — a documented path failed.)

**Observed.** The mdt-cockpit image ships a standalone CIU instance at `/srv/pwmcp-instance` (not a mount, not a git repository), and its README says `cd /srv/pwmcp-instance && ciu up` starts the PWMCP browser service. Run there: `ciu env generate` writes `ciu.env` and `ciu.instance.generated.toml` and then ends with `[ERROR] [S16.3] git rev-parse --git-common-dir failed in /srv/pwmcp-instance: not a git repository`; `ciu up --dry-run --yes` passes `ciu check` (render, shape, secrets and compose-render) and then fails at step 3/17 with the same S16.3 error, after writing `ciu.global.toml` and `ciu.toml` into the directory. After a bare `git init -b main` (plus a `safe.directory` setting, because the directory owner differs from the invoking user) the failure moves to `[S16] could not determine whether /srv/pwmcp-instance is a managed checkout ...: git rev-parse HEAD failed (128): ambiguous argument 'HEAD'`, i.e. a repository without a commit is refused as well. The provisioning agent then measured the complete list ciu 7.25.1 demands of a standalone instance directory: (1) a git repository (S16.3 `git rev-parse --git-common-dir`), (2) a `HEAD` commit (S16 `git rev-parse HEAD`), (3) the `.ciu` directory ignored (added to `.git/info/exclude`; SPEC S1.7 refuses an un-ignored `.ciu`), and (4) a `safe.directory` setting because the image directory is owned by a different uid than the invoking user ("dubious ownership"). With those four in place `ciu up --yes` returned 0 and the service came up healthy; without any one of them it fails with the errors above. Details: the same report (the update section and its closing paragraph).

**Cause (to confirm).** The S16 family code resolves the checkout through the shared worktree library: `discover_git_root` runs `git rev-parse --git-common-dir` (`libraries/worktree/src/worktree/core.py` near line 534) and `discover_git_context` runs `git rev-parse HEAD` (same file, near line 544); ciu wraps the failures as the S16.3 error (`ciu/src/ciu/worktree.py` near line 10137) and as the managed-checkout determination error (same file, near line 5578), and treats both as fatal (line numbers as of ciu 7.26.0). SPEC-V8 S2.6.1 already gives a plain (non-git) checkout a state root, so a non-git root is a supported shape for the render and state verbs; the S16 worktree-family step has no non-git branch.

**Wanted.** Either (a) a non-git CIU root skips the worktree-family steps that need a git common directory (no family lock, no budget slot, no managed-checkout record), with a spec sentence and a test, so `ciu up` in a standalone instance directory works without git, or (b) a clear error that names the cause and the full measured workaround (`git init`, one commit, `.ciu` in `.git/info/exclude`, `safe.directory`) and the cockpit docs say so; (a) is preferred because the shipped docs promise it. Which of the two is a design decision for the ciu owner; the entry does not pick one.

**Close when.** A test runs the `up` path (dry-run through the S16 steps) in a temporary non-git directory with a minimal stack and succeeds under (a) or fails with the named message under (b), a controlled-wrong implementation that keeps the raw `git rev-parse` failure fails that oracle, the SPEC says which behaviour holds, and the mdt-cockpit README sentence about `/srv/pwmcp-instance` matches it.

**Disposition (PKG-6, this branch — FIXED, unreleased; option (a) MEASURED POSSIBLE, so (b) is not used).**
The measured failure chain was `bootstrap_env_init` → `ensure_workspace_network` →
`verify_managed_record` → `worktree.verify_own_runtime_network` → `_allocation_lock`
→ `_git_common_dir` → `[S16.3]`. That SITE now skips the lock when the filesystem
POSITIVELY shows no Git family (`worktree._git_family_absent`) and the
managed-checkout record lookup answers "no record"; a repository WITH no commit
is tolerated by `worktree.repository_without_commit`, so a bare `git init` no
longer moves the failure to `HEAD`. An INDETERMINATE Git context (broken
`gitdir`, dubious ownership) still refuses, which is the property the
"absence for emptiness" rule requires. `.ciu/` ignore handling is unchanged
and is still enforced inside a repository (S1.7). The cockpit image's
`/srv/pwmcp-instance` therefore needs no `git init`, no commit and no
`safe.directory` workaround; SPEC S2.8e/S16.3 now state that shape. Witness:
`TestTheNonGitRoot` plus the live run recorded in the PKG-6 report.

## CIU-223 — CIU-215 tests leave git maintenance children behind

**Status:** FIXED (2026-11-18, `132f7bebb` and follow-up `d4c4d5f09` on branch
`ciu-20261118_181352-p13-test-git-maintenance`; tests only); severity: major
for CIU R2 baselines because assay treats any process left under its pytest
subreaper as `EXEC_FAILED` / `leaked-process-tree`.

**Observed.** A per-file scan in a clean clone found only the four CIU-215
tests leak: `test_ciu_215_gitdir_mount.py` (28), `test_ciu_215_review2.py`
(28), `test_ciu_215_review_fixes.py` (21), and `test_ciu_215_wiring.py` (8).
They run real `git init`, `git add`, `git commit`, and `git worktree add`
commands in temporary repositories. Git's `gc --auto` or
`maintenance run --auto` can detach a child; under assay's pytest subreaper
that child survives the test command and becomes a zombie under the judged
leader.

**Fix.** The shared `hermetic_git` fixture now exports
`GIT_CONFIG_COUNT=2`, `GIT_CONFIG_KEY_0=gc.auto`,
`GIT_CONFIG_VALUE_0=0`, `GIT_CONFIG_KEY_1=maintenance.auto`, and
`GIT_CONFIG_VALUE_1=false`, disabling both automatic paths for every git
process those four files start. An autouse conftest fixture records the
pytest process's direct children before each test and fails the test after
its body if a new child remains, naming the pid, state, command name, and
command line. It never signals or reaps anything. A CIU-215 meta-test starts
one stdin-controlled child, proves the guard names it, and waits for that
child so the guard itself leaves nothing behind. The first full-gate run
showed that existing tests install process-wide `pathlib.Path` fakes; the
guard now uses only `os.listdir`/built-in file reads, and the meta-test makes
`Path.iterdir`, `Path.read_text`, and `Path.read_bytes` fail while proving the
report still works.

**Evidence.** The baseline leak counts are the 28/28/21/8 scan above. The fix
commits passed all four files together under a child-subreaper wrapper:
105 passed, `LEAKCHECK rc=0 leaked=0`. The package owner retains the
tester-unified registered-lane evidence.

## CIU-224 — ciu's `SeverityStream` is a private copy of the shared severity renderer

**Status:** FIXED IN THIS BRANCH (P-core-10) (filed 2026-11-24); severity: Minor.

**Observed.** `ciu/src/ciu/output.py:25-111` carries its own `SeverityStream`, a copy of the severity line renderer that cli-extended now ships as a shared engine (cli-extended 0.8.0, CLI-EXT-35/38). The copy also carries the KI-184 defect fixed in the shared engine.

**Wanted.** `ciu/src/ciu/output.py` becomes a thin adapter over the shared renderer, with the same text prefixes. The estate rule (CLI-EXT-40) applies: touched call sites use the renderer. ciu's floor rises to `cli-extended>=0.8.0`. ciu vendors the wheel, so `vendor/` and the installer wheel list are updated together.

**Close when.** A multi-line severity test proves that each continuation line keeps its severity prefix through the shared renderer, and a controlled-wrong adapter (the old copy) fails it. Implementation: P-core-10 (T2), together with CIU-220.

**Resolution (2026-11-24, P-core-10 branch).** `SeverityStream` is now a thin
adapter over `cli_extended.line_stream.LineStreamRenderer`; CIU adds only its
timestamp and final colour policy around the renderer's own severity
decoration. The cli-extended floor is 0.8.0. Multi-line prefix, colour,
`NO_COLOR`, `TERM=dumb`, timestamp and hostile-escape oracles are in
`tests/tests/test_ciu_220_224_procio_renderer.py`.

## CIU-225 — ciu's release gate still runs `cmru tester-gate`

**Status:** PARTIAL (filed 2026-11-24); severity: Minor. **Fixed half:** `ciu/cmru.toml`'s
`[steps.run-tests]` coverage command is `run-gate ciu-gate --base origin/main`, the
lane this repository declares, instead of `cmru tester-gate` + `run-ciu-tests.py`.
**Open half, named and pinned:** the isolated `enroll` lane still runs through
`cmru tester-gate` (needs a run-gate DinD sidecar or a host-mode lane, the P-core-11
design note's decision), so a ciu release does NOT yet run entirely without that
retired verb.

**Observed.** `ciu/cmru.toml` runs the release gate through `cmru tester-gate`. cmru is retiring that verb (cmru KI-191): deprecated in the next cmru minor, removed in the next major with KI-182, and frozen until then.

**Wanted.** `ciu/cmru.toml` runs `run-gate ciu-gate` plus the chosen `enroll` lane. The `enroll` and `ciu-run-os-integration` lanes need an isolated Docker daemon without cmru: a run-gate DinD-sidecar environment, or a host-mode lane on a remote worker with its own daemon. That is decided in the P-core-11 design note.

**Close when.** A ciu release runs without `cmru tester-gate`, and the enroll lane passes on its chosen host. Implementation: P-core-11 (T2).

**Disposition (PKG-10, this branch — PARTIAL, unreleased, 2026-12-18).**
The COVERAGE half is closed: `ciu/cmru.toml` `[steps.run-tests]` command 0 is now
`["run-gate", "ciu-gate", "--base", "origin/main"]`, the lane `run-gate.toml` declares at
`[lanes.ciu-gate]` (environment `tester-unified`, assay lane `ciu-gate`, R0+R1+R3
at the global `--cov-fail-under=100`). Measurement behind it, taken from the
INSTALLED tools rather than from config: `run-gate --list` (run-gate 25.10.0) lists
`ciu-gate` as a lane it provides in `tester-unified`, and `cmru --help`
(cmru 8.2.1) still lists `tester-gate`, so nothing declares a name that cannot
run. run-gate starts the lane's declared environment itself, so the step no longer
needs a cmru wrapper, and `scripts/check_run_gate_wheel.py` left THAT command with
it (it compared the wheel installed inside tester-unified against the checkout, and
that wheel no longer executes anything here; the enroll command keeps it). The lane
refuses a dirty tree; a release worktree is clean.
The comparison BASE is PKG-10 residue, measured live on 2026-12-18: the lane DELEGATES
its base (`run-gate` will not derive one), and CMRU's isolated release candidate is a
durable branch with NO upstream, so `cmru release ciu` failed its `run-tests` step with
`lane 'ciu-gate' verdict NOT_RUN; reason no-base`, exit 3. The step therefore also names
`--base origin/main` — a REF, not a SHA: the candidate's own fetch leaves `origin/main` at
the commit the candidate was cut from, while a recorded SHA goes stale at the next
candidate. The pinned argv test (`tests/tests/test_ciu_host_enroll.py`) and SPEC S18.9
carry the same claim.
The ENROLL half stays OPEN and is NAMED IN THE CONFIG, not dropped: command 1 still
runs `cmru tester-gate --enable-docker`, because the `enroll` lane needs an isolated
Docker daemon and choosing between a run-gate DinD sidecar and a host-mode lane on
a remote worker is the P-core-11 design note's decision. No daemon was improvised.
The gate's verdict on this branch is the controller's, not the package's.

## CIU-226 — An override can replace a hook list the defaults require

**Status:** FIXED IN THIS BRANCH (PKG-9, 2026-12-18) (filed 2026-11-24, from vbpub-edge, routed by the main controller); severity: Medium.

**Observed.** CIU reads hook declarations from the merged config (`src/ciu/engine.py:2773-2774`, `src/ciu/deploy.py:3710-3718`). A site override that sets `[<root>.hooks] pre_secrets = []` and `pre_compose = []` therefore drops a stack's required validator hook from `ciu check` and `ciu up`, and nothing reports it. The stack cannot defend itself, because the check runs inside the hook the override removes. Found by the tls-edge P-edge-02 round-2 review (finding A). tls-edge documents the limit in `docs/INSTALL.md` §4.

**Wanted.** A defaults-side `required_hooks` list, or a lock marker on a hook entry, that an override cannot remove. `ciu check` refuses an override that drops one.

**Close when.** A test whose override empties a required hook list is refused by `ciu check` with a message naming the hook, while an override that appends a hook still works.

**Fix (done, PKG-9).** The defaults declare `[<root>.required_hooks].<point>` — hook NAMES per point, read from the SAME merged root table the deploy path reads its hook lists from (`engine._hooks_for`, `hooks_runner.run_hooks`), so check and runtime cannot disagree. The drop is a static finding in a new `hooks-required` stage (`deploy.CHECK_STAGES`, inserted between `registry` and `hooks-load`), so it blocks `ciu check` and every `ciu up` through S13.4c's existing preflight; the stage runs before any hook module is imported, so an override cannot suppress a `hooks-load` finding of its own. The table's SHAPE is validated at engine Step 5 (`config_model.validate_required_hooks`, behind the `[S9.1a]` tag) beside CIU-215's table, while a malformed declaration lands on the `shape` stage once and the required stage reads defensively rather than inventing a second finding. Names rather than a lock marker on the hook entry are what keeps APPEND working: an appending override restates the shipped entry (S3.3 replaces lists), and the restated entry satisfies the requirement.

**Evidence (three-direction oracle, `tests/tests/test_ciu226_required_hooks.py`).** Each direction runs the shipped loader (`config_model.render_stack`) and asserts the real `ciu check` exit code and message, never the code: (1) an emptying override is refused with a finding naming `hooks/validate.py`, the point `pre_secrets`, the stack, and the `[S9.1a]` tag, and it is the ONLY failed stage; (2) an appending override exits 0 with an empty `hooks-required` finding list; (3) the SAME emptying override over defaults that declare no `required_hooks` exits 0 — that arm is what proves a DECLARED rule rather than a blanket one, so a blanket refusal of empty hook lists (which would break every existing stack) cannot pass this oracle. Shape witnesses cover a non-table value, a non-list value, an unknown point, a non-string member, an empty member, a duplicate name within one point, the one-collective-ValueError pass, absence, `{}`, and the valid case; the engine Step-5 wiring has its own witness in `tests/tests/test_ciu226_step5_wiring.py`. `tests/tests/test_ciu_provisioning.py::test_check_stage7_is_between_configfile_and_hooks_load` pins `registry → hooks-required → hooks-load`.

## CIU-227 — `ciu up` creates hostdirs before the S6.5 precondition check refuses

**Status:** FIXED IN THIS BRANCH (P-core-11) (filed 2026-11-24, from vbpub-edge, tls-edge/vss acceptance on r1002, ciu 7.26.0); severity: Medium.

**Observed.** `ciu up --dry-run` on `voice-screen-share/jitsi-server` created `vol-prosody-config`, owned by the invoking user (runner). It did so BEFORE the S6.5 root-helper precondition refused (`CGROUP_PARENT_DEV_INTERACTIVE` unset). The next run then fails with `[S6.3] Existing hostdir has incompatible ownership/permissions` until the dir is removed by hand. A `--dry-run` should not create hostdirs at all (compare CIU-162, side effects of dry-run).

**Wanted.** Check every precondition before creating any hostdir, or create a hostdir only when the uid-1000 chown can follow. `--dry-run` creates none.

**Close when.** A test with a failing S6.5 precondition leaves no hostdir behind (also under `--dry-run`), and the next run after the precondition is fixed succeeds without manual cleanup.

**Amendment (2026-11-24, a second specimen from vbpub-edge, tls-edge 3.2.0 acceptance on r1002, ciu 7.26.0, user-scope instance, non-root).** `ciu up --dry-run` on tls-edge 3.2.0 creates the hostdir `ciu-stack/vol-traefik-acme` (owner 0:0, mode 0700) through the S6.5 root helper. These are volume-store instances, where the hostdir path is empty. The close test also covers a dry-run creating no hostdir through the S6.5 helper.

**Fix (done, P-core-11).** `engine.create_hostdirs` gained two pieces and lost
one order: (1) `_hostdir_needs_privileged_ownership(uid, gid)` DERIVES whether
this run needs the S6.5 helper at all — false for root, false when the target is
the process's own uid and a gid it is in (direct `os.chown` then succeeds),
true otherwise — so the precondition is not applied to runs that never escalate;
(2) every newly-created directory resolves `_root_helper_cgroup_parent()`
BEFORE `path.mkdir`, so a refusal leaves the filesystem untouched (the
incompatible-ownership refusal found after the fact is gone); (3) a new
`plan_only` mode — selected by `main_execution` for `dry_run and not
_prepare_only` — resolves, validates and reports only: it prints `Would create:
<path> (<uid>:<gid>, <mode>)` plus `S6.5 root helper REQUIRED/not needed`, still
raises the S6.6 seed and S6.3 incompatible refusals, and still rewrites each
value to its absolute physical path (S6.2) so a dry-run render keeps producing
`{{ svc.hostdir.<purpose> }}` paths. `_prepare_only` (CIU-141) deliberately keeps
creating: it is a render for a REAL start. Evidence:
`tests/tests/test_ciu_227_230_hostdir_preconditions.py` (refuse-fix-rerun with no
manual cleanup; dry-run against a missing and a satisfiable precondition; the
local-ownership case needing no parent; plan-mode refusals; the Step-8 wiring).
Three pinned expectations changed with the fix, all named here:
`test_ciu_engine_luna_medium59.py::test_missing_seed_directory_fails_closed_with_typed_error`
now asserts the S6.6 seed refusal leaves NO directory (the seed is resolved before
`mkdir`); `test_spec_contracts
.py::TestHostdirPhysicalRewrite::test_logs_hostdir_is_absolute_physical_path` now
asserts the rendered path and the ABSENT directory (that run is a dry run), and
`test_ciu_engine_deeper6.py::
test_hostdir_permission_fallback_targets_physical_path` sets the S6.5
precondition its foreign ownership now requires before the first directory exists.

**Known limits and follow-ups (Opus review r1, 2026-11-24; not blocking).**
- **L1.** A failure AFTER `mkdir` that is not a precondition (the helper's
  `docker run` when the daemon is unreachable or `alpine` is not pullable, or
  `copytree`) still leaves a runner-owned directory the next run refuses with
  S6.3. Follow-up: on any exception between `mkdir` and the end of
  `_apply_ownership`, remove a directory this call created (`rmdir`).
- **L2.** CIU-231's refusal also fires for an explicit `--phases`/`--profile`
  that selects nothing when run from inside a stack dir, and the `--dir .`
  hint does not fit that case; any directory with a `docker-compose.yml` counts
  as a stack directory. Optional follow-up: refuse only when no
  `--phases`/`--profile` was given.
- **L3.** A non-root process with an effective CAP_CHOWN, or on a filesystem
  that ignores chown, used to need no helper and is now refused when
  `CGROUP_PARENT_DEV_INTERACTIVE` is unset. By design (known limit); no
  machinery added. The same prediction gap has a residue direction (Opus r2 L1):
  root without CAP_CHOWN, a root-squash NFS mount or rootless root is predicted
  to need no helper, so `mkdir` runs, `os.chown` fails, and the helper is then
  refused; that leaves a runner-owned directory which S6.3 refuses on the next
  run. Same limit, same follow-up as L1 (remove a directory this call created).
- **L5 (Opus r2 L3).** The CIU-231 remedy names `ciu up --dir .`; if the
  operator's invocation also carried `--root-folder`, adding `--dir .` hits
  CIU-228 (`[no-ciu-root]`). Optional follow-up: print the absolute
  `--dir <cwd>` in the message instead.
- **L4.** `tls-edge/docs/INSTALL.md:418` and
  `voice-screen-share/jitsi-server/README.md:42` still describe the CIU-227
  workaround; for the edge controller after the ciu release that carries this
  fix.
- NITs (r1): `and not _prepare_only` in the Step-8 `plan_only` expression is
  redundant (`prepare_stack` never passes `dry_run`); the `.slice` assertion
  proves nothing on two of the three refusal messages; the S6.3 test reads the
  run's uid/gid; a dry run does not catch two declarations of the same path;
  the helper precondition is checked twice per helper use (repeated warning);
  the remedy's example slice name is the estate's own and will be copied.
  Source: `~/core-runs/ciu227-review-r1.md`.

## CIU-228 — a relative `--dir` with `--root-folder` fails with `[no-ciu-root]`

**Status:** FIXED and merged (filed 2026-11-24, from vbpub-edge; fix `b08a8e06d`
plus SPEC S1.1c, whose rule the CIU-254 package completed); severity: Minor.

**Observed.** `ciu up --dir voice-screen-share/fluxer-server --root-folder <checkout>` fails with `[no-ciu-root]`; the root and `--dir` appear to be joined twice. `--dir` alone, from the checkout root, works. SPEC S1.1 says an explicit `--root-folder` wins and that the walk starts at "cwd or --dir". It does not define how a RELATIVE `--dir` resolves when `--root-folder` is given (relative to the cwd, or to the root).

**Wanted.** Define it in SPEC S1.1 (recommended: relative to the cwd, like every path argument), resolve `--dir` once, and test the combination.

**Close when.** Tests cover a relative `--dir` with and without `--root-folder`, from the root and from a subdirectory, and the SPEC states the rule.

**Resolution (2026-12-18, the CIU-254 package).** The rule is now stated: S1.1c says a
RELATIVE `--dir` resolves against the INVOCATION's cwd, ONCE, like every other path argument,
and `--root-folder` is a root selector, never a base for the stack path. `engine._invocation_path`
(`type=` of `-d/--dir` on the `up` parser and the `secrets` subparser) is that one resolution
site, so `main_execution`'s `os.chdir()` can no longer make a later reader measure the same
relative spelling against a second cwd. The entry's "joined twice" reading is WITHDRAWN by
measurement: no join of `--dir` and `--root-folder` exists in `ciu/src/ciu`, and the recorded
refusal was a `--root-folder` naming a directory that carries no `ciu.global.defaults.toml.j2`.
Evidence: `tests/tests/test_ciu_228_relative_dir.py` (parse-time resolution — red on the old
parser; `--dir apps/one` from the root; `../apps/one` from a subdirectory, the SAME stack; and
from a subdirectory with `--root-folder`, where `apps/one` must name `<sub>/apps/one` and never
`<root>/apps/one`), plus the updated `test_ciu_cli_parser.py::test_relative_directory`.

## CIU-229 — `ciu worktree rm` defects seen during the 2026-11-24 worktree cleanup

**Status: FIXED — `ec1d123a3` (PKG-2, 2026-12-16) on `origin/main`**; see the Resolution section
below. **This line said OPEN until 2026-12-23** — the fix shipped and the entry was never closed.
(Filed 2026-11-24, T1/T2 controller observations; severity: Minor.)

**Observed.**
1. The first `ciu worktree rm` fails with "ignored state changed since the initial inventory". A retry succeeds.
2. `ciu worktree rm` refuses sibling roots that have no generated identity.
3. `ciu worktree rm --dry-run` reports a branch as "kept-unmerged" although it is an ancestor of `origin/main`. It seems to compare with a stale local `main`. Seen 2026-11-24 on `cmru-20261124_071354-preflight-design`.

**Wanted.** (1) The inventory comparison ignores changes made by ciu's own earlier steps in the same `rm`, or the error names the changed path. (2) A sibling root without a generated identity is removable, with a stated rule. (3) The merged check uses the configured upstream (`origin/main`) or says which ref it compared against.

**Close when.** One test per item reproduces the observed behaviour and passes after the fix.

**Amendment (2026-11-24, a second specimen for item 2, from vbpub-rollback via the main controller).** `ciu worktree rm --delete-branch --dry-run` on a worktree created with plain `git worktree add` (no `ciu.worktree-instance.json`) refuses with `[S16]` once for EACH nested CIU project folder whose `ciu.instance.generated.toml` carries no generated instance identity. Example: `cgprofile/ciu.instance.generated.toml carries no generated instance identity`; it fired for 12 folders. Specimen: `.worktrees/debian-rollback-20261124_103250-install-convergence-r2` at `39223d23b`, since removed with `git worktree remove` + `git branch -d`. Wanted for this case: `rm` either handles a git-created worktree (no record, so nothing of ciu's to clean beyond the git removal) or refuses ONCE with a clear "not ciu-managed: use `git worktree remove`" message. Close test: a record-less linked worktree with N identity-less nested roots gives one refusal (or a clean removal), not N.

**Resolution (PKG-2, 2026-12-16).** All three items are fixed in
`ciu/src/ciu/worktree.py`: (1) `_ignored_state_changes` (formerly
`_ignored_state_changed`) excuses the interpreter caches CIU's OWN child
`ciu clean` writes into the checkout it cleans (`__pycache__`, `.pytest_cache`,
`.mypy_cache`, `.ruff_cache` — regenerable, CIU-owned, can hold no user data)
and reports every other change BY PATH in the refusal, so a retry is no longer
the only diagnosis; (2) `_record_less_identityless_refusal` refuses a checkout
with no instance and no shared record ONCE — naming the count, the roots and
`git worktree remove` — before any per-root clean preflight runs (the dry run
and the real removal share the helper), while every root whose identity is
provable still takes the ordinary path; (3) `_mergedness_refs` compares the base
branch's configured upstream (then `origin/<base>`) as well as the local ref,
every candidate is compared (the refs that contain the tip are reported), and
the reason names the refs checked. Evidence:
`tests/tests/test_ciu_229_rm_defects.py`
(`test_rm_ignores_its_own_child_run_interpreter_cache`,
`test_rm_names_the_ignored_path_that_changed_under_it`,
`test_a_record_less_worktree_refuses_once_with_a_supported_remedy`,
`test_dry_run_judges_mergedness_against_the_upstream_not_stale_main`).
Consciously not changed: the sibling-root preflight of a MANAGED instance still
checks one root at a time (its per-root detail is the point there), and
`--force` still does not override a record-less refusal, because that refusal
says CIU cannot prove what to clean rather than that a clean failed.

## CIU-230 — the S6.5 root helper has no default cgroup parent, and its refusal gives no remedy

**Status:** FIXED IN THIS BRANCH (P-core-11) — the REMEDY, not a fallback (filed 2026-11-24, from vbpub-edge, tls-edge 3.2.0 + voice-screen-share acceptance on r1002, ciu 7.26.0); severity: Medium.

**Observed.** On a native host, a non-root `ciu up` that needs the S6.5 root helper (any uid-0 or uid-1000 hostdir) refuses unless `CGROUP_PARENT_DEV_INTERACTIVE` is exported. `engine.py:454-470` `_root_helper_cgroup_parent` requires a `.slice` unit name, and nothing derives it from the host or the config. The refusal ("CGROUP_PARENT_DEV_INTERACTIVE is required for the S6.5 root helper") names the variable but no remedy. Seen on tls-edge (`vol-traefik-acme`) and voice-screen-share/jitsi-server (`vol-prosody-*`); every consumer README has to document it.

**Wanted.** A documented default or fallback: for example the stack's `[governance]`/`cgroup_parent`, or the caller's own slice when it is a loaded `.slice`. At minimum, a refusal that names the variable, the expected value shape, and how to find a loaded slice (`systemctl list-units --type=slice`). Plus a SPEC S6.5 sentence.

**Close when.** A test without the variable either resolves the documented fallback or refuses with the remedy text, and a controlled-wrong message without the remedy fails it.

**Resolution (P-core-11).** The SECOND route was taken: every refusal now carries
the remedy, and no fallback slice is derived or invented. `_ROOT_HELPER_SLICE_REMEDY`
(one constant, appended to all three refusals) names the variable, the expected
value shape (a LOADED `.slice` unit name, with an example) and the finder
(`systemctl list-units --type=slice`), and says to export the variable. Why no
fallback: `[<root>.governance].cgroup_parent` is the tier a stack's CONTAINERS are
governed into (S15), not the interactive cockpit tier the one-shot helper belongs
in, and no host fact names that tier — a guess would place the helper outside the
governed slice silently, which is the shadowing/silent-invention default the
estate forbids. The intermediate fix moved the precondition evaluation itself
before the first hostdir (CIU-227), so this remedy is what an operator sees
INSTEAD of a half-applied run. Evidence:
`tests/tests/test_ciu_227_230_hostdir_preconditions.py::
test_ciu_230_every_refusal_names_the_variable_shape_and_remedy` (all three texts,
plus an inline controlled-wrong message that fails the same three assertions).

## CIU-231 — `ciu up` with no `--dir` inside a stack dir of a multi-stack root is a silent rc-0 no-op

**Status:** FIXED IN THIS BRANCH (P-core-11) for (a); (b) remains open (filed 2026-11-24, from vbpub-edge via the main controller, r1002 bring-up, ciu from the tls-edge v3.2.0 instance); severity: Medium.

**Observed.**
- (a) `ciu up`, run from inside `voice-screen-share/jitsi-server` (also `fluxer-server`) in a vbpub checkout, used to print `No phases/stacks selected to deploy` and exit 0. `deploy._implicit_stack_remedy` and `deploy.action_deploy` now refuse that empty selection with rc 2 and the `ciu up --dir .` remedy. Plain `ciu up` deploys there only where the root's own profile chain selects a stack; CIU-251 now REFUSES the own-root shape (standalone root, stack AT the root, no phases/profiles) instead of no-opping.
- (b) On 7.26.0 and 7.28.0, `ciu down --dir <repo-relative stack dir> --yes` from the checkout root without `--root-folder` exits 2 with `[no-ciu-root]` because `deploy.resolve_repo_root` starts `workspace.resolve_ciu_root` at `Path.cwd()`, which searches for `ciu.global.defaults.toml.j2`; the checkout root has no such marker. This refusal occurs before CIU reads the `--dir` selector. CIU-228 owns the undefined rule for a relative `--dir` given together with `--root-folder`; its report records `[no-ciu-root]` and says the two paths *appear* to be joined twice, which is not verified (no join of the two is visible in `ciu/src/ciu`, and `workspace_env.resolve_env_root` gives the same refusal whenever the named root has no `ciu.global.defaults.toml.j2`). From a stack dir, `ciu down --dir . --yes` still refuses with `[S18]` once required environment values are available: `deploy.stop_stack` resolves `.` against the CIU root, producing `relative_stack == '.'`, not an empty string. `deploy.resolve_identities` passes that selector to `deploy._resolve_identity_stack_paths`, which finds no match because selection entries name stack sub-directories. `eval "$(ciu env print)"` does not change selector resolution. The usable form observed was `eval "$(ciu env print)"; ciu down --yes` in the stack dir.

Evidence (a): `.controller-state/edge/reports/r1002-drain-20261124.md` (Bring-up section). Evidence (b): `/workspaces/vbpub/.controller-state/edge/reports/P-edge-11b-400-report.md`, sections 3, 7 and 12 (V1).

**Wanted.** (a) Keep refusing with rc 2 and the `ciu up --dir .` remedy when an invocation inside a stack directory selects no stack; do not widen the active profile selection implicitly. (b) Make `down --dir <stack>` from the checkout root resolve the CIU root associated with that named stack, and make `down --dir .` identify the invocation stack from inside that stack directory, or refuse with a valid working form.

**Close when.** The test for `deploy.action_deploy` keeps the empty-selection refusal and `ciu up --dir .` remedy; `down --dir <stack>` from the checkout root resolves the intended CIU root and stack; and `down --dir .` from the stack dir names that stack or refuses with a valid working form.

**Resolution (a) (P-core-11).** The refusal was chosen over implicit selection:
`build_selection` reads the PROFILE, so a stack the active profile does not name
is not "the current stack" for this root, and selecting it silently would deploy
something the profile deliberately excluded. `deploy._implicit_stack_remedy`
returns the remedy only when the invocation directory is INSIDE this root, is
not the root itself, and carries a stack marker (`ciu.defaults.toml.j2` or the
shipped `docker-compose.yml`); `deploy.action_deploy` then prints
`[S10.3] nothing to deploy: <dir> is a stack directory of this root … run
`ciu up --dir .`` and returns 2. The three rc-0 cases that were correct stay
rc 0: the root's own profile selecting nothing, an invocation outside this root,
and a directory that is not a stack (a shipped stack dir counts as a stack).
Evidence: `tests/tests/test_ciu_231_implicit_stack_selection.py` (the refusal,
the shipped-stack form, and each unchanged rc-0 case). (b) remains open; its
root-discovery and selected-stack behavior are separate from CIU-228's
rule for a relative `--dir` given together with `--root-folder`.

## CIU-232 — procio replaced the foreground one-shot's termination handlers

**Status:** FIXED IN THIS BRANCH (P-core-10 fix round 1) (filed 2026-11-24, from the P-core-10 r1 review); severity: Minor.

**Observed.** CIU-141's foreground one-shot installs recording SIGTERM/SIGHUP handlers in `oneshot.py` around lines 1202-1295 and forwards the first signal to the container. P-core-10 made every captured `procutil.run_cmd` enter `procio._SignalScope`, which replaces any non-`SIG_IGN` SIGTERM/SIGHUP handler, even a caller's Python callable; a signal during the one-shot's docker inspect/kill calls raised `SystemExit(143/129)` and force-removed the container without the grace period.

**Measured repro.** The controller ran `/tmp/sigprobe.py <ciu-root> <cli-extended-src>`: a recording SIGTERM handler plus `run_cmd(["sh", "-c", "kill -TERM $PPID; sleep 0.3; echo ok"])` called the handler and returned rc 0 on origin/main; on the P-core-10 head the handler was skipped and `run_cmd` raised `SystemExit(143)`. Root cause in `cli-extended.procio._SignalScope` is controller-filed as CLI-EXT-51 (leave any non-default SIGTERM/SIGHUP handler alone); that upstream item owns the permanent correction.

**Resolution.** In `procutil.run_cmd`'s capture branch, when the call is on the main thread and either termination signal has a Python-callable handler, CIU runs `procio.run_capture` in a joined helper thread. procio installs its signal scope only on the main thread, so CIU's handler remains active; timeout enforcement and process-group reaping stay inside procio. The behavioral tests use a real child that signals its parent for SIGTERM and SIGHUP, and the timeout/group-reap oracle runs in both branches. The workaround is removed when CLI-EXT-51 lands; `oneshot.py` is untouched.

**Close when.** CLI-EXT-51 is released, CIU removes the helper-thread branch and keeps the SIGTERM/SIGHUP real-child tests green.

## CIU-233 — deferred captured subprocess readers still lack a bounded drain

**Status:** **FIXED-gating** (2026-12-18, `13f4a996d`, `dee2a38ab`, `c435e1297`, branch `ciu-pkg16-captured-child-20261218`; filed 2026-11-24 from the P-core-10 review). Severity was Minor.

**Observed.** P-core-10 converted `procutil.run_cmd(capture=True)` and Compose-up, but deferred the direct `subprocess.run(capture_output=True)` sites: the workspace-environment Docker probes, `docker run`, and Git reads in `cli.py::_bake`, `diagnose.py`, `host_enroll.py`, `workspace.py`, `worktree.py`, and `workspace_env.py`. A descendant that keeps stdout or stderr open can still block those captures after the command exits.

**The ticket's "17" was stale; the real owned count was 19.** The authoritative inventory is not a grep but the CIU-220 guard (`tests/tests/test_ciu_220_224_procio_renderer.py`, `test_every_remaining_direct_subprocess_call_is_an_explicit_exception`, asserting set EQUALITY in both directions): `_UNBOUNDED_EXCEPTIONS` held 30 entries, of which exactly 19 said "bounded-drain migration is owned by CIU-233" and 11 legitimately have no pipe to drain (inherited terminal stdio, or the long-lived `procutil.popen` primitive). The 11 were never in this item's scope and were not migrated.

**Resolution, per site.** All 19 migrated to `procutil.run_cmd` with a real bound, preserving caller-visible output, timeout and error precedence:
- `diagnose.py::_run` (30 s) — a query that does not answer is a FAILED `CompletedProcess` naming the bound, so `_inspect`'s existing `RuntimeError` (and `ciu diagnose`'s exit 2) says why.
- `workspace.py::discover_committed_roots`, `_tracked_blob` (30 s, one `_git_read` helper) — a failed history read names the bound in the existing `CiuWorkspaceError`.
- `workspace.py::_validate_committed_marker` (30 s, `run_cmd(binary=True)`) — **kept on the byte-preserving path on purpose**: it refuses a NUL byte and non-UTF-8 content, and text mode's replacement decoding would silently convert that hard refusal into acceptance. This is also the only witness of `run_cmd`'s `binary` branch, which a sibling change had added uncovered.
- `host_enroll.py::_run` (30 s) — raises its own `EnrollError` on expiry rather than inventing a success-shaped result: its callers already have that refusal channel, and a fabricated exit code would mis-prescribe a remedy.
- `worktree.py::_git` (60 s, user checkouts) and `_run_cleanup_child`'s JSON arm (600 s, it may wrap a whole `ciu clean`) — a FAILED `CompletedProcess` naming the bound, which those callers already consume as data.
- `cli.py::_bake`'s `docker buildx bake --print` preview (60 s) — a FAILED `CompletedProcess`, so the existing `returncode != 0` path prints the bound and exits 1.
- `workspace_env.py`'s eleven probes through one module-local `_docker_query` (30 s; 300 s for `_check_tls_access`'s `docker run alpine`, which may have to pull the image).
`run_cmd`'s upstream signature was NOT edited (`libraries/cli-extended` is out of scope for this package).

**The guard is the acceptance instrument.** No entry in `_UNBOUNDED_EXCEPTIONS` names "bounded-drain migration is owned by CIU-233" any more, and the remaining 11 each state a non-pipe reason (inherited terminal stdio, or the `popen` primitive). The guard test itself was not weakened, skipped or xfailed.

**Stale floor statements, both fixed here.** `ciu/assay.toml` said `cli-extended>=0.5.0` in its comment block and `ciu/docs/RUNBOOK-CIU-215-LIVE-PROBE.md` said the same in its interpreter note; both now say `>=0.8.0`, agreeing with `ciu/pyproject.toml:24`.

**Close when.** No unbounded captured reader remains, or every remaining exception names a non-pipe or bounded reason, and the stale floor statements agree with `pyproject.toml`. — All three conditions hold.

## CIU-234 — the helper-thread branch of `run_cmd` leaves its child running on a main-thread interrupt

**Status:** **FIXED (DELETED)** 2026-12-22 (L2) at `bcaca136c` (machinery and the branch deleted) and `8b07fe515` (the four contract arms rewritten to witness the main-thread capture). Its interim workaround shipped at `ce6899847` (fix + witness) and `1ac6412e1` (review fix: record the group while it runs) on 2026-12-18 (PKG-16); severity was Minor, latent. The next three paragraphs are that workaround's own history: the machinery they describe NO LONGER EXISTS, and their `procutil.py` line numbers date from the interim fix.

**Observed.** When a caller has a Python SIGTERM/SIGHUP handler installed, `procutil.run_cmd` ran `procio.run_capture` in a joined helper thread (`ciu/src/ciu/procutil.py:55-62` as it stood on 2026-12-18; that code is DELETED, CIU-232). If a `KeyboardInterrupt` or `SystemExit` is raised in the main thread while it waits in `worker.join()` (`procutil.py:61` then), the exception leaves `run_cmd` and the helper thread plus its child keep running. With the default `timeout=None` nothing reaps them, so ciu hangs at exit until the docker command ends. The code before CIU-232 killed the child in that case.

**Reproduced, so not latent (2026-12-18).** On installed ciu 7.31.1 the premise that would make this moot is FALSE: cli-extended 0.8.0 is installed and `_SignalScope.__enter__` still skips only `SIG_IGN`, so a caller's own handler is replaced and the helper-thread branch is live. A Python SIGTERM handler that RAISES, a child `sh -c 'printf $$ > pidfile; sleep 300'`, and a main-thread interrupt ~1.2 s in measured `RAISED Interrupt SIG15`, `CHILD_STILL_ALIVE 602396`, `CHILD_GROUP_ALIVE 602396`.

**The ticket's literal "wanted" was not implementable, and the reason is recorded.** `procio.run_capture` returns only a `CaptureResult` — never the `Popen` — and offers no spawn callback, so the main thread cannot hand the child to `procio.reap_process_group`, and delivering the exception into `run_capture`'s own `except BaseException` arm would need an upstream signature change in `libraries/cli-extended` (out of scope). What shipped is the achievable contract: the main thread records each child's process group while the worker runs — read from `/proc/self/task/<tid>/children`, whose entry appears at fork, before `Popen` returns — and on a `BaseException` from the join SIGTERMs every recorded group, waits procio's own term grace, SIGKILLs only groups that still hold a member, joins the worker, and re-raises. A second interruption during the reap kills the group outright before propagating. The witness has four arms (`reap_the_group` x `leader_exits`), two of them controlled-wrong (with the reap disabled the child group is still alive after the interrupt propagated, which is this item's exact symptom), and its oracle polls a pidfd rather than `os.killpg(pid, 0)`, because a killed grandchild remains a group MEMBER as a zombie.

**Deleted 2026-12-22 (L2), and this is what closed the item.** Both gates now carry cli-extended **0.8.1**, and 0.8.1's `_SignalScope.__enter__` (`libraries/cli-extended/src/cli_extended/procio.py:275-290`) begins `if threading.current_thread() is threading.main_thread():`, taking over only a DEFAULT disposition (`unowned = signal.default_int_handler if signum == signal.SIGINT else signal.SIG_DFL`). Two facts follow, and together they are the whole argument: (a) the helper thread never got a scope AT ALL, which is why 0.8.1 alone fixed nothing for that path; (b) on the MAIN thread a caller's own raising SIGTERM handler SURVIVES (CLI-EXT-51), so `run_capture`'s own `except BaseException` arm (`procio.py:794-797`) reaps the child group before the exception propagates. Verified on v1001 and r1002 by running the gate image (cli-extended 0.8.1, run-gate 25.10.1, image `sha256:7d917943…`, built 2026-12-18), and `ciu/pyproject.toml:28` floors `cli-extended>=0.8.1`.

What `bcaca136c` removed, each checked for another reader before deletion: `_caller_has_python_signal_handler` and its `_CALLER_SIGNALS` tuple; `_thread_child_pids` (the `/proc/self/task/<tid>/children` read) and its two call sites in the join loop and the reap; `_join_recording_the_child_group`; `_terminate_the_interrupted_capture_group`, plus `_group_is_alive` and `_signal_group`, which only it called; `_run_capture_without_replacing_callers_signals`; `_INTERRUPTED_CAPTURE_POLL_SECONDS` and `_INTERRUPTED_CAPTURE_GRACE_SECONDS`; and the `os`, `signal`, `threading` and `time` imports that only that machinery read. `run_cmd`'s capture branch is now one plain `procio.run_capture` call on the main thread, with the reason written beside it so the workaround is not re-invented from a stale rationale. The module docstring states the main-thread requirement, and SPEC S8.1b states the removal and the release that licensed it.

**Residual DIES with the reap.** The old limit — "nothing is discovered if a child both forked AND fully exited within one 10 ms poll of the join loop" — was a property of CIU's `/proc` POLL. There is no poll, no recording and no recorded group any more, so the limit is gone rather than inherited: procio reaps the `Popen` it itself supervises, which it holds from spawn and cannot miss.

**Witnesses after the deletion (`8b07fe515`), one per arm of the contract.** 1: `test_a_callers_raising_sigterm_handler_survives_and_the_child_dies`, both `leader_exits` shapes — the caller's raising handler runs (the received-signal list is the proof) and the leader plus the backgroundised grandchild holding both pipes are gone without a forced kill. 2: `test_a_sigterm_to_ciu_during_a_capture_ends_ciu_like_a_step` — a REAL ciu process exits 143, not 0, and its child group is gone. 3: `test_a_keyboard_interrupt_mid_capture_leaves_no_child`, both shapes, SIGINT pinned to its DEFAULT disposition — CIU-234's exact symptom. 4: `test_a_no_handler_capture_still_reaps_on_the_default_disposition` — the common case keeps procio's disposition and still reaps; the plain no-handler happy path is witnessed by the text/binary contract tests. Plus `test_run_cmd_captures_on_the_main_thread`, which records the calling thread from INSIDE the call and is the property the deletion rests on.

**RED controls: designed, and measured only for the pre-deletion workaround — say so plainly.** The workaround's own witness DID measure its controlled-wrong arms (`reap_the_group=False` → `CHILD_STILL_ALIVE`, the same pidfd oracle used now). The deletion's per-arm RED controls were NOT executed in this package: the controller stopped further gate runs after the green `ciu-gate` PASS on `8b07fe515` (steer 2026-12-22T15:12Z and T15:39Z), and tests are never executed outside a registered lane. They are recorded as the two hand-mutations that turn each arm red, so the next lane can measure them: **M1** — restore the helper-thread dispatch and its reap; `test_run_cmd_captures_on_the_main_thread` fails because the recorded thread is a worker (and arms 1-4 stay GREEN, which is itself the finding: the workaround produced the same observable contract by a different means, so arm greenness never distinguished them). **M2** — same dispatch with the reap removed; arms 1, 2 and 3 fail (`_assert_the_group_died_without_force` has to force-kill the survivor, arm 2's returncode is `-15` because the default SIGNAL action replaces `SystemExit(143)`). Arm 4's plain no-handler clause can NEVER be made red by any mutation of this package — a plain capture returns its output whatever thread runs it — and its SIGTERM clause reds as the pytest process dying under the default action, not as a clean assertion.

**Close when: MET.** CLI-EXT-51 is released (cli-extended 0.8.1, the gate image on both hosts), the helper-thread branch is DELETED with its `/proc` reap, and the SIGTERM/SIGHUP and KeyboardInterrupt real-child arms are green on the main-thread path (`ciu-gate` PASS at `8b07fe515`). CIU-232's own close condition ("CLI-EXT-51 is released, CIU removes the helper-thread branch and keeps the SIGTERM/SIGHUP real-child tests green") is met by the same deletion.

## CIU-235 — the CIU R2 lane's per-candidate budget is shorter than the full suite, so a survivor cannot be reported

**Status:** FIXED IN THIS BRANCH (P-core-11 r2fix, 2026-11-25). Source: remote
run `rgw-ciu-20261125T202211-v1001` (lane `ciu`, head `1acc46a42`, base
`ciu-v7.27.0`).

**Problem.** `budget_per_candidate` bounds ONE candidate's whole suite run, and
a mutant that no test kills runs all of it. At `5m` (300 s) against a ~416 s
measured suite, every such candidate was cut at 302 s and classified
`budget_exceeded` — twice, because the retry repeats the same work. The run's
19 candidates therefore ended 16 killed, **0 survived, 3 not judged**, and
`BUDGET_EXCEEDED` (exit 4) as the lane outcome. An adverse bucket is a
measurement failure, not a verdict about the tests: the lane could not report a
survivor at all, which is the one thing an R2 campaign exists to do. Killed
mutants were never at risk (104-129 s under `--maxfail=1`).

**Evidence.** Run `rgw-ciu-20261125T202211-v1001` (artifacts `.assay/`):
`progress-ciu.jsonl`'s first record declares `budget_per_candidate_s: 300.0`; the
baseline `command_started`/`command_finished` pair measures the full suite at
~416 s; three `candidate_retry` records with `final_bucket: budget_exceeded` sit
~301 s apart; the `end` record reports `{"budget_exceeded": 3, "killed": 16,
"survived": 0}`. The three are `ciu/src/ciu/engine.py` line 921
(`helper_needed = False` → `True`) and the two dry-run `flush=True` lines at 999
and 1073 (line numbers as of that head).

**Fix.** `ciu/assay.toml` declares `budget_per_candidate = "auto"` (CIU-235;
review r1 H1 and the controller's 2026-11-26 ruling). The bound is DERIVED from
this run's own measurement rather than guessed: assay takes the lane command's
measured baseline wall time once the baseline passes and before any candidate
is submitted (`assay/src/assay/mutation.py:2636-2641` calls
`baseline_wall_seconds` (`:2121-2134`) and `auto_budget_per_candidate_seconds`
(`:2136-2153`), the formula `max(3 x baseline, baseline + 60 s)`), so it scales
with the host the lane runs on. At the measured 416 s that is ~1249 s (~21
min): above the whole suite there, and above it by construction on a loaded
host. The verdict's `judgment.r2.budget_per_candidate_derived_s` carries the
value THIS invocation derived; a candidate resumed or carried over keeps the
bound from the run that judged it, and the store records that run's resource
digest (`mutation_store.py:4264-4274`, `:3743-3753`) (B088).

Why the bound cannot be `"none"` (the shape this branch carried first):
liveness ends an **idle** stall only. `hung` needs an idle window with a flat CPU
(`assay/src/assay/liveness.py:2073`, `:2080`) and a complete, pressure-free
resource trace (`:2020-2025`, `:1975-1979`); growing CPU is what PREVENTS `hung`,
and stdout/stderr growth also counts as progress (`:2029-2033`). So a candidate
that keeps working — spinning on CPU, printing without end, or blocked under a
busy child — is never `hung`. With `"none"` nothing bounded it: assay's own 8h
lane deadline (`assay/src/assay/runner.py:307-350`; `ciu/assay.toml` declares
`budget = "8h"`) ended the whole lane, leaving that candidate as an unclassified
attempt retried on resume (`mutation.py:3838-3850`) and then a
`budget_exceeded` placeholder that claims `ProcessTreeEvidence.not_started()`
(`mutation.py:4871-4878`) — no candidate classification at all, for up to eight
hours of a 3-worker gate slot (the run-gate wrapper's 485m is only the outer,
five minutes behind it).

`liveness = true` therefore stays, and does exactly what it can certify: an idle
stall becomes `hung` (`liveness.py:2086-2095` → `runner.py:1840-1843`
`ReasonCode.CANDIDATE_HUNG` → `termination.py:53`, `:80-83` →
`mutation.py:5696-5706`), its own bucket, outside `mutation_pct`. A candidate
that keeps working is ended by the per-candidate bound and reported
`budget_exceeded` while more than that bound remains in the lane. If no more
than the bound remains, the lane deadline can instead leave the attempt
unclassified and end the lane `BUDGET_EXCEEDED`/`LANE_TIMEOUT`; see
[SPEC S18.2](docs/SPEC.md#s18--implementation-gate-assay-backed).
**That bound is a wall clock, and it is the interim**:
assay's CPU-seconds-without-progress bound is design P4
(`docs/design/no-time-budgets/DESIGN.md` S7.1), which replaces it when it ships.

The cgroup observer is needed for the **candidate resource-limit evidence**
every native R2 candidate is judged against (`mutation.py:3504-3505` calls
`_read_candidate_resource_counters` (`:1704-1721`), and
`mutation_store.py:4608` passes `observation_required=True`), not by liveness,
which reads its own procfs sources (`/proc/<pid>/cgroup`, `mountinfo`, PSI,
`cpu.stat`: `assay/src/assay/liveness_resources.py:124-164`).

SPEC S18.2 states the change and the mechanism. The three candidates were
replayed by hand against new behavioural tests in
`ciu/tests/tests/test_ciu_235_dryrun_flush_and_helper_need.py`: the helper
verdict (`helper_needed`) is read from a `plan_only` dry run whose target
ownership the process can apply itself (the `REQUIRED` case stays pinned by
`test_ciu_227_230_hostdir_preconditions.py`), and each dry-run line is asserted
FLUSHED as emitted through a recording stdout that separates written from
flushed text. Each mutation was applied alone and failed that test; the source
tree is unchanged.

**Assay-side findings (M2, M3 — recorded here, not fixed here, and moot for
this lane now that it no longer uses the `"none"` spelling).** M2: nothing
refuses or even WARNs when `budget_per_candidate = "none"` and this run's
liveness cannot arm or enforce itself. The only refusal,
`_refuse_unbounded_without_unit_bounds` (`assay/src/assay/config.py:2621`), runs
only when the lane's top-level `budget` is `"unbounded"` (`:1942-1943`; the
`"none"` arm is `:2733-2745`), and an inert or incomplete resource trace simply
never certifies `hung` (`liveness.py:1969-1982`, `:2080`), with nothing on the
verdict saying so (`judgment.r2.liveness` carries only
`active`/`reason`/`plugin`/`cpu_window_s`/`idle_floor_s`,
`assay/src/assay/verdict.py:3955-3960`). `"none"` plus an unusable liveness
source was therefore a silently unbounded lane. M3: `None` also silently
disabled the retry guard — `if budget_per_candidate_seconds is not None and
remaining < budget_per_candidate_seconds: break` (`assay/src/assay/mutation.py:4814-4819`)
— so a `crashed`/`hung` candidate was retried even with the lane budget nearly
gone.

**Close when.** A fresh R2 campaign on a released head with a slow-suite
candidate records no `budget_exceeded` candidate that a test would have
survived, and **no candidate was ended as `hung` or `STALLED` while it was
working**; the last-candidate lane window (M2) and resumed campaigns' per-run
bound (L2) are documented with the store evidence. Not a per-test deadline —
that remains CIU-212.

## CIU-236 — restricted-mode enrollment lacks a real-sshd acceptance test

**Status:** OPEN (filed 2026-11-28). Related: CIU-218, CIU-93.

**Observed.** `TestEnrollAgainstRealSystem` exercises the ordinary enrollment
path against a real sshd, but does not install a restricted forced-command key
and prove the empty-stdin fleetd frame through sshd. CIU-218's restricted-mode
coverage currently uses fake transports and temporary authorized-keys files.

**Wanted.** Add an isolated real-sshd acceptance case for the restricted key:
verify `restrict,command=...` blocks shell, pty and forwarding requests, and
that step 2 accepts the expected framed identity-or-transport error for the
configured fleetd group. Keep the existing fake-transport and temporary-file
tests as deterministic contract coverage.

**Close when.** The registered `enroll` lane runs the restricted-mode test
against its isolated sshd fixture and proves both denial of general-purpose
SSH capabilities and the restricted step-2 probe contract.

## CIU-237 — CIU cannot serialize target-side authorized_keys writers

**Status:** FIXED IN THIS BRANCH (PKG-5, 2026-12-16). Related: CIU-218, CIU-236.

**Disposition.** The CIU-218 wave had already landed most of the wanted prose
(`2b58ab9ef`, `28eb88f52`): SPEC S14.7 and CONSUMERS both said the lock
"serializes CIU writers only", described the final-check-to-replacement race and
named the root-owned `/run/lock` requirement. What remained was the one
unqualified promise in `CHANGES.md` ("the installer serializes updates") and the
missing witnesses. PKG-5 rewrites that claim as "serializes CIU's own writes
only", names the race's possible **lost update** explicitly in SPEC and
CONSUMERS, and adds both witnesses:
`tests/tests/test_ciu_host_enroll.py::TestRenderedInstaller::test_ciu237_documents_the_ciu_writer_boundary_and_drops_the_over_promise`
is the grep that would fail if the over-promise came back, and
`tests/tests/test_getpy_enroll.py::TestFleetdForcedCommand::test_the_shared_lock_is_held_across_the_key_file_replacement`
proves the lock is still HELD when the atomic replacement runs (a second open
file description of the lock file is refused by `flock` inside the writer, on
both the install and the removal path). The race itself is deliberately not
asserted as a test: it is not deterministically reproducible, so the evidence is
that the boundary is DOCUMENTED and the lock is HELD. Excluding every
target-side writer still needs its own ownership/coordination design, as this
entry says.

**Observed.** `/run/lock/ciu-enroll-authorized-keys.lock` serializes CIU's own
ordinary/restricted enrollment and removal operations. The target account owns
`.ssh` and can write `authorized_keys` without taking that lock. CIU checks the
file identity and bytes immediately before restricted atomic replacement, but
an outside write between that final check and `os.replace` can be lost. CIU
does not promise exclusion against or preservation of uncoordinated writers.

**Wanted.** Keep CIU-writer serialization and the last-moment identity/content
check, and state this concurrency boundary in SPEC, CONSUMERS and CHANGES. A
stronger protocol that excludes all target-side writers would require a
separate ownership or coordination design.

**Close when.** The docs state that CIU serializes CIU writers only, describe
the final-check-to-replace race and its possible lost update, name the
root-owned `/run/lock` host requirement, and avoid promising that no concurrent
change can be lost.

## CIU-238 — retry after a crashed first restricted add skips the unrecorded-line refusal

**Status:** FIXED IN THIS BRANCH (PKG-5, 2026-12-16). Related: CIU-218. Severity:
Medium.

**Disposition.** `installer/enroll.py::_recover_enroll_state` now runs the
unrecorded-marker and unrecorded-SHAPE scans BEFORE clearing a `prepared` record
that has neither its old side nor its new line in the file, using the hashes CIU
already recorded for this user's other names
(`_recorded_restricted_line_hashes_for_user`) — the same order the
`pending-remove` branch already used. A refusal therefore leaves the file
byte-unchanged and the prepared record intact. `ciu/get.py` is re-rendered from
the fragment (never hand-edited). Witnesses in
`tests/tests/test_getpy_enroll.py::TestFleetdForcedCommand`:
`test_first_add_crash_then_orphan_line_is_refused_on_retry[marker|shape]` crashes
the first add before the atomic replacement, lets the outside writer add its own
line, and asserts the retry refusal names the line and changes no byte;
`test_first_add_crash_retry_allows_a_line_recorded_for_another_name` pins the
converse, so the new scan cannot turn the existing permission into a refusal.

**Observed.** A first restricted add saves `prepared` state and crashes before
replacing `authorized_keys`. An outside writer then adds an unrelated
unrecorded CIU marker or fixed restricted-command line. On retry,
`installer/enroll.py` clears the state (no old record, no new lines) and returns
before either unrecorded-line refusal; the install path then checks only
same-blob collisions and appends a managed line beside the unrecorded one. No
foreign line is deleted, but the refusal SPEC promises is skipped. Found by
source trace in the CIU-218 closure review; no test reproduces it yet.

**Wanted.** Run the unrecorded-marker and unrecorded-shape scans before clearing
this prepared state, allowing hashes recorded for other users and names.

**Close when.** A deterministic first-add crash-before-replace test with an
unrelated orphan marker line, and one with an orphan shape line, show a refusal
that names the line and leaves the file unchanged.

## CIU-239 — `ciu worktree create` fails with `DOCKER_GID not found` where the Docker socket is hidden

**Status:** FIXED IN THIS BRANCH (PKG-7, 2026-12-17), together with CIU-160 as this entry requires. Filed 2026-11-28. Chosen arm: `create` COMPLETES without a gid (CIU-161's shipped decision: preparation must not require the socket), and the ORDER defect is fixed in the parent — `_report_docker_endpoint_for_preparation` derives the endpoint and prints the INFO (paths tried + both escapes) BEFORE any Git side effect, so a refusal at that call site leaves no directory, branch or record (witnesses: `test_ciu_pkg7_docker_endpoint.py::TestWorktreeCreate`). Refusing instead would reverse CIU-161 for every CI runner and plain host whose lanes never start a container. Offline arm (the measured second context) verified unchanged: CIU-248's `[ciu] offline = true` lane already covers it.

**Observed** (hostobs pi controller pilot, reported by the main controller).
In the cockpit, from a pi bash tool call,
`ciu worktree create --prefix hostobs --feature m3b6` failed at env generation
with `DOCKER_GID not found`. `ciu worktree ensure` run with `DOCKER_GID=994`
completed the worktree.

**Cause (source read).** The pi bash sandbox hides the Docker sockets
(`scripts/controller/pi-pidns-bash-worker.sh`), and
`workspace_env.py` raises `DockerGidUnavailableError` when no candidate socket
exists and there is no `docker` group. The error text says `ciu worktree create`
prepares a root that does not use Docker without a gid; not checked here why
that did not apply to this root.

**Wanted.** `create` either completes without a gid where Docker is unreachable,
or refuses before creating anything and names the remedy. CIU-160 plans to
remove the `DOCKER_GID` input, which removes the workaround above, so settle
both together.

**Close when.** A test with no candidate socket and no `docker` group shows the
chosen behaviour for `create`.

**Second context, measured 2026-12-16 (wp-aio controller) — SAME defect, wider
surface, and the remedy text is wrong for it.** An **offline** render lane
(`run-gate` `suite` in `tester-unified`) runs `ciu env generate && ciu check &&
ciu up --dry-run && pytest` and dies at the FIRST step:
`[ERROR] DOCKER_GID not found: no Docker socket exists at
/var/run/docker-host.sock, /var/run/docker.sock and there is no \`docker\` group`
(gate `rgw-20261216T081010-p3683555-suite-v1001` at sha `1a9e47ed2`, lane FAIL).
The root cause is identical (`workspace_env.py:550-566` `_detect_docker_gid()`),
but the trigger is `ciu env generate`, not `ciu worktree create`, on a root whose
whole purpose is to *render offline and never start a container*.

This entry can therefore stay Minor-as-a-crash but the underlying question is
broader: **is a machine-identity artifact (`ciu.env`) allowed to REQUIRE a Docker
socket?** A root that "does not use Docker" (the remedy text's own words) cannot
satisfy `env generate` at all, so an offline consumer can never create its
identity with the documented command. Two viable escapes, both measured:
- `DOCKER_GID=v` in the lane environment — works, but hard-codes a host-specific
  gid into a tracked `run-gate.toml` (the value differs per host; v1001 vs the
  cockpit). Not acceptable as the shipped answer for a consumer project.
- a lane that only needs RENDERING can `ciu env print`/render from a fixture instead.
Also note the dependency inversion: `.gitignore:216` ignores `ciu.env`, so the artifact
is explicitly not tracked, yet `ciu check` REFUSES a fresh own-root without it
(`deploy.py` S3.1c: "Read-only bootstrap will not invent workspace facts"). So the
first-check experience of any new ciu root is: you must generate a gitignored artifact,
and generation needs Docker even when the stack never uses it.
Settle together with CIU-160.

## CIU-240 — `ciu worktree rm` refuses an instance created from inside a linked worktree that is gone

**Status:** FIXED IN THIS BRANCH (PKG-2, `ciu-pkg2-worktree-eol-20261216`) (filed 2026-11-29). Related: CIU-151. Severity: Minor.

**Observed** (reported by the assay controller 2026-11-29, ciu 7.28.0).
`ciu worktree rm b571 --dry-run` failed with "shared worktree record does not
match the exact checkout path, Git family, or branch". The instance's record
`.git/.workspace-instances/g4l4h4.json` has `source_git_root`
`/workspaces/vbpub/.worktrees/assay-20261129_142736-b597`, a linked worktree
that no longer exists, and `worktree_path`
`/workspaces/vbpub/.worktrees/assay-20261129_161050-b571`.

**Cause (source read, not reproduced).** `ciu/src/ciu/worktree.py` (the
`shared_record.source_git_root != family_root` condition, near line 8500)
compares the recorded source root with the toplevel of the INVOKING checkout:
`family_root` comes from `shared.discover_git_context(repo_root)` (near line
8471), and `libraries/worktree/src/worktree/core.py:539`
`discover_git_context` returns `discover_git_root`'s `top`, which is
`git rev-parse --show-toplevel` run in `canonical_path(path)` (or its parent when
that is not a directory; `discover_git_root`, near line 530).
**Inference:** the comparison is with the invoking checkout, so `rm` from any
other checkout is refused even while the creating checkout exists; once that
checkout is removed, only a checkout created again at the same path could match.
The removal retry and recovery paths compare the recorded source root too
(`ciu/src/ciu/worktree.py:7767`, `:7800`, `:8036` and `:8079`), so a fix must
cover them.

**Wanted.** `rm` verifies identity by checkout path, Git common directory and
branch, and accepts a recorded source root that is a removed linked worktree of
the same repository, or refuses naming a supported remedy. Never by hand-editing
the record.

**Close when.** A temporary Git fixture creates an instance from inside a linked
worktree, removes that worktree, and `rm` shows the chosen behaviour.

**Amended 2026-12-09 (assay controller).** *Prevalence and the exact field.*
The mismatch is `source_git_root` ONLY: `worktree_path`, `git_common_dir` and
`branch` all match the live checkout, while the recorded source root names a
linked worktree that was removed. In this repository 20 of the 147 files in
`.git/.workspace-instances/` name a `source_git_root` that no longer exists
(measured 2026-12-09; the instance `g4l4h4.json` / `b571` above is one of them),
so any instance created from inside another worktree inherits a tombstone field.
`ciu worktree refork` cannot repair it either: see CIU-241.

*Remedy actually used (no verb exists).* With the branch merged and the checkout
clean, the removal CIU refuses at phase `target_resolution` was done by plain
`git worktree remove` + `git branch -d`, followed by deleting BOTH records
(`<checkout>/ciu.worktree-instance.json` and
`.git/.workspace-instances/<id>.json`) after copying them into the controller's
archive. That removes the lying state instead of forging a match; it is a
workaround, not the wanted behaviour (which stays "never by hand-editing the
record").

**Resolution (PKG-2, 2026-12-16).** `_source_root_accepted` now decides what a
recorded `source_git_root` has to prove. Repository identity is the Git COMMON
dir (every call site compares it separately); the field only records WHICH
checkout of that repository ran `create`, and that checkout may be a linked
worktree that is later removed. Accepted: the invoking checkout, any worktree
Git still registers for this repository, and a path that no longer exists (a
removed linked worktree — the tombstone this amendment measured in 20 of 147
records). Refused with a supported remedy (`git worktree add <path> <branch>`
the recorded path, never a hand-edited record): a LIVE path that is neither.
The same rule replaced the live-vs-record comparisons in the permission-retry
and recovery paths (`_verify_permission_retry_identity`,
`resume_permission_retry`); the two comparisons that compare only two STORED
record values (`_store_removal_checkpoint` and the checkpoint-vs-record block)
stay equality checks, because a tombstone there is not a mismatch. Evidence:
`tests/tests/test_ciu_240_source_root_tombstone.py`
(`test_rm_accepts_a_source_worktree_that_was_removed`,
`test_rm_refuses_a_source_root_that_is_not_this_repository`).

## CIU-241 — `ciu worktree refork` refuses a branch that is BEHIND the trunk, not diverged

**Status:** FIXED IN THIS BRANCH (PKG-2, `ciu-pkg2-worktree-eol-20261216`) (filed 2026-12-09). Related: CIU-142 (the verb it breaks),
CIU-240 (the removal it cannot unblock). Severity: Minor.

**Observed** (assay controller, ciu 7.28.0, instance `b571` /
`assay-20261129_161050-b571`, checked out at `6512699a5`, merged into the trunk
by merge commit `0e4443429`, trunk `main` since advanced to `94e33c28b`).

```
$ ciu worktree inspect b571
  fork point: stale
  recorded c69679dc164f31afb27955e8498c38c733f12565 != merge-base 6512699a5...
  ; run `ciu worktree refork b571`
$ ciu worktree refork b571
[CIU-142] trunk 'main' is not an ancestor of HEAD in
/workspaces/vbpub/.worktrees/assay-20261129_161050-b571: the branch diverged and
was not rebased onto it. Rebase onto the trunk first, then re-run refork
```

**Cause (source read).** `ciu/src/ciu/worktree.py` `refork` (~:2719) requires
`git merge-base --is-ancestor <trunk> HEAD`, i.e. TRUNK must be contained in the
BRANCH. `_refork_trunk` (~:2626) resolves that trunk from `--onto`, else
`record.base_branch_ref`, else the repo default, else `main`. A branch that was
LANDED (merged) and then left behind by a moving trunk has the opposite
containment: HEAD is contained in the trunk. Its correct fork point is
`merge-base(trunk, HEAD)` = the branch tip, which is exactly what `inspect`
already computes and prints as the "stale" comparison — but `refork` refuses to
write it. The refusal text then misdescribes the state: "diverged and was not
rebased" is false for a merged branch, and the prescribed remedy (rebase) is
wrong for one.

**Effect.** CIU-142's own premise ("a managed worktree that is rebased keeps its
spent fork_point_sha ... and no verb re-records it") therefore still holds for
the ordinary end-of-life state of every merged instance: `inspect` reports the
record stale, `refork` refuses, and the only supported verb left (`rm`) is the
one CIU-240 blocks. Long-lived checkouts accumulate such records.

**Wanted.** `refork` measures the fork point against the trunk and accepts the
case where the branch is fully contained in the trunk (`merge-base(trunk,
HEAD) == HEAD`, or the branch tip is an ancestor of the trunk), writing
`merge-base(trunk, HEAD)`. Keep refusing a genuinely diverged branch (neither
contains the other), and say which condition failed and what the two containment
facts are. Idempotence is unchanged: a current record stays byte-identical.

**Close when.** A fixture covers both directions: (a) create, commit, merge into
trunk, advance trunk, `refork` re-records the tip and the second run is a no-op;
(b) a branch with a commit the trunk does not contain is still refused, naming
the divergence.

**Resolution (PKG-2, 2026-12-16).** `refork_instance` now measures BOTH
containments (`merge-base --is-ancestor <trunk> HEAD` and `<HEAD> <trunk>`) and
refuses only when neither holds; the refusal names the two commits, which
containment failed for each of them, and says the branch was neither rebased
onto nor landed in the trunk. The recorded value is unchanged in kind — always
`merge-base(trunk, HEAD)`, which is the branch tip for a landed branch and the
trunk for a rebased one — so record schema 6, idempotence and the `--json`
document are untouched. Evidence:
`tests/tests/test_ciu_241_refork_containment.py`
(`test_refork_records_the_tip_of_a_branch_that_landed_in_the_trunk` — merge,
ADVANCE the trunk, refork, second run byte-identical;
`test_refork_still_refuses_a_genuinely_diverged_branch`).

## CIU-242 — No per-stack reset, and the `--dir` verb surface is asymmetric

**Status: FIXED 2026-12-18 — `c1583577e` on `origin/main`** (`test_ciu_242_clean_dir_scope.py`);
the ONE `--dir` rule landed with CIU-246/231b in `227d6a405` (PKG-12). **This line said OPEN until
2026-12-23** — the fix shipped and the entry was never closed. (Filed 2026-12-11; Related: CIU-231
(`down --dir` refusals), CIU-205 (`--dir` selection facts). Severity: Major.)

**Observed** (consumer converting a plain-compose fixture into a ciu stack, ciu 7.28.0, in a
workspace that already runs other stacks):

```
$ ciu down --dir wordpress-salvage/tests/wpfixture      # exists, per-stack
$ ciu clean --help                                      # lists --yes, --dry-run ... no --dir
$ ciu status --help | grep -- --dir
  --dir PATH   (with --gate) gate ONE stack directory ...
  --dir requires --gate: --dir selects the stack the health gate checks
```

(Read from `--help`, not a failed run: the consumer stopped at the help text rather than trying a
spelling it had just been told was invalid.)

`ciu clean` removes ALL project containers, project volumes, `vol-*` hostdirs and rendered
artefacts. A fixture that must be re-created from scratch therefore cannot be reset alone: the
only options left are `docker volume rm` / `compose down -v` (both named as forbidden manual
alternatives in the ciu MANDATE) or a Mode-B `ciu worktree create … --up` (correct, but a
worktree for a three-container test stack is disproportionate). Production stacks do not care;
test/dev stacks in a shared workspace do, and they are the adoption path ciu recommends.

**Effect.** A consumer whose fixture must prove "fresh instance produces the same export" cannot
do so with the supported verbs, so it either skips the determinism claim or violates the mandate.
Separately, read-only inspection of one stack needs the `status --gate` spelling, which is
surprising for a verb documented as read-only.

**Wanted.** `ciu clean --dir <path>` scoped and ownership-filtered exactly like `down --dir`
(refusing unlabelled containers as CIU-193 does), or an explicit per-stack `down --dir --volumes`
with the same post-condition (`zero containers AND zero volumes` for THAT stack only). Allow
`status --dir` without `--gate` (read-only), or state in the help and the skill verb table that
`--dir` + `--gate` is the per-stack inspection form.

**Close when.** A fixture brings up two stacks in one workspace, `clean --dir A` leaves B's
containers and volumes intact and empties A's, a second `up --dir A` starts from scratch, and
`status --dir A` reports A without a gate.

## CIU-243 — The hook contract is split between a stub and the consumers guide, and `DRY_RUN_SAFE` is missing where hooks are looked up

**Status:** FIXED 2026-12-16 (06bc98764): `docs/CIU.md` §"Hook authoring [S9]" is now the full authoring contract — every `ctx` member in a table, `validate_config` and its S9.5 `ERROR`/`WARN` routing (linking CONSUMERS §14 for the check-time detail rather than contradicting it), `DRY_RUN_SAFE` with the exact skip line and what it does NOT cover, ordering/idempotency/failure isolation, and "a hook may use `docker run`/`docker exec` where ciu has no verb" with its rationale. The section closes with a where-the-rest-lives table. Oracles: `grep DRY_RUN_SAFE docs/CIU.md` matches (3 occurrences), and the S9 section links CONSUMERS §14. Original: OPEN (filed 2026-12-11). Related: S9.1/S9.2/S9.4/S9.5, CIU-65 (`validate_config`). Severity: Moderate (docs; causes a silently unexercised hook).

**Observed.** A consumer authoring a `post_compose` hook followed `docs/CIU.md` §"Hook authoring
[S9]" (the section returned by searching the docs for hooks) and produced a hook with
`run(config, ctx)`, `ctx.wait_healthy`, `ctx.secret_file` — because that is all the section
documents. Everything else required came from copying `voice-screen-share/jitsi-server/hooks/
post_compose_users.py`.

**What CIU.md omits that CIU already defines:**

- `validate_config(config, ctx)` and its S9.5 contract: `ERROR` blocks `ciu check` (exit 2), `WARN`
  is a stage note; `ctx.secret_file` raises `KeyError`; the waiters are `None`; a hook is imported
  exactly once per check. Documented at `docs/CONSUMERS.md:1674` and `SPEC.md` S9.5.
- The rest of the context object: `ctx.stack_dir`, `ctx.repo_root`, `ctx.instance_id`,
  `ctx.network`, `ctx.selected_profiles`, `ctx.identity_unreadable`. `CIU.md` names only three
  members; the others appear once, at `docs/CONSUMERS.md:1752`.
- `DRY_RUN_SAFE = True`: `hooks_runner.run_hooks` (:422) skips EVERY `post_compose` hook under
  `--dry-run` unless the hook's source contains that literal opt-in, and does not even import it.
  Consequence measured: `ciu up --dir … --dry-run` renders cleanly, prints no hook output, and the
  author cannot tell whether the hook is correct, skipped by design, or broken.
- Whether hooks re-run on every `ciu up` and what an exception in one hook does to the others.

`CIU.md` never references `CONSUMERS.md` (`grep -n CONSUMERS docs/CIU.md` → no match), so the
thinner page is a dead end rather than a pointer.

**Wanted.** One hook page with the full contract (points + ordering + every `ctx` member +
`validate_config`/severity + `DRY_RUN_SAFE` + idempotency + persistence rules + "hooks may use
`docker run`/`docker exec` where ciu has no verb, with a rationale"), and either a link from
`CIU.md` to it or the deletion of the duplicate. `--dry-run` already prints
`[INFO] [S9.2] --dry-run skipped post_compose hook <path>; declare DRY_RUN_SAFE = True to opt in`
(verified 2026-12-11), so the action is documentation only — the behaviour is correct and visible.

**Close when.** `CIU.md` §S9 links to (or contains) the full contract and `grep DRY_RUN_SAFE
docs/CIU.md` matches.

## CIU-244 — No walkthrough for adopting an existing compose stack; placement and source-vs-generated files are undocumented

**Status:** FIXED 2026-12-16 (06bc98764): `docs/ADOPT-EXISTING-STACK.md` ("Adopt an existing compose stack") carries the complete three-service example (web + Postgres + one-shot init through a `post_compose` hook), the SOURCE-vs-GENERATED file table, "governance owns placement" (read the `[GOVERNANCE]` line; never declare `cgroup_parent` in a compose template), the loopback `ports:` shape, the `{% if deploy is defined %}` guard, and the four commands in order. `render_selected_stacks` now refuses a RENDERED-ONLY stack directory with `[CIU-244]`, naming the generated files it found and the source file that is missing, so `ciu check` names it instead of leaving it to be discovered later. Tests: `tests/tests/test_ciu_244_rendered_only_stack.py` (both directions). Original: OPEN (filed 2026-12-11). Related: `config_constants.py` (source filenames), S6.10/S13.2 (governance), CIU-205 (`--dir` render context). Severity: Moderate.

**Observed.** Converting an existing `docker-compose.yml` stack into a ciu stack required
reconstructing the contract from four places, none of which is a guide:

- **Minimum source set** — from source, `src/ciu/config_constants.py`: `ciu.defaults.toml.j2` is
  required, `ciu.toml.j2` is an optional sparse override, `ciu.compose.yml.j2` renders compose. No
  doc states the set or that rendered `ciu.toml`/`ciu.compose.yml` are OUTPUTS (a comment in
  `nyxloom/ntfy/ciu.defaults.toml.j2` is the only hint). In this repo, `mattermost-server/` is a
  stack dir with only a rendered `ciu.toml` whose `[mattermost.hooks]` names
  `hooks/post_compose_provision.py`, while `hooks/` contains only `__pycache__` — undeployable, yet
  it looks canonical.
- **Placement** — the `[GOVERNANCE] … cgroup_parent=dev-background.slice; mem_limit=2g` line from
  `ciu up --dir … --dry-run` is the single fact that resolved a blocker. Where it comes from is
  discussed only in adversarial-review/decision-coverage documents; `CONFIG.md`, `CIU.md` and
  `SPEC.md` never say "governance owns `cgroup_parent`; never declare it in a stack template". A
  consumer that needed placement proof therefore built its own in-container slice guard (which
  cannot work from a devcontainer) and failed closed.
- **Host ports** — every demo is ingress/Traefik with published ports absent; nothing states that
  a plain `ports:` entry is the correct shape for a loopback dev/test stack.
- **`deploy` guards** — `CONFIG.md:608` documents `deploy.project_name`, but not when `deploy` is
  undefined; the `{% if deploy is defined %}` guard is copied from demos without explanation.

**Wanted.** One page, "Adopt an existing compose stack", with a complete 3-service example (web +
DB + one-shot init via a hook): create the two source files, `ciu check --dir`, `ciu up --dir
--dry-run` (read the GOVERNANCE line), `ciu up --dir --healthcheck`, `ciu down --dir`; the
source-vs-generated table; "governance owns placement"; loopback `ports:`; the `deploy` guard. Plus
a `ciu check` diagnostic for a stack dir that has no `.j2` source (rendered-only stack).

**Close when.** The page exists and a person who has never authored a ciu stack converts a
compose file by following only it; `ciu check` names a rendered-only stack dir instead of leaving
the missing source to be discovered later.

## CIU-245 — `expose_env` is documented as a container-env escape hatch; it is an interpolation variable for the compose process

**Status:** FIXED (filed 2026-12-11; fixed 2026-12-18, PKG-18). Related: S4.19, `composefile.py` variable validation. Severity: Moderate (docs teach the wrong mechanism).

**Disposition (PKG-18, 2026-12-18): FIXED, docs only.** `docs/CIU.md:409-411` no
longer calls `expose_env` "an escape hatch for images with no `*_FILE` support";
the comment now says the value is exported to the COMPOSE PROCESS env for the
stack's own `${...}` interpolation, that CIU never injects it into a container,
and names S4.18's wrapper pattern as the different mechanism an image without
`*_FILE` support needs. The `expose_env` paragraph at `docs/CIU.md:431-438`
states that the only consumer is the stack's own compose template, that CIU
injects no container environment variable and that neither the secret's table
nor its service selects a target; a `services.legacy_app` example at `:422-429`
now shows the `LEGACY_PASS=${LEGACY_PASS}` interpolation the example secret
exists for, so the chapter shows a consumer instead of describing a mechanism a
reader cannot place. `:453` (the consumption ladder's correctly-worded last resort),
`docs/MIGRATION-V2.md:146`, `docs/CONFIG.md:1208` and `docs/FEATURES.md:25`
already stated the truth and are unchanged; `composefile.py` (S4.19-conformant)
and every `SPEC.md` statement of S4.19 is unchanged (this package's
only `SPEC.md` edit is the `cli-extended` floor literal in S14.8(i), not S4.19).

**Observed.** `docs/CIU.md:390-400` introduces `expose_env` as an "opt-in escape hatch for images
with no `*_FILE` support" and shows it on a root-level secret with no template reference, which
reads as: the value is put into the container's environment, and a root-level secret targets the
stack's services. Neither is true.

**Evidence (source).** `src/ciu/composefile.py:1594` builds `+ { spec.expose_env: <value> }` into
the environment the `docker compose` process runs with, and :1545-1570 validates that a `${VAR}`
referenced by the template has a backing `expose_env` secret. So the stack's own compose template
must still interpolate `${VAR}` for the value to reach a container; nothing is injected
automatically, and placement at root vs service does not select a target — the template does.

**Effect.** A consumer cannot answer (a) "do I need `${VAR}` in my template?" or (b) "which service
receives it?", and picks a different pattern (here: a `pre_compose` hook writing an `env_file`, as
`fluxer-server` does) to avoid the ambiguity.

**Wanted.** One sentence in the `expose_env` prose and in the secret-directive table: "the value is
exported to the environment ciu runs `docker compose` with; reference it as `${VAR}` in the compose
template — ciu does not inject container env vars, and there is no per-service targeting." The
`CIU.md` example should show the matching `${VAR}` line.

**Close when.** `CIU.md` states the mechanism and its example interpolates the variable.

## CIU-246 — `up --dir` starts an unselected stack that `down --dir` refuses to stop

**Status: FIXED 2026-12-18 — `1dbe9d8b3` on `origin/main`** (`test_ciu_246_down_dir_selection.py`,
6 tests); R1 "an explicit `--dir` is an explicit one-stack selection on every verb" landed in
`227d6a405` (PKG-12, with CIU-242/231b). **This line said OPEN until 2026-12-23** — the fix shipped
and the entry was never closed. (Filed 2026-12-11; Related: CIU-205/CIU-231, CIU-242. Severity:
High — a running stack could not be stopped by the spelling that started it.)

**Observed** (consumer converting a fixture into a ciu stack, ciu 7.28.0, workspace
`/workspaces/vbpub`, new root `wordpress-salvage/`):

```
# [deploy.profiles.default] stacks = []
$ ciu up --dir tests/wpfixture --dry-run        # renders; a real run then started 2 containers
$ ciu down --dir tests/wpfixture
[ERROR] [S18] --stack 'tests/wpfixture' is not in the current deploy selection;
use a selected repo-relative stack path or pass --profile for an optional stack
```

The stack was RUNNING and `down --dir` refused it; `down --dir tests/wpfixture --profile default`
stopped it only after the stack was added to `[deploy.profiles.default] stacks`.

**Cause (as observed, not source-read).** The S18 selection check applies to `down --dir` but not
to `up --dir`: `up` treats `--dir` as an explicit one-stack deploy (CIU-205's "engine mode"
selection facts), while `down` resolves the same path against the recorded selection. Two verbs,
one path, two selection rules.

**Effect.** The only supported teardown refuses the stack it just started, in exactly the case a
fixture/dev stack is likely to be in (deliberately NOT in the default profile so a bare `ciu up`
cannot sweep it). The documented workaround (`--profile default`) requires editing the profile to
list the stack, which changes what a bare `ciu up` deploys — defeating the reason the stack was
left out.

**Wanted.** One rule for both verbs: either `up --dir` also refuses a stack outside the selection
(naming the `--profile` remedy before creating anything), or `down --dir` stops exactly what
`up --dir` created (ownership labels already exist for `clean`/`down`, CIU-193). The choice should
be stated in the help for both verbs.

**Close when.** A fixture shows up → down with the SAME `--dir` spelling under three selections:
(a) stack in the default profile, (b) stack in no profile, (c) stack in a non-default profile; in
every case `up` either refuses up front or `down` stops it, and the refusal text names the remedy.

## CIU-247 — A new nested CIU root is invisible to worktrees created before it existed

**Status:** **FIXED-gating** for the ENUMERATION face (2026-12-18, `fbdc15a96`, SPEC S16.12).
The **second face** below (a root whose offset is absent from the primary checkout, `[S16.3]`)
remains OPEN: its refusal now names both remedies, but deploying such a root from the worktree
is still not supported. Filed 2026-12-11. Related: S16 committed-root enumeration, CIU-240
(`worktree rm` on nested roots). Severity: Moderate (blocks the branch-first workflow for any new stack).

**Observed** (consumer committed a new ciu root `wordpress-salvage/ciu.global.defaults.toml.j2` on
branch `wpsalvage-fixture` in an existing worktree, ciu 7.28.0):

```
$ cd .worktrees/wpsalvage-fixture/wordpress-salvage && ciu env generate   # succeeds
$ ciu up --dir tests/wpfixture --dry-run
[ERROR] [S16] nested CIU root .../wordpress-salvage has 0 committed runtime entries; expected exactly one
$ ciu up --dir tests/wpfixture --root-folder /abs/.../wordpress-salvage --dry-run
[ERROR] [S16] nested CIU root ... has 0 committed runtime entries; expected exactly one
$ ciu worktree ensure wpsalvage-fixture     # re-runs the enumeration, no change
```

**Cause (source read).** `worktree.py` `_committed_root_entries` (~5857-5961) enumerates CIU roots
from the COMMITTED tree at the record's fork point and persists them as `root_entries` in the
shared workspace record; `verify_runtime_network` (~5455-5500) then requires exactly one entry
matching this checkout's root offset. A root that exists only on the branch (created after the
worktree) has no committed entry, and `ensure` re-enumerates the same base.

**Effect.** A new project whose stack is ciu-managed cannot bring that stack up from the worktree
it is being developed in, even though `ciu env generate` succeeds there. The only ways out are
landing the root marker on the trunk first or creating the worktree from a base that already
contains it — neither is stated in the refusal, which names the symptom and not the remedy.

**Wanted.** When the selected root lives inside the judged worktree, enumerate from that worktree's
own HEAD (it is the tree being judged, and its roots are committed on its branch); otherwise keep
the shared-base rule. In either case the refusal should name both remedies above.

**Second face of the same gap (observed 2026-12-11, same session).** A root that exists ONLY on a
branch (the project directory was moved off the main checkout into a worktree) cannot deploy there
either:

```
$ cd .worktrees/wpsalvage-gate2/wordpress-salvage && ciu up --dir tests/wpfixture --healthcheck
[ERROR] [S16.3] derived primary CIU root /workspaces/vbpub/wordpress-salvage (primary worktree
/workspaces/vbpub + offset wordpress-salvage) does not exist
```

CIU derives the primary-worktree root as `main-checkout + offset` and requires it to exist, so a
project that has no committed presence at that offset in the primary checkout can never deploy from
any linked worktree — the docstring's worktree model assumes every root exists in the primary tree.
This is the same design assumption as `root_entries` above.

**Disposition (2026-12-18, `fbdc15a96`).** The staleness had TWO sources, both now gone: (1)
`_committed_root_entries` enumerated the allocation-time set in the PRIMARY worktree at the record's
fork-point commit, so a root committed on the LINKED worktree's branch afterwards could never enter
`root_entries`; (2) that set is persisted at allocation and `_verify_unrecorded_nested_root_runtime`
trusted it verbatim, while `ensure`'s ready fast path compared the recorded set against the SAME
primary/fork-point derivation — the two agreed by construction, so `ensure` fast-returned ready and
re-derived nothing. Now: the judged linked checkout's own HEAD joins the enumeration (offsets computed
relative to the tree that produced them); runtime verification re-derives MEMBERSHIP from that
checkout's own committed tree when the recorded set lacks the offset; `ensure` re-derives, prepares
the newly visible root (its generated facts are written by that run) and persists the new set. S16
is not weakened — a root the checkout does not commit still refuses, two entries for one offset are
still ambiguous, and an unreadable checkout is a refusal (all three have witnesses). Remaining: the
second face's DEPLOY support (below), which the `[S16.3]` refusal now names both remedies for.

**Close when.** A fixture commits a new root on a branch of an existing worktree and brings its
stack up with `ciu up --dir <stack>` unchanged; a worktree whose branch has no such root keeps
refusing with the remedy text; and a root whose offset is absent from the primary checkout is either
supported (deploy with that worktree's own identity) or refused UP FRONT with the reason and the
remedy ("land the root at the same offset on the primary checkout"), not at STEP 16 after a pull.

## CIU-248 — A consumer project's OFFLINE lane cannot exist: `env generate` demands a Docker
socket for effects a render-only root never wants, and `--dry-run` is not dry

**Status:** FIXED 2026-12-16 (06bc98764) — all five sub-asks, in the entry's dependency order:
(1) the consumer-facing signal is a ROOT property, `offline = true` in the `[ciu]` table of the
root's own committed `ciu.global.defaults.toml.j2`, read as text like `standalone_root` because
`env generate` decides it before any render — not an ambient variable and not `CIU_TEST_SUITE`;
(2) the three touchpoints split from the checks they gate: no gid is derived (`DOCKER_GID` is
written as the placeholder `offline`, so the render is byte-identical with or without a socket),
the network create/devcontainer attach and the TLS probe are skipped, and every validation still
runs (an empty `DOCKER_NETWORK_INTERNAL` is still the S2.2 hard failure); (3) `ciu env generate`
works offline for such a root, and the `[S3.1c]` missing-env remedy names the declaration; (4)
`ciu up --dry-run` creates nothing, including on the `--generate-env` path that measured the
create; (5) the witness `tests/tests/test_ciu_248_offline_root.py` drives a real own-root with no
candidate socket and no `docker` group through generate + the STEP-1 bootstrap + a render,
asserting zero daemon argv, the S2.2 check, byte-identical renders, the placeholder refusal, and
the converse (no declaration ⇒ a socket is still required). SPEC S2.8b-S2.8d record it; `ciu env
generate --online` is the explicit per-invocation host-lane escape. The `DOCKER_GID=0` footgun is
gone: the placeholder is refused by any verb that starts containers. Closed since by PKG-7 (2026-12-17): CIU-160
(derive the gid from the socket and remove the input) and CIU-239 (its `create` arm) were NOT part
of that package and landed together. Original: OPEN (measured 2026-12-16 by the `wp-aio` project controller) · **Severity:** high for
`DockerGidUnavailableError` in a hidden-socket sandbox), CIU-160 (derive `docker_gid` from the socket
and remove the input), CIU-75/S3.1c (identity-source precedence), SPEC S2.8a, S1.9

### Why this matters (the adoption shape)

Every consumer project needs two kinds of gate, and today ciu supports only one:

- an **offline lane** that runs on every commit — render the stack, validate the contract, run unit
  tests, start nothing;
- a **host lane** before merge/acceptance — real `ciu up`, healthchecks, edge reachability.

The host lane is fine. The offline lane **cannot exist** without host-specific knobs, because the
only supported way to give a fresh own-root its identity (`ciu env generate`) reaches for Docker. A
project therefore cannot validate its own configuration in CI, or in any container without a
mounted socket, without lying to ciu.

### Measured evidence (wp-aio, root `/workspaces/vbpub/wp-aio`)

`wp-aio` is a textbook own-root: `standalone_root = true`, `require_certs = false`, `require_fqdn =
false`, `auto_connect_network = false`, two services, one published hostname. Its `suite` lane ran
the obvious command set and failed **six consecutive gate rounds**, of which the first three were
this defect (the remaining three were the project's own bugs — recorded here so nobody reads the
sequence as "the project was broken six times"):

| gate | sha | verdict | first error |
|------|-----|---------|-------------|
| `rgw-20261216T080430…` | `e3ba072b2` | FAIL exit 3 | `ciu is not installed as a distribution` (lane `PYTHONPATH` shadow) |
| `rgw-20261216T080752…` | `b650aa4c1` | FAIL exit 3 | **`[S3.1c] wp-aio/ciu.env is missing`** |
| `rgw-20261216T081010…` | `1a9e47ed2` | FAIL exit 3 | **`DOCKER_GID not found: no Docker socket exists …`** |
| `rgw-20261216T081225…` | `8c9f28141` | FAIL exit 1 | project bug (db `ports`) |
| `rgw-20261216T081619…` | `8aa269dba` | FAIL exit 3 | **`Docker not available; cannot create network`** |
| `rgw-20261216T082534…` | `7083f6b9c` | **PASS** | (with the workarounds below) |

The passing lane has to do **three** things that are not true of the project:

```
pip install --no-deps -e {worktree}/ciu      # assumes a sibling checkout layout
export PYTHONPATH={worktree}/ciu/src
export DOCKER_GID=0                          # a HOST-SPECIFIC fact, hard-coded
ciu env generate && ciu check && pytest
```

None of those is a property of `wp-aio`. The gate passes on v1001 and would need different values on
another host, which is precisely what a gate must not depend on.

### Source-read: the three Docker touchpoints, all in `workspace_env.py`

1. **`_detect_docker_gid()` (`:551`, called from `_build_env_content` at `:2104`).** Raises
   `DockerGidUnavailableError` when no candidate socket exists and there is no `docker` group.
   This is a **metadata** question — the gid written so containers can mount sockets. It has no
   bearing on rendering, and it is the *first* thing a consumer hits.
2. **`ensure_workspace_network()` (`:995`).** Called by `bootstrap_workspace_env` in the
   `generated` branch. Raises `"Docker not available; cannot create network."` This is a **create**
   side effect, not a derive — there is nothing to resolve offline.
   Note the skip that already exists at `:991`: `if _test_suite_gate_active(): return`, i.e.
   **CIU-87 already suppresses this effect** — but only for the signal reserved for ciu's own suite.
3. **The TLS accessibility probe (`:1132`).** A one-shot container; meaningful only where TLS will
   actually be served.

`ciu up --dry-run` is **not** offline: it reaches the same `:995` create. A validation that mutates
host state is not a dry run, and the flag name currently promises otherwise.

`ciu render` itself is fine — it routes to `deploy.py --render-toml` (`action_render_toml`, `:2761`),
which is a pure TOML emitters path. **The problem is phase 1 (identity), not phase 2 (rendering).**

### The dependency inversion (the part that makes this a design question, not a bug)

`ciu.env` is **gitignored** (`.gitignore:216`), so it is explicitly not tracked. Yet
`bootstrap_workspace_env` **refuses a fresh own-root without it** (`S3.1c`: *"Read-only bootstrap
will not invent workspace facts; run `ciu env generate` explicitly or use a runtime-start command
that can derive them"*). And `env generate` needs Docker. So the documented first-check experience
of any new ciu root is:

> generate an artifact you are told never to commit, using a command that requires a daemon your
> stack will never use.

### Why `DOCKER_GID=0` is a footgun, measured

`docker_gid` is a **`MACHINE_FACT_ENV_KEYS` entry** (`workspace_env.py:112`), so the dummy value is
persisted into `[ciu.instance.machine]` of the throwaway checkout's generated-facts table. Harmless
in a throwaway — but a `ciu.env`/facts file copied from a gate checkout into a real workspace
carries a **wrong gid** into a real container mount. An offline mode that never writes it removes
the hazard; tuning the dummy value only hides it.

### Why NOT `CIU_TEST_SUITE=1`

It is the tempting one-flag answer and it is **reserved**. SPEC **S2.8a** says it is *"a test-suite
signal and nothing else … no CIU code path sets this variable and no consumer is expected to"*, and
that it "MUST be matched exactly, so an accidental ambient value cannot disable a real workspace's
network join". Setting it in a consumer project's lane is misuse of the variable **and** it disarms
the network join for any real provisioning run in that environment. `wp-aio` deliberately did not
use it.

### Wanted (a minimum, in dependency order)

1. **A consumer-facing offline signal, distinct from `CIU_TEST_SUITE`.** Something a a root can
   declare in its own config (preferred — e.g. a `[ciu] offline = true` / `render_only = true`
   stated in `ciu.global.defaults.toml` so it is a property of the ROOT and travels with it) rather
   than an ambient env var a lane must export. An ambient var is how this estate already got the
   `DOCKER_GID=0` footgun.
2. **Split the three effects from the checks they gate.** Under that signal: (1) do not require a
   gid — derive nothing and write nothing, or write a value explicitly marked as a placeholder that
   `ciu up` refuses to consume; (2) skip the network create; (3) skip the TLS probe. **Every
   validation still runs** (S2.8a's own principle: suppress the side effect, never the check; an
   empty `DOCKER_NETWORK_INTERNAL` is still the S2.2 hard failure).
3. **Make `env generate` itself work offline** for such a root. This is the entry's core ask: a
   root that does not use Docker should be able to create its identity without one. If that cannot
   be supported, then say so in the `S3.1c` remedy text and name the supported alternative — today
   the remedy text says *"or use a runtime-start command that can derive them"*, which is exactly
   what an offline lane cannot do.
4. **`up --dry-run` must not create anything.** Either it goes fully offline (same signal), or the
   flag is renamed to what it does. `--render-toml` already exists for the pure case; the
   relationship between the two should be stated.
5. **A witness.** A test with no candidate socket and no `docker` group, driving a real own-root
   through `env generate` + `check` + a render, asserting: zero daemon calls, the contract validated,
   and the rendered output identical to the same render with a socket present. The converse (the
   host lane still REQUIRES a socket) belongs in the same witness so the two modes cannot collapse.

### Close when

A new own-root can run `env generate` + `check` + `render` to completion in a container with **no
Docker socket, no `DOCKER_GID`, no `CIU_TEST_SUITE`**, and a gate lane for such a project needs no
host-specific value. CIU-239 and CIU-160 were settled in the same change (PKG-7, 2026-12-17):
239's `create` arm and this entry's `generate`/`dry-run` arms are one behaviour question ("what may
ciu do without Docker?"), and 160 removed the input this entry was forced to fabricate.

## CIU-249 — `--mode`: a named operational mode is not expressible; the pieces exist but never compose

**Status:** FIXED 2026-12-17 — carve (a) shipped 2026-12-16 (declarative modes, conditional
render, `--mode` on both paths; SPEC S7.12/S8.1, `ciu/docs/CONSUMERS.md` §29), and carve (b)
(mode memory + refuse-a-repeat) plus carve (c) (the transition owns its residue) ship with it
(PKG-8; SPEC S7.12, `docs/CONSUMERS.md` §29, `docs/DESIGN-GUIDE.md` "Why a completed one-time
mode is the only refusal"). · **Severity:**
medium for ciu, high for any stack with a one-time install step · Related: CIU-141
(`ciu run --extend`), CIU-205 (`selection_record`), CIU-243 (hook lookup), CIU-242
(per-stack reset).

**Why this is being filed.** `wp-aio` (a WordPress stack with its own ciu root) needs exactly
three operational states of ONE stack: normal (plain `ciu up`), a **one-time** `init` (start
without edge exposure, install WordPress at its final URL with a generated admin credential), and
a **repeatable** `configure` (rewrite PHP/domains, flip exposure — never a re-install). The
operator's design decision (2026-12-16) is that a mode is **which files get rendered**, and that
`--mode` should absorb today's `--extend` mechanism rather than sit beside it.

**Measured on ciu 7.9.1.dev / 7.28.0 (source-read, not inferred).** Every piece a mode needs
exists, and **none of them compose**:

1. **Overlay templates are not composable.** `render_compose` (`composefile.py:240`) renders ONE
   template through `render_jinja2_text` (`config_model.py:520`), which builds
   `Environment(undefined=StrictUndefined, keep_trailing_newline=True)` **with no loader**. So
   `{% include %}` fails outright — measured: `TypeError: no loader for this environment
   specified`. A stack cannot offer `ciu.compose.init.yml.j2` next to `ciu.compose.yml.j2` and have
   the base include it conditionally. (Jinja `env.X` and `{% if %}` DO work; that is today's only
   in-template gate, and it means every mode's conditional lives inside the single base template.)
2. **The template name is selectable on ONE path only.** `-f/--file` exists in `engine.main`
   (`engine.py:365`) — reached by `ciu up --dir` — and selects the **template**, while the output
   name stays `CIU_COMPOSE_OUTPUT`. The profile path (`deploy.build_argument_parser`,
   `deploy.py:6633-6707`) has **no `-f` at all**: `--profile`, `--phases`, `-y`, `--dry-run`,
   `--root-folder`, `--host`, `--thin` and nothing else. So the ordinary `ciu up` of a configured
   stack cannot choose a template.
3. **`--extend` is a one-shot-only concept attached to the wrong verb.** `--extend FILE`
   (`cli.py:1162`, `oneshot.py:370-401`) means "a compose file merged onto a freshly-run
   container for `ciu run`", with secret-value scanning and extension validation. It is not a
   stack-render concept, it cannot affect `ciu up`, and it carries no postcondition.
4. **Mode memory is opt-in and has no relation to modes.** `selection_record.py` (CIU-205) records
   which **guarded profiles** were in the selection and refuses a later re-render with a different
   set. Opt-in via `[ciu.selection_record] profiles`. It answers "which selection" — a mode is a
   different axis, and nothing today records "this stack was last rendered in mode X".
5. **Residue across a mode change is handled by nobody.** `docker compose up` on a render that no
   longer contains a service leaves that service's container behind (no `--remove-orphans` on the
   `up` path; `clean` has `down -v --remove-orphans`, `engine.py:1330`). So an `init` container
   that existed only in the init render is still running after the normal render, unless the mode
   transition itself owns removal.

**Carve (a) as shipped (2026-12-16).** The declaration is
`[deploy] default_mode` + `[deploy.modes.<name>]` (`compose_templates`,
`env_overrides`, `repeat`), resolved root-wide in `engine.main_execution` right
after the global render — before the selection record, the workspace network and
any Docker mutation. `--mode` is on the profile parser
(`deploy.build_argument_parser`) AND the single-stack `engine.main` parser;
`--mode` with no deploy action, or with `--shipped`, refuses rather than being
silently ignored. A mode template is resolved in each stack's own directory,
rendered with the guarded context, and merged as a real Compose `-f` overlay
BETWEEN the base render and every CIU-generated fragment
(`composefile.compose_file_args`'s one merge mechanism — the same shape
`--extend` uses, so modes do not become a second mechanism). A mode whose
template a stack lacks is announced per stack (`[CIU-249]` INFO) and keeps its
base render. `{% include %}` was NOT needed and the Jinja loader is still
missing (piece 1's limitation stands and is untouched). `repeat = "refuse"` is
declared, validated (`allow`/`refuse` closed vocabulary) and exposed as
`ciu.mode.repeat`; **enforcing** it (piece 4) and the transition's residue
ownership (piece 5) are carve (b)/(c). A mode's hooks and postcondition are
likewise (b)'s surface, deliberately not declarable here rather than
half-implemented.

**Carve (b) and (c) as shipped (2026-12-17, PKG-8).** Piece 4 and piece 5 are closed:

* **Mode memory** is `<stack>/.ciu/mode-record.json` (`mode_record.py`): one file per STACK (never
  per root, so two stacks of a checkout never share or race over it), holding `last` and
  `completed`, written only by a run that SUCCEEDED, after Compose reported success and the
  transition reconciled. A failed run records nothing and never erases an earlier completion.
  `ciu down`/`--stop` keep it (they stop containers, they do not uninstall); `ciu clean` and
  `ciu up --reset` remove it with the stack's volumes and rendered configuration, so a cleaned
  stack is installable again.
* **Refuse-a-repeat** is the conjunction of the consumer's CURRENT `repeat = "refuse"` and this
  stack's completion fact: exit 2, naming the completed mode, its timestamp, the record path and
  `ciu down` as the remedy. A mode declared `allow`, or one that never completed here, is never
  refused. Render-only paths (`--render-toml`, `--print-context`) are exempt; `--dry-run` refuses.
  A bare `ciu up` REPORTS the recorded mode and never reselects it.
* **The transition owns the residue** on a mode CHANGE: after a successful start, `up` removes
  this stack's OWN containers whose service the new render no longer declares, reusing the
  CIU-141/CIU-193 label proof (`_labels_prove_ownership`, shared with `clean`'s one-shot guard).
  `ciu run` one-shots (`oneoff=True`) are never touched; another checkout's container is reported
  and left running (shared deploy tags, CIU-104, make that ordinary); anything indeterminate
  refuses the run. `clean` stays mode-agnostic and remains the volume backstop (a witness in
  `tests/tests/test_ciu_249_mode_clean_backstop.py` removes a mode's volume with no transition
  ever run).
* **Operator's decided shape (2026-12-17):** reconcile is general, the deny is narrow (only a
  repeat of an already-completed `repeat = "refuse"` mode, because adopting the deny generally
  would make every mode change cost a full teardown — `--volumes` included — and the
  `init` → `configure` → `up` flow impossible).
* **Residue measured on this base, correcting an earlier report.** The `wp-aio` report of
  2026-12-16 (before 7.29.0) saw TWO exited one-shot containers surviving `init` → `configure`
  → `up`; measured read-only on 2026-12-17 against the live stacks, the residue is ONE exited
  compose service container (`wp-aio-cgt2xh-cli-init`, service `wp-cli-init`,
  `com.docker.compose.oneoff=False`, created by the mode overlay
  `.ciu/rendered/ciu.compose.init.yml`) and it carries NO `ciu.instance`/`ciu.repo-root` labels
  because it predates CIU-252 (PKG-6, `b787ed461`) — which is exactly why CIU-193's label proof
  left it for `down`. Mode services created from this version on DO carry the labels (CIU-252), so
  `down` can attribute them; the transition removes rather than stops, which is what releases the
  volumes the container pins (CIU-3).
* **Not built, and still not declarable:** per-mode hooks and a per-mode postcondition (carve
  (a)'s note above). A consumer that needs a postcondition writes it in its own hook or reads
  `ciu.mode` in a template.

**Wanted** (the ordering matters; 1-3 are separable and 4 depends on them):

1. **A mode is one unit, declared by the CONSUMER.** In the stack's `ciu.defaults.toml.j2` /
   `ciu.toml.j2`, something like `[<root>.modes.init]` naming: the override template(s) to merge,
   `env_overrides`, the hooks to run, and the postcondition to verify. The consumer owns the
   meaning; ciu owns the mechanism. **A mode named in a consumer's config must not require ciu to
   know anything about WordPress.**
2. **`ciu up --mode <name>` on BOTH paths.** It must work for a profile-mode `ciu up` (the normal
   path for a configured stack), not only `--dir`. The no-flag invocation keeps using the
   consumer's declared **default mode**, so a user runs plain `ciu up` in steady state.
3. **The render must be genuinely conditional, not textual.** Either the file set is chosen
   (base template + the mode's override templates, merged as real Compose overlays — the mechanism
   `compose_file_args` already uses for `.ciu/ciu.compose.overlay.yml`), or the base template gets
   a documented `ciu.mode` value it may branch on. **Do not require `{% include %}`** unless the
   loader limitation above is fixed at the same time; a stack that must branch inside one
   template cannot keep its normal and init services in separate files.
4. **Record the mode in `.ciu` and make it a refusal axis.** Extend CIU-205's record (or add a
   sibling) so `ciu down` knows the mode, `ciu up` without a flag knows the last mode, and a
   transition INTO a mode that must not repeat after it has already succeeded is REFUSED with a
   remedy. `wp-aio`'s contract: `--mode init` on an already-installed volume must exit cleanly and
   must NEVER re-install.
5. **The transition owns the residue.** Switching modes must remove containers the new render no
   longer selects (exactly what a one-shot left behind), within this checkout's ownership
   (CIU-193/CIU-141's guard semantics already exist — reuse, do not reinvent).

**Close when.** A fixture stack declares two modes in its own config, and: (a) a bare `ciu up`
renders the declared default mode; (b) `ciu up --mode init` renders the init set, runs its hook,
and verifies its postcondition; (c) a later bare `ciu up` renders normal, and the init-only
container is **gone** (not merely stopped); (d) `ciu up --mode init` again on the same volumes
refuses cleanly without re-running the install; (e) all of it works through profile-mode `ciu up`,
not just `--dir`; (f) an unknown mode name refuses and names the modes the consumer declared.

**Do not** implement this as Docker Compose `profiles:`. Measured during the `wp-aio` design
round: compose's service-level `profiles` is unrelated to ciu's `[deploy.profiles]`, and it does
not give an ordering or a postcondition, which is what an install step actually needs.

## CIU-252 — a MODE OVERLAY's own services carry no CIU ownership label, so `ciu down` in a worktree refuses to stop the containers its own `ciu up --mode` just started

**Status:** FIXED IN THIS BRANCH (PKG-6, `b787ed461`, 2026-12-17) — `write_ownership_overlay`
covers the MERGED service set (`merged_compose_texts=()`, `engine.py:2267`) and
`_instance_record_root` (`engine.py:1836`) finds the record by ONE root-independent rule, so a
worktree's `ciu down` stops the containers its own `ciu up --mode` started; CIU-249 carve (c)
relies on that label proof (`_labels_prove_ownership`). (reported 2026-12-17 by the `wp-aio`
project controller from a real acceptance run on `ciu 7.28.1.dev4508+g5afb0d950`, which is CIU-249
carve (a); confirmed in source by the `ciu` controller) · **Severity:** high for any worktree instance that uses `--mode`, medium
otherwise · Related: CIU-249 (named modes, carve (c) residue ownership), CIU-104 (per-instance
deploy tags), S16.9 (ownership labels)

**Why this is real.** `write_ownership_overlay` (`engine.py:2050`) builds the S16.9 fragment from
the **BASE** compose text only:

    services = doc.get("services")          # doc = base render
    fragment["services"] = {name: {"labels": entries} for name in services}

A mode's own services exist only in the MODE overlay, which is merged as a separate `-f` file
(`composefile.compose_file_args(..., mode_overlays=...)`), so **they never appear in that dict and
are never labelled.** `_owner_verdict` (`deploy.py:4757`) then refuses them:

    if instance in _NO_LABEL:
        if owner.is_instance:
            return "unlabelled (cannot be attributed to this worktree instance)"

**Measured by wp-aio** after a `ciu up --mode init` that failed mid-start:

    ciu down --yes  ->  "NOT stopping wp-aio-nazleb-db: unlabelled (cannot be attributed to this
                        worktree instance)"

while the container genuinely carried
`com.docker.compose.project=wp-aio-nazleb-wp-aio` and
`com.docker.compose.project.config_files=.../ciu.compose.yml,.../.ciu/rendered/ciu.compose.init.yml,.../.ciu/ciu.compose.overlay.yml`.
So Docker's own labels DO identify it as this root's; CIU looks only for its own S16.9 label and
has no fallback. Net effect: `ciu up --mode init` + a failed start leaves containers that
`ciu down` will not stop, and the operator must
`docker compose -p <project> down --volumes` by hand.

**Why the "unlabelled" refusal exists — do not simply delete it.** The docstring is explicit:
a name prefix is shared by every checkout whose deploy tags are not per-instance (CIU-104), so "no
label is unattributable, which a worktree instance leaves alone (the main checkout predates the
labels and keeps removing its own legacy objects)". That reasoning is about LEGACY objects created
BEFORE S16.9. It does not apply to a container CIU ITSELF created moments earlier under a mode.

**Fix, in this order:**
1. **Label the mode's services too.** `write_ownership_overlay` should take the MERGED service set
   (base + every mode overlay that will be merged), or the engine should write a second ownership
   fragment covering the mode services. Labelling is the primary fix; a `down` fallback that
   guesses ownership is a second-best answer.
2. Only if (1) is impossible for some overlay shape, add a narrow fallback in `_owner_verdict`
   for a container whose `com.docker.compose.project` is this root's resolved project AND whose
   `config_files` all point under this root — never a name-prefix guess.

**Close when.** A fixture (or a worktree instance) declares a mode with a service the base does
not have; `ciu up --mode <name>` starts it; `ciu down` in that worktree stops it WITHOUT
`--force`, and the S16.9 label is present on that container. Also pin the negative: a container
from ANOTHER checkout is still refused.

### 252(a) — MEASURED 2026-12-17 by the `wp-aio` controller: the label is missing on the BASE services TOO

This is a SECOND cause, not the same one as above, and it must be fixed for the ticket to close.
In `wp-aio`'s worktree `docker inspect` showed **ZERO `io.ciu.*` labels on every container** —
base `-db`, base `-wordpress` AND the mode one-shot. So the mode overlay is not the only gap: no
ownership overlay was written AT ALL.

Traced in source and CONFIRMED by the `ciu` controller:

- `engine.py:1836` — `workspace_ownership_labels(repo_root)` returns **`None`** (stamp nothing)
  unless `repo_root / ciu.worktree-instance.json` **is a FILE**.
- `repo_root` comes from `resolve_env_root` (`workspace_env.py:225`), which walks UP to the
  nearest `ciu.global.defaults.toml.j2`. In this project that root is `wp-aio/`, **not** the repo
  root.
- The instance record exists ONLY at the repo root. So `None` -> no overlay -> nothing labelled
  -> `_owner_verdict` refuses every container, running ones included, and `ciu down` is a
  **no-op for the whole stack, not just mode containers.**

**SUPERSEDED — I first wrote that the record was "STALE" (`ciu_root_offset: "."` vs a deep CIU
root). `wp-aio` disproved that by re-testing with the offset set to the deep root and getting the
SAME refusal. See square (b) below for the verified trigger; do not implement against the stale
theory.**

**RULED OUT (do not spend a cycle re-testing):** copying the record into `wp-aio/` makes CIU
refuse with `[S16] ready record lacks a closed runtime identity` — and that refusal is
offset-independent (square (b)).

**Open questions the owner must answer before implementing** (`wp-aio` asked these, the `ciu`
controller endorses them):
1. A record whose `ciu_root_offset` is `"."` but whose RESOLVED CIU root is a subdirectory —
   REFUSE it or REPAIR it? Today it silently yields **no labels**, which is the worst of the three.
2. Should `ciu up` regenerate the record when the resolved CIU root contradicts the stored offset?
   The mismatch is silent today and only surfaces at teardown, as a refusal.
3. Does `ciu env generate` run in the CIU root rewrite the offset? If yes, the remedy is "run it in
   the CIU root" and CIU should SAY so, instead of leaving containers unlabelled and
   un-teardownable.

**Scope note:** (a) is the OVERLAY gap from the original report; this second cause is a
IDENTITY-RESOLUTION gap and affects a stack EVEN WITHOUT modes. Fix both, or split the ticket.

### 252(b) — CORRECTION to what the `ciu` controller first wrote here (measured by `wp-aio`, verified by me)

My first text blamed a STALE `ciu_root_offset`. **That is wrong, and the ticket must not be
implemented against it.** `wp-aio` re-tested with `ciu_root_offset: "wp-aio"` — the value CIU's
own `_ciu_root_offset` computes from the deep root — and got the SAME refusal. The offset does
describe the deep root correctly; the lookup never gets there.

**Verified in source (`ciu/src/ciu/worktree.py:998-1001`):** the refusal triggers on
`state == "ready"` AND `runtime == (None, None)` AND `_ciu_root_marker_present(path.parent)` —
**not** on the offset. So the record is valid only where CIU never looks (the git top-level) and
refused where CIU does look (the resolved env root, which is the deep CIU root).

**Q3 ANSWERED — and it must NOT go in the ticket as a remedy:** `ciu env generate` run in the CIU
root does **NOT** rewrite the offset. Measured: rc 0, `ciu_root_offset` still `'.'`,
`ciu.worktree-instance.json` and `ciu.instance.generated.toml` both byte-identical. It is also
**not read-only** — it reconnects the devcontainer to the project network. So "run
`ciu env generate` in the CIU root" is NOT the remedy; do not ship that advice.

**The two defects STACK, in this order:**
1. `workspace_ownership_labels` looks for the record at `resolve_env_root`'s answer (the deep
   CIU root), but the record can only legitimately live at the git top-level — so the lookup
   **misses** and NO overlay is written. Nothing is labelled, base services included.
2. Even if the lookup hit, `write_ownership_overlay` builds from the BASE text only, so a mode's
   own service would still be missed.

**Remedy shapes (a design decision for the owner, not for this filing):**
- (i) look for the record at the git TOP-LEVEL rather than at the resolved env root, so the
  record's location and the lookup agree again for a deep-CIU-root project; **or**
- (ii) permit a ready/null-runtime record that sits beside a CIU root marker — or populate the
  runtime identity at the moment `ciu env generate` connects the network, when it already knows
  the network name.

**Do NOT** implement (ii) as "relax the refusal" without saying what replaces it: the refusal
exists to stop a half-written identity from becoming authoritative, so a relaxation must either
close the identity or prove the marker cannot be a different root's.

**Corroboration that this is structural, not a stale-file accident:** `wp-aio/ciu.global.toml`
`[ciu.instance.generated]` has `repo_root` and `physical_repo_root` both equal to the DEEP root,
consistent with `resolve_env_root` — so the facts agree with the lookup, and only the record's
required location disagrees.

**Disposition (PKG-6, this branch — FIXED, unreleased; both causes, at the seam that produced them).**
Cause 1: the record lookup is now ONE root-INDEPENDENT rule
(`engine._instance_record_root`) — (1) this CIU root (the explicit
`--root-folder`, else `resolve_env_root`'s walk-up), (2) else the nearest
ANCESTOR CIU root (`ciu.global.defaults.toml.j2`) that also carries the record,
(3) else the record's own location, accepted only when the record's
`git_worktree_path` + `ciu_root_offset` resolves to THIS root
(`engine._record_describes_root`). "The Git top-level" is deliberately NOT the
rule: a non-Git root has no top-level, and the operator's constraint (2026-12-17)
rules it out. Cause 2: `engine.write_ownership_overlay` takes
`merged_compose_texts=` and labels the MERGED service set — base plus every
mode overlay `main_execution` renders (CIU-249) — and their top-level
volumes/networks. The owner questions above are answered by the rule itself:
the offset was never stale (252(b) confirmed), so nothing is repaired; a record
that contradicts this root is simply not this root's. **The
`[S16] ready record lacks a closed runtime identity` refusal
(`worktree.py:998-1001`) is untouched** — nothing here relaxes it. Witnesses:
`tests/test_ciu_pkg6_s16_git_shape.py` — the deep-root (`wp-aio`-shaped) fixture,
a mode-only service labelled end to end through profile-mode `ciu up`, and the
negative pin (a foreign instance is still refused).

## CIU-250 — `ciu status` is the ONE verb that never seeds from the root's own `ciu.env`, and its remedy text is false

**Status:** FIXED IN THIS BRANCH (PKG-1) — was OPEN (measured 2026-12-16 by the `wp-aio` project
controller, reported by the operator against `voice-screen-share/jitsi-server`) · **Severity:**
medium (a documented read-only verb refused in a healthy root) · Related: CIU-139
(`_seed_selected_root_env`), CIU-231.

**Observed** (verbatim, from a root whose `ciu.env` is present and complete):

```
$ cd voice-screen-share/jitsi-server && ciu status
[ERROR] ciu status: [ERROR] Missing required environment values in
  .../jitsi-server/ciu.global.defaults.toml.j2: CONTAINER_UID, DOCKER_GID,
  DOCKER_NETWORK_INTERNAL, INSTANCE_ID.
[ERROR] Run 'ciu env generate', then export the values with 'eval "$(ciu env print)"'
  before running CIU.
```

rc=2. **Every one of those four values IS in that root's `ciu.env`** (measured:
`CONTAINER_UID=1003`, `DOCKER_GID=994`, `INSTANCE_ID=v3uio2`,
`DOCKER_NETWORK_INTERNAL=jitsi-server-cmqemn-v3uio2-network`), and it is the file CIU itself
generates.

**Cause (source-read).** `config_model.expand_env_vars_or_fail` (`config_model.py:252`) reads
`os.environ` only. The verbs that work seed it first from the selected root's instance record via
`cli._seed_selected_root_env` (`cli.py:1057`) — **four call sites only: `resolve`, `exec`,
`run` (both arms) — and `_status` (`cli.py:~2282`) is not one of them.** It goes
`_resolve_repo_root_cli` -> `load_global_config` -> `resolve_profiles` -> `build_selection` with no
seed, so the render fails on ambient env alone. Confirmed by contrast in the SAME root: `ciu check`
and `ciu show` rc=0, `ciu status` rc=2.

**Both halves of the remedy are wrong.**

1. `ciu env generate` **is not needed** and must not be suggested: the values are already on
   disk. (Running it would rewrite a working root's identity — see the second half.)
2. `eval "$(ciu env print)"` **works**, measured (`rc=0` after the eval), but it requires the
   operator to export a root's own generated facts into their shell before a *read-only* verb will
   run. That is the CIU-139 problem this seeding exists to remove, applied to the one verb that
   was missed.

**Wanted.** `_status` seeds exactly like `resolve`/`exec` (`_seed_selected_root_env(opts.define_root)`
before `load_global_config`), so `ciu status` works in any root that already has a `ciu.env`.
And `expand_env_vars_or_fail`'s remedy should distinguish **"a `ciu.env` for this root exists but
this process has not read it"** from **"no `ciu.env` exists"** — the first must say the verb failed
to seed (a CIU defect to report), never "run `ciu env generate`".

**Close when.** In a root with a complete `ciu.env` and a clean shell, `ciu status`, `ciu resolve`,
`ciu exec`, `ciu check` and `ciu show` ALL succeed with no `eval`; with `ciu.env` deleted,
`ciu status` refuses naming the missing FILE rather than four variables; and a test drives `_status`
through the same seeding seam the other four verbs use.

**Fixed (PKG-1).** `cli._status` now calls `_seed_selected_root_env(opts.define_root)` — the SAME
seam, before `load_global_config`, exactly as `resolve`/`exec`/`run` do — so a clean shell works in any
root that already has a `ciu.env`, and a root with none refuses naming the missing FILE (the
read-only bootstrap's own `[S3.1c] …/<root>/ciu.env is missing`) instead of four variable names.
`config_model.expand_env_vars_or_fail`'s remedy now distinguishes THREE cases, not two: a `ciu.env`
**exists** for this root and a name it supplies is missing from the environment (token `[CIU-250]`,
"this process did not read it — a CIU defect to report", and `ciu env generate` is explicitly NOT
advised, because it would rewrite a working root's identity); **no** `ciu.env` (then `ciu env
generate` is the correct remedy); and a name CIU's own records never carry at all — a checkout
`.env*` secret such as CIU-176's `NAF_GUARD_USER` — which keeps the pre-existing advice and its
gitignored-worktree hint, because folding it into the first case would report a FALSE CIU defect.
The location test is structural and bounded by the CIU root marker (`_ciu_env_for_template` walks up
and stops at the first directory holding `ciu.global.defaults.toml.j2`), never an ancestor's file.
The seeded-key vocabulary is DERIVED from `workspace_env`'s own tables
(`GENERATED_FACT_ENV_KEYS`/`MACHINE_FACT_ENV_KEYS`/`REQUIRED_KEYS_CORE`), never a second list.
Evidence: `tests/tests/test_ciu_250_status_seeds_root_env.py` — `_status` driven through its own seam
in a GENERATED root with the identity/machine facts scrubbed from the environment (the cross-verb
facts asserted too: `env print` still works in the same root, and a populated `ciu.env` never yields
the `env generate` advice), the deleted-`ciu.env` refusal, and the three remedy cases.

## CIU-251 — a bare `ciu up` in a `standalone_root` + single-stack root is a SILENT rc-0 no-op

**Status:** FIXED IN THIS BRANCH (PKG-1) — was OPEN (measured 2026-12-16 by the `wp-aio` project
controller, reported by the operator against `voice-screen-share/jitsi-server`) · **Severity:**
high · A deploy that did nothing reported success. Related: CIU-231(a) — this is the branch that
fix deliberately left alone, CIU-242.

**Observed** (verbatim, from that root):

```
$ cd voice-screen-share/jitsi-server && ciu up
[INFO] Active service profile(s): (default — all phases)
 ...
[WARN] No phases/stacks selected to deploy
$ echo $?          # 0
```

and it deploys correctly only with `ciu up --dir .`. The operator's words: *"ciu root is not
auto-detected even if my cwd contains a root, i need `--dir .` for no reason, this should be
default."*

**Cause (source-read).** The root is auto-detected and resolving correctly; the **selection** is
empty. `voice-screen-share/jitsi-server/ciu.global.defaults.toml.j2` declares
`[deploy]` + `[ciu]` but **no `[deploy.phases]` and no `[deploy.profiles]`** (verified: 0 hits for
either), so `load_global_config` -> `resolve_profiles` -> `build_selection` yields nothing. Its own
header says it: *"CIU ROOT global (standalone, single stack)"*. `ciu up --dir .` bypasses the
profile selection entirely and deploys the stack in the cwd.

CIU-231(a) fixed the **multi-stack-root** version of this (rc 2 + the `--dir .` remedy), but
`_implicit_stack_remedy` (`deploy.py:2780`) opens with `if cwd == root: return None`, so in an
own-root — where cwd IS the root — the refusal cannot fire and the `[WARN] ... rc 0` path
(`action_deploy`, the `if not grouped:` arm) is reached. That branch is only correct when the empty
profile is a real operator choice; here it is a root shape ciu supports and never represented.

**Effect.** The single most likely thing a user types after `ciu init` + `env generate` in a
fresh own-root reports success and deploys nothing. Automation sees exit 0. This is the exact defect
class CIU-231(a) was filed for, surviving in the shape most new roots take.

**Wanted.** In a root that declares `[ciu] standalone_root = true` and has exactly ONE stack
directory, a bare `ciu up` must either **deploy that stack** (the precedent CIU-231(a)'s own
resolution text cites — "plain `ciu up` does deploy in a single-stack root (the tls-edge instance
stack dir)") or **refuse rc 2 with the `ciu up --dir .` remedy**. Silently succeeding is not an
option. Multi-stack roots keep CIU-231(a)'s refusal; a genuinely empty profile keeps its rc-0 no-op.

**Close when.** Three roots — (a) `standalone_root` with one stack, no phase declared, (b)
multi-stack with an empty active profile, (c) a deliberate all-disabled profile — each bring up
or refuse with the documented code, and (a) never exits 0 with nothing deployed. The
`cwd == root` short-circuit is narrowed rather than deleted, so (b) and (c) do not regress.

**Fixed (PKG-1).** The choice was the REFUSAL (rc 2), not an implicit deploy, and the reason is that
the deploy alternative would have to MANUFACTURE a selection the profile chain never produced — a
shadowing default in the selection machinery (the class this estate forbids), changing render,
preflight and `--dry-run` behaviour for a root shape the arm cannot enumerate. The refusal is loud,
small, and names the working form that already deploys that stack.

`deploy.OWN_ROOT_EMPTY_SELECTION_TOKEN` (`[CIU-251]`) is the new arm in `action_deploy`'s existing
`if not grouped:` branch, AFTER CIU-231(a)'s arm and keyed on a predicate read from the RESOLVED
root (`_own_root_empty_selection_remedy`, `deploy.py`): `profile.config["ciu"].standalone_root is
True`; a stack marker AT the root itself (`ciu.defaults.toml.j2` or `docker-compose.yml`); NO
`[deploy.phases]` declared; NO `[deploy.profiles]` declared. `is not True` and `in deploy_cfg` are
deliberate: any doubt (a string flag, an EMPTY declared table, a named profile) leaves the arm
inert and keeps today's no-op, because refusing a legitimate state is worse than not refusing.
`_implicit_stack_remedy`'s `cwd == root` short-circuit is untouched.

**Known limit (deliberate, safe direction).** "no `[deploy.profiles]` declared" is a DECLARATION
test inside an otherwise structural predicate. A root that later declares an EMPTY default profile
AND keeps a stack at the root makes this arm go silently INERT rather than wrong: it keeps the
rc-0 no-op it has today. That is the preferred direction — the arm can miss a new shape, but it
cannot refuse a deliberate selection. A root whose stack sits in ONE SUBDIRECTORY is also NOT
covered (it falls outside the property-at-the-root predicate and keeps its rc-0 no-op); that was
never measured as the reported shape.

Evidence: `tests/tests/test_ciu_251_own_root_empty_selection.py` — the jitsi shape (and the shipped
`docker-compose.yml` variant) asserts rc 2 plus the token, driven through
`load_global_config -> resolve_profiles -> action_deploy`; the controls pin (b) CIU-231(a)'s own
`[S10.3]` refusal with a DIFFERENT token in a multi-stack root, (c) a root declaring an all-disabled
phased table at rc 0, a stackless root at rc 0, a non-standalone root at rc 0, and the topos-shaped
`[deploy.profiles.default] stacks = []` root at rc 0. `test_ciu_231_implicit_stack_selection.py`'s
root-level rc-0 test was DELIBERATELY NARROWED to a root that is structurally stackless (no marker
at the root, none in a subdirectory) and to a profile resolved from the root's real config chain, so
it can no longer pass for the accident of a bare `tmp_path`.

## CIU-253 — PKG-5's `/run/lock` ownership check refuses the STANDARD sticky world-writable `/run/lock` (mode 1777), so every enrollment failed

**Status:** FIXED 2026-12-17 on the ciu 7.29.0 release candidate (`fd6137fb2` plus docs
`0cf324a0e`, with `main` merged at `fa58c0565`). Filed OPEN on `main` first, at `6e3227943`,
while the candidate `0a2d830cf` was already cut — this tree carries the single reconciled
record for that issue. · **Severity:** High — it blocked ANY ciu release whose gate runs the
`enroll` lane, and it made `ciu host enroll` fail on every ordinary Unix host. Introduced by
`1d2115c56` (PKG-5 / CIU-237). · Related: CIU-237 (the boundary this check implements), CIU-218
(the restricted forced-command feature), CIU-24 / KI-24 (enroll).

**Observed (measured 2026-12-17 by the `ciu` controller during the ciu 7.29.0 release).** The
coverage lane passed; the `enroll` lane then failed `6 failed, 5 passed, 152 deselected`, and all
six `TestEnrollAgainstRealSystem` cases died with:

    err CIU lock directory /run/lock must be root-owned and not writable by other users.
    assert 2 == 0

Full log: `.controller-state/ciu/reports/ciu-7.29.0-release-gate-enroll-failure-20261217.log`.

**Cause (read from source at `6e3227943`).** `installer/enroll.py:503-508` — the line numbers of
that PRE-FIX tree — in the ancestor loop of `_authorized_keys_lock()`:

    if (path == Path("/run/lock/ciu-enroll-authorized-keys.lock")
            and (info.st_uid != 0 or info.st_mode & 0o022)):
        fatal(f"CIU lock directory {parent} must be root-owned and not writable by other users.")

`/run/lock` on a standard host — and inside `tester-unified` — is **mode 1777**:

    $ stat -c '%a %U:%G %n' /run /run/lock
    755 root:root /run
    1777 root:root /run/lock            # sticky bit, world-writable: the ordinary Unix shape
    $ docker run --rm --entrypoint sh tester-unified:local -c 'ls -ld /run/lock'
    drwxrwxrwt 1 root root 4096 /run/lock

`0o1777 & 0o022 == 0o022`, so the check was TRUE and every enrollment refused. The intent
(CIU-237) was sound: a lock whose directory another user can write is a lock another user can
swap. But the STICKY bit is exactly how `/run/lock` makes that safe — a world-writable directory
WITH the sticky bit still prevents another user from replacing or unlinking a file they do not
own.

**Why PLAN-1 did not catch it.** PKG-5 was gated `ciu-gate` only; the `enroll` lane runs solely
under `cmru tester-gate --enable-docker` (the release gate's second command, `ciu/cmru.toml`
`[steps.run-tests]`). `TestEnrollAgainstRealSystem` is `deselected` without it, so the lane had
never executed against PKG-5's change until the release ran it. **The general rule: `ciu-gate`
alone is not sufficient evidence for an enrollment change.**

**The predicate as shipped.**

    if path == Path("/run/lock/ciu-enroll-authorized-keys.lock") and (
        info.st_uid != 0
        or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)
    ):
        fatal(f"CIU lock directory {parent} must be root-owned and either not "
              "writable by other users or protected by the sticky bit.",
              EXIT_CONFIG)

`not info.st_mode & stat.S_ISVTX` parses as `not (info.st_mode & stat.S_ISVTX)`: `not` binds
looser than `&`. `stat` was already imported; no new import.

**Why the sticky bit is the right exception, and why it is uniform across ancestors.** With the
sticky bit another user cannot unlink or replace a file they do not own, so a sticky
world-writable parent cannot be used to substitute the lock; without it the parent can. The lock
file itself is re-checked immediately after opening (`fstat`: single link, owned by the installer,
mode `0600`), and a pre-existing lock file that the installer does not own is already refused
there (`st_uid != os.geteuid()`), so a sticky parent does not weaken the lock's own check. The
question this filing left open — "decide whether the rule applies to every ancestor or only to the
lock's own parent" — is DECIDED as EVERY ancestor: "another user cannot replace a file they do
not own" is the same fact at every depth, the loop inspects `/run` then `/run/lock`, and a future
deeper lock path must not reintroduce the same false refusal. Root ownership stays required at
every ancestor.

**What stays refused (deliberately).** A root-owned **0777 non-sticky** parent is still refused,
and the refusal now names the sticky bit as the thing that would have made it acceptable, so an
operator is not sent to `chmod` a directory that is already correct. A parent that is not
root-owned is refused whatever its mode. Scoped out and untouched: the OTHER `0o022` checks in
`get.py` (`_check_dir`, the install-directory check) and the enroll-STATE parent check
(`CIU enrollment state parent ...`) — separate rules with separate subjects. CIU-167 and CIU-252
are unrelated.

**Evidence in this tree.** `tests/tests/test_getpy_enroll.py::TestEnrollLockDirectoryGuard` pins
all three directions on the OUTCOME, not on a source literal: a root-owned `1777` parent is
ACCEPTED and the lock is really held (a second open description's nonblocking `flock` raises), a
root-owned `0777` parent is REFUSED with `EXIT_CONFIG` and an error naming `/run/lock` and the
sticky bit, and a non-root-owned `1777` parent is REFUSED with ownership as the only difference.
Because the guard's arm fires only for the production lock path, the witnesses keep that name and
redirect its filesystem target (`_lock_guard_path_type`), so the ancestor directories are real,
test-owned, `chmod`-ed directories; only the root-ownership fact is injected (a non-root runner
cannot create a root-owned directory, and a witness that passes only when the runner happens to be
root would test the host, not the code). Reverting the predicate to `info.st_mode & 0o022` makes
the ACCEPT witness fail — measured, not assumed. `ciu/get.py` is regenerated with
`cmru installer render ciu` (never hand-edited) and both `TestRenderedInstaller` guards (digest
marker, byte-identity against a fresh render) are green. SPEC S14.7, CONSUMERS and CHANGES state
the sticky exception and name an ordinary `/run/lock` (1777) as ACCEPTED, and the CIU-218/CIU-237
grep witnesses still pass.

**Still owed by the release gate, not by this entry.** `TestEnrollAgainstRealSystem` is
`deselected` from the ordinary suite, so a green local suite does NOT exercise the real-system
path. The closed condition is the `enroll` lane in `tester-unified` under
`cmru tester-gate --enable-docker`, which the release controller runs.

## CIU-254 — a VENDORED ciu cannot find its own project root: root resolution only ever looks at `--root-folder` or ABOVE the caller, and a vendored instance's root is BELOW it

**Status: FIXED 2026-12-18 — `d74c7900a` on `origin/main`, `tests/tests/test_ciu_254_vendored_root.py`
(17 tests, each criterion carrying its negative half; four mutants turn it red).** (Heading said OPEN
until 2026-12-23 — the status line was stale, the RESOLUTION section below has been there since
2026-12-18. Filed 2026-12-17 by the ciu controller, from a consumer's measured acceptance run against
the shipped ciu 7.29.0; the operator supplied the design framing and rejected the consumer-side
workaround.)

**Observed.** An installed consumer bundle vendors a ciu wheel INSIDE its own project root and
ships a launcher beside it:

```
<root>/current/venv/bin/ciu                     the real vendored wheel
<root>/stack/ciu                                a cmru installer STUB: exec "<root>/current/venv/bin/ciu" "$@"  (no project knowledge)
<root>/stack/ciu.global.defaults.toml.j2        the actual CIU root marker file
<root>/bin/wp-aio                               launcher: PATH="<root>/stack:$PATH", exec bash "<root>/stack/bootstrap.sh" "$@"
```

Invoked as documented (an absolute path from the instance root, no `cd`), it fails:

```
wp-aio: rendering CIU mode 'init'
[ERROR] [no-ciu-root] no CIU root above <root>; expected ciu.global.defaults.toml.j2.
        Use --root-folder PATH for an explicit root.
exit 3
```

Run from INSIDE `<root>/stack` the same command succeeds to a receipt (STATUS=ok, site HTTP 200),
so the `--mode` surface is sound; this is purely root resolution.

**Root cause, in code.** `resolve_env_root` (`workspace_env.py:225`) has exactly three steps:
(1) `--root-folder`, (2) walk UP from the caller's cwd, (3) `[no-ciu-root]` refusal. A vendored
instance's CIU root is a DESCENDANT of the caller's cwd, and **no upward walk can ever reach a
descendant** — so for this shape step 2 is structurally incapable of helping and only an explicit
flag could. The consumer's shell script never passes one (it computes the right directory and does
not use it), but per the operator framing below the flag is not the fix either.

**Operator design framing (2026-12-17, BINDING direction).** The consumer-side `--root-folder
"$HERE"` workaround was explicitly REJECTED as "uncomfortable". The operator's framing is a
**use-case split**, so the knowledge lives in ciu rather than in every consumer's wrapper:

- **INSTALLED WHEEL** (`ciu` on PATH with no project affiliation): the caller's cwd determines
  the CIU root by default, exactly as today. `--root-folder` remains available.
- **VENDORED DEPLOY** (a ciu installed INSIDE a project root, as a consumer bundle does): the ciu
  instance KNOWS its project and must default to THAT, not to the caller's cwd.

**Design.** Add a step to `resolve_env_root`'s order BETWEEN (1) explicit flag and (2) the upward
walk — never replacing either: **a vendored/anchor default**, used only when the running ciu
believes it belongs to a project. Candidate anchors, to be MEASURED and chosen by the implementer
(most robust first, all must survive an arbitrary caller cwd):
  (a) a marker file the installer writes into the venv (`site-packages`-adjacent or a small
      `.ciu-root` beside the interpreter) naming the project root;
  (b) a derivation from `sys.prefix` / `argv[0]` of the running interpreter — the venv is
      physically inside the project root, so its location is the anchor;
  (c) passing the root through the installer stub — REJECTED in advance: the stub is caller-owned
      and the operator's point is that a marker read by ciu ITSELF survives any caller.
**Order must stay:** explicit `--root-folder` > vendored anchor > upward walk > refusal. An anchor
that is absent, or whose marker no longer names a real CIU root, falls through SILENTLY to the walk
(a stale anchor must not turn a working installed case into a refusal). Never anchor a ciu that has
no vendored marker — a plain installed wheel keeps today's cwd behaviour.

**Preserve the refusal's SHAPE.** `no-ciu-root` naming the expected filename (`
ciu.global.defaults.toml.j2`) and pointing at `--root-folder` is a NAMED ASSET: it is what let the
consumer diagnose this in one step. Do not fold it into a generic "root not found", and if a
vendored anchor is present but unusable, the message must distinguish that from "no root above".

**Acceptance criteria — stated as the consumer's own test, because it is the failing one.**
1. From `<root>` (the INSTANCE root, NOT `stack/`): `<root>/bin/wp-aio init` (equivalently any
   `<root>/stack/ciu` invocation from `<root>`) reaches CIU with a root resolved and exits 0,
   with NO change to `bootstrap.sh`.
2. From inside `<root>/stack`, the same command still succeeds (no regression on the shape that
   works today).
3. A PLAIN installed ciu (no vendored marker) invoked from a directory with no root above still
   refuses with the existing message — the new step must not invent a root for an unaffiliated ciu.
4. A vendored marker naming a root that is no longer a CIU root falls through to the walk and
   refuses as before (stale anchor is inert, never fatal).

**Evidence in the consumer's tree.** `bootstrap.sh:21` computes
`HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)` and `:255`/`:446`/`:475` never
use it; the launcher only prepends `stack/` to `PATH`. The consumer states that under this split
their side becomes OPTIONAL rather than load-bearing, which is why the fix is filed here.

**Related.** CIU-228 (a relative `--dir` + `--root-folder` is `[no-ciu-root]`) is the same
resolution step from the other direction — resolve 228's arithmetic to the SAME order rather than
patching it separately. CIU-222/CIU-163 (non-git roots) exercise the walk's END, not this new
anchored start; PKG-6 does not fix this entry.

**Resolution (2026-12-18, this package).** S1.1's order is now FOUR steps —
`--root-folder` > vendored anchor > upward walk > refusal — and S1.1b carries the anchor's rules.
The anchor is read at BOTH resolver sites of the same order: `workspace_env.resolve_env_root`
(`env generate`, engine's single-stack paths) and `workspace.resolve_ciu_root` (the
`render`/`up`/`down`/`status` branches that reach it through `deploy.resolve_repo_root` /
`dev.resolve_repo_root`) — the second one is where the consumer's command actually refused,
which the entry's framing did not say. Anchor (c), "pass the root through the installer stub",
stays rejected: the stub is caller-owned and CIU never reads a root from it.

**Which anchor, and why (measured).** Candidate (b) as written — "the venv is physically inside
the project root, so its location IS the anchor" — is MEASURABLY incapable for the consumer's
shape: on the deployed tree (`/tmp/wpa-root7290/wp-aio-instance`, wp-aio-v0.1.0, measured 2026-12-18)
`sys.prefix` is `<root>/current/venv` while the marker sits at `<root>/stack/
ciu.global.defaults.toml.j2`, a SIBLING of `current`; no ancestor of `sys.prefix` (venv,
`current`, `<root>`, `/tmp`, `/`) carries the marker, so an ancestor walk from the interpreter
can never find it in any cwd. So the anchor implemented is (b) EXTENDED by the installer's own
facts plus (a) as an opt-in: from `sys.prefix`, the nearest ancestor holding the installer layout
(an atomic `current` symlink or `state.json`) is the install root, and the CIU root is that
install root itself or its UNIQUE immediate marker-bearing child (`<root>/stack`). Nothing
downward is guessed: two or more children make the anchor inert and the refusal says so.

**No writer for the naming marker ships here.** `<venv>/.ciu-root` is implemented and tested as
a READER and documented in S1.1b/CONSUMERS as an opt-in; no installer in this repository writes
it (the installer template for a bundle is cmru's, outside this package's scope). The consumer's
deploy path therefore works through the DERIVATION, which needs no installer change — the layout
it reads already exists in the measured tree.

**Evidence.** `tests/tests/test_ciu_254_vendored_root.py` reproduces the measured shape (venv
under `<root>/current/venv`, stub at `<root>/stack/ciu`, marker at `<root>/stack/`, caller cwd
outside) and re-asserts that the marker is NOT on `sys.prefix`'s ancestor chain, so the file
cannot pass on a shape the walk could have solved. The four criteria each carry their negative
half, and mutations of the implementation (anchor removed; anchor derived from the caller's cwd;
a stale anchor made fatal; the first of two children picked) each turn it red.

## CIU-255 — a `repeat = "refuse"` refusal is evaluated PER STACK, so a profile-mode `ciu up` can deploy stack 1 and then refuse on stack 2

**Status:** **FIXED-gating** (2026-12-18, `5909caf0b`, branch `pkg15-refuse-and-measure`; filed
2026-12-17 by the PKG-8 implementer while shipping CIU-249 carve (b)): low severity, real · Related:
CIU-249 carve (b), CIU-141 and CIU-200 (which both collect their refusals UP FRONT for exactly this
reason)

**Resolution (2026-12-18, `5909caf0b`).** `deploy.mode_repeat_refusal_preflight` resolves the mode
ONCE for the whole selection (from `profile.config`, the root's rendered global config, which is
where `[deploy.modes.<name>]` is declared) and calls `mode_record.repeat_refusal(<stack>,
mode.name, mode.repeat)` for EVERY selected stack that the engine would run a mode for — a shipped
stack is skipped exactly as `run_shipped` skips it — collecting every refusal and raising one
`ValueError` (exit 2) before the first stack starts. `action_deploy` calls it immediately after the
selection-facts snapshot and before anything else in the phase loop; `engine.main_execution` keeps
its own per-stack check unchanged as the second line of defence (that is what makes `ciu up --dir`
safe). `--dry-run` is refused too, matching the engine's rule (the command itself is the repeat).
Oracles: `tests/tests/test_ciu_255_mode_refusal_preflight.py` drives the REAL `action_deploy` loop and stubs only the boundary where containers would be created (`_run_stack`): two stacks with the second carrying a completed `repeat = "refuse"` record start NOTHING and exit 2 naming that stack; both stacks are named in one pass when both offend; an unreadable record refuses up front (indeterminate, S10.3 exit 2). Negatives: no completion fact, a completed `repeat = "allow"` mode, a completed DIFFERENT mode, a shipped stack with a record, and a root declaring no modes all deploy every stack. Controlled-wrong: removing the preflight call turns the three oracle arms RED, and the test's own no-preflight arm pins the entry's symptom exactly — stack 1 starts, then the engine's refusal arrives on stack 2. NOT proven here: a real profile-mode `ciu up` with two LIVE stacks on a Docker host; the arm above stubs the per-stack engine boundary, so the host-level acceptance remains to be run.

**Why this is real.** `engine.main_execution` resolves the mode and evaluates the refusal before
that STACK's first Docker mutation (SPEC S7.12), which is right for `ciu up --dir` but not atomic
for profile mode: `deploy.action_deploy` runs one `main_execution` per selected stack, so a refusal
raised by the second stack happens after the first stack has already started. The operator sees a
partial run plus a config refusal.

**What the shape of the fix is** (do not invent it again):
- `action_clean` already builds `reset_refusals` / `one_shot_refusals` lists in its preflight
  (`deploy.py`, "Step 2 ... a refusal found before anything is removed") by asking the per-stack
  question for EVERY selected stack first, then refusing before the first mutation.
- CIU-249's refusal is the same class of question (per-stack config + state fact), so it belongs
  on that list: a preflight pass over the selection, calling
  `mode_record.repeat_refusal(<stack>, mode.name, mode.repeat)` for each stack that will be
  deployed, refusing (exit 2) before the first one starts. `engine.main_execution` keeps its own
  check as the second line of defence (it is what makes the single-stack path safe).

**Not fixed in PKG-8 deliberately.** It needs the mode resolved once for the whole selection in
`action_deploy` before any stack runs, which is its own package-sized change to the deploy
preflight, and the per-stack check already makes the single-stack path correct. Acceptance for the
fix: a fixture root with two stacks and a completed `repeat = "refuse"` mode on the SECOND stack
starts neither stack and exits 2 naming it.

## CIU-256 — the mode-transition sweep removes the containers `docker compose up` just started

**Status:** **FIXED-gating** (2026-12-18, `685eb85b0`, branch `pkg13-ciu256`; filed 2026-12-18 by the
`wp-aio` project controller). **Severity: High — this is a
RELEASED defect**, shipped in **ciu 7.30.0** as CIU-249 carve (c-ii) (`e3e4e75db`, 2026-12-17T21:24Z,
contained in tag `ciu-v7.30.0`). Full write-up with the measured log and container evidence:
`.controller-state/wp-aio/reports/ciu-249-c-ii-sweeps-every-service-20261218.md`.

### Measured

On a freshly installed `wp-aio-v0.1.1` root (published assets, real `get.py`, ciu 7.30.0,
`INSTANCE_ID=2nqhkw`), `bin/wp-aio init` from the instance root:

```text
  [COMPOSE]  Container wp-aio-2nqhkw-cli-init Started
[SUCCESS] Docker compose up completed
[INFO] [CIU-249] mode transition to 'init': removed 3 container(s) the new render no longer
       selects: wp-aio-2nqhkw-wordpress, wp-aio-2nqhkw-cli-init, wp-aio-2nqhkw-db
wp-aio: waiting up to 1800s for the init one-shot receipt      <- never arrives
```

`docker ps -a --filter name=wp-aio-2nqhkw` is empty immediately afterwards; the two named volumes
survive. The same stack on 7.29.0 completed its receipt with no sweep line, so this is a 7.30.0
regression, not a consumer defect.

### Cause

`engine.py:3630`, inside `if mode is not None:`

```python
selected_services=(merged.get("services") or {}),
```

`merged` is `config_model.deep_merge(global_config, stack_config)` (`engine.py:3039`) — the CIU
**config model**, which has NO top-level `services` key: services are phase entries
(`[deploy.phases.phase_1] services = [{path, name, enabled}]`; wp-aio declares exactly that). The
only top-level `services` the codebase knows is the **Compose** one (`engine.py:1959`,
`oneshot.py:57`), on compose TEXT. So the expression is always `None`, `selected` is always empty,
and `engine.py:1385`'s `if not service or service in selected: continue` filters nothing out — every
container of the project is removed. The rendered Compose text that answers the question is already
in scope as `rendered_compose` (`engine.py:3362`/`:3369`).

Compose sets `oneoff=False` on services it creates itself, so the `oneoff` exemption does not
protect the install job; and the project-match and ownership-label refusals all PASS because the
value they compare against is EMPTY rather than wrong.

### Why the tests missed it

`tests/tests/test_ciu_249_mode_transition.py` calls `reconcile_mode_residue` DIRECTLY with a
`selected_services=("wordpress", "db")` helper — the helper is right in isolation, the **call site**
is what is wrong. Nothing in the suite exercises the engine's own argument.

**And one witness CERTIFIES the defect.** `tests/tests/test_ciu_249_mode_record.py:350` asserts
`set(sweep.calls[0]["selected_services"]) == {"normalmarker"}` — but `_pipeline`'s default fixture
(`:78`, not `:80`) INJECTS that key itself:

```python
merged = {"services": {"normalmarker": {}}, "ciu": {}, "deploy": {}}
```

The decisive fact: the CONFIG model never carries a top-level `services` (its only `services` is
nested under `linked_worktree`), and this fixture puts one there. `normalmarker` itself is legitimate
Compose-text vocabulary — `test_ciu_249_modes.py:62` uses it correctly as a service inside a
rendered document, asserted present at `:270` and absent at `:303` — so the fixture is not naming a
fictitious service, it is naming a real one in the WRONG DOCUMENT. That is what makes the assertion
pin a value production can never produce, and why the suite is green while every mode run destroys
its stack.

**THE HONEST-ORDERING RULE IS UNENCODED.** The sweep is replaced WHOLESALE at `:88`
(`monkeypatch.setattr(engine, "reconcile_mode_residue", sweep)`), so the pairing in
`test_a_mode_change_sweeps_the_previous_renders_residue` (`:335`) — `result["status"] == "success"`
plus `"removed 1 container(s) ..."` plus `document["completed"]` gaining `configure` (`:356`) — is
asserted against a stub that always reports one removal and never touches Docker. `sweep.removed =
["app-config-installer-1"]` (`:343`) even names an INSTALLER, the exact job CIU-256 kills. A test
of this shape cannot distinguish a legitimate residue sweep (a service the PREVIOUS mode declared)
from the defect (services Compose just created). Two cheap assertions would encode the rule without
Docker: `selected_services` is non-empty, and the removed set is DISJOINT from the services Compose
reported healthy.

**LINE NUMBERS HERE ARE ANCHORED, NOT PORTABLE.** All citations above were measured on the file as
committed at `2f15d48d9` (439 lines; byte-identical to `c37bce965`). While the fix is uncommitted,
an implementer's worktree shifts every one of them — measured by the ciu owner: the same stub sat at
`:123`, the same test at `:370`, the same `sweep.removed` at `:382`, in a tree carrying the in-progress
fix. So a brief must RE-MEASURE these at its own base instead of quoting them, and a report must say
which tree its numbers came from. The identifiers to re-find are stable: the
`monkeypatch.setattr(engine, "reconcile_mode_residue", sweep)` line, the test NAME, and the
`app-config-installer-1` literal — note it appears TWICE (`:289` in a different test and `:343` in
this one), so a bare grep hit is not the citation.

**`test_ciu_249_modes.py` is the model of what the fix should look like.** It already builds a
Compose document with a service literally named `normalmarker` and asserts on the RENDER.
`test_ciu_249_mode_record.py` should derive `selected_services` the same way — from a rendered
Compose text — instead of inventing a `services` table in the CONFIG model, which is a key that
model never has.

**The fix must therefore widen this witness to the REAL model shape** (phase entries, no top-level
`services`), not merely change the call site — otherwise the fabricated field returns.

Verified independently by the peer `vbpub-ciu`, who found it; I re-read the lines and ran the grep.

### Fix (do not re-derive it)

Pass what Compose will actually create. Either parse `rendered_compose` for its service names, or
reuse the merged view `write_ownership_overlay` already builds (verified line by line:
`engine.py:2318` builds `parts` from the compose doc plus each `merged_compose_texts` entry, and
`:2327-2330` unions `part.get("services")` across them — it reads services off the COMPOSE
DOCUMENTS, never the config model; that is the mechanical answer sitting ~300 lines above the
wrong one). One helper returning that union, used by BOTH call sites, keeps CIU-256 and CIU-252's
label requirement in step instead of remembered.
**Do not fall back to `{}` on a parse failure**: an empty set is precisely the silent
"remove everything" this defect produced; refuse the transition, per the helper's own "everything
INDETERMINATE refuses" doctrine.

Acceptance for the fix: a witness that drives the CALL SITE (or asserts the argument is non-empty
whenever the render has services), plus an integration run of a real `--mode` stack to its receipt.

### SECOND FACET — the doomed run still records the mode as COMPLETED

Measured on a FRESH root (`INSTANCE_ID=5we2n9`, same published bundle, first-ever `ciu up`):
the sweep fired exactly as above, the one-shot job never ran, the receipt never appeared — and yet
`stack/.ciu/mode-record.json` says

```json
{ "completed": { "init": "2026-12-18T13:28:24Z" },
  "last": { "at": "2026-12-18T13:28:24Z", "mode": "init", "repeat": "refuse" } }
```

So a run that installed NOTHING leaves a `repeat = "refuse"` mode recorded as completed. The
operator's remedy (`ciu down`, then re-run) does not clear it — `down` deliberately keeps the
record — so the next `init` refuses with exit 2 against a site that does not exist. Recovery today
requires deleting the record by hand, which is exactly the uninstall `ciu down` promises NOT to be.

This is NOT independent of the main defect and needs no separate fix IF the sweep is corrected: the
record is written after the sweep (`engine.py:3636-3641`), so making the transition a no-op for
services that were just created restores the honest ordering. It is recorded here because it makes
the MAIN defect's reproducibility worse than "one failed run" — the second attempt cannot even reach
Compose, so a triage reader who retries sees a different (and misleading) error than the sweep.

Cause of the misjudgement: `record_success` is called on `docker_result["status"] == "success"`, i.e.
Compose's own exit status, and the transition is treated as reconciled merely because the sweep
returned without raising. A sweep that removed services which `docker compose up` had just reported
healthy is not a reconciliation, and the caller should not be told the mode completed.

### FIXED IN THIS BRANCH (PKG-13) — `685eb85b0`

The sweep is now TOLD what the new render selects, derived from the COMPOSE documents the run hands
to compose: `rendered_compose` (already scoped by CIU-117) plus every rendered mode overlay — the
exact `-f` set `compose_file_args` receives. `engine.rendered_service_names` is called at the Step 16
call site, the last point where that set is complete: earlier would miss an overlay, later would be
after the containers exist. Nothing there reads the config model.

The union is not a second copy of the ownership fragment's loop: `_compose_merge_parts` /
`_compose_service_names` were EXTRACTED from `write_ownership_overlay` (which read services off
the compose documents rather than the config model) and are now used by BOTH call sites, so the services compose
creates, the services the fragment labels and the services a transition keeps are one set. The
ownership path keeps its tolerant parse (a non-mapping document costs a label, never a container);
`strict=True` is what a REMOVAL decision uses.

Everything INDETERMINATE refuses the transition BEFORE any removal, per the helper's own doctrine —
including an EMPTY selection, which is the value the old expression produced: an unparseable
document, a document that is not a Compose mapping, a `services` block that is not a mapping, or a
render that declares no service at all. The refusal names `ciu down`/`ciu clean` as the explicit
uninstall.

Witnesses (`tests/tests/test_ciu_249_mode_record.py`, `tests/tests/test_ciu_256_mode_selection.py`):
the fixture now carries the REAL model shape (phase entries, no top-level `services`) and the stack's
compose carries real services, so the assertion pins the ENGINE's argument instead of an injected
value; the base+overlay union; the HONEST ORDERING, which was ungated before (a non-empty selection
whenever the render has services, AND a removed set DISJOINT from the services compose reported
healthy — modelled without a daemon, because the old recorder could not tell a legitimate removal
from this defect); the empty render's refusal; and the derivation's own refusals. Both
controlled-wrong arms go RED: the released call site restored fails five witnesses, and the
derivation neutered to `set()` fails all four positive ones (removed = `{configurator, installer,
wordpress}` — every container, the wp-aio symptom).

Acceptance still open: a real `--mode` integration run to its receipt (live Docker, which this
package did not run), and the recovery of a `mode-record.json` falsified by a 7.30.0 run — now
documented in `CHANGES.md`'s Adoption/Migration Notes (`ciu clean` clears it; `ciu down` keeps it by
design).


## CIU-257 — a NATIVE install adopts ANOTHER project's physical root and identity

**Status: FIXED-gating 2026-12-18 — `0bd1b13e6` on `origin/main`**, merged as `b1fa4426a` (PKG-14,
"ONE root-identity rule — CIU-257 + CIU-247 enumeration face"): a devcontainer-origin label answers
only for a root it CONTAINS. **This line said OPEN until 2026-12-23** — the index row said
FIXED-gating and the body never followed. (Filed 2026-12-18 by the `wp-aio` project controller,
measured on the HOST.)
**Severity: High for any native/standalone install** — it is silent and it corrupts identity
instead of failing.

### Measured

A documented install, run natively on the host from `/srv/wp-aio-instance`
(`python3 get.py install --version wp-aio-v0.1.2 --variant py313`, uid 0, system scope),
then the documented `cd /srv/wp-aio-instance/stack && ./ciu env generate`, wrote:

```
REPO_ROOT="/srv/wp-aio-instance/stack"
PHYSICAL_REPO_ROOT="/home/vb/volkb79-2/vbpub"      <- ANOTHER project's repo
INSTANCE_ID="cmqemn"                                <- the vbpub COCKPIT's instance
DOCKER_NETWORK_INTERNAL="vbpub-cmqemn-network"      <- a RUNNING stack's network
```

Left alone this points the stack's hook bind (`{{ physical_root }}:/wp-aio:ro`) at the vbpub
source tree instead of the instance, and puts the new stack on the network of a stack that is
already up. Detection was by reading `ciu.env` immediately after `env generate`, before any
container started.

### Cause

`/srv` is not in the host's mount table (`grep /srv /proc/self/mountinfo` matches only
`/srv/mdt-cockpit-cow` and `/srv/devcontainers-cow`), so `_physical_root_from_mountinfo` yields
`None` for `/srv/wp-aio-instance/stack`. `_detect_physical_repo_root` then takes its contract-2
fallback:

```python
result = subprocess.run(
    ["docker", "ps", "--format", "{{.Label \"devcontainer.local_folder\"}}"], ...)
```

That label describes **this container's origin, not `repo_root`** — the function's own docstring
says so: *"it is a same-value-for-every-repo_root fallback"*. On this host it returns
`/home/vb/volkb79-2/vbpub`, the folder the vbpub devcontainer was started from, and it returns
that for ANY `repo_root` asked about. The subsequent `_compute_network_name(physical_root)` then
derives the instance id and network FROM that wrong path, so the corruption propagates.

The comment above the fallback calls it *"existing devcontainer-origin behavior, kept only for
parity with pre-existing behavior when mountinfo is unavailable"* — i.e. it was knowingly
approximate, and a native install is precisely the case where it is wrong.

### Why it matters beyond this one install

The estate's own contract says a standalone root must run where it is placed: a bundle install
(`get.py`) is the supported consumer path, and it must work *out of the box wherever it is
placed*. Today it silently adopts the identity of whichever devcontainer the Docker daemon
happens to report last. Two consequences:

1. **Cross-project contamination on shared hosts.** Any host running both a devcontainer and a
   native install leaks the devcontainer's path into the native root.
2. **Network collisions.** `_compute_network_name` derives `DOCKER_NETWORK_INTERNAL` from that
   path, so a native install can be told to use a network another stack already owns.

### Workaround used (and its limits)

An explicit `PHYSICAL_REPO_ROOT=/srv/wp-aio-instance/stack` wins whenever mountinfo yields
nothing (SPEC S2.7: *"absent it we have no basis to override the explicit env"*), so pinning it
per invocation is a correct workaround, and it corrected the identity here
(`INSTANCE_ID=m4s002`, `stack-m4s002-network`). But it must be passed on EVERY ciu invocation
that derives or reads identity, including the ones `bootstrap.sh` runs, so it is not a fix an
ordinary operator should have to discover.

### Fix direction

The fallback must not answer for a `repo_root` it cannot speak about. Options, in preference
order:

1. **Use the mountinfo answer or refuse**: when mountinfo yields nothing AND the daemon's
   devcontainer label is not an ancestor of `repo_root`, return `repo_root` itself (the
   documented native-host identity, SPEC S1.9: *"on native host PHYSICAL_REPO_ROOT ==
   REPO_ROOT"*). The label's only legitimate use is when it IS this `repo_root`'s ancestor.
2. Keep the label probe but constrain it: accept it only if it is a real ancestor of `repo_root`
   (a container whose origin folder contains this root), else fall through to (1).
3. If neither can be established, FAIL with a message naming `PHYSICAL_REPO_ROOT` as the
   override — never silently adopt a path from another project.

Acceptance: install a bundle at a non-mount absolute path on a host whose daemon reports a
devcontainer origin elsewhere, run `ciu env generate` with NO environment overrides, and assert
the generated identity's `PHYSICAL_REPO_ROOT` is that install root and its `INSTANCE_ID` is
derived from it (not a sibling project's), with the network name matching the derived id.

## WPA-6 — the published router name is a FIXED literal, so instances COLLIDE on a shared edge

**Status:** OPEN (filed 2026-12-18 by the `wp-aio` project controller from a live production
deployment on this host). **Severity: High** — two instances on one edge make traefik refuse to
publish EITHER, which took a live site down. This is a PRODUCT defect in `wp-aio` (not ciu);
filed here because `wp-aio/ciu.compose.yml.j2` is a ciu-template file and the ticket touches the
ciu-249 mode work that publishes it.

Owner note: this belongs to `wp-aio` (my own project) — included here for the mode/edge trace.

### CORRECTION 2026-12-18T17:0xZ — the original "Defect 1" was WRONG and it CAUSED the failure

The first version of this ticket claimed a SECOND defect: that the published router declared
entrypoint `websecure` but never `tls`, so "ACME is never asked for these names", and prescribed
adding `traefik.http.routers.<n>.tls: "true"`. **Both the diagnosis and the prescription were
wrong, and applying the prescription CREATED the exact symptom the diagnosis described.**

Measured on the live edge (traefik v3.7, `websecure` = `tls: {certResolver: letsencrypt}`,
conf.d/options.yml `sniStrict: true`):

| router-level `tls` label | ACME | handshake |
|---|---|---|
| ABSENT (as shipped in 0.1.2) | `Obtaining bundled SAN certificate. domains="www.metacom-legal.com, metacom-legal.com"` -> issued in ~20 s | valid cert, SANs both names, `ssl_verify=0` |
| `tls: "true"` (what I added) | **never attempted** — zero `Obtaining`/`tlsalpn` lines for these names | `SSL alert 112 unrecognized name` |

Mechanism: a router-level `tls` block **REPLACES** the entrypoint's TLS default, and that default
is what carries `certResolver: letsencrypt`. With the label set the resolver is empty, so traefik
issued no certificate for these names and `sniStrict: true` then refused the SNI — which is
`alert 112`. So the label both suppressed issuance and caused the rejection. Removing it had the
cert issued within ~30 s with no other change and no restart of the edge.

This is exactly what the edge's own `traefik.yml` already says verbatim: *"TLS is enabled here for
ALL routers on this entrypoint: consumers do not need tls=true or certresolver labels."* I read
that comment and overrode it on a hypothesis instead of testing it. **The shipped template's TLS
behaviour is CORRECT — do not add a `tls` label to fix a missing certificate. The fix direction
below is rewritten accordingly.**

The evidence that misled me: at the time I diagnosed this, our container was ALSO carrying the
fixed literal router name (Defect 1 below), so traefik refused the router outright and could not
have issued anything regardless of labels. I attributed the missing cert to a second cause that
was never isolated. Recorded because a wrong ticket is worse than no ticket: this one shipped a
prescription that produces the failure it claims to fix.

### Defect 1 (Genuine) — the router name is a FIXED literal, so instances COLLIDE on a shared edge

`wp-aio/ciu.compose.yml.j2` (as shipped in `wp-aio-v0.1.2`) — note this block is CORRECT as
written, including the absence of a `tls` label (see the correction above):

```yaml
    labels:
      traefik.enable: "true"
      traefik.docker.network: "{{ wp_aio.ingress_network }}"
      traefik.http.routers.wp-aio-web.rule: "{{ host_rule }}"
      traefik.http.routers.wp-aio-web.entrypoints: "websecure"
      traefik.http.services.wp-aio-web.loadbalancer.server.port: "80"
```

Same block: every instance publishes `traefik.http.routers.wp-aio-web.*`. Two instances on one
edge therefore declare the SAME router name and fight over it. Measured in the edge's access log:

```text
"RouterName":"wp-aio-web@docker","ServiceAddr":"192.168.80.6:80",
"RequestHost":"wp-aio.gstammtisch.dchive.de","OriginStatus":200
```

That is one instance's container address and host, served under the router name my freshly
configured production instance also declares. Container names are already per-instance
(`wp-aio-<instance>-wordpress`), so the router/service names should be derived from the same
identity — e.g. `wp-aio-web-{{ instance_id }}` for both the router and the service.

Note this also means an operator CANNOT run two wp-aio instances on one host and expect each to
serve its own domain, which contradicts "one instance per root, a second site is a second root".

### Why it was not caught earlier

Every wp-aio instance so far was reached on the host's own name (`wp-aio.<PUBLIC_FQDN>`), and only
ONE was published at a time — so a duplicated router name was invisible. It only surfaces when a
NEW domain is pointed at the edge while another instance is still declaring the same router, which
is exactly what this validation did. There was no fixture asserting that two roots render
DIFFERENT router names.

### Fix direction (rewritten 2026-12-18 — the original step 1 was WRONG)

1. **DO NOT add a `tls` label.** The shipped block is right; adding `tls: "true"` suppresses ACME
   issuance AND causes `alert 112` (see the correction above). Do not "fix" a missing certificate
   this way.
2. Derive router AND service names from the instance identity, not a literal — the live hotfix
   uses `{{ wp_aio.container_prefix }}`, which is already per-instance (`wp-aio-<INSTANCE_ID>`).
   Accept both domains from the configured set in ONE router (the shipped `host_rule` already
   OR-joins single-parameter `Host()`s, which is required: `Host(a, b)` discards the whole router).
3. Acceptance: a fixture asserting that two roots with different `INSTANCE_ID`s render DIFFERENT
   router/service names, and that the rendered label set contains NO router-level `tls` key
   (the regression guard for the mistake above — a `.tls` label must FAIL the fixture, since its
   presence is what breaks certificate issuance on this edge). A live check: a fresh domain
   pointed at an edge answers a valid TLS handshake with SANs covering it, and the `RouterName`
   in the access log matches THIS instance.

### Workaround until released

The live `/srv/wp-aio-instance` carries the per-instance naming as a hotfix in ITS OWN
render-input `stack/ciu.compose.yml.j2` (survives `ciu up`, repo untouched). Shipping that to
consumers needs the release. The stack is healthy and serves both domains over valid TLS.

## CIU-258 — a shard count above `candidate_total` makes the campaign UNMERGEABLE, and a shard with no work reports it as an empty plan that reads like a crash

**Status:** OPEN (filed 2026-12-22 by the `ciu` project controller, MEASURED — one real shard run).
**Severity: High for any sharded ciu campaign** — it cannot fail loudly. The shards "succeed", the
merge is STRICT, and the campaign never recombines.

### Measured

Run `ciu.shard1of8` on sha `06b5beecbd4d`, base `e7024877d`, 2026-12-22T18:18:18Z → 19:02:11Z
(**43m53s**, `tester-unified:local`, observer mount present). Its own progress record
(`.assay/progress-ciu.ciu.shard1of8.jsonl`) reported:

```json
{"event":"shard","candidate_total":6,"pending_total":0,"selected_total":0,"shard_count":8,"shard_index":1}
```

`refused_total: 0` — nothing was refused; the six candidates were **already judged**, so this
shard legitimately had no work. Verdict on disk: `outcome INCONCLUSIVE`, `reason_code NO_MUTANTS`,
`exit_code 5`, which run-gate printed as `lane 'ciu.shard1of8' verdict FAIL; exit_code 5`.
Its shard store's `shard.manifest` recorded
`{"candidate_total":0,"plan_sha256":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}`.
**`e3b0c442…` is SHA256 of the EMPTY STRING** — the manifest of a shard that contributed nothing,
presented with the same field names as a real plan.

### Why it is a defect and not a caveat

The campaign design is `candidate_total ≫ shard_count`. With 6 candidates and 8 shards, **two
shards contribute nothing BY CONSTRUCTION**, and `--merge-shards 8` is **STRICT**: it refuses when
any shard store is missing rather than merging a partial set. So the campaign's own shape dooms
it, and the operator-visible sequence is: 8 shards run for most of an hour each, most report
`FAIL exit 5`, the merge refuses, and nothing anywhere says "your N was too large".

The misleading part is cost: 89% of the 43m53s was two legs unrelated to the empty slice
(baseline **1324.9 s**, one canary control attempt **1294.5 s**; the mutation phase itself was
**3.79 s**). So an operator pays an hour per shard to discover a planning error.

### Fix direction (not prescribed in detail)

1. **Refuse or warn at PLAN time:** after the baseline/plan event, if `shard_count > candidate_total`,
   say so BEFORE dispatching any candidate, naming both numbers, and name the largest N that can
   merge (N ≤ candidate_total). A warning that a specific K-of-N shard is a no-op would suffice.
2. **Make the no-work outcome self-describing:** `INCONCLUSIVE/NO_MUTANTS` on a shard that had
   `selected_total: 0` should say "nothing selected — this shard had no work", not read like a
   mutation failure. Separately, an empty plan must not be filed under `plan_sha256` without a
   marker distinguishing "no plan" from "a plan".
3. **Acceptance:** a fixture where `candidate_total = 6` and `shard_count = 8` must FAIL plan
   validation (or pass with the explicit warning above) — and must NOT produce eight silences.
4. Document the N ≤ candidate_total rule where the campaign is described, so the next controller
   does not have to measure it.

#### Addendum 2026-12-22T23:49Z — the SILENT part, measured on `assay plan` itself

The family is silent degradation, not a crash. `assay plan` (read-only, no lane command) called with
an empty diff and with a real one is indistinguishable by status:

```
assay plan ciu --request-base 06b5beecb --json      -> candidate_count 0, status "ok"
assay plan ciu --request-base ciu-v7.31.1 --json    -> candidate_count 11, status "ok"
```

A **zero-candidate plan is `status: "ok"`**. Both entries differ only in `candidate_count`,
`by_file: {}` and the two estimated-seconds fields being `0.0`. Nothing at the planning layer is
positioned to refuse a `shard_count > candidate_total` request, because planning never sees the two
numbers as a contradiction — which is why the first symptom an operator meets is eight lanes running
for ~44 min and an exit-5 verdict that reads like a mutation failure.

**Also measured the same evening, and directly useful to the next controller:** the released tag is
NOT always a usable base. `--request-base ciu-v7.31.2` reports `candidate_count 0` because PKG-19 is
already an ancestor of the tag; only `ciu-v7.31.1` (the previous release) reports 11. The same
silence covers this: an act of R2 against the tag would have exited
`INCONCLUSIVE/NO_MUTANTS` exactly like shard 1, and would have been written down as "no work to do"
rather than "wrong base". **Consider, under fix direction (1): an empty plan on a lane declaring
`base_source = "request"` should WARN with the resolved base named**, since a caller-passed base
that yields nothing is far more often a mis-specified base than a genuinely exhausted inventory.

### Where it was paid for

`/workspaces/vbpub/.controller-state/ciu/reports/R2-shard1-verdict-20261222.md` (findings A and B;
B is a separate surface: `WARNING profiling: daemon watch failed: watch returned a malformed verdict`,
which is cgprofile↔run-gate and is NOT ciu's).

## CIU-260 — an empty-stderr decode `or ""` has no test, so the failing-command message can silently drop its stderr context

**Status:** OPEN (filed 2026-12-23 by the `ciu` project controller from a **SURVIVING R2 MUTANT**, not
from reading code). Severity: low behaviourally, but it is the only survivor of the 11-candidate R2
campaign, which is what makes it worth a test rather than a shrug.

### Measured

R2 lane `ciu`, sha `4af6a7322`, base **`ciu-v7.31.1`**, `--jobs 1`, run pid 2492319, 2026-12-23T00:52Z.
Candidate index 3: `ciu/src/ciu/procutil.py`, **lineno 159**, operator `python:boolop-swap`,
`description "Or->And"`, `elapsed_seconds 1364.221`, `outcome_bucket: **survived**`,
`first_failing_test: null`. Every other candidate was killed (`BUCKETS: killed 5, survived 1`).

Lineno 159 is:

```python
        stderr_text = _decode_output(result.stderr) or ""
```

`_decode_output` (`procutil.py:42`) returns `""` for empty/absent stderr and a decoded string
otherwise, so `or ""` and its `and ""` mutant agree **only when stderr is empty**:

| stderr | `x or ""` | `x and ""` |
|---|---|---|
| `""` | `""` | `""` — identical, this is why the fixture path survives |
| `"some error"` | `"some error"` | **`""`** — the mutant DROPS the text |

Downstream, `stderr_text.splitlines()[-20:]` then yields nothing, so the `stderr:` block is omitted
from the `Command failed (exit N)` message — **the operator loses the most useful part of a failing
command's diagnostic, silently**, because the message still renders, just without its stderr section.

### Why it survived — CORRECTED 2026-12-23: there IS a test, and it is a FALSE ORACLE

My first answer to this was wrong and it was wrong in the same way the mutant was: I searched for
the LITERAL `stderr:` in the test file instead of for the BEHAVIOUR. `grep 'stderr:'` returning
nothing was not evidence that nothing asserts stderr.

**A test claiming exactly this DOES exist** — `test_error_message_contains_stderr`
(`ciu/tests/tests/test_ciu_paths_procutil.py:265`, present at the base `ciu-v7.31.1` too):

```python
run_cmd(["sh", "-c", "echo my_error_marker >&2; exit 1"], check=True)
msg = str(exc_info.value)
assert "my_error_marker" in msg
```

**It cannot fail.** `procutil.py:163` builds `cmd_str = " ".join(cmd)`, and the message always
begins `Command failed (exit N): <cmd_str>` — so the marker is rendered into the message
**unconditionally**, as part of the COMMAND, before any stderr is considered. With the stderr block
dropped the message is still:

```
Command failed (exit 1): sh -c echo my_error_marker >&2; exit 1
```

and `"my_error_marker" in msg` is **True**. Measured, not reasoned: the assertion's search target
is a substring of its own input, not a seam the product crosses.

**So the defect is TWO things:** the `or ""`/`and ""` gap has no *effective* oracle, and the test
that looks like the oracle is toothless. A test whose marker appears in the command string proves
nothing about whether the stderr SECTION was emitted.

Note the direction: this is **not** new code. Line 159 is CONTEXT in `git diff ciu-v7.31.1 HEAD --
ciu/src/ciu/procutil.py`, so the gap predates the units shipped in 7.31.2. The R2 base choice is what
made it visible — a base of `ciu-v7.31.2` measures 0 candidates and would never have reached it.

### Fix direction — the marker must NOT appear in the command string

A test that runs a failing command **with non-empty stderr** under `check=True` and asserts the
`stderr:` section is present would kill this mutant — **but only if the marker cannot also be
found in `cmd_str`.** The existing test fails exactly there, so the new one must be built so that
keeping the mutant RED is unavoidable:

- keep the marker **out of the argv entirely** — put it in a FILE's content and `cat` it to stderr
  (`sh -c 'cat ./marker.txt >&2; exit 1'`), which is the only shape where the marker text exists
  NOWHERE in `cmd_str`; OR
- assert on a shape the mutant cannot produce: `"\nstderr:\n" in msg` — the mutant emits no
  newline-prefixed `stderr:` header at all, and that literal can never appear in `cmd_str`; and
- assert the **tail bound** separately (25 lines on stderr → exactly the last 20 survive), which is
  the other half this entry is about.

**CORRECTED 2026-12-23T02:17Z — my first recommendation here was WRONG and I measured it instead of
shipping it.** I had suggested a runtime-generated marker (`sh -c 'printf %s "$0" >&2; exit 1' <marker>`)
"so the joined `cmd_str` does not contain it." **It does contain it:** `$0` arrives as an ARGV ELEMENT,
and `cmd_str = " ".join(cmd)` (`procutil.py:163`) joins argv. So that marker is in the message on BOTH
arms, and still proves nothing — the same disease as the original test, one indirection further out.
Simulated all three shapes against both arms (`or ""` vs `and ""`), measured:

| test shape | `marker in msg`, production | `marker in msg`, mutant | distinguishes? |
|---|---|---|---|
| literal marker inside `sh -c` string (the EXISTING test) | True | **True** | **no** |
| marker via `$0` / any other ARGV element (my first suggestion) | True | **True** | **no** |
| marker in a FILE's content, `cat`ed to stderr | True | **False** | **yes** |

**The rule this yields: the marker must exist NOWHERE in argv, not merely be generated at runtime.**
The `"\nstderr:\n"` header assertion distinguishes for every shape above, because that literal is
constructed inside the message and can never be joined in from argv — so asserting the HEADER is the
stronger oracle even when the marker cannot be kept out of argv.
**A green that would also pass on the mutant is not a fix — verify by reverting `or ""` to `and ""`
and watching the new test go RED.**

## CIU-261 — `ciu worktree rm --json` on the leftover-adoption path leaks the cleanup child's raw stdout; no test ever takes the branch that prevents it

**Status:** OPEN (filed 2026-12-23 by the `ciu` project controller from a **SURVIVING R2 MUTANT**, not
from reading code). Severity: **moderate** — it corrupts the single-document JSON contract on a verb
whose `--json` output a consumer parses, and it also drops the child timeout. It is the SECOND
survivor of the 11-candidate R2 campaign (CIU-260 is the first).

**My first draft of this entry was WRONG twice and both corrections are kept below:** I claimed
"no test observes the kwarg" (they do — `_clean_returns` records it and arm 2 asserts on it), and
then "the test stubs the seam" (it does not; it drives the real call and observes it correctly). The
truth is narrower and more useful: **the suite exercises only the branch where both mutation arms
compute the same value.**

### Measured

R2 lane `ciu`, sha `4af6a7322`, base **`ciu-v7.31.1`**, `--jobs 1`, 2026-12-23T01:59Z.
Candidate index 9: `ciu/src/ciu/worktree.py`, **lineno 8975**, operator `python:bool-const-flip`,
`description "True->False"`, `elapsed_seconds 1323.906`, `outcome_bucket: **survived**`,
`first_failing_test: null`, `tests_completed 7319`, `execution_mode: full`.

Lineno 8975 is the kwarg expansion in the leftover-adoption clean call:

```python
8970-            rc = _clean_with_primary_identity(
8971-                Path(clean_plan["primary_ciu_root"]),
8972-                clean_plan["instance_id"],
8973-                expected_checkout=Path(clean_plan["expected_checkout"]),
8974-                yes=yes,
8975-                **({"json_output": True} if _json_output else {}),
8976-            )
```

The `True->False` flip makes the mapping `{"json_output": False}`, so **`--json` is silently dropped
on this path only** (the dry-run path `_clean_in` is a DIFFERENT function and is unaffected).

### What the mutant actually does — traced, not inferred

`_clean_with_primary_identity` (`worktree.py:7535-7560`) forwards `json_output` to
`_run_cleanup_child` (`:2238`), whose whole purpose is stated in its first line: *"Run a cleanup child
while preserving the single-document JSON stdout contract."* Its body:

```python
2242-    if not json_output:
2243-        return subprocess.run(argv, cwd=str(cwd), env=env, check=False).returncode
```

With `json_output=False` the child runs **inheriting the parent's stdout**, so the cleanup child's raw
output goes straight to the caller's stdout — mixed into the JSON document `worktree rm --json` is
printing. With the real value (`True`) the child's stdout is CAPTURED and redirected to **stderr**
(`:2256-2259`), which is exactly what keeps the document parseable.

**Second consequence, same flip:** the JSON arm wraps the child in a timeout
(`_CLEANUP_CHILD_TIMEOUT_SECONDS`, `:2246`) and synthesises a result on `TimeoutExpired`
(`:2248-2255`). The `if not json_output` arm has **no timeout at all**, so the mutant also makes this
path unbounded.

### Why it survived — the suite DOES track this kwarg; it just never exercises the `True` branch

**The seam is recorded faithfully**, which is why this is a coverage gap and not a false oracle. The
shared test helper `_clean_returns` (`test_ciu_worktree.py:9417`) stands in for
`ciu clean --identity` and **appends the kwargs it receives**, `json_output` included:

```python
def clean(primary_ciu_root, instance_id, *, expected_checkout, yes, json_output=False):
    calls.append({..., "yes": yes, "json_output": json_output})
```

PKG-19's own arm-2 test, `test_leftover_adoption_cleans_by_identity_then_releases_the_lease`
(`:9713`), drives the real `remove_document` through the leftover path and **asserts on exactly that
record** (`:9739-9745`), including `"json_output": False` at `:9744`.

**That assertion is sound, and it is also the reason the mutant lives.** `remove_document` is called at
`:9734` WITHOUT `json_output`, so the production arm and the mutant arm compute the SAME value
(`{}` for the `_json_output=False` case, because the ternary returns the empty mapping on both). Measured:

| `_json_output` | production | mutant | differ? |
|---|---|---|---|
| `False` | `{}` | `{}` | **no** |
| `True` | `{"json_output": True}` | `{"json_output": False}` | **yes** |

So the mutant diverges **only** when `_json_output` is truthy — and no leftover-adoption test ever
passes `json_output=True`. The two calls in the whole suite that do pass it are
`test_ciu_191_worktree_rm_foreign_identity.py:599` (the DRY-RUN path, `_clean_in`, a different
function) and `test_ciu_worktree.py:6834` (a failure path that stubs `_clean_in` at `:6800`). Neither
reaches line 8975 with a truthy flag.

**The lesson is narrower than "the test stubs the seam": the test observes the kwarg correctly and
still cannot see the bug, because it only ever exercises the one branch where both arms agree.**
A mutation at a ternary's TRUE arm needs a test that takes the true arm.

### Fix direction

The simplest sufficient fix is a near-copy of the arm-2 test that DOES pass the flag: drive
`remove_document(..., yes=True, json_output=True, discard_changes=...)` through the leftover path and
assert `_clean_returns`'s recorded call carries `"json_output": True`. That kills the mutant outright
(the false arm records `False`, the assertion fails).

**Slightly better, and it pins the behaviour rather than the wiring:** assert the OBSERVABLE contract
— capture stdout around that same call and assert it parses as exactly ONE JSON document, with the
cleanup child's chatter on stderr. That covers the stderr redirect at `_run_cleanup_child:2256-2259`,
which is what the docstring actually promises, and would also catch a future regression that keeps the
kwarg right but loses the redirect.

Note the timeout half: the `if not json_output` arm (`:2242-2243`) has NO timeout, so a test that
drives the true branch also pins that the child stays bounded (`_CLEANUP_CHILD_TIMEOUT_SECONDS`).

**CORRECTED 2026-12-23T02:18Z — "also pins" was WRONG; the timeout needs its OWN assertion.**
I simulated a consumer that counts JSON documents on stdout, on both arms: production yields **1**
document; the mutant yields **NOT PARSEABLE** (the child's chatter precedes the document). The
stdout-parse assertion therefore covers the kwarg AND the redirect — a future bug that keeps the kwarg
right but writes captured stdout back to `sys.stdout` produces the *same* unparseable observation, so
one test catches both. **But it does NOT see the timeout at all:** a regression that keeps capture and
correct stdout while dropping `timeout=_CLEANUP_CHILD_TIMEOUT_SECONDS` leaves stdout a clean single
document and the test green. So the package owes TWO assertions, and the second must be a recorded
`run_cmd` call carrying `timeout == worktree._CLEANUP_CHILD_TIMEOUT_SECONDS` (the existing
`test_json_cleanup_child_keeps_prose_off_stdout` at `test_ciu_worktree.py:4857-4861` already asserts
this shape at the `_run_cleanup_child` level; the new test must assert it on the LEFTOVER path, where
the mutant's `False` arm picks the untimed `subprocess.run` instead).

**Verify RED:** change 8975's `if _json_output` to a literal `False` and watch the new test fail.
Do NOT verify by deleting the kwarg — that changes two things at once.
