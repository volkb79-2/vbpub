# Security and hardening — nginx-mariadb

This is the project's canonical security/hardening record: what the stack isolates, what each
operation mode publishes, what running as root means, and WHY each exposure is bounded the way
it is. The tests in `tests/test_project.py` pin the mechanical facts (users, capabilities,
secrets modes, read-only rootfs, the published surface); this document says what they mean.

## 1. Trust boundaries and the published surface

```
internet ──> tls-edge (Traefik, host; owns 80/443 + LE certs)
                │  Docker network `ingress_public` — the ONLY external network
                ▼
            web: nginx        (traefik labels on the instance router; container port 8080;
                               NO host port published — HostConfig.PortBindings is empty)
                │  Docker network `<prefix>-stack_private` (internal: true — no default
                │  gateway, no external route)
      ┌─────────┴──────────┐
      ▼                    ▼
   php:8000/9000         db:3306
   PHP-FPM               MariaDB (only reachable on the private network)
```

Live verification on a deployed host instance (2026-12-26, `nginx-mariadb-v0.1.1`, a system
root under `/srv`): web `80/tcp` appears in
`docker ps` as an internal EXPOSE only and `HostConfig.PortBindings` is `{}`; php `9000/tcp`
and db `3306/tcp` publish nothing; `ss -lntp` on the host shows no 3306/9000 listener. The
stack's private network is `internal: true` and contains db, php and web; db and php join only
that network, web joins it AND `ingress_public`. A host firewall rule is therefore not the
control: the control is that nothing but the edge router can address the containers.

## 2. What each operation mode publishes

`init` and `configure` render NO edge surface at all: `ciu.compose.yml.j2` branches on
`ciu.mode.name` and, outside `normal`, emits no Traefik label and no `ingress_public` network
(Compose cannot unpublish from an overlay, so the mode decides the block). The stack is
unreachable from the internet while it is being initialised or seeded, and becomes public
only on the steady-state `normal` up after `configure` has recorded a validated domain set and
an `ok` receipt. A bare `ciu up` with no configured set publishes only `nginx-mariadb.<PUBLIC_FQDN>`.

## 3. Container identity, capabilities and filesystems

| service | user | capabilities | rootfs | notes |
|---|---|---|---|---|
| `web` (nginx) | `CONTAINER_UID:DOCKER_GID` — root `0:994` by default (DEC-024); non-root user needs no caps | `cap_drop: ALL`; when uid is `0` adds `CHOWN`, `SETUID`, `SETGID` | read-only; tmpfs `/run`, `/var/cache/nginx`, `/var/log/nginx` | official entrypoint as root needs the three caps to chown its cache dirs and drop workers to `nginx` (uid 101); workers carry no caps |
| `php` (PHP-FPM) | always the image's `www-data` (uid 82):`DOCKER_GID` | `cap_drop: ALL` | read-only; tmpfs `/tmp` (noexec), `/run`, `/var/log` | uid 82 in group `DOCKER_GID` can read the `0440` group-readable secrets; running the fpm master as root with zero caps cannot setgid its pool children |
| `db` (MariaDB) | image default | `cap_drop: ALL`, `cap_add: CHOWN DAC_OVERRIDE FOWNER SETGID SETUID` | writable only on the `db_data` named volume + tmpfs | entrypoint needs those five |
| job containers (`init`/`configure`) | `CONTAINER_UID:DOCKER_GID` | `cap_drop: ALL` | — | one-shot seed jobs; carry no edge surface |

All four carry `security_opt: no-new-privileges:true`, memory/CPU limits, json-file log
rotation, and are placed on `dev-background.slice` (never Docker's unconfined default).

### Why `php` runs as `www-data` and `web` as root by default

Measured live on the host at `CONTAINER_UID=0` (v0.1.0 → v0.1.1, 2026-12-26):

- `web` with `cap_drop: ALL` and no `cap_add` crash-looped:
  `nginx: [emerg] chown("/var/cache/nginx/client_temp", 101) failed (1: Operation not permitted)`.
  The official nginx image's entrypoint, running as root, sets up cache directories and drops
  its workers to the `nginx` user (uid 101). Under `no-new-privileges` and `read_only`, root
  keeps only the capabilities in its bounding set — the three added caps are the minimal set
  that lets the entrypoint do its setup and then lose them in the workers. A non-root
  `CONTAINER_UID` runs nginx as that user and the same container needs no capability at all
  (the template adds `cap_add` only under `{% if auto_generated.uid|string == "0" %}`).
- `php` with a root master and `cap_drop: ALL` failed to drop its pool to `www-data`:
  `ERROR: [pool www] failed to setgid(82): Operation not permitted`. Its workers also need
  group `DOCKER_GID` to read the `0440` secrets when the master is root. Running the container
  itself as `www-data:${DOCKER_GID}` needs no capability, works for the root AND the non-root
  default, and reads the secret by group.

An alternative considered and recorded (reviewer design note, 2026-12-26): a rootless nginx
(uid 101 in `DOCKER_GID`, zero capabilities) would avoid even the three caps, but it is blocked
today because CIU renders the nginx config bind mount `0440` owned by `CONTAINER_UID`, which
uid 101 cannot open (failed live probe: `Permission denied`). That needs a CIU configfile
mode/group capability or an image/config rearrangement — larger than this stack, noted as
backlog, not chosen.

### Running as root: the modes and their consequences

`CONTAINER_UID` defaults to root (`0:0`) with `DOCKER_GID` (994 on this host) per DEC-024.
The three operational modes:

1. **Default system install (root).** The instance root is owned by root; `get.py` sets the
   stack files root-owned; containers run `web` as `0:994` (three caps), `php` as
   `www-data:994`, `db` with five caps. The `vol-web-html` webroot is `CONTAINER_UID:DOCKER_GID`
   (root:994). **Consequence:** the operator's content must be readable by the nginx worker
   (uid 101) and by php (uid 82) — world-readable files `0644` and directories `0755`, or
   group `DOCKER_GID` for php's side. The seeded `configure` content is `chmod 0644` by
   `hooks/configure_site.sh`; operator files created with a restrictive umask (`0600`, or
   `0640` root:994) will be unreadable by nginx or PHP.
2. **Non-root install (`get.py install --root PATH` as another user, or `--scope user`).**
   That user owns the root and the webroot; `CONTAINER_UID` becomes that uid and
   `DOCKER_GID` the host Docker gid (pass `DOCKER_GID=<gid>` to `ciu env generate` when the
   Docker group has no entry for the user). `web` runs as `uid:DOCKER_GID` with NO added
   capability — the root-only `cap_add` branch is not rendered; `php` stays `www-data:GID`;
   secrets are owned by the effective `CONTAINER_UID` (so `0440 CONTAINER_UID:DOCKER_GID`, not
   root). **Consequence:** the non-root owner can create content without root, and its own
   files are readable by the stack (web root is its own uid, php reads via group `GID` and
   needs world-readable `0644`/`0755` unless the file is group-`DOCKER_GID`).
3. **Root-later / mixed.** A root install leaves root-owned files and system-scope units, so
   `docs/INSTALL.md` §"Installing as a non-root user" says run `get.py` AS the target user, not
   as root followed by a chown.

The root default is NOT needed for the edge: `tls-edge` owns 80/443, and web listens on 8080
inside the container. Root is the default because DEC-024 chose the simplest system-install
ownership; the non-root mode exists, is documented, and the templates render differently for
it (the only branch is the three-cap `cap_add` block).

## 4. Secrets

Two `GEN_LOCAL` secrets only: `db_password` and `db_root_password`, materialised once by CIU
into the ignored `.ciu/secrets/nginx_mariadb/` store. Verified on the host: `.ciu/secrets`
and `.ciu/secrets/nginx_mariadb` are `0700 root:root`; the two files are `0440 root:docker`
(DOCKER_GID 994) with no world read. MariaDB reads them through `MARIADB_PASSWORD_FILE` /
`MARIADB_ROOT_PASSWORD_FILE`; php reads `/run/secrets/db_password`. No credential appears in a
container environment, in a compose file, in the bundle or in the repository. Rotating the
database passwords also resets the database: `ciu secrets reset --dir . --yes`, `ciu clean
--dir . --yes`, then `init` + `configure` again (README "Secrets").

The site content may itself contain a secret (for example a third-party API key in a
PHP configuration file). That is operator content placed in the webroot, never committed;
the nginx template blocks dotfiles and executes `.php` through php-fpm, so the source is not
served (a PHP file executes rather than its source being returned). `nginx` / `php` /
`db` containers never mount the host's `.ciu/secrets` as a directory readable by the world.

## 5. Request-path rules (nginx templates)

There are two nginx templates, selected by `ciu.defaults.toml.j2` from the
recorded profile: `templates/nginx-site.conf.j2` (the strict default, described
here) and `templates/nginx-site.relax.conf.j2` (the opt-in relax profile,
§7). `templates/nginx-site.conf.j2` (rendered by CIU, mounted read-only at
`/etc/nginx/conf.d/default.conf`): `server_tokens off`; `X-Content-Type-Options: nosniff`,
`X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
`X-Permitted-Cross-Domain-Policies: none`, a strict `Content-Security-Policy` (`default-src
'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; form-action 'self';
frame-ancestors 'none'; base-uri 'none'`); `location ~ /\.(?!well-known) { deny all; }`
(dotfiles, `.git`, `.env`, `.htaccess` → 403); `location ~ \.php$` → `php:9000` with
`fastcgi_hide_header X-Powered-By`; `try_files $uri $uri/ =404;` for everything else;
`location = /healthz` → `ok\n`. `tls-edge` adds HSTS (`max-age=15552000`) and its own
`Referrer-Policy: strict-origin-when-cross-origin` at the edge, which overrides nginx's
no-referrer for external clients.

Tested on the live host instance (2026-12-26): `/.htaccess`, `/.git/HEAD`, `/.env` → 403;
`/sb_shared.php` executed (200, size 0, secret not in the response); `/admin_api.php` GET →
405 `application/json`, POST → 400 (PHP executed via php-fpm; no `X-Powered-By`); `/healthz`
→ `ok`; `/nonexistent-xyz` → 404; `/index.html` → 200 427077 bytes.

## 6. Limits of the strict (as-is) PoC — what the CSP does NOT allow

The strict CSP is deliberate for the as-is PoC (DEC-023) and is NOT a match for every site:
an evaluated web page whose JavaScript is inline (`<script>…</script>`, inline event handlers)
or loaded from external CDNs cannot run under it. The published page then renders with its
scripts blocked (hidden sections stay hidden). `.htaccess` is Apache-only and nginx does not
read it: a site relying on `RewriteRule` SPA fallback (deep links 404), a `www`→canonical
redirect, a `sitemap.xml`→`sitemap.php` rewrite or Apache `mod_deflate`/`mod_headers` needs a
nginx `location`/`rewrite`/header translation. For a site that needs this, this stack implements
it as the opt-in **relax profile** (`bootstrap.sh configure-relax`, DEC-028, §7); it is not a
CIU mode and strict remains the default. The hardening of §1–§5 is independent of the profile:
relaxing content policy never publishes db or php or opens a host port, but it does weaken
the page-level guarantees noted in §7.

## 7. Relax profile (opt-in)

The relax profile is an explicit opt-in recorded in the checkout's ignored
`.ciu/nginx-mariadb/run/relax.env` (`bootstrap.sh configure-relax [--domain ...]`;
`--off` removes it and publishes strict again). Strict remains the default and
nothing changes in a stack that has no `relax.env`.

What relax changes vs strict:

- **nginx template** — `templates/nginx-site.relax.conf.j2` translates an
  Apache `.htaccess` SPA site: a canonical-host 301 from every other configured
  host (canonical is the FIRST configured `--domain`), `sitemap.xml` →
  `sitemap.php`, SPA fallback to `index.html`, the cache TTL map, gzip, the
  `/uploads/` static-only rule, and the same five security headers
  (`nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, cross-domain-policies,
  CSP).
- **derived CSP** — the relax CSP is **not a fixed origin list**. It is derived
  from the imported/webroot content by `hooks/content_csp.py` into
  `.ciu/nginx-mariadb/run/csp.env` and exported as `NGINX_MARIADB_CSP` (see
  "Generic content import" below). With no content or no recorded `csp.env` the
  template emits the generic strict-equivalent default:
  `default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:;
  form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src
  'none'`. Every derived policy starts with `default-src 'self'` and always ends
  with the fixed tail `form-action 'self'; frame-ancestors 'none'; base-uri
  'none'; object-src 'none'`; own configured hosts are never listed (`'self'`
  covers them). External origins appear only for sources the content actually
  references, classified per directive (`script-src`, `style-src`, `img-src`,
  `font-src`, `frame-src`, `connect-src` including `ws://`/`wss://`,
  `media-src`). Runtime-injected scripts and frames in script code
  (including backtick template-literal quoting) are classified into
  `script-src`/`frame-src`; non-JavaScript `<script type>` data blocks are data
  and contribute no `'unsafe-inline'` or origins (and are excluded from the PHP
  whole-file API scan too); CSS `@import` is `style-src`, `@font-face`/font-file URLs
  are `font-src`, and every other CSS `url(...)` is `img-src` regardless of
  extension; `<script src>` blocks never add inline `'unsafe-inline'` for
  their body, while inline JS scripts (including PHP-emitted ones) set it; and
  a plain URL literal in script code gets no directive by default (only
  ws/wss, runtime/import/API call adjacency, a `createClient(...)` first
  argument, or an asset extension classifies it; a bare literal after merely
  naming `XMLHttpRequest`/`axios` etc. gets no directive; a protocol-relative
  `//host/...` literal follows the same rule). Plain-text
  content (`.json`, and `.txt`/`.xml` without an actual asset tag) contributes
  no origins. `data:image/...` adds `data:` to `img-src` and `data:font/...`
  adds `data:` to `font-src` only outside inactive spans (comments, CDATA,
  declarations and non-JS `<script type>` blocks; `.css`/`.js`/`.mjs` are
  scanned whole). `'unsafe-inline'` appears in `script-src` only when inline
  script content, event-handler attributes or a `javascript:` link were found,
  and in `style-src` only for inline styles; IPv6 literal hosts are not emitted
  as CSP origins. The strict profile
  ignores the derived value and keeps its fixed strict CSP.
- **generic content import** — `bootstrap.sh configure --import PATH` stages a
  content folder or `.zip` from strictly inside the CIU root (the root itself
  and paths outside it are refused, for example the ignored `imports/`
  directory) into `vol-web-html/`, replacing its content, refusing
  absolute/`..`/`.`/empty-component/duplicate/special-file/conflicting/symlink
  zip members, refusing any symlink in a folder import (in-tree, escaping or
  broken), and refusing empty imports, and normalising modes to `0644`/`0755`
  except the top-level `uploads/` directory. A pre-existing `uploads/` directory itself is preserved
  in place (its inode, group and `0775` write bit for php) while existing files
  inside it are removed by the replacement; a newly imported `uploads/` is
  `0775`. The importer's optional `--docker-gid GID` sets that directory's
  group to `DOCKER_GID` (best effort), and `bootstrap.sh configure --import`
  passes the stack's gid when known. The seed job skips the demo page when
  content was imported (`NGINX_MARIADB_IMPORTED=1`) but still seeds the demo
  table. The source is recorded in `.ciu/nginx-mariadb/run/import.env`; both
  `csp.env` and `import.env` live under `.ciu/` and survive `update`.
- **Shared scanner and importer sources**: the CSP scanner core is `consumer-examples/shared/csp_core.py`, vendored byte-exact as `hooks/_csp_core.py`; the importer core is `consumer-examples/shared/import_core.py`, vendored byte-exact as `hooks/_import_core.py`. Both stacks' `hooks/content_csp.py` and `hooks/import_content.py` are thin wrappers that keep that stack's API, CLI and messages. The shared derived-CSP fixture table is `consumer-examples/shared/csp_fixtures.py`, imported by both test suites. Edit the canonical file, run `python3 tls-edge/tools/sync_consumer_shared.py`, and commit canonical plus copies; never edit a vendored copy by hand.
- **Scanner and importer symlink policy (never follow)**: a symlinked file is skipped and a symlinked directory is not descended into; skipped symlinks are counted in `files_skipped`. A symlink source, a symlink inside a folder import, or a symlink zip member is refused.
- **Derived CSP scanner: shared classification contract** (the same rules as
  `apache-mariadb`, with mirrored fixtures in both test suites): resource
  attributes map to directives (`<script src>`, `<link rel=stylesheet>`,
  `<iframe>/<embed>/<frame>/<object>`, `<img>/<video>/<audio>/<track>`, `<meta property=og:image>`,
  SVG
  `<image href>`, `<source src>` as `img-src` when image by extension or
  `type=image/...` else `media-src`); `<link as=...>` is honoured only with
  `rel=preload` (`modulepreload` for scripts). CSS rules: `@import` →
  `style-src`; `@font-face` and font-file URLs → `font-src`; every other CSS
  `url(...)` (outside `@font-face`, including a `style=` attribute) → `img-src`
  regardless of extension. A CSS `url(...)`/`@import` referencing `ws://` or
  `wss://` also records `connect-src` in addition to its asset directive. URL
  matching uses a left word boundary before the scheme, so a longer identifier
  such as `xwss://` or `xhttps://` is not treated as a URL. `ws://`/`wss://` and real API call sites — `fetch(`,
  `axios(`/`axios.get(`, `.open(method, url)`, WebSocket/EventSource,
  `sendBeacon(`, `.ajax(`, PHP cURL, and `createClient(...)` first arguments —
  are `connect-src`. A plain URL literal in script code (inline or external,
  protocol-relative `//host` included) is classified only by asset extension
  (`.js`/`.mjs` → `script-src`, `.css` → `style-src`, image → `img-src`, font →
  `font-src`, media → `media-src`); a bare URL with no asset extension or a
  literal after merely naming `XMLHttpRequest`/`axios` etc. gets no directive.
  `<script src>` blocks are `script-src` and a fallback body inside them adds
  no `'unsafe-inline'`; an inline JS `<script>` block without `src` and with
  non-empty content adds `'unsafe-inline'`, as do inline `on*=` attributes and
  `javascript:` links on `<a>`/`<area>`. Every non-empty `on*=` attribute value
  and the body of a `javascript:` link are also scanned as JS code, with the
  same classification rules as inline script bodies (so a `fetch(...)` origin in
  an inline handler is `connect-src`, and an image literal is `img-src`). A
  non-JavaScript `<script type>` block (for example `application/ld+json`,
  `application/json`, `text/template`; executable JS is absent/empty type,
  `module`, or a MIME type ending in `javascript`/`ecmascript`) is data and
  contributes neither `'unsafe-inline'` nor origins — its body is excluded from
  markup-tag, `<style>`-block, API-call and code-context scanning, including in
  PHP files; a `<style>` block inside a JS script body is likewise not markup
  (its URL literals follow the script-code asset-extension rule, so a `.css`
  literal adds the `style-src` origin without `'unsafe-inline'`). PHP files are
  scanned by the same quote-, comment- and CDATA-aware
  `_tokenize_markup(..., php=True)` tokenizer as markup, with `<?`/`<?php`/`<?=`
  treated as PHP text rather than declarations, so tags and blocks emitted by
  PHP code are extracted; the `.php` whole-file API-call scan runs over the
  normalised text outside inactive spans. Before both the tokenizer and the
  whole-file sweep, `.php` text is normalised by replacing every backslash-escaped
  `\"`/`\'` pair anywhere in the `.php` file with `"`/`'` (a documented
  approximation that also normalises a literal backslash-quote in PHP single-quoted
  text), so tags and
  attributes in PHP string literals are tokenised with aligned spans; a
  PHP-emitted inline JS script or `<style>` block adds `'unsafe-inline'` in
  both scanners. `data:image/` and `data:font/` add `data:` to
  `img-src`/`font-src` only when the token appears outside inactive spans
  (HTML comments, CDATA, declarations and non-JS `<script type>` blocks; `.css`,
  `.js` and `.mjs` files have no markup tokens and are scanned whole), and
  `.json` and tag-free `.txt`/`.xml` contribute no origins or `data:`. There is
  no third-party host or loader-path allowlist in either scanner; both are
  generic; both are quote-, comment- and CDATA-aware tokenizers implementing
  this same classification contract, and mirrored fixture tables in both test
  suites pin identical derived policies for the shared cases. Rules pinned by
  that table: HTML comments (`<!-- ... -->`), CDATA (`<![CDATA[ ... ]]>`) and
  other declarations (`<!...>`) are inactive in markup and in PHP files;
  HTML processing instructions (`<?...>`) are inactive in markup, while in
  PHP `<?`/`<?php`/`<?=` are PHP code, not declarations, so tags and blocks
  emitted by PHP code are still extracted; a quoted attribute value may
  contain `>`, `<script>` or `<style>` without starting/ending a tag or block;
  an unquoted `<` followed by a letter or `/` inside a start tag makes that
  tag incomplete (no contribution) while later markup stays scannable;
  unclosed `<script>`/`<style>` blocks run to EOF and are classified when
  non-empty (an unclosed `<style>` body records `'unsafe-inline'` and its CSS
  origins in both stacks, `.html` and `.php`); `</script/>` and `</style/>`
  (an end tag with `/` after the name) close raw-text blocks; duplicate
  attributes keep the first occurrence (`html_dup_attr`, `html_dup_src`);
  `<script/>` is raw text, not self-closing (`html_selfclose`); a `src`
  attribute present with any value, including valueless `src`, suppresses the
  fallback body's `'unsafe-inline'`; inline `on*=` attribute values and
  `javascript:` link bodies are scanned as JS code; `data:` tokens count only
  outside inactive spans (comments/CDATA/declarations/non-JS script blocks)
  while `.css`/`.js` are scanned whole; PHP string escapes `\"`/`\'` are
  normalised in `.php` (the documented approximation above); IPv6 literal hosts
  are not emitted as CSP origins; and CSS quoted `url(...)`/`@import` targets
  may contain `)`.
- **php egress** — `php` joins an `egress` Docker bridge network (with
  `driver: bridge` and NO `internal: true`) so PHP can call external APIs.
  `db` stays on the internal `private` network only, `web` keeps only its
  `private` (+ `ingress_public` when `normal`) membership, and no host port is
  published in either profile.
- **php writable webroot** — `php`'s `/var/www/html` mount becomes `:rw` so
  `uploads/` can be written; nginx's mount stays `:ro`, `web` caps/user and
  `db` are unchanged.
- **php image** — `php/Dockerfile` adds `gd` (freetype/jpeg/webp), `exif` and
  `intl` and copies `php/zz-site.ini` (`display_errors = Off`,
  `error_reporting = E_ALL & ~E_DEPRECATED`, `log_errors = On`,
  `error_log = /proc/self/fd/2`, `expose_php = Off`, upload limits). PHP
  errors go to the container stderr (`docker logs`) instead of response
  bodies. The local image tag is `nginx-mariadb-php:v2`.

CSP value safety: before export and before any render, the policy is validated
and refused if it contains `"`, CR/LF, a backslash, `$`, a control character or
a Jinja delimiter (`{{`, `{%`, `{#`), because it lands inside a quoted nginx
`add_header` directive in a Jinja-rendered template. `csp.env`/`import.env`/
`domains.env` live in the operator-owned run directory (`0750`, with a `0700`
parent, not world-writable), so another local user cannot plant trusted render
inputs.

Consequences, stated plainly:

- **(a) Weaker XSS defence on this site.** The derived policy allows external
  origins the scanned content names, and allows `'unsafe-inline'` in
  `script-src` whenever inline scripts or event handlers were detected (and in
  `style-src` for inline styles). The scanner is heuristic source discovery,
  not a sandbox: a single injected inline script (when inline was detected) or
  a compromised third-party origin the content references executes in the page
  origin. Origins the scanner did not recognise are blocked by the policy, not
  allowed, but only an operator who accepts the derived relax policy should
  enable relax.
- **(b) PHP has outbound internet access.** The `egress` bridge is an ordinary
  non-internal Docker network: a compromised PHP process can initiate
  connections to arbitrary hosts. The database remains private-only and `web`
  keeps only the external ingress it already had.
- **(c) PHP can alter served content.** The read-write webroot mount means a
  compromised PHP process can rewrite `index.html` or any served file in
  `vol-web-html`.
- **(d) The container hardening is the same in both profiles.** Both keep the
  same `web`/`php`/`db` users, `cap_drop: ALL` (plus the documented
  `web` root-only caps), read-only root filesystems, `no-new-privileges`,
  secrets through `/run/secrets/*`, no published host ports, and db only on the
  internal private network. Tests pin these in both profiles.
- **(e) Uploads and mail.** The upload directory must be group-writable by
  `DOCKER_GID` (mode `0775`) for php to write it; `configure --import`
  preserves a pre-existing top-level `uploads/` directory's group and `0775`
  write bit (and takes the stack's `DOCKER_GID` via the importer's
  `--docker-gid` flag when known); its content is operator data and never
  ships. No mail relay is configured: PHP `mail()` has no MTA, so a
  mail-sending page (e.g. `senden.php`) fails until an SMTP relay is supplied.

## 8. What to re-verify after any change

| fact | command (on the host) |
|---|---|
| no published host ports | `docker ps --format '{{.Names}} {{.Ports}}'` — only internal `80/tcp`, `9000/tcp`, `3306/tcp`; `docker inspect … HostConfig.PortBindings` is `{}` |
| private network is internal | `docker network inspect <prefix>-stack_private --format '{{.Internal}}'` → `true` |
| membership | db/php only on private; web on private + `ingress_public` |
| secrets modes | `stat -c '%a %U:%G'` on `.ciu/secrets/nginx_mariadb/*` → `440` |
| container hardening | `docker inspect` `HostConfig` rows: `User`, `CapDrop`, `CapAdd`, `ReadonlyRootfs`, `SecurityOpt` (no-new-privileges) |
| response headers | `curl -sSI https://<domain>/` shows CSP, nosniff, X-Frame-Options, HSTS, `server: nginx` |
| dotfile/dynamic rules | `curl -o /dev/null -w '%{http_code}' https://<domain>/.env` → 403; `/healthz` → 200 `ok`; `/nonexistent` → 404 |
| webroot readability | `namei -l <root>/stack/vol-web-html/index.html` from the host (uid 101 must read it: `0644`/`0755`) |
