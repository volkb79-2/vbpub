<!-- backlog-format: 1; prefix: AGC- -->

# agctl backlog

Closed items go to `archive/YYYY-QN.md`; format: `docs/BACKLOG-FORMAT.md`.

## AGC-7 — the starter samples are not shipped as package data

**State:** open · **Severity:** low · **Owner:** vbpub-agctl · **Links:** agctl/pyproject.toml, agctl/src/agctl/providers.sample.toml, agctl/docs/CONSUMERS.md section 1

**Problem.** `providers.sample.toml` and `routes.sample.toml` live beside the modules in
`src/agctl/` and are used by tests only, which is the intended topology (they are data, never
a default). But `agctl/pyproject.toml` declares no `[tool.setuptools.package-data]`, so a wheel
installs `agctl.providers`/`agctl.routes` without those two files: `CONSUMERS.md`'s
`install -m 0644 agctl/src/agctl/providers.sample.toml ...` step works from a checkout and the
`python3 -c 'import agctl.providers ...'` locator names an installed directory that holds no
sample. Nothing fails loudly — a reader following the guide from an installed wheel gets
`No such file or directory` from `install`, which is at least honest, but the guide cannot be
followed end to end there.

**Wanted.** Either declare the two samples as package data
(`[tool.setuptools.package-data]` `agctl = ["*.sample.toml"]`) and re-copy the guide's step to
read them via `importlib.resources`, or drop the locator sentence and state that adoption starts
from a checkout. Either way `CONSUMERS.md` and the shipped wheel agree. `pyproject.toml` is
outside P01's file list, which is why this is filed rather than fixed here.

## AGC-4 — the machine plan source and a real gate-to-package join

**State:** open · **Severity:** medium · **Owner:** platform · **Links:** reopens AGC-1, docs/design/agctl/DESIGN.md sections 3 and 4a, agctl/src/agctl/runs.py, agctl/src/agctl/sources.py

**Problem.** Two inputs of DESIGN section 4a are still approximated.

(a) **Plan state** comes from `STATE.md` prose (reported `unverified`), not from the machine
source `~/controller-state/<name>/plan.yaml` of section 3. Its map (`planned`→`open`,
`awaiting-review`/`fix-round`/`mergeable`→`running`, `decision`→`blocked`, `merged`/`released`→
`done`) is not implemented, so a row's `plan` cell says `prose` and its `plan_id` cell carries
the designator that `STATE.md` line named. The prose join is on the TOPIC (`plat`, `core`), the
only stage a branch slug (`core-ciu-r2fix`) and a `P-core-08` line share, so the line may
describe a sibling package of the same topic; that is why the cell is `unverified` and why the
designator is reported separately.

(b) **Gate results join on a head, not on a package.** A result now joins a row only when its
commit id is that row's head (exact, or a prefix of at least 7 characters); a project-directory
collision is `unknown` and the colliding result is named in the `detail`. What is still
missing is an authoritative package identity in the gate record: `meta.json` names the project
directory (`cmru`, `agctl`), never the package or the run. DESIGN 4a's own follow-up ("a holder
line ... beside each slot it takes") implies a `remote-gate.sh` change, which the controller
must agree to first.

**Wanted.** (a) read `plan.yaml` with the section 3 schema and map, keeping `unverified` only
for prose; (b) settle the package↔project join once `remote-gate.sh` records the package or the
run name beside the slot, and drop the head heuristic.

## AGC-5 — no R2 mutation lane and no canary lane

**State:** open · **Severity:** medium · **Owner:** platform · **Links:** reopens AGC-2, agctl/run-gate.toml

**Problem.** `run-gate.toml` declares only `tests` (pytest with a 100 % line+branch coverage
floor). The estate's release gate expects R0/R1, R3 (canary rejection) and, asynchronously,
R2. Without an `assay.toml` judge and an R3 canary, a release of this project cannot claim
those levels.

**Wanted.** An `assay.toml` judge lane for the readers (the parsers are the mutation-worthy
surface) and a canary lane that proves the gate rejects a seeded defect.

## AGC-6 — provider routes, Pi launch and the remaining controller verbs

**State:** open (phase 1 partly landed) · **Severity:** low · **Owner:** vbpub-agctl · **Links:** docs/design/agctl/DESIGN.md sections 4-9

**Landed (P01 and P02, 2026-12-05).** The Phase-1 configuration half: `agctl/src/agctl/providers.py`,
`routes.py`, `capability.py` and `creds.py` load `$CONTROLLER_HOME/providers.toml` and
`routes.toml` strictly (required per-route `effort`, no `default_effort` inheritance, per-pair
capability refusals, env-first credential resolution with the declared file as a fallback), and
`agctl providers` / `agctl routes` render both registries read-only (`--registry`, `--json`,
`--provider`/`--route`). Committed samples ship beside the modules; a lane test loads every TOML
block and command the consumer guide prints. P02 then converted both registries to `schema_version = 2`
as arrays of tables (merge `5c5a3d203`, gated at `454299171`): no id needs quoting, an account attaches to
the provider declared directly above it, and schema 1 is refused by naming the arrays to write instead of
being translated. Decision record: `.controller-state/agctl/DECISION-rev6-array-of-tables.md`.

**Still open (the rest of Phase 1).** The Pi harness launch/resume with strict cached-resume
semantics and the explicit cold-fallback opt-in; the live read-only provider availability view
(`agctl status providers`, DESIGN §5.3) with per-model effort introspection over the Pi RPC and
credential readiness kept a separate labelled field; and `agctl limits` (blocked on the Phase-1b
usage reader below). Until those land, the registry views say nothing about model availability.

**Problem.** `agctl` currently provides `estate` and the provider/route registries, but not
harness launch/resume or the provider availability view. The existing controller bash kit owns those behaviors and is a shared-main floating directory; it remains rollback-owned until a separate additive cutover is agreed.

**Wanted.** Implement rev 5 in phases: (0) docs-only design gate; (1) Pi provider/route configuration, capability validation, read-only provider/account/model availability, effort introspection and Pi run/resume with strict cached-resume semantics plus an explicit, surfaced cold-fallback opt-in; (1b) one supported provider usage reader (OpenDesign first), which is the only way `agctl limits` replaces `unknown` with a dated figure; (2) Claude Code controller/agent adapters; (3) the Codex adapter only after Claude Code (Codex wrapper parity itself already stands on `main`, CTL-102 `48a33b676`); then an agreed Pi shim cutover and retirement after coverage. Host/fleetd status is deferred. The remaining `plan.yaml`, handover, `check`, `finalize`, `prime`, and `successor` routines retain separate packages/lanes. No Phase-1 code starts until the operator reviews the rev-5 design.

**Contracts fixed by the round-1 design review (2026-12-05).** Every `[route.<id>]` states `effort` explicitly and no launch ever reads a provider default; agent directories are the literal `~/.pi-codex-volker` and `~/.pi-codex-github2`; the supported-effort set comes from the harness's own introspection (`get_available_thinking_levels` over pi's RPC), which wins over a `thinkingLevelMap` in configuration. A Phase-1 review that lets a route omit `effort`, or reads effort legality out of config, is a defect against DESIGN §5.1/§5.4.
