# Changes

## [Unreleased]

<!-- cmru: release history -->

## [0.1.3] - 2026-12-18
<!-- cmru: generated -->
<!-- cmru: source-end=a3f00b0f14ff6cca92c9e5c869aaf4e70f204f92 -->

### Fixed
- fix(wp-aio): derive the edge router name per instance, and forbid a router-level tls label (0d1a62a54)

### Documentation
- docs(wp-aio): a consumer quickstart, the credential map, a fuller restore walkthrough, and a developer guide (a3f00b0f1)
- docs(wp-aio): a plain `ciu up` is NOT the steady-state publish once a domain set is configured (df4d1b9ef)


## [0.1.2] - 2026-12-18
<!-- cmru: generated -->
<!-- cmru: source-end=b785d4924c3e02683a05effc0699c863ab20de76 -->

### Fixed
- fix(wp-aio): raise the ciu floor to 7.31.0 -- CIU-256 made every --mode run unusable (b785d4924)


## [0.1.1] - 2026-12-18
<!-- cmru: generated -->
<!-- cmru: source-end=5c2c773933ca52258b118c1cc1ca3351b50c99b5 -->

### Fixed
- fix(wp-aio): the suite lane generates its CIU identity OFFLINE (CIU-248) (5c2c77393)
- fix(wp-aio): raise the ciu floor to 7.30.0 -- a vendored ciu must resolve its own root (d97cf207f)


## [0.1.0] - 2026-12-17
<!-- cmru: generated -->
<!-- cmru: source-end=5a322f83ca261037fccd4d132d45693f9ad32afc -->

### Added
- feat(wp-aio): add the installer adapter and the rendered get.py (4db3c8741)
- feat(wp-aio): add the release contract -- version, cmru project and bundle (434b5a08c)
- feat(wp-aio): the restore's theme decision and its receipt (afff06415)
- feat(wp-aio): import the archive's database with this site's prefix (3c4cba6ff)
- feat(wp-aio): init --restore reads a full-site .wpress archive (c040b52b7)
- feat(wp-aio): init/configure modes, overlay one-shots, bootstrap wrapper (17c8bfe60)
- feat(wp-aio): add standalone WordPress stack scaffold (e3ba072b2)

### Fixed
- fix(wp-aio): self-review fixes -- the floor warning, the sudo/path examples, the key name (1d3b19df4)
- fix(wp-aio): correct two comments the helper's own doc must match (64797fb6e)
- fix(wp-aio): a configured domain set replaces the published default host (f1afeb17d)
- fix(wp-aio): rewrite the stored links of a domain dropped from the set (c8f2f95eb)
- fix(wp-aio): record the applied domain set only after the cutover proved itself (9b82e8b86)
- fix(wp-aio): guard two silent paths in the restore account (43ed41126)
- fix(wp-aio): keep the overlay rendering, and two restore-side checks honest (538cf4c0e)
- fix(wp-aio): drop the admin secret after core install and pin the importer (37e7ea3d8)
- fix(wp-aio): validate the public host in the pre_compose hook, not only in check (30238812d)
- fix(wp-aio): refuse a second init import instead of reporting a no-op (fb7e6370b)
- fix(wp-aio): publish only in normal mode, and only after the configure receipt (cb2f64c9f)
- fix(wp-aio): make the third cutover pass protocol-relative, upgrade plain HTTP always (7d314e17e)
- fix(wp-aio): OR-join single-parameter Hosts for a multi-domain rule (daa3546b9)
- fix(wp-aio): restore the fresh-volume caps and give the init job egress (8fda96639)
- fix(wp-aio): keep the tracked-template secret guard green (650373955)
- fix(wp-aio): harden admin editor and database health (d32c2981e)
- fix(wp-aio): keep database unpublished and validate root stack (7083f6b9c)
- fix(wp-aio): register root stack for offline checks (1162235c7)

### Changed
- docs+test(wp-aio): state exactly what the fresh-volume measurement showed (98a7e9989)
- refactor(wp-aio): one bare-hostname rule for the edge rule and the allowlist (eaaa7c9bb)
- test/fix(wp-aio): make the new witnesses pass against the real artifacts (f8d2cc623)

### Documentation
- docs(wp-aio): fix the INSTALL limits anchor the README links to (fa2b09d1b)
- docs(wp-aio): the fresh-host guide, the three workflows, and the object model (58a77c10e)
- docs(wp-aio): correct the sentences the code contradicts, and clear an ambient init target (cff47dd8c)
- docs(wp-aio): the restore route in README, design guide, changes and adoption (8f51bc083)
- docs(wp-aio): state the private configure and the refused second import (700bcca19)
- docs(wp-aio): record the multi-domain rule grammar and its certificate limit (d01a3e236)
- docs(wp-aio): record the fresh-volume caps and the init job's egress bridge (f83e0559a)
- docs(wp-aio): record image salts and proxy behavior (a72dd5337)

### Testing
- test(wp-aio): compare the imports placeholder in sorted order (6a56736ff)
- test(wp-aio): pin the release contract -- what it ships and what it never ships (e802c652d)
- test(wp-aio): scan every tracked template, bootstrap.env and hook for literal credentials (925fa9530)
- test(wp-aio): red-first witnesses for init --restore (daded7246)
- test(wp-aio): witness the admin secret outliving core install and the floating importer (311bf6a7e)
- test(wp-aio): witness that `ciu up` never validates the public host (67ca25815)
- test(wp-aio): witness the silent re-import and the printed receipt fields (7ffac1c5b)
- test(wp-aio): witness configure publishing before its postcondition (09044858a)
- test(wp-aio): witness the www cutover and the plain-HTTP canonical upgrade (1d34e31e6)
- test(wp-aio): witness the traefik grammar of the multi-domain rule (56d68ea5f)
- test(wp-aio): witnesses for the fresh-volume caps and the import job's egress (2bb4aedf0)
- test(wp-aio): add the init/configure mode contract tests (red-first) (f3bd5e163)
- test(wp-aio): tighten offline contract oracle (4cb6a84cd)
- test(wp-aio): select stack in offline render lane (8aa269dba)
- test(wp-aio): allow offline CIU identity generation (8c9f28141)
- test(wp-aio): initialize CIU root before checks (1a9e47ed2)
- test(wp-aio): install checkout CIU in suite lane (b650aa4c1)

<!-- cmru: pending release notes begin -->
- Package wp-aio as a releasable, installable instance, the way `tls-edge` is: a
  `VERSION` (`0.1.0`), a `cmru.toml` project document, a `bundle.toml` recipe, a
  generated `requirements-bundle.txt`, `tools/bundle_wheels.py`,
  `installer/adapter.py`, the rendered `get.py` and `docs/INSTALL.md`. A fresh
  host installs one bundle per interpreter and drives the stack with
  `<root>/bin/wp-aio`; nothing about the stack, its hooks or its modes changed.

  **A release carries no content.** No `.wpress`, WXR, `database.sql`, uploads,
  theme or plugin payload, no users and no credential: the bundle is the stack
  and its machinery, and the operator supplies their own export at
  `init --export` / `init --restore`. `imports/` is written by the stage step as
  an empty slot (two placeholder files), never copied: cmru archives a copied
  file at its basename, and copying the directory would wrap whatever export
  the operator keeps there. `tests/test_release_contract.py` asserts the
  exclusion by name and by class, and asserts that the stage step refuses a
  bundle `imports/` that holds anything else.

  Deliberate differences from `tls-edge`, each measured:
  * `[runtime] kind = "none"` (CIU needs no Python runtime of its own; this
    project is shell, jinja and hooks);
  * `required_commands` DOES include `git` -- CIU-163 (open) is that a standalone
    CIU root which is not a git repository cannot run `ciu env generate` or
    `ciu up`, so the adapter creates an empty identity in `stack/`;
  * the bundle carries two first-party wheels, `ciu` and `cli-extended`: ciu
    imports `cli_extended` at module import time, so an offline
    `pip install --no-index --require-hashes` of ciu alone cannot resolve;
  * `[archive] keep` names `bootstrap.env` and `run-gate.toml`, both cmru hard-exclude
    class (.env / .toml) SOURCES that a bundle must ship;
  * `installer/` is a `[copy] dirs` input because `get.py` resolves its adapter
    ENTRYPOINT inside the release tree, and `wp-aio` is written by the adapter
    rather than listed in `launchers` (get.py refuses a launcher whose
    `venv/bin` script does not exist, and this project ships no Python package).

- Declare the ciu floor the stack needs and make an older release fail where it
  actually bites. `bootstrap.sh init` and `configure` drive `ciu up --mode`
  (CIU-249 carve (a)), which the latest published `ciu` (`7.28.0`, 2026-11-24)
  does not have: measured, a bundle built on it installs fine and then stops
  with `[ERROR] ciu up: unrecognized arguments: --mode init` (exit 2).
  `tools/bundle_wheels.py` declares `ciu >= 7.29.0` and WARNS loudly when the
  fetched release is below it instead of refusing the build -- refusing would
  turn the declaration into an undeclared gate and block every build of this
  project until that release is published. Once a ciu carrying `--mode` is
  published, a rebuild needs no code change: the fetcher takes the latest
  release. `docs/INSTALL.md` states the floor and quotes the failure.

- Add the three supported workflows and the object model the operator asked
  for: `docs/INSTALL.md` (a) run it on the host itself under a name that resolves
  to the machine, with the PHP drop-in as the multi-domain fix; (b) rename to a
  new domain; (c) restore as-is under the archive's own domain. `docs/CONSUMERS.md`
  now names the root/mode model, which hook runs when, what each receipt field
  means, what `bootstrap.sh` reads versus what CIU owns, the replaced-not-extended
  domain set and where an input file must live.

- Follow-up, filed here rather than silently forked: `tools/bundle_wheels.py`
  and `tools/bundle_contract.py` are the `tls-edge` implementations adapted to
  this stack. One shared first-party tool is the right home for them; until it
  exists, both copies must be changed together when cmru's bundle or installer
  contract moves.

- Follow-up, NOT done here on purpose: `wp-aio` is not yet registered in the
  repository's `cmru.orchestration.toml`. cmru loads a project document only
  through an orchestration config (a project document may not carry
  `[github]`/`[targets]`), so `cmru handler bundle-build --name wp-aio`,
  `cmru installer render wp-aio` and `cmru release` cannot see this project until
  it is. The registration is one `[orchestration.project.wp-aio]` entry
  (`config = "wp-aio/cmru.toml"`) plus `wp-aio` in `project_order`; the bundle,
  the installer and the install path in this change were built and proved through
  a local orchestration config for that reason. `steps.build` and `steps.push`
  already name `../cmru.orchestration.toml`, so they start working when the
  registration lands and need no change.

- Correct the documentation to what the code does, and stop `init` inheriting the
  caller's shell: the README no longer says the scaffold "does not start
  containers" (the offline `ciu check` starts none; `bootstrap.sh` starts the
  stack); the consumer guide no longer says container startup and content
  import "belong to later work" or that `wordpress-salvage` output waits for a
  separate import workflow (the `--export` route imports it), and it says host
  validation runs in the `pre_compose` hook on every `ciu up`, not only in
  `ciu check`; the design guide records that the import workflow IS this stack,
  that canonical HTTPS was measured on 2026-12-17 (the open item is a fresh
  two-name issuance), and that the drop box's sticky bit separates different
  uids, while the two one-shots (both UID 33) are separated by their per-mode
  receipt names. `cmd_init` now clears `WP_AIO_CANONICAL_HOST` as well as the
  two input paths, so an ambient value can no longer retarget the install.

- Fix the edge rule publishing a host the drop-in allowlist does not: the rule
  was the stack's default host PLUS the `--domain` set, while the allowlist held
  only `--domain`. After `configure --domain new.example` (before that name
  resolves) the still-resolving default host redirected the admin to a host the
  router would not serve correctly and DNS did not reach. A configured set now
  **replaces** the default host (with no set, the default host alone is
  published, exactly as before), so the edge rule, the drop-in allowlist and the
  recorded set are one fact. `bootstrap.sh configure --help` warns that the
  default host stops routing until a set names it, and the README, design guide
  and consumer guide say the same.

- Fix `configure` leaving a **dropped** domain behind: a set can shrink, and
  content written while a previous domain was published still held
  `https://dropped/...` while that host had stopped routing (with an ok
  receipt). `bootstrap.sh` now reads the set the previous successful configure
  applied from `domains.env` and passes it to the job as
  `WP_AIO_PREVIOUS_HOSTS`; every previous host that is not in the new set is
  rewritten to the new canonical, and the receipt's count is renamed from
  `REWRITTEN` to `REWRITE_TARGETS` because it counts origins TARGETED, not
  changed rows.

- Add `init --restore FILE` (and `--theme-from-package`): import a **full-site**
  All-in-One WP Migration `.wpress` archive instead of WXR content. It runs CIU
  mode `init` (no second mode) and dispatches the same one-shot entrypoint to
  `hooks/restore_wordpress.sh`, which unpacks the archive into `wp-content`
  using the MEASURED 4377-byte header layout (absolute offsets, a 2-byte gap
  before the path field, a mandatory path field -- the cited 437-byte header
  mis-walks the file and makes every directory collide), imports `./database.sql`
  after rewriting its `SERVMASK_PREFIX` placeholder to this site's own
  `$table_prefix` (the placeholder stands for the prefix WITHOUT its trailing
  underscore), and rewrites the archive's stored origin through the SAME
  `rewrite_origin` the WXR import uses (`hooks/wp_aio_common.sh`). The imported
  database supplies the site: no `wp core install`, the archive's own users are
  the administrators (`ADMIN=archive`), and a restored site no longer reports
  the unused CIU installer password as a credential (init and `status` now say
  whose admins they are). The receipt adds `RESTORED`, `RESTORE_TYPE`, `THEME`,
  `THEME_SOURCE`, `PLUGINS`, `TABLES`, `ADMIN` and `PERMALINKS`.
  Refusals: both inputs together, the flag without `--restore`, a file that does
  not begin with `package.json` (naming the detected kind; a WXR is told to use
  `--export`), an installed site (`STEP=probe-installed`, `RESTORED=no`, the
  fresh-volume remedy), free space below `WP_AIO_RESTORE_SPACE_MARGIN` (a whole
  percentage, in `bootstrap.env`), a path that escapes `wp-content`, and a dump
  that embeds the prefix placeholder inside a serialized string.

- Tighten the init job's secret handling: `hooks/init_wordpress.sh` unsets
  `WP_AIO_ADMIN_PASSWORD` as soon as `wp core install` has used it (no later
  `wp` call needs it), and pins `wordpress-importer` to `0.9.7` -- the version
  the acceptance run installed -- instead of floating the latest inside a job
  that has egress. The `expose_env` comment and README now state the real
  reach: CIU injects it into the compose process for EVERY mode, not "only the
  containers that need it".
- Fix host validation running only in `ciu check`: the `pre_compose` hook
  (`hooks/validate_public_host.py`) now calls `validate_config` and raises on
  findings, so a bad `PUBLIC_FQDN` aborts `ciu up` instead of rendering a
  `Host()` rule traefik discards (which answers 404 on every host while the
  receipts stay green).
- Fix the silent `init --export` re-run: when the site is installed AND an export
  was supplied, the hook now writes `STATUS=failed`, `STEP=probe-installed` with
  the remedy (a fresh volume or a manual `wp import`) instead of exiting 0 with
  `IMPORTED=no`. `bootstrap.sh` and `status` print the receipt's own `MODE`,
  `INSTALLED` and `IMPORTED`, so "init ok (step: probe-installed)" can no longer
  stand in for "the content is there". README and the design guide state the
  no-op is without `--export`.
- Fix `configure` publishing before its postcondition: publishing is now
  `mode_name == 'normal'` instead of `mode != 'init'`, so a `configure` render is
  as private as `init` (no traefik label, no `ingress_public`). The wrapper runs
  the private mode first and publishes with the normal `ciu up` only after the
  configure receipt says `ok`, and refuses to configure at all unless the last
  `init.receipt` is `STATUS=ok`. A `configure` before `init` exposed
  `/wp-admin/install.php` publicly until the job failed.
- Fix the `www` cutover: the third URL pass is now PROTOCOL-RELATIVE
  (`//host` -> `//canonical`) instead of a bare-host replace, because
  `wp search-replace` is a plain string replace and a bare pass re-matches the
  canonical the previous passes just wrote. Old host `example.com` with
  canonical `www.example.com` produced `https://www.www.example.com` on every
  stored link to the canonical, with a `STATUS=ok` receipt (measured by
  simulation; now witnessed over the stub `wp`'s literal replace). The
  plain-HTTP pass now also runs when the host already IS the canonical, so a
  stored `http://canonical` reference is upgraded to HTTPS.
- Fix the multi-domain router rule: the published set now renders as OR-joined
  single-parameter `Host`s — ``Host(`a`) || Host(`b`)`` — instead of
  ``Host(`a`, `b`)``. Traefik's `Host` takes exactly one parameter, and a rule
  it cannot parse **discards the whole router**, so a second domain answered
  404 on every host, the canonical one included (measured 2026-12-17). One
  domain still renders exactly ``Host(`x`)``. Routing no longer depends on the
  certificate: with the OR form a name without DNS keeps the router answering
  while ACME errors for that name (a documented limit, not a promise of TLS).
- Fix fresh-volume bring-up: the `wordpress` service carries `CAP_FOWNER` and
  `CAP_DAC_OVERRIDE` again. Its image runs as root, chowns the volume to UID 33
  and then chmods and reads files it no longer owns, so on an EMPTY volume the
  shipped cap set logged 3715 "Operation not permitted" + 3715 "Permission
  denied" and never produced a `wp-config` (measured: 0/0 and HTTP 302 with
  both caps).
- Give the `init` job egress without publishing it: `wp-cli-init` joins
  `private` plus a project-owned, non-internal `bootstrap_egress` bridge
  (declared in the `init` render only), so `wp plugin install
  wordpress-importer` can reach `downloads.wordpress.org`. `db`, `wordpress`
  and `wp-cli-configure` stay on `private`; init still publishes nothing.
- Add the `init` and `configure` operational modes (CIU-249 carve (a)) with
  `bootstrap.sh`: install a private site, optionally import a WXR export, then
  rewrite stored URLs to a domain set and publish it. `init` renders the stack
  with NO edge surface at all (no traefik label, no ingress network), so the
  installer is never claimable from the internet.
- `[deploy] default_mode = "normal"` plus `[deploy.modes.init]` /
  `[deploy.modes.configure]`, each carrying its overlay template.
  **`repeat` is DECLARED, NOT ENFORCED** — CIU-249 carve (b) ("mode memory") is
  a separate package. `init` therefore declares `repeat = "refuse"` as intent
  while `hooks/init_wordpress.sh` enforces idempotency itself with
  `wp core is-installed`; a second `ciu up --mode init` is a clean no-op.
- The url strategy is two mechanisms, not one: `wp search-replace` rewrites
  stored data to the canonical (first) domain, and a generated mu-plugin drop-in
  derives WP_HOME/WP_SITEURL per request for the whole allowlisted domain set.
- The admin credential is a CIU `GEN_LOCAL` secret materialized at
  `.ciu/secrets/wp_aio/admin_password` (0600); `bootstrap.sh` prints the PATH
  only, never the value.
- The installed WordPress CLI image now runs the two one-shot jobs as `33:33`
  (the Alpine cli image is UID 82, the WordPress volume Debian UID 33).

- Add a standalone CIU root for a generic WordPress and MariaDB stack routed through an external TLS edge.
- Pin the WordPress, MariaDB, and WordPress CLI images; generate database credentials through CIU.
- Add offline render-contract and public-host validation tests.
- Disable the WordPress file editor without disabling theme or plugin management, and require database connectivity in the WordPress healthcheck.
- Tighten the offline Compose contract oracle; document image-generated per-site salts and forwarded-scheme handling, with host-side HTTPS verification still pending in WPA-9.
<!-- cmru: pending release notes end -->
