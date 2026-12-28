# External holistic review: controller configuration and agctl TOML

**Revision reviewed:** HEAD `77b4a4d8cc` plus 41 working-tree paths. The brief named `e43921298`; that was no longer HEAD when I reviewed. I included the untracked `ctl-start.py`, `pi-ctl-wait.sh`, its test, and the 2026-12-27 decision document. **I changed no files.**

## Findings

### BLOCKING — A refused start can change the active session registration

A fresh Claude start calls `ctl-start.py prepare` before checking whether tmux exists or whether the target pane can be replaced ([claude-window.sh:259](/workspaces/vbpub/scripts/controller/claude-window.sh:259), [claude-window.sh:306](/workspaces/vbpub/scripts/controller/claude-window.sh:306), [claude-window.sh:348](/workspaces/vbpub/scripts/controller/claude-window.sh:348)). Preparation registers the new session, replacing the topic’s index row ([ctl-start.py:390](/workspaces/vbpub/scripts/controller/ctl-start.py:390), [ctl-compact.py:539](/workspaces/vbpub/scripts/controller/ctl-compact.py:539)). Thus a start refused for a live pane, missing tmux, or a later launch failure can leave the recorded session pointing at a conversation that never started. Pi also prepares before its pane and lock checks ([pi-ctl-launch.sh:404](/workspaces/vbpub/scripts/controller/pi-ctl-launch.sh:404), [pi-ctl-launch.sh:456](/workspaces/vbpub/scripts/controller/pi-ctl-launch.sh:456), [pi-ctl-launch.sh:533](/workspaces/vbpub/scripts/controller/pi-ctl-launch.sh:533)).

Preflight the target and launch prerequisites before publishing ownership. Commit the new registration only when the harness start has been confirmed, with a defined recovery path if confirmation fails. Add a fixture test that compares `index.tsv` and topic files before and after each refusal. The current live-pane test checks only exit status and wording ([test-ctl-start.sh:145](/workspaces/vbpub/scripts/controller/tests/test-ctl-start.sh:145)).

### BLOCKING — Pi’s advertised unknown-topic start has an unreliable creation path

The launcher says a fresh unknown topic is auto-created ([pi-ctl-launch.sh:13](/workspaces/vbpub/scripts/controller/pi-ctl-launch.sh:13)). It first tries `ctl prime` from `PATH`, without passing the selected state root, and ignores failure ([pi-ctl-launch.sh:292](/workspaces/vbpub/scripts/controller/pi-ctl-launch.sh:292)). It then requires that PRIME file *before* calling `ctl-start.py prepare` ([pi-ctl-launch.sh:384](/workspaces/vbpub/scripts/controller/pi-ctl-launch.sh:384), [pi-ctl-launch.sh:404](/workspaces/vbpub/scripts/controller/pi-ctl-launch.sh:404)). If `ctl` is unavailable or points to another installation, the promised creation refuses or targets the wrong root. The later prepare call also discards its error. The Pi extension can attempt registration at session start, but logs and continues when that registration fails ([core.mjs:2129](/workspaces/vbpub/scripts/controller/pi-ctl/core.mjs:2129)).

Use the local `ctl-start.py prepare` as the single topic and PRIME creator, pass the selected root, and treat its failure as a launch refusal. Keep registration failure visible and fatal where registration is required for ownership. Test the launcher with an unknown topic, a custom state root, and no `ctl` on `PATH`; the existing auto-create test exercises the helper directly ([test-ctl-start.sh:76](/workspaces/vbpub/scripts/controller/tests/test-ctl-start.sh:76)).

### IMPORTANT — Configuration still has independent readers with different semantics

Shell entrypoints use `.env.controller`, then `$CONTROLLER_HOME/.env.controller.local`, then the caller environment; empty caller values fall through ([lib.sh:393](/workspaces/vbpub/scripts/controller/lib.sh:393), [lib.sh:418](/workspaces/vbpub/scripts/controller/lib.sh:418)). `agctl` resolves named TOML files through its live config directory, legacy home, and shipped defaults ([config.py:344](/workspaces/vbpub/agctl/src/agctl/config.py:344)). Yet `agctl estate` independently parses two shell files for stall and hung thresholds, rather than asking either loader ([estate.py:901](/workspaces/vbpub/agctl/src/agctl/estate.py:901)). That parser takes the first matching assignment and does not implement the shell loader’s last-assignment, expansion, explicit host-file, or legacy-name behavior. It can therefore report a different threshold from the controller script using the same configuration.

Move these reads through one typed resolver and return each effective value with its source. Until then, a migration that changes only launchers will leave `agctl estate` reading retired policy. This is a concrete instance of the architecture concern already recorded in the December 18 review; the duplicate `estate` reader is the additional boundary that the migration plan must cover.

### IMPORTANT — The proposed TOML home does not yet accept controller settings

`agctl.toml` currently rejects every unknown top-level table; `[controller]` would fail ([config.py:751](/workspaces/vbpub/agctl/src/agctl/config.py:751), [config.py:776](/workspaces/vbpub/agctl/src/agctl/config.py:776)). There is no shipped `agctl.defaults.toml` among the named defaults, and an absent `agctl.toml` is accepted ([config.py:770](/workspaces/vbpub/agctl/src/agctl/config.py:770), [config.py:866](/workspaces/vbpub/agctl/src/agctl/config.py:866)). Putting controller policy there requires an explicit schema and default-source decision; merely adding tables to a host file cannot work. `ctl config` currently reports only the shell layers ([ctl:323](/workspaces/vbpub/scripts/controller/ctl:323)), so it would also give an incomplete account during migration.

### IMPORTANT — Route and model policy is duplicated and has already diverged

The shell file sets `PI_CTL_MODEL`, `PI_MODEL`, Codex model keys, and `CTL_MODEL_WINDOW_OPENAI` ([.env.controller:50](/workspaces/vbpub/scripts/controller/.env.controller:50), [.env.controller:120](/workspaces/vbpub/scripts/controller/.env.controller:120), [.env.controller:199](/workspaces/vbpub/scripts/controller/.env.controller:199), [.env.controller:234](/workspaces/vbpub/scripts/controller/.env.controller:234)). The shipped route registry separately names model, provider, account, effort, and harness ([routes.defaults.toml:18](/workspaces/vbpub/agctl/src/agctl/routes.defaults.toml:18)). For example, `CODEX_MODEL_SOL` and `CODEX_REVIEW_MODEL` are `gpt-6-sol`, while agctl’s `review-sol` route names `gpt-6.2-sol` at `medium` effort ([.env.controller:235](/workspaces/vbpub/scripts/controller/.env.controller:235), [.env.controller:251](/workspaces/vbpub/scripts/controller/.env.controller:251), [routes.defaults.toml:29](/workspaces/vbpub/agctl/src/agctl/routes.defaults.toml:29)). These may represent different intended routes; the names and current readers do not establish that. A single model update will not update both paths.

Put route identity and defaults in `routes.toml`, provider and account facts in their existing registries, and prices in `models.toml`. Make controller-specific settings refer to a route ID. Resolve the final launch tuple once and report it before launch, consistent with DEC-021’s longer-term selection goal.

### IMPORTANT — The tests and adopter docs do not yet guard the migration contract

`test-config-centralized.sh` reads keys only from `.env.controller` ([test-config-centralized.sh:56](/workspaces/vbpub/scripts/controller/tests/test-config-centralized.sh:56), [test-config-centralized.sh:331](/workspaces/vbpub/scripts/controller/tests/test-config-centralized.sh:331)). `test-controller-config.sh` pins the shell loader and its provenance ([test-controller-config.sh:71](/workspaces/vbpub/scripts/controller/tests/test-controller-config.sh:71)). Neither will detect a missing TOML key, a stale shell key after cutover, or a mismatch between shell, Python, and Node projections. The new start test compares PRIME.md to itself, so that assertion cannot detect a change ([test-ctl-start.sh:88](/workspaces/vbpub/scripts/controller/tests/test-ctl-start.sh:88)). The README still lists `new` as a `ctl` verb after its removal ([README.md:38](/workspaces/vbpub/scripts/controller/README.md:38)); its setup directs adopters to the shell override ([README.md:55](/workspaces/vbpub/scripts/controller/README.md:55)).

Replace the self-comparison with a saved before image, add cross-reader precedence and provenance tests, and update README, design guide, consumer guide, and configuration examples in the same migration steps.

### MINOR — The detached Pi waiter reports a paste before attempting it

`pi-ctl-wait.sh` prints “pasted UNSENT” before `tmux load-buffer` and `paste-buffer` can fail ([pi-ctl-wait.sh:41](/workspaces/vbpub/scripts/controller/pi-ctl-wait.sh:41)). Emit success after both commands succeed; report a distinct paste failure without implying delivery.

## Recommended configuration design

I recommend **`controller.toml` plus shipped `controller.defaults.toml`, using agctl’s existing `resolve()`**. Keep the existing named files for their current jobs:

| File | Ownership |
|---|---|
| `controller.toml` | Controller operation: pane policy, readiness, messaging limits, gate orchestration, context policy, commands and paths |
| `routes.toml` | Harness, provider, account, model, effort, and route-specific continuation |
| `providers.toml` / `accounts.toml` | Service and account facts, credential references |
| `models.toml` | Model facts and prices |
| `agctl.toml` | Registry paths, selection and role profiles already owned there |

Give `controller.toml` a required `schema_version` and typed tables such as `[controller.pane]`, `[controller.pi]`, `[controller.gate]`, `[controller.remote]`, and `[controller.context]`. Keep host resource facts required or host supplied; do not copy `CONTROLLER_GATE_SLOTS`’ host-specific fallback into a shipped file merely to make conversion easy. Migrate `context-policy.json` only when every hook and Pi reader can use the same resolved projection. The existing `[context]` in `agctl.toml` describes algorithm sample sizes, not the controller pressure ladder ([config.py:69](/workspaces/vbpub/agctl/src/agctl/config.py:69), [config.py:125](/workspaces/vbpub/agctl/src/agctl/config.py:125)).

The alternative is `[controller.*]` inside `agctl.toml`. It gives an operator one live file but needs a shipped `agctl.defaults.toml` and changes the strict root schema. It also couples high-churn host/controller settings to registry and selection settings. A second alternative is to preserve `.env.controller` indefinitely and have agctl call its loader; that preserves shell expansion but defeats DEC-019 and keeps an executable config language. I would use it only as a transition adapter.

The **Python resolver should be the only evaluator**. It should produce a typed, source-attributed snapshot. Bash can request a checked, NUL-delimited environment projection and export its entries without `eval`; Node can receive the same resolved subset as structured JSON or explicit inherited environment values. Both adapters must check the resolver’s own exit status before using output. The selected files use agctl’s existing explicit path → `~/.config/agctl/` → legacy `$CONTROLLER_HOME/` → shipped default order. Within resolved settings, preserve nonempty caller environment overrides; record the existing keys for which an explicitly empty caller value means “clear” rather than “fall through,” since the documentation already describes that distinction for `PI_EXTRA_ARGS` ([CONFIGURATION.md:148](/workspaces/vbpub/scripts/controller/docs/CONFIGURATION.md:148)). `CONTROLLER_HOME` and XDG remain bootstrap inputs needed to locate configuration.

Use TOML arrays for `CTL_PANE_SHELL_COMMANDS` and other lists; validate each element instead of splitting a string in shell ([.env.controller:204](/workspaces/vbpub/scripts/controller/.env.controller:204)). Represent command settings as executable plus argument arrays where possible, and resolve paths against a stated base. TOML multiline strings can preserve `*_TEXT` bytes, including intentional final newlines, but need byte-for-byte migration tests against the current `$'...'` values. Shell command substitutions in host config cannot be carried across as executable TOML: evaluate each existing use during migration and replace it with a derived value, a path reference, or a required host value. Preserve historical `@source` notes beside migrated keys or in a machine-checked migration map; runtime provenance should name the actual selected file, layer, key, and caller override without printing credentials.

## Separately landable migration

1. **Add the typed reader and observability.** Ship the schema, defaults, resolver projection, and a read-only `ctl config` view showing effective source per key. Keep launch behavior on the shell loader. Compare old and new effective non-secret values in fixture roots. Rollback: stop invoking the new reader.

2. **Convert one consumer class at a time.** Start with a low-risk Python reader such as `agctl estate`, then Node’s policy projection, then shell launch adapters. Each adapter consumes the same snapshot. During this step, `.env.controller.local` remains a compatibility input, translated through one legacy adapter with warnings. Check the current tests’ caller > host > shipped and empty-value cases, plus malformed-file refusal. Rollback: select the old adapter for that consumer; retain both files.

3. **Flip the live host source.** Move reviewed host settings to `~/.config/agctl/controller.toml`; prefer it over the legacy shell file and warn when the latter is shadowed. Compare the effective snapshot before allowing a launch, especially routes, account homes, gate paths, and context thresholds. `ctl config` must show the exact source chosen. Rollback: remove or rename the live TOML file to restore the legacy reader; do not silently merge the two.

4. **Retire the shell files and adapters.** Only after every shell, Python, and Node consumer uses the projection, remove `.env.controller`, its host search, and the independent `estate` parser. Replace the no-inline-default scan with a schema-aware check over shipped TOML, consumer mappings, allowed derivations, dead keys, and public examples. Keep a versioned migration command or clear refusal for old host files.

DEC-019 is therefore **partly implemented, not close to complete**. There are 105 `.sh`, 36 `.py`, and 6 `.mjs` files in `scripts/controller` by filename inventory, including tests and helpers. The new `ctl-start.py` moves creation logic toward Python, but `ctl`, both pane launchers, the new waiter, and configuration decisions still live in Bash; Pi’s extension retains its own defaults ([core.mjs:38](/workspaces/vbpub/scripts/controller/pi-ctl/core.mjs:38)). The next useful boundary is a resolved launch specification and one config projection, then thin harness execution adapters. DEC-020’s state triage is separate and should not be treated as completed by a config migration.

## Verification and limits

I ran `scripts/controller/ctl --help` (exit 0) and `git diff --check HEAD` (exit 0), and inspected code, documentation, tests, configuration filenames, HEAD, and working-tree status. I ran no test suite, mutation suite, launcher, tmux command, or live-state operation. I made no tree changes. The start-path findings follow from control flow; a fixture gate exercising the exact refusal paths would establish their observed outcomes. I did not inspect credential values or the live session index.