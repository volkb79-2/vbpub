# Changes

## [Unreleased]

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
