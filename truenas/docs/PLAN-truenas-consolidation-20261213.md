# TrueNAS consolidation — "truenas-unchained" (PROPOSAL, 2026-12-13)

Status: proposal for operator decisions. No code moved, no commits.
Worktree: `.worktrees/truenas-20261213_065236-unchained`, branch
`truenas-20261213_065236-unchained`, base `777a7d375` (main).

## 0. Goal as asked

1. One top-level directory `/truenas` holding every TrueNAS-specific thing.
2. `scripts/truenas` becomes the subprojects of **truenas-unchained** and moves below `/truenas`.
3. The matured `vm-lab/` tool is adopted **completely** for every TrueNAS VM
   (including the CoW path options); hand-owned QEMU launchers in TrueNAS work are deleted
   or reduced to a vm-lab profile front.
4. For each external interaction, decide *in place* what is generic/reusable (stays
   where it is) and what is TrueNAS-specific (moves below `/truenas`).

## 1. What exists today (measured)

| Path | Content | Size / status |
|---|---|---|
| `truenas/tnt` | Product: TUI + CLI for vanilla TrueNAS v27 (v28 read-only verifier). 91 py files (src+tests), VERSION 0.4.2, released 2026-11-07, tags `tnt-v0.1.0`..`v0.4.2`, cmru project id `tnt`, lanes r0-r1 + ux-focused (+ opt-in live-v27/live-update, assay r2) | 13M tracked |
| `scripts/truenas` | 690 tracked files, 9.0M tracked (2.4G on disk incl. gitignored artifacts). VERSION 0.1.0. 21 registered lanes. Not a cmru release project (no `cmru.orchestration.toml` entry) | see below |
| `scripts/truenas/boot-pool-patch` | Exact-build middleware patch (Path A `boot-pool/user-data`, Path B `boot-disk-data`), 6 build adapters (v27 RC.1, v27 nightly ×2, v28 nightly ×3), `supported-builds.json`, acceptance harness (`live_*.py`, `accept.py`, remote lanes), matrix | 4.9M |
| `scripts/truenas/golden-iso` | step1 (configures source VM, starts **its own QEMU**), step2 (builds restore ISO), step3 (post-restore preseed), `qmp.py` (own QMP driver), credentials sidecar | 2.4G on disk (artifacts: golden `.raw.zst`, 7 restore-ISO hashes, secret sidecar) |
| `scripts/truenas/vanilla-iso-patcher` | Own cli-extended surface; upstream ISO download/patch (needs root, TN-01) | 1.1M |
| `scripts/truenas/{truenas-api.py,install-vm.py,truenas_api_client.py}` | Generic API client + VM lifecycle CLIs, **being retired into tnt** (TN-02 → TNT-60/61) | 2.0M* |
| `scripts/truenas/tcg_vm.py` | 333-line **vm-lab profile front** (TrueNAS `VmProfile`, state dir via resolver) — already generic launcher underneath | — |
| `scripts/truenas/accept-update-survival.py` | CLI shim for the survival acceptance | — |
| `scripts/truenas/repo_paths_access.py` | 574-line cowtree resolver shim | — |
| `scripts/truenas/docs` | 5.2M: DESIGN-GUIDE, CONSUMERS, OVERVIEW, UPDATE-AND-DRIFT, RESEARCH-tui (prior art for tnt), TRUENAS-MANIFEST (Opus manifest), acceptance-results/evidence | — |

## 2. Decision rule for "what it interacts with"

> **Generic / reusable by another product → stays in the owning tool, with the TrueNAS
> profile/corpus as *data* passed in. TrueNAS-only semantics → moves below `truenas/`.**
> A thing stays where it is only if a second consumer exists or is intended in the
> documented plan; "it happens to have been written for TrueNAS" is not a reason to
> keep it in a shared tool, and "it is TrueNAS data" is not a reason to bury it inside
> a shared tool.

Test used per item: (a) does another project use it already; (b) is the TrueNAS part
data (corpus, profile values) or logic; (c) which component's contract does it change?

## 3. Item-by-item disposition (current "what it interacts with")

| Interaction | What is generic | What is TrueNAS-specific | Proposal |
|---|---|---|---|
| **vm-lab** (`vm-lab/`) | The whole launcher (`vm_lab.core` profiles/lifecycle/CoW disks, `console`, `text`, `cli`), profile front mechanism | `scripts/truenas/tcg_vm.py` front + `tests/test_tcg_vm.py` (1,419 lines) + front's TrueNAS defaults (state labels `org.vbpub.truenas.*`, `TRUENAS_TCG_IMAGE`, ports 2222/8443, 3 GiB/2 CPU) | **Front moves to `truenas/unchained/tools/tcg_vm.py`**; imports `vm_lab` as any consumer. vm-lab keeps its two deliberate TrueNAS traces (KNOWN_VM_LABELS + historical lock file name) — they are cross-profile *data about existing guests*, not TrueNAS code. |
| **vm-lab** CoW | cowtree resolver + `--state-dir` contract; plain vs CoW per project; raw-reflink / qcow2-overlay rules | Which folder is the TrueNAS project's (`{project}/vm-lab` with project `scripts/truenas`, and `truenas/tnt`) | **One owner for both** (see §6): `truenas/unchained` owns the TrueNAS test VMs; tnt reads base images but owns no VM state. |
| **pwmcp** | `web_console_session.py` (generic browser-console daemon: Netcup SCP, Proxmox noVNC), `pwmcp.contract.json` pin relationship, OCR sidecar design | `truenas_rpc.py`, `truenas_vm_console_capture.py`, `WEB-CONSOLES.md` (TrueNAS SPICE section), corpus `tests/corpus/console/truenas-27-vanilla/`, glyphgrid TrueNAS font atlases (`atlas=truenas-27`) | **Split.** *Move* `truenas_rpc.py`, `truenas_vm_console_capture.py`, TrueNAS SPICE part of WEB-CONSOLES, the truenas corpus + its tests. *Keep in pwmcp* the generic session daemon, the web-console measurements for non-TrueNAS consoles (Proxmox/Netcup — they are generic), and the **glyphgrid atlas machinery** (generic, multi-corpus by design; the TrueNAS ISO is one input). Question for the operator: the OCR phase-2 design doc and GLYPHGRID-FINDINGS quote TrueNAS corpora — stay as pwmcp reference with pointers, or move? |
| **pwmcp glyphgrid/fonts** | Font atlas builder, alias sets, benches — generic | TrueNAS ISO as font source; TrueNAS per-corpus numbers | **Keep builder in pwmcp**; optionally copy per-corpus number docs to `truenas/` if they are evidence rather than pwmcp design. Corpus itself has a standing "public, agnostic, anonymous sources may be committed" rule (pwmcp backlog 2026-11-03) — moving it moves that rule's home. |
| **scripts/netcup** | Netcup provider control (power, ISO attach/detach, snapshot/rollback), generic restore-ISO controller | The TrueNAS golden restore ISO + TrueNAS SSH/boot-pool verification as *one consumer profile* | **stays in netcup**. It already consumes the golden ISO by explicit path and models the restore as a route. Update its path references. No TrueNAS logic of its own. |
| **scripts/debian-rollback** | Its own rollback product, generic `install-btrfs.sh`, VM tooling plans | References to `scripts/truenas/tcg_vm.py` as the pattern donor, and D15 ("the TrueNAS launcher becomes a general tool in its own directory") | **stays**; D15 is *already satisfied* (vm-lab is the general tool). Update references only. |
| **mdt-cockpit** | Host/CoW platform docs (`BTRFS-COW-OPTIONS.md` §7.1 is a *proposal* naming `scripts/truenas` and `${MDT_COW_ROOT}/shared/truenas/...`) | The §7.1 content itself is TrueNAS storage-layout advice | **stays as platform doc**, but §7.1 should be rewritten as "consumer `truenas`" and its proposal reconciled with vm-lab (it predates vm-lab; e.g. `runner.json` st_dev pinning is superseded by vm-lab `state_identity`). |
| **cmru** | Release engine | Only `[orchestration.project.tnt]` (`config = "truenas/tnt/cmru.toml"`); the *comment* about `truenas_api_client` | **stays**; update the path if tnt moves (proposal: tnt does **not** move — see §7). |
| **run-gate / tool backlogs** | The engines | 21 lane argv with `{worktree}/scripts/truenas`, RG-122 tnt finding, TN-15 pin guard | **stays**; lane argv paths are rewritten in the move package. |
| **`truenas/tnt/docs/prior-art/`** | — | Old tool (`truenas-vm.py`, its own design guide) | **stays (tnt prior art)**. It is tnt's provenance; TN-02's deletion does not apply. |
| **`docs/VM files` (AGENTS.md §Directory conventions)** | Estate rules | "Path standard status" paragraph names `truenas/tnt` | **text edit only.** |

## 4. Target layout (proposal)

```
truenas/
├── README.md                        # umbrella: what lives here, owner of which VM, gates
├── AGENTS.md                        # optional; project-specific constraints if needed
├── tnt/                             # UNCHANGED product (stays where it is today)
│   ├── src/… tests/… docs/… vm-lab/ (remove; see §6)
│   └── cmru.toml, run-gate.toml, assay.toml
└── unchained/                       # what `scripts/truenas` becomes
    ├── README.md                    # was scripts/truenas/README.md
    ├── VERSION                      # 0.1.0 seed (no cmru project yet; unchanged)
    ├── run-gate.toml                # 21 lanes, argv rewritten
    ├── KNOWN_ISSUES_TODO_BACKLOG.md  # TN-NN, IDs unchanged
    ├── TODO.md
    ├── boot-pool-patch/             # unchanged content + ${...} path refs
    ├── golden-iso/                  # step1 rebased onto vm-lab (§5), artifacts moved out (§6)
    ├── vanilla-iso-patcher/         # unchanged; own cli-extended surface
    ├── tools/                       # <- the remaining shared TrueNAS scripts
    │   ├── tcg_vm.py                # vm-lab profile front (was scripts/truenas/tcg_vm.py)
    │   ├── repo_paths_access.py
    │   ├── accept-update-survival.py
    │   └── api/                     # truenas-api.py, install-vm.py, truenas_api_client.py
    │                                #   (deleted when TN-02 lands; keep until then)
    ├── docs/                        # was scripts/truenas/docs (acceptance-results/evidence stay)
    ├── tests/
    └── vm-lab/                      # THE TrueNAS VM state folder (committed placeholder)
```

Consolidations:
- `truenas/tnt` stays (product identity, tags, cmru id, gates, docs links).
- `scripts/truenas` → `truenas/unchained` by `git mv` (history follows).
- `trueNAS/vm-lab` (one folder) replaces `scripts/truenas/vm-lab` and `truenas/tnt/vm-lab`.
  Owner: `truenas/unchained`. A tnt live acceptance references tnt's test VMs by
  explicit path (rule: "one owning project; another may reference by path, never a copy").
- `truenas/docs/PLAN-*.md` (this file) = umbrella-level plan home.

## 5. Adopting vm-lab completely: the concrete gaps

`tcg_vm.py` is already a vm-lab front, so "handrolled VM solution" means **golden-iso**:

| Handrolled today (golden-iso) | vm-lab equivalent | Gap / decision needed |
|---|---|---|
| step1 builds its own `qemu-system-x86_64` argv, `Popen`, serial log, wait/shutdown (`start_source_vm`, ~lines 564-620) | `vm-lab start/resume/stop/status/console serial` | **Network:** step1 binds host loopback `hostfwd=tcp:127.0.0.1:2222-:22` + `:8443-:443` and drives SSH/API from the host. vm-lab **never publishes** forwards (DESIGN-GUIDE "Forwards are not published"; a consumer needing host exposure is "a separately reviewed change"). Without a decision, step1 cannot adopt vm-lab. Options: **(a)** add reviewed `--publish` (or a `--host-forward` mode) to vm-lab and accept the exposure rule; **(b)** keep step1's own host-side forwards; **(c)** have the driver run inside a container on vm-lab's network. **D3 = operator decision.** |
| golden `.raw.zst` + secret sidecar in `golden-iso/artifacts` (2.4G on disk) | `vm-lab disk promote` → `downloads/vm-images/<name>.raw` + `.sha256` (cowtree `vm-images`, zstd) | Goldens are **secret-bearing** (baked admin pw/key per capture). `downloads/` is the shared, read-only-after-creation folder — secrets must not enter it. Needs a deliberate rule: image into `vm-images`, sidecar stays in `truenas/unchained/vm-lab/<golden>/` or a private mode-0600 dir; step1's "sidecar beside the image" must be changed (mdt-cockpit BTRFS-COW-OPTIONS §7.1 already asks for exactly this change). |
| `golden-iso/vm/` (default state folder beside sources) | resolver `vm-lab` entry (project `truenas/unchained`) | Rewrite default; committed placeholder must exist. |
| `golden-iso/qmp.py` (own QMP client; `status/powerdown/quit/screenshot/key/type`) | `vm-lab console screendump/sendkey/type/reset`, `stop/force-stop` | Feasible; note vm-lab has no QMP `quit` (use `force-stop`) and saves `PPM` not `PNG`. Delete `qmp.py` only after the publish decision, because it addresses the host loopback QMP socket today. |
| `scripts/truenas/tests/test_tcg_vm.py` (1,419 lines) | front tests move with the front; `vm-lab` keeps its own lanes | Keep the front tests (they are TrueNAS-profile assertions); no rewrite beyond import paths. |
| boot-pool-patch acceptance `live_*.py` | — | **No local QEMU**: they drive remote TrueNAS hosts over SSH (the TCG check runs inside the guest). Not affected by adoption; only path refs (`{worktree}/scripts/truenas`) and TN-16's bundle-member freeze (v27/README.md bytes) need care. |

Also note vm-lab's own state: never released (VML-BL-03), QEMU image never built
(VML-BL-06), no guest ever booted (unit suite with fakes). "Adopt completely" makes the
first live start a joint acceptance — plan a live lane that proves one TrueNAS guest
start/stop/console through vm-lab before deleting golden-iso's QEMU path.

## 6. VM state / CoW migration (measured facts)

- `cowtree.toml` declares `vm-lab` as `{project}/vm-lab` with `cow = "{project}/vm-lab"`,
  compression `zstd`; the resolver currently answers:
  `--project truenas/tnt` → `truenas/tnt/vm-lab` (placeholder only),
  `--project scripts/truenas` → `scripts/truenas/vm-lab` (placeholder only),
  `--project truenas` → `truenas/vm-lab` (does not exist yet; will, after the move).
- Real VM data today is in **`$MDT_COW_ROOT/vbpub/vm-lab/main/`** (2.7G, e.g. `mounttrace`)
  and `$MDT_COW_ROOT/vbpub/scripts/debian-rollback/vm-lab` (26G, another consumer).
  `$MDT_COW_ROOT/vbpub/scripts/truenas` does **not** exist — so there is *no live
  TrueNAS VM state on this host right now*; the only TrueNAS large artifact is the ISO
  in `downloads/iso`. Migration of VM state is therefore **pre-emptive**, not a data move,
  except `golden-iso/artifacts` (main checkout, untracked, 2.4G, includes secrets).
- Worktree clones: `cowtree.toml` has no TruNAS project entry with CoW yet; the worktree
  shares the main checkout's CoW area by `repo` key, so one entry per consumer is enough.
  A gitignored folder is cloned only if its path is **tracked** (committed placeholder),
  so the placeholders must be committed before the first VM is created in the new place.
- Also `$MDT_COW_ROOT/vbpub/scripts/` exists as a *real* dir today (only
  `debian-rollback`); after the move, `scripts/truenas` disappears — do not leave a
  dangling CoW subvolume behind (check before/after with `find`).

## 7. Naming decisions (D1, D2)

| # | Decision | Recommendation |
|---|---|---|
| D1 | Umbrella directory / project name: `truenas-unchained` or `unchained` | **`truenas/unchained`** directory, backlog IDs stay `TN-NN`. cmru project id (if any) `truenas-unchained`; runs `run-gate` as today. |
| D2 | Keep `tnt` name and `tnt-v*` tags, or rename to `truenas-tnt` / `truenas-tui` | **Keep `tnt`.** Tags, cmru id, GitHub release names and every install doc depend on it; a rename buys nothing and breaks consumers. |
| D3 | golden-iso network model (see §5) | Needs the operator: publish support in vm-lab vs keep step1's host forwards. |
| D4 | pwmcp split boundary for corpus/atlas design docs | Recommend: corpus + atomizers move; atlas *machinery + design docs* stay in pwmcp; per-corpus evidence docs may move with the corpus. |
| D5 | Does `truenas/unchained` become a cmru release project (it has a VERSION 0.1.0 but no registration)? | Out of scope; keep as now (run-gate only) unless asked. |

## 8. Risks / traps found

1. **RG-122 / P3b lane path coupling**: 21 lane argv hardcode `{worktree}/scripts/truenas`;
   they must be rewritten in the move commit or 21 lanes go red (and the test-bundle
   scan at `golden-iso/tests/test_credentials.py:177,198` runs `git ls-files` on `scripts/truenas`).
   > `grep -rll "scripts/truenas"` in-tree: 35 files (excluding acceptance-results/evidence);
   > repo-wide 93 files.
2. **TN-16 digest freeze**: `boot-pool-patch/v27/README.md` is a *member* of the RC.1
   install bundle and its bytes are digest-frozen (`9d96a3ae…0409`). Any path-word
   edit in that file re-breaks the digest — the last such sweep did (`d8deaa1f9`). Move
   commit must not touch bundle-member bytes (paths written *outside* members are fine).
3. **AGENTS.md §VM files**: path standard paragraph names `truenas/tnt` and
   `scripts/truenas`; the placeholder rule ("commit the placeholder before the first
   VM") applies to `truenas/vm-lab` and `truenas/unchained/vm-lab`.
4. **CoW not built for `truenas/`**: resolver falls back to plain path, no error. Fine,
   but a CoW provision of `truenas/unchained/vm-lab` should be an explicit step in the
   adoption package (`repo-path vm-lab --project truenas/unchained --provision`).
5. **Golden secrecy**: `golden-iso/artifacts/*.secrets.toml` is untracked but on disk;
   never `git add -f`, never into `downloads/`. Verify with `git check-ignore`.
6. **Windows/pycache in tree**: `vanilla-iso-patcher/windows`, `__pycache__`, `.venv`,
   `.env` are ignored/untracked; `git mv` operates only on tracked files, so ignore
   leftovers when counting (690 tracked files, not 2.4G).
7. **`scripts/truenas`'s `repo_paths_access.py` hardcodes `PROJECT = "scripts/truenas"`**
   and is imported by five tools (tcg_vm, qmp, step1, upstream, tests). One-line change,
   but the resolver's answer differs, so all defaults move in the same commit.
8. **Reference churn** (all must be updated in one package): AGENTS.md, cowtree.toml
   (comment only; no new entry needed), vm-lab docs (6 refs), scripts/netcup docs (6),
   pwmcp corpus README, debian-rollback docs (4), mdt-cockpit BTRFS-COW §7.1 + MDT-044,
   run-gate lanes, tnt docs (CONSUMERS/LIVE-TESTING/ACTION-MATRIX provenance), and
   `docs/plan-cleanup.md` (historical; do not rewrite history — add a "moved on
   2026-…" note).

## 9. Package breakdown (each independently reviewable, same worktree, sequential)

| Pkg | Content | Gate |
|---|---|---|
| P0 | This plan + operator decisions D1-D5 | none |
| P1 | Skeleton `truenas/README.md`, `git mv scripts/truenas → truenas/unchained`, path rewrites (21 lanes, 35 in-tree refs, `repo_paths_access.PROJECT`), no content edits | scripts/truenas lanes (`unit`, `unit-boot-pool-patch`) rewritten and green on the moved tree; tnt lanes untouched (green) |
| P2 | VM consolidation: one `truenas/vm-lab` placeholder + `truenas/unchained/vm-lab`, CoW entry/`--provision`, delete `truenas/tnt/vm-lab` and `scripts/truenas/vm-lab` leftovers; tnt docs point at the owner by path | `tests/test_repo_paths_access.py`, `tests/test_tcg_vm.py`, tnt `tnt-_paths` tests |
| P3 | **golden-iso onto vm-lab** (needs D3): step1 via `vm-lab start/console serial/stop`, goldens via `vm-lab disk promote`, sidecar rule, `qmp.py` deletion | golden-iso unit lanes + one live acceptance on a host (operator-run) |
| P4 | **pwmcp split** (needs D4): move `truenas_rpc.py`, `truenas_vm_console_capture.py`, TrueNAS SPICE doc, corpus + `tests/test_truenas_rpc_tls.py`/`test_console_corpus.py` truenas part to `truenas/unchained/pwmcp-tools/`; pwmcp keeps generic daemon + atlas builder | pwmcp lanes (`r0-r1`), new truenas lane for moved tests |
| P5 | Docs: AGENTS.md, umbrella README, consumer paths in netcup/debian-rollback/mdt-cockpit, CHANGES for each touched project | all touched projects' lanes + docs tests |
| P6 (separate series) | TN-02: delete `truenas-api.py` / `install-vm.py` / `truenas_api_client.py` after tnt's TNT-60/61 ports land | tnt lanes + scripts/truenas unit |

Sequencing note: P1 and P2 are churn only; P3/P4 are behaviour-adopting and deserve
their own reviews. If the operator prefers a smaller first landing, **P1 alone is
safe** (paths only) and the rest follow as packages on the same branch.

## 10. Open questions for the operator

1. **D3**: golden-iso needs host-reachable SSH/API. Add reviewed publish support to
   vm-lab (and relax the "forwards are not published" rule for this consumer), or keep
   step1's host-side forwards and adopt vm-lab only for the golden *runtime*?
2. **D4**: does the TrueNAS OCR corpus + glyphgrid number docs move to `truenas/`, or
   stay in pwmcp as multi-corpus evidence?
3. Should `truenas/tnt` also move under the umbrella physically (it already is: `truenas/tnt`)
   or be renamed `truenas/tui`? (Recommend: keep `tnt`.)
4. Is `truenas/unchained/` intended to become a cmru release project, or stay run-gate-only?
5. Anything in `scripts/truenas/docs/evidence/` (5.2M) that must not move (host-specific
   paths, TN-10)?
