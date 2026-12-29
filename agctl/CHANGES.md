# Changelog

All notable changes to `agctl` are recorded here.

## [Unreleased]

- AGC-85: `agctl estate` decides gate-slot and run-lock occupancy with a non-blocking kernel
  `flock` probe on each lock file (opened read-only, `LOCK_EX | LOCK_NB`, unlocked and closed at
  once — the read `remote-gate.sh status --occupancy` takes) instead of `/proc/locks`, which
  reports provably held bash `exec {fd}` flocks as free. `sources.LockTable` is now a stateless
  probe (`LockTable()`; `parse_proc_locks`/`read_proc_locks`/`LockEntry` are retired with
  `PROC_LOCKS`); a held lock reports the lock file's own `pid=<n>` record as holder pid when it
  parses, else none; a file that cannot be opened or probed is `unknown`, never `free`. README
  and estate/runs docstrings restated to match.
- Step 6 wording follow-up (2026-12-29): the controller-config snapshot header, `agctl config`
  CLI/help text, `agctl/README.md` and the module docstring no longer say "shadow mode" — the
  typed snapshot is live since 2026-12-29 (launchers read it through `lib.sh`, default `toml`;
  legacy `.env.controller.local` only under `AGCTL_CONTROLLER_CONFIG_LEGACY=1`). No behaviour
  change; `test_controller_config.py:589` asserts the new header.
- Step 6: the controller host-configuration source default is `toml` since 2026-12-29 (was
  legacy; `lib.sh` `controller_config_source()`); the `controller.defaults.toml` header now
  describes the typed host `~/.config/agctl/controller.toml` as the live source rather than
  shadow mode, and `docs/CONSUMERS.md` / `docs/design/agctl/DESIGN.md` state the flip and the
  `AGCTL_CONTROLLER_CONFIG_LEGACY=1` rollback.
- Step 7 (7A/7B/7C): `agctl.controller.templates` is composed by the `h-*-job.sh` wrappers via
  `scripts/controller/ctl-templates.py` (7A, `a7ba43d2e`); `ctl compact` executes through
  `agctl.controller.compaction.compact()` with detached `spawn_helper`/`launched-detached`
  launch and `AGCTL_COMPACT_EXECUTOR` rollback (7B, `df3df63f7`); `scripts/controller/context-policy.json`
  is retired (deleted in `0f6fdd866`), the typed `agctl/src/agctl/controller.defaults.toml` /
  host `controller.toml` snapshot is the one source of the context/worker thresholds and
  texts, and `tests/test-config-centralized.sh` checks schema / live consumers / mutation
  ownership (7C, `a8ffe2be9`).

- CTL-238: `agctl/src/agctl/selection.defaults.toml` ships the `[[selection]]` policies a fresh
  install runs on when `agctl.toml` declares none (`controller` → `od-eco`, `od-eco-github2`;
  `implementer` → `impl-github2-luna`, `impl-volker-luna`; `reviewer`/`series-reviewer` →
  `review-sol`; read through `config.resolve("selection.toml")`, warning held on `Config` until
  `selection_policies(config)`); `routes.defaults.toml` gained `od-eco-github2` and
  `impl-volker-luna`. `agctl limits --from-shell <file> [--json]` (`limits_shell.py`) converts a
  `scripts/controller/ctl-limits.sh --json` document into `agctl-limits/1` observations/hints
  (pure document join, attribution by `auth_home`, never probes). The limit-aware picker
  (`scripts/controller/ctl-pick.py`, `ctl pick`) uses both. Docs: DESIGN §16, README,
  `docs/DESIGN-GUIDE.md`, `docs/CONSUMERS.md` 7b.

- DEC-016: per-model pricing table `agctl/src/agctl/models.defaults.toml` (shipped default, layered through `config.resolve` with `~/.config/agctl/models.toml` overriding): `[model."<id>"]` carries `input`/`output`/`cache_read` (USD per million tokens) and an optional `factor` multiplying all rates; `[provider."<p>".model."<id>"]` overrides factor and/or rates per provider (a `[[role_profile]]` names `provider = "<p>"` to pick it). Shipped deepseek prices: base $0.30/$1.20/$0.006 per M, eco (`deepseek-v4.1-flash-eco-1214`) at `factor = 0.27` (effective 0.081/0.324/0.00162); `deepseek-v4-pro`/`deepseek-v4-flash` prices are marked UNVERIFIED. `config.ModelPrice` gains `effective()` (factor applied). `[[role_profile]]` now references its model and does NOT repeat prices: a repeated price key for a table-priced model refuses, and an unknown model with neither a table entry nor explicit prices refuses naming the file/table/key. `advice_values()` emits the EFFECTIVE pricing in the existing `pricing` dict shape, so `Pricing(**config['pricing'])` consumers are unchanged and `factor` never appears in the strict `Pricing` dict.
- AGC-68 corrects SEVEN help examples that could never run — `pi`'s three named a `check` subcommand the verb does not have, `auth`'s two named `reseed`, and `resume`'s two omitted the REQUIRED `--resume REF` — and adds `agctl/tests/test_help_examples_parse.py`, which parses EVERY example in the built registry (the 27 behind the five delegated verbs included) and floors both the total and the delegated share, so an emptied or shrunken registry cannot pass vacuously.
- AGC-66 enables Claude Code with `anthropic` and `openai-compatible` dialects and derives provider dialect validation from the same capability table; shipped route defaults and effort values are unchanged.
- AGC-61 adds `ctl state prune` for plan-bound, atomic multipart STATE section edits with protected pointers and before/after receipts.

### Monitors are a session subscription and the hook delivers a batched digest (AGC-52)
- `agctl watch add|list|remove` records what a SESSION cares about (`gate|run|lease|launch` plus
  a selector) as ONE record keyed by the session id under the jobs home, so a subscription
  outlives a context window and a successor reads its predecessor's. Identity is
  `kind:selector`; `add` MERGES, `list` on an absent registry is empty rather than an error, and
  `remove` of an unknown id refuses and lists the ids it knows. `list` is read-only; `add`/`remove`
  write only the caller's own record.
- `agctl estate --digest` prints the header text UNCHANGED and then one digest section of the four
  triggers a controller must look at: a gate verdict that is not PASS (`BUDGET_EXCEEDED` marked
  `UNPROVEN` when the lane log shows `0 SURVIVED`/`0 FAIL`, AGC-51), a run that ENDED and nobody
  acted on, a run STALLED or a tool HUNG past its configured threshold, and a launch that is
  unsteerable (`.transport` = `print`) or a tool call a permission check BLOCKED. Every row names
  the evidence file to open. Two calls on an unchanged estate print byte-identical text, which is
  the property the delivery rests on. `--json --digest` is refused (exit 2) like `--json --header`.
- The `MONITORS` line of the header now reads the watch registry, so the estate design's
  `monitors: see prose` (`docs/design/agctl/DESIGN.md` section 3) is gone.
- `scripts/controller/hooks/ctx-hooks.py` (the PostToolUse delivery) collects the digest at most
  once per `estate_batch_seconds` bucket, caches it in
  `<state>/hooks/estate-<session>-<who>.json`, and injects it ONLY when it changed (bounded to the
  hook's 9,000-character cap, alongside the pressure note). The first successful collection is a
  silent baseline; a collector that cannot deliver prints `ESTATE FAILED: <bounded reason>`, so
  silence means "nothing changed" rather than "the watcher is dead". `PreToolUse` records ONE
  content-free `blocked-call` line (tool and a bounded reason, never the call's arguments) at both
  deny sites, which the digest reports; nothing in the hook auto-approves a denied call.
- New configuration: `estate_batch_seconds` in `scripts/controller/context-policy.json`'s
  `controller` block is the ONE owner of the bucket, with `CTX_ESTATE_BATCH_SECONDS` as the caller
  override; `CTX_ESTATE_CMD` points the hook at a different collector (`agctl estate --digest`
  is derived from PATH otherwise). No literal default lives in a script.

### Context: `is_sidechain` on every canonical event, and a `context lifetime` verb (AGC-44 residue)
- **AGC-44 want 1 is landed.** Both readers now put `is_sidechain` on EVERY canonical event they
  emit — `session_start`, every marker (including the `in_place_compaction` one derived from
  `compactMetadata`), and every request. Claude's value is the entry's own `isSidechain` flag,
  read as `false` when the entry states none (measured 2026-12-17, keys only: a main transcript
  carries `false` on its user/assistant/system/attachment entries and no key on its filler
  entries, while a `<sessionId>/subagents/agent-*.jsonl` transcript carries `true` on those same
  four types — 984 such files on this host); a non-boolean value is refused with its line, and
  one response may not mix sidechain and main-chain content-block lines. **Pi records no such
  field at all** (measured 2026-12-17 over 12 real v3 sessions, 3,433 records of the seven entry
  types the format uses; the only parent-like key is `parentId`, the in-session entry tree), so
  the Pi reader states `false` on every event and its docstring carries that measurement instead
  of leaving a bare literal.
- Every request also carries `tool_calls`, counted from Claude's `tool_use` blocks over the
  response's content-block group (1–11 per response measured) and from Pi's `toolCall` blocks on
  the finalized assistant message (19 of 19 `toolUse` messages carried one; 19 `toolResult`
  messages matched them, `pending` streaming messages are skipped before the count).
- **AGC-44 want 4 is landed** as `agctl context lifetime` (a new verb in the existing
  `agctl context` surface, not a new top-level command, because it reads the same three inputs
  `advise` does and needs no configuration). It groups events into resume-to-yield intervals
  following decision §4g: a lifetime ends at `handoff_complete` (a completed self-yield),
  `in_place_compaction` or `session_end`, and `preparing_handoff` stays inside the interval it
  ends. Each interval reports its four token classes, its tool-call count, `closed`/`closed_by`
  and the grouping key `(role, model, effort, blocks, task class)`. Chains are keyed by
  `(session_id, is_sidechain)`, so a subagent's interval is never pooled with its parent's.
  `role`/`model` come from that chain's own `session_start`; `effort`, `blocks` and `task_class`
  are the literal `unknown` with their reason in `derivation` — the event surface carries none of
  them, and a substituted guess is the defect, not the fix. Output schema is
  `context-lifetime/1`; `examples/context/events.jsonl` gained the now-required
  `is_sidechain`, and README, DESIGN-GUIDE, CONSUMERS and CONTEXT-ECONOMICS are updated with the
  new event keys and verb.

### Shipped defaults are named `.defaults.toml`, and `~/.config/agctl/` decides (AGC-45)
- The three registry files are renamed `providers.defaults.toml`, `routes.defaults.toml` and
  `accounts.defaults.toml`. `.sample` read as "copy this", which is the opposite of what they are:
  they ARE the product defaults, ship as package data and are replaced on every release. The
  rename is whole — `pyproject.toml` package-data, the modules' docstrings, `README.md`,
  `docs/{CONSUMERS,DESIGN-GUIDE}.md`, `docs/design/agctl/{DESIGN.md,PLAN-2026-12-13-controller-seat.md}`
  and the loader tests all move together, and `test_cli_entry` now fails when a
  `src/agctl/*.toml` path CONSUMERS.md documents is absent from the package or from package data.
- **`~/.config/agctl/` is read, and it wins.** Before this change nothing under `src/agctl/`
  mentioned `XDG_CONFIG_HOME`: the readers took `$CONTROLLER_HOME/<name>` (`~/controller`) and a
  value placed in the operator's agreed live-config home did nothing — silently. ONE resolver
  (`config.resolve`) now chooses every named file — `providers.toml`, `routes.toml`,
  `accounts.toml`, `agctl.toml` — in this order: an explicit `--registry`/`AGCTL_TOML` value, then
  `~/.config/agctl/<name>` (or `$XDG_CONFIG_HOME/agctl/<name>`), then `$CONTROLLER_HOME/<name>`
  with a `[WARN]` on stderr naming the file, then the shipped `<name>.defaults.toml` with a
  `[WARN]` naming the default. A legacy file that the live-config home shadows warns too, so a
  dead copy cannot masquerade as a live one.
- An explicitly named `--registry /x/routes.toml` still takes its `providers.toml` from that file's
  own directory, and refuses by name when it is absent; the payload builders now receive both
  resolved paths instead of joining `routes_path.parent` (which reads the wrong name once the path
  is the shipped `routes.defaults.toml`).
- A missing file in every layer is still a refusal, and it now lists the three paths it tried.
  Nothing moves the legacy files: the resolver reads them second, and a host migrates its own when
  ready (the operator's "not in scope" for AGC-45).
- Tests: the shipped-default chain has witnesses for a config/legacy DISAGREEMENT (the config file
  wins and the legacy file is named), for a default-only host (the default loads and the warning
  names it), for the no-layer refusal, and for `agctl.toml` resolving through the same order.


### Claude Code transcript input for context advice
- AGC-44. `agctl context advise --claude-session PATH --role ROLE` now maps Claude's four
  usage counts into the same canonical events as Pi. It refuses mixed session ids, model
  changes and misplaced state markers; `compactMetadata` stays additive through
  `read_claude_compactions` while the event stream uses `in_place_compaction`.
- AGC-44 fix. One request is now emitted per `message.id`, not per JSONL line: Claude writes
  one line per content block of one response with the whole usage repeated (2.04x measured on a
  real transcript), so the row sits at the group's first line and uses the first member with
  non-zero input tokens; an all-zero group becomes no request. `<synthetic>`/API-error placeholders
  are skipped before the one-model rule. `--start-point LINE|UUID` observes only the segment from
  that entry, because a real transcript begins warm and a whole one is refused with that remedy.
  The reader streams twice (validate, then emit): 291 MB measured at 42 MiB peak RSS instead of
  materialising the file. The parse refusal wording and the marker vocabulary moved to
  `context/transcript.py` so the Pi and Claude readers share a contract.

### controller-handover: the plan path is the role's own, and resume-read prints it (2026-12-16, AGC-43)
- Step 3 no longer says "Update `plan.yaml`": it names the derived path (`.controller-state/../plan.yaml` for
  the main controller, `.controller-state/<role>/plan.yaml` for a project role), says `resume-read.sh <role>`
  prints it as the PLAN slice, and says a controller never edits another role's plan -- the bare `plan.yaml`
  is what made a project controller write main's.

### Classify review receipts and material in the estate reader (2026-12-16)
- AGC-38 r3. The run scanner now classifies `.review` receipts, legacy `.review/` material,
  `.review-d/` material, and anomalous paths (including dangling symlinks) before its generic
  file/directory scan. Legacy material and anomalies cannot make a successful `.done` appear
  ended; the estate run detail includes each present review-path class.

### One account registry and an allowance reader that cannot invent a figure (2026-12-15)
- AGC-11. Account identity lived three ways (`model-defaults.json`, `account-home.py`, each
  wrapper's own route case). `agctl accounts` now reads ONE `accounts.toml` (nine labels,
  including the missing `pi:openai-codex-*`), reports each label's harness, provider and
  credential location, and says whether that credential resolves — never an allowance figure
  (records §12.2 keep readiness and allowance apart).
- `agctl limits` reports every account with a CLASS. Codex is `live`: measured on
  codex-cli 0.177.4, `account/rateLimits/read` answers over the app-server and costs no
  inference (`account/rateLimits` without `/read` is REFUSED, so the name is pinned to the
  one that answered). Everything else is `unknown` — `used_percent` is None, never 0 — and
  Open Design's local `blocked_until_epoch` is a HINT, ordering only, with the provider's
  402 as authority.
- Three defects were measured while writing it, each fixed: reporting only `primary`
  rendered a nearly-exhausted account as untouched (live response: primary 0 % beside
  secondary 72 %); the readiness check assumed `auth.json` for every harness, so a
  WORKING Anthropic subscription read as not-ready (pi writes `auth.json`, Claude Code
  writes `.credentials.json`); and a key account that also names an `auth_home`
  (`codex:opendesign-*`) was judged on the home and read as ready with no usable key.
- `blocked_until_epoch: 0` is upstream's "nothing recorded" sentinel, so a zero is not a
  hint. The app-server handshake writes its lines one at a time: a single write of all
  three lets the server close the pipe before it answers.

### The estate's R0/R1/R3 gate is declared and wired (2026-12-15)
- AGC-5. agctl declared only an ad-hoc pytest lane, so a release could not claim the estate's
  R levels and nothing proved the gate REJECTS a seeded defect. `assay.toml` now declares the
  `agctl` lane at rigor R0/R1/R3 with the 100% line+branch floor, judged over the PARSER
  surface (`sources.py`, `runs.py`, `estate.py`, `gitstate.py`, `routes.py`, `providers.py`,
  `state.py`, `creds.py`, `jobs.py`, `capability.py`, `bounded.py`, `config.py`, `context/`).
  The three `*cli.py` shims, `__init__.py` and `__main__.py` are deliberately not targets --
  they bind argparse to functions the suite covers, and mutating an argument string proves
  nothing about a reader's decision. R3 canary = import-break in `sources.py`, which every
  CLI path imports, so the suite fails at collection.
- `run-gate.toml` adds the `assay` lane (outer 30m against the inner 20m) and KEEPS the `tests`
  command lane: it is the ~2-minute cockpit feedback path a controller runs interactively and
  carries no rigor claim. `run-gate lanes --check --all --strict`: 50 projects, 170 lanes,
  0 failures, 0 warnings.
- **NOT yet run:** the lane itself needs a linked worktree (`run-gate assay` refuses the main
  checkout because git-ignored secrets would be visible in the container). AGC-5 stays OPEN
  until that lane passes and its canary rejects.


### Operator redirection: trust first, framework before rigor (2026-12-13)
- The ephemeral/atomic Codex-review rewrite was **deleted unmerged** (474 lines; worktree
  invariance by hashing HEAD/index/modes/diff, atomic report publication, NOT-SETTLED). Operator:
  *"too complicated, we need to trust"*. The framework states the rule and the **controller
  decides placement** (temporary → controller-owned territory; persisted → repo/project); it does
  not prove compliance by measurement.
- Target shape restated: a small framework that starts harnesses on our config/auths, provides
  self-compaction, estate information and shared monitors, with templates/prompts carrying the
  guidelines and policies.
- **Harness parity is a precondition**: every capability is specified against claude, codex AND
  pi. A mechanism justified only for Codex does not exist.
- **A role is a PROMPT, never a sandbox** (operator). A reviewer may run validation and make small
  correctness fixes because its brief says so; no harness's tools are narrowed to enforce a role.
  Every harness carries every role; *impossible* is a last resort, not a design position.
- **A series is a review scope at the merge point**, not a role tier: the whole diff of a completed
  group (e.g. 2 backlog items x 3 packages, all 6) reviewed once before that group merges to main.
  The controller declares it; nothing infers it.
- **Self-restart onto another account is a first-class goal (AGC-20)**: when an account's session
  limit nears exhaustion the agent is informed, can request/schedule a restart naming a different
  harness/provider/account/model/effort, and it runs **in the existing persistent tmux pane** via a
  detached helper — so it outlives the dying session, and is almost lossless from the persisted
  STATE/HANDOFF/guidance/resume prompt. This corrected a claim: a harness-internal monitor dies with
  the session, but the **pane does not**.
- **The whole self-compact becomes ONE call** (record §16.1): pane preflight (present, idle, prompt
  field clear), persist every element (handover, guidance, resume prompt, rotation), in-tool
  mechanical checks (caps, totals, a named first action), then `/compact` and the receipt bound to
  the session id — returning the outcome including tmux state. Atomic meaning one call completes
  the path or fails naming the step, not a filesystem transaction.
- **Harness support tiers** (operator, record §16.2): first grade **claude + pi** (a gap is a
  defect), second grade **codex**, **opencode REMOVED for now** — `ctl` must refuse it explicitly
  rather than drop the case.
- **Atomic verbs, not agent-written mini scripts (AGC-21)**: no hand-rolled 3-5-file edits across
  separate calls, no heredoc `python3` that splits/archives/patches/verifies a state file. If a
  routine operation needs an agent-written script to be safe, **the tool is missing a verb**.
- **Snapshot-derived "remaining" is REMOVED** (not downgraded): a number that looks like an
  allowance and is not one is worse than no number. **Live is the only allowance source** — for
  OpenAI the Codex app-server JSON-RPC. Anthropic (no usable subscription API) and Open Design
  (needs reading plus a web-site login) stay **open backlog entries** with allowance unknown.
- **Analysis belongs on the SESSION FILE, not on account usage.** For estimating the optimal
  compaction point — dynamic compaction pressure driving self-compaction — read the running
  transcript (Claude `.jsonl`, pi session, codex rollout). That is `nyxloom-harness` territory
  (`nyxloom/tools/jsonl-metrics.py`); the controller consumes the signal and does not grow a
  second parser. Filed as AGC-16.
- **Rate-limit snapshots are a lower bound, not an allowance**: they cannot attribute consumption
  across a shared account and are stale by construction. Allowance is **live** (the provider's own
  channel — Codex's app-server RPC, no inference cost), **stale snapshot** (tie-break only), or
  **unknown**. Pi/Claude/OpenDesign allowance is per-provider work, not written off.
- **Prompt text is shared data; skills are pointers**, so the scripts and agctl read one tracked
  role-template set instead of restating it (restating is what made `controller-handover` stale).
- **Feature-first, then freeze**: fix the scripts until they are consistent and surprise-free,
  get core features working, and *then* declare CTL-40 in force for new development. A bash script
  may call agctl in the interim where that is cheaper than porting.
- Operator answers: `AGENT_ROLE` **accepted**; reviewer authority **accepted** and
  `review-prompt-rules.md`'s "execute nothing" ban **removed** — reviewers may run things to
  validate and make small correctness fixes themselves, and must report suggestions beyond
  correctness; series review means **reasonably stronger and cost-efficient**, not "strongest
  available", with the controller deciding deviations; controller-owned policy and
  resets-first-within-class **accepted**.
- **A controller launch hint outranks the config default** (impl/review/model for the controller's
  lifetime). Resolution is hint → policy → default; a suggestion never overrides the hint.

### AGC-9 merged: a Codex review selects its own role
- `scripts/controller/h-codex-review.sh` now exports `CODEX_RUN_MODE=review` itself. Precedence
  rule 3 in `lib.sh` (the caller's environment beats the config files) is why the wrapper's own
  export also beats `.env.controller`'s `implementer` default — previously every Codex review was
  briefed as an implementer and carried the E-021 yield block.
- `test-wrappers.sh` now drives the review **wrapper** with `CODEX_RUN_MODE=implementer` set by the
  caller, so the suite fails if the wrapper stops selecting the mode itself.
- Lanes: branch head PASS (`rgw-20261213T114517-p2564978-suite-v1001`), merge product PASS
  (`rgw-20261213T123008-p2658913-suite-v1001`, bound to `run-gate.commit=0d5763a575fa`, exit 0).
  Scope: both are the `suite` lane against fake-`codex` fixtures, so they prove the merge broke
  nothing — not that the wrapper selects its role against a live harness.
- Merge `0d5763a57` resolved three conflicts by keeping both sides' orthogonal additions
  (`${project_doc_args[@]}` from main, `${codex_exec_flags[@]}` from the branch) at all three
  `codex exec` invocations. The separate ephemeral-report rewrite that shared that worktree is
  preserved unmerged on `wip/codex-review-ephemeral-suspend-20261213`, not part of this change.

### Backlog: the role, allowance, selector and skills work is filed (AGC-9..AGC-13)
- **AGC-9** (high, fix exists unmerged): a Codex review through `h-codex-review.sh` appends the
  IMPLEMENTER rule set and the E-021 yield block because the wrapper never sets `CODEX_RUN_MODE`;
  `codex-review-ephemeral-20261212` fixes it, so this is a merge decision. The existing parity test
  cannot see it (it passes the mode by hand).
- **AGC-10** (high): one cross-harness `AGENT_ROLE` instead of `PI_RUN_MODE`/`CODEX_RUN_MODE`/
  nothing, with tracked role templates that carry the workflow contract (implementer self-review;
  separate review after a non-trivial package; a separate SERIES review when a series completed and
  a distinct model exists; the reviewer may always make easy fixes under its own trailer and must
  report quality, not only correctness). `review-prompt-rules.md` contradicts `rules.md` today.
- **AGC-11**: no allowance reader covers any Pi route (`ctl-limits.sh` enumerates four Codex routes
  only), and account identity is split three ways; ports to `agctl accounts` / `agctl limits`.
- **AGC-12**: the deterministic selector — eligibility, controller-owned policy, rank inside an
  accepted class, explanation out. Explicit route pins survive as audit identities.
- **AGC-13**: skills ship as package data (`register_skills_verbs`) and the `controller-handover`
  skill is stale in five load-bearing ways (location, nonexistent verbs, block cap 8000 vs the
  enforced 3000, DESIGN section numbers, `resume-read` usage line). `agctl` becomes a released
  project, gated on the wheel installing its skills.
- The reasoning record for all of the above:
  `.controller-state/agctl/DECISION-route-selection-and-roles-20261213.md`.

### Added
- A read-only adapter for persisted Pi session version 3 files, used by
  `agctl context advise --pi-session PATH --role ROLE`. It normalizes finalized
  assistant usage and exact `AGCTL_STATE v1` marker lines in user messages,
  refuses unknown session versions and later model switches, and treats
  `totalFromProvider: false` cost estimates as absent. The documented consumer
  command uses a synthetic fixture.
- First-party context economics in `src/agctl/context/` and the read-only
  `agctl context analyze|advise|replay` verbs. Inputs are explicit scenario JSON,
  normalized event JSONL and advice/replay JSON; outputs use
  `compaction-batch/1`, `compaction-advice/1` and
  `compaction-boundary-replay/1` (with nested `compaction-simulation/1`). Missing
  assumptions and observations stay unavailable with reasons, infeasible forecasts
  name their reason, and advice never changes harness limits. `[context]` sample
  counts and `[[role_profile]]` pricing/headroom facts load strictly from
  `agctl.toml`; `AGCTL_TOML` selects an alternate file. Committed fixtures under
  `examples/context/`, context tests, README and adoption/design/equation docs
  carry the reference cases and consumer contract.
- The two launch registries of DESIGN §5 and their read-only views:
  - `agctl/src/agctl/providers.py` loads `$CONTROLLER_HOME/providers.toml` strictly: services
    and their accounts (`kind`, `api_dialect`, `base_url`, the documentation-only
    `default_effort`, and per-account `auth_home`/`key_var`/`env_file`, with `~` and relative
    paths resolved once at load). An unknown key, a bad dialect, a duplicate identity, an
    invalid effort or a bad `schema_version` refuses the whole file with exit 2 naming the
    file, table and field; an absent file refuses naming the path instead of reporting "no
    providers". (Since the schema 2 conversion below, the duplicate identity is the loader's
    own check rather than `tomllib`'s repeated-key refusal.)
  - `agctl/src/agctl/routes.py` loads `routes.toml` against that registry: `provider`, `account`,
    `model`, **`effort`** and `harnesses` are all required, the account is resolved inside the
    named provider (never a global account namespace), and every listed harness is checked
    against the provider's dialect. A route's effort is its own stated value; a provider's
    `default_effort` is documentation and is never inherited (DESIGN §5.4).
  - `agctl/src/agctl/capability.py` owns the one enabled `(harness, api_dialect)` pair set for
    this milestone (`pi` with `openai-codex` and `openai-compatible`), the seven-value effort
    vocabulary (`off, minimal, low, medium, high, xhigh, max`) with `check_effort`, and a
    refusal that lists the valid pairs.
  - `agctl/src/agctl/creds.py` resolves one credential value: the inherited environment first,
    the declared `env_file` only when the name is absent there (an empty value counts as
    absent), and absence is a refusal naming the variable and the file, never an empty string.
    The env file is parsed as data (`export KEY=VALUE`, comments, blank lines), never sourced,
    and a malformed line is refused by its line number, never its content.
  - `agctl providers` and `agctl routes` print the loaded registries and exit 0, with
    `--registry PATH` and the built-in `--json` (`agctl-providers/1` / `agctl-routes/1`).
    `agctl providers` labels each account's credential readiness in its own field
    (`ready` / `not_ready:<reason>`) and never merges it into a model-availability claim;
    `agctl routes` marks each effort as the route's own stated choice. An unknown
    `--provider`/`--route` selector exits 2 naming it and the declared ids. Both verbs are
    read-only: no file is written, no lock is taken, no host or network is reached and no
    subprocess runs.
  - `providers.sample.toml` and `routes.sample.toml` beside the modules are the DESIGN §5.5
    starter facts (the two subscription agent directories, the two OpenDesign key variables
    read from `~/.env.ai`, `impl-github2-luna` at `xhigh`, `review-sol` at `medium`, `od-eco`
    at `high`). They are data, never a default: nothing falls back to them and a missing live
    file is a refusal naming its path. `README.md`, `docs/DESIGN-GUIDE.md` and
    `docs/CONSUMERS.md` document them, and a lane test loads every TOML block and every
    `agctl` command the consumer guide prints, so doc rot is a red lane.
- New project `agctl` at the repository root (`src/agctl/`): the agent-control package of
  `docs/design/agctl/DESIGN.md` section 2 (controller state, the run registry, the estate
  view). Registered in `cmru.orchestration.toml` at L1 (its wheel requires `cli-extended`),
  with a `cmru.toml` release contract and one gate lane, `tests`.
- `agctl estate` reads every input of DESIGN section 4a and prints one row per package, each
  cell with its value, source, state and mtime, in text and in the `agctl-estate/1` schema:
  git (`git worktree list --porcelain`, `git branch --merged origin/main`, both
  `--no-optional-locks`), the legacy flat run records (`.done` outcome with the `REVIEW-*`-wins
  rule, `.live` context, `.wt`/`.route`/`.thread`, the `.last.txt` READY/YIELD position and the
  `<run>-y<N>` chain), `runs/<id>/run.json` when present and valid, the remote-gate results
  under `$CONTROLLER_HOME/remote-gates/`, the gate lock files with held/free decided from
  `/proc/locks` by device and inode, the peer `STATE.md` package lines (marked `unverified`,
  with the designator as its own cell), the handover's `MERGE QUEUE` line and the own and
  per-peer handover ages. A source without a reader yet reports a stated `unknown` with its
  reason instead of a plausible-looking value.
- `agctl estate --header`: the compact injected block of DESIGN section 8 item 1d (the
  handover's merge queue, falling back to unmerged worktree branches and their heads; held
  leases; live runs with a bucketed context figure; per-peer and own handover age buckets),
  stable order, bucketed ages and context so an unchanged estate prints byte-identical text,
  each line bounded where it is composed, and a 4096-byte cap with a `[truncated]` marker.
- `agctl.toml` read model (`[runs].legacy_dirs`) plus the documented `$CONTROLLER_HOME` /
  `$CONTROLLER_RUNS_DIR` / `$CONTROLLER_REPO` resolution of DESIGN sections 3 and 4.
- `bounded.py`: every read is bounded by construction — record files by head, `STATE.md` by
  size, and the files whose answer is their *last* matching line by a streaming scan
  (`last.txt` position, `lane.log` verdict, `HANDOFF.md` merge queue), never by a tail window.

### Changed
- **The provider and route registries are `schema_version = 2`: arrays of tables, not root
  tables.** Every entry is now a `[[provider]]`, `[[provider.account]]` or `[[route]]` element
  naming itself with `id = "..."`, so an id is a *value* and TOML's dotted-key splitting has
  nothing to split — the rule that a dotted id had to be quoted (`[provider."gpt-6.2-sol"]`,
  because `[provider.gpt-6.2-sol]` splits into `provider.gpt-6` + `.2-sol`) is gone, with the
  guard that enforced it. A `schema_version = 1` document, or one still written as root
  tables, is **refused** with the file, the version found and the arrays to write instead; it
  is never translated or auto-migrated. Because `tomllib` accepts two `[[provider]]` elements
  with one `id`, the loaders now own the duplicate-id checks they used to borrow from the
  parser: a duplicate provider id, a duplicate account id within one provider and a duplicate
  route id are refused, the same account id under two different providers stays legal, and an
  orphaned `[[provider.account]]` is refused by name. `providers.sample.toml`,
  `routes.sample.toml`, `README.md`, `docs/DESIGN-GUIDE.md` and `docs/CONSUMERS.md` show the
  new shape; the consumer guide's stale "quoting is mandatory for a dotted id" sentence is
  replaced, and a lane test loads every TOML block the guide and the README print.
- `docs/design/agctl/DESIGN.md` is amended from rev 4 to **rev 5** for AGC-6. It records the operator's provider/account/model/effort tuple, split provider and route registries, Pi-first capability matrix, provider/account availability view, effort override, and strict cached-resume / explicit cold-fallback contract. This is a docs-only design gate; no runtime behavior has changed. AGC-6 ownership moves from `platform` to `vbpub-agctl`.
- **Rev-5 round-1 review applied (2026-12-05), docs only.** One contract changed: `effort` is now a **required** field of every `[route.<id>]` and a provider's `default_effort` is documentation that no launch reads (DESIGN §5.1/§5.4), matching the operator's "Every route fully explicit" answer. Three review questions became recorded decisions with measured sources: OpenDesign usage/reset stays a stated `unknown` for milestone 1 with three delivered facts (credential readiness, per-model effort set, provider-stated resets) and one named phase-1b usage reader; the Codex **adapter** order after Claude Code is deliberate while Codex wrapper parity already stands on `main` (CTL-102 `48a33b676`); and the initial-facts table now names the literal agent directories (`~/.pi-codex-volker`, `~/.pi-codex-github2`) and declares the effort-supported source (pi's own RPC `get_available_thinking_levels`, which was measured to disagree with a `thinkingLevelMap` and therefore outranks it). No code, no test change.
- **The row key is the whole slug after the stamp** (`core-ciu-r2fix`, `edge-relgate`,
  `plat-22c-resumebusy`), not the topic: one row is one package, never an aggregate of
  several. `STATE.md` prose joins on the topic (the only stage a branch slug and a `P-<topic>-
  <designator>` line share) and reports the designator separately.
- **Runs with no worktree get a row**, and a run joins its branch's row through its `.wt`
  path when that path is readable — so the runs are reported whether or not the branch still
  exists.
- **A gate result joins a row only on that row's head** (exact or a prefix of ≥7 characters).
  A project-directory collision is named in the `detail`, never printed as the row's verdict.
- **A repository that cannot be resolved costs the git cells only**; the run, gate and state
  rows still render. The root comes from `$CONTROLLER_REPO` then the caller's cwd — the
  controller home is never asked.
- **A run's liveness is derived**: a free `.lock` with no `.done` is `DIED`; no lock file at
  all is `undecided`. Neither is listed as live.
- **An unreadable directory degrades its own source**: runs, gate locks, gate results and peer
  state directories are listed through a guarded walk that carries the reason into the cell,
  the header line and the JSON (`sources.*_detail`).
- **A peer is a directory holding `STATE.md` or `HANDOFF.md`**; `archive`, `hooks`, `runs`,
  `e021`, `scratch-*` are no longer printed as controllers with `unknown` state.
- **Exit codes**: a configuration refusal and the `--header --json` refusal both exit 2, as
  documented; `ConfigError` carries `exit_code = 2` because cli-extended otherwise reads 1.
- The merge listing asks for `%(refname)` and strips `refs/heads/`: `%(refname:short)` prints
  `heads/<name>` when a tag shares the branch name, which would turn a merged branch into a
  merge candidate.
- The project starts at cmru template revision 5, the revision `cmru standards` demands today
  (`cmru/src/cmru/standards.py:29`): a brand-new project has no legacy to migrate, and no lane
  runs `cmru standards`, so starting at 4 would ship already stale.
