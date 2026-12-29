# Controller configuration

The committed `*.example` files contain field names and placeholders only.
Copy them to `$CONTROLLER_HOME` and add local paths and host facts there. The
controller scripts derive runtime files from `CONTROLLER_HOME`, defaulting to
`$HOME/controller`.

## Two layers, in this order

ALL controller-script configuration is externalised, and it is layered. Precedence,
lowest first:

| layer | file | owner | committed |
|---|---|---|---|
| the shipped default | `scripts/controller/.env.controller` | this repository | **yes** — the default is estate policy, so changing it is a reviewable change |
| the host's overrides | `$CONTROLLER_HOME/.env.controller.local` (legacy: `controller.local.env`, read once with a WARNING) | each host | no |
| the caller's environment | whatever a command sets or exports | the caller | — |

The caller's environment always wins, and then the host file, and then the shipped
default. An **explicitly empty** caller value does not win (`PI_TRANSPORT=` falls
back to the configured value), because `VAR=` has to be able to mean "use what is
configured". Both files are read by `controller_load_config` in `lib.sh`, which
every controller entrypoint calls; a value in either file may reference another
variable (`PI_SESSION_DIR="$HOME/.pi/agent/sessions"`) and it expands at load time,
exactly as sourcing it always did. An uninterpretable non-comment line, or an
assignment whose value cannot be expanded, is a hard refusal (return status 2)
naming the file and line; every controller entrypoint exits 2, and the loader
never skips it and continues with defaults.

**No script invents its own default.** If a key is missing from both files, an
entrypoint refuses with `${KEY:?}` rather than falling back to a literal. That is
the rule this layer exists to enforce: the same setting used to be spelled as
`max` in one launcher and `high` in another, and the first anyone noticed was a
test disagreeing with the code.

Two checks read the code for it. `tests/test-controller-config.sh` states the
rule NARROWLY (five entrypoints, a fixed key list);
`tests/test-config-centralized.sh` (Step 7C C2) replaces the old shell-key regex
scanner with three checks over the typed controller configuration:

- **schema**: every key declared in `.env.controller` is classified in
  `agctl/src/agctl/controller-key-map.toml` (setting / derivation / external), every
  setting binds a valid leaf of `agctl/src/agctl/controller.defaults.toml`, no env
  binding is duplicated, and the wheel defaults validate against the closed schema.
  It calls the ONE evaluator (`agctl.controller_config`: `load_key_map`, `import_preview`,
  `snapshot`); no TOML parser is re-implemented in the check.
- **live consumer**: every declared `.env.controller` key must be named by a non-test
  controller code file (comment-masked text), unless it carries a `# @external <why>`
  marker — dead configuration fails.
- **mutation ownership**: every production file under `scripts/controller` and every
  `agctl/src/agctl/**/*.py` module (test-named files excluded) must own `>= 1` row in the
  manifest `tests/mutate-sources.py` writes, or be named in
  `tests/mutation-ownership-exclusions.txt` (path, reason, owner; a stale exclusion is
  a failure). Controller entries in that file are relative to `scripts/controller/`;
  agctl entries are repository-relative (`agctl/src/agctl/...`). `tests/test-suite-coverage.sh`
  additionally requires each CHANGED production file (controller, netcup runner or
  `agctl/src/agctl` Python module) to own a mutant, or to carry a documented exclusion,
  when `CONTROLLER_MUTATION_SCOPE=auto`.

Each check ships a RED-FIRST positive control. What the old regex rule protected
(no script invents an inline default) is now covered by the schema binding and the
key-map classification of every declared key, plus the existing narrow checks that
no unknown environment name carries a literal default in the controller entrypoints
(`tests/test-controller-config.sh`).

**What is deliberately NOT in `.env.controller`**, because each one has an owner
that derives it or validates it elsewhere:

- `CODEX_MODEL`, `CODEX_EFFORT`, `CODEX_AUTO_CONTINUE` — per-route in `codex-impl.sh`
- `RUN_GATE_PROFILE` — owned by `gate-run.sh` (`controller_run_gate_profile_default`
  in `lib.sh`); `chain-run.sh` must pass its environment through untouched, so this
  key must stay UNSET rather than carry a committed `off`
- `CONTROLLER_GATE_SLOTS` — a host-owned resource limit; the shipped value is
  `controller_gate_slots_default` in `lib.sh`, read by `gate-run.sh` and
  `ctl-doctor.sh`, and a host sets the key in `.env.controller.local`
- `CONTROLLER_REMOTE_GATE_HOSTS` — owned by the host table, which `ctl-doctor.sh`
  validates it against
- `E021_SOFT` / `E021_HARD` — caller overrides of the implementer context thresholds;
  their default is `context.worker.soft_tokens` / `context.worker.hard_tokens` in the
  typed controller configuration (`controller.defaults.toml` < host `controller.toml` <
  caller env), read through `controller_policy_threshold` (`lib.sh`) by the bash
  launchers and through the JSON projection by `pi-ctx-extension.js`
- platform variables and test seams — the two classes above

## Controller configuration in `controller.toml` — the host source since 2026-12-29

`agctl` now carries the controller's operational settings as a typed TOML schema, and
every reader can compare old and new effective values before anything flips:

| layer (highest first) | where | owner |
|---|---|---|
| selected CLI overrides | `agctl config show --set KEY=VALUE` | caller |
| caller environment | the documented key names (`PI_TRANSPORT`, `CTL_PANE_IDLE_SECONDS`, ...) | caller |
| one host override | `~/.config/agctl/controller.toml` (or explicit `AGCTL_CONTROLLER_TOML`) | each host |
| wheel default | `agctl/src/agctl/controller.defaults.toml` | the agctl wheel |

There is **one** host override file and **no** legacy `$CONTROLLER_HOME/controller.toml`
layer. `agctl.toml` stays strict and unchanged for agctl's own settings. Provider, account,
route and model **facts** stay in `providers.toml`/`accounts.toml`/`routes.toml`/
`models.toml`; an operational choice here names a route (`launch.controller_route = "od-eco"`).
The schema is closed (unknown tables/keys and unknown types refuse; `schema_version` is
required and must be `1`), lists and argv are TOML arrays, `*_TEXT` values are byte-exact
multiline strings. Host-owned facts (`gate.slots`, `gate.lock`, `gate.lock2`, `gate.lock_dir`,
the remote host pool and host table) have no shipped value; a snapshot reports them
`<missing>` with the derivation that owns them. Settings whose owner is elsewhere
(`RUN_GATE_PROFILE` in `gate-run.sh`, `*_auto` codex per-route values, the role aliases,
E-021 thresholds) are listed as DERIVATIONS, not keys.

The env-key -> TOML-key mapping, classification (setting / derivation / external), the
empty-value rule and historical `@source` notes are data in
`agctl/src/agctl/controller-key-map.toml` (versioned). An explicitly EMPTY caller value
means **inherit** (fall through; the loader's documented default) except for the two keys
whose consumers treat empty as **clear** (`PI_EXTRA_ARGS` clears extra argv; caller-set
`PI_RUN_MODE` is restored by `pi-impl.sh` even when empty) — the map records both. Secrets
are never in the schema, snapshot, diagnostics or argv; the legacy preview redacts
credential-shaped values.

Commands (all read-only):

    agctl config show [--json]            effective snapshot: value, layer, source path/env, derivation per key
    agctl config import-preview [--json]  classify `.env.controller.local` (live home, $CONTROLLER_HOME, legacy name) read-only
    agctl config projection --format nul  NUL-delimited ENV=value scalars for temporary Bash consumers
    agctl config projection --format json schema-versioned JSON (`agctl-controller-config/1`) for Node
    ctl config                            the shell layers above, then the same `agctl config show` snapshot

The import preview parses the host file WITHOUT evaluating it: an assignment is classified
and a value carrying `$(...)`, backticks or shell variable expansion is flagged for human
resolution (executable/unsupported expressions are never run); non-assignment lines are
problems, not assignments; repeated assignments are all listed (last wins at load).
**Default flipped 2026-12-29**: launchers read `.env.controller` and the host override
through the typed `controller.toml` source by default (`AGCTL_CONTROLLER_CONFIG_SOURCE=toml`,
the flipped default after canary steps 1–5 passed on the host: `~/.config/agctl/controller.toml`
exists and the external keys live in the caller environment). The legacy shell host file is
read only through the documented rollback `AGCTL_CONTROLLER_CONFIG_LEGACY=1`; a host carrying
ONLY `.env.controller.local` is refused in the default mode. Conversion of consumers is
tracked in the migration review (`agctl/docs/reviews/REVIEW-2026-12-28b-holistic-architecture.md`)
and its consumers table below.

### Consumer projections (Step 3)

The ONE evaluator is `agctl.controller_config.snapshot` (wheel `controller.defaults.toml`
< one host `controller.toml` < caller env < selected CLI overrides). Three projection shapes
serve the three consumer runtimes; each is read by its own documented route and none
re-reads the legacy shell layer. `context-policy.json` is RETIRED (deleted by Step 7C C1,
`0f6fdd866`): the typed configuration is the ONE source of the context/worker thresholds
and texts:

| consumer | projection | entry |
|---|---|---|
| Bash (`lib.sh`, `ctl-doctor.sh`, `ctl-keepalive.sh`, `ctl-decisions.py`) | NUL-delimited `KEY=value` records (+ `@layer=KEY:<layer>` provenance) | `controller_config_load_projection` in `lib.sh` (default `toml` since 2026-12-29; rollback `AGCTL_CONTROLLER_CONFIG_LEGACY=1`) |
| Python (`ctl-compact.py`, `ctl-resume-prose.py`, `hooks/ctx-hooks.py`, `agctl estate`) | `Snapshot` in-process (`agctl.controller_config.snapshot`) | stdlib-only import from THIS checkout's `agctl/src` (or an installed wheel) |
| Node (`pi-ctl/core.mjs`, `pi-ctx-extension.js`, `pi-ctx-note-extension.js`) | schema-versioned JSON document `agctl-controller-config/1` | `scripts/controller/controller-config-projection.mjs` |

**`agctl.controller_config_main` (stdlib-only)** is the producer the Node reader and the
deployed-tree builder spawn: `python3 -I -c BOOTSTRAP <agctl/src>` where `BOOTSTRAP` inserts
`sys.argv[1]` on `sys.path` and calls `main(sys.argv[2:], sys.stdout)`. It needs
`tomllib` only (Python 3.11+), refuses an unexpected argument, a schema/version mismatch or
a credential-shaped env name with exit status 2 on stderr (`controller-config-projection: ...`)
and nothing on stdout; `main` returns 0 on success (one JSON line). The same one-liner lives
in `controller-config-projection.mjs` (`BOOTSTRAP`) and in `build-deploy-tree.sh`
(`generate_controller_config`).

**`controller-config-projection.mjs` resolution order** (cached once per process; the module
resolves its `agctl/src` candidate from its own REAL path, so a symlinked install such as
`~/.pi/agent/extensions` resolves to the repo file):

1. `AGCTL_CONTROLLER_CONFIG_JSON` — path to a pinned projection document (tests, pinned hosts);
   the file's JSON and schema are asserted.
2. `AGCTL_SRC` (if set and `agctl/controller_config_main.py` exists there), else
   `<module dir>/../../agctl/src`; spawned via `python3 -I -c BOOTSTRAP <src>`. The producer's
   EXIT STATUS is checked BEFORE stdout is parsed; a non-zero status refuses naming the
   producer's stderr.
3. `controller-config.json` beside the module — the DEPLOYED tree's build-time projection.
4. Otherwise refuse naming every tried path and the deployed file path (never a silent default).

Every source is asserted to be `schema == "agctl-controller-config/1"` and `schema_version == 1`
and to carry a `fields` object; `projectionFieldValue(doc, key)` returns `undefined` for an
absent or `present: false` field so the consumer's own type check refuses it.

**Deployed `bin/controller-config.json`.** `build-deploy-tree.sh` GENERATES it
(`GENERATED_FILES`; hashed into `MANIFEST.sha256`, added to `--verify`'s expected set, not in
`--list`/`--excluded` tracked rows) with a CLEAN environment (`env -i HOME=<scratch>
XDG_CONFIG_HOME=<scratch/xdg> PATH=/usr/bin:/bin python3 -I -c <bootstrap> "$agctl_src"`), so
it contains the WHEEL DEFAULTS ONLY and no host value can be baked in. A deployed tree has no
`agctl/src` to spawn and therefore cannot honour a host `controller.toml` for Node readers:
this is the documented limit. `AGCTL_CONTROLLER_CONFIG_JSON` overrides a deployed tree's
projection; a host that needs Node thresholds different from the wheel defaults pins a
projection file.

**`context-policy.json` — RETIRED (Step 7C C1, deleted in `0f6fdd866`).** Every reader is
CONVERTED to the typed snapshot/projection; the file is no longer committed and no
loader or deploy list names it:

| reader | status |
|---|---|
| Bash `lib.sh` `controller_policy_threshold` / `controller_policy_keepalive_window` | CONVERTED to the snapshot |
| `ctl-compact.py` caps, `ctl-resume-prose.py`, `hooks/ctx-hooks.py`, `agctl estate` | CONVERTED to `snapshot` |
| Node `pi-ctl/core.mjs`, `pi-ctx-extension.js`, `pi-ctx-note-extension.js` | CONVERTED to the JSON projection |
| `h-pi-job.sh` / `pi-impl.sh` | CONVERTED (the `context-policy.json` presence check is dropped; a refusal names `context.worker.soft_tokens`/`hard_tokens`) |
| tests-as-oracle: `pi-ctl/test-core.mjs`, `test-pi-ctx.mjs`, `test-pi-ctx-note.mjs`, `test-codex-parity.sh`, `test-pi-impl.sh` | CONVERTED to the typed snapshot/projection |
| `build-deploy-tree.sh` `runtime_required_files` + `LAYOUT_REFS` | CONVERTED (no `context-policy.json`) |

**Rollback.** The default is `toml` since 2026-12-29; set `AGCTL_CONTROLLER_CONFIG_LEGACY=1` to
force the legacy shell layers regardless of `AGCTL_CONTROLLER_CONFIG_SOURCE`; Node readers revert by unsetting
`AGCTL_CONTROLLER_CONFIG_JSON`/`AGCTL_SRC` (or removing a pinned projection file). Never
edit the committed default.

### Canary live steps (controller, on the host; DONE 2026-12-29, flipped — kept as history)

1. `agctl config import-preview` (read-only) and resolve NEEDS HUMAN lines (the `$VAR`
   expansions and `CTL_MODEL_WINDOW_OPENAI`, `CONTROLLER_REMOTE_GATE_HOSTS`).
2. Write `~/.config/agctl/controller.toml` (`schema_version = 1`) with `[gate] slots=3,
   lock=…, lock2=…`, `[gate.remote] slots=8, budget_mb=32768,
   python="/opt/mdt/venv/bin/python3"` and any other setting keys the host wants.
3. Move EXTERNAL keys to the caller environment (`CONTROLLER_PROGRAM_DIR` and derived
   `CONTROLLER_RUNS_DIR`/`CONTROLLER_LOGS_DIR`/`CONTROLLER_OD_STATE`, `CONTROLLER_HOSTS_FILE`,
   `CONTROLLER_REMOTE_HOSTS_FILE`, `CONTROLLER_REMOTE_API_CHECK`, `CONTROLLER_REMOTE_GATE_HOSTS`,
   `CONTROLLER_REMOTE_WEIGHTS_FILE`, `CONTROLLER_REMOTE_GATE_WORKTREE`, `CONTROLLER_REPO`,
   `CONTROLLER_BACKUP_DIR`, `CODEX_HOME_LUNA`, `CODEX_HOME_REVIEW`).
4. Canary with `AGCTL_CONTROLLER_CONFIG_SOURCE=toml agctl config projection --format nul` /
   `ctl config` / `ctl-doctor.sh` and diff non-secret effective values vs legacy.
5. **Node leg** (before and after step 2): run the shared reader from the checkout in the
   controller's environment and print `origin` plus every `context.controller.*`,
   `context.worker.*` and `context.texts.*` field with its value and layer:
   `node --input-type=module -e 'import { pathToFileURL } from "node:url"; const m = await import(pathToFileURL(process.argv[1]).href); const { doc, origin } = m.controllerConfigProjection(); const keys = ["note_every_calls","note_step_tokens","compact_hint_percent","inform_tokens","urge_tokens","force_tokens","force_grace_calls"].map(k => doc.fields["context.controller."+k]); console.log(origin); for (const [k,f] of Object.entries(doc.fields)) if (/^context\.(controller|worker|texts)\./.test(k)) console.log(k, JSON.stringify(f.value), f.layer);' "$PWD/scripts/controller/controller-config-projection.mjs"`.
   With no host `~/.config/agctl/controller.toml` the origin is `producer <checkout>/agctl/src`
   and every value is `wheel`; after the host file is written, any key the host names reads
   `host`. In a deployed tree `origin` is `bin/controller-config.json` (wheel defaults only)
   unless `AGCTL_CONTROLLER_CONFIG_JSON` pins a projection.
6. Flipped: the default in `lib.sh` is `toml` since 2026-12-29 (canary steps 1–5 passed on
   the host). The controller restarts/respawns new panes so the new loader applies; keep
   `AGCTL_CONTROLLER_CONFIG_LEGACY=1` for rollback.

## `.env.controller.local` (and the legacy `controller.local.env`)

This is shell-assignment syntax PARSED (not sourced as a script) by
`controller_load_config` (`scripts/controller/lib.sh`) in every controller tool:
one `NAME=value` per line. A line that is not a blank, comment, or
`NAME=value` assignment is REFUSED with its leading token and line number, and
an assignment whose value expansion fails is refused under its key; neither is
skipped. `$'...'` ANSI-C quoting remains supported, so a newline inside a value
does not shift the next assignment. The LEGACY name
`$CONTROLLER_HOME/controller.local.env` is read for one release, with a WARNING
naming the `mv`; the new name wins when both exist, and
`CONTROLLER_CONFIG_HOST_FILE` replaces the search entirely. `ctl-doctor.sh`
preflights the same assignments-only shape, but the loader itself now enforces
it for every caller.

### The expansion grammar (AGC-30 finding 9)

**SUPPORTED in a value:** parameter expansion (`$NAME`, `${NAME}`, and the usual
bash operators) over variables set EARLIER in the same load, and command
substitution (`$(...)`) or backticks. **A single-quoted value is LITERAL** and is
never expanded. Anything else — a heredoc, a redirect, a background `&`, a
pipeline or a `;` command list outside a substitution — is REFUSED with its
file, line and key, because the alternative is `eval`ing it. A substitution that
FAILS is refused too; before this a silently-failing `$(...; false)` was carried
as an empty value and the load reported success. FAILURE REPORTS NAME THE FILE,
LINE AND KEY and never repeat the substituted command's own diagnostic, which
may be the very value that must not appear in a read-only report.

**A substitution is a command the file asks to run**, so a read-only load
(`ctl-doctor.sh`) still executes it. That is the price of supporting command
substitution at all and the reason this file is host-owned and never committed;
the alternative (an inert loader) would change what every existing host file
means.
Set the selected
Codex profile directories, shared Codex session database, controller checkout,
OpenCode command if needed, chosen CMRU engine venv, and provider token-file
location here. Store secret values in the provider's supported credential
store; this file should contain paths and settings, not token contents.

Useful settings:

| Name | Purpose |
| --- | --- |
| `CONTROLLER_HOME` | Local state root; defaults to `$HOME/controller`. |
| `CONTROLLER_LOGS_DIR` | Gate-log search directory for `job-check.sh`; defaults to `$CONTROLLER_HOME/logs`. |
| `CONTROLLER_RUNS_DIR` | Optional run-record directory for Codex, `job-check.sh`, and `resume-usage-limited.sh`; defaults to `$CONTROLLER_HOME/runs`. Relative configured paths resolve under `CONTROLLER_HOME`; an environment override takes precedence over the local file. |
| `CONTROLLER_QUEUE` | Installed controller-side queue path; defaults to `$CONTROLLER_HOME/bin/host-sat-queue.sh`. |
| `CONTROLLER_GATE_SLOTS` | Number of local gate slots, an integer from 1 to 8; unset or empty means 2 (`controller_gate_slots_default` in `lib.sh`, shared with `ctl-doctor.sh`). The default stays 2 because the local slots guard the controller devcontainer, which has an 8 GiB memory cap and was OOM-killed once when too much ran at once. Anything else is refused with exit 2. |
| `CONTROLLER_GATE_LOCK` | Absolute path for the first gate slot (always required); read it from host policy before running `gate-run.sh`. |
| `CONTROLLER_GATE2_LOCK` | Distinct absolute path for the second gate slot; required by `gate-run.sh` from two slots on, not read with `CONTROLLER_GATE_SLOTS=1`. |
| `CONTROLLER_GATE_LOCK_DIR` | Optional absolute directory for the lock files of slots 3 to 8, which are `gate3.lock` ... `gate8.lock` there; without it they sit beside `CONTROLLER_GATE_LOCK`. Only read from three slots on. Every slot lock path must differ. |
| `CONTROLLER_GATE_PSI_WAIT_S` | Whole seconds `gate-run.sh` waits, once it holds a slot, while memory PSI `full` avg60 is >= 10 (fixed threshold) before it exits 75 "not admitted ... nothing ran"; default 1800. An unreadable PSI file is refused at once, never waited on. Not a number: exit 2. |
| `CONTROLLER_GATE_PSI_FILE` | Test seam: the PSI file `gate-run.sh` reads instead of `/proc/pressure/memory`. |
| `CONTROLLER_REPO` | Checkout used for status and queue work; repo-local scripts derive it. Set it when the queue is installed under `CONTROLLER_HOME/bin`. |
| `CODEX_HOME_LUNA`, `CODEX_HOME_DEEPSEEK_VOLKER`, `CODEX_HOME_DEEPSEEK_GITHUB2`, `CODEX_HOME_REVIEW` | Explicit Codex config homes for Luna, the two pinned Open Design accounts, and review. |
| `CODEX_HOME_OVERRIDE` | Optional home override honoured by `codex-impl.sh` on Luna and an explicit Sol route; `codex-review.sh` deliberately gives `CODEX_HOME_REVIEW` precedence. |
| `CODEX_SQLITE_HOME` | Shared Codex session database path. |
| `CODEX_EFFORT` | Optional Codex reasoning effort: `minimal`, `low`, `medium`, `high`, `xhigh` or `max`; DeepSeek routes default to `high`, Luna to `xhigh`, and Sol to `CODEX_REVIEW_EFFORT` (currently `medium`, from `.env.controller`). Effort follows task complexity: OpenAI models scale with effort, but cost rises with it, so `xhigh` is a per-launch override, not a second default. |
| `CODEX_AUTO_CONTINUE` | Optional non-negative Codex resume count after a reasoning-only completed turn; defaults to `0` for Luna and `2` for DeepSeek. |
| `CODEX_MODEL_LUNA`, `CODEX_MODEL_SOL` | The model ids the `luna` and `sol` Codex routes launch with, in `.env.controller` (currently `gpt-6-luna` / `gpt-6.2-sol`; operator rule 2026-12-25: a model id lives in CONFIG only). `h-codex-job.sh` reads them with `${CODEX_MODEL_LUNA:?}` / `${CODEX_MODEL_SOL:?}`, so a missing key REFUSES rather than launching on a literal. An explicit `CODEX_MODEL` in the environment is still the per-launch override (`codex-review.sh` pins it to `CODEX_REVIEW_MODEL`). `CODEX_MODEL_SOL` equals `CODEX_REVIEW_MODEL` — one review-sol pair. |
| `PI_SUB_MODEL` | The last-resort model id for the OpenAI-subscription pi route (`openai-codex-volker`, `openai-codex-github2`), in `.env.controller` (currently `gpt-6-luna`), read by `h-pi-job.sh` with `${PI_SUB_MODEL:?}` (a missing key REFUSES on that fallback path). Precedence, highest first: `PI_COROUTE_MODEL`, the agent dir's `settings.json` `defaultModel`, then `PI_SUB_MODEL`. |
| `CONTROLLER_OD_STATE` | Optional absolute path for key-free Open Design account state; defaults to `$CONTROLLER_RUNS_DIR/opendesign-accounts.json`. |
| `PI_THINKING` | Optional Pi thinking level; the DeepSeek Pi routes default to `high`, from `.env.controller` (the single source: `PI_CTL_THINKING` and `PI_THINKING` are both set there, so controller and implementer launchers cannot drift). Pi records no thinking level in its `.done` marker. |
| `PI_CODING_AGENT_DIR` | pi's own agent dir (credentials, settings, sessions). A readiness probe MUST set it: `PI_CODING_AGENT_DIR=~/.pi-codex-<account> pi auth check --provider openai-codex`. A probe with `HOME=` answers `credentials_not_configured` for a healthy account, which reads exactly like a dead route. `pi-impl.sh` sets it per subscription route; `pi-review.sh` selects the account. A stale copy after `codex login` is re-seeded with `scripts/controller/pi-auth-reseed.py --from-codex-home <codex-home> --pi-account <account>` (dry-run first; it prints no token). |
| `PI_CTL_PIDNS` | `on` or `off`: whether a model-facing bash runs under `pi-pidns-bash`'s bwrap (`--unshare-pid`, ephemeral /tmp, masked Docker socket). **Defaults to `off`** in `.env.controller` (operator 2026-12-05): the sandbox is right for a model shell and wrong for a controller that must reach a tmux pane it owns. The one value decides the controller pane AND the implementer path (`pi-impl.sh`); only `on`/`off` are accepted and anything else refuses the launch, so a typo cannot move the boundary. The pi-ctl **monitor** path still carries its own wrapper (`pi-ctl/core.mjs` `PI_CTL_PIDNS_WRAPPER`); whether it joins this switch is an open operator question (CTL-109). |
| `E021_SOFT` / `E021_HARD` | The implementer's yield thresholds. Their DEFAULT is `context.worker.soft_tokens`/`context.worker.hard_tokens` in the typed controller configuration — shipped in `agctl/src/agctl/controller.defaults.toml` as `220000`/`252000`; override per host in `controller.toml` (read by BOTH the bash launchers and `pi-ctx-extension.js` through the projection, so what the agent is TOLD and what the harness ENFORCES cannot disagree). The soft threshold moved from 120000 (operator 2026-12-05) because an early yield is a LOSS for deepseek — measured, `agctl/docs/CONTEXT-ECONOMICS.md`. A caller may override both; they are validated at launch. The `context-policy.json` that used to hold them is RETIRED (Step 7C C1). |
| `PI_TRANSPORT` | `rpc` (**the estate default**, set in `.env.controller`) or `print`. Two different defaults must not be confused: **unset or empty still means `print`** in `pi-impl.sh` (a checkout that has no `pi-rpc-driver.py` must still launch), while **this estate ships `rpc`** explicitly. `rpc` starts `pi-rpc-driver.py` instead of `pi -p --mode json -- <prompt>`: only the start of the argv changes, and a live run then accepts `state`, `steer`, `abort` and `compact` through `pi-run-ctl.sh`. `print` is DEPRECATED for dispatches and must be named explicitly: the run it starts cannot be steered at all, so a dispatch needing one mid-flight correction has to be abandoned and re-run (AGC-50). A non-empty caller value beats `controller.local.env`, restored exactly like `PI_THINKING`; any other value is refused with exit 2 before the run name is claimed, and so is a missing or unreadable `pi-rpc-driver.py` beside the script. |
| `PI_RUN_CTL_FROM` | Default sender recorded in a command queued by `pi-run-ctl.sh`; defaults to `controller` and is overridden per call by `--from <name>`. The name must match `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`. |
| `PI_RUN_MODE` | `implementer` (default) or `review`. Implementer bash and user `!`/`!!` commands run through the fixed PID namespace extension; extension discovery is disabled and worktree settings cannot replace it. Review mode puts the read-only set from `pi-review-argv` in the wrapper's own argv, refuses a `PI_EXTRA_ARGS` that would widen it, appends `review-prompt-rules.md` to every prompt and records `<runs-dir>/<run>.mode` plus `<runs-dir>/session-modes/<session-id>` (before pi on resume, after pi returns on a first launch). A resume requires an exact id in a session-mode record, `.thread`, or the bounded 64 KiB head of a run `.jsonl`; matching review mode or review material remains sticky across run names, including while a first review is running. Forced name reuse persists the old session mode before retiring its `.thread` and `.jsonl`, and refuses if that mode cannot be established. A caller implementer request on a recorded review is refused. Session records are monotonic. A value supplied only by `controller.local.env` is a default for launches that name none, never a request against a record. **One-release alias of `AGENT_ROLE`** (AGC-10): `agent_role` reads it, so `PI_RUN_MODE=review` and `AGENT_ROLE=reviewer` are the same launch. The review argv it selects is `--no-extensions --no-mcp` only — the tool narrowing is reversed (2026-12-13). |
| `PI_EXTRA_ARGS` | Extra pi argv elements, one per line. Refused for the launch contract `pi-impl.sh` owns. Extension load/disable spellings are classified once and refused in both modes: implementer mode must keep its fixed namespace extension, and review mode cannot enable extensions; review mode also refuses every extra element because its argv owns the tool selection. An explicitly exported empty value suppresses a `controller.local.env` value; unset allows that local value to be used. |
| `CONTROLLER_OD_PREFER_EXPIRING` | Set to `1` to prefer the available Open Design account with the soonest recorded `window_end_epoch`; defaults to `0`. |
| `CTL_PICK` | `on` or `off` (`.env.controller`, shipped `on`; anything else refuses the launch, exit 2). `on` lets the limit-aware, probe-free picker (`ctl-pick.py`) name the route/account/model/effort for a FRESH job, review or controller launch that names no caller route key of its own (caller-origin keys are decided by `agent_role_origin`, so a `.env.controller`/.local value yields to the picker and a review wrapper's exported values skip it); a resume never re-picks. `off` keeps the static defaults everywhere. A picker refusal (exit 2) also keeps the static default, with one explanation line. Contract: DESIGN §16. Also listed in `agctl/src/agctl/controller-key-map.toml`. |
| `CONTROLLER_OD_UNKNOWN_BLOCK_SECONDS` | Positive integer seconds to block an account when a 402 has no parseable reset time; defaults to `21600` (6 hours). |
| `PI_EMPTY_RETRY_LIMIT` | Non-negative continuation count for a pi run whose final assistant message is empty (no text, no tool call); defaults to `2`, `0` disables continuation. |
| `PI_CONTINUE_PROMPT_FILE` | Canonical continuation prompt; defaults to `scripts/controller/continue-empty-completion.md`. |
| `PI_REPORT` | Optional absolute expected report path for `pi-impl.sh`; equivalent to `--report`, unset skips the report check. |
| `PI_LIVE_INTERVAL_SECONDS` | Snapshot interval for a run's `.live` liveness file; defaults to `30`, must be a positive integer. |
| `PI_LIVE` | `0` starts no liveness sidecar at all (tests and inspection runs); defaults to `1`. |
| `PI_COROUTE_THINKING` | Thinking level for the OpenAI-subscription coroute (`PI_CODEX_PROVIDER`/`PI_COROUTE_MODEL`), where an ambient `PI_THINKING` is deliberately not reused; defaults to `xhigh`. |
| `JOB_STATUS_STALL_SECONDS` | `job-status.sh`: no pi-event age that reads as `STALLED`; defaults to `600`. |
| `JOB_STATUS_HUNG_TOOL_SECONDS` | `job-status.sh`: one tool call in flight longer than this reads as `HUNG-TOOL`; defaults to `1800`. |
| `RESUME_SKIP` | Space-separated run names excluded by `resume-usage-limited.sh`. |
| `RESUME_EXCLUDE_PREFIXES` | Space-separated run-name prefixes owned by another controller; defaults to `naf-`. |
| `RESUME_MAX_AGE_MINUTES` | Recent-run scan window for `resume-usage-limited.sh`; defaults to `180`. |
| `CMRU_VENV` | Selected project engine venv used by `release-from-wt.sh`. |
| `OPENCODE_COMMAND` | OpenCode wrapper executable; defaults to `opencode` on `PATH`. |
| `OPENCODE_PROVIDER` | Provider id used with the default DeepSeek model; defaults to `opendesign_github2`. |
| `OPENCODE_MODEL` | Full OpenCode provider/model identifier; overrides `OPENCODE_PROVIDER`. |
| `NETCUP_TOKEN_FILE` | Local provider token-file location for the configured `api_check` command. |
| `REMOTE_GATE_HOSTS` | Host table used by `remote-gate.py` when it is run directly; defaults to `hosts.local.json`. `remote-gate.sh` passes its own host table explicitly. |
| `CONTROLLER_REMOTE_GATE_HOSTS` | Required by `remote-gate.sh`: space-separated aliases that may receive a gate. The host table also names acceptance hosts, so the allow-list is local policy, never inferred from the table. |
| `CONTROLLER_REMOTE_HOSTS_FILE` | Host table for `remote-gate.sh`; defaults to `CONTROLLER_HOSTS_FILE`. A relative path resolves under `CONTROLLER_HOME`. |
| `CONTROLLER_HOST_API_CHECK_REQUIRED` | Turns the provider control-panel identity check (`api_check`) ON for every host entry point: `on`/`1`/`true`/`yes` enable, `off`/`0`/`false`/`no` disable, unset means off; any other value refuses. Default `off` (operator decision 2026-12-10: a provider API outage must not block host access); identity is then proven by DNS, the pinned `known_hosts` and the on-host `guard`. Read by `hx.sh`, `host-sat-queue.sh`, `remote-gate.sh` and `remote-gate.py` through one vocabulary (`controller_flag_state`). |
| `CONTROLLER_REMOTE_API_CHECK` | Optional executable run as `<command> <alias>` INSTEAD of the host table's `api_check`. It only selects WHICH provider check runs: it does not enable one, so it has an effect only when `CONTROLLER_HOST_API_CHECK_REQUIRED` is on. Exit 0 means the provider-side identity matches. |
| `CONTROLLER_REMOTE_PYTHON` | Interpreter for the weight calculation and `remote-gate.py`; needs `tomllib` (Python 3.11+). Defaults to `python3`. |
| `CONTROLLER_REMOTE_GATE_WORKROOT` | Directory of the per-run throwaway worktree of `remote-gate.sh` (default `$CONTROLLER_HOME/remote-gate-work`). Set it outside every IDE workspace folder, for example `/tmp/ctl-remote-gate-work`; a relative value is made absolute. After a hard stop the worktree directory may remain: remove it with `git -C <repo> worktree remove --force <path>`; after a reboot or `/tmp` clear (directory gone) run `git -C <repo> worktree prune`. |
| `CONTROLLER_REMOTE_GATE_PY`, `CONTROLLER_REMOTE_GATE_PY_REF` | Explicit `remote-gate.py` path, or the git ref (default `origin/main`) its `scripts/netcup/runner/remote-gate.py` is snapshotted from into `$CONTROLLER_HOME/tools/`. The runner never comes from the commit under test. |
| `CONTROLLER_REMOTE_SLOTS`, `CONTROLLER_REMOTE_BUDGET_MB`, `CONTROLLER_REMOTE_CPUS` | The slot model, host-owned on every decision: `slots` flock slots (1..8, default 4) of `budget / slots` MiB each (default budget 5120, the gate slice's MemoryHigh) and `cpus / slots` cores each. `CONTROLLER_REMOTE_CPUS` (default 8) is the host's own core count; it is REQUIRED for admission and refused by name when it cannot hold one core per slot. A lane takes `max(memory slots, cpu slots)`. Keep one value for every caller of one host. Stop using the old program-dir tool before using this one; the controller replaces the old script with a shim. |
| `CONTROLLER_REMOTE_WEIGHTS_FILE` | Measured-peak table (default `$CONTROLLER_HOME/remote-gate-weights.tsv`, sample `remote-gate-weights.tsv.example`). A row is `<project-dir>:<lane>`, the lane's measured peak MiB, and an optional third column of measured CPU cores. |
| `CONTROLLER_REMOTE_HEARTBEAT_S`, `CONTROLLER_REMOTE_HEARTBEAT_STALL_READS`, `CONTROLLER_REMOTE_HEARTBEAT_MAX_READS` | Liveness of a remote run (AGC-55), all required: seconds between reads of the host job's `heartbeat` (default 60; the job itself writes one every 10 s), how many consecutive UNCHANGED reads mean `stalled` (default 3, a positive whole number) and a hard cap on reads (default 360, about 6 h at the shipped cadence). Reads, never seconds, decide a stall, so no verdict depends on host speed. The record is `$CONTROLLER_HOME/remote-gate-liveness/<run>.heartbeat`. |
| `CONTROLLER_REMOTE_WEIGHT_MB`, `CONTROLLER_REMOTE_SLOT_WAIT_S`, `CONTROLLER_REMOTE_WAIT_PSI`, `CONTROLLER_REMOTE_REPO_NAME`, `CONTROLLER_REMOTE_OUT` | Forced lane weight in MiB; seconds to wait for slots (default 7200, then exit 75); seconds the host job may wait for PSI (default 120); repository name on the host (default `vbpub`, this repository; never derived from the checkout directory name); result directory (default `$CONTROLLER_HOME/remote-gates`). |
| `CONTROLLER_REMOTE_DRYRUN`, `CONTROLLER_REMOTE_DRY_HOLD` | Non-empty `CONTROLLER_REMOTE_DRYRUN` stops after slot admission (nothing is sent to the host) and prints, besides the slot line, the resolved pass-through as `remote-gate.sh: EXTRA [<word>]...` and the run-gate argv it produces as `remote-gate.sh: run-gate argv: <lane> [<--base> <sha>] [<--> <extra...>]` (AGC-54: a wrong pass-through is visible in two seconds, not after a six-shard launch fails); `CONTROLLER_REMOTE_DRY_HOLD` seconds to keep the slots, for a contention check. |
| `CONTROLLER_GATE_RUN_SCRIPT`, `CONTROLLER_REMOTE_GATE_SCRIPT` | Test injection for `chain-run.sh`: the launcher used for plain lanes and for `remote:<lane>` lanes. Default: `gate-run.sh` / `remote-gate.sh` next to `chain-run.sh`. A chain's logs and marker go to `CONTROLLER_LOGS_DIR`. |
| `CONTROLLER_BACKUP_DIR` | Required by `ctl-state-backup.sh`: absolute directory for the state archives; must lie outside every git work tree. Keep it on a different volume than the state. |
| `CONTROLLER_INIT_READONLY` | Set to `1` by `ctl-doctor.sh` only: `controller_init` then creates no directory and keeps the spelling of one that does not exist. `CONTROLLER_HOME_CONFIGURED`, `CONTROLLER_LOGS_DIR_CONFIGURED`, `CONTROLLER_RUNS_DIR_CONFIGURED` are exported by `controller_init` and hold the paths before symlinks are resolved (read by the doctor; never set them). |
| `CTX_STATE_DIR` | Optional controller state directory for `hooks/ctx-hooks.py`; defaults to the nearest `.controller-state` at or above the hook input's `cwd` (else `cwd/.controller-state`). |
| `CTX_REPO_ROOT` | The checkout whose `git log` lists the merges since the last HANDOFF.md write (PreCompact note); defaults to the state directory's parent. |
| `CTX_HANDOFF_FILE` | The controller handover file (stale-state warning, read order, PreCompact note); defaults to `<state dir>/HANDOFF.md`. |
| `CTX_INFORM_AT`, `CTX_URGE_AT`, `CTX_FORCE_AT` | Controller thresholds in tokens; defaults `200000`, `250000`, `300000`. Below INFORM the controller persists and plans a voluntary stop; from INFORM (stronger from URGE) it is asked to write the handover and launch `compact-resume.sh` detached; from FORCE `pre-tool-use` denies all but the handover writes and that launch, after the grace, and the Stop hook emits `{"decision":"block",...}` when a top-level controller's turn ends above FORCE (once per fill band; suppressed by `stop_hook_active`). An invalid or non-positive value uses the default. `CTX_SOFT_CONTROLLER` / `CTX_CONTROLLER_SOFT` are gone. |
| `CTX_FORCE_GRACE` | Tool calls that still pass once FORCE is reached; default `15` (`context.controller.force_grace_calls` in `controller.defaults.toml`, raised 2026-12-25, DEC-015; legacy field `controller.force_grace_calls`, the JSON file is RETIRED); `0` denies at once. |
| `RESUME_READ_TOTAL` (`resume-read.sh`) | Output budget in bytes the per-slice caps are scaled to fit; default `28000` (the Bash tool persists output above about 30,000 chars). `0` disables the scaling. |
| `RESUME_READ_CAP_<SLICE>` (`resume-read.sh`) | Per-slice byte caps (`PRIME`, `BLOCK`, `UPDATES`, `SECTION8`, `DECISIONS`, `GIT`, `STATE`, `SUCCESSOR`, `HEADINGS`); defaults sum to the budget for each role. |
| `CTX_SOFT_AGENT` | Agent soft threshold in tokens; default `200000`. Below it an agent gets only the context marker; from it, finish or return PARTIAL with a handoff report. |
| `CTX_HOOK_ROLE` | `agent` or `controller`: the live hook's name for the session-kind override (`--session-kind` and `CTX_SESSION_KIND` win). |
| `CTX_EXTRACT_CMD` | The extract command `hooks/ctx-hooks.py` runs; defaults to `nyxloom-harness` on `PATH`. |
| `CTX_READBACK_BUDGET_TOKENS` | Readback budget for a controller session. Its DEFAULT is the typed `readback.budget_tokens` (`30000` in `controller.defaults.toml`), so an override is only the env var; a spawned session's controller passes a smaller flag or this variable. |
| `CTX_READBACK_TAIL_PROSE_TOKENS` | Recent-prose tail of the readback; its default is the typed `readback.tail_prose_tokens` (`10000`). Passed as `--tail-prose-tokens` only when the INSTALLED extract's `--help` lists that option (the 0.13.0 does not); otherwise it is left out and named in the record's `dropped` list. |
| `CTX_ESTATE_BATCH_SECONDS` | The estate digest's batch bucket, in seconds. Its DEFAULT is the typed `context.controller.estate_batch_seconds` (`180`), read by `hooks/ctx-hooks.py` through `_controller_value`; the variable is the caller's override. The bucket is also the collector's refresh slice, so the digest's detection latency is at most one bucket. |
| `CTX_ESTATE_CMD` | The collector argv the PostToolUse hook runs (AGC-52). Its DEFAULT is DERIVED: `agctl estate --digest` from `PATH`. A hook test or a wrapper points it elsewhere; an absent collector is reported as `ESTATE FAILED`, never as silence. |
| `CTX_READBACK_GOAL_FILE` | Optional file pinning the readback's goal anchor instead of the session's first prompt. Same probe rule as the tail: `--goal-file` is passed only when the installed extract lists it, else it is `dropped`. |
| `CTX_READBACK_GOAL_PROMPT` | `1` adds the session's first prompt as the goal anchor (`--goal-prompt`); implied by `CTX_SESSION_KIND=spawned`; a controller does not get it unless set. `CTX_READBACK_GOAL_FILE` wins. `--goal-prompt` follows the same probe rule as the other two. |
| `CTX_READBACK_REDACT_PATTERNS` | Regexes, one per line, forwarded to the extract as `--redact-pattern` (the flag `--redact-pattern` is repeatable too). A matching paragraph is replaced in the whole readback, tail included. The hook shows `<REGEX>` in every command it logs, stores or prints. When patterns are configured it also withholds the extract's error text from its records (nyxloom 0.13.0 prints an invalid pattern there) and rewrites the readback's `[redacted paragraph -- matched ...` placeholder lines to `[redacted paragraph]` (0.13.0 names the matching pattern there). A readback built by hand is not rewritten, so never put a literal secret into a pattern. An invalid regex makes the extract refuse, so the build fails closed. |
| `CTX_READBACK_TIMEOUT` | Seconds allowed for the readback build; defaults to `15` and is capped at the hard 20 s limit. The `extract --help` probe and the extract share this ONE budget: the probe gets at most `5` s (or all of it, if smaller), the extract what is left; nothing left is the existing `timeout` failure. |
| `CTX_HOOK_LOG` | Hook log path; defaults to `<state dir>/hooks/hook-log.jsonl`. |
| `CTX_SESSION_KIND` | `controller` or `spawned`; selects the pressure-note wording (persist and continue / handover at the soft threshold, vs finish or PARTIAL). Default: `spawned` inside an Agent-tool subagent (hook input has `agent_id`), otherwise `controller`. |

### Keys centralised by the 2026-12-09 sweep

Every row below was a literal fallback inside the script named, and is now a key
in `.env.controller` with the SAME value and the same meaning; the script reads
it with `${KEY:?}` and refuses loudly when the configuration did not load. Each
key carries an `@source <file>:<line>` comment there, and the sweep's report
(`.controller-state/agctl/reports/controller-config-sweep-20261209.md`) has the
full old-literal → key → line mapping.

| Key | Default | Script that used to carry it inline |
|---|---|---|
| `AGENT_ROLE` | `implementer` | `lib.sh` `agent_role()` — the cross-harness role (AGC-10) |
| `CODEX_RUN_MODE` | `implementer` | `codex-impl.sh` (one-release alias of `AGENT_ROLE`) |
| `CONTROLLER_RUN_FORCE` | `0` | `codex-impl.sh`, `pi-impl.sh` |
| `OPENCODE_COMMAND`, `OPENCODE_PROVIDER` | `opencode`, `opendesign_github2` | `opencode-impl.sh` |
| `PI_CTL_BIN`, `PI_CTL_STARTUP_TIMEOUT_SECONDS` | `pi`, `30` | `pi-ctl-launch.sh` |
| `PI_CTL_SEND_FROM`, `PI_CTL_MAX_SEND_BYTES` | `main`, `65536` | `pi-ctl-send.sh` (which now loads this configuration too) |
| `PI_REVIEW_POLL_SECONDS`, `PI_REVIEW_KILL_WAIT_SECONDS` | `15`, `10` | `pi-review.sh` |
| `PI_EMPTY_RETRY_LIMIT`, `PI_LIVE_INTERVAL_SECONDS`, `PI_LIVE`, `PI_COROUTE_THINKING` | `2`, `30`, `1`, `xhigh` | `pi-impl.sh` (phase 2) |
| `PI_RUN_CTL_FROM` | `controller` | `pi-run-ctl.sh` |
| `CONTROLLER_BASE_REF` | `origin/main` | `job-check.sh`, `job-status.sh` |
| `JOB_STATUS_STALL_SECONDS`, `JOB_STATUS_HUNG_TOOL_SECONDS` | `600`, `1800` | `job-status.sh` |
| `RESUME_MAX_AGE_MINUTES` | `180` | `resume-usage-limited.sh` |
| `CONTROLLER_GATE_PSI_WAIT_S` | `1800` | `gate-run.sh` |
| `CONTROLLER_REMOTE_PYTHON`, `_SLOTS`, `_BUDGET_MB`, `_SLOT_WAIT_S`, `_DRY_HOLD`, `_GATE_PY_REF`, `_REPO_NAME`, `_WAIT_PSI` | `python3`, `4`, `5120`, `7200`, `0`, `origin/main`, `vbpub`, `120` | `remote-gate.sh` |
| `RELEASE_PSI_LIMIT`, `RELEASE_PSI_POLL_SECONDS`, `BUILDX_BUILDER` | `25`, `20`, `default` | `release-from-wt.sh` |
| `RESUME_READ_PROGRAM`, `RESUME_READ_TOTAL`, `RESUME_READ_CAP_<SLICE>` | `PROGRAM-2026-11-24`, `28000`, the caps | `resume-read.sh` (which now loads this configuration too) |
| `AGENT_DEV_HOST`, `AGENT_DEV_WAIT_S` | `v1001`, `900` | `dev` |
| `CONTROLLER_OD_PREFER_EXPIRING` | `0` | `opendesign-accounts.py` |

Two of those totals were not a plain move. `codex-impl.sh` rendered
`E021_SOFT=120000`/`E021_HARD=250000` inline while the context policy had already
moved to `220000`/`252000`, i.e. the Codex route yielded at sizes the pi harness
did not agree with; it now reads the policy through `controller_policy_threshold`
(the `context-policy.json` it used to read is RETIRED, Step 7C C1).
And `CONTROLLER_GATE_SLOTS`/`RUN_GATE_PROFILE` stay OUT of this file, as the list
above says: both are read through a named accessor in `lib.sh` instead.

## `context-policy.json` — RETIRED (Step 7C C1; the typed controller configuration is the only source)

`scripts/controller/context-policy.json` was DELETED in `0f6fdd866` (Step 7C C1). The
ONE source of the worker/controller context thresholds and texts is now the typed
controller configuration: `agctl/src/agctl/controller.defaults.toml` (wheel defaults) <
host `~/.config/agctl/controller.toml` < caller env, read through
`agctl.controller_config.snapshot` (Bash `controller_policy_threshold`, Python readers),
the `controller-config-projection.mjs` JSON projection `agctl-controller-config/1` (Node
readers), or the `# @external`-checked key map (`controller-key-map.toml`). The table
below maps every legacy field to its typed key; the values are the shipped defaults
(read them from `controller.defaults.toml`, never from a literal here).

Validation is unchanged in shape: `pi-impl.sh` validates the two thresholds
(`context.worker.soft_tokens`/`hard_tokens`, when `E021_SOFT`/`E021_HARD` are unset)
before the claim, and its rendered block uses those values; the pi-only fields are
checked inside pi: an invalid field or bad variable fails that run there, it ends
`ERROR`, the reason is in `<run>.err`, and the run name is used up
(`CONTROLLER_RUN_FORCE=1` retires its records). No text in `context.texts.how` may name
`{how}`.

| Legacy field / variable | Typed key (`controller.defaults.toml`) | Meaning |
|---|---|---|
| `soft_tokens` / `E021_SOFT` | `context.worker.soft_tokens` | From this context size the agent is told to yield at the next subtask boundary; shipped `220000` (moved from `120000` on 2026-12-05: an early yield is a loss for deepseek, see `agctl/docs/CONTEXT-ECONOMICS.md`); a positive integer of at most 9 digits. `pi-impl.sh` renders it into the yield block, so it is validated before the run name is claimed. The variable, set on the launch, wins. |
| `hard_tokens` / `E021_HARD` | `context.worker.hard_tokens` | At this size the yield is forced; shipped `252000`; a positive integer of at most 9 digits and not below the soft value. Same pre-claim validation. The variable, set on the launch, wins. |
| `step_tokens` | `context.worker.step_tokens` | Growth between two status notes; shipped `20000`. |
| `window_reserve_tokens` | `context.worker.window_reserve_tokens` | The hard limit is also kept this far below the model's window (but never below half of it); shipped `40000`. |
| `hard_grace_calls` | `context.worker.hard_grace_calls` | Tool calls that still run after the forced yield begins; shipped `8`. |
| `hard_max_blocked` | `context.worker.hard_max_blocked` | Blocked calls tolerated after the grace before the run is ended; shipped `8`. |
| `texts` | `context.texts.*` | The note texts (`status`, `soft`, `soft_repeat`, `hard`, `compacted`, `blocked`, `blocked_repeat`, `how`). Fields: `{used} {window} {soft} {hard} {left} {run} {prime} {how}`. `blocked` and `blocked_repeat` must start with `[context] Blocked`, which `pi-impl.sh` reads to classify `CONTEXT-BLOCKED`. |

`context.keepalive.observed` (legacy `controller.keepalive.observed`) is keyed by exact provider and `requestedModel`.
Each entry supplies `observed_safe_ping_age_seconds`,
`response_anchor_margin_seconds` and `window_seconds`; eligible response ages
are `[observed age - margin - window, observed age - margin)`. A real assistant
record carries NO `provider` field, so the reader looks up that exact entry only
when the record names a provider, and otherwise resolves by `requestedModel`
with exactly ONE provider claiming that model; zero claimants and two claimants
are both `unknown` (ambiguity is refused, never guessed) and the watcher does
not arm. The transcript's `promptCacheRequested` remains a separate requested
lower bound and is never
used as the observed age. The measured Open Design DeepSeek entry is 6900 s
safe age minus 300 s response margin with a 600 s window (6000-6600 s, 100-110
minutes). Anthropic model entries use 3600/60/240 s: configured policy whose
numbers currently preserve the prior 3300-3540 s window, not a constant the
script holds. Missing provider/model observations stay `unknown` and do not
fall back to a one-hour window. The script retains the operator's named
110/100-minute DeepSeek values as provenance, and the controller suite asserts
that the policy-derived endpoints agree.

## `hosts.local.json`

The file follows the `remote-gate.py` private host-table shape: `hosts` maps
an accepted host alias to `ssh` (argv array), `api_check` (argv array), and
`guard` (remote shell condition). The queue additionally reads `queue_lanes`,
an array whose entries each contain exactly one `|` and non-empty project and
lane values. Host aliases must be accepted by the
installed `remote-gate.py`; its allowed-alias set is authoritative.

Example shape (replace every placeholder locally):

```json
{
  "hosts": {
    "accepted-host-alias": {
      "ssh": [
        "ssh", "-i", "/local/path/to/key",
        "-o", "UserKnownHostsFile=/local/path/to/known_hosts",
        "-o", "StrictHostKeyChecking=yes",
        "-o", "BatchMode=yes", "runner@host.example.invalid"
      ],
      "api_check": ["/local/path/to/provider-check", "accepted-host-alias"],
      "guard": "test \"$(hostname -f)\" = host.example.invalid && test \"$(cat /etc/vbpub/server-id)\" = REPLACE_ME",
      "queue_lanes": ["scripts/netcup|suite"]
    }
  }
}
```

A host that runs gates through `remote-gate.py` may also carry `runner_home`
(the runner account's home on the host), `cockpit` (the cockpit container name),
`image` (the default tester image), and per-repository `repos.<name>` entries;
these four fields are optional and validated by `remote-gate.py`, never by the
shell kit. A repository entry may contain `run_gate_min`, `run_gate_bins`,
`tester_image`, and the host-owned `env` map. Keep one table:
`remote-gate.sh`, `hx.sh` and the queue read the same file. A sanitized walk-through
of the identity-checked access flow (pin file, strict checking, on-host asserts) with
two sample aliases is in [`runbooks/host-access-template.md`](runbooks/host-access-template.md);
`ctl-doctor.sh` checks the table, key modes and pin files.

The host table's `repos.<name>.env` map supplies host-owned environment values
to that repository's gate container. For example, an operator may set
`PYTEST_XDIST_AUTO_NUM_WORKERS` under `hosts.<alias>.repos.vbpub.env` to bound
pytest-xdist when a lane uses `-n auto`. Its value must be a non-negative
decimal integer; `0` runs that invocation serially. This is a private host
setting, not a repository default. Omit it for xdist's normal automatic
selection. Run-Gate treats an empty host value as absent at the
container-forwarding boundary, so xdist also uses its normal automatic
selection without receiving an empty string. The root tester-unified
environment forwards the name, and Nyxloom's Assay lane explicitly passes it
through to pytest. Other command lanes using the same environment receive the
value too. Run-Gate and Assay do not record xdist's effective worker count, so
the configured value is policy input, not evidence of the number of workers
that ran.

`api_check` performs the provider-side identity check (for example a netcup server-details
call) and is consulted ONLY when `CONTROLLER_HOST_API_CHECK_REQUIRED` is on; the default is off,
because a provider control-panel outage must not block hosts that SSH reaches (operator decision
2026-12-10). When it does run, use an absolute command path so it works from the controller home
and from a temporary worktree. All three entry points consult the SAME switch through
`controller_host_api_check` in `lib.sh`: `hx.sh` (every invocation), `host-sat-queue.sh` (before
a lane launch and for `probe`) and `remote-gate.sh` / `remote-gate.py`. A caller that resolves its
own host table and calls `remote-gate.py` directly (the queue's `run`) inherits the switch from
`remote-gate.py`.

The remote `guard` is the check that runs ALWAYS, on every remote command, and it is the
fail-closed one: it must test the host's canonical hostname AND the provider-assigned server
identity (for example `test "$(hostname -f)" = <alias>; test "$(cat /etc/vbpub/server-id)" = <id>`),
with the expected values FIXED IN THE HOST TABLE beside the ssh argv -- never values the far side
reports back and compares with themselves. The alias-specific expectations in the table, the
explicit `user@address` in the ssh argv and the alias-bound pinned `known_hosts` file are what
tie the switch-off path to the intended host: an answered SSH to that alias proves DNS/address
and liveness, and the guard then proves the machine behind it is that host. Do not put private key contents,
provider token contents, or real server addresses in the example file.

The queue's resource limits are environment overrides for operator policy,
not host identity data. They are optional; defaults are documented in the
runner README and can be changed through the local environment file when the
operator's policy changes.

## Naming model/account/provider keys: (ROLE, PROVIDER), never the harness

A key that names a tool or a launcher (`CODEX_TMUX_MODEL`) names the wrong thing: `sol` is reachable
through codex AND through pi, and `tmux` is how a process is started, not what it runs. A model choice
is a function of the **role** a session plays and the **provider/account** it draws from:

```
CTL_ACCOUNT_<ROLE>_<PROVIDER>   account label within the provider (model-defaults.json resolves it)
CTL_MODEL_<ROLE>_<PROVIDER>     model slug, must be ENTITLED for that account
CTL_EFFORT_<ROLE>_<PROVIDER>    OVERRIDE only; the default is the model's own (model-defaults.json)
CTL_HARNESS_<ROLE>              separate axis: which binary runs the session (pi|codex|claude)
```

`<ROLE>` = `CONTROLLER` (the long-lived session), `JOB` (implementer/headless work), `REVIEW`
(adversarial review), `WINDOW` (a manually opened interactive session). `<PROVIDER>` =
`OPENAI` | `OPENDESIGN` | `ANTHROPIC` | `OPENROUTER`. Effort is NOT duplicated per provider: it is a
property of the model, measured in `model-defaults.json`; a role key exists only to override it.

| current key | value | proposed key | status |
|---|---|---|---|
| `CTL_ACCOUNT_WINDOW_OPENAI` / `CTL_MODEL_WINDOW_OPENAI` | github2 / gpt-6-sol | (already conformant) | **MIGRATED** |
| `PI_CTL_PROVIDER` | opendesign_volker | `CTL_ACCOUNT_CONTROLLER_OPENDESIGN=volker` | pending |
| `PI_CTL_MODEL` | deepseek-v4.1-flash-eco-1214 | `CTL_MODEL_CONTROLLER_OPENDESIGN` | pending |
| `PI_CTL_THINKING` | high | derived (deepseek default high) | pending |
| `PI_ROUTE` / `PI_MODEL` | deepseek-pi-volker / deepseek… | `CTL_ACCOUNT_JOB_OPENDESIGN` / `CTL_MODEL_JOB_OPENDESIGN` | pending |
| `PI_THINKING` / `PI_COROUTE_THINKING` | high / xhigh | `CTL_EFFORT_JOB_OPENDESIGN` (override) | pending |
| `CODEX_ROUTE` | luna | `CTL_MODEL_JOB_OPENAI` (model id today: `CODEX_MODEL_LUNA` / `CODEX_MODEL_SOL` in `.env.controller`) | pending |
| `CODEX_REVIEW_MODEL` / `CODEX_REVIEW_EFFORT` | gpt-6.2-sol / medium | `CTL_MODEL_REVIEW_OPENAI` / `CTL_EFFORT_REVIEW_OPENAI` | pending |
| `OPENCODE_PROVIDER` | opendesign_github2 | `CTL_ACCOUNT_JOB_OPENDESIGN=github2` | pending |

The `pending` rows are a MIGRATION package, not half-renamed now: each consumer name appears in
run records and in another project's code (`nyxloom`), so the old key must read as a derived alias
(`OLD=$NEW`) for one release. The rule for anything new: if a name contains a harness, a launcher or
a transport, it is naming the wrong axis.

## Pane targeting helpers

`CTL_PANE_SHELL_COMMANDS` (`.env.controller`, default `bash zsh sh fish`) is the
space-separated list of `pane_current_command` values that a controller launcher
(`ctl start` / `ctl resume` with `--pane %N|name`) may replace in an existing
pane; a dead pane (`pane_dead=1`) is always replaceable and any other live
process is refused (exit 2).

`CTL_PANE_EXIT_SHELL` (`.env.controller`, default `bash -l`) is the shell command
words a controller pane is respawned into when its harness exits (CTL-239). The
launchers register a pane-scoped one-shot tmux `pane-died` hook
(`lib.sh controller_pane_exit_shell_hook`) whose payload sets the pane option
`@vbpub_harness_exited=1`, unsets the hook, turns `remain-on-exit` off for the
respawned shell and runs `respawn-pane -c <cwd> -- <CTL_PANE_EXIT_SHELL>` in the
pane's cwd. The marker is the durable exit evidence waiters read
(`controller_pane_harness_exited`, `ctl-pane.sh exists`, stale-check reads); a
host overrides the shell in `.env.controller.local` (for example `zsh -l`).
Override it there rather than on a command line: the value is passed through
tmux's command list, so it must be a plain word sequence (no `;` or newline).
