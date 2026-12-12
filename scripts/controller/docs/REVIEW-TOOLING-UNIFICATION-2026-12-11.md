# Review: controller tooling unification (naming, launchers, config, context)

2026-12-11 · scope `scripts/controller`, `mdt-cockpit/customization/claude-od`, `agctl/` · review only: no
code, no git, no launches. Evidence is `file:line` from the working tree, or a read-only command's output.

**No BLOCKER.** The closest is F3: the config-centralisation check certifies more than it compares, and two
live policy sets (F2, F4) sit outside the one file it defends. Wrong ≠ undocumented is marked per finding.

AGENTS.md rules this review depends on, quoted: "Configuration for a tool's own scripts lives in **ONE**
committed, versioned file, and a host overrides it beside that file" · "No script invents a default for a
config key … `KEY=${KEY:-literal}` is the anti-pattern" · "**Do not flatten a value its owner derives**" ·
"**A check is only as strong as what it actually compares** … it issues a false certification".

## Findings
**F1 — HIGH, WRONG. `codex-tmux.sh` default-models an unentitled slug and flattens a route-owned value.**
`:17` `model=${4:-${CODEX_MODEL:-gpt-6.2-sol}}`; `:21` forces `CODEX_HOME=$HOME/.codex2`; the file never
sources `lib.sh` (`grep` count 0), so no config layer applies. `model-defaults.json` puts `gpt-6.2-sol`
under `codex:github2.catalog_only_models` (entitled: `gpt-6-astra,sol,luna,5.6-luna`), and AI-HARNESSES.md:328
records the HTTP 400. `CODEX_MODEL` is per-route in `codex-impl.sh` — the flattening AGENTS.md forbids.
Fix: source `lib.sh`, default from `model-defaults.json`'s entitled set, refuse exit 2 on mismatch.
**F2 — HIGH, WRONG. The pressure ladder is code, not configuration.** `hooks/ctx-hooks.py:189-195`
(`INFORM_AT 200000, URGE_AT 250000, FORCE_AT 300000, FORCE_GRACE 5, AGENT_SOFT_DEFAULT 200000`,
`STEP 50000`, `ARM_AT 100000`); `.env.controller` declares no `CTX_*` key (`grep` empty) while
CONFIGURATION.md presents five of them as host settings with defaults. Same family: `ctl-keepalive.sh:24-33`.
Fix: declare the five keys in `.env.controller`; `ctx-hooks.py` reads them from there, no literal.
**F3 — HIGH, WRONG. The centralisation check is narrower than its message.** `tests/test-config-centralized.sh:219-242`
matches only `os.environ.get("K","literal")` and `env.K ?? "literal"`/`|| "literal"` — a **quoted** fallback.
`env_int("CTX_INFORM_AT", INFORM_AT)` (F2), `process.env.PI_CTX_EVERY_CALLS || 15` and
`envInteger(env,"PI_CTL_COMPACT_AT", CONFIG_DEFAULTS.compactAt)` all escape; fix: match numeric and
named-constant fallbacks, with one self-test fixture per shape.
**F4 — MEDIUM, WRONG. `PI_CTX_*` and `PI_CTL_COMPACT_*` have no committed default.**
`pi-ctx-note-extension.js:18-20` (`15`, `10000`, `60`); `pi-ctl/core.mjs:33,343` (`150_000`, `60_000`).
`.env.controller` declares none; `pi-ctl-launch.sh:165-169` forwards `PI_CTL_COMPACT_AT` only if already set.
Fix: five keys into `.env.controller`; extend that forwarding list.
**F5 — HIGH, WRONG. The context/pane note is loaded nowhere the controllers actually run.**
`pi-ctl-launch.sh:152-161` (`--no-extensions`, only `-e pi-ctl/extension.mjs`); `pi-impl.sh:1484-1491` loads
only the guard, `:1496-1497` + `pi-review-argv` load nothing in review mode. The note reaches only a
hand-started `pi` via `~/.pi/agent/extensions/` (symlink verified on this host), so operator-launched panes
have no in-conversation figure and `core.mjs:1997` auto-compacts at 150k silently. Fix: add it to
`role_extensions`, implementer mode (`PI_CTX_GUARD=1`) and review mode after `review_argv`, with a test
that the read-only tool set is unchanged.
**F6 — HIGH, WRONG. The new note extension is unregistered and untested.** `tests/run-suite.sh:96` syntax-
checks six JS files, not `pi-ctx-note-extension.js`; no test imports it (`grep -rn pi-ctx-note tests/` → ∅);
README.md:1804-1810 and AI-HARNESSES.md:293 call it shipped. Fix: add it to both lists with a fake-`pi` test
like `tests/test-pi-ctx.mjs`.
**F7 — HIGH, WRONG. Four compaction thresholds, four owners.** `pi-ctl/core.mjs:33` 150k ·
`hooks/ctx-hooks.py:191-193` 200/250/300k · `context-policy.json` 220k/252k · `pi-ctx-note-extension.js:20`
60% (≈197k of 328k). AGENTS.md: "Do not split one setting across several scripts." Fix: one owner, Q5.
**F8 — MEDIUM, WRONG. `AGCTL_CTX_COMPACT_HINT` is a phantom seam.** Read at `pi-ctx-note-extension.js:20`;
no producer (`grep -rn AGCTL_CTX_COMPACT_HINT agctl/` → ∅); README.md:1832 documents it as settable.
Fix: implement the producer (Q5) or delete the read and the doc line.
**F9 — MEDIUM, WRONG. `--help` is an error on most entry points.** `pi-ctx.sh:19-23` takes any unknown word
as a pane, so `--help` becomes a pane and exits 2; `pi-impl.sh:306-318` treats `--help` as a positional
worktree; full audit in Q4.
**F10 — LOW, COSMETIC. `ctl-doctor.sh:28` prints lines 2-14, so `--help` opens with
`# shellcheck disable=SC1091`; `pi-ctl-launch.sh:7-12` prints usage only.**
**F11 — MEDIUM, WRONG. AI-HARNESSES contradicts itself and understates measured facts.** `:345` "start a
controller, which has no launcher at all" vs `:348-351` "pi-ctl-launch.sh … DOES start or resume"; `:339`
"Only claude-od documents what it consumes" while `pi-run-ctl.sh --help` documents env and exit codes; `:294`
calls Codex compaction "unknown" although AGENTS.md records the TUI `/compact` and `thread/compact/start` as
measured (X6); `:336-338` omits `pi-ctl-launch.sh` from the helper list.
**F12 — MEDIUM, WRONG. `README.md:1818-1819` carries the retired cause.** It attributes `gpt-6.2-sol`'s
refusal to the home being rate-limited; AI-HARNESSES.md:328-330 and `model-defaults.json` retire that (no
login; catalog-only on the plan), so the next reader is sent to the wrong fix.
**F13 — LOW, UNDOCUMENTED. `lib.sh:122` honours `CONTROLLER_CONFIG_HOST_FILE`; no doc names it, and no `ctl config` says which layer won.**

## Q1 — Naming and structure

| family | rule | contents |
|---|---|---|
| `ctl` | THE operator entry point, verbs only | `start resume restart job review send status accounts models config doctor harness` |
| `ctl-<noun>.sh` | controller tools, not harness-bound | `ctl-doctor ctl-status ctl-limits ctl-hygiene ctl-state-backup ctl-keepalive` |
| `h-<harness>-<role>.sh` | harness-bound launcher | `h-pi-{controller,pane,job,review,compact,new,send,ctx,runctl,pidns}` `h-codex-{job,review,window,models}` `h-opencode-job` `h-claude-{compact,new}` |
| `lib*.sh` | sourced helpers | `lib.sh`, `resume-lib.sh`, `pi-resume-lib.sh` → `lib-pi-resume.sh` (cosmetic) |

Defence: today the key is inconsistent (role-first `pi-impl`, product-first `pi-ctl-launch`, topic-first
`ctl-status`), so nothing sorts and missing cells stay invisible (there is no `h-claude-*` at all).
Harness-first sorts the launchers, mirrors the AI-HARNESSES matrix the operator reads, and makes a gap an
`ls` away. Bash can express exactly this and no more: one file per verb, no registry. What it cannot express — `status` across three session stores (`~/.claude` JSONL, `CODEX_HOME` rollout+sqlite, pi JSONL), an
account registry, a model allow-list — belongs in agctl (`estate` reads runs; AGC-4/6 own the rest).

| current | proposed | class | what breaks |
|---|---|---|---|
| `pi-ctl-launch.sh` | `h-pi-controller.sh` | SAFE-ALIAS | `run-suite.sh:23`, `test-controller-config.sh:136`, README, CONFIGURATION.md, CHANGES |
| `pi-ctl-pane.sh` | `h-pi-pane.sh` | SAFE-ALIAS | called only by `pi-ctl-launch.sh:172` |
| `pi-ctl-send.sh` / `pi-ctx.sh` | `h-pi-send.sh` / `h-pi-ctx.sh` | SAFE-ALIAS | `test-pi-ctl-send.sh`, README; 3 files |
| `pi-compact-resume.sh` / `pi-new-resume.sh` | `h-pi-compact.sh` / `h-pi-new.sh` | SAFE-ALIAS | own headers, `pi-resume-lib.sh`, CHANGES, AGENTS.md |
| `pi-run-ctl.sh` | `h-pi-runctl.sh` | SAFE-ALIAS | README, `pi-impl.sh` comments |
| `codex-tmux.sh` / `codex-models.sh` / `opencode-impl.sh` | `h-codex-window.sh` / `h-codex-models.sh` / `h-opencode-job.sh` | SAFE-ALIAS | 4 files each, run-suite |
| `compact-resume.sh` / `clear-resume.sh` | `h-claude-compact.sh` / `h-claude-new.sh` | MIGRATION | AGENTS.md names them repeatedly; operator muscle memory |
| `pi-impl.sh` / `codex-impl.sh` | `h-pi-job.sh` / `h-codex-job.sh` | MIGRATION | run-record names; `job-check.sh`/`job-status.sh`; BRIEF-TEMPLATE; **nyxloom** `src/nyxloom/cli_registry.py` + session-extract docs/fixtures |
| `pi-review.sh` / `codex-review.sh` | `h-pi-review.sh` / `h-codex-review.sh` | MIGRATION | same family, can ride the same package |
| `pi-ctl/` | `lib/pi-controller/` | optional MIGRATION | `extension.mjs` import, `PI_CTL_CORE_MODULE` seam |
| `claude-od` | unchanged | — | image customization on `PATH`; its name **is** the account mechanism |

SAFE-ALIAS = symlink + docs/tests, no external consumer. MIGRATION = named in run records or another
project's code; it needs a deprecation window and its own review. Cost is real: `pi-impl.sh` appears in 43
in-repo source/doc files, 39 files name `controller.local.env`, `run-suite.sh:19-91` is a hardcoded list.

## Q2 — Config file naming

The host file **is read on this host**: `lib.sh:122` defaults to `$CONTROLLER_HOME/controller.local.env`, and
`/home/vscode/controller/controller.local.env` exists (3404 bytes, mode 0600) with gate slots, host table and
profile homes. Rename cost: `lib.sh:122` (one function), `ctl-doctor.sh:91,95-110,118` (six messages incl. a
`cp` remedy), **`.gitignore:1` is the bare name** (a renamed file would no longer be ignored), the example
file, and 39 files / 193 occurrences across `scripts/controller`, `mdt-cockpit`, `docs`, `scripts/netcup`.

Decision: **`.env.controller`** (committed default, unchanged) + **`.env.controller.local`** (host override);
example → `.env.controller.local.example`. One stem sorts together, `.local` is already the estate's override
suffix (`hosts.local.json`), and only the untracked half needs a sample — the committed default is its own.
Read order, lowest first, implemented **only** in `controller_load_config` (`lib.sh:105-136`):
(1) `<repo>/scripts/controller/.env.controller`; (2) `$CONTROLLER_HOME/.env.controller.local` if readable,
**else** `$CONTROLLER_HOME/controller.local.env` with a one-line `WARNING` naming both; if both exist the
new one wins and the legacy is reported as ignored (two sources is the defect this layer prevents);
(3) caller environment (unchanged; explicit empty still falls back). `CONTROLLER_CONFIG_HOST_FILE` stays the
explicit override above both. Two steps: read-both now, drop the legacy read after one release. Do **not**
rename `.env.controller` — it costs nearly all controller docs and buys no legibility.

## Q3 — Launcher behaviour, and the minimum `ctl` contract

| script | pane? | resumes? | returns | on failure |
|---|---|---|---|---|
| `pi-ctl-launch.sh` | detached tmux session/window | yes (`sessions/<role>.session`, flock) | after readiness; pane stays | exit 2, nothing changed, old id kept |
| `codex-tmux.sh` | yes, **current session only** (no `-t`) | no | after paste; window stays | 2 args/tmux, 3 composer/sign-in |
| `pi-impl.sh`/`codex-impl.sh`/`opencode-impl.sh` | no | `resume <session-id>` | when the job ends (foreground) | `<run>.done` class; exit = child |
| `pi-review.sh`/`codex-review.sh` | no | sticky per session | when the review ends | review classes + report rules |
| `pi-compact-resume.sh`/`compact-resume.sh` | no (types into a pane) | compacts in place | when receipt/fallback settles | 2-9, in its header |
| `pi-new-resume.sh`/`clear-resume.sh` | no | clean slate (`/new`,`/clear`) | when prompt sent | 2,3,5,6,7 |

Minimum contract (today's coverage in brackets): verbs `start|resume` [pi yes; codex window only; claude
`claude-od` start only; opencode no], `job` [pi,codex,opencode], `review` [pi,codex],
`restart --compact|--new` [pi,claude], `send` [pi], `status` [none], `config|doctor|harness|accounts|models`
[partial]. Flags: `-H|--harness -a|--account -m|--model -e|--effort -r|--role --session --prompt --report --tmux|--no-tmux --print-command --json`. Exit codes: `0` ok · `2` usage/config refusal, nothing started ·
`3` harness never ready, nothing sent · `4` ran, contract failed (no `SUCCESS`/receipt/report) · `5` pane
occupied, nothing sent · `6` send failed (partial possible) · `7` lock timeout · `9` degraded but sent.
`pi-ctx.sh` exit 3 means "no measurement" — inside `ctl` that becomes `--json`'s `known:false`, or the
vocabulary collides. Mapping: `pi-ctl-launch`→`ctl start -H pi`; `codex-tmux`→`ctl start -H codex --tmux`;
impl wrappers→`ctl job -H …`; reviews→`ctl review -H …`; resume helpers→`ctl restart -H … --compact|--new`;
`pi-ctl-send`→`ctl send`.

## Q4 — Help contract audit

Contract: harness line · account mechanism · env vars · files read/written · model selection · examples ·
exit codes.

| entry point | `--help` | gap |
|---|---|---|
| `claude-od` | yes, complete | none — the reference |
| `ctl-doctor.sh` | yes | leaks a shellcheck pragma (F10); no env/file list |
| `pi-run-ctl.sh`, `codex-models.sh`, `dev` | yes | env/exit codes present; no files or examples |
| `pi-ctl-launch.sh` | yes | provider line only: missing env vars, files, exit codes |
| `pi-ctl-send.sh`, `skills-sync.sh` | yes | missing exit codes |
| `pi-ctx.sh` | **no** | any word is a pane → `--help` exits 2 (F9) `:19-23` |
| the five impl/review wrappers, `codex-tmux.sh`, the four resume helpers | **no** | `--help` → usage + exit 2; outcome/exit vocabulary is only in the header |
| the `ctl-*` tools plus `job-check job-status resume-read resume-usage-limited hx gate-run remote-gate chain-run push-image release-from-wt start-after` | **no** | usage on error only |

Fix: one `controller_help` helper in `lib.sh` (section headings) and a suite check that fails when an entry
point has no `-h|--help` or its page misses a heading — `tests/test-entrypoints.sh` checks mode bits only.

## Q5 — Context parity wiring

1. **One owner.** Extend `context-policy.json` with `controller: {inform_tokens, urge_tokens, force_tokens,
   force_grace_calls, compact_at_tokens, compact_hint_percent}`; keep the implementer keys. `lib.sh:168-195`
   `controller_policy_threshold` already reads that file — teach it nested keys, a derivation, no literals back.
2. **Precedence:** caller env (`CTX_*`, `PI_CTX_*`, `E021_*`, `PI_CTL_COMPACT_AT`) > agctl artifact
   (`AGCTL_CTX_COMPACT_HINT`, only if produced) > the policy file; the note keeps that order but replaces
   `|| 60`. When loaded through a symlink, resolve the module's **real path** first (`realpathSync`), or the
   sibling JSON resolves under `~/.pi/agent/extensions/` and fails silently.
3. **Load it everywhere:** launcher `role_extensions` + exported role/pane; implementer mode beside the guard
   with `PI_CTX_GUARD=1`; review mode after `review_argv`, with a test that no tool is added. No pane already
   prints `pane n/a` (`pi-ctx-note-extension.js:41`); add the hint's source (`(hint: policy|agctl)`) and
   `mode review` when `PI_RUN_MODE=review`.
4. **agctl.** There is no single optimal size to consume: `context/live.py::advise()` returns `urgency`
   (`continue|plan_yield|seek_boundary|yield_at_boundary|urgent|unavailable`) plus
   `one_reset_break_even_requests`; `context/model.py::forecast()` yields `recurring_threshold` in **requests**,
   not tokens; only `recurring_optimum.threshold_tokens` in an `analyze` scenario is a token figure.
   CONTEXT-ECONOMICS.md: "Headroom is separate from economics" — agctl does not own hard limits. Expose
   `agctl context hint --json` (`{percent, tokens, source, why}`) in `context/verbs.py` from an explicit
   `[[role_profile]]`, carried by `AGCTL_CTX_COMPACT_HINT`; never make it the default.

## Q6 — Gaps neither the scripts nor agctl plan

1. **No cross-harness `status`** (three stores, three id schemes) → `ctl status --json` over one adapter each.
2. **No account registry** (`CLAUDE_OD_ACCOUNT`+`~/.env.ai`, `CODEX_HOME`, pi provider ids; OpenRouter ×2 unwired) → `ctl accounts` over `model-defaults.json`.
3. **Review-mode context** absent for pi and Codex (F5) → one `mode review` note, one trial, one test.
4. **No help-contract or rename/doc-sync test** → one suite check for each (Q4).
5. **No `ctl config`** (F13) → print resolved layer paths, never values; exit 2 on ambiguity.
6. **No foreground start** for any harness (`--no-tmux` absent everywhere) → explicit refusal until built.
7. **`codex-tmux.sh` cannot target another tmux session** (`new-window` without `-t`) → add `-t SESSION`.
8. **No cache keep-alive for pi/DeepSeek** though `ctl-keepalive.sh:24-33` pre-records the numbers, and no `ctl compact` for a running controller pane (`PI_TRANSPORT=rpc` has it, the pane path does not) → decide both explicitly.
9. **No single published exit-code vocabulary** (Q3) → publish once in `CONFIGURATION.md`, test two scripts against it.
10. **Two model catalogs** (`codex-models.sh` live query vs `model-defaults.json` measured entitlement) with no agreement test → assert every launcher default is in `entitled_models`.

## Migration plan

1. **Small, reversible:** add one regression to `tests/test-config-centralized.sh` that must find a numeric JS
   default and a named-constant Python default; run the registered controller-lane `run-gate suite`. If red,
   F3 is confirmed before anything moves. Revert = delete one fixture.
2. Add `ctl` as a **pure pass-through** to today's scripts (no behaviour change) plus the help helper; gate it.
3. Sweep entry points to help compliance (Q4); fix `pi-ctx.sh`'s argument handling.
4. Add the missing keys (F2, F4, F7), consumers changed in the same commit, so no default exists twice.
5. Load the note everywhere (F5), register it in `run-suite.sh` (F6), test `pane n/a` and the precedence.
6. Fix `codex-tmux.sh` (F1): source `lib.sh`, default from `entitled_models`, refuse a mismatch.
7. Config file: write `.env.controller.local`, read both with the warning — update `.gitignore` **first**.
8. Rename the SAFE-ALIAS set with symlinks + the three documents in one package; MIGRATION rows are separate
   packages, and the `*-impl.sh` ones wait for the nyxloom change.
9. Correct AI-HARNESSES.md (F11) and `README.md` (F12) with step 8; the tables above are the checklist.