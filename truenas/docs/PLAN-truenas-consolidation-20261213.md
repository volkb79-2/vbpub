# TrueNAS consolidation — "truenas-unchained" (ACCEPTED, 2026-12-13)

Status: design accepted; P1 layout move implemented 2026-12-13.
Worktree: `.worktrees/truenas-20261213_065236-unchained`, branch
`truenas-20261213_065236-unchained`, base `777a7d375` (main), merged
`origin/main` at `9f4aa2203` on 2026-12-13.

## 0. Goal as asked

1. One top-level directory `/truenas` holding every TrueNAS-specific thing.
2. The former `scripts/`-resident TrueNAS project becomes the subprojects of **truenas-unchained** at `truenas/unchained`.
3. The matured `vm-lab/` tool is adopted **completely** for every TrueNAS VM
   (including the CoW path options); hand-owned QEMU launchers in TrueNAS work are deleted
   or reduced to a vm-lab profile front.
4. For each external interaction, decide *in place* what is generic/reusable (stays
   where it is) and what is TrueNAS-specific (moves below `/truenas`).

## 1. What exists today (measured)

| Path | Content | Size / status |
|---|---|---|
| `truenas/tnt` | Product: TUI + CLI for vanilla TrueNAS v27 (v28 read-only verifier). 91 py files (src+tests), VERSION 0.4.2, released 2026-11-07, tags `tnt-v0.1.0`..`v0.4.2`, cmru project id `tnt`, lanes r0-r1 + ux-focused (+ opt-in live-v27/live-update, assay r2) | 13M tracked |
| `truenas/unchained` | 690 tracked files, 9.0M tracked (2.4G on disk incl. gitignored artifacts). VERSION 0.1.0. 21 registered lanes. Not a cmru release project (no `cmru.orchestration.toml` entry) | see below |
| `truenas/unchained/boot-pool-patch` | Exact-build middleware patch (Path A `boot-pool/user-data`, Path B `boot-disk-data`), 6 build adapters (v27 RC.1, v27 nightly ×2, v28 nightly ×3), `supported-builds.json`, acceptance harness (`live_*.py`, `accept.py`, remote lanes), matrix | 4.9M |
| `truenas/unchained/golden-iso` | step1 (configures source VM, starts **its own QEMU**), step2 (builds restore ISO), step3 (post-restore preseed), `qmp.py` (own QMP driver), credentials sidecar | 2.4G on disk (artifacts: golden `.raw.zst`, 7 restore-ISO hashes, secret sidecar) |
| `truenas/unchained/vanilla-iso-patcher` | Own cli-extended surface; upstream ISO download/patch (needs root, TN-01) | 1.1M |
| `truenas/unchained/{truenas-api.py,install-vm.py,truenas_api_client.py}` | Generic API client + VM lifecycle CLIs, **being retired into tnt** (TN-02 → TNT-60/61) | 2.0M* |
| `truenas/unchained/tcg_vm.py` | 333-line **vm-lab profile front** (TrueNAS `VmProfile`, state dir via resolver) — already generic launcher underneath | — |
| `truenas/unchained/accept-update-survival.py` | CLI shim for the survival acceptance | — |
| `truenas/unchained/repo_paths_access.py` | 574-line cowtree resolver shim | — |
| `truenas/unchained/docs` | 5.2M: DESIGN-GUIDE, CONSUMERS, OVERVIEW, UPDATE-AND-DRIFT, RESEARCH-tui (prior art for tnt), TRUENAS-MANIFEST (Opus manifest), acceptance-results/evidence | — |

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
| **vm-lab** (`vm-lab/`) | The whole launcher (`vm_lab.core` profiles/lifecycle/CoW disks, `console`, `text`, `cli`), profile front mechanism | `truenas/unchained/tcg_vm.py` front + `tests/test_tcg_vm.py` (1,419 lines) + front's TrueNAS defaults (state labels `org.vbpub.truenas.*`, `TRUENAS_TCG_IMAGE`, ports 2222/8443, 3 GiB/2 CPU) | **Front moves to `truenas/unchained/tools/tcg_vm.py`**; imports `vm_lab` as any consumer. vm-lab keeps its two deliberate TrueNAS traces (KNOWN_VM_LABELS + historical lock file name) — they are cross-profile *data about existing guests*, not TrueNAS code. |
| **vm-lab** CoW | cowtree resolver + `--state-dir` contract; plain vs CoW per project; raw-reflink / qcow2-overlay rules | Which folder is the TrueNAS project's (`{project}/vm-lab` with project `truenas/unchained`, and `truenas/tnt`) | **One owner for both** (see §6): `truenas/unchained` owns the TrueNAS test VMs; tnt reads base images but owns no VM state. |
| **pwmcp** | `web_console_session.py` (generic browser-console daemon: Netcup SCP, Proxmox noVNC), `pwmcp.contract.json` pin relationship, OCR sidecar design | `truenas_rpc.py`, `truenas_vm_console_capture.py`, `WEB-CONSOLES.md` (TrueNAS SPICE section), corpus `tests/corpus/console/truenas-27-vanilla/`, glyphgrid TrueNAS font atlases (`atlas=truenas-27`) | **Split.** *Move* `truenas_rpc.py`, `truenas_vm_console_capture.py`, TrueNAS SPICE part of WEB-CONSOLES, the truenas corpus + its tests. *Keep in pwmcp* the generic session daemon, the web-console measurements for non-TrueNAS consoles (Proxmox/Netcup — they are generic), and the **glyphgrid atlas machinery** (generic, multi-corpus by design; the TrueNAS ISO is one input). Question for the operator: the OCR phase-2 design doc and GLYPHGRID-FINDINGS quote TrueNAS corpora — stay as pwmcp reference with pointers, or move? |
| **pwmcp glyphgrid/fonts** | Font atlas builder, alias sets, benches — generic | TrueNAS ISO as font source; TrueNAS per-corpus numbers | **Keep builder in pwmcp**; optionally copy per-corpus number docs to `truenas/` if they are evidence rather than pwmcp design. Corpus itself has a standing "public, agnostic, anonymous sources may be committed" rule (pwmcp backlog 2026-11-03) — moving it moves that rule's home. |
| **scripts/netcup** | Netcup provider control (power, ISO attach/detach, snapshot/rollback), generic restore-ISO controller | The TrueNAS golden restore ISO + TrueNAS SSH/boot-pool verification as *one consumer profile* | **stays in netcup**. It already consumes the golden ISO by explicit path and models the restore as a route. Update its path references. No TrueNAS logic of its own. |
| **scripts/debian-rollback** | Its own rollback product, generic `install-btrfs.sh`, VM tooling plans | References to `truenas/unchained/tcg_vm.py` as the pattern donor, and D15 ("the TrueNAS launcher becomes a general tool in its own directory") | **stays**; D15 is *already satisfied* (vm-lab is the general tool). Update references only. |
| **mdt-cockpit** | Host/CoW platform docs (`BTRFS-COW-OPTIONS.md` §7.1 is a *proposal* naming `truenas/unchained` and `${MDT_COW_ROOT}/shared/truenas/...`) | The §7.1 content itself is TrueNAS storage-layout advice | **stays as platform doc**, but §7.1 should be rewritten as "consumer `truenas`" and its proposal reconciled with vm-lab (it predates vm-lab; e.g. `runner.json` st_dev pinning is superseded by vm-lab `state_identity`). |
| **cmru** | Release engine | Only `[orchestration.project.tnt]` (`config = "truenas/tnt/cmru.toml"`); the *comment* about `truenas_api_client` | **stays**; update the path if tnt moves (proposal: tnt does **not** move — see §7). |
| **run-gate / tool backlogs** | The engines | 21 lane argv with `{worktree}/truenas/unchained`, RG-122 tnt finding, TN-15 pin guard | **stays**; lane argv paths are rewritten in the move package. |
| **`truenas/tnt/docs/prior-art/`** | — | Old tool (`truenas-vm.py`, its own design guide) | **stays (tnt prior art)**. It is tnt's provenance; TN-02's deletion does not apply. |
| **`docs/VM files` (AGENTS.md §Directory conventions)** | Estate rules | "Path standard status" paragraph names `truenas/tnt` | **text edit only; also name `truenas/unchained`.** |

## 4. Target layout (proposal)

```
truenas/
├── README.md                        # umbrella: what lives here, owner of which VM, gates
├── AGENTS.md                        # optional; project-specific constraints if needed
├── tnt/                             # UNCHANGED product (stays where it is today)
│   ├── src/… tests/… docs/… vm-lab/ (remove; see §6)
│   └── cmru.toml, run-gate.toml, assay.toml
└── unchained/                       # former `scripts/`-resident TrueNAS project
    ├── README.md                    # moved with the project by `git mv`
    ├── VERSION                      # 0.1.0 seed (no cmru project yet; unchanged)
    ├── run-gate.toml                # 21 lanes, argv rewritten
    ├── KNOWN_ISSUES_TODO_BACKLOG.md  # TN-NN, IDs unchanged
    ├── TODO.md
    ├── boot-pool-patch/             # unchanged content + ${...} path refs
    ├── golden-iso/                  # step1 rebased onto vm-lab (§5), artifacts moved out (§6)
    ├── vanilla-iso-patcher/         # unchanged; own cli-extended surface
    ├── tools/                       # <- the remaining shared TrueNAS scripts
    │   ├── tcg_vm.py                # vm-lab profile front
    │   ├── repo_paths_access.py
    │   ├── accept-update-survival.py
    │   └── api/                     # truenas-api.py, install-vm.py, truenas_api_client.py
    │                                #   (deleted when TN-02 lands; keep until then)
    ├── docs/                        # moved with the project; acceptance-results/evidence stay
    ├── tests/
    └── vm-lab/                      # THE TrueNAS VM state folder (committed placeholder)
```

Consolidations:
- `truenas/tnt` stays (product identity, tags, cmru id, gates, docs links).
- Move the former `scripts/`-resident project to `truenas/unchained` by `git mv` (history follows).
- `trueNAS/vm-lab` (one folder) replaces `truenas/unchained/vm-lab` and `truenas/tnt/vm-lab`.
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
| `truenas/unchained/tests/test_tcg_vm.py` (1,419 lines) | front tests move with the front; `vm-lab` keeps its own lanes | Keep the front tests (they are TrueNAS-profile assertions); no rewrite beyond import paths. |
| boot-pool-patch acceptance `live_*.py` | — | **No local QEMU**: they drive remote TrueNAS hosts over SSH (the TCG check runs inside the guest). Not affected by adoption; only path refs (`{worktree}/truenas/unchained`) and TN-16's bundle-member freeze (v27/README.md bytes) need care. |

Also note vm-lab's own state: never released (VML-BL-03), QEMU image never built
(VML-BL-06), no guest ever booted (unit suite with fakes). "Adopt completely" makes the
first live start a joint acceptance — plan a live lane that proves one TrueNAS guest
start/stop/console through vm-lab before deleting golden-iso's QEMU path.

## 6. VM state / CoW migration (measured facts)

- `cowtree.toml` declares `vm-lab` as `{project}/vm-lab` with `cow = "{project}/vm-lab"`,
  compression `zstd`; the resolver currently answers:
  `--project truenas/tnt` → `truenas/tnt/vm-lab` (placeholder only),
  `--project truenas/unchained` → `truenas/unchained/vm-lab` (placeholder only),
  `--project truenas` → `truenas/vm-lab` (does not exist yet; will, after the move).
- Real VM data today is in **`$MDT_COW_ROOT/vbpub/vm-lab/main/`** (2.7G, e.g. `mounttrace`)
  and `$MDT_COW_ROOT/vbpub/scripts/debian-rollback/vm-lab` (26G, another consumer).
  `$MDT_COW_ROOT/vbpub/truenas/unchained` does **not** exist — so there is *no live
  TrueNAS VM state on this host right now*; the only TrueNAS large artifact is the ISO
  in `downloads/iso`. Migration of VM state is therefore **pre-emptive**, not a data move,
  except `golden-iso/artifacts` (main checkout, untracked, 2.4G, includes secrets).
- Worktree clones: `cowtree.toml` has no TruNAS project entry with CoW yet; the worktree
  shares the main checkout's CoW area by `repo` key, so one entry per consumer is enough.
  A gitignored folder is cloned only if its path is **tracked** (committed placeholder),
  so the placeholders must be committed before the first VM is created in the new place.
- Also `$MDT_COW_ROOT/vbpub/scripts/` exists as a *real* dir today (only
  `debian-rollback`); after the move, the former `scripts/`-resident project disappears — do not leave a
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

1. **RG-122 / P3b lane path coupling**: 21 lane argv hardcoded the former project path;
   the move rewrites them or 21 lanes go red (and the test-bundle
   scan at `golden-iso/tests/test_credentials.py:177,198` runs `git ls-files` on `truenas/unchained`).
   > `grep -rll "truenas/unchained"` in-tree: 35 files (excluding acceptance-results/evidence);
   > repo-wide 93 files.
2. **TN-16 digest freeze**: `boot-pool-patch/v27/README.md` is a *member* of the RC.1
   install bundle and its bytes are digest-frozen (`9d96a3ae…0409`). Any path-word
   edit in that file re-breaks the digest — the last such sweep did (`d8deaa1f9`). Move
   commit must not touch bundle-member bytes (paths written *outside* members are fine).
3. **AGENTS.md §VM files**: path standard paragraph names `truenas/tnt` and
   `truenas/unchained`; the placeholder rule ("commit the placeholder before the first
   VM") applies to `truenas/vm-lab` and `truenas/unchained/vm-lab`.
4. **CoW not built for `truenas/`**: resolver falls back to plain path, no error. Fine,
   but a CoW provision of `truenas/unchained/vm-lab` should be an explicit step in the
   adoption package (`repo-path vm-lab --project truenas/unchained --provision`).
5. **Golden secrecy**: `golden-iso/artifacts/*.secrets.toml` is untracked but on disk;
   never `git add -f`, never into `downloads/`. Verify with `git check-ignore`.
6. **Windows/pycache in tree**: `vanilla-iso-patcher/windows`, `__pycache__`, `.venv`,
   `.env` are ignored/untracked; `git mv` operates only on tracked files, so ignore
   leftovers when counting (690 tracked files, not 2.4G).
7. **`repo_paths_access.py` hardcodes its project directory**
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
| P1 | Skeleton `truenas/README.md`, move the former `scripts/`-resident project to `truenas/unchained`, path rewrites (21 lanes, 35 in-tree refs, `repo_paths_access.PROJECT`), no content edits | truenas/unchained lanes (`unit`, `unit-boot-pool-patch`) rewritten and green on the moved tree; tnt lanes untouched (green) |
| P2 | VM consolidation: one `truenas/vm-lab` placeholder + `truenas/unchained/vm-lab`, CoW entry/`--provision`, delete `truenas/tnt/vm-lab` and the former project vm-lab leftovers; tnt docs point at the owner by path | `tests/test_repo_paths_access.py`, `tests/test_tcg_vm.py`, tnt `tnt-_paths` tests |
| P3 | **golden-iso onto vm-lab** (needs D3): step1 via `vm-lab start/console serial/stop`, goldens via `vm-lab disk promote`, sidecar rule, `qmp.py` deletion | golden-iso unit lanes + one live acceptance on a host (operator-run) |
| P4 | **pwmcp split** (needs D4): move `truenas_rpc.py`, `truenas_vm_console_capture.py`, TrueNAS SPICE doc, corpus + `tests/test_truenas_rpc_tls.py`/`test_console_corpus.py` truenas part to `truenas/unchained/pwmcp-tools/`; pwmcp keeps generic daemon + atlas builder | pwmcp lanes (`r0-r1`), new truenas lane for moved tests |
| P5 | Docs: AGENTS.md, umbrella README, consumer paths in netcup/debian-rollback/mdt-cockpit, CHANGES for each touched project | all touched projects' lanes + docs tests |
| P6 (separate series) | TN-02: delete `truenas-api.py` / `install-vm.py` / `truenas_api_client.py` after tnt's TNT-60/61 ports land | tnt lanes + truenas/unchained unit |

Sequencing note: P1 and P2 are churn only; P3/P4 are behaviour-adopting and deserve
their own reviews. If the operator prefers a smaller first landing, **P1 alone is
safe** (paths only) and the rest follow as packages on the same branch.

## 10. Decision resolution (operator, 2026-12-13)

| # | Decision | Resolution |
|---|---|---|
| 1-2 | Layout + disposition table | **ACCEPTED**, as in §§3-4. |
| D3 | vm-lab extension + golden-iso network | **Accepted: extend vm-lab.** It gets a reviewed `--publish`/host-forward capability for consumers that need host-reachable SSH/API. Details §11. |
| — | Secrets next to the image | **Accepted: one dir per golden.** Image + checksum + secret sidecar live together in the owning project's `vm-lab/<golden>/` (see §11.5) — *not* split across `downloads/vm-images`. |
| 4 | VM work location | **Only v1001/r1002** until resources allow otherwise. |
| D4 | pwmcp split | **Accepted: move** the TrueNAS OCR corpus, the TrueNAS glyphgrid number docs and the TrueNAS console/RPC tools to `truenas/`; pwmcp keeps the generic machinery and *references* `truenas` as the consumer/source of that corpus. |
| D5 | cmru registration for `unchained` | Later. |
| — | tnt rename | Keep `tnt`. |
| — | `docs/evidence/` | Moves with the tree; host-specific path scrub is TN-10. |

Review workflow for all packages below: implementer self-reviews and runs the gates; one independent
review via **opendesign github2**; multi-part series get a **final pi openai gpt-6.2-sol high**
review. Reviewers may apply easy fixes themselves and are encouraged to suggest improvements.

## 11. vm-lab extension needed by TrueNAS (extend upstream, do not fork)

Rationale: `vm-lab` is a general launcher; TrueNAS is one consumer. Every capability below is
generic in nature and gets a generic option/profile field, with the TrueNAS values living in the
`tcg_vm.py` front. Implementation happens in `vm-lab/` (not in `truenas/`).

1. **Host-reachable forwards (`--publish` / profile field).** Today `core.py` renders only
   `hostfwd=…` inside the guest network and adds no `--publish` (DESIGN-GUIDE "Forwards are not
   published"). Add an explicit, default-off `--publish NAME:HOSTPORT|loopback-only` (and a
   `VmProfile` field) that maps the container's published port(s) to the host. Rules: default
   unchanged; each published port must be range-checked against the existing host-port table;
   binding loopback-only by default (`127.0.0.1`), host-wide only with an explicit second flag;
   the refusal messages name the consumer; `status` reports the mapping; a live acceptance on
   r1002 proves a guest reached over a published SSH port. This is the D3 enabler for golden-iso
   (SSH/API from the host) and for `netcup`/rollback workflows that need host exposure.
2. **Generic golden layout (image + secrets co-located).** `disk promote` today writes
   `<name>.raw` + `.sha256` into `--dest` and nothing else. Add a companion mode that promotes a
   golden as a **directory** `<vm-lab>/<golden>/` containing `source.raw` (or `.raw.zst`),
   its `.sha256`, and an optional `secrets.toml` (+ the project's rotation notes), all 0600/0700,
   with the directory itself excluded from `downloads/vm-images`. `vm-lab` never reads or prints
   secrets; it only keeps them in place and refuses symlinks and wrong modes (same rule as the
   tnt/golden sidecars). TrueNAS goldens use this layout; `vm-images/` stays for public,
   non-secret base images only.
3. ~~Resume with a media-free config disk~~ **Already fixed** (VML-BL-34, `12b0b3893`:
   `check_runner_manifest(allow_config_disk_omission=True)`). Confirm the regression exists
   in the release; do not re-implement.
4. **`console` parity needed to delete golden-iso's `qmp.py`**: `console reset` and
   `console screendump` exist. Two measured facts, phrased honestly:
   - `console screendump --filename` must be a **simple filename inside the state dir**;
     an absolute `/tmp/...` path is refused. Output is **PPM**.
   - `console text --engine vmscreen` **works where `vmscreen` is installed**; it shells
     out to `python3 -m vmscreen`. r1002's python3 lacks the module today (a
     *host-package* fact, not a vm-lab code gap), so on that host use `screendump` and
     decode the PPM (P6, 1280×800) in the consumer.
   Add: a JSON status carrying QMP state (for a driver's wait loop), an explicit `quit`
   that is verifiably not `force-stop`, and documented PPM handling. Keep the surface
   generic.
5. **Cross-host placement.** Measured boundary (vbpub-rollback): `vm-lab` has **no remote-host
   code** and must not gain any — every remote reach is the caller's (ssh via
   `scripts/controller/hx.sh`/host table), then `vm-lab` runs locally on that host. Keep that
   boundary; no `--remote` verb. Host provisioning stays `ciu`/netcup, gate transport
   `remote-gate.sh`, distributed gates `fleetd`.
6. **Measured host recipe (r1002, 2026-12-13) to hand every implementer**: everything on the
   btrfs CoW volume (`/srv/cow/mdt-cow/vbpub/...`; `/home/runner` is ext4 so reflink fails);
   run as `runner` (`su -s /bin/bash runner -c …`), never root; image `vm-lab-qemu:local`;
   `--ovmf-code/--ovmf-vars` are REQUIRED (no defaults); `--forward HOST:GUEST`;
   `--plain-host` mandatory there and the Docker network must pre-exist (default `bridge` is
   refused); `--cgroup-parent dev-background.slice`; state dirs must be empty at start;
   serial `<state-dir>/serial.log`, QMP `<state-dir>/qmp.sock`; watch the qemu child
   (`docker top NAME | awk '/qemu-system/{print $2}'`). OVMF is required *at argparse*,
   so a launch missing it dies after the state dir was already created. **r1002 = one heavy guest at a
   time** (7.9 GiB host shared with a production game server; VM count is not the limit,
   RAM is — `docker start` will not refuse and the OOM killer decides).

Deliver each as its own small package in `vm-lab/` with its own tests and a live acceptance on
r1002/v1001; the TrueNAS front consumes them afterwards. Do not reuse guest names `dr189-*` or
the dir `/srv/cow/mdt-cow/vbpub/dr189-p2/` (rollback owns them).

## 12. TN-series cleanup (separate agent, own worktree)

Operator asked for the `TN-NN` items fixed in a separate agent. Scope, in priority order:

| TN | Current | Plan |
|---|---|---|
| TN-02 | OPEN Major | **Port the API/VM CLIs into `tnt` first** (TNT-60/TNT-61 ports), then delete `truenas-api.py`, `install-vm.py`, `truenas_api_client.py` and their tests; keep `tcg_vm.py`/`accept-update-survival.py`. |
| TN-01 | OPEN Major | Rootless `vanilla-iso-patcher` (the TODO's options: squashfs-tools-ng tar streaming, fakeroot, throwaway container) + `--work-dir` outside the worktree; acceptance: full `create` as invoking user, no root-owned leftovers. |
| TN-04..TN-09, TN-08 | OPEN Minor | Live-acceptance items: run on v1001/r1002 where a host is needed; each closes with a recorded lane result, not a doc edit. |
| TN-14 | OPEN Minor | Optional first-boot rotation helper; only if the manual checklist route stays. |
| TN-17 | OPEN 2026-11-13 | `accept.py` lock path from config (`--lock-path`/env), keeping the current program-dir default. |
| TN-18 | OPEN 2026-11-24 | Cross-entry with vm-lab VML-BL-11: TrueNAS docs gain the read-only cgroup + D-Bus mount requirement and a scope test. |
| TN-10 | OPEN Minor | Host-agnostic evidence links; do it inside the P1/P5 doc sweep. |

Do NOT reopen TN-03/TN-11/TN-13/TN-15/TN-16 (FIXED). Keep TN-16's bundle-member rule: no TN package
edits bytes of `boot-pool-patch/v27/README.md`.

## 13. Post-goal: TrueNAS 27.0.0 GA adoption (new-work boundary)

Measured 2026-12-13: `https://iso.sys.truenas.net/TrueNAS-27/27.0.0/TrueNAS-27.0.0.iso` exists
(2,702,669,824 bytes, SHA-256 `82654bb3c0b86fd548c7e38ae4cfbdf74f3d47311c9d33c7ecac7e6d20ff6a06`,
Last-Modified 2026-12-08). This is the first registered **v27 GA**; RC.1 can finally be retired.

Until the goal closes, do only the cheap capture steps below (no adapter edits, no host mutation).

### 13.1 Capture (allowed anytime; small, no host risk)
- Download the GA ISO into `downloads/iso/` with its `.sha256` (verify against the URL above).
- Inspect the installer source: `truenas_installer/install.py` SHA-256 and partition call
  (COMPATIBILITY.md's table already predicts the same `sgdisk -n3:0:0` shape as RC.1 and v28
  nightly — confirm on the GA tree). Record it in `vanilla-iso-patcher/COMPATIBILITY.md`.
- Extract the GA middleware target tree; run `patch_drift.py diagnose --candidate-version
  27.0.0 --reference-build 27.0.0-RC.1 --root <extracted>`. Report drift only; no install.
- Re-check the `truenas_api_client` pin: `TNT-31` re-pins from TS-27.0.0-RC.1 to the GA tag
  once the tag is ≥14 days old (freshness rule). The GA tag now likely exists; date it.

### 13.2 Adoption series (starts only after the goal is done, and only if the plan is green)
1. **Adapter `v27-ga`**: retarget the 9-patch series to the GA tree, review every changed hunk,
   capture `targets.sha256` + `target_count` + install-bundle digest; add `27.0.0` to
   `supported-builds.json`; retire `27.0.0-RC.1` as the release base (keep the row for installed
   hosts' reapply allowlist until they move).
2. **Patcher profile**: add `"27.0.0": "v27"` to `iso_profiles.py` once `install.py` is verified;
   rebuild the bounded 16 GiB ISO and re-run the build checks (`sgdisk -v`, both El Torito entries,
   byte-identical outside the squashfs). Keep the unattended-relaxed pin rule unless the GA
   installer passes its checks.
3. **TN-04 / TN-08 live closure on v1001/r1002**: install the GA bounded ISO on a guest, run the
   full API/UI matrices (Path A/B), then the update/reapply survival matrix against the registered
   v28 nightly. Only v1001-r1002 work.
4. **Build new ISOs**: golden restore ISO (now via the vm-lab golden layout in §11.2), bounded
   install ISOs per path, sha256 for each; store images + sidecars together.
5. **tnt**: bump the v27 contract only where the GA method set changed (`doctor --online`
   manifest diff on GA), re-pin the client (TNT-31), re-run `live-v27` + `live-update` on the
   GA guest; release `tnt` 0.5.0 when green.
6. **Docs/CHANGES for every touched project**; record the matrix in ACCEPTANCE-RESULTS.md.

## 14. Ordering and goal acceptance

Goal done = P1-P5 merged + vm-lab extensions landed and live-accepted on r1002 + TN series closed
+ the three follow-ups (D5 later, pwmcp references updated). Then §13 starts as a new goal.

Immediate dispatch order:
1. (this session) P1 move package on the `truenas-20261213_065236-unchained` branch.
2. (vm-lab agent) §11 items 1-4, each with a live acceptance on r1002.
3. (separate agent) TN series on its own worktree.
4. P2/P3/P4/P5 as the vm-lab items land; §13 capture steps can run in parallel (downloads only).
