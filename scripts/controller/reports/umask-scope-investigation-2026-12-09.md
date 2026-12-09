# Investigation: does the harness umask silently break worktree checkouts?

**Date:** 2026-12-09 · **Worktree:** `.worktrees/hostobs-umask-inv-20261209_115107`, branch
`hostobs-umask-investigation`, base `origin/main` = `59e298927` · **Kind:** evidence + backlog rows;
no product code, no worker edit, no test run.

**Verdicts in one paragraph.** The mechanism is a single line, `umask 077` at
`scripts/controller/pi-pidns-bash-worker.sh:87`, which protects a private status scratch that is *already*
protected two other ways and applies instead to every file every agent tool shell writes — including
`git worktree add`, `git clone` and CIU's checkout reset. Measured here: a fresh linked checkout is
**0600/0700** under `umask 077` and **0644/0755** under `022`, on the same commit (`git ls-tree` records
`100644` either way, so Git's mode bits are not the source). Blast radius: exactly the consumers that
tar the tree and re-create files under another uid — a `docker build` context (`COPY` lands 0600, the
2026-12-09 gate-image incident) and the `mdt-cockpit` build staging (already worked around twice:
`Dockerfile:48 chmod -R a+rX`, `local_dev.py:216 destination.chmod(0o644)`, whose docstring at `:205-207` names the cause). The **gate lane is unaffected**
(`remote-gate.py:563` runs the on-host checkout under `umask 022`, after a bundle), release bundles are
unaffected (`cmru/src/cmru/bundle.py:274` normalises to 0644/0755), pwmcp is unaffected
(`pwmcp/get.py:1094` sets exact modes). CIU is **working as intended** — it performs a plain Git checkout
(`libraries/worktree/src/worktree/core.py:935`, `ciu/src/ciu/worktree.py:6103`) and normalises modes only for
the files it publishes itself, with that reason written down (`ciu/docs/SPEC.md:7276`); the process umask is
the environment's, i.e. the wrapper's, business. Nothing depends on 077: every security-relevant file in
the controller kit sets its own mode. Filed: `CTL-110` (umask scope) and `MDT-118` (the daemonless build
route, a documentation gap of about two paragraphs).

---

## 1. Mechanism, proven

### 1.1 What the worker does (read in full)

`scripts/controller/pi-pidns-bash-worker.sh` is the single backend for every command pi runs as an agent:
its model-facing bash tool, its `!`/`!!` user commands and every monitor the extension starts
(worker lines 33-39 say so). Relevant sequence, verbatim:

```
87  umask 077
88  scratch_dir=$(/usr/bin/mktemp -d /tmp/pi-pidns-bash.XXXXXXXX) \
89    || fail_closed 'cannot create private namespace status storage'
...
95  status_file=$scratch_dir/status.jsonl
96  : > "$status_file" || fail_closed 'cannot create namespace status file'
97  exec 3>"$status_file" || fail_closed 'cannot open namespace status file'
...
105 if /usr/bin/env -u SHELLOPTS -u BASHOPTS "$BWRAP" "${bwrap_args[@]}" --json-status-fd 3 -- \
106   /bin/bash -c 'exec 3>&-; exec /bin/bash "$@"' pi-pidns-shell "$@"; then
```

The umask is set in the worker process, inherited by `bwrap` (line 105) and therefore by the two nested
`bash` processes that finally run the caller's command (line 106). Nothing restores it, and there is no
`umask` anywhere in `bwrap_args` (lines 46-53) that could override it.

Command:

```
$ umask
0077
```

and, for the same file in the two checkouts, from a tool shell whose own umask is 0077:

```
$ stat -c '%a %U %n' scripts/controller/pi-pidns-bash-worker.sh
600 vscode scripts/controller/pi-pidns-bash-worker.sh
$ stat -c '%a %U %n' /workspaces/vbpub/scripts/controller/pi-pidns-bash-worker.sh
644 vscode /workspaces/vbpub/scripts/controller/pi-pidns-bash-worker.sh
```

The second file's 0644 is not a git mode either: it was created by a process with a wider umask. (The
main checkout is consistent with 022 -- measured: 29 of the 65 regular files in `scripts/controller` are
0644 and the rest are 0755 executables, and no file there is 0600.) Git stores only the executable bit
(see 2.1 below).

### 1.2 Which commit introduced it, and what the message says

```
$ git log --format='%H %ai%n  %s%n%b' -S 'umask 077' -- scripts/controller | head -60
93168fdfd8930db60ce722cef2c86455ab2c71a8 2026-11-28 06:56:30 +0000
  pi-ctl-send: queue one peer message from any local shell
  ...                                    [note] its own umask, for its own inbox

fca68922f07f427f78f7d19b1da301ac52161bc7 2026-11-27 23:44:59 +0000
  controller: secure pi controller root and flock
Co-Authored-By: GPT-6 Luna <noreply@openai.com>

2973f7c7b928f07eca740cba265e84ff372acbab 2026-11-27 16:53:41 +0000
  Add pi controller launcher and gate checks

628472a61f64e0dc9b9351c5362688f80a899629 2026-11-27 06:53:40 +0000
  fix(controller): sanitize bash startup environment
Co-Authored-By: GPT-6 Luna <noreply@openai.com>

9ef8c7624d04d16c4e5eb8b7d42e8533f8f92b08 2026-11-26 21:16:01 +0000
  feat(controller): add pi PID namespace bash wrapper
```

```
$ git log -L 80,95:scripts/controller/pi-pidns-bash-worker.sh --format='COMMIT %h %ai %s'
COMMIT 3a9e874be 2026-11-27 06:57:48 +0000 fix(controller): satisfy shellcheck for namespace wrapper
  [note] the diff adds only the `# shellcheck disable=SC2329` comment above cleanup()
COMMIT 628472a61 2026-11-27 06:53:40 +0000 fix(controller): sanitize bash startup environment
  [note] the diff says "new file mode 100644": the worker, including `umask 077`, appears here first
```

So the line entered the tree with the **worker file itself**, in
`628472a61f64e0dc9b9351c5362688f80a899629` (2026-11-27 06:53:40 +0000, "fix(controller): sanitize bash
startup environment"). `9ef8c7624` one commit earlier added only the launcher `scripts/controller/pi-pidns-bash`
(99 lines); the worker came next. The region was touched once after that, by `3a9e874be`, and only to add a
shellcheck suppression comment.

**The commit message states no reason for the umask.** Full body: the subject line plus the
`Co-Authored-By` trailer. There is no "why" in the history to quote, and the estate's own rule applies
here: a claim without its command is not evidence, so I will not invent one. What *can* be read off the
code is the only nearby statement of intent:

- the line sits immediately above `mktemp -d /tmp/pi-pidns-bash.XXXXXXXX`, whose failure message is
  `'cannot create private namespace status storage'` (worker:89), and a few lines above the creation of
  `status_file=$scratch_dir/status.jsonl` (worker:95-97) — the "namespace status" bwrap reports through
  fd 3;
- that is the whole "why" the source carries: **the private scratch directory and its status file must not
  be readable by other users.**

### 1.3 What that intent was already getting for free

Command (labelled cases, `/tmp` scratch, deleted afterwards):

```
$ ( umask 022; sd=$(mktemp -d /tmp/mt022.XXXX); : > "$sd/redir"; touch "$sd/touched";
    printf 'umask 022: mktemp -d=%s redir=%s touch=%s\n' "$(stat -c %a "$sd")" \
      "$(stat -c %a "$sd/redir")" "$(stat -c %a "$sd/touched")"; rm -rf "$sd" )
umask 022: mktemp -d=700  redir=644  touch=644
$ ( ... same under umask 077 ... )
umask 077: mktemp -d=700  redir=600  touch=600
```

- **The scratch directory is 0700 under either umask** — `mktemp -d` sets 0700 itself, not
  `0777 & ~umask`, so the `umask 077` on the line above buys it nothing.
- The status file's 0600 *does* come from the ambient umask (`: > file` uses `0666 & ~umask`), and it is
  the one thing this line actually produces. But the file is inside that 0700 directory, so another uid
  cannot reach it anyway: `0666 & ~022 = 0644` inside a 0700 dir is not readable by another user, it is
  unreachable.
- There is no explicit mode on the status file. So the line is a **substitute for one `chmod 0600`
  on one file**, paid for by the mode of every file every agent command ever writes.

---

## 2. Blast radius, measured

### 2.1 Reproduction (`/tmp` scratch repo, deleted afterwards)

Same commit, checked out twice with only the umask differing:

```
$ git ls-tree $SHA            # what Git records: only the executable bit
040000 tree 2ac25e3...  d
100644 blob 7898192...  f.txt

  [note] same commit c42a24a485a3a9053936171ad2836e3feee3351f, checked out twice with --detach:
  umask 077 -> f.txt=600 d=700 d/g.txt=600      (worktree ROOT=700)
  umask 022 -> f.txt=644 d=755 d/g.txt=644      (worktree ROOT=755)
```

Five files and three directories per case, `stat -c %a`, from the first run (`git worktree add` off a
branch, five files, three dirs in the source repo):

| case | f1.txt | d1/f2.txt | d1/d2/f3.sh | f4.md | d3/f5.py | d1 | d1/d2 | d3 | worktree root |
|---|---|---|---|---|---|---|---|---|---|
| `umask 077` + `git worktree add` | 600 | 600 | 600 | 600 | 600 | 700 | 700 | 700 | 700 |
| `umask 022` + `git worktree add` | 644 | 644 | 644 | 644 | 644 | 755 | 755 | 755 | 755 |
| `umask 077` + `git clone` | 600 | 600 | 600 | 600 | 600 | 700 | 700 | 700 | 700 (`.git` 700) |
| `umask 022` + `git clone` | 644 | 644 | 644 | 644 | 644 | — (not sampled) | | | |

Git *metadata* follows the same rule: `.git` gitfile 600, `.git/worktrees/<name>` 700, its `gitdir` 600
under 077 (measured).

### 2.2 The two real checkouts in this checkout

```
$ W=/workspaces/vbpub/.worktrees/hostobs-20261209_051406-p5b3-port
$ find "$W" -type f -perm 600 | wc -l ; find "$W" -type f | wc -l
9981        10391
$ stat -c '%a %n' "$W" "$W/AGENTS.md" "$W/hostobs" "$W/hostobs/tools" "$W/scripts"
700 $W
600 $W/AGENTS.md
700 $W/hostobs
700 $W/hostobs/tools
700 $W/scripts
$ stat -c '%a %U %n' "$W/hostobs/tools/verify-crate-cache.py" /workspaces/vbpub/hostobs/tools/verify-crate-cache.py
600 vscode $W/hostobs/tools/verify-crate-cache.py      # the file the gate image COPYed as 0600
644 vscode /workspaces/vbpub/hostobs/tools/verify-crate-cache.py
```

This investigation's own worktree, same census:

```
$ find . -type d -perm 700 -not -path './.git/*' | wc -l ; find . -type d -not -path './.git/*' | wc -l
1489        1489
$ find . -type f -perm 600 -not -path './.git/*' | wc -l ; find . -type f -not -path './.git/*' | wc -l
9955        10366
$ find . -type f -perm 644 -not -path './.git/*' | wc -l
0
```

**All 1489 directories are 0700, 9955 of 10366 files are 0600, and not one file is 0644.** (The
remainder are executables Git checked out 0700.) The mode is not a Git property that a `chmod` in the
tree could fix for others: a fresh `git checkout`/`git worktree add`/`git reset --hard` re-applies
`0777 & ~umask` to every path.

### 2.3 Consumers in this repo that read a checkout from another uid or through COPY/mount

| consumer | does it break on a 0600/0700 checkout? | citation / measurement |
|---|---|---|
| `docker build` context → `COPY` (the 2026-12-09 gate image) | **Yes.** The client tars the context and the mode travels into the image, so a `COPY` of a 0600 file lands `root:root 0600` and the lane dies with `Permission denied`. | incident (operator, 2026-12-09); analogue measured: `tar -cf - f0600 f0644 f0755 \| tar -tvf -` → `-rw-------`, `-rw-r--r--`, `-rwxr-xr-x` |
| `mdt-cockpit` image build (build staging + `/inputs` stage) | **Yes — already paid for twice.** | `mdt-cockpit/Dockerfile:37-39` comment + `:48 RUN chmod -R a+rX /inputs`; `mdt-cockpit/scripts/local_dev.py:205-207,216` `destination.chmod(0o644)` with the docstring "Modes are set explicitly because an umask-077 checkout would leave the copy unreadable to the unprivileged build user"; witness test `mdt-cockpit/scripts/test_local_dev.py:227` |
| registered gate lane (`run-gate … tester-unified`) | **No, not through the supported route.** `remote-gate.sh` bundles the commit (`scripts/controller/remote-gate.sh:14-15`) and the on-host job starts with `umask 022` (`scripts/netcup/runner/remote-gate.py:563`, `JOB_TEMPLATE`, `set -Euo pipefail` / `umask 022` / then `git -C "$CKDIR" fetch … in.bundle`), so the host-side checkout and therefore the lane mount are 0644/0755 whatever the controller's umask was. | `remote-gate.sh:14-15`, `remote-gate.py:563`, `:661-672` (bundle fetch into `CKDIR`) |
| `cmru` release packaging | **No.** The deterministic bundle normalises every member. | `cmru/src/cmru/bundle.py:10-13` ("mode=0o644 (files) / 0o755 (dirs) … executable bit preserved"), `:274` `info.mode = 0o755 if member.executable else 0o644` |
| `pwmcp` serving | **No.** Exact modes are set on write, independent of umask. | `pwmcp/get.py:1086-1095` `_atomic_write(..., mode: int = 0o644)` + `os.fchmod(fh.fileno(), mode)  # exact mode, whatever the umask` (same code in `tls-edge/get.py:1094`) |
| a *local* `run-gate` in this cockpit | **not measured, and probably not affected by modes:** the lane image carries the same uid-1003 identity as this checkout's owner (measured `id -u` = 1003; `tester-unified/README.md:31` "the uid-1003 identity"), so a 0600 file is readable by its owner; it is not the supported route here for other reasons (no Docker endpoint, above) | `docs/AGENT-INFRA-FACTS.md:49` gives `remote-gate.sh` as the way to run a lane |
| existing `chmod -R`/`a+rX` workarounds in the tree | the count of them is the finding | `grep -rn 'a+rX'`: `mdt-cockpit/Dockerfile:48`, plus two historical release notes that record the same workaround (`docs/design/dstdns/R2-PILOT-2026-11-04.md:66`, `run-gate-project/KNOWN_ISSUES_TODO_BACKLOG.md:7752`) |

**What is actually broken for other uids, plainly:** nothing *reads* a 0600 checkout at the same uid —
so the damage is invisible until the tree is copied by a tool that re-creates files under the reader's
uid (`docker build`, the image build, a hand-rolled container mount). The two incidents in the estate
record are both of that shape, and both were absorbed locally (`Dockerfile:48`, `local_dev.py`'s chmod).

---

## 3. Is CIU working as intended?

How `ciu worktree create` performs the checkout, from the code:

1. `ciu/src/ciu/worktree.py:6369 def create(...)` delegates allocation to the shared worktree library;
2. `libraries/worktree/src/worktree/core.py:935` runs exactly
   `["git", "worktree", "add", "--no-checkout", "-b", branch, str(target_path), base]` — a plain Git
   command, no mode handling anywhere near it;
3. the working tree is then materialised by CIU's own initial checkout reset:
   `ciu/src/ciu/worktree.py:6103 _git(["reset", "--hard", record.base_ref], record.git_worktree_path)` —
   again plain Git, so every path takes `0777 & ~umask` of the CIU process.

Does the product normalise modes anywhere? **Only for files CIU publishes itself**, and it says why:

- `ciu/src/ciu/worktree.py:1693-1701`: `os.fchmod(fh.fileno(), 0o644)` with the comment "This is
  non-secret configuration consumed by containers whose uid differs from the CIU host process. Keep the
  established rendered-config read mode rather than NamedTemporaryFile's private 0600 default."
- `ciu/docs/SPEC.md:7276`: "CIU publishes this non-secret TOML at mode `0644` so a container process with
  a different uid can read it."

Is there a documented mode contract for the checkout itself? **No.** `grep -n '0644\|umask\|permission' ciu/docs/SPEC.md`
returns the hostdir/permission section (S6, `:1027-1041`, which is about *host* directories CIU chowns/chmods
on the daemon side) and that publication rule — nothing about the working tree. The one *mode-sensitive*
refusal CIU has is about a secret store: `ciu/docs/CONSUMERS.md:787` "Keep it private: CIU refuses a host
file readable by group or others" — i.e. CIU's mode concerns are about what CIU itself writes, not about
Git's checkout.

**Verdict: intended (not a CIU shortcoming).** CIU's contract is the generated identity record plus the live
Git path/branch (`AGENTS.md`, "Worktree protocol"); the working tree's modes are Git's and the process
umask's, exactly as for any other `git checkout` in the estate. The citation that decides it is
`worktree.py:6103` together with `:1693-1701`: CIU demonstrably knows the "another uid reads it" problem and
answers it with an explicit mode on the file *CIU* publishes — and deliberately does not reach into the
checkout.

My recommendation, stated as an opinion and not implemented: **do not add a chmod pass to CIU** (it would
be a 10,000-file walk per create, it cannot know the caller's intended modes, and it is outside Git's own
model). If the readability of a managed checkout is meant to be part of the contract, the honest form is
one sentence in `ciu/docs/SPEC.md`: *a managed checkout's file modes are those of the creating process's
umask; a consumer in another uid must set its own umask before creating it.* That is the same class of
statement `SPEC.md:7276` already makes for the overlay. The fix for the estate belongs where the wrong umask
is set: the controller wrapper (CTL-110).

---

## 4. Does anything depend on 077 today?

Searched: `grep -rn 'umask' scripts/controller/` (7 hits: the worker's own is §1.1, the other six are the rows below),
`grep -rn 'umask' --include='*.sh' --include='Dockerfile*' --include='*.py' --include='*.toml'` over the whole
repo, `grep -rn '\.ssh\|authorized_keys\|id_ed25519\|\.netrc\|chmod 600\|chmod 0600' scripts/controller/*.sh`,
`grep -rn '.env.ai'` over `scripts/controller/` and `mdt-cockpit/`.

**Nothing depends on the worker's ambient 077.** Every security-relevant file in the kit sets its own mode
explicitly, and this is provable from the code, not from the current umask:

| file / fact | how it is protected | site |
|---|---|---|
| controller root, `locks/`, `sessions/` | `umask 077` **scoped to creating them** + `chmod 0700` | `pi-ctl-launch.sh:196-197` |
| session lock file | `umask 077` scoped to the `exec {lock_fd}>>` that creates it | `pi-ctl-pane.sh:75` |
| session id temp file | explicit `chmod 0600` | `pi-ctl-launch.sh:237` |
| inbox dir and message temporaries + published `.msg` | `umask 077` before each `mkdir`/`mktemp` + `chmod 0700` | `pi-ctl-send.sh:154-166` |
| state archive + sidecar | own `umask 077` at the top, then `chmod 600` on the staged file and the `.sha256` | `ctl-state-backup.sh:117,136,138` |
| SSH keys | *checked*, not assumed: `ctl-doctor.sh:214` FAILs with `chmod 600 '<file>'` when a key is group/other readable | `ctl-doctor.sh:214` |
| `.controller-state/` files | **not** 0600 today: `drwxr-xr-x` dir, `644 readback-*.md` (measured) — a 077 process cannot produce 0644, so they are not subject to the worker's umask and nothing re-reads them through it | measured |
| `~/.env.ai` | read-only for every controller path (`pi-ctl-pane.sh:90,96`, `pi-impl.sh:1322-1350`); no script writes it | grep above |
| host-access secret write | the recipe carries its own inline umask: `umask 077; cat > "<DESTINATION>"` | `docs/runbooks/host-access-template.md:67` |
| the two "must be readable" precedents in the estate | scoped *the other way*: `( umask 022; … )` around exactly the write that has to be readable | `mdt-cockpit/host-setup/scripts/mdt-io-reassert-pause.sh:31`, `mdt-cockpit/host-setup/tools/accept/accept-restore.sh:61` |

**Conclusion: none found that depends on 077.** What today relies on 077 is only the privacy of
*same-uid scratch* that the repo's own tools never read from another uid: `logs/`, `evidence/`, `artifacts/`
and `.assay/` progress written by a tool shell, plus any ad-hoc file an agent's bash command creates. The
effective boundary for those is not the file mode but the **0700** directory above them: a 0644 file inside a
0700 tree is still unreachable to another uid. That is also the risk to state honestly: if the ambient umask
were simply widened to 022 tomorrow, the *directories* a tool shell creates — including new worktree roots
(`git worktree add` makes the root 0755 under 022, measured) — would become traversable, and only then would
per-file 0644 matter.

---

## 5. The cockpit's other half (build route and credentials)

### 5.1 Measured state of this cockpit, from a tool shell

```
$ ls -l /var/run/docker.sock
ls: cannot access '/var/run/docker.sock': No such file or directory
$ ls -ld /run/docker-api
drwx------ 2 vscode vscode 40 Dec  9 11:56 /run/docker-api      # the worker's own tmpfs (worker:52)
$ grep -E 'docker|buildkit' /proc/self/mountinfo | tail -1
1416 1364 0:151 / /run/docker-api rw,nosuid,nodev,relatime - tmpfs tmpfs rw,mode=700,uid=1003,gid=1003,inode64
$ ls -l /run/mdt-buildkitd
srw-rw---- 1 nobody nogroup 0 Nov 17 17:35 buildkitd.sock     # reachable, and not covered by the worker
$ timeout 10 docker info --format '{{.ServerVersion}}'
failed to connect to the docker API at unix:///var/run/docker.sock; check if the path is correct and
whether the daemon is running: dial unix /var/run/docker.sock: connect: no such file or directory
$ grep -i umask /proc/1/status
Umask:	0022
```

The `DOCKER_HOST` and `BUILDKIT_HOST` variables are unset/set respectively inside a tool shell exactly as
`README:570-573` says: "The wrapper hides the tmux socket directory and `/run/docker-api`, unsets `TMUX`,
`TMUX_PANE`, and `DOCKER_HOST`, and covers an existing `/var/run/docker.sock` or an existing
`DOCKER_HOST=unix://` socket outside `/run/docker-api`." The governing line is `worker:52
--perms 0700 --tmpfs /run/docker-api`.

**Not measured:** whether the *cockpit* (outside a tool shell) mounts a live relay socket. Every probe I
have is inside the covered namespace (`/run/docker-api` is a 0700 tmpfs there), `/proc/<pid>/root/run/docker-api`
for an outer process is `Permission denied`, and `mdt-docker-auth` is not on `PATH` in this image
(`timeout: failed to run command 'mdt-docker-auth': No such file or directory`). The operator's
measurement — no `/var/run/docker.sock`, no reachable dockerd — is therefore taken as given, and the tool-shell
half of it is proven above.

### 5.2 Are the docs wrong for this cockpit, or describing another profile?

They describe **another profile** — the socket-mounted devcontainer — and are silent about the agent's
tool shell. Quotations:

- `mdt-cockpit/docs/BUILDKITD-FLOWS.md:26` `DOCKERD["dockerd (overlay2, root ext4)"]`, and `:34`
  `CLI -. "docker load / pull / run" .-> DOCKERD` — the docker CLI is drawn as reaching a dockerd.
- `:94-97` "Note over C,B: C. --load (devcontainer / local run) … C->>D: docker load (writes overlay2
  layers on root ext4)".
- `:104` table row `--load` → "the local Docker store" → "running the image locally, devcontainer start".
- `:114` "`docker load` | tar into the Docker store | the only way into dockerd (it cannot ingest an OCI
  layout directly on this daemon)".
- `:123` "Devcontainer build/rebuild | devcontainer CLI → `buildx build --load` | C | buildkitd then
  dockerd; **no features**".
- `mdt-cockpit/docs/BUILD-ARCHITECTURE.md:188` "`docker build` and a bare `docker buildx build` leave the
  image in the local Docker store".

That profile is real and is the one the manifest configures for the human:
`/workspaces/vbpub/.devcontainer/devcontainer.json:75` mounts `/run/docker-api` and `:155` sets
`"DOCKER_HOST": "unix:///run/docker-api/docker.sock"`. What neither document says is that **an agent's tool
shell has no Docker endpoint at all by design** (`worker:52`) nor how to build an image from there. The
route the 2026-12-09 incident needed — `--output type=docker,dest=<tar>` in the cockpit, then `docker load`
on a host that has a daemon — appears in **no** document: `grep -rn 'type=docker,dest\|type=docker'` over
the whole repo finds only `mdt-cockpit/plan-image-info-do-not-use-home.md:74`, which is an argument to use
`type=oci` instead, not a recipe.

**Size of the gap: two paragraphs and one table row** — a "no Docker endpoint in an agent tool shell"
profile note in BUILDKITD-FLOWS §1/§2 (not "profile C": that document already uses `C` for the `--load` path), a `--output type=docker,dest=<tar>` row with "then `docker load` on
the target host", and one sentence in the `--load` row saying it presupposes a reachable dockerd. Filed as
`MDT-118`, documented as a documentation gap, not a defect.

### 5.3 The credential helper — MDT-117, not re-derived

`mdt-cockpit/KNOWN_ISSUES_TODO_BACKLOG.md:2114 ## MDT-117` already records the `credsStore` helper cohort
and the `error getting credentials - err: exit status 255` symptom. I did **not** reproduce it (the store
lives in `~/.docker/config.json` and the helper answers over a VS Code window's IPC socket); `MDT-118`
cross-references it and restates nothing from it.

---

## 6. What could not be measured (stated, not inferred)

- Whether this cockpit's *host-facing* `/run/docker-api` relay socket exists — a tool shell cannot see
  through the worker's 0700 tmpfs, `/proc/<pid>/root` is `Permission denied` for other processes and
  `mdt-docker-auth` is not installed in this image.
- A real `docker build` / BuildKit `COPY` of a 0600 file (no Docker endpoint here; the incident is the
  measurement, and the `tar` analogue above shows *why* the mode travels).
- A second uid: I cannot create one in this cockpit, so "another uid cannot read it" rests on the 0700
  directory modes measured in 2.2, not on a read attempt by a different user.
- `ciu worktree create` itself was not executed (it needs a CIU-managed repo and its own admission path);
  its checkout mechanism is cited from `core.py:935` and `worktree.py:6103` instead, and the measured
  `git worktree add`/`git reset --hard` behaviour is exactly what those lines call.

## 7. Deliverables

- `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md`: **CTL-110** (index row + section) — the umask scope,
  the two incidents already paid for, what depends on 077 (nothing), the fix design with the scoped-umask
  shape, the red-able test, and the lane a fix must pass (`[lanes.suite]` in
  `scripts/controller/run-gate.toml`, `tester-unified`, budget 90m, via
  `scripts/controller/remote-gate.sh v1001 scripts/controller suite <sha>`).
- `mdt-cockpit/KNOWN_ISSUES_TODO_BACKLOG.md`: **MDT-118** — the daemonless build route as a documentation
  gap of two paragraphs plus one table row, cross-referencing MDT-117. (The file has **no index table**
  — `grep -c '^| MDT-'` returns 0 — so only the section is added; the CTL file does have one and gets both.)
- This report. No product code, no worker change, no test run.
